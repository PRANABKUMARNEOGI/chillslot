"""Deterministic vascular thermal-transition & buffer-hold physiology model.

All constants here are transparent operational scheduling heuristics—never presented as
black-box clinical predictions—and can be calibrated per patient via post-visit logs.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from chillslot.config import (
    ACCESS_READY_THRESHOLD,
    INDOOR_HOLD_TEMP_C,
    MAX_BUFFER_HOLD_MIN,
    MIN_BUFFER_HOLD_MIN,
)


@dataclass(frozen=True)
class AccessProfile:
    id: str
    label: str
    short_label: str
    sensitivity_mult: float
    base_rewarm_tau_min: float
    door_tug_weight: float
    notes: str


ACCESS_PROFILES: dict[str, AccessProfile] = {
    "port_chest": AccessProfile(
        id="port_chest",
        label="Implanted Chest Port (Port-a-Cath)",
        short_label="Chest Port",
        sensitivity_mult=1.18,
        base_rewarm_tau_min=8.2,
        door_tug_weight=1.45,
        notes="Heavy non-automatic pull doors strain the ipsilateral shoulder and tug the port pocket.",
    ),
    "picc": AccessProfile(
        id="picc",
        label="PICC Line (Upper Arm)",
        short_label="PICC",
        sensitivity_mult=1.12,
        base_rewarm_tau_min=7.6,
        door_tug_weight=1.25,
        notes="Keep dressing dry in freezing mist; avoid arm extension against wind-loaded doors.",
    ),
    "piv_fragile": AccessProfile(
        id="piv_fragile",
        label="Peripheral IV (Cold-Sensitive Hand/Forearm Veins)",
        short_label="Peripheral IV",
        sensitivity_mult=1.32,
        base_rewarm_tau_min=9.6,
        door_tug_weight=0.80,
        notes="Vasoconstriction after short outdoor walks is the primary cause of missed first sticks.",
    ),
    "piv_standard": AccessProfile(
        id="piv_standard",
        label="Peripheral IV (Standard)",
        short_label="Standard IV",
        sensitivity_mult=0.95,
        base_rewarm_tau_min=6.5,
        door_tug_weight=0.70,
        notes="Baseline rewarming margin prior to venipuncture.",
    ),
}


@dataclass(frozen=True)
class PatientConstraints:
    access_type: str = "port_chest"
    raynauds: bool = False
    oxaliplatin: bool = False
    mobility_assist: bool = False
    calibrated_offset_min: float = 0.0


@dataclass(frozen=True)
class ThermalBufferPlan:
    raw_drop_c: float                  # Car/home (21°C) -> outdoor apparent temp delta
    exposure_seconds: float            # Effective outdoor equivalent seconds along route
    cold_load_index: float             # 0..100 normalized cold strain for the leg
    initial_readiness: float           # 0..1 readiness right when patient reaches warm alcove
    rewarm_tau_min: float              # Exponential recovery time constant (minutes)
    base_hold_min: int                 # Uncalibrated calculated hold
    calibrated_offset_min: float       # Patient-specific adjustment from prior access logs
    recommended_hold_min: int          # Final clamped hold before access
    door_tug_score: float              # 0..10 mechanical pull strain score
    risk_band: str                     # "low" | "moderate" | "elevated"
    curve: list[dict[str, float]]      # Minute-by-minute recovery curve for SVG visualization
    prep_steps: list[str]              # Concrete, practical transit reminders

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_thermal_buffer(
    apparent_temp_c: float,
    outdoor_seconds: float,
    wind_exposure_score: float,
    door_pull_strain: float,
    damp_cold_flag: bool,
    constraints: PatientConstraints,
    vehicle_cabin_temp_c: float = 21.0,
) -> ThermalBufferPlan:
    """Estimate thermal-transition shock and required seated warm-alcove hold before line access.

    Model:
      1. Thermal shock delta: dT = max(0, cabin_temp - apparent_temp_c)
      2. Effective chill depth decays readiness exponentially with outdoor exposure seconds,
         scaled by access profile, damp-cold conductivity, Raynaud's, and oxaliplatin sensitivity.
      3. Recovery inside the heated vestibule/alcove (22°C) follows a first-order exponential:
            R(t) = 1 - (1 - R_0) * exp(-t / tau)
         solving for t where R(t) >= ACCESS_READY_THRESHOLD (0.86).
    """
    profile = ACCESS_PROFILES.get(constraints.access_type, ACCESS_PROFILES["port_chest"])
    raw_drop = max(0.0, vehicle_cabin_temp_c - apparent_temp_c)

    # Sensitivity multipliers (explicit, inspectable)
    sens = profile.sensitivity_mult
    if constraints.raynauds:
        sens *= 1.24
    if constraints.oxaliplatin:
        sens *= 1.16
    if damp_cold_flag:
        sens *= 1.12

    # Mildly account for doorway wind gusts even during short walks
    eff_seconds = max(12.0, outdoor_seconds * (1.0 + 0.14 * min(3.0, wind_exposure_score)))
    exposure_min = eff_seconds / 60.0

    # Cold load index (0..100) for clear UI comparison across slots & routes
    cold_load = min(100.0, round((raw_drop * 1.42) * (0.42 + 0.24 * exposure_min) * sens, 1))

    # Readiness drop at arrival inside lobby/alcove (bounded so extreme cold still behaves cleanly)
    drop_fraction = min(0.76, (cold_load / 118.0))
    initial_readiness = round(max(0.24, 1.0 - drop_fraction), 3)

    # Effective rewarming tau increases slightly in severe damp cold / Raynaud's
    tau = profile.base_rewarm_tau_min
    if constraints.raynauds:
        tau += 2.2
    if constraints.oxaliplatin:
        tau += 1.2
    if damp_cold_flag:
        tau += 1.0
    if apparent_temp_c <= -10.0:
        tau += 1.1
    tau = round(tau, 2)

    # Solve 1 - (1 - R0) * exp(-t / tau) = threshold
    if initial_readiness >= ACCESS_READY_THRESHOLD:
        base_hold = MIN_BUFFER_HOLD_MIN
    else:
        ratio = (1.0 - ACCESS_READY_THRESHOLD) / max(0.01, (1.0 - initial_readiness))
        t_req = -tau * math.log(max(0.005, ratio))
        # Add 1-minute coat/glove removal settle margin
        base_hold = max(MIN_BUFFER_HOLD_MIN, math.ceil(t_req + 1.0))

    offset = round(float(constraints.calibrated_offset_min), 1)
    recommended = int(max(MIN_BUFFER_HOLD_MIN, min(MAX_BUFFER_HOLD_MIN, round(base_hold + offset))))

    # Mechanical door pull strain (0..10) weighted by port/PICC shoulder load
    door_tug = min(10.0, round(door_pull_strain * profile.door_tug_weight, 1))

    if cold_load >= 56.0 or apparent_temp_c <= -10.0 or door_tug >= 6.5:
        risk_band = "elevated"
    elif cold_load >= 32.0 or apparent_temp_c <= -1.0 or door_tug >= 3.8:
        risk_band = "moderate"
    else:
        risk_band = "low"

    # Build curve for plotting (t = 0 .. max(22, recommended + 4))
    horizon = max(22, recommended + 4)
    curve: list[dict[str, float]] = []
    for t in range(0, horizon + 1):
        readiness = 1.0 - (1.0 - initial_readiness) * math.exp(-t / tau)
        curve.append({
            "minute": float(t),
            "readiness": round(readiness, 3),
            "threshold": ACCESS_READY_THRESHOLD,
            "alcove_temp_c": INDOOR_HOLD_TEMP_C,
        })

    prep_steps = _build_prep_checklist(
        apparent_temp_c=apparent_temp_c,
        raw_drop_c=raw_drop,
        damp_cold_flag=damp_cold_flag,
        door_tug=door_tug,
        recommended_hold=recommended,
        constraints=constraints,
    )

    return ThermalBufferPlan(
        raw_drop_c=round(raw_drop, 1),
        exposure_seconds=round(outdoor_seconds, 0),
        cold_load_index=cold_load,
        initial_readiness=initial_readiness,
        rewarm_tau_min=tau,
        base_hold_min=base_hold,
        calibrated_offset_min=offset,
        recommended_hold_min=recommended,
        door_tug_score=door_tug,
        risk_band=risk_band,
        curve=curve,
        prep_steps=prep_steps,
    )


def _build_prep_checklist(
    apparent_temp_c: float,
    raw_drop_c: float,
    damp_cold_flag: bool,
    door_tug: float,
    recommended_hold: int,
    constraints: PatientConstraints,
) -> list[str]:
    steps: list[str] = []
    if constraints.oxaliplatin:
        steps.append("Wear scarf or gaiter over mouth and nose across curb/doorway; pack room-temp water (avoid iced drinks).")
    if constraints.raynauds or apparent_temp_c <= 0.0:
        steps.append("Pre-warm mittens or pocket warmers 10 min before departure; keep cuffs sealed over wrists until seated.")
    if constraints.access_type == "port_chest":
        steps.append("Zip-front or loose shoulder top so port dressing can be accessed without cooling the torso in the bay.")
    elif constraints.access_type == "picc":
        steps.append("Loose sleeve on PICC arm plus dry outer cuff" + (" to block freezing mist." if damp_cold_flag else "."))
    if door_tug >= 4.0:
        steps.append("Use automatic sliding doors or push with opposite hip/arm to avoid shoulder pull across the line side.")
    if raw_drop_c >= 20.0:
        steps.append("Lower car cabin heat slightly (19°C) during the final 3 min of the drive to soften the doorway thermal drop.")
    steps.append(f"Take the {recommended_hold}-min seated warm hold before checking in at the needle-access desk.")
    return steps
