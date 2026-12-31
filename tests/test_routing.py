from chillslot.campuses import CAMPUSES, get_campus
from chillslot.routing import find_route


def test_lowest_exposure_beats_shortest_on_outdoor_seconds():
    campus = get_campus("northwood_msp")
    shortest = find_route(campus, "orig_surface", "infusion_wing", profile="shortest", outdoor_apparent_c=-14.0)
    sheltered = find_route(campus, "orig_surface", "infusion_wing", profile="lowest_exposure", outdoor_apparent_c=-14.0)
    assert sheltered.outdoor_sec < shortest.outdoor_sec
    assert sheltered.door_pull_strain <= shortest.door_pull_strain


def test_port_safe_avoids_heavy_pull_door():
    campus = get_campus("northwood_msp")
    r = find_route(campus, "orig_surface", "infusion_wing", profile="port_safe", outdoor_apparent_c=-8.0)
    assert r.heavy_door_count == 0


def test_step_free_excludes_stairs_across_all_campuses():
    for campus in CAMPUSES.values():
        r = find_route(
            campus, "orig_surface", "infusion_wing",
            profile="step_free", outdoor_apparent_c=-6.0, step_free_only=True,
        )
        assert r.step_free is True
        assert all(seg.step_free for seg in r.segments)


def test_garage_path_uses_zero_or_minimal_outdoor_exposure():
    hyz = get_campus("harbourview_yyz")
    r = find_route(hyz, "orig_garage", "infusion_wing", profile="lowest_exposure", outdoor_apparent_c=-7.0)
    assert r.outdoor_sec == 0
