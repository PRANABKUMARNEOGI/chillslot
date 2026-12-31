"""Central paths, scheduling constants, and default infusion protocol definitions."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CHILLSLOT_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("CHILLSLOT_DB_PATH", DATA_DIR / "chillslot.db"))
STATIC_DIR = Path(__file__).resolve().parent / "static"

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8420

# Scheduling window defaults (local clinic clock)
CLINIC_OPEN_MIN = 7 * 60 + 30    # 07:30
CLINIC_CLOSE_MIN = 17 * 60 + 30  # 17:30
SLOT_STEP_MIN = 15

# Buffer bounds (minutes) for clinical safety and bay throughput
MIN_BUFFER_HOLD_MIN = 4
MAX_BUFFER_HOLD_MIN = 28

# Nurse shift handoff window (avoid starting access right across shift change)
SHIFT_HANDOFF_START_MIN = 14 * 60 + 45
SHIFT_HANDOFF_END_MIN = 15 * 60 + 15

# Ambient threshold below which wet-cold & surface-lot icing penalties accelerate
BLACK_ICE_TEMP_C = 1.5
DAMP_COLD_RH_THRESHOLD = 72.0

# Temperature reference for vascular readiness model (indoor warm alcove)
INDOOR_HOLD_TEMP_C = 22.0
ACCESS_READY_THRESHOLD = 0.86  # normalized peripheral readiness index (0..1)


@dataclass(frozen=True)
class InfusionProtocol:
    id: str
    code: str
    name: str
    chair_min: int
    lab_lead_min: int
    premed_min: int
    pharmacy_exit_min: int
    default_oxaliplatin: bool
    notes: str


PROTOCOLS: dict[str, InfusionProtocol] = {
    "folfox": InfusionProtocol(
        id="folfox",
        code="FOLFOX",
        name="FOLFOX (Oxaliplatin / Leucovorin / 5-FU)",
        chair_min=150,
        lab_lead_min=20,
        premed_min=25,
        pharmacy_exit_min=10,
        default_oxaliplatin=True,
        notes="Acute cold-induced neuropathy risk. Avoid cold door handles and cold air inhalation after infusion.",
    ),
    "carbo_taxol": InfusionProtocol(
        id="carbo_taxol",
        code="CARBO-TAX",
        name="Carboplatin + Paclitaxel",
        chair_min=210,
        lab_lead_min=25,
        premed_min=30,
        pharmacy_exit_min=10,
        default_oxaliplatin=False,
        notes="Long chair window; early arrival protects against late-afternoon temperature drop at discharge.",
    ),
    "gem_abrax": InfusionProtocol(
        id="gem_abrax",
        code="GEM-NAB",
        name="Gemcitabine + nab-Paclitaxel",
        chair_min=95,
        lab_lead_min=20,
        premed_min=15,
        pharmacy_exit_min=5,
        default_oxaliplatin=False,
        notes="Moderate chair window. Midday slots typically capture peak solar warmth on both legs.",
    ),
    "ritux": InfusionProtocol(
        id="ritux",
        code="RITUX-M",
        name="Rituximab (Standard Maintenance)",
        chair_min=240,
        lab_lead_min=20,
        premed_min=35,
        pharmacy_exit_min=10,
        default_oxaliplatin=False,
        notes="Extended monitoring window; morning start strongly recommended when dusk falls early.",
    ),
    "pem_carbo": InfusionProtocol(
        id="pem_carbo",
        code="PEM-CARBO",
        name="Pemetrexed + Carboplatin",
        chair_min=75,
        lab_lead_min=15,
        premed_min=15,
        pharmacy_exit_min=5,
        default_oxaliplatin=False,
        notes="Shorter outpatient infusion; sensitive to brief wind-chill spikes at curb and skybridge.",
    ),
    "flush_labs": InfusionProtocol(
        id="flush_labs",
        code="PORT-FLUSH",
        name="Port Flush & Lab Draw Only",
        chair_min=25,
        lab_lead_min=0,
        premed_min=0,
        pharmacy_exit_min=0,
        default_oxaliplatin=False,
        notes="Quick clinic visit where thermal transit buffer prevents avoidable second-stick access.",
    ),
}
