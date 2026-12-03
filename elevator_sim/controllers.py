"""Scheduling strategies (the *policy*), swappable with one setting.

Every controller answers three questions:
  dispatch(call)            which car should answer a new hall call?
  next_direction(car)       standing at a floor, which way should the car go?
  should_stop(car, floor)   while passing ``floor``, should the car stop?

Adding a new strategy = writing one small subclass and registering it in
``CONTROLLERS`` at the bottom of this file.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .models import Direction, HallCall

if TYPE_CHECKING:
    from .building import Building
    from .elevator import Elevator


class Controller:
    """Base class with helpers shared by all strategies."""

    key = "base"
    name = "Base controller"

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def hall_requests(car: "Elevator", b: "Building") -> list[HallCall]:
        """Hall calls this car should serve. A full car ignores them (it
        cannot pick anyone up), which also prevents deadlocks."""
        if car.is_full:
            return []
        return b.calls_assigned_to(car)

    def request_floors(self, car: "Elevator", b: "Building") -> set[int]:
        return set(car.cabin_calls) | {c.floor for c in self.hall_requests(car, b)}

    def has_requests_beyond(self, car: "Elevator", floor: int,
                            direction: Direction, b: "Building") -> bool:
        if direction is Direction.NONE:
            return False
        return any((f - floor) * direction > 0 for f in self.request_floors(car, b))

    @staticmethod
    def candidate_cars(b: "Building") -> list["Elevator"]:
        """Cars that can still take passengers (all cars if every car is full)."""
        free = [car for car in b.elevators if not car.is_full]
        return free or list(b.elevators)

    def pending_count(self, car: "Elevator", b: "Building") -> int:
        return len(car.cabin_calls) + len(b.calls_assigned_to(car))

    # Optional: re-check earlier assignments every ``rebalance_interval`` s.
    rebalance_interval: float | None = None

    def rebalance(self, b: "Building") -> None:
        """Default: an assignment, once made, is kept."""

    # -- the three decisions --------------------------------------------------
    def dispatch(self, call: HallCall, b: "Building") -> "Elevator":
        raise NotImplementedError

    def next_direction(self, car: "Elevator", b: "Building") -> Direction:
        raise NotImplementedError

    def should_stop(self, car: "Elevator", floor: int, b: "Building") -> bool:
        raise NotImplementedError


class FCFSController(Controller):
    """First-Come-First-Served: requests are served strictly in the order the
    buttons were pressed. The car drives straight to the oldest request and
    does not stop at floors in between (the textbook baseline)."""

    key = "fcfs"
    name = "FCFS"

    def _queue(self, car, b):
        items = [(t, f, Direction.NONE) for f, t in car.cabin_calls.items()]
        items += [(c.time, c.floor, c.direction) for c in self.hall_requests(car, b)]
        return sorted(items, key=lambda item: (item[0], item[1]))

    def dispatch(self, call, b):
        return min(self.candidate_cars(b),
                   key=lambda car: (self.pending_count(car, b), car.cid))

    def next_direction(self, car, b):
        queue = self._queue(car, b)
        if not queue:
            return Direction.NONE
        _, floor, call_dir = queue[0]
        if floor == car.floor:
            return call_dir
        return Direction.towards(car.floor, floor)

    def should_stop(self, car, floor, b):
        queue = self._queue(car, b)
        return bool(queue) and queue[0][1] == floor

    def has_requests_beyond(self, car, floor, direction, b):
        # FCFS only ever travels towards the oldest request.
        queue = self._queue(car, b)
        return bool(queue) and (queue[0][1] - floor) * direction > 0


class NearestCarController(Controller):
    """Nearest-Car / Shortest-Seek-First: each call goes to the closest car,
    and each car always heads for its closest pending request."""

    key = "nearest"
    name = "Nearest-Car"

    def dispatch(self, call, b):
        return min(self.candidate_cars(b),
                   key=lambda car: (abs(car.position - call.floor),
                                    self.pending_count(car, b), car.cid))

    def _nearest(self, car, floor, b):
        """The closest pending request as (floor, call direction), or None."""
        options = [(f, Direction.NONE, t) for f, t in car.cabin_calls.items()]
        options += [(c.floor, c.direction, c.time) for c in self.hall_requests(car, b)]
        if not options:
            return None

        def rank(option):
            target, _, time = option
            same_way = Direction.towards(floor, target) is car.direction
            return abs(target - floor), not same_way, time

        target, call_dir, _ = min(options, key=rank)
        return target, call_dir

    def next_direction(self, car, b):
        nearest = self._nearest(car, car.floor, b)
        if nearest is None:
            return Direction.NONE
        target, call_dir = nearest
        if target == car.floor:
            return call_dir
        return Direction.towards(car.floor, target)

    def should_stop(self, car, floor, b):
        if floor in car.cabin_calls:
            return True
        return any(c.floor == floor for c in self.hall_requests(car, b))

    def has_requests_beyond(self, car, floor, direction, b):
        # Keep going only while the closest request still lies ahead.
        nearest = self._nearest(car, floor, b)
        return nearest is not None and (nearest[0] - floor) * direction > 0


class ScanController(Controller):
    """SCAN/LOOK collective control: keep going in the current direction and
    serve every cabin call and every same-direction hall call on the way;
    reverse at the last request (LOOK) instead of the end of the shaft."""

    key = "scan"
    name = "SCAN/LOOK"
    rebalance_interval = 2.0   # seconds between re-checks of assignments
    rebalance_margin = 5.0     # only switch cars if it saves at least this much

    def _best_car(self, call, b):
        return min(self.candidate_cars(b),
                   key=lambda car: (b.estimate_eta(car, call.floor, call.direction),
                                    car.cid))

    def dispatch(self, call, b):
        # Load-aware "estimated time of arrival" dispatching.
        return self._best_car(call, b)

    def rebalance(self, b):
        """Dynamic re-assignment: if, since the call was assigned, another car
        has become clearly quicker (e.g. it just became free), hand it over."""
        if len(b.elevators) < 2:
            return
        for call in sorted(b.hall_calls.values(), key=lambda c: c.time):
            if call.assigned_car is None:
                continue
            current = b.elevators[call.assigned_car]
            best = self._best_car(call, b)
            if best is current:
                continue
            saving = (b.estimate_eta(current, call.floor, call.direction)
                      - b.estimate_eta(best, call.floor, call.direction))
            if saving > self.rebalance_margin:
                call.assigned_car = best.cid
                b.log(f"Floor {call.floor} {call.direction.arrow} call moved from "
                      f"car {current.name} to car {best.name} (≈{saving:.0f} s sooner)")

    def _work_in(self, d, car, floors, halls):
        if any((f - car.floor) * d > 0 for f in floors):
            return True
        return any(c.floor == car.floor and c.direction is d for c in halls)

    def next_direction(self, car, b):
        halls = self.hall_requests(car, b)
        floors = set(car.cabin_calls) | {c.floor for c in halls}
        if not floors:
            return Direction.NONE
        d = car.direction
        if d is not Direction.NONE:
            if self._work_in(d, car, floors, halls):
                return d
            if self._work_in(d.opposite, car, floors, halls):
                return d.opposite
        # Car was idle: answer the oldest call at this floor, else go to the nearest request.
        here = sorted((c for c in halls if c.floor == car.floor), key=lambda c: c.time)
        if here:
            return here[0].direction
        nearest = min(floors, key=lambda f: (abs(f - car.floor), f))
        return Direction.towards(car.floor, nearest)

    def should_stop(self, car, floor, b):
        if floor in car.cabin_calls:
            return True
        halls = self.hall_requests(car, b)
        d = car.direction
        if any(c.floor == floor and c.direction is d for c in halls):
            return True
        # Turn-around point: a call for the other direction and nothing beyond.
        if any(c.floor == floor for c in halls):
            return not self.has_requests_beyond(car, floor, d, b)
        return False


CONTROLLERS = {cls.key: cls for cls in (FCFSController, NearestCarController, ScanController)}


def make_controller(key: str) -> Controller:
    try:
        return CONTROLLERS[key]()
    except KeyError:
        raise ValueError(f"Unknown strategy '{key}'. Choose from: {', '.join(CONTROLLERS)}")
