"""Scenario and edge-case tests for one car (proposal 4.3)."""
import pytest

from elevator_sim.config import STRATEGIES, SimConfig
from elevator_sim.models import ElevatorState
from elevator_sim.simulation import Simulation


def make_sim(**settings) -> Simulation:
    return Simulation(SimConfig().with_overrides(**settings), random_traffic=False)


def test_single_call_takes_exactly_the_expected_time():
    """Proposal 4.3: a call from floor 1 to floor 5 must take an exact, known time."""
    sim = make_sim()
    c = sim.cfg
    p = sim.add_passenger(1, 5)          # car waits at floor 0
    sim.run_until_idle()

    scan_delay = c.time_step             # the controller sees the call at its next scan
    expected_wait = scan_delay + 1 * c.floor_travel_time + c.door_open_time
    expected_trip = (expected_wait + c.boarding_time + c.door_hold_time + c.door_close_time
                     + 4 * c.floor_travel_time + c.door_open_time)
    assert p.wait_time == pytest.approx(expected_wait)       # 4.1 s
    assert p.journey_time == pytest.approx(expected_trip)    # 21.1 s
    assert sim.building.elevators[0].floor == 5


def test_call_on_the_floor_where_the_car_already_is():
    sim = make_sim()
    p = sim.add_passenger(0, 3)
    sim.run_until_idle()
    assert p.wait_time == pytest.approx(sim.cfg.time_step + sim.cfg.door_open_time)
    assert sim.building.elevators[0].distance == 3


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_top_and_bottom_floor_calls(strategy):
    sim = make_sim(strategy=strategy)
    a = sim.add_passenger(9, 0)
    b = sim.add_passenger(0, 9)
    sim.run_until_idle()
    assert a.is_delivered and b.is_delivered
    assert sim.building.safety.ok          # never below floor 0 or above floor 9


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_all_floors_requested_at_once(strategy):
    sim = make_sim(strategy=strategy)
    for floor in range(10):
        sim.add_passenger(floor, (floor * 7 + 3) % 10 if (floor * 7 + 3) % 10 != floor else 0)
    sim.run_until_idle(max_time=1200)
    assert sim.building.all_delivered()
    assert sim.building.safety.ok


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_simultaneous_calls_on_many_floors(strategy):
    sim = make_sim(strategy=strategy)
    trips = [(3, 7), (7, 2), (5, 0), (0, 9), (8, 1), (2, 6)]
    people = [sim.add_passenger(o, d) for o, d in trips]
    sim.run_until_idle(max_time=1200)
    assert all(p.is_delivered for p in people)
    assert sim.building.safety.ok


def test_capacity_is_never_exceeded_and_extra_people_wait():
    sim = make_sim(capacity=8)
    group = [sim.add_passenger(0, 7) for _ in range(12)]
    sim.advance(40)
    car = sim.building.elevators[0]
    first_trip = [p for p in group if p.board_time is not None]
    assert len(first_trip) == 8                      # car took exactly its capacity
    assert sim.building.metrics.left_behind == 4     # the other 4 were told to wait
    sim.run_until_idle()
    assert all(p.is_delivered for p in group)        # ...and got the next trip
    assert car.max_load_seen == 8
    assert sim.building.safety.ok


def test_door_reopens_when_a_passenger_arrives_while_closing():
    sim = make_sim()
    car = sim.building.elevators[0]
    first = sim.add_passenger(0, 5)
    while car.state is not ElevatorState.DOORS_CLOSING:
        sim.advance(0.1)
    late = sim.add_passenger(0, 3)                   # same direction, arrives at the door
    sim.run_until_idle()
    assert car.door_reopens == 1
    assert late.car_id == car.cid
    assert late.board_time < first.alight_time       # rode in the same trip
    assert sim.building.safety.ok


def test_blocked_door_keeps_car_at_floor_and_raises_alarm():
    sim = make_sim()
    car = sim.building.elevators[0]
    p = sim.add_passenger(0, 5)
    while car.state is not ElevatorState.DOORS_OPEN:
        sim.advance(0.1)
    car.obstruct(sim.now, 20)
    sim.advance(18)
    assert car.floor == 0 and car.door_pos > 0       # did not leave with a blocked door
    assert sim.building.metrics.door_alarms == 1     # alarm after 15 s
    sim.run_until_idle()
    assert p.is_delivered                            # once cleared, the trip continues
    assert sim.building.safety.ok


def test_blocked_door_during_closing_makes_it_reopen():
    sim = make_sim()
    car = sim.building.elevators[0]
    sim.add_passenger(0, 5)
    while car.state is not ElevatorState.DOORS_CLOSING:
        sim.advance(0.1)
    car.obstruct(sim.now, 3)
    sim.advance(0.2)
    assert car.state in (ElevatorState.DOORS_OPENING, ElevatorState.DOORS_OPEN)
    assert car.door_reopens == 1


def test_idle_car_with_no_calls_does_not_move():
    sim = make_sim()
    sim.advance(60)
    car = sim.building.elevators[0]
    assert car.state is ElevatorState.IDLE and car.distance == 0
