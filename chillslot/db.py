"""SQLite persistence layer for appointments, patient calibration offsets, and access logs."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from chillslot.calibration import ObservationInput, compute_calibration_update
from chillslot.config import DB_PATH
from chillslot.scheduler import fmt_hhmm

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS patients (
    patient_code TEXT PRIMARY KEY,
    display_label TEXT NOT NULL,
    access_type TEXT NOT NULL,
    raynauds INTEGER NOT NULL DEFAULT 0,
    oxaliplatin INTEGER NOT NULL DEFAULT 0,
    mobility_assist INTEGER NOT NULL DEFAULT 0,
    default_origin TEXT NOT NULL DEFAULT 'orig_garage',
    calibrated_offset_min REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clinic_date TEXT NOT NULL,
    campus_id TEXT NOT NULL,
    bay TEXT NOT NULL,
    patient_code TEXT NOT NULL,
    protocol_id TEXT NOT NULL,
    access_type TEXT NOT NULL,
    origin_node TEXT NOT NULL,
    arrive_min INTEGER NOT NULL,
    hold_min INTEGER NOT NULL,
    access_min INTEGER NOT NULL,
    exit_min INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled',
    raynauds INTEGER NOT NULL DEFAULT 0,
    oxaliplatin INTEGER NOT NULL DEFAULT 0,
    mobility_assist INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (patient_code) REFERENCES patients(patient_code)
);

CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_code TEXT NOT NULL,
    appointment_id INTEGER,
    campus_id TEXT NOT NULL,
    observed_date TEXT NOT NULL,
    outdoor_apparent_c REAL NOT NULL,
    predicted_hold_min INTEGER NOT NULL,
    observed_warmup_min INTEGER NOT NULL,
    first_stick_success INTEGER NOT NULL,
    blanching_seen INTEGER NOT NULL,
    door_tug_reported INTEGER NOT NULL,
    previous_offset_min REAL NOT NULL,
    new_offset_min REAL NOT NULL,
    rationale TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (patient_code) REFERENCES patients(patient_code)
);

CREATE INDEX IF NOT EXISTS idx_appt_date_campus ON appointments(clinic_date, campus_id);
CREATE INDEX IF NOT EXISTS idx_obs_patient ON observations(patient_code, created_at DESC);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class ChillSlotDB:
    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def seed_if_empty(self, clinic_date: str | None = None) -> int:
        """Populate realistic, ordinary clinic records if database has no appointments yet."""
        today = clinic_date or date.today().isoformat()
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
            if count > 0:
                return 0
            now = _now_iso()

            patients = [
                ("CS-412", "H. Lindstrom", "port_chest", 1, 1, 0, "orig_garage", 2.5),
                ("CS-418", "R. Kowalski", "piv_fragile", 1, 0, 0, "orig_surface", 4.0),
                ("CS-425", "P. Deshmukh", "port_chest", 0, 1, 0, "orig_canopy", 0.5),
                ("CS-431", "D. Okafor", "picc", 0, 0, 1, "orig_canopy", 1.5),
                ("CS-437", "M. Gagnon", "port_chest", 0, 0, 0, "orig_surface", -0.5),
                ("CS-444", "S. Watanabe", "piv_standard", 0, 0, 0, "orig_transit", 0.0),
                ("CS-450", "B. Alvarez", "picc", 1, 1, 0, "orig_garage", 3.0),
                ("CS-459", "T. Halvorsen", "piv_fragile", 0, 0, 0, "orig_surface", 1.0),
            ]
            conn.executemany(
                """
                INSERT INTO patients
                  (patient_code, display_label, access_type, raynauds, oxaliplatin,
                   mobility_assist, default_origin, calibrated_offset_min, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [(p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7], now) for p in patients],
            )

            # Seed today's clinic day across Northwood (MSP), plus a couple on Harbourview & Merrimack
            appointments = [
                (today, "northwood_msp", "C-01", "CS-412", "folfox", "port_chest", "orig_garage",
                 540, 13, 577, 762, "ready_for_access", 1, 1, 0, "Uses heated Tunnel T1; blanket warmer requested."),
                (today, "northwood_msp", "C-02", "CS-418", "carbo_taxol", "piv_fragile", "orig_surface",
                 570, 16, 616, 866, "warm_hold", 1, 0, 0, "Surface lot arrival — mittens pre-warmed; fragile dorsal hand veins."),
                (today, "northwood_msp", "C-03", "CS-425", "folfox", "port_chest", "orig_canopy",
                 615, 10, 649, 834, "infusing", 0, 1, 0, "Daughter drives canopy pull-through; room-temp water ready."),
                (today, "northwood_msp", "C-04", "CS-431", "ritux", "picc", "orig_canopy",
                 510, 11, 546, 831, "infusing", 0, 0, 1, "Wheelchair escort from revolving door; long bay day."),
                (today, "northwood_msp", "C-05", "CS-437", "gem_abrax", "port_chest", "orig_surface",
                 780, 10, 814, 929, "in_transit", 0, 0, 0, "Afternoon slot — watch dusk drop if delayed."),
                (today, "northwood_msp", "C-06", "CS-444", "flush_labs", "piv_standard", "orig_transit",
                 690, 8, 703, 728, "discharge_watch", 0, 0, 0, "Bus shelter route; quick port check."),
                (today, "northwood_msp", "C-07", "CS-450", "folfox", "picc", "orig_garage",
                 810, 12, 846, 1031, "scheduled", 1, 1, 0, "Late start — recommend moving earlier if cold front advances."),
                (today, "harbourview_yyz", "E-01", "CS-418", "gem_abrax", "piv_fragile", "orig_surface",
                 600, 15, 639, 754, "warm_hold", 1, 0, 0, "High lake-effect humidity today."),
                (today, "harbourview_yyz", "E-02", "CS-450", "folfox", "picc", "orig_garage",
                 750, 13, 787, 972, "scheduled", 1, 1, 0, "PATH concourse underground entry."),
                (today, "merrimack_bos", "2B-1", "CS-459", "pem_carbo", "piv_fragile", "orig_surface",
                 780, 12, 811, 906, "scheduled", 0, 0, 0, "Early coastal sunset 16:27 — monitor exit time."),
            ]
            conn.executemany(
                """
                INSERT INTO appointments
                  (clinic_date, campus_id, bay, patient_code, protocol_id, access_type, origin_node,
                   arrive_min, hold_min, access_min, exit_min, status, raynauds, oxaliplatin,
                   mobility_assist, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [(*a, now, now) for a in appointments],
            )

            # Seed a few historical access calibration observations
            observations = [
                ("CS-412", None, "northwood_msp", "2026-12-16", -14.2, 11, 14, 1, 0, 1, 0.0, 1.1,
                 "EMA(α=0.35): prev +0.0m, obs−pred residual +3m · flag route for auto-sliding doors → +1.1m offset",
                 "Heavy north pull door tugged left port pocket; switched patient to Tunnel T1.", now),
                ("CS-412", None, "northwood_msp", "2026-12-23", -11.8, 12, 16, 0, 1, 0, 1.1, 2.5,
                 "EMA(α=0.35): prev +1.1m, obs−pred residual +4m · +3.0 min (missed first stick), +2.0 min (peripheral blanching observed) → +2.5m offset",
                 "Patient came straight to chair after 5 min; needed extra warm pack.", now),
                ("CS-418", None, "northwood_msp", "2026-12-19", -8.5, 13, 18, 0, 1, 0, 1.5, 4.0,
                 "EMA(α=0.35): prev +1.5m, obs−pred residual +5m · +3.0 min (missed first stick), +2.0 min (peripheral blanching observed) → +4.0m offset",
                 "Raynaud's flare on surface-lot walk; extended seated hold now mandatory.", now),
                ("CS-450", None, "northwood_msp", "2026-12-22", -9.0, 10, 13, 1, 1, 0, 2.0, 3.0,
                 "EMA(α=0.35): prev +2.0m, obs−pred residual +3m · +2.0 min (peripheral blanching observed) → +3.0m offset",
                 "Second visit smooth after 13 min warm alcove hold.", now),
            ]
            conn.executemany(
                """
                INSERT INTO observations
                  (patient_code, appointment_id, campus_id, observed_date, outdoor_apparent_c,
                   predicted_hold_min, observed_warmup_min, first_stick_success, blanching_seen,
                   door_tug_reported, previous_offset_min, new_offset_min, rationale, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                observations,
            )
            return len(appointments)

    def _hydrate_appt(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["arrive_hhmm"] = fmt_hhmm(d["arrive_min"])
        d["access_hhmm"] = fmt_hhmm(d["access_min"])
        d["exit_hhmm"] = fmt_hhmm(d["exit_min"])
        d["raynauds"] = bool(d["raynauds"])
        d["oxaliplatin"] = bool(d["oxaliplatin"])
        d["mobility_assist"] = bool(d["mobility_assist"])
        return d

    def list_patients(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM patients ORDER BY patient_code ASC").fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["raynauds"] = bool(d["raynauds"])
            d["oxaliplatin"] = bool(d["oxaliplatin"])
            d["mobility_assist"] = bool(d["mobility_assist"])
            out.append(d)
        return out

    def get_patient(self, patient_code: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM patients WHERE patient_code = ?", (patient_code,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["raynauds"] = bool(d["raynauds"])
        d["oxaliplatin"] = bool(d["oxaliplatin"])
        d["mobility_assist"] = bool(d["mobility_assist"])
        return d

    def list_appointments(self, campus_id: str | None = None, clinic_date: str | None = None) -> list[dict[str, Any]]:
        sql = """
            SELECT a.*, p.display_label AS patient_label, p.calibrated_offset_min
            FROM appointments a
            JOIN patients p ON p.patient_code = a.patient_code
            WHERE 1=1
        """
        params: list[Any] = []
        if campus_id:
            sql += " AND a.campus_id = ?"
            params.append(campus_id)
        if clinic_date:
            sql += " AND a.clinic_date = ?"
            params.append(clinic_date)
        sql += " ORDER BY a.arrive_min ASC, a.bay ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._hydrate_appt(r) for r in rows]

    def create_appointment(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        patient_code = str(payload.get("patient_code") or "CS-NEW").strip().upper()
        display_label = str(payload.get("patient_label") or patient_code).strip()
        access_type = str(payload.get("access_type") or "port_chest")
        origin_node = str(payload.get("origin_node") or "orig_garage")
        raynauds = 1 if payload.get("raynauds") else 0
        oxaliplatin = 1 if payload.get("oxaliplatin") else 0
        mobility_assist = 1 if payload.get("mobility_assist") else 0

        with self._connect() as conn:
            existing = conn.execute("SELECT patient_code FROM patients WHERE patient_code = ?", (patient_code,)).fetchone()
            if not existing:
                conn.execute(
                    """
                    INSERT INTO patients
                      (patient_code, display_label, access_type, raynauds, oxaliplatin,
                       mobility_assist, default_origin, calibrated_offset_min, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, ?)
                    """,
                    (patient_code, display_label, access_type, raynauds, oxaliplatin, mobility_assist, origin_node, now),
                )

            cur = conn.execute(
                """
                INSERT INTO appointments
                  (clinic_date, campus_id, bay, patient_code, protocol_id, access_type, origin_node,
                   arrive_min, hold_min, access_min, exit_min, status, raynauds, oxaliplatin,
                   mobility_assist, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload.get("clinic_date") or date.today().isoformat()),
                    str(payload.get("campus_id") or "northwood_msp"),
                    str(payload.get("bay") or "C-08"),
                    patient_code,
                    str(payload.get("protocol_id") or "folfox"),
                    access_type,
                    origin_node,
                    int(payload["arrive_min"]),
                    int(payload["hold_min"]),
                    int(payload["access_min"]),
                    int(payload["exit_min"]),
                    str(payload.get("status") or "scheduled"),
                    raynauds,
                    oxaliplatin,
                    mobility_assist,
                    str(payload.get("notes") or ""),
                    now,
                    now,
                ),
            )
            appt_id = cur.lastrowid
            row = conn.execute(
                """
                SELECT a.*, p.display_label AS patient_label, p.calibrated_offset_min
                FROM appointments a
                JOIN patients p ON p.patient_code = a.patient_code
                WHERE a.id = ?
                """,
                (appt_id,),
            ).fetchone()
        return self._hydrate_appt(row)

    def update_appointment(self, appt_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
        allowed_fields = {
            "bay", "status", "hold_min", "arrive_min", "access_min", "exit_min",
            "origin_node", "notes",
        }
        updates: list[str] = []
        values: list[Any] = []
        for k, v in patch.items():
            if k in allowed_fields:
                updates.append(f"{k} = ?")
                values.append(v)
        if not updates:
            return None
        updates.append("updated_at = ?")
        values.append(_now_iso())
        values.append(appt_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE appointments SET {', '.join(updates)} WHERE id = ?", values)
            row = conn.execute(
                """
                SELECT a.*, p.display_label AS patient_label, p.calibrated_offset_min
                FROM appointments a
                JOIN patients p ON p.patient_code = a.patient_code
                WHERE a.id = ?
                """,
                (appt_id,),
            ).fetchone()
        return self._hydrate_appt(row) if row else None

    def delete_appointment(self, appt_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM appointments WHERE id = ?", (appt_id,))
            return cur.rowcount > 0

    def shift_appointment(self, appt_id: int, delta_min: int, new_hold_min: int | None = None) -> dict[str, Any] | None:
        with self._connect() as conn:
            cur_row = conn.execute("SELECT * FROM appointments WHERE id = ?", (appt_id,)).fetchone()
            if not cur_row:
                return None
            arrive = max(7 * 60 + 30, int(cur_row["arrive_min"]) + delta_min)
            old_hold = int(cur_row["hold_min"])
            hold = int(new_hold_min) if new_hold_min is not None else old_hold
            hold_diff = hold - old_hold
            access = max(arrive + hold, int(cur_row["access_min"]) + delta_min + hold_diff)
            exit_m = max(access + 20, int(cur_row["exit_min"]) + delta_min + hold_diff)
            conn.execute(
                """
                UPDATE appointments
                SET arrive_min = ?, hold_min = ?, access_min = ?, exit_min = ?, updated_at = ?
                WHERE id = ?
                """,
                (arrive, hold, access, exit_m, _now_iso(), appt_id),
            )
            row = conn.execute(
                """
                SELECT a.*, p.display_label AS patient_label, p.calibrated_offset_min
                FROM appointments a
                JOIN patients p ON p.patient_code = a.patient_code
                WHERE a.id = ?
                """,
                (appt_id,),
            ).fetchone()
        return self._hydrate_appt(row) if row else None

    def record_observation(self, payload: dict[str, Any]) -> dict[str, Any]:
        patient_code = str(payload["patient_code"]).strip().upper()
        with self._connect() as conn:
            prow = conn.execute("SELECT * FROM patients WHERE patient_code = ?", (patient_code,)).fetchone()
            if not prow:
                raise KeyError(f"Unknown patient_code: {patient_code}")
            prev_offset = float(prow["calibrated_offset_min"])
            obs_input = ObservationInput(
                predicted_hold_min=int(payload["predicted_hold_min"]),
                observed_warmup_min=int(payload["observed_warmup_min"]),
                first_stick_success=bool(payload.get("first_stick_success", True)),
                blanching_seen=bool(payload.get("blanching_seen", False)),
                door_tug_reported=bool(payload.get("door_tug_reported", False)),
                outdoor_apparent_c=float(payload.get("outdoor_apparent_c", -6.0)),
            )
            cal = compute_calibration_update(prev_offset, obs_input)
            now = _now_iso()
            conn.execute(
                "UPDATE patients SET calibrated_offset_min = ?, updated_at = ? WHERE patient_code = ?",
                (cal.new_offset_min, now, patient_code),
            )
            cur = conn.execute(
                """
                INSERT INTO observations
                  (patient_code, appointment_id, campus_id, observed_date, outdoor_apparent_c,
                   predicted_hold_min, observed_warmup_min, first_stick_success, blanching_seen,
                   door_tug_reported, previous_offset_min, new_offset_min, rationale, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    patient_code,
                    payload.get("appointment_id"),
                    str(payload.get("campus_id") or "northwood_msp"),
                    str(payload.get("observed_date") or date.today().isoformat()),
                    obs_input.outdoor_apparent_c,
                    obs_input.predicted_hold_min,
                    obs_input.observed_warmup_min,
                    1 if obs_input.first_stick_success else 0,
                    1 if obs_input.blanching_seen else 0,
                    1 if obs_input.door_tug_reported else 0,
                    cal.previous_offset_min,
                    cal.new_offset_min,
                    cal.rationale,
                    str(payload.get("note") or ""),
                    now,
                ),
            )
            obs_row = conn.execute("SELECT * FROM observations WHERE id = ?", (cur.lastrowid,)).fetchone()
        res = dict(obs_row)
        res["first_stick_success"] = bool(res["first_stick_success"])
        res["blanching_seen"] = bool(res["blanching_seen"])
        res["door_tug_reported"] = bool(res["door_tug_reported"])
        return {"observation": res, "calibration": cal.to_dict()}

    def list_observations(self, patient_code: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        sql = """
            SELECT o.*, p.display_label AS patient_label
            FROM observations o
            JOIN patients p ON p.patient_code = o.patient_code
        """
        params: list[Any] = []
        if patient_code:
            sql += " WHERE o.patient_code = ?"
            params.append(patient_code)
        sql += " ORDER BY o.id DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["first_stick_success"] = bool(d["first_stick_success"])
            d["blanching_seen"] = bool(d["blanching_seen"])
            d["door_tug_reported"] = bool(d["door_tug_reported"])
            out.append(d)
        return out
