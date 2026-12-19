"""Simulation settings: default values, loading from config.json, validation.

Every number the simulator uses lives here, so the whole system can be
re-configured without touching the code (proposal section 6.2).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

STRATEGIES = ("fcfs", "nearest", "scan")
STRATEGY_NAMES = {
    "fcfs": "FCFS",
    "nearest": "Nearest-Car",
    "scan": "SCAN/LOOK",
}

PROFILES = ("uniform", "up_peak", "down_peak")
PROFILE_NAMES = {
    "uniform": "Uniform (inter-floor)",
    "up_peak": "Morning up-peak",
    "down_peak": "Evening down-peak",
}

DEFAULT_CONFIG_FILE = Path(__file__).resolve().parent.parent / "config.json"


@dataclass
class SimConfig:
    """All parameters of one simulation run (times are in seconds)."""

    floors: int = 10                 # floors are numbered 0 .. floors-1
    cars: int = 1                    # number of elevator cars
    capacity: int = 8                # persons per car
    floor_travel_time: float = 2.0   # time between adjacent floors
    door_open_time: float = 2.0
    door_close_time: float = 2.0
    door_hold_time: float = 4.0      # minimum time the doors stay fully open
    boarding_time: float = 1.0       # time for one person to enter or leave
    time_step: float = 0.1           # controller scan cycle
    strategy: str = "scan"
    traffic_profile: str = "uniform"
    arrival_rate: float = 2.0        # passengers per minute (Poisson mean)
    duration: float = 3600.0         # how long passengers keep arriving
    drain_limit: float = 1800.0      # extra time allowed to finish all trips
    seed: int = 42
    door_alarm_time: float = 15.0    # door blocked this long -> alarm
    starvation_limit: float = 300.0  # waits longer than this are flagged

    def validate(self) -> "SimConfig":
        """Raise ValueError if any setting is outside its allowed range."""
        problems = []
        if not 3 <= self.floors <= 40:
            problems.append("floors must be between 3 and 40")
        if not 1 <= self.cars <= 6:
            problems.append("cars must be between 1 and 6")
        if not 1 <= self.capacity <= 40:
            problems.append("capacity must be between 1 and 40")
        for name in ("floor_travel_time", "door_open_time", "door_close_time",
                     "boarding_time", "time_step", "duration"):
            if getattr(self, name) <= 0:
                problems.append(f"{name} must be greater than 0")
        for name in ("door_hold_time", "drain_limit", "arrival_rate"):
            if getattr(self, name) < 0:
                problems.append(f"{name} cannot be negative")
        if self.time_step > min(self.floor_travel_time, self.door_open_time,
                                self.door_close_time, self.boarding_time):
            problems.append("time_step must not be longer than any travel or door time")
        if self.strategy not in STRATEGIES:
            problems.append(f"strategy must be one of {', '.join(STRATEGIES)}")
        if self.traffic_profile not in PROFILES:
            problems.append(f"traffic_profile must be one of {', '.join(PROFILES)}")
        if problems:
            raise ValueError("Invalid configuration: " + "; ".join(problems))
        return self

    def with_overrides(self, **changes) -> "SimConfig":
        """Return a copy with the given settings changed (None values are ignored)."""
        changes = {k: v for k, v in changes.items() if v is not None}
        return replace(self, **changes).validate()

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ExperimentConfig:
    """Settings for the batch comparison of strategies (proposal section 4.3)."""

    runs: int = 30
    duration: float = 3600.0
    time_step: float = 0.5
    strategies: list = field(default_factory=lambda: list(STRATEGIES))
    profiles: list = field(default_factory=lambda: list(PROFILES))
    scenarios: list = field(default_factory=lambda: [
        {"cars": 1, "arrival_rate": 2.0},
        {"cars": 3, "arrival_rate": 6.0},
    ])


def _build(cls, data: dict, section: str):
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"Unknown setting(s) in '{section}' of config file: "
                         + ", ".join(sorted(unknown)))
    return cls(**data)


def load_config(path: str | Path | None = None) -> tuple[SimConfig, ExperimentConfig]:
    """Read config.json. Missing keys, or a missing default file, fall back to
    defaults. A file the user asked for by name must exist."""
    if path and not Path(path).is_file():
        raise ValueError(f"Config file not found: {path}")
    path = Path(path) if path else DEFAULT_CONFIG_FILE
    if not path.exists():
        return SimConfig().validate(), ExperimentConfig()
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    sim = _build(SimConfig, data.get("simulation", {}), "simulation").validate()
    experiment = _build(ExperimentConfig, data.get("experiment", {}), "experiment")
    return sim, experiment
