"""Command-line interface for ChillSlot scheduling, routing, and ICS exports."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from chillslot.campuses import CAMPUSES, DEFAULT_CAMPUS_ID, get_campus
from chillslot.config import DB_PATH, DEFAULT_HOST, DEFAULT_PORT, PROTOCOLS
from chillslot.db import ChillSlotDB
from chillslot.ics import build_visit_ics
from chillslot.physiology import PatientConstraints
from chillslot.routing import compare_routes
from chillslot.scheduler import evaluate_front_advisories, optimize_slots
from chillslot.server import get_forecast, run_server


def _cmd_plan(args: argparse.Namespace) -> int:
    campus = get_campus(args.campus)
    fc = get_forecast(campus.id, args.date, args.scenario, args.weather_mode)
    constraints = PatientConstraints(
        access_type=args.access_type,
        raynauds=args.raynauds,
        oxaliplatin=args.oxaliplatin,
        mobility_assist=args.step_free,
    )
    res = optimize_slots(
        campus=campus,
        forecast=fc,
        protocol_id=args.protocol,
        origin_node=args.origin or campus.default_origin,
        constraints=constraints,
        commute_min=args.commute_min,
        route_profile=args.route_profile,
        max_results=5,
    )
    print(f"ChillSlot Plan — {campus.name} ({args.date}) [{fc.source_label}, scenario={fc.scenario}]")
    print(f"Protocol: {res['protocol']['name']} | Dusk cliff: {fc.dusk_cliff_min // 60:02d}:{fc.dusk_cliff_min % 60:02d}")
    print("-" * 78)
    print(f"{'Rank':<5} {'Score':<6} {'Grade':<10} {'Arrive':<7} {'Hold':<6} {'Access':<7} {'Exit':<7} {'Dusk Margin':<12} {'Arr Feels':<10}")
    for s in res["slots"]:
        print(
            f"#{s['rank']:<4} {s['score']:<6.1f} {s['grade']:<10} "
            f"{s['arrive_origin_hhmm']:<7} {s['hold_min']:>2}m   "
            f"{s['access_start_hhmm']:<7} {s['exit_building_hhmm']:<7} "
            f"{s['dusk_margin_min']:>+4d} min     {s['arrival_apparent_c']:>+5.1f}°C"
        )
    if args.export_ics and res["recommended"]:
        rec = res["recommended"]
        nodes = campus.node_map()
        orig = args.origin or campus.default_origin
        ics = build_visit_ics(
            date_iso=args.date,
            campus_name=campus.name,
            alcove_name=campus.hold_alcove_name,
            protocol_name=res["protocol"]["name"],
            patient_label=args.patient_label,
            slot=rec,
            origin_label=nodes[orig].short_label if orig in nodes else orig,
            tz_id=campus.timezone,
        )
        out_path = Path(args.export_ics)
        out_path.write_text(ics, encoding="utf-8")
        print(f"\nSaved calendar invite: {out_path}")
    return 0


def _cmd_route(args: argparse.Namespace) -> int:
    campus = get_campus(args.campus)
    fc = get_forecast(campus.id, args.date, args.scenario, args.weather_mode)
    wx = fc.at_minute(args.hour * 60)
    origin = args.origin or campus.default_origin
    dest = args.destination or campus.default_destination
    routes = compare_routes(campus, origin, dest, wx.apparent_temp_c, wx.black_ice_risk, args.step_free)
    print(f"Corridor Routes — {campus.name} ({origin} -> {dest}) at {args.hour:02d}:00 | feels {wx.apparent_temp_c:+.1f}°C")
    for r in routes:
        print(
            f"\n[{r.profile_label}] {int(r.total_walk_sec // 60)}m {int(r.total_walk_sec % 60)}s walk | "
            f"{int(r.outdoor_sec)}s outdoors | door strain {r.door_pull_strain}/10 | step-free={'yes' if r.step_free else 'no'}"
        )
        print("  Path: " + " -> ".join(r.node_ids))
        for w in r.warnings:
            print(f"  ! {w}")
    return 0


def _cmd_front_check(args: argparse.Namespace) -> int:
    db = ChillSlotDB(args.db)
    db.seed_if_empty(args.date)
    campus = get_campus(args.campus)
    fc = get_forecast(campus.id, args.date, args.scenario, args.weather_mode)
    appts = db.list_appointments(campus_id=campus.id, clinic_date=args.date)
    advs = evaluate_front_advisories(campus, fc, appts)
    print(f"Front Advisories — {campus.name} ({args.date}) scenario={args.scenario}: {len(advs)} flagged")
    for a in advs:
        print(f"  [{a['severity'].upper()}] {a['bay']} ({a['patient_code']}) -> {', '.join(a['issues'])}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    run_server(host=args.host, port=args.port, db_path=args.db)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="chillslot", description="Winter oncology infusion & commute timing engine.")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("serve", help="Run the ChillSlot HTTP API and web interface")
    sp.add_argument("--host", default=DEFAULT_HOST)
    sp.add_argument("--port", type=int, default=DEFAULT_PORT)
    sp.add_argument("--db", default=str(DB_PATH))
    sp.set_defaults(func=_cmd_serve)

    pp = sub.add_parser("plan", help="Rank optimal infusion arrival windows for a day")
    pp.add_argument("--campus", choices=list(CAMPUSES.keys()), default=DEFAULT_CAMPUS_ID)
    pp.add_argument("--date", default=date.today().isoformat())
    pp.add_argument("--protocol", choices=list(PROTOCOLS.keys()), default="folfox")
    pp.add_argument("--origin", default=None)
    pp.add_argument("--access-type", default="port_chest")
    pp.add_argument("--route-profile", default="lowest_exposure")
    pp.add_argument("--commute-min", type=int, default=25)
    pp.add_argument("--raynauds", action="store_true")
    pp.add_argument("--oxaliplatin", action="store_true")
    pp.add_argument("--step-free", action="store_true")
    pp.add_argument("--scenario", default="baseline")
    pp.add_argument("--weather-mode", choices=["offline", "auto"], default="offline")
    pp.add_argument("--export-ics", default=None)
    pp.add_argument("--patient-label", default="Clinic Patient")
    pp.set_defaults(func=_cmd_plan)

    rp = sub.add_parser("route", help="Compare indoor corridor routes between two campus nodes")
    rp.add_argument("--campus", choices=list(CAMPUSES.keys()), default=DEFAULT_CAMPUS_ID)
    rp.add_argument("--origin", default=None)
    rp.add_argument("--destination", default=None)
    rp.add_argument("--date", default=date.today().isoformat())
    rp.add_argument("--hour", type=int, default=9)
    rp.add_argument("--scenario", default="baseline")
    rp.add_argument("--weather-mode", choices=["offline", "auto"], default="offline")
    rp.add_argument("--step-free", action="store_true")
    rp.set_defaults(func=_cmd_route)

    fp = sub.add_parser("front-check", help="Check active clinic appointments against a weather-front scenario")
    fp.add_argument("--campus", choices=list(CAMPUSES.keys()), default=DEFAULT_CAMPUS_ID)
    fp.add_argument("--date", default=date.today().isoformat())
    fp.add_argument("--scenario", default="front_early_90")
    fp.add_argument("--weather-mode", choices=["offline", "auto"], default="offline")
    fp.add_argument("--db", default=str(DB_PATH))
    fp.set_defaults(func=_cmd_front_check)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
