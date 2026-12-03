"""Random passenger traffic (proposal 4.1 'Realistic traffic profiles').

Arrivals follow a Poisson process: the gaps between passengers are drawn from
an exponential distribution. A fixed random seed makes the traffic identical
for every strategy, so they are compared on exactly the same passengers.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import simpy

if TYPE_CHECKING:
    from .building import Building
    from .config import SimConfig

LOBBY = 0

# Share of trips of each type for every profile: (from lobby, to lobby, inter-floor)
PROFILE_MIX = {
    "uniform": None,                 # origin and destination fully random
    "up_peak": (0.80, 0.10, 0.10),   # morning: people arrive at work
    "down_peak": (0.10, 0.80, 0.10), # evening: people go home
}


class TrafficGenerator:
    def __init__(self, env: simpy.Environment, building: "Building", config: "SimConfig"):
        self.env = env
        self.building = building
        self.floors = config.floors
        self.profile = config.traffic_profile
        self.rate = config.arrival_rate / 60.0      # passengers per second
        self.stop_time = config.duration
        self.rng = np.random.default_rng(config.seed)
        self.created = 0
        self.enabled = True     # the GUI can switch random passengers off and on

    def run(self):
        """SimPy process: create passengers until the end of the traffic period."""
        while self.rate > 0:
            gap = self.rng.exponential(1.0 / self.rate)
            if self.env.now + gap > self.stop_time:
                return
            yield self.env.timeout(gap)
            origin, destination = self.pick_trip()   # drawn even when paused, so the
            if self.enabled:                         # random sequence stays the same
                self.building.new_passenger(origin, destination, self.env.now)
                self.created += 1

    def _random_floor(self, low: int = 0) -> int:
        return int(self.rng.integers(low, self.floors))

    def _inter_floor(self) -> tuple[int, int]:
        origin = self._random_floor()
        destination = int(self.rng.integers(0, self.floors - 1))
        if destination >= origin:
            destination += 1
        return origin, destination

    def pick_trip(self) -> tuple[int, int]:
        mix = PROFILE_MIX[self.profile]
        if mix is None:
            return self._inter_floor()
        from_lobby, to_lobby, _ = mix
        r = self.rng.random()
        if r < from_lobby:
            return LOBBY, self._random_floor(low=1)
        if r < from_lobby + to_lobby:
            return self._random_floor(low=1), LOBBY
        return self._inter_floor()
