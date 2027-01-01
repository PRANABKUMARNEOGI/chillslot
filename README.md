# ❄️ ChillSlot

**Wintertime oncology infusion & clinic-commute timing engine.**

Most patient apps treat cold-induced pain, Raynaud's flares, and line-access problems as a symptom-logging problem or a bedside sensor problem. In winter clinics, the sharpest spikes often happen in the **transit-to-chair window**: stepping out of a heated car into a windy surface lot, pulling open a heavy manual exterior door with an implanted chest port, crossing a drafty glass skybridge, or leaving an infusion center right after the late-afternoon temperature drops.

ChillSlot treats thermal transition strain as a **scheduling and corridor-routing problem**.

It runs with **zero external runtime dependencies** (Python 3.11+ standard library, SQLite, vanilla HTML/CSS/JS, hand-crafted SVG diagrams).

## What It Does

- **Round-Trip Infusion Window Optimizer (`Slot Finder`)**: Scores every candidate arrival slot across the clinic day against hourly air temperature, wind chill, humidity-adjusted damp-cold apparent temperature, canopy drop-off hours, nurse shift handoff (`14:45–15:15`), black-ice risk, and the evening **dusk cliff**.
- **Thermal Buffer Hold Calculator**: Models the doorway thermal drop (e.g., heated car cabin → windy lot) and exponential peripheral rewarming inside a warm hold alcove before phlebotomy or port access. Accounts for access type (`Port-a-Cath`, `PICC`, `Fragile Peripheral IV`), Raynaud's history, and oxaliplatin cold dysesthesia.
- **Indoor Corridor & Door-Strain Router (`Corridor Map`)**: Weighted Dijkstra pathfinder across multi-level campus graphs (covered parking decks, surface lots, bus shelters, unheated skybridges, heated underground tunnels, warm hold alcoves, labs, bays, and discharge pharmacies). Tracks **outdoor exposure seconds**, **door hardware and pull force (Newtons)**, **step-free accessibility**, and **black-ice segments**.
- **Charge Nurse Readiness Board (`Clinic Board`)**: Live infusion bay tracker with status progression (`Scheduled → In Transit → Warm Hold → Cleared for Access → Infusing → Discharge Watch → Departed`), built-in hold countdown timers, and **weather-front advisories** that flag affected bays and apply buffer/shift updates directly to SQLite.
- **Transparent Calibration Log (`Calibration Log`)**: A 20-second structured nursing log (first-stick success, visible blanching, door-tug report, observed warm-up minutes) that adjusts a patient's future thermal buffer offset with an inspectable bounded EMA (`α = 0.35`).
- **Exports & Printout**: Downloads RFC 5545 **`.ics` calendar reminders** (separate alarms for leaving home, warm hold, chair window, and exit before dusk drop), **CSV clinic board schedules**, and a clean **one-page printable visit sheet**.
- **Real Forecast Support**: Uses Open-Meteo (no API key required) when switched to live mode, with explicit labeling and deterministic January climatology baselines for reproducible offline testing.



## 🚀 Quick Start

- Python **3.11** or higher

```bash
# Run the web interface and REST API (seeds realistic sample clinic day automatically)
python3 -m chillslot serve --port 8420
```

Open `http://localhost:8420` in your browser.

### CLI Usage

```bash
# Rank infusion windows for a Minneapolis winter day (FOLFOX + Raynaud's)
python3 -m chillslot plan --campus northwood_msp --protocol folfox --raynauds --oxaliplatin

# Export the recommended window as a multi-alarm .ics calendar file
python3 -m chillslot plan --campus harbourview_yyz --protocol carbo_taxol --export-ics visit.ics

# Compare indoor corridor paths and door pull forces
python3 -m chillslot route --campus northwood_msp --origin orig_surface --destination infusion_wing

# Audit today's seeded clinic appointments against a cold front arriving 90 min early
python3 -m chillslot front-check --campus northwood_msp --scenario front_early_90
```

### Tests

```bash
pytest
```

## Documentation

- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — meteorological formulas, rewarming curve assumptions, door-strain model, calibration rule, and known limitations.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — module layout, campus graph schema, SQLite tables, and REST API endpoints.

## Restoring from a Git Bundle

```bash
git clone chillslot.bundle chillslot
cd chillslot
python3 -m chillslot serve
```

## Scope & Disclaimer

ChillSlot is an **operational scheduling and environmental timing aid**, not a diagnostic system or medical device. The thermal recovery constants and door-strain weights are transparent starting heuristics intended to be reviewed and calibrated per patient by oncology nursing staff.
