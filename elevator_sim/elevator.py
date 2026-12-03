"""The elevator car, modelled as a finite-state machine (proposal 4.1 and 6.1).

States:  IDLE -> MOVING_UP / MOVING_DOWN -> DOORS_OPENING -> DOORS_OPEN
         -> DOORS_CLOSING -> IDLE (or straight back to moving).
A new passenger, or a blocked door, during DOORS_CLOSING sends the car back to
DOORS_OPENING (door-reopen safety rule).

The car is the *mechanism*: it moves, opens doors and carries people. Where to
go and where to stop is the *policy*, asked from the controller.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .config import SimConfig
from .models import EPS, Direction, ElevatorState, Passenger

if TYPE_CHECKING:  # only for type hints, avoids a circular import
    from .building import Building

S = ElevatorState


class Elevator:
    """One elevator car."""

    def __init__(self, cid: int, config: SimConfig, start_floor: int = 0):
        self.cid = cid
        self.name = chr(ord("A") + cid)
        self.cfg = config
        self.capacity = config.capacity

        # --- physical state -------------------------------------------------
        self.floor = start_floor          # last floor the car was level with
        self.direction = Direction.NONE   # direction it is travelling / serving
        self.state = S.IDLE
        self.progress = 0.0               # seconds travelled since leaving self.floor
        self.door_pos = 0.0               # 0 = fully closed, 1 = fully open
        self.passengers: list[Passenger] = []
        self.cabin_calls: dict[int, float] = {}   # destination floor -> time pressed

        # --- door control ---------------------------------------------------
        self.timer = 0.0                  # countdown while the doors are open
        self.hold_started = False
        self.obstructed_until = -math.inf
        self._blocked_since: float | None = None
        self._alarm_raised = False
        self._left_behind_counted = False

        # --- statistics -----------------------------------------------------
        self.distance = 0                 # floors travelled
        self.stops = 0
        self.reversals = 0
        self.door_reopens = 0
        self.busy_time = 0.0
        self.moving_time = 0.0
        self.load_time = 0.0              # integral of (people on board) dt while moving
        self.max_load_seen = 0
        self._last_move_dir = Direction.NONE

    # ------------------------------------------------------------------ info
    @property
    def load(self) -> int:
        return len(self.passengers)

    @property
    def spaces(self) -> int:
        return self.capacity - self.load

    @property
    def is_full(self) -> bool:
        return self.load >= self.capacity

    @property
    def position(self) -> float:
        """Exact height of the car, in floors (e.g. 3.5 = half-way 3 -> 4)."""
        if self.state.is_moving:
            return self.floor + self.direction * self.progress / self.cfg.floor_travel_time
        return float(self.floor)

    def is_obstructed(self, now: float) -> bool:
        return now < self.obstructed_until - EPS

    def obstruct(self, now: float, seconds: float = 5.0) -> None:
        """Simulate a person or object blocking the door sensor."""
        self.obstructed_until = now + seconds

    def clear_obstruction(self) -> None:
        self.obstructed_until = -math.inf

    def __repr__(self) -> str:
        return (f"<Car {self.name} floor={self.position:.2f} {self.state.value} "
                f"{self.direction.name} load={self.load}/{self.capacity}>")

    # ------------------------------------------------------------- main loop
    def step(self, dt: float, b: "Building") -> None:
        """Advance this car by one controller scan cycle of length dt."""
        if self.state is not S.IDLE:
            self.busy_time += dt

        if self.state is S.IDLE:
            self._plan(b)

        elif self.state.is_moving:
            self.moving_time += dt
            self.load_time += self.load * dt
            self.progress += dt
            if self.progress >= self.cfg.floor_travel_time - EPS:
                self._arrive(b)

        elif self.state is S.DOORS_OPENING:
            self.door_pos = min(1.0, self.door_pos + dt / self.cfg.door_open_time)
            if self.door_pos >= 1.0 - EPS:
                self.door_pos = 1.0
                self.state = S.DOORS_OPEN
                self.timer = 0.0
                self._doors_open_step(b)

        elif self.state is S.DOORS_OPEN:
            self.timer -= dt
            self._doors_open_step(b)

        elif self.state is S.DOORS_CLOSING:
            reason = self._reopen_reason(b)
            if reason:
                self.state = S.DOORS_OPENING          # doors reverse from where they are
                self.door_reopens += 1
                b.metrics.door_reopens += 1
                b.log(f"Door re-opened at floor {self.floor} ({reason})", self)
                return
            self.door_pos = max(0.0, self.door_pos - dt / self.cfg.door_close_time)
            if self.door_pos <= EPS:
                self.door_pos = 0.0
                self.state = S.IDLE
                self._blocked_since = None
                self._alarm_raised = False
                self._plan(b)

    # ------------------------------------------------------------- planning
    def _plan(self, b: "Building") -> None:
        """Doors are closed and the car is level with a floor: decide what next."""
        ctrl = b.controller
        d = ctrl.next_direction(self, b)
        if d is Direction.NONE:
            self.direction = Direction.NONE
            return
        if self._can_serve_here(d, b):
            self.direction = d
            self._begin_stop(b, reason="call at this floor")
        elif ctrl.has_requests_beyond(self, self.floor, d, b):
            self._start_moving(d, b)
        else:  # defensive: never move towards an empty part of the shaft
            self.direction = Direction.NONE

    def _start_moving(self, d: Direction, b: "Building") -> None:
        if self._last_move_dir is not Direction.NONE and d is not self._last_move_dir:
            self.reversals += 1
        self._last_move_dir = d
        self.direction = d
        self.progress = 0.0
        self.state = S.MOVING_UP if d is Direction.UP else S.MOVING_DOWN

    def _arrive(self, b: "Building") -> None:
        """The car has just become level with the next floor."""
        self.floor += int(self.direction)
        self.progress = 0.0
        self.distance += 1
        ctrl = b.controller
        if ctrl.should_stop(self, self.floor, b):
            self.cabin_calls.pop(self.floor, None)
            self.direction = ctrl.next_direction(self, b)
            self._begin_stop(b, reason="requested stop")
        elif not ctrl.has_requests_beyond(self, self.floor, self.direction, b):
            self.state = S.IDLE                      # nothing further ahead: re-plan
            self._plan(b)
        elif self.is_full and b.count_waiting(self.floor, self.direction):
            b.metrics.full_bypasses += 1
            b.log(f"FULL - passing floor {self.floor} without stopping", self)

    def _begin_stop(self, b: "Building", reason: str) -> None:
        self.cabin_calls.pop(self.floor, None)
        self.state = S.DOORS_OPENING
        self.stops += 1
        self.hold_started = False
        self._left_behind_counted = False
        arrow = "" if self.direction is Direction.NONE else f" {self.direction.arrow}"
        b.log(f"Stopping at floor {self.floor}{arrow} ({reason})", self)

    def _can_serve_here(self, d: Direction, b: "Building") -> bool:
        return not self.is_full and b.count_waiting(self.floor, d) > 0

    # ---------------------------------------------------------- door cycle
    def _boarding_direction(self) -> Direction | None:
        return None if self.direction is Direction.NONE else self.direction

    def _has_transfer_work(self, b: "Building") -> bool:
        if any(p.destination == self.floor for p in self.passengers):
            return True
        return (not self.is_full
                and b.count_waiting(self.floor, self._boarding_direction()) > 0)

    def _doors_open_step(self, b: "Building") -> None:
        # Someone arrived during the hold time: let them in straight away.
        if self.hold_started and self._has_transfer_work(b):
            self.timer = 0.0
            self.hold_started = False
        if self.timer > EPS:
            return
        if self._alight_one(b) or self._board_one(b):
            self.timer = self.cfg.boarding_time
            self.hold_started = False
            return
        if self.is_obstructed(b.now):
            self._door_blocked(b)
            self.timer = 0.0
            return
        if not self.hold_started:
            self.hold_started = True
            self.timer = self.cfg.door_hold_time
            if self.timer > EPS:
                return
        self._start_closing(b)

    def _alight_one(self, b: "Building") -> bool:
        for p in self.passengers:
            if p.destination == self.floor:
                self.passengers.remove(p)
                p.alight_time = b.now
                b.passenger_delivered(p, self)
                return True
        return False

    def _board_one(self, b: "Building") -> bool:
        if self.is_full:
            return False
        p = b.take_waiting(self.floor, self._boarding_direction())
        if p is None:
            return False
        if self.direction is Direction.NONE:
            self.direction = p.direction
        p.board_time = b.now
        p.car_id = self.cid
        self.passengers.append(p)
        self.max_load_seen = max(self.max_load_seen, self.load)
        self.cabin_calls.setdefault(p.destination, b.now)
        b.passenger_boarded(p, self)
        return True

    def _door_blocked(self, b: "Building") -> None:
        if self._blocked_since is None:
            self._blocked_since = b.now
            b.log(f"Door sensor blocked at floor {self.floor} - doors kept open", self)
        elif (not self._alarm_raised
              and b.now - self._blocked_since >= self.cfg.door_alarm_time - EPS):
            self._alarm_raised = True
            b.metrics.door_alarms += 1
            b.log(f"ALARM: door blocked for {self.cfg.door_alarm_time:.0f} s", self)

    def _start_closing(self, b: "Building") -> None:
        if self.is_full and not self._left_behind_counted:
            left = b.count_waiting(self.floor, self._boarding_direction())
            if left:
                self._left_behind_counted = True
                b.metrics.left_behind += left
                b.release_call(self.floor, self.direction)
                b.log(f"FULL ({self.load}/{self.capacity}) - {left} person(s) "
                      f"left at floor {self.floor} for the next trip", self)
        self.state = S.DOORS_CLOSING

    def _reopen_reason(self, b: "Building") -> str | None:
        if self.is_obstructed(b.now):
            return "door obstructed"
        if not self.is_full and b.count_waiting(self.floor, self._boarding_direction()) > 0:
            return "passenger arrived"
        return None
