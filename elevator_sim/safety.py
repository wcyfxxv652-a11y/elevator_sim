"""Software safety monitor: checks the invariants every scan cycle
(proposal 4.3 'Invariant checks').

The monitor never changes the simulation; it only records violations, so a
test or a report can prove that none happened.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .models import EPS, Direction

if TYPE_CHECKING:
    from .building import Building
    from .config import SimConfig


@dataclass
class Violation:
    time: float
    car: str
    rule: str


class SafetyMonitor:
    RULES = (
        "Car never moves unless the doors are fully closed",
        "Car never goes below floor 0 or above the top floor",
        "Load never exceeds the rated capacity",
        "Doors only open when the car is level with a floor",
        "A moving car always has a travel direction",
    )

    def __init__(self, config: "SimConfig", max_records: int = 1000):
        self.top = config.floors - 1
        self.violations: list[Violation] = []
        self.checks = 0
        self.max_records = max_records

    def _fail(self, now: float, car, rule: str) -> None:
        if len(self.violations) < self.max_records:
            self.violations.append(Violation(now, car.name, rule))

    def check(self, b: "Building") -> None:
        for car in b.elevators:
            self.checks += 1
            pos = car.position
            if car.state.is_moving and car.door_pos > EPS:
                self._fail(b.now, car, self.RULES[0])
            if pos < -EPS or pos > self.top + EPS:
                self._fail(b.now, car, self.RULES[1])
            if car.load > car.capacity:
                self._fail(b.now, car, self.RULES[2])
            if car.door_pos > EPS and abs(pos - round(pos)) > EPS:
                self._fail(b.now, car, self.RULES[3])
            if car.state.is_moving and car.direction is Direction.NONE:
                self._fail(b.now, car, self.RULES[4])

    @property
    def ok(self) -> bool:
        return not self.violations
