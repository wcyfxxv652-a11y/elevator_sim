"""Elevator Control System Simulation - entry point.

    python main.py                  open the live graphical simulator (default)
    python main.py gui --cars 3     same, with options
    python main.py demo             text demo of a scripted scenario + movement chart
    python main.py run              one headless run, prints the performance report
    python main.py compare          all three strategies on identical traffic
    python main.py experiment       full study: 30 seeded runs per case, CSV + charts

Add --help after any command to see its options.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from elevator_sim.config import PROFILE_NAMES, PROFILES, STRATEGIES, STRATEGY_NAMES, load_config
from elevator_sim.metrics import METRIC_LABELS
from elevator_sim.simulation import Simulation

RESULTS = Path(__file__).resolve().parent / "results"


def _utf8_console():
    # Arrows (▲ ▼) in the logs must not crash a Windows console.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _add_sim_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", help="path to a config.json file")
    p.add_argument("--strategy", choices=STRATEGIES)
    p.add_argument("--profile", choices=PROFILES, dest="traffic_profile")
    p.add_argument("--floors", type=int)
    p.add_argument("--cars", type=int)
    p.add_argument("--capacity", type=int)
    p.add_argument("--rate", type=float, dest="arrival_rate",
                   help="passengers per minute")
    p.add_argument("--duration", type=float, help="traffic period in seconds")
    p.add_argument("--seed", type=int)


def _config(args):
    sim_cfg, exp_cfg = load_config(args.config)
    keys = ("strategy", "traffic_profile", "floors", "cars", "capacity",
            "arrival_rate", "duration", "seed")
    return sim_cfg.with_overrides(**{k: getattr(args, k, None) for k in keys}), exp_cfg


def print_report(row: dict) -> None:
    print(f"\nStrategy: {row['strategy_name']}   Traffic: {PROFILE_NAMES[row['profile']]}   "
          f"Cars: {row['cars']}   Rate: {row['arrival_rate']:g}/min   Seed: {row['seed']}")
    print("-" * 62)
    for key, label in METRIC_LABELS.items():
        value = row[key]
        text = f"{value:.1f}" if isinstance(value, float) else str(value)
        print(f"  {label:<42}{text:>12}")
    print(f"  {'Every passenger delivered':<42}{('YES' if row['all_served'] else 'NO'):>12}")


# ------------------------------------------------------------------ commands
def cmd_gui(args):
    try:
        from elevator_sim.gui import launch
    except ImportError as error:  # tkinter missing on some Linux installs
        sys.exit(f"Could not start the GUI ({error}). On Linux install it with: "
                 "sudo apt install python3-tk")
    cfg, _ = _config(args)
    launch(cfg)


def cmd_run(args):
    cfg, _ = _config(args)
    sim = Simulation(cfg, record_events=args.verbose)
    if args.verbose:
        sim.building.event_listener = lambda t, text: print(f"{t:8.1f} s  {text}")
    print_report(sim.run())


def cmd_compare(args):
    cfg, _ = _config(args)
    print(f"Same {cfg.duration:.0f} s of '{PROFILE_NAMES[cfg.traffic_profile]}' traffic "
          f"(seed {cfg.seed}) given to every strategy:")
    header = f"\n{'Measure':<38}" + "".join(f"{STRATEGY_NAMES[s]:>14}" for s in STRATEGIES)
    rows = [Simulation(cfg.with_overrides(strategy=s), record_events=False).run()
            for s in STRATEGIES]
    print(header)
    print("-" * len(header))
    for key, label in METRIC_LABELS.items():
        cells = "".join(f"{(f'{r[key]:.1f}' if isinstance(r[key], float) else r[key]):>14}"
                        for r in rows)
        print(f"{label:<38}{cells}")


def cmd_demo(args):
    """Prototype-1 style text demo: scripted calls, every event printed."""
    from elevator_sim.report import movement_chart

    cfg, _ = _config(args)
    cfg = cfg.with_overrides(cars=1, strategy=args.strategy or "scan")
    sim = Simulation(cfg, random_traffic=False, record_trace=True)
    sim.building.event_listener = lambda t, text: print(f"{t:7.1f} s  {text}")
    script = [(0, 0, 4), (0, 0, 7), (3, 2, 9), (6, 6, 1), (20, 8, 0), (25, 3, 5)]
    print(f"Scripted demo with {STRATEGY_NAMES[cfg.strategy]} - {len(script)} passengers\n")
    for at, origin, destination in script:
        sim.advance(at - sim.now)
        sim.add_passenger(origin, destination)
    sim.run_until_idle(max_time=600)
    print_report(sim.results())
    RESULTS.mkdir(exist_ok=True)
    path = movement_chart(sim.building.trace, cfg.floors, RESULTS / "demo_movement.png",
                          title=f"Car movement in the demo ({STRATEGY_NAMES[cfg.strategy]})")
    print(f"\nMovement chart saved to {path}")


def cmd_experiment(args):
    from elevator_sim.experiment import (apply_overrides, format_table, paired_comparison,
                                         run_experiment, save_results, summarise)
    from elevator_sim.report import make_all_charts, movement_chart

    cfg, exp = _config(args)
    if args.runs:
        exp.runs = args.runs
    if args.quick:
        exp.runs, exp.duration = 5, 1200.0
    exp = apply_overrides(exp, strategy=args.strategy, profile=args.traffic_profile,
                          cars=args.cars, arrival_rate=args.arrival_rate,
                          duration=args.duration, default_rate=cfg.arrival_rate)
    out = Path(args.out) if args.out else RESULTS
    n = len(exp.scenarios) * len(exp.profiles) * len(exp.strategies) * exp.runs
    print(f"Running {n} simulations ({exp.runs} seeds x {len(exp.strategies)} strategies x "
          f"{len(exp.profiles)} profiles x {len(exp.scenarios)} building set-ups)...")
    runs, waits = run_experiment(cfg, exp)
    summary = summarise(runs)
    comparison = paired_comparison(runs)
    save_results(runs, summary, comparison, out)
    print(format_table(summary))

    if not comparison.empty:
        print("\nSCAN/LOOK vs FCFS on identical traffic (average waiting time):")
    for _, r in comparison.iterrows():
        print(f"  {r.cars} car(s) {PROFILE_NAMES[r.profile]:<22} "
              f"{r.improvement_pct:5.1f}% shorter "
              f"({r.improvement_s:.1f} ± {r.improvement_ci95_s:.1f} s), "
              f"SCAN better in {r.wins}/{r.runs} runs")
    violations = int(runs.safety_violations.sum())
    unserved = int((~runs.all_served).sum())
    print(f"\nSafety violations in all runs: {violations}.  "
          f"Runs with an undelivered passenger: {unserved}.")

    charts = make_all_charts(summary, waits, out)
    sample = cfg.with_overrides(cars=3, arrival_rate=6, duration=300, strategy="scan")
    sim = Simulation(sample, record_events=False, record_trace=True)
    sim.run()
    charts.append(movement_chart(sim.building.trace, sample.floors,
                                 out / "movement_3_cars.png",
                                 title="Three cars under SCAN/LOOK, first 5 minutes"))
    print("\nFiles written to", out)
    for path in [out / "all_runs.csv", out / "summary.csv", out / "scan_vs_fcfs.csv", *charts]:
        print("  ", path.name)


def main(argv=None):
    _utf8_console()
    parser = argparse.ArgumentParser(description="Elevator Control System Simulation")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("gui", help="live graphical simulator (default)")
    _add_sim_options(p)
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("run", help="one headless simulation run")
    _add_sim_options(p)
    p.add_argument("-v", "--verbose", action="store_true", help="print every event")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("compare", help="compare the three strategies on the same traffic")
    _add_sim_options(p)
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("demo", help="scripted text demo + movement chart")
    _add_sim_options(p)
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("experiment", help="full statistical comparison with charts")
    _add_sim_options(p)
    p.add_argument("--runs", type=int, help="seeded runs per case (default 30)")
    p.add_argument("--quick", action="store_true", help="5 short runs per case, for a fast check")
    p.add_argument("--out", help="output folder (default: results)")
    p.set_defaults(func=cmd_experiment)

    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help")):
        argv = ["gui"] + argv          # no command given: open the GUI
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except ValueError as error:   # bad settings -> clear message, no traceback
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
