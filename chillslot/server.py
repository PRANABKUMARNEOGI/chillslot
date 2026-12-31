"""Zero-dependency HTTP REST API & static file server for ChillSlot."""

from __future__ import annotations

import json
import mimetypes
import re
import time
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from chillslot import __version__
from chillslot.campuses import CAMPUSES, DEFAULT_CAMPUS_ID, get_campus
from chillslot.config import DB_PATH, DEFAULT_HOST, DEFAULT_PORT, PROTOCOLS, STATIC_DIR
from chillslot.db import ChillSlotDB
from chillslot.ics import appointments_to_csv, build_visit_ics
from chillslot.physiology import ACCESS_PROFILES, PatientConstraints
from chillslot.routing import ROUTE_PROFILES, compare_routes, find_route
from chillslot.scheduler import evaluate_front_advisories, optimize_slots
from chillslot.weather import (
    WeatherForecast,
    apply_scenario,
    fetch_open_meteo,
    get_offline_forecast,
)

# Light in-memory cache so repeated slider drags don't hammer Open-Meteo
_WEATHER_CACHE: dict[tuple[str, str], tuple[float, WeatherForecast]] = {}
_CACHE_TTL_S = 600.0


def get_forecast(
    campus_id: str,
    target_date: str | None = None,
    scenario: str = "baseline",
    mode: str = "auto",
) -> WeatherForecast:
    campus = get_campus(campus_id)
    dt_str = target_date or date.today().isoformat()
    base: WeatherForecast | None = None

    if mode != "offline":
        cache_key = (campus.id, dt_str)
        cached = _WEATHER_CACHE.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < _CACHE_TTL_S:
            base = cached[1]
        else:
            live = fetch_open_meteo(campus.id, campus.lat, campus.lon, campus.timezone, dt_str, timeout_s=3.0)
            if live is not None:
                # Only treat live fetch as winter-informative when caller explicitly picks "live"
                # OR current local temp actually drops below ~12°C. Always cache live result cleanly.
                _WEATHER_CACHE[cache_key] = (time.monotonic(), live)
                base = live
    if base is None:
        base = get_offline_forecast(campus.id, dt_str)
    return apply_scenario(base, scenario)


def _bool_q(qs: dict[str, list[str]], key: str, default: bool = False) -> bool:
    raw = qs.get(key, [None])[0]
    if raw is None:
        return default
    return raw.lower() in ("1", "true", "yes", "on")


def _int_q(qs: dict[str, list[str]], key: str, default: int) -> int:
    raw = qs.get(key, [None])[0]
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _float_q(qs: dict[str, list[str]], key: str, default: float) -> float:
    raw = qs.get(key, [None])[0]
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def make_handler(db: ChillSlotDB, static_dir: Path = STATIC_DIR):
    class ChillSlotHandler(BaseHTTPRequestHandler):
        server_version = f"ChillSlot/{__version__}"

        def log_message(self, fmt: str, *args: Any) -> None:
            # Quiet standard stderr access noise in tests; keep concise format
            pass

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, text: str, content_type: str, filename: str | None = None, status: int = 200) -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_static(self, req_path: str) -> None:
            rel = "index.html" if req_path in ("/", "") else req_path.lstrip("/")
            # Prevent directory traversal
            target = (static_dir / rel).resolve()
            if not str(target).startswith(str(static_dir.resolve())) or not target.is_file():
                # SPA fallback for clean paths
                if "." not in Path(rel).name:
                    target = (static_dir / "index.html").resolve()
                else:
                    self._send_json({"error": "Not found"}, 404)
                    return
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8" if (mime or "").startswith(("text/", "application/javascript", "application/json", "image/svg")) else (mime or "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            try:
                if path == "/api/health":
                    self._send_json({"status": "ok", "version": __version__})
                    return

                if path == "/api/bootstrap":
                    self._send_json({
                        "version": __version__,
                        "default_campus_id": DEFAULT_CAMPUS_ID,
                        "today": date.today().isoformat(),
                        "campuses": [c.to_dict(include_graph=True) for c in CAMPUSES.values()],
                        "protocols": [
                            {
                                "id": p.id, "code": p.code, "name": p.name,
                                "chair_min": p.chair_min, "lab_lead_min": p.lab_lead_min,
                                "premed_min": p.premed_min, "pharmacy_exit_min": p.pharmacy_exit_min,
                                "default_oxaliplatin": p.default_oxaliplatin, "notes": p.notes,
                            }
                            for p in PROTOCOLS.values()
                        ],
                        "access_profiles": [
                            {
                                "id": a.id, "label": a.label, "short_label": a.short_label,
                                "sensitivity_mult": a.sensitivity_mult,
                                "base_rewarm_tau_min": a.base_rewarm_tau_min,
                                "door_tug_weight": a.door_tug_weight,
                                "notes": a.notes,
                            }
                            for a in ACCESS_PROFILES.values()
                        ],
                        "route_profiles": list(ROUTE_PROFILES.values()),
                        "patients": db.list_patients(),
                    })
                    return

                if path == "/api/weather":
                    campus_id = qs.get("campus", [DEFAULT_CAMPUS_ID])[0]
                    target_date = qs.get("date", [date.today().isoformat()])[0]
                    scenario = qs.get("scenario", ["baseline"])[0]
                    mode = qs.get("weather_mode", ["offline"])[0]
                    fc = get_forecast(campus_id, target_date, scenario, mode)
                    self._send_json(fc.to_dict())
                    return

                if path == "/api/schedule":
                    campus_id = qs.get("campus", [DEFAULT_CAMPUS_ID])[0]
                    campus = get_campus(campus_id)
                    target_date = qs.get("date", [date.today().isoformat()])[0]
                    scenario = qs.get("scenario", ["baseline"])[0]
                    weather_mode = qs.get("weather_mode", ["offline"])[0]
                    protocol_id = qs.get("protocol", ["folfox"])[0]
                    origin = qs.get("origin", [campus.default_origin])[0]
                    access_type = qs.get("access_type", ["port_chest"])[0]
                    route_profile = qs.get("route_profile", ["lowest_exposure"])[0]
                    commute_min = _int_q(qs, "commute_min", 25)
                    include_pharmacy = _bool_q(qs, "include_pharmacy", True)
                    patient_code = qs.get("patient_code", [""])[0].strip()
                    cal_offset = _float_q(qs, "calibrated_offset_min", 0.0)
                    if patient_code:
                        pt = db.get_patient(patient_code)
                        if pt:
                            cal_offset = float(pt["calibrated_offset_min"])
                    chair_override = qs.get("chair_min", [None])[0]
                    chair_override_int = int(chair_override) if chair_override and chair_override.isdigit() else None

                    constraints = PatientConstraints(
                        access_type=access_type,
                        raynauds=_bool_q(qs, "raynauds", False),
                        oxaliplatin=_bool_q(qs, "oxaliplatin", False),
                        mobility_assist=_bool_q(qs, "mobility_assist", False),
                        calibrated_offset_min=cal_offset,
                    )
                    fc = get_forecast(campus.id, target_date, scenario, weather_mode)
                    result = optimize_slots(
                        campus=campus,
                        forecast=fc,
                        protocol_id=protocol_id,
                        origin_node=origin,
                        constraints=constraints,
                        commute_min=commute_min,
                        route_profile=route_profile,
                        include_pharmacy=include_pharmacy,
                        chair_duration_override_min=chair_override_int,
                    )
                    result["patient_offset_applied"] = cal_offset
                    self._send_json(result)
                    return

                if path == "/api/route":
                    campus_id = qs.get("campus", [DEFAULT_CAMPUS_ID])[0]
                    campus = get_campus(campus_id)
                    origin = qs.get("origin", [campus.default_origin])[0]
                    dest = qs.get("destination", [campus.default_destination])[0]
                    target_date = qs.get("date", [date.today().isoformat()])[0]
                    scenario = qs.get("scenario", ["baseline"])[0]
                    weather_mode = qs.get("weather_mode", ["offline"])[0]
                    hour_min = _int_q(qs, "minute", 9 * 60 + 30)
                    step_free = _bool_q(qs, "step_free", False)
                    fc = get_forecast(campus.id, target_date, scenario, weather_mode)
                    wx = fc.at_minute(hour_min)
                    routes = compare_routes(
                        campus, origin, dest,
                        outdoor_apparent_c=wx.apparent_temp_c,
                        black_ice_risk=wx.black_ice_risk,
                        step_free_only=step_free,
                    )
                    self._send_json({
                        "campus": campus.to_dict(include_graph=True),
                        "weather_at_walk": wx.to_dict(),
                        "forecast_source": fc.source_label,
                        "routes": [r.to_dict() for r in routes],
                    })
                    return

                if path == "/api/appointments":
                    campus_id = qs.get("campus", [DEFAULT_CAMPUS_ID])[0]
                    clinic_date = qs.get("date", [date.today().isoformat()])[0]
                    scenario = qs.get("scenario", ["baseline"])[0]
                    weather_mode = qs.get("weather_mode", ["offline"])[0]
                    campus = get_campus(campus_id)
                    appts = db.list_appointments(campus_id=campus_id, clinic_date=clinic_date)
                    fc = get_forecast(campus.id, clinic_date, scenario, weather_mode)
                    advisories = evaluate_front_advisories(campus, fc, appts)
                    self._send_json({
                        "campus_id": campus_id,
                        "date": clinic_date,
                        "forecast": fc.to_dict(),
                        "appointments": appts,
                        "advisories": advisories,
                    })
                    return

                if path == "/api/appointments/export.csv":
                    campus_id = qs.get("campus", [None])[0]
                    clinic_date = qs.get("date", [date.today().isoformat()])[0]
                    appts = db.list_appointments(campus_id=campus_id, clinic_date=clinic_date)
                    csv_text = appointments_to_csv(appts)
                    self._send_text(csv_text, "text/csv", filename=f"chillslot-{clinic_date}.csv")
                    return

                if path == "/api/observations":
                    pt = qs.get("patient_code", [None])[0]
                    self._send_json({
                        "patients": db.list_patients(),
                        "observations": db.list_observations(patient_code=pt),
                    })
                    return

                if path.startswith("/api/"):
                    self._send_json({"error": f"Unknown API endpoint: {path}"}, 404)
                    return

                self._serve_static(path)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 500)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()

                if path == "/api/appointments":
                    created = db.create_appointment(body)
                    self._send_json(created, 201)
                    return

                m_shift = re.fullmatch(r"/api/appointments/(\d+)/shift", path)
                if m_shift:
                    appt_id = int(m_shift.group(1))
                    delta = int(body.get("delta_min", 0))
                    new_hold = body.get("new_hold_min")
                    updated = db.shift_appointment(appt_id, delta, int(new_hold) if new_hold is not None else None)
                    if not updated:
                        self._send_json({"error": "Appointment not found"}, 404)
                        return
                    self._send_json(updated)
                    return

                if path == "/api/appointments/apply-advisories":
                    items = body.get("advisories", [])
                    updated_list: list[dict[str, Any]] = []
                    for adv in items:
                        aid = int(adv["appointment_id"])
                        shift = int(adv.get("suggested_shift_min", 0))
                        new_hold = adv.get("recommended_hold_min")
                        res = db.shift_appointment(aid, shift, int(new_hold) if new_hold is not None else None)
                        if res:
                            updated_list.append(res)
                    self._send_json({"updated": updated_list, "count": len(updated_list)})
                    return

                if path == "/api/observations":
                    res = db.record_observation(body)
                    self._send_json(res, 201)
                    return

                if path == "/api/export/ics":
                    campus = get_campus(body.get("campus_id", DEFAULT_CAMPUS_ID))
                    date_iso = str(body.get("date") or date.today().isoformat())
                    slot = body["slot"]
                    origin_node = body.get("origin_node", campus.default_origin)
                    nodes = campus.node_map()
                    origin_label = nodes[origin_node].short_label if origin_node in nodes else origin_node
                    proto_name = str(body.get("protocol_name") or "Infusion Session")
                    patient_label = str(body.get("patient_label") or "Clinic Patient")
                    ics_text = build_visit_ics(
                        date_iso=date_iso,
                        campus_name=campus.name,
                        alcove_name=campus.hold_alcove_name,
                        protocol_name=proto_name,
                        patient_label=patient_label,
                        slot=slot,
                        origin_label=origin_label,
                        tz_id=campus.timezone,
                    )
                    self._send_text(ics_text, "text/calendar", filename=f"chillslot-{date_iso}.ics")
                    return

                self._send_json({"error": f"Unknown API endpoint: {path}"}, 404)
            except KeyError as exc:
                self._send_json({"error": str(exc)}, 400)
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": f"Invalid request: {exc}"}, 400)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 500)

        def do_PATCH(self) -> None:
            parsed = urlparse(self.path)
            m = re.fullmatch(r"/api/appointments/(\d+)", parsed.path)
            if not m:
                self._send_json({"error": "Not found"}, 404)
                return
            try:
                body = self._read_json_body()
                updated = db.update_appointment(int(m.group(1)), body)
                if not updated:
                    self._send_json({"error": "Appointment not found or no valid fields"}, 404)
                    return
                self._send_json(updated)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            m = re.fullmatch(r"/api/appointments/(\d+)", parsed.path)
            if not m:
                self._send_json({"error": "Not found"}, 404)
                return
            ok = db.delete_appointment(int(m.group(1)))
            if not ok:
                self._send_json({"error": "Appointment not found"}, 404)
                return
            self._send_json({"deleted": True})

    return ChillSlotHandler


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    db_path: Path | str = DB_PATH,
    seed: bool = True,
) -> ThreadingHTTPServer:
    db = ChillSlotDB(db_path)
    if seed:
        db.seed_if_empty()
    handler = make_handler(db)
    return ThreadingHTTPServer((host, port), handler)


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, db_path: Path | str = DB_PATH) -> None:
    srv = create_server(host=host, port=port, db_path=db_path, seed=True)
    print(f"ChillSlot v{__version__} listening on http://{host}:{port} (db: {db_path})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down ChillSlot.")
    finally:
        srv.server_close()
