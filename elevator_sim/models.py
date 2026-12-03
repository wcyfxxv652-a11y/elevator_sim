"""Basic building blocks: directions, elevator states, passengers, hall calls."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum

EPS = 1e-9  # tolerance used when comparing floating-point times/positions


class Direction(IntEnum):
    """Travel direction. The integer value is the sign of the movement."""

    DOWN = -1
    NONE = 0
    UP = 1

    @property
    def arrow(self) -> str:
        return {Direction.UP: "▲", Direction.DOWN: "▼"}.get(self, "-")

    @property
    def opposite(self) -> "Direction":
        return Direction(-self.value)

    @staticmethod
    def towards(start: float, target: float) -> "Direction":
        if target > start + EPS:
            return Direction.UP
        if target < start - EPS:
            return Direction.DOWN
        return Direction.NONE


class ElevatorState(Enum):
    """The six states of the elevator finite-state machine (proposal 4.1)."""

    IDLE = "Idle"
    MOVING_UP = "Moving up"
    MOVING_DOWN = "Moving down"
    DOORS_OPENING = "Doors opening"
    DOORS_OPEN = "Doors open"
    DOORS_CLOSING = "Doors closing"

    @property
    def is_moving(self) -> bool:
        return self in (ElevatorState.MOVING_UP, ElevatorState.MOVING_DOWN)

    @property
    def is_door_state(self) -> bool:
        return self in (ElevatorState.DOORS_OPENING, ElevatorState.DOORS_OPEN,
                        ElevatorState.DOORS_CLOSING)


@dataclass
class Passenger:
    """One person making one trip. Times are filled in as the trip happens."""

    pid: int
    origin: int
    destination: int
    arrival_time: float
    board_time: float | None = None
    alight_time: float | None = None
    car_id: int | None = None

    def __post_init__(self):
        if self.origin == self.destination:
            raise ValueError("A passenger's origin and destination must differ")

    @property
    def direction(self) -> Direction:
        return Direction.UP if self.destination > self.origin else Direction.DOWN

    @property
    def wait_time(self) -> float | None:
        if self.board_time is None:
            return None
        return self.board_time - self.arrival_time

    @property
    def journey_time(self) -> float | None:
        """From pressing the hall button to stepping out at the destination."""
        if self.alight_time is None:
            return None
        return self.alight_time - self.arrival_time

    @property
    def is_delivered(self) -> bool:
        return self.alight_time is not None


@dataclass
class HallCall:
    """An up or down button that is lit on a landing.

    A call exists exactly as long as at least one passenger is waiting on that
    floor for that direction. ``assigned_car`` is the car the dispatcher chose.
    """

    floor: int
    direction: Direction
    time: float
    assigned_car: int | None = None

    @property
    def key(self) -> tuple[int, Direction]:
        return self.floor, self.direction
