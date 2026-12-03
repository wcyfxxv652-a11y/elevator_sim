"""The building: floors with waiting passengers, hall-call buttons and the cars.

``Building.step()`` is one controller scan cycle. It
  1. hands calls held by full cars back to the dispatcher (load-aware),
  2. dispatches every unassigned hall call to a car,
  3. advances every car's state machine,
  4. lets the safety monitor check the invariants.
"""
from __future__ import annotations

from collections import deque

from .config import SimConfig
from .controllers import Controller
from .elevator import Elevator
from .metrics import Metrics
from .models import Direction, HallCall, Passenger
from .safety import SafetyMonitor


class Building:
    def __init__(self, config: SimConfig, controller: Controller, *,
                 record_events: bool = True, record_trace: bool = False):
        self.cfg = config
        self.floors = config.floors
        self.controller = controller
        self.elevators = [Elevator(i, config, self._parking_floor(i))
                          for i in range(config.cars)]
        self.waiting: list[list[Passenger]] = [[] for _ in range(self.floors)]
        self.hall_calls: dict[tuple[int, Direction], HallCall] = {}
        self.passengers: list[Passenger] = []
        self.metrics = Metrics()
        self.safety = SafetyMonitor(config)
        self.now = 0.0
        self._next_pid = 1
        self._last_rebalance = 0.0

        self.record_events = record_events
        self.events: deque[tuple[float, str]] = deque(maxlen=400)
        self.event_listener = None      # optional function(time, text)
        self.record_trace = record_trace
        self.trace: list[tuple[float, list[float]]] = []

    def _parking_floor(self, index: int) -> int:
        """Spread the cars over the building at the start (car A at floor 0)."""
        if self.cfg.cars == 1:
            return 0
        return round(index * (self.cfg.floors - 1) / self.cfg.cars)

    # --------------------------------------------------------------- events
    def log(self, text: str, car: Elevator | None = None, time: float | None = None) -> None:
        if not self.record_events:
            return
        if car is not None:
            text = f"Car {car.name}: {text}"
        time = self.now if time is None else time
        self.events.append((time, text))
        if self.event_listener:
            self.event_listener(time, text)

    # ----------------------------------------------------------- passengers
    def new_passenger(self, origin: int, destination: int, time: float) -> Passenger:
        """Create a passenger who arrives at ``origin`` at ``time``."""
        if not (0 <= origin < self.floors and 0 <= destination < self.floors):
            raise ValueError("Floor number out of range")
        p = Passenger(self._next_pid, origin, destination, time)
        self._next_pid += 1
        self.add_passenger(p)
        return p

    def add_passenger(self, p: Passenger) -> None:
        self.passengers.append(p)
        self.waiting[p.origin].append(p)
        key = (p.origin, p.direction)
        if key not in self.hall_calls:
            self.hall_calls[key] = HallCall(p.origin, p.direction, p.arrival_time)
            self.log(f"Hall call floor {p.origin} {p.direction.arrow} "
                     f"(P{p.pid} going to {p.destination})", time=p.arrival_time)

    def count_waiting(self, floor: int, direction: Direction | None = None) -> int:
        if direction is None:
            return len(self.waiting[floor])
        return sum(1 for p in self.waiting[floor] if p.direction is direction)

    def take_waiting(self, floor: int, direction: Direction | None) -> Passenger | None:
        """Remove and return the first person in line (optionally for one direction)."""
        for p in self.waiting[floor]:
            if direction is None or p.direction is direction:
                self.waiting[floor].remove(p)
                return p
        return None

    def passenger_boarded(self, p: Passenger, car: Elevator) -> None:
        if self.count_waiting(p.origin, p.direction) == 0:
            self.hall_calls.pop((p.origin, p.direction), None)   # button light goes off
        self.log(f"P{p.pid} boarded at floor {p.origin} -> {p.destination} "
                 f"[{car.load}/{car.capacity}, {car.spaces} free]", car)

    def passenger_delivered(self, p: Passenger, car: Elevator) -> None:
        self.metrics.record_delivery(p)
        self.log(f"P{p.pid} left at floor {p.destination} "
                 f"(waited {p.wait_time:.1f} s, trip {p.journey_time:.1f} s)", car)

    @property
    def total_waiting(self) -> int:
        return sum(len(q) for q in self.waiting)

    @property
    def total_on_board(self) -> int:
        return sum(car.load for car in self.elevators)

    def all_delivered(self) -> bool:
        return all(p.is_delivered for p in self.passengers)

    # ------------------------------------------------------------ hall calls
    def calls_assigned_to(self, car: Elevator) -> list[HallCall]:
        return [c for c in self.hall_calls.values() if c.assigned_car == car.cid]

    def release_call(self, floor: int, direction: Direction) -> None:
        """Give a call back to the dispatcher (e.g. its car is full)."""
        call = self.hall_calls.get((floor, direction))
        if call is not None:
            call.assigned_car = None

    def _redistribute_from_full_cars(self) -> None:
        if all(car.is_full for car in self.elevators):
            return
        for car in self.elevators:
            if car.is_full:
                for call in self.calls_assigned_to(car):
                    call.assigned_car = None

    def _dispatch_pending(self) -> None:
        for call in sorted(self.hall_calls.values(), key=lambda c: c.time):
            if call.assigned_car is None:
                car = self.controller.dispatch(call, self)
                call.assigned_car = car.cid
                if self.cfg.cars > 1:
                    self.log(f"Floor {call.floor} {call.direction.arrow} call "
                             f"assigned to car {car.name}")

    # ----------------------------------------------------------------- ETA
    def stop_time_estimate(self) -> float:
        c = self.cfg
        return c.door_open_time + c.boarding_time + c.door_hold_time + c.door_close_time

    def estimate_eta(self, car: Elevator, floor: int,
                     direction: Direction = Direction.NONE) -> float:
        """Rough time (s) until ``car`` can pick someone up at ``floor``.

        Used by the SCAN dispatcher and by the landing display. It follows the
        car's current sweep: go on to the end of the sweep, reverse, and so on.
        """
        c = self.cfg
        pos = car.position
        d = car.direction
        req = set(car.cabin_calls) | {h.floor for h in self.calls_assigned_to(car)}
        req.discard(floor)

        delay = 0.0
        if car.state.is_door_state:
            delay = c.door_hold_time + c.door_close_time * max(car.door_pos, 0.5)
        if not req or d is Direction.NONE:
            path = abs(floor - pos)
            stops = 0
        else:
            ahead = (floor - pos) * d >= 0
            if ahead and direction in (d, Direction.NONE):
                path = abs(floor - pos)
                stops = sum(1 for f in req if (f - pos) * d > 0 and (floor - f) * d > 0)
            else:
                far = max(req | {pos}) if d is Direction.UP else min(req | {pos})
                if direction is d and not ahead:      # must come all the way round
                    near = min(req | {floor}) if d is Direction.UP else max(req | {floor})
                    path = abs(far - pos) + abs(far - near) + abs(floor - near)
                else:
                    path = abs(far - pos) + abs(far - floor)
                stops = len(req)
        eta = delay + path * c.floor_travel_time + stops * self.stop_time_estimate()
        if car.is_full:
            eta += 10_000.0   # a full car cannot pick anyone up
        return eta

    # ----------------------------------------------------------------- step
    def step(self, dt: float, now: float) -> None:
        self.now = now
        self._redistribute_from_full_cars()
        interval = self.controller.rebalance_interval
        if interval and now - self._last_rebalance >= interval - 1e-9:
            self._last_rebalance = now
            self.controller.rebalance(self)
        self._dispatch_pending()
        for car in self.elevators:
            car.step(dt, self)
        self.safety.check(self)
        if self.record_trace:
            self.trace.append((now, [car.position for car in self.elevators]))
