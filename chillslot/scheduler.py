"""Round-trip oncology infusion window optimizer and cold-front advisory generator."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from chillslot.campuses import Campus
from chillslot.config import (
    CLINIC_CLOSE_MIN,
    CLINIC_OPEN_MIN,
    PROTOCOLS,
    SHIFT_HANDOFF_END_MIN,
    SHIFT_HANDOFF_START_MIN,
    SLOT_STEP_MIN,
)
from chillslot.physiology import PatientConstraints, ThermalBufferPlan, compute_thermal_buffer
from chillslot.routing import CorridorRoute, find_route
from chillslot.weather import WeatherForecast


def fmt_hhmm(minute_of_day: int) -> str:
    m = max(0, min(23 * 60 + 59, int(round(minute_of_day))))
    return f"{m // 60:02d}:{m % 60:02d}"


@dataclass(frozen=True)
class SlotOption:
    rank: int
    score: float                         # 0..100 higher is better
    grade: str                           # "Preferred" | "Viable" | "Caution"
    leave_home_min: int
    arrive_origin_min: int
    alcove_start_min: int
    access_start_min: int                # after buffer hold -> needle access / chair start
    lab_start_min: int
    infusion_start_min: int
    infusion_end_min: int
    exit_building_min: int
    reach_vehicle_min: int
    hold_min: int
    dusk_margin_min: int                 # positive = leaves BEFORE evening cliff
    arrival_temp_c: float
    arrival_apparent_c: float
    arrival_wind_kmh: float
    arrival_rh_pct: float
    exit_temp_c: float
    exit_apparent_c: float
    exit_wind_kmh: float
    exit_black_ice: str
    canopy_active_arrival: bool
    canopy_active_exit: bool
    crosses_shift_handoff: bool
    inbound_cold_load: float
    outbound_cold_load: float
    door_tug_score: float
    route_profile: str
    route_warnings: list[str]
    reasons: list[str]
    buffer_plan: ThermalBufferPlan
    inbound_route: CorridorRoute
    outbound_route: CorridorRoute

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "leave_home_hhmm": fmt_hhmm(self.leave_home_min),
            "arrive_origin_hhmm": fmt_hhmm(self.arrive_origin_min),
            "alcove_start_hhmm": fmt_hhmm(self.alcove_start_min),
            "lab_start_hhmm": fmt_hhmm(self.lab_start_min),
            "access_start_hhmm": fmt_hhmm(self.access_start_min),
            "infusion_start_hhmm": fmt_hhmm(self.infusion_start_min),
            "infusion_end_hhmm": fmt_hhmm(self.infusion_end_min),
            "exit_building_hhmm": fmt_hhmm(self.exit_building_min),
            "reach_vehicle_hhmm": fmt_hhmm(self.reach_vehicle_min),
            "buffer_plan": self.buffer_plan.to_dict(),
            "inbound_route": self.inbound_route.to_dict(),
            "outbound_route": self.outbound_route.to_dict(),
        }


def optimize_slots(
    campus: Campus,
    forecast: WeatherForecast,
    protocol_id: str,
    origin_node: str,
    constraints: PatientConstraints,
    commute_min: int = 25,
    route_profile: str = "lowest_exposure",
    include_pharmacy: bool = True,
    max_results: int = 12,
    chair_duration_override_min: int | None = None,
) -> dict[str, Any]:
    """Score every candidate infusion window across the clinic operating day."""
    proto = PROTOCOLS.get(protocol_id, PROTOCOLS["folfox"])
    chair_min = chair_duration_override_min if chair_duration_override_min else proto.chair_min
    pharmacy_min = proto.pharmacy_exit_min if include_pharmacy else 0
    total_clinic_core = proto.lab_lead_min + proto.premed_min + chair_min + pharmacy_min

    effective_constraints = PatientConstraints(
        access_type=constraints.access_type,
        raynauds=constraints.raynauds,
        oxaliplatin=constraints.oxaliplatin,
        mobility_assist=constraints.mobility_assist,
        calibrated_offset_min=constraints.calibrated_offset_min,
    )
    eff_route_profile = "step_free" if constraints.mobility_assist else route_profile

    candidates: list[SlotOption] = []
    latest_access_start = CLINIC_CLOSE_MIN - total_clinic_core - 5

    for arrive_min in range(CLINIC_OPEN_MIN, max(CLINIC_OPEN_MIN + 1, latest_access_start + 1), SLOT_STEP_MIN):
        arr_wx = forecast.at_minute(arrive_min)
        in_route = find_route(
            campus,
            origin_node,
            "infusion_wing",
            profile=eff_route_profile,
            outdoor_apparent_c=arr_wx.apparent_temp_c,
            black_ice_risk=arr_wx.black_ice_risk,
            step_free_only=constraints.mobility_assist,
            prefer_alcove=True,
        )
        walk_in_min = max(2, int(round(in_route.total_walk_sec / 60.0)))
        alcove_start = arrive_min + walk_in_min

        buf = compute_thermal_buffer(
            apparent_temp_c=arr_wx.apparent_temp_c,
            outdoor_seconds=in_route.outdoor_sec,
            wind_exposure_score=in_route.wind_exposure_score,
            door_pull_strain=in_route.door_pull_strain,
            damp_cold_flag=arr_wx.damp_cold_flag,
            constraints=effective_constraints,
        )
        hold_min = buf.recommended_hold_min
        lab_start = alcove_start + hold_min
        access_start = lab_start + proto.lab_lead_min
        infusion_start = access_start + proto.premed_min
        infusion_end = infusion_start + chair_min
        exit_building = infusion_end + pharmacy_min

        if exit_building > CLINIC_CLOSE_MIN:
            continue

        exit_wx = forecast.at_minute(exit_building)
        exit_src = "pharmacy" if include_pharmacy and pharmacy_min > 0 else "infusion_wing"
        out_route = find_route(
            campus,
            exit_src,
            origin_node,
            profile=eff_route_profile,
            outdoor_apparent_c=exit_wx.apparent_temp_c,
            black_ice_risk=exit_wx.black_ice_risk,
            step_free_only=constraints.mobility_assist,
            prefer_alcove=False,
        )
        walk_out_min = max(2, int(round(out_route.total_walk_sec / 60.0)))
        reach_vehicle = exit_building + walk_out_min
        leave_home = max(0, arrive_min - max(5, commute_min))

        # Evaluate outbound leg chill as well
        out_buf = compute_thermal_buffer(
            apparent_temp_c=exit_wx.apparent_temp_c,
            outdoor_seconds=out_route.outdoor_sec,
            wind_exposure_score=out_route.wind_exposure_score,
            door_pull_strain=out_route.door_pull_strain,
            damp_cold_flag=exit_wx.damp_cold_flag,
            constraints=effective_constraints,
            vehicle_cabin_temp_c=22.0,
        )

        dusk_margin = forecast.dusk_cliff_min - exit_building
        canopy_arr = campus.canopy_open_min <= arrive_min <= campus.canopy_close_min
        canopy_exit = campus.canopy_open_min <= exit_building <= campus.canopy_close_min
        crosses_handoff = (
            SHIFT_HANDOFF_START_MIN <= lab_start <= SHIFT_HANDOFF_END_MIN
            or SHIFT_HANDOFF_START_MIN <= access_start <= SHIFT_HANDOFF_END_MIN
        )

        # Transparent additive score (0..100)
        score = 100.0
        reasons: list[str] = []

        # Penalize inbound cold load (vascular access leg is weighted slightly higher)
        in_pen = buf.cold_load_index * 0.42
        out_pen = out_buf.cold_load_index * 0.34
        score -= (in_pen + out_pen)

        # Evening temperature cliff / dark walk protection
        if dusk_margin >= 60:
            reasons.append(f"Exits {dusk_margin} min before evening cold drop ({fmt_hhmm(forecast.dusk_cliff_min)}).")
        elif dusk_margin >= 15:
            score -= (60 - dusk_margin) * 0.14
            reasons.append(f"Clear of evening cold cliff by {dusk_margin} min.")
        else:
            score -= 16.0 + min(20.0, abs(dusk_margin - 15) * 0.28)
            reasons.append(f"Exits after/near evening chill drop ({fmt_hhmm(forecast.dusk_cliff_min)}).")

        # Black ice exit hazard
        if exit_wx.black_ice_risk == "high":
            score -= 11.0
            reasons.append("High black-ice risk on return surface walk.")
        elif exit_wx.black_ice_risk == "moderate":
            score -= 4.0

        # Canopy shelter hours (if drop-off origin)
        if origin_node == "orig_canopy":
            if not canopy_arr or not canopy_exit:
                score -= 9.5
                reasons.append("Falls outside heated canopy drop-off hours.")
            else:
                reasons.append("Both legs covered by heated canopy drop-off.")

        # Nurse shift handoff friction
        if crosses_handoff:
            score -= 6.5
            reasons.append("Line access falls during 14:45–15:15 nurse handoff window.")

        # Peak outdoor warmth window bonus
        if arr_wx.apparent_temp_c >= -3.0:
            reasons.append("Mildest part of the forecast for arrival walk.")
        elif arr_wx.apparent_temp_c <= -12.0:
            reasons.append("Deep morning chill — warm hold extended before first stick.")

        # Port / PICC door strain
        if buf.door_tug_score >= 5.5:
            score -= 7.0
            reasons.append("Heavy exterior pull door along selected route.")
        elif in_route.outdoor_sec <= 20:
            reasons.append("Low-exposure sheltered indoor route.")

        # Slight tie-break preference against 07:30 extreme dawn cold unless needed for dusk margin
        if arrive_min <= 8 * 60:
            score -= 2.0

        clamped_score = round(max(4.0, min(99.0, score)), 1)
        grade = "Preferred" if clamped_score >= 72 else ("Viable" if clamped_score >= 52 else "Caution")

        candidates.append(
            SlotOption(
                rank=0,
                score=clamped_score,
                grade=grade,
                leave_home_min=leave_home,
                arrive_origin_min=arrive_min,
                alcove_start_min=alcove_start,
                lab_start_min=lab_start,
                access_start_min=access_start,
                infusion_start_min=infusion_start,
                infusion_end_min=infusion_end,
                exit_building_min=exit_building,
                reach_vehicle_min=reach_vehicle,
                hold_min=hold_min,
                dusk_margin_min=dusk_margin,
                arrival_temp_c=arr_wx.temp_c,
                arrival_apparent_c=arr_wx.apparent_temp_c,
                arrival_wind_kmh=arr_wx.wind_kmh,
                arrival_rh_pct=arr_wx.rh_pct,
                exit_temp_c=exit_wx.temp_c,
                exit_apparent_c=exit_wx.apparent_temp_c,
                exit_wind_kmh=exit_wx.wind_kmh,
                exit_black_ice=exit_wx.black_ice_risk,
                canopy_active_arrival=canopy_arr,
                canopy_active_exit=canopy_exit,
                crosses_shift_handoff=crosses_handoff,
                inbound_cold_load=buf.cold_load_index,
                outbound_cold_load=out_buf.cold_load_index,
                door_tug_score=buf.door_tug_score,
                route_profile=eff_route_profile,
                route_warnings=in_route.warnings,
                reasons=reasons[:4],
                buffer_plan=buf,
                inbound_route=in_route,
                outbound_route=out_route,
            )
        )

    ranked = sorted(candidates, key=lambda s: (-s.score, -s.dusk_margin_min, s.arrive_origin_min))
    top: list[SlotOption] = []
    for idx, item in enumerate(ranked[:max_results], start=1):
        top.append(SlotOption(**{**item.__dict__, "rank": idx}))

    # Also build chronological curve of scores across the day for the timeline ribbon
    timeline_scores = [
        {
            "arrive_min": c.arrive_origin_min,
            "arrive_hhmm": fmt_hhmm(c.arrive_origin_min),
            "score": c.score,
            "grade": c.grade,
            "hold_min": c.hold_min,
            "dusk_margin_min": c.dusk_margin_min,
        }
        for c in sorted(candidates, key=lambda x: x.arrive_origin_min)
    ]

    return {
        "campus": campus.to_dict(include_graph=False),
        "protocol": {
            "id": proto.id,
            "code": proto.code,
            "name": proto.name,
            "chair_min": chair_min,
            "lab_lead_min": proto.lab_lead_min,
            "premed_min": proto.premed_min,
            "pharmacy_exit_min": pharmacy_min,
            "notes": proto.notes,
        },
        "forecast": forecast.to_dict(),
        "origin_node": origin_node,
        "recommended": top[0].to_dict() if top else None,
        "slots": [s.to_dict() for s in top],
        "timeline_scores": timeline_scores,
        "total_candidates_evaluated": len(candidates),
    }


def evaluate_front_advisories(
    campus: Campus,
    forecast: WeatherForecast,
    appointments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Inspect active clinic day appointments and flag those affected by cold-front / dusk drops."""
    advisories: list[dict[str, Any]] = []
    for appt in appointments:
        if appt.get("status") in ("departed", "cancelled"):
            continue
        arr_min = int(appt["arrive_min"])
        exit_min = int(appt["exit_min"])
        origin = appt["origin_node"]
        arr_wx = forecast.at_minute(arr_min)
        exit_wx = forecast.at_minute(exit_min)
        constraints = PatientConstraints(
            access_type=appt["access_type"],
            raynauds=bool(appt["raynauds"]),
            oxaliplatin=bool(appt["oxaliplatin"]),
            mobility_assist=bool(appt["mobility_assist"]),
            calibrated_offset_min=float(appt.get("calibrated_offset_min", 0.0)),
        )
        route = find_route(
            campus, origin, "infusion_wing",
            profile="step_free" if constraints.mobility_assist else "lowest_exposure",
            outdoor_apparent_c=arr_wx.apparent_temp_c,
            black_ice_risk=arr_wx.black_ice_risk,
            step_free_only=constraints.mobility_assist,
        )
        buf = compute_thermal_buffer(
            apparent_temp_c=arr_wx.apparent_temp_c,
            outdoor_seconds=route.outdoor_sec,
            wind_exposure_score=route.wind_exposure_score,
            door_pull_strain=route.door_pull_strain,
            damp_cold_flag=arr_wx.damp_cold_flag,
            constraints=constraints,
        )
        cur_hold = int(appt["hold_min"])
        delta_hold = buf.recommended_hold_min - cur_hold
        dusk_margin = forecast.dusk_cliff_min - exit_min

        issues: list[str] = []
        action_type = "none"
        suggested_shift_min = 0
        if delta_hold >= 3:
            issues.append(f"Arrival apparent temp ({arr_wx.apparent_temp_c}°C) calls for +{delta_hold} min warm hold ({buf.recommended_hold_min} min total).")
            action_type = "extend_hold"
        if dusk_margin < 15:
            issues.append(f"Exit at {fmt_hhmm(exit_min)} is {abs(dusk_margin)} min {'after' if dusk_margin < 0 else 'before'} dusk cliff ({fmt_hhmm(forecast.dusk_cliff_min)}).")
            suggested_shift_min = -30
            action_type = "shift_earlier" if action_type == "none" else "both"
        if exit_wx.black_ice_risk == "high" and origin == "orig_surface":
            issues.append("High black-ice risk on surface lot return walk; offer canopy pickup or escort.")
            if action_type == "none":
                action_type = "reroute_canopy"

        if issues:
            advisories.append({
                "appointment_id": appt["id"],
                "patient_code": appt["patient_code"],
                "bay": appt["bay"],
                "status": appt["status"],
                "severity": "high" if (dusk_margin < -10 or delta_hold >= 5 or exit_wx.black_ice_risk == "high") else "moderate",
                "action_type": action_type,
                "current_hold_min": cur_hold,
                "recommended_hold_min": buf.recommended_hold_min,
                "hold_delta_min": delta_hold,
                "suggested_shift_min": suggested_shift_min,
                "dusk_margin_min": dusk_margin,
                "issues": issues,
            })
    return advisories
