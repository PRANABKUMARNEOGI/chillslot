"""RFC 5545 .ics calendar invite and CSV schedule exporters."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any


def _ical_escape(text: str) -> str:
    return (
        str(text)
        .replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def _fmt_local_dt(date_iso: str, minute_of_day: int) -> str:
    clean = date_iso.replace("-", "")
    m = max(0, min(23 * 60 + 59, int(minute_of_day)))
    return f"{clean}T{m // 60:02d}{m % 60:02d}00"


def _fold_line(line: str, limit: int = 74) -> str:
    if len(line.encode("utf-8")) <= limit:
        return line
    parts: list[str] = []
    cur = line
    while len(cur.encode("utf-8")) > limit:
        parts.append(cur[:limit])
        cur = " " + cur[limit:]
    parts.append(cur)
    return "\r\n".join(parts)


def build_visit_ics(
    date_iso: str,
    campus_name: str,
    alcove_name: str,
    protocol_name: str,
    patient_label: str,
    slot: dict[str, Any],
    origin_label: str,
    tz_id: str = "America/Chicago",
) -> str:
    """Create a multi-event RFC 5545 calendar file for the entire thermal-buffered infusion visit."""
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uid_base = uuid.uuid4().hex[:12]

    events = [
        {
            "uid": f"chillslot-leave-{uid_base}@chillslot.local",
            "start": slot["leave_home_min"],
            "end": slot["arrive_origin_min"],
            "summary": f"Leave for Infusion ({origin_label})",
            "location": campus_name,
            "description": (
                f"Patient: {patient_label}\n"
                f"Pre-warm cabin and mittens 10 min before stepping out.\n"
                f"Target arrival temp: {slot['arrival_temp_c']}°C (feels {slot['arrival_apparent_c']}°C).\n"
                f"Route: {slot['route_profile']}"
            ),
            "alarm_min": -15,
        },
        {
            "uid": f"chillslot-hold-{uid_base}@chillslot.local",
            "start": slot["alcove_start_min"],
            "end": slot["lab_start_min"],
            "summary": f"Thermal Buffer Hold ({slot['hold_min']} min) — {alcove_name}",
            "location": f"{campus_name} — {alcove_name}",
            "description": (
                f"Seated warm-up before lab draw / line access so veins dilate and port pocket relaxes.\n"
                f"Remove wet gloves/coat once indoors. Hold {slot['hold_min']} min."
            ),
            "alarm_min": -5,
        },
        {
            "uid": f"chillslot-chair-{uid_base}@chillslot.local",
            "start": slot["lab_start_min"],
            "end": slot["infusion_end_min"],
            "summary": f"Oncology Infusion — {protocol_name}",
            "location": campus_name,
            "description": (
                f"Lab check-in {slot['lab_start_hhmm']}, chair start {slot['infusion_start_hhmm']}, "
                f"completion {slot['infusion_end_hhmm']}.\n"
                f"Dusk cliff exit margin: {slot['dusk_margin_min']} min."
            ),
            "alarm_min": -5,
        },
        {
            "uid": f"chillslot-exit-{uid_base}@chillslot.local",
            "start": slot["exit_building_min"],
            "end": slot["reach_vehicle_min"] + 10,
            "summary": "Exit Before Evening Chill Drop",
            "location": f"{campus_name} — {origin_label}",
            "description": (
                f"Target building exit {slot['exit_building_hhmm']} (feels {slot['exit_apparent_c']}°C, "
                f"black-ice risk: {slot['exit_black_ice']}).\n"
                f"Layer scarf/mittens inside warm lobby before crossing doors."
            ),
            "alarm_min": -10,
        },
    ]

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ChillSlot//Winter Infusion Timing Engine//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ical_escape('ChillSlot Visit — ' + patient_label)}",
        f"X-WR-TIMEZONE:{tz_id}",
    ]
    for ev in events:
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{ev['uid']}",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART:{_fmt_local_dt(date_iso, int(ev['start']))}",
            f"DTEND:{_fmt_local_dt(date_iso, int(ev['end']))}",
            f"SUMMARY:{_ical_escape(ev['summary'])}",
            f"LOCATION:{_ical_escape(ev['location'])}",
            f"DESCRIPTION:{_ical_escape(ev['description'])}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"TRIGGER:PT{abs(int(ev['alarm_min']))}M" if ev["alarm_min"] > 0 else f"TRIGGER:-PT{abs(int(ev['alarm_min']))}M",
            f"DESCRIPTION:{_ical_escape(ev['summary'])}",
            "END:VALARM",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_line(ln) for ln in lines) + "\r\n"


def appointments_to_csv(appointments: list[dict[str, Any]]) -> str:
    """Export clinic board schedule as CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "date", "campus_id", "bay", "patient_code", "protocol_id",
        "access_type", "origin_node", "arrive_hhmm", "hold_min", "access_hhmm",
        "exit_hhmm", "status", "raynauds", "oxaliplatin", "mobility_assist",
        "calibrated_offset_min", "notes",
    ])
    for a in appointments:
        writer.writerow([
            a["id"], a["clinic_date"], a["campus_id"], a["bay"], a["patient_code"],
            a["protocol_id"], a["access_type"], a["origin_node"], a["arrive_hhmm"],
            a["hold_min"], a["access_hhmm"], a["exit_hhmm"], a["status"],
            int(bool(a["raynauds"])), int(bool(a["oxaliplatin"])),
            int(bool(a["mobility_assist"])), a.get("calibrated_offset_min", 0.0),
            a.get("notes", ""),
        ])
    return buf.getvalue()
