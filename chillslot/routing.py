"""Weighted Dijkstra corridor router optimizing cold exposure, door strain, and step-free access."""

from __future__ import annotations

import heapq
from dataclasses import asdict, dataclass
from typing import Any

from chillslot.campuses import Campus, CampusEdge, CampusNode

ROUTE_PROFILES: dict[str, dict[str, Any]] = {
    "lowest_exposure": {
        "id": "lowest_exposure",
        "label": "Lowest Cold Exposure",
        "description": "Prioritizes heated tunnels, vestibules, and low-wind indoor corridors over walk distance.",
    },
    "port_safe": {
        "id": "port_safe",
        "label": "Port / PICC Safe (Light Doors)",
        "description": "Heavily penalizes manual pull doors and wind-loaded thresholds that tug chest/arm lines.",
    },
    "shortest": {
        "id": "shortest",
        "label": "Shortest Walk",
        "description": "Minimizes total walking seconds regardless of outdoor wind or door hardware.",
    },
    "step_free": {
        "id": "step_free",
        "label": "Step-Free / Mobility-Assist",
        "description": "Strictly excludes stairs and adds resting preference for indoor bench segments.",
    },
}


@dataclass(frozen=True)
class RouteSegment:
    src: str
    dst: str
    src_label: str
    dst_label: str
    level_change: str
    distance_m: float
    walk_sec: float
    outdoor_sec: float
    wind_exposure: float
    door_type: str
    pull_force_n: float
    step_free: bool
    iced_surface_risk: bool
    estimated_temp_c: float
    note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CorridorRoute:
    campus_id: str
    profile: str
    profile_label: str
    origin: str
    destination: str
    node_ids: list[str]
    total_distance_m: float
    total_walk_sec: float
    outdoor_sec: float
    wind_exposure_score: float       # summed weighted wind score (0..~3.5)
    door_pull_strain: float          # 0..10 mechanical pull strain before access-type weighting
    max_door_force_n: float
    heavy_door_count: int
    iced_segment_count: int
    step_free: bool
    uses_warm_alcove: bool
    segments: list[RouteSegment]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "segments": [s.to_dict() for s in self.segments],
        }


def _edge_cost(
    edge: CampusEdge,
    profile: str,
    outdoor_apparent_c: float,
    black_ice_active: bool,
    step_free_only: bool,
    prefer_alcove: bool = False,
) -> float:
    if (step_free_only or profile == "step_free") and not edge.step_free:
        return float("inf")

    cold_severity = max(0.4, (14.0 - outdoor_apparent_c) / 14.0)  # ~1.0 at 0°C, ~1.8 at -11°C
    drafty_penalty = abs(edge.ambient_offset_c) * 10.0 * cold_severity if edge.ambient_offset_c < 0 else 0.0
    outdoor_penalty = edge.outdoor_sec * (1.0 + edge.wind_exposure * 2.2) * cold_severity
    door_penalty = edge.pull_force_n * 1.4
    ice_penalty = 95.0 if (black_ice_active and edge.iced_surface_risk) else 0.0
    alcove_bonus = -14.0 if (prefer_alcove and (edge.dst == "hold_alcove" or edge.src == "hold_alcove")) else 0.0

    if profile == "shortest":
        return edge.walk_sec + (0.0 if edge.step_free else 5.0)
    if profile == "port_safe":
        # Strongest aversion to manual heavy doors (50N+) + moderate cold aversion
        heavy_extra = 260.0 if edge.door_type == "heavy_pull" else 0.0
        return (
            edge.walk_sec * 0.75
            + outdoor_penalty * 1.75
            + drafty_penalty * 0.9
            + door_penalty * 4.5
            + heavy_extra
            + ice_penalty
            + alcove_bonus
        )
    if profile == "step_free":
        return (
            edge.walk_sec * 0.9
            + outdoor_penalty * 2.2
            + drafty_penalty
            + door_penalty * 2.1
            + ice_penalty * 1.6
            + alcove_bonus
        )
    # Default: lowest_exposure
    return (
        edge.walk_sec * 0.65
        + outdoor_penalty * 3.1
        + drafty_penalty * 1.4
        + door_penalty * 1.6
        + ice_penalty * 1.2
        + alcove_bonus
    )


def find_route(
    campus: Campus,
    origin: str,
    destination: str,
    profile: str = "lowest_exposure",
    outdoor_apparent_c: float = -8.0,
    black_ice_risk: str = "moderate",
    step_free_only: bool = False,
    prefer_alcove: bool = False,
) -> CorridorRoute:
    """Compute optimal route between two campus nodes using weighted Dijkstra."""
    nodes = campus.node_map()
    if origin not in nodes:
        origin = campus.default_origin
    if destination not in nodes:
        destination = campus.default_destination
    if profile not in ROUTE_PROFILES:
        profile = "lowest_exposure"

    # Build undirected adjacency list (keeping directed edge metadata oriented src -> dst)
    adj: dict[str, list[tuple[str, CampusEdge]]] = {nid: [] for nid in nodes}
    for e in campus.edges:
        adj[e.src].append((e.dst, e))
        rev = CampusEdge(
            src=e.dst,
            dst=e.src,
            distance_m=e.distance_m,
            walk_sec=e.walk_sec,
            outdoor_sec=e.outdoor_sec,
            wind_exposure=e.wind_exposure,
            ambient_offset_c=e.ambient_offset_c,
            door_type=e.door_type,
            pull_force_n=e.pull_force_n,
            step_free=e.step_free,
            iced_surface_risk=e.iced_surface_risk,
            note=e.note,
        )
        adj[e.dst].append((e.src, rev))

    black_ice_active = black_ice_risk in ("moderate", "high")
    dist: dict[str, float] = {origin: 0.0}
    prev: dict[str, tuple[str, CampusEdge]] = {}
    heap: list[tuple[float, str]] = [(0.0, origin)]
    visited: set[str] = set()

    while heap:
        cost, u = heapq.heappop(heap)
        if u in visited:
            continue
        visited.add(u)
        if u == destination:
            break
        for v, edge in adj.get(u, []):
            w = _edge_cost(edge, profile, outdoor_apparent_c, black_ice_active, step_free_only, prefer_alcove)
            if w == float("inf"):
                continue
            cand = cost + max(1.0, w)
            if cand < dist.get(v, float("inf")):
                dist[v] = cand
                prev[v] = (u, edge)
                heapq.heappush(heap, (cand, v))

    if destination not in dist:
        # Fallback relaxing step_free if graph ever disconnects
        if step_free_only:
            return find_route(campus, origin, destination, "shortest", outdoor_apparent_c, black_ice_risk, False, False)
        return _empty_route(campus, profile, origin, destination)

    # Reconstruct path
    path_edges: list[CampusEdge] = []
    cur = destination
    while cur != origin:
        u, e = prev[cur]
        path_edges.append(e)
        cur = u
    path_edges.reverse()

    node_ids = [origin] + [e.dst for e in path_edges]
    segments: list[RouteSegment] = []
    warnings: list[str] = []
    total_dist = 0.0
    total_walk = 0.0
    outdoor_sec = 0.0
    wind_score = 0.0
    max_door = 0.0
    heavy_doors = 0
    iced_segs = 0
    all_step_free = True
    cumulative_force = 0.0

    for e in path_edges:
        sn: CampusNode = nodes[e.src]
        dn: CampusNode = nodes[e.dst]
        total_dist += e.distance_m
        total_walk += e.walk_sec
        outdoor_sec += e.outdoor_sec
        if e.outdoor_sec > 0:
            wind_score += (e.outdoor_sec / 60.0) * e.wind_exposure
        elif e.ambient_offset_c < -1.0:
            wind_score += (e.walk_sec / 120.0) * e.wind_exposure
        if e.pull_force_n > max_door:
            max_door = e.pull_force_n
        if e.door_type == "heavy_pull":
            heavy_doors += 1
        cumulative_force += e.pull_force_n
        if e.iced_surface_risk and black_ice_active:
            iced_segs += 1
        if not e.step_free:
            all_step_free = False

        est_temp = round(outdoor_apparent_c, 1) if e.outdoor_sec > 0 else round(21.8 + e.ambient_offset_c, 1)
        lvl = sn.level if sn.level == dn.level else f"{sn.level} → {dn.level}"
        segments.append(
            RouteSegment(
                src=e.src,
                dst=e.dst,
                src_label=sn.short_label,
                dst_label=dn.short_label,
                level_change=lvl,
                distance_m=round(e.distance_m, 0),
                walk_sec=round(e.walk_sec, 0),
                outdoor_sec=round(e.outdoor_sec, 0),
                wind_exposure=round(e.wind_exposure, 2),
                door_type=e.door_type,
                pull_force_n=round(e.pull_force_n, 0),
                step_free=e.step_free,
                iced_surface_risk=e.iced_surface_risk,
                estimated_temp_c=est_temp,
                note=e.note,
            )
        )

    # Normalize door pull strain to 0..10 scale
    door_strain = min(10.0, round((cumulative_force / 22.0) + (heavy_doors * 1.4), 1))

    if heavy_doors > 0:
        warnings.append(f"Includes {heavy_doors} heavy manual pull door ({int(max_door)} N) — shoulder/port tug risk.")
    if outdoor_sec >= 75:
        warnings.append(f"Extended outdoor exposure ({int(outdoor_sec)} s) across open parking or plaza.")
    if iced_segs > 0:
        warnings.append(f"{iced_segs} segment(s) carry elevated black-ice risk under current temperature/dew point.")
    if any(s.estimated_temp_c <= 16.0 and s.outdoor_sec == 0 for s in segments):
        warnings.append("Passes through an unheated drafty skybridge or breezeway.")

    return CorridorRoute(
        campus_id=campus.id,
        profile=profile,
        profile_label=ROUTE_PROFILES[profile]["label"],
        origin=origin,
        destination=destination,
        node_ids=node_ids,
        total_distance_m=round(total_dist, 0),
        total_walk_sec=round(total_walk, 0),
        outdoor_sec=round(outdoor_sec, 0),
        wind_exposure_score=round(wind_score, 2),
        door_pull_strain=door_strain,
        max_door_force_n=round(max_door, 0),
        heavy_door_count=heavy_doors,
        iced_segment_count=iced_segs,
        step_free=all_step_free,
        uses_warm_alcove=("hold_alcove" in node_ids),
        segments=segments,
        warnings=warnings,
    )


def compare_routes(
    campus: Campus,
    origin: str,
    destination: str,
    outdoor_apparent_c: float,
    black_ice_risk: str = "moderate",
    step_free_only: bool = False,
) -> list[CorridorRoute]:
    """Return routes for all standard profiles so the user can inspect real tradeoffs."""
    keys = ["lowest_exposure", "port_safe", "shortest"]
    if step_free_only:
        keys = ["step_free", "port_safe", "lowest_exposure"]
    return [
        find_route(campus, origin, destination, k, outdoor_apparent_c, black_ice_risk, step_free_only)
        for k in keys
    ]


def _empty_route(campus: Campus, profile: str, origin: str, destination: str) -> CorridorRoute:
    return CorridorRoute(
        campus_id=campus.id,
        profile=profile,
        profile_label=ROUTE_PROFILES[profile]["label"],
        origin=origin,
        destination=destination,
        node_ids=[origin],
        total_distance_m=0.0,
        total_walk_sec=0.0,
        outdoor_sec=0.0,
        wind_exposure_score=0.0,
        door_pull_strain=0.0,
        max_door_force_n=0.0,
        heavy_door_count=0,
        iced_segment_count=0,
        step_free=True,
        uses_warm_alcove=False,
        segments=[],
        warnings=["No connected route found between selected nodes."],
    )
