"""Performance measures collected during a run (proposal 4.1 'Built-in metrics')."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .building import Building
    from .models import Passenger


class Metrics:
    def __init__(self):
        self.delivered: list["Passenger"] = []
        self.left_behind = 0      # people refused because their car was full
        self.full_bypasses = 0    # a full car passed a floor where people waited
        self.door_reopens = 0
        self.door_alarms = 0

    def record_delivery(self, p: "Passenger") -> None:
        self.delivered.append(p)

    def summary(self, b: "Building", end_time: float | None = None) -> dict:
        """All numbers for one run, as a flat dictionary (one row of a table)."""
        end_time = b.now if end_time is None else end_time
        cfg = b.cfg
        waits = np.array([p.wait_time for p in self.delivered], dtype=float)
        trips = np.array([p.journey_time for p in self.delivered], dtype=float)

        def stat(values, func):
            return float(func(values)) if values.size else 0.0

        # People still waiting count towards the longest wait too.
        still_waiting = [b.now - p.arrival_time for p in b.passengers if p.board_time is None]
        max_wait = max([stat(waits, np.max)] + still_waiting)
        long_waits = int(np.sum(waits > cfg.starvation_limit)) + sum(
            1 for w in still_waiting if w > cfg.starvation_limit)

        cars = b.elevators
        moving = sum(car.moving_time for car in cars)
        occupancy = (sum(car.load_time for car in cars) / (cfg.capacity * moving) * 100
                     if moving else 0.0)
        utilisation = (np.mean([car.busy_time for car in cars]) / end_time * 100
                       if end_time > 0 else 0.0)
        return {
            "passengers": len(b.passengers),
            "served": len(self.delivered),
            "all_served": len(self.delivered) == len(b.passengers),
            "avg_wait": stat(waits, np.mean),
            "p95_wait": stat(waits, lambda v: np.percentile(v, 95)),
            "max_wait": max_wait,
            "avg_journey": stat(trips, np.mean),
            "max_journey": stat(trips, np.max),
            "distance": sum(car.distance for car in cars),
            "stops": sum(car.stops for car in cars),
            "reversals": sum(car.reversals for car in cars),
            "utilisation": float(utilisation),
            "avg_occupancy": float(occupancy),
            "max_load": max(car.max_load_seen for car in cars),
            "left_behind": self.left_behind,
            "full_bypasses": self.full_bypasses,
            "door_reopens": self.door_reopens,
            "door_alarms": self.door_alarms,
            "long_waits": long_waits,
            "safety_violations": len(b.safety.violations),
            "sim_time": end_time,
        }


METRIC_LABELS = {
    "passengers": "Passengers generated",
    "served": "Passengers delivered",
    "avg_wait": "Average waiting time (s)",
    "p95_wait": "95th-percentile wait (s)",
    "max_wait": "Maximum waiting time (s)",
    "avg_journey": "Average journey time (s)",
    "max_journey": "Maximum journey time (s)",
    "distance": "Distance travelled (floors)",
    "stops": "Number of stops",
    "reversals": "Direction reversals",
    "utilisation": "Car utilisation (%)",
    "avg_occupancy": "Average occupancy while moving (%)",
    "max_load": "Highest load seen (persons)",
    "left_behind": "People left behind (car full)",
    "full_bypasses": "Floors bypassed by a full car",
    "door_reopens": "Door re-openings",
    "door_alarms": "Door alarms",
    "long_waits": "Waits over the starvation limit",
    "safety_violations": "Safety violations",
}
