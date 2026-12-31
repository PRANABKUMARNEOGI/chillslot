# Architecture Overview

ChillSlot is intentionally compact and dependency-free:

- **Core engine** (`chillslot/weather.py`, `physiology.py`, `campuses.py`, `routing.py`, `scheduler.py`, `calibration.py`, `ics.py`): pure Python modules with zero I/O except optional Open-Meteo HTTP fetches in `weather.py`.
- **Persistence** (`chillslot/db.py`): SQLite database in WAL mode with three tables: `patients`, `appointments`, and `observations`.
- **HTTP server** (`chillslot/server.py`): `ThreadingHTTPServer` serving both `/api/*` JSON/CSV/ICS endpoints and static assets under `chillslot/static/`.
- **Web client** (`chillslot/static/`): Vanilla HTML5, CSS custom properties (daylight print palette), and modular ES6 JavaScript with hand-crafted SVG charts and corridor schematics.
- **CLI** (`chillslot/cli.py`): direct command-line access to planning, routing, front advisories, and `.ics` export.

## REST API Surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Service health and version |
| `GET` | `/api/bootstrap` | Campuses (with graphs), protocols, access/route profiles, patient profiles |
| `GET` | `/api/weather` | Hourly weather + dusk cliff for campus/date/scenario |
| `GET` | `/api/schedule` | Ranked round-trip infusion windows + rewarming curve + prep steps |
| `GET` | `/api/route` | Multi-profile corridor comparison for campus origin/destination/time |
| `GET` | `/api/appointments` | Clinic board rows + active weather-front advisories |
| `POST` | `/api/appointments` | Create/hold a new appointment on the clinic board |
| `PATCH` | `/api/appointments/:id` | Update bay status, hold minutes, or notes |
| `POST` | `/api/appointments/:id/shift` | Shift arrival/access/exit times and optionally update hold |
| `POST` | `/api/appointments/apply-advisories` | Apply weather-front recommendations in batch |
| `DELETE` | `/api/appointments/:id` | Remove an appointment |
| `GET` | `/api/appointments/export.csv` | Download clinic board as CSV |
| `GET` | `/api/observations` | Patient offsets and audit trail of logged access observations |
| `POST` | `/api/observations` | Record an observation and update patient buffer offset |
| `POST` | `/api/export/ics` | Generate RFC 5545 `.ics` visit invite with alarms |

## Campus Graph Schema

Nodes (`CampusNode`) declare `id`, `label`, `kind` (`origin`, `entry`, `corridor`, `hold`, `lab`, `infusion`, `pharmacy`), `level`, `x`/`y` schematic coordinates, `indoor`, `heated`, and `has_bench`.

Edges (`CampusEdge`) are bidirectional corridors carrying `distance_m`, `walk_sec`, `outdoor_sec`, `wind_exposure`, `ambient_offset_c`, `door_type`, `pull_force_n`, `step_free`, and `iced_surface_risk`.
