"""Transparent deterministic buffer-hold calibration from post-visit nursing observations.

No black-box ML: uses a bounded exponential moving average (alpha = 0.35) against
observed warm-up minutes plus explicit rule-based adjustments for missed first sticks,
visible peripheral blanching, or reported door-tug strain.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

EMA_ALPHA = 0.35
MIN_OFFSET_MIN = -4.0
MAX_OFFSET_MIN = 15.0


@dataclass(frozen=True)
class ObservationInput:
    predicted_hold_min: int
    observed_warmup_min: int
    first_stick_success: bool
    blanching_seen: bool
    door_tug_reported: bool
    outdoor_apparent_c: float


@dataclass(frozen=True)
class CalibrationUpdate:
    previous_offset_min: float
    residual_min: float
    new_offset_min: float
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_calibration_update(
    previous_offset_min: float,
    obs: ObservationInput,
) -> CalibrationUpdate:
    """Compute next per-patient thermal buffer offset from a structured access log."""
    # Direct residual between what nursing observed and what the model recommended
    raw_residual = float(obs.observed_warmup_min - obs.predicted_hold_min)
    notes: list[str] = []

    bonus = 0.0
    if not obs.first_stick_success:
        bonus += 3.0
        notes.append("+3.0 min (missed first stick)")
    if obs.blanching_seen:
        bonus += 2.0
        notes.append("+2.0 min (peripheral blanching observed)")
    if obs.door_tug_reported:
        notes.append("flag route for auto-sliding doors")

    # Damp slight residual error in mild weather so one warm anomaly doesn't skew winter holds
    weather_weight = 1.0 if obs.outdoor_apparent_c <= 2.0 else 0.65
    effective_residual = round((raw_residual + bonus) * weather_weight, 2)

    updated = previous_offset_min + EMA_ALPHA * (effective_residual - previous_offset_min)
    clamped = round(max(MIN_OFFSET_MIN, min(MAX_OFFSET_MIN, updated)), 1)

    base_txt = (
        f"EMA(α={EMA_ALPHA}): prev {previous_offset_min:+.1f}m, "
        f"obs−pred residual {raw_residual:+.0f}m"
    )
    if notes:
        base_txt += " · " + ", ".join(notes)
    base_txt += f" → {clamped:+.1f}m offset"
    return CalibrationUpdate(
        previous_offset_min=round(previous_offset_min, 1),
        residual_min=effective_residual,
        new_offset_min=clamped,
        rationale=base_txt,
    )
