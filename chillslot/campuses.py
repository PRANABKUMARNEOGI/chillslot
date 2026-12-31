"""Winter oncology clinic campuses with multi-level indoor corridor & vestibule graphs.

Node coordinates (x, y) are laid out on a 760x380 architectural schematic canvas.
Edge metadata captures real winter transit frictions: outdoor seconds, wind shelter factor,
ambient delta relative to indoor heated corridors, door mechanism & estimated pull force (N),
step-free accessibility, bench availability, and black-ice surface exposure.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class CampusNode:
    id: str
    label: str
    short_label: str
    kind: str         # "origin" | "entry" | "corridor" | "hold" | "lab" | "infusion" | "pharmacy"
    level: str        # "B1" | "L1" | "L2" | "Ext"
    x: float
    y: float
    indoor: bool
    heated: bool
    has_bench: bool = False
    shelter_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CampusEdge:
    src: str
    dst: str
    distance_m: float
    walk_sec: float
    outdoor_sec: float
    wind_exposure: float        # 0.0 (sealed heated) .. 1.0 (open lot / wind tunnel)
    ambient_offset_c: float     # temp relative to indoor 22°C if indoor-drafty, ignored when fully outdoor
    door_type: str              # "none" | "auto_slide" | "revolving" | "vestibule_double" | "heavy_pull"
    pull_force_n: float         # Newtons of shoulder pull on opening door
    step_free: bool = True
    iced_surface_risk: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Campus:
    id: str
    name: str
    short_name: str
    city: str
    region: str
    lat: float
    lon: float
    timezone: str
    canopy_open_min: int
    canopy_close_min: int
    shuttle_interval_min: int
    hold_alcove_name: str
    infusion_wing_name: str
    default_origin: str
    default_destination: str
    nodes: list[CampusNode] = field(default_factory=list)
    edges: list[CampusEdge] = field(default_factory=list)

    def node_map(self) -> dict[str, CampusNode]:
        return {n.id: n for n in self.nodes}

    def origins(self) -> list[CampusNode]:
        return [n for n in self.nodes if n.kind == "origin"]

    def to_dict(self, include_graph: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "short_name": self.short_name,
            "city": self.city,
            "region": self.region,
            "lat": self.lat,
            "lon": self.lon,
            "timezone": self.timezone,
            "canopy_open_min": self.canopy_open_min,
            "canopy_close_min": self.canopy_close_min,
            "shuttle_interval_min": self.shuttle_interval_min,
            "hold_alcove_name": self.hold_alcove_name,
            "infusion_wing_name": self.infusion_wing_name,
            "default_origin": self.default_origin,
            "default_destination": self.default_destination,
            "origins": [n.to_dict() for n in self.origins()],
        }
        if include_graph:
            data["nodes"] = [n.to_dict() for n in self.nodes]
            data["edges"] = [e.to_dict() for e in self.edges]
        return data


def _northwood_msp() -> Campus:
    nodes = [
        CampusNode("orig_surface", "Surface Lot B (North Open)", "Lot B", "origin", "Ext", 72, 72, False, False, False, "Exposed across open asphalt; northwest crosswind."),
        CampusNode("orig_garage", "West Parking Deck L2 (Covered)", "West Deck", "origin", "L2", 72, 188, True, False, True, "Covered concrete deck; unheated but blocks wind and snow."),
        CampusNode("orig_canopy", "South Canopy Drop-off", "Canopy Curb", "origin", "Ext", 72, 298, False, False, True, "Overhead radiant canopy active 07:30–17:00; valet/caregiver pull-through."),
        CampusNode("orig_transit", "Cedar Ave Bus Shelter", "Bus Shelter", "origin", "Ext", 215, 58, False, False, True, "Three-sided glass shelter; north curb gusts during crossing."),

        CampusNode("ent_skybridge", "Glass Skybridge L2", "Skybridge", "corridor", "L2", 268, 138, True, False, False, "Unheated glass span; strong stack-effect drafts at west hinge."),
        CampusNode("ent_tunnel", "Tunnel T1 Entry (Heated)", "Tunnel T1", "entry", "B1", 268, 224, True, True, True, "Auto-sliding vestibule connecting West Deck elevator straight into warm spine."),
        CampusNode("ent_revolving", "Main Lobby Revolving Door", "Main Door", "entry", "L1", 268, 304, True, True, False, "Pressurized vestibule; low wind burst when revolving drum stays cleared."),
        CampusNode("ent_freight", "North Plaza Vestibule", "North Door", "entry", "L1", 392, 68, True, False, False, "Heavy manual exterior pull door (68 N); avoid with port/PICC when wind is high."),

        CampusNode("corr_atrium", "Central Atrium Spine", "Atrium", "corridor", "L1", 430, 198, True, True, True, "Stable 21.5°C indoor corridor; mid-span seating benches every 35 m."),
        CampusNode("hold_alcove", "Mezzanine Warm Hold Alcove B", "Alcove B", "hold", "L2", 548, 150, True, True, True, "Radiant wall panel, 22.5°C, quiet chairs, warm blanket cabinet, coat hooks."),
        CampusNode("lab_desk", "Oncology Phlebotomy / Check-In", "Lab Check-In", "lab", "L2", 548, 250, True, True, True, "Seated lab queue next to infusion wing corridor."),
        CampusNode("infusion_wing", "Infusion Bay Wing C (C-01..C-08)", "Wing C Bays", "infusion", "L2", 688, 198, True, True, True, "Heated infusion floor, 22°C, heated blanket warmer beside Bay C-04."),
        CampusNode("pharmacy", "Outpatient Specialty Pharmacy", "Pharmacy", "pharmacy", "L1", 688, 304, True, True, True, "Warm interior discharge pickup next to indoor elevator back to Canopy/Tunnel."),
    ]

    edges = [
        # Surface Lot B options
        CampusEdge("orig_surface", "ent_freight", 155, 138, 138, 0.92, 0.0, "heavy_pull", 68.0, True, True, "Shortest outdoor cut, exposed wind tunnel + heavy north pull door."),
        CampusEdge("orig_surface", "orig_garage", 118, 102, 82, 0.65, 0.0, "auto_slide", 0.0, True, True, "Cross lane into covered West Deck to enter Tunnel T1."),
        CampusEdge("orig_surface", "orig_transit", 140, 120, 120, 0.85, 0.0, "none", 0.0, True, True, "Exposed sidewalk toward bus shelter."),
        # Bus shelter options
        CampusEdge("orig_transit", "ent_freight", 115, 104, 98, 0.80, 0.0, "heavy_pull", 68.0, True, True, "Direct crosswalk to north heavy pull door."),
        CampusEdge("orig_transit", "ent_skybridge", 132, 126, 62, 0.62, -6.0, "vestibule_double", 32.0, True, False, "Stair/elevator entry up to unheated glass skybridge."),
        # West Garage L2 options
        CampusEdge("orig_garage", "ent_skybridge", 145, 128, 18, 0.45, -7.5, "vestibule_double", 28.0, True, False, "Drafty glass skybridge; brisk air along east expansion joint."),
        CampusEdge("orig_garage", "ent_tunnel", 130, 132, 6, 0.10, 0.0, "auto_slide", 0.0, True, False, "Elevator to B1 heated Tunnel T1; auto-sliding vestibule."),
        # South Canopy options
        CampusEdge("orig_canopy", "ent_revolving", 34, 34, 18, 0.25, 0.0, "revolving", 14.0, True, False, "Under radiant overhang straight to main revolving entrance."),
        CampusEdge("orig_canopy", "ent_tunnel", 125, 124, 24, 0.30, 0.0, "auto_slide", 0.0, True, False, "Covered apron to West Deck elevator and Tunnel T1."),
        # Entries into building
        CampusEdge("ent_freight", "corr_atrium", 96, 84, 0, 0.15, -3.0, "vestibule_double", 26.0, False, False, "Short stair flight down (non step-free) past windy loading bay."),
        CampusEdge("ent_freight", "hold_alcove", 172, 152, 0, 0.08, -1.5, "auto_slide", 0.0, True, False, "Long indoor upper corridor loop bypassing stairs."),
        CampusEdge("ent_skybridge", "corr_atrium", 118, 98, 0, 0.22, -4.5, "vestibule_double", 24.0, True, False, "Skybridge landing door into central atrium."),
        CampusEdge("ent_skybridge", "hold_alcove", 190, 160, 0, 0.12, -3.0, "auto_slide", 0.0, True, False, "Direct L2 gallery to Mezzanine Warm Hold Alcove."),
        CampusEdge("ent_tunnel", "corr_atrium", 128, 112, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Heated underground spine (21.5°C), benches near elevator bank."),
        CampusEdge("ent_revolving", "corr_atrium", 142, 126, 0, 0.04, -1.0, "auto_slide", 0.0, True, False, "Warm main lobby past café toward Atrium elevators."),
        # Internal spine
        CampusEdge("corr_atrium", "hold_alcove", 92, 84, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Elevator or gentle ramp to Mezzanine Warm Hold Alcove B."),
        CampusEdge("corr_atrium", "lab_desk", 96, 88, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Direct warm route to Oncology Phlebotomy desk."),
        CampusEdge("hold_alcove", "lab_desk", 62, 54, 0, 0.0, 0.0, "none", 0.0, True, False, "Adjacent mezzanine corridor (22°C)."),
        CampusEdge("hold_alcove", "infusion_wing", 98, 86, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Heated L2 infusion corridor straight to bays."),
        CampusEdge("lab_desk", "infusion_wing", 90, 78, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Short level hallway to Infusion Bay Wing C."),
        CampusEdge("corr_atrium", "pharmacy", 180, 154, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Indoor L1 hallway straight to discharge pharmacy."),
        CampusEdge("infusion_wing", "pharmacy", 92, 82, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Staff-side elevator down to outpatient pharmacy."),
        CampusEdge("ent_revolving", "pharmacy", 250, 212, 0, 0.02, -0.5, "auto_slide", 0.0, True, False, "Indoor lobby corridor connecting discharge pharmacy to canopy curb."),
    ]
    return Campus(
        id="northwood_msp",
        name="Northwood Cancer Center",
        short_name="Northwood (Minneapolis)",
        city="Minneapolis",
        region="MN, USA",
        lat=44.9778,
        lon=-93.2650,
        timezone="America/Chicago",
        canopy_open_min=7 * 60 + 30,
        canopy_close_min=17 * 60 + 0,
        shuttle_interval_min=15,
        hold_alcove_name="Mezzanine Warm Hold Alcove B",
        infusion_wing_name="Infusion Bay Wing C",
        default_origin="orig_garage",
        default_destination="infusion_wing",
        nodes=nodes,
        edges=edges,
    )


def _harbourview_yyz() -> Campus:
    nodes = [
        CampusNode("orig_surface", "East Annex Surface Lot", "East Lot", "origin", "Ext", 72, 76, False, False, False, "Lake-effect damp gusts whip between concrete towers."),
        CampusNode("orig_garage", "Harbour Garage P2 (PATH Link)", "Garage P2", "origin", "B1", 72, 198, True, False, True, "Sub-grade garage sheltered from wind and slush."),
        CampusNode("orig_canopy", "Queen's Quay Drop-off Bay", "Quay Curb", "origin", "Ext", 72, 304, False, False, True, "Semi-enclosed bay open on east side; radiant heaters active 07:00–17:30."),
        CampusNode("orig_transit", "Union Streetcar Arcade", "Streetcar", "origin", "Ext", 218, 58, False, False, True, "Partially covered platform with heavy damp cross-breeze."),

        CampusNode("ent_courtyard", "Courtyard Breezeway Door", "Breezeway", "entry", "L1", 268, 134, True, False, False, "Open-sided plaza funneling lake wind straight against double swing doors."),
        CampusNode("ent_path", "PATH Concourse Heated Link", "PATH Link", "entry", "B1", 268, 224, True, True, True, "Fully enclosed heated concourse with automatic doors."),
        CampusNode("ent_revolving", "South Glass Vestibule", "South Door", "entry", "L1", 268, 304, True, True, False, "Dual-stage pressurized vestibule with sliding inner doors."),

        CampusNode("corr_concourse", "Main Pavilion Spine", "Spine", "corridor", "L1", 434, 198, True, True, True, "21.5°C dry heated corridor with bench bays."),
        CampusNode("hold_alcove", "Hearthside Warm Alcove (L3)", "Warm Alcove", "hold", "L3", 552, 148, True, True, True, "Dedicated quiet lounge prior to access; tea station + towel warmer."),
        CampusNode("lab_desk", "Hematology / Line Access Desk", "Lab Desk", "lab", "L3", 552, 248, True, True, True, "Pre-infusion labs and port check desk."),
        CampusNode("infusion_wing", "Bay Pod East (E-01..E-08)", "Pod East", "infusion", "L3", 688, 198, True, True, True, "Heated infusion floor overlooking harbor."),
        CampusNode("pharmacy", "Oncology Discharge Pharmacy", "Pharmacy", "pharmacy", "L1", 688, 304, True, True, True, "Ground-level indoor pickup next to south elevator."),
    ]
    edges = [
        CampusEdge("orig_surface", "ent_courtyard", 142, 128, 118, 0.95, 0.0, "heavy_pull", 62.0, True, True, "High lake-wind corridor across damp concrete."),
        CampusEdge("orig_surface", "orig_garage", 110, 98, 65, 0.65, 0.0, "auto_slide", 0.0, True, True, "Enter garage stairwell/elevator to reach heated PATH link."),
        CampusEdge("orig_transit", "ent_courtyard", 110, 96, 88, 0.85, 0.0, "heavy_pull", 62.0, True, True, "Exposed plaza crossing into breezeway door."),
        CampusEdge("orig_transit", "ent_path", 136, 126, 26, 0.32, 0.0, "auto_slide", 0.0, True, False, "Covered arcade down escalator/elevator into PATH link."),
        CampusEdge("orig_garage", "ent_path", 104, 96, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Zero outdoor exposure via underground PATH connector."),
        CampusEdge("orig_canopy", "ent_revolving", 28, 28, 14, 0.28, 0.0, "revolving", 12.0, True, False, "Quick step under heated bay canopy to south vestibule."),
        CampusEdge("orig_canopy", "ent_path", 118, 112, 18, 0.30, 0.0, "auto_slide", 0.0, True, False, "Inside lobby elevator down one level to PATH spine."),
        CampusEdge("ent_courtyard", "corr_concourse", 112, 96, 0, 0.18, -3.5, "vestibule_double", 28.0, False, False, "Short mezzanine steps; cold air spills inward on peak wind."),
        CampusEdge("ent_courtyard", "hold_alcove", 184, 158, 0, 0.10, -2.0, "auto_slide", 0.0, True, False, "Step-free east lift corridor to Warm Alcove."),
        CampusEdge("ent_path", "corr_concourse", 134, 118, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Fully heated indoor concourse link."),
        CampusEdge("ent_revolving", "corr_concourse", 138, 120, 0, 0.05, -0.5, "auto_slide", 0.0, True, False, "Direct indoor lobby walk."),
        CampusEdge("corr_concourse", "hold_alcove", 92, 82, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Elevator bank straight to L3 Warm Alcove."),
        CampusEdge("corr_concourse", "lab_desk", 92, 84, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Direct warm route to Lab Desk."),
        CampusEdge("hold_alcove", "lab_desk", 56, 48, 0, 0.0, 0.0, "none", 0.0, True, False, "Same floor warm walkway."),
        CampusEdge("hold_alcove", "infusion_wing", 96, 84, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Direct level hallway into Pod East."),
        CampusEdge("lab_desk", "infusion_wing", 92, 80, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Short corridor into infusion bays."),
        CampusEdge("corr_concourse", "pharmacy", 182, 154, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Indoor corridor to discharge pharmacy."),
        CampusEdge("infusion_wing", "pharmacy", 92, 80, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Dedicated patient lift down to L1 pharmacy."),
    ]
    return Campus(
        id="harbourview_yyz",
        name="Harbourview Oncology Pavilion",
        short_name="Harbourview (Toronto)",
        city="Toronto",
        region="ON, Canada",
        lat=43.6532,
        lon=-79.3832,
        timezone="America/Toronto",
        canopy_open_min=7 * 60 + 0,
        canopy_close_min=17 * 60 + 30,
        shuttle_interval_min=12,
        hold_alcove_name="Hearthside Warm Alcove (L3)",
        infusion_wing_name="Bay Pod East",
        default_origin="orig_surface",
        default_destination="infusion_wing",
        nodes=nodes,
        edges=edges,
    )


def _merrimack_bos() -> Campus:
    nodes = [
        CampusNode("orig_surface", "Riverfront Surface Lot A", "Lot A", "origin", "Ext", 72, 82, False, False, False, "Open lot exposed to Atlantic damp gusts and afternoon refreeze."),
        CampusNode("orig_garage", "Valet & Covered Annex", "Covered Annex", "origin", "L1", 72, 198, True, False, True, "Wind-blocked ground deck with valet warming bench."),
        CampusNode("orig_canopy", "South Patient Drop-off", "South Curb", "origin", "Ext", 72, 304, False, False, True, "Heated marquee curb; closes at 16:45 ahead of early dusk."),

        CampusNode("ent_walkway", "Covered Arcade Walkway", "Arcade", "entry", "L1", 268, 136, True, False, False, "Roofed but open-ended colonnade; damp wind accelerates along rail."),
        CampusNode("ent_vestibule", "Warm Annex Vestibule", "Annex Door", "entry", "L1", 268, 224, True, True, True, "Double automatic sliding doors from covered annex."),
        CampusNode("ent_revolving", "Beacon St Main Door", "Main Door", "entry", "L1", 268, 304, True, True, False, "Narrow revolving door with adjacent manual ADA push-button leaf."),

        CampusNode("corr_main", "Brick Gallery Corridor", "Gallery", "corridor", "L1", 434, 198, True, True, True, "21°C interior spine."),
        CampusNode("hold_alcove", "Sunroom Warm Buffer Lounge", "Warm Lounge", "hold", "L2", 552, 148, True, True, True, "South-facing glass warmed to 22.5°C; quiet pre-access seating."),
        CampusNode("lab_desk", "Quick-Draw Lab Desk", "Lab Desk", "lab", "L2", 552, 248, True, True, True, "Pre-infusion bloods."),
        CampusNode("infusion_wing", "Infusion Suite 2B (2B-1..2B-8)", "Suite 2B", "infusion", "L2", 688, 198, True, True, True, "Heated oncology suite with recliner warmers."),
        CampusNode("pharmacy", "Clinic Pharmacy Window", "Pharmacy", "pharmacy", "L1", 688, 304, True, True, True, "Interior prescription pickup before exit."),
    ]
    edges = [
        CampusEdge("orig_surface", "ent_walkway", 136, 122, 110, 0.88, 0.0, "heavy_pull", 58.0, True, True, "Open waterfront sidewalk then heavy colonnade door."),
        CampusEdge("orig_surface", "orig_garage", 112, 98, 72, 0.62, 0.0, "auto_slide", 0.0, True, True, "Cut south into covered annex to shelter from damp gusts."),
        CampusEdge("orig_garage", "ent_vestibule", 62, 56, 8, 0.14, 0.0, "auto_slide", 0.0, True, False, "Nearly sealed entry straight through double auto-slide doors."),
        CampusEdge("orig_canopy", "ent_revolving", 30, 30, 15, 0.24, 0.0, "revolving", 15.0, True, False, "Shortest curb step under marquee."),
        CampusEdge("orig_canopy", "ent_vestibule", 94, 86, 22, 0.28, 0.0, "auto_slide", 0.0, True, False, "Covered apron to auto-sliding annex doors."),
        CampusEdge("ent_walkway", "corr_main", 116, 102, 0, 0.16, -3.0, "vestibule_double", 22.0, True, False, "Step-free entry from damp colonnade."),
        CampusEdge("ent_vestibule", "corr_main", 110, 96, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Warm interior corridor."),
        CampusEdge("ent_revolving", "corr_main", 130, 114, 0, 0.04, -0.5, "auto_slide", 0.0, True, False, "Lobby past front desk."),
        CampusEdge("corr_main", "hold_alcove", 92, 84, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Lift to L2 Sunroom Lounge."),
        CampusEdge("corr_main", "lab_desk", 92, 84, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Lift to L2 Lab Desk."),
        CampusEdge("hold_alcove", "lab_desk", 54, 48, 0, 0.0, 0.0, "none", 0.0, True, False, "Heated upper corridor."),
        CampusEdge("hold_alcove", "infusion_wing", 96, 84, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Direct warm corridor to Suite 2B."),
        CampusEdge("lab_desk", "infusion_wing", 88, 78, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Short walk to infusion chairs."),
        CampusEdge("corr_main", "pharmacy", 174, 148, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Indoor corridor to pickup window."),
        CampusEdge("infusion_wing", "pharmacy", 92, 80, 0, 0.0, 0.0, "auto_slide", 0.0, True, False, "Lift down to pharmacy window."),
    ]
    return Campus(
        id="merrimack_bos",
        name="Merrimack Infusion Clinic",
        short_name="Merrimack (Boston)",
        city="Boston",
        region="MA, USA",
        lat=42.3601,
        lon=-71.0589,
        timezone="America/New_York",
        canopy_open_min=7 * 60 + 30,
        canopy_close_min=16 * 60 + 45,
        shuttle_interval_min=20,
        hold_alcove_name="Sunroom Warm Buffer Lounge",
        infusion_wing_name="Infusion Suite 2B",
        default_origin="orig_surface",
        default_destination="infusion_wing",
        nodes=nodes,
        edges=edges,
    )


CAMPUSES: dict[str, Campus] = {
    c.id: c for c in (_northwood_msp(), _harbourview_yyz(), _merrimack_bos())
}
DEFAULT_CAMPUS_ID = "northwood_msp"


def get_campus(campus_id: str) -> Campus:
    return CAMPUSES.get(campus_id, CAMPUSES[DEFAULT_CAMPUS_ID])
