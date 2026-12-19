"""Batch experiments (proposal 4.3 'Statistical simulation runs').

Every strategy is run ``runs`` times for every traffic profile, each time with
a different random seed. Run i of every strategy uses the same seed, so the
three strategies are compared on exactly the same passengers (paired runs).
"""
from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .config import PROFILE_NAMES, STRATEGY_NAMES, ExperimentConfig, SimConfig
from .simulation import Simulation

KEY_METRICS = ["avg_wait", "p95_wait", "max_wait", "avg_journey", "distance",
               "stops", "reversals", "utilisation", "avg_occupancy", "left_behind",
               "door_reopens", "safety_violations"]
GROUP = ["cars", "arrival_rate", "profile", "strategy"]


def apply_overrides(exp: ExperimentConfig, *, strategy=None, profile=None, cars=None,
                    arrival_rate=None, duration=None, default_rate: float = 2.0) -> ExperimentConfig:
    """Narrow the study to the options given on the command line (None = not given)."""
    scenarios = exp.scenarios
    if cars is not None:      # keep the matching set-up, or make one for this many cars
        scenarios = ([s for s in scenarios if s.get("cars") == cars]
                     or [{"cars": cars, "arrival_rate": default_rate}])
    if arrival_rate is not None:
        scenarios = [{**s, "arrival_rate": arrival_rate} for s in scenarios]
    return replace(exp, scenarios=scenarios,
                   strategies=[strategy] if strategy else exp.strategies,
                   profiles=[profile] if profile else exp.profiles,
                   duration=exp.duration if duration is None else duration)


def run_experiment(base: SimConfig, exp: ExperimentConfig, progress=print):
    """Run every combination; return (one row per run, per-passenger waits)."""
    rows, waits = [], []
    total = len(exp.scenarios) * len(exp.profiles) * len(exp.strategies) * exp.runs
    done = 0
    started = time.time()
    for scenario in exp.scenarios:
        for profile in exp.profiles:
            for strategy in exp.strategies:
                for i in range(exp.runs):
                    cfg = base.with_overrides(strategy=strategy, traffic_profile=profile,
                                              seed=base.seed + i, duration=exp.duration,
                                              time_step=exp.time_step, **scenario)
                    sim = Simulation(cfg, record_events=False)
                    rows.append(sim.run())
                    if i == 0:   # keep individual waits of one run for box plots
                        for p in sim.building.metrics.delivered:
                            waits.append({"cars": cfg.cars, "arrival_rate": cfg.arrival_rate,
                                          "profile": profile, "strategy": strategy,
                                          "wait": p.wait_time})
                    done += 1
                    if progress and (done % 30 == 0 or done == total):
                        progress(f"  {done}/{total} runs finished "
                                 f"({time.time() - started:.0f} s)")
    return pd.DataFrame(rows), pd.DataFrame(waits)


def summarise(runs: pd.DataFrame) -> pd.DataFrame:
    """Mean and standard deviation of every key metric per scenario/strategy."""
    summary = runs.groupby(GROUP)[KEY_METRICS].agg(["mean", "std"])
    summary.columns = [f"{metric}_{stat}" for metric, stat in summary.columns]
    summary["runs"] = runs.groupby(GROUP).size()
    summary["all_runs_fully_served"] = runs.groupby(GROUP)["all_served"].all()
    return _in_natural_order(summary.reset_index())


def _in_natural_order(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort profiles and strategies in the order used in the proposal, not A-Z."""
    order_p = {p: i for i, p in enumerate(PROFILE_NAMES)}
    order_s = {s: i for i, s in enumerate(STRATEGY_NAMES)}
    keys = frame.assign(_p=frame.profile.map(order_p))
    if "strategy" in frame:
        keys = keys.assign(_s=frame.strategy.map(order_s))
    by = ["cars", "arrival_rate", "_p"] + (["_s"] if "strategy" in frame else [])
    return keys.sort_values(by).drop(columns=[c for c in ("_p", "_s") if c in keys])


def paired_comparison(runs: pd.DataFrame, better: str = "scan", worse: str = "fcfs",
                      metric: str = "avg_wait") -> pd.DataFrame:
    """How often, and by how much, ``better`` beat ``worse`` on the same traffic."""
    out = []
    keys = ["cars", "arrival_rate", "profile"]
    for group, frame in runs.groupby(keys):
        a = frame[frame.strategy == better].set_index("seed")[metric]
        b = frame[frame.strategy == worse].set_index("seed")[metric]
        common = a.index.intersection(b.index)
        if common.empty:
            continue
        diff = (b[common] - a[common]).to_numpy()
        half_width = 1.96 * diff.std(ddof=1) / np.sqrt(len(diff)) if len(diff) > 1 else 0.0
        out.append({
            **dict(zip(keys, group)),
            "metric": metric,
            f"{better}_mean": a[common].mean(),
            f"{worse}_mean": b[common].mean(),
            "improvement_s": diff.mean(),
            "improvement_ci95_s": half_width,
            "improvement_pct": 100 * diff.mean() / b[common].mean() if b[common].mean() else 0,
            "wins": int((diff > 0).sum()),
            "runs": len(diff),
        })
    if not out:     # only one of the two strategies was run
        return pd.DataFrame()
    return _in_natural_order(pd.DataFrame(out))


def format_table(summary: pd.DataFrame) -> str:
    """A readable text table for the console."""
    lines = []
    for (cars, rate), frame in summary.groupby(["cars", "arrival_rate"]):
        lines.append(f"\n{cars} car(s), {rate:g} passengers/min")
        lines.append(f"  {'Profile':<23}{'Strategy':<13}{'Avg wait':>10}{'Max wait':>10}"
                     f"{'Journey':>10}{'Distance':>10}{'Util %':>8}{'Unsafe':>8}")
        for _, r in frame.iterrows():
            lines.append(
                f"  {PROFILE_NAMES[r.profile]:<23}{STRATEGY_NAMES[r.strategy]:<13}"
                f"{r.avg_wait_mean:7.1f} s {r.max_wait_mean:7.1f} s {r.avg_journey_mean:7.1f} s"
                f"{r.distance_mean:10.0f}{r.utilisation_mean:8.1f}"
                f"{r.safety_violations_mean:8.0f}")
    return "\n".join(lines)


def save_results(runs: pd.DataFrame, summary: pd.DataFrame, comparison: pd.DataFrame,
                 out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    runs.to_csv(out_dir / "all_runs.csv", index=False)
    summary.round(3).to_csv(out_dir / "summary.csv", index=False)
    comparison.round(3).to_csv(out_dir / "scan_vs_fcfs.csv", index=False)
