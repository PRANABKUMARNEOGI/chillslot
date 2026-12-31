from chillslot.campuses import get_campus
from chillslot.ics import build_visit_ics
from chillslot.physiology import PatientConstraints
from chillslot.scheduler import evaluate_front_advisories, optimize_slots
from chillslot.weather import apply_scenario, get_offline_forecast


def test_optimizer_ranks_morning_ahead_of_late_dusk_for_long_infusion():
    campus = get_campus("northwood_msp")
    fc = get_offline_forecast(campus.id, "2026-01-15")
    res = optimize_slots(
        campus=campus,
        forecast=fc,
        protocol_id="ritux",
        origin_node="orig_garage",
        constraints=PatientConstraints("port_chest", raynauds=True, oxaliplatin=False),
    )
    assert res["recommended"] is not None
    rec = res["recommended"]
    assert rec["exit_building_min"] <= fc.dusk_cliff_min + 20
    assert rec["hold_min"] >= 4
    assert rec["access_start_min"] > rec["alcove_start_min"]


def test_ics_export_contains_four_vevents_and_alarms():
    campus = get_campus("northwood_msp")
    fc = get_offline_forecast(campus.id, "2026-01-15")
    res = optimize_slots(campus, fc, "folfox", "orig_garage", PatientConstraints("port_chest"))
    ics = build_visit_ics(
        date_iso="2026-01-15",
        campus_name=campus.name,
        alcove_name=campus.hold_alcove_name,
        protocol_name=res["protocol"]["name"],
        patient_label="CS-412",
        slot=res["recommended"],
        origin_label="West Deck",
        tz_id=campus.timezone,
    )
    assert ics.startswith("BEGIN:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") == 4
    assert ics.count("BEGIN:VALARM") == 4
    assert "END:VCALENDAR" in ics


def test_front_advisory_flags_late_afternoon_appointments():
    campus = get_campus("northwood_msp")
    base = get_offline_forecast(campus.id, "2026-01-15")
    front = apply_scenario(base, "front_early_90")
    appts = [
        {
            "id": 99,
            "patient_code": "CS-999",
            "bay": "C-08",
            "status": "scheduled",
            "origin_node": "orig_surface",
            "access_type": "piv_fragile",
            "arrive_min": 840,
            "hold_min": 6,
            "exit_min": 1030,
            "raynauds": True,
            "oxaliplatin": True,
            "mobility_assist": False,
            "calibrated_offset_min": 0.0,
        }
    ]
    advs = evaluate_front_advisories(campus, front, appts)
    assert len(advs) == 1
    assert advs[0]["severity"] == "high"
