import json
import threading
import urllib.request
from pathlib import Path

from chillslot.calibration import ObservationInput, compute_calibration_update
from chillslot.db import ChillSlotDB
from chillslot.server import create_server


def test_calibration_ema_is_bounded_and_transparent():
    res = compute_calibration_update(
        previous_offset_min=1.0,
        obs=ObservationInput(
            predicted_hold_min=10,
            observed_warmup_min=15,
            first_stick_success=False,
            blanching_seen=True,
            door_tug_reported=True,
            outdoor_apparent_c=-8.0,
        ),
    )
    assert res.new_offset_min > 1.0
    assert res.new_offset_min <= 15.0
    assert "EMA(" in res.rationale
    assert "missed first stick" in res.rationale


def test_db_and_rest_api_roundtrip(tmp_path: Path):
    db_file = tmp_path / "test.db"
    srv = create_server(host="127.0.0.1", port=0, db_path=db_file, seed=True)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # Health & bootstrap
        health = json.loads(urllib.request.urlopen(f"{base}/api/health").read())
        assert health["status"] == "ok"

        boot = json.loads(urllib.request.urlopen(f"{base}/api/bootstrap").read())
        assert len(boot["campuses"]) == 3
        assert len(boot["patients"]) >= 5

        # Schedule endpoint
        sched = json.loads(
            urllib.request.urlopen(
                f"{base}/api/schedule?campus=northwood_msp&protocol=folfox&origin=orig_surface&weather_mode=offline"
            ).read()
        )
        assert sched["recommended"] is not None

        # Create appointment
        req = urllib.request.Request(
            f"{base}/api/appointments",
            data=json.dumps({
                "clinic_date": boot["today"],
                "campus_id": "northwood_msp",
                "bay": "C-08",
                "patient_code": "CS-901",
                "patient_label": "K. Nordin",
                "protocol_id": "folfox",
                "access_type": "port_chest",
                "origin_node": "orig_garage",
                "arrive_min": 600,
                "hold_min": 12,
                "access_min": 635,
                "exit_min": 820,
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        created = json.loads(urllib.request.urlopen(req).read())
        assert created["patient_code"] == "CS-901"

        # Record observation updates calibration offset
        obs_req = urllib.request.Request(
            f"{base}/api/observations",
            data=json.dumps({
                "patient_code": "CS-901",
                "predicted_hold_min": 12,
                "observed_warmup_min": 17,
                "first_stick_success": True,
                "blanching_seen": True,
                "door_tug_reported": False,
                "outdoor_apparent_c": -10.0,
                "note": "Initial winter calibration",
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        obs_res = json.loads(urllib.request.urlopen(obs_req).read())
        assert obs_res["calibration"]["new_offset_min"] > 0.0

        # Static index served cleanly
        html = urllib.request.urlopen(f"{base}/").read().decode("utf-8")
        assert "ChillSlot" in html
        assert "/js/app.js" in html

        # CSV export
        csv_text = urllib.request.urlopen(f"{base}/api/appointments/export.csv?campus=northwood_msp&date={boot['today']}").read().decode("utf-8")
        assert "CS-901" in csv_text

        # Delete appointment
        del_req = urllib.request.Request(f"{base}/api/appointments/{created['id']}", method="DELETE")
        del_res = json.loads(urllib.request.urlopen(del_req).read())
        assert del_res["deleted"] is True
    finally:
        srv.shutdown()
        srv.server_close()
