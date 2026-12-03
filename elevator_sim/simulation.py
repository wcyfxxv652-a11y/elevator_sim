"""Glue between SimPy and the building.

Two SimPy processes run side by side:
  * the traffic generator (Poisson passenger arrivals), and
  * the controller scan cycle, which calls Building.step() every time_step
    seconds - the way a real elevator controller (PLC) scans its inputs.
"""
from __future__ import annotations

import simpy

from .building import Building
from .config import STRATEGY_NAMES, SimConfig
from .controllers import make_controller
from .traffic import TrafficGenerator


class Simulation:
    def __init__(self, config: SimConfig, *, random_traffic: bool = True,
                 record_events: bool = True, record_trace: bool = False):
        self.cfg = config.validate()
        self.env = simpy.Environment()
        self.controller = make_controller(config.strategy)
        self.building = Building(config, self.controller,
                                 record_events=record_events, record_trace=record_trace)
        self.traffic = None
        if random_traffic:
            self.traffic = TrafficGenerator(self.env, self.building, config)
            self.env.process(self.traffic.run())
        self.env.process(self._scan_cycle())

    def _scan_cycle(self):
        dt = self.cfg.time_step
        while True:
            yield self.env.timeout(dt)
            self.building.step(dt, self.env.now)

    # ------------------------------------------------------------ control
    @property
    def now(self) -> float:
        return self.env.now

    def advance(self, seconds: float) -> None:
        """Run the simulation forward by ``seconds`` of simulated time."""
        if seconds > 0:
            self.env.run(until=self.env.now + seconds)

    def add_passenger(self, origin: int, destination: int):
        """Put a passenger on a landing right now (manual or scripted traffic)."""
        return self.building.new_passenger(origin, destination, self.env.now)

    def run(self, drain: bool = True) -> dict:
        """Run the full traffic period, then let the cars finish all trips."""
        self.env.run(until=self.cfg.duration)
        if drain:
            limit = self.cfg.duration + self.cfg.drain_limit
            while not self.building.all_delivered() and self.env.now < limit:
                self.advance(min(10.0, limit - self.env.now))
        return self.results()

    def run_until_idle(self, max_time: float = 3600.0, step: float = 1.0) -> None:
        """Scripted scenarios: run until nobody is waiting or riding."""
        limit = self.env.now + max_time
        while self.env.now < limit:
            self.advance(step)
            b = self.building
            if b.all_delivered() and all(car.state.name == "IDLE" for car in b.elevators):
                return

    def results(self) -> dict:
        row = {
            "strategy": self.cfg.strategy,
            "strategy_name": STRATEGY_NAMES[self.cfg.strategy],
            "profile": self.cfg.traffic_profile,
            "cars": self.cfg.cars,
            "arrival_rate": self.cfg.arrival_rate,
            "seed": self.cfg.seed,
        }
        row.update(self.building.metrics.summary(self.building, self.env.now))
        return row
