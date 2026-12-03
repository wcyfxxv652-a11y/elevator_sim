"""Behaviour of the three scheduling strategies."""
import statistics

import pytest

from elevator_sim.config import PROFILES, STRATEGIES, SimConfig
from elevator_sim.controllers import make_controller
from elevator_sim.models import Passenger
from elevator_sim.simulation import Simulation


def make_sim(**settings) -> Simulation:
    return Simulation(SimConfig().with_overrides(**settings), random_traffic=False)


def boarding_order(people):
    return [p.origin for p in sorted(people, key=lambda p: p.board_time)]


def test_scan_serves_calls_in_sweep_order():
    sim = make_sim(strategy="scan")
    people = [sim.add_passenger(6, 8), sim.add_passenger(3, 1), sim.add_passenger(2, 4)]
    sim.run_until_idle()
    # Up sweep picks up at 2 and 6, then the down sweep picks up at 3.
    assert boarding_order(people) == [2, 6, 3]
    assert sim.building.elevators[0].reversals == 1


def test_fcfs_serves_calls_in_the_order_they_were_made():
    sim = make_sim(strategy="fcfs")
    people = [sim.add_passenger(6, 8)]
    sim.advance(0.5)
    people.append(sim.add_passenger(3, 1))
    sim.advance(0.5)
    people.append(sim.add_passenger(2, 4))
    sim.run_until_idle()
    assert boarding_order(people) == [6, 3, 2]


def test_nearest_car_goes_to_the_closest_call_first():
    sim = make_sim(strategy="nearest")
    far = sim.add_passenger(7, 9)
    near = sim.add_passenger(2, 0)
    sim.run_until_idle()
    assert near.board_time < far.board_time


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_dispatcher_does_not_send_a_full_car(strategy):
    sim = make_sim(strategy=strategy, cars=2, capacity=4)
    b = sim.building
    full_car = b.elevators[0]
    for i in range(4):                                # fill car A artificially
        p = Passenger(100 + i, 0, 9, 0.0, board_time=0.0, car_id=0)
        full_car.passengers.append(p)
        full_car.cabin_calls[9] = 0.0
    sim.add_passenger(1, 5)                           # right next to the full car
    sim.advance(0.15)                                 # one controller scan
    call = next(iter(b.hall_calls.values()))
    assert call.assigned_car == b.elevators[1].cid


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("profile", PROFILES)
def test_three_cars_deliver_everyone_safely(strategy, profile):
    cfg = SimConfig().with_overrides(cars=3, strategy=strategy, traffic_profile=profile,
                                     arrival_rate=8, duration=900, seed=7)
    result = Simulation(cfg, record_events=False).run()
    assert result["all_served"]
    assert result["safety_violations"] == 0
    assert result["max_load"] <= cfg.capacity


def test_identical_traffic_for_every_strategy():
    trips = []
    for strategy in STRATEGIES:
        sim = Simulation(SimConfig().with_overrides(strategy=strategy, duration=600, seed=3),
                         record_events=False)
        sim.run()
        trips.append([(p.origin, p.destination, round(p.arrival_time, 6))
                      for p in sim.building.passengers])
    assert trips[0] == trips[1] == trips[2]
    assert len(trips[0]) > 0


def test_same_seed_gives_the_same_result_and_new_seed_does_not():
    cfg = SimConfig().with_overrides(duration=900, seed=11)
    first = Simulation(cfg, record_events=False).run()
    second = Simulation(cfg, record_events=False).run()
    other = Simulation(cfg.with_overrides(seed=12), record_events=False).run()
    assert first == second
    assert first["avg_wait"] != other["avg_wait"]


def _mean(metric, strategy, **settings):
    values = []
    for seed in range(6):
        cfg = SimConfig().with_overrides(strategy=strategy, seed=seed, time_step=0.5,
                                         duration=1800, **settings)
        values.append(Simulation(cfg, record_events=False).run()[metric])
    return statistics.mean(values)


def test_scan_gives_shorter_journeys_than_fcfs_with_one_car():
    assert _mean("avg_journey", "scan", cars=1, arrival_rate=2) < \
        _mean("avg_journey", "fcfs", cars=1, arrival_rate=2)


def test_scan_gives_shorter_waits_than_fcfs_with_three_cars():
    assert _mean("avg_wait", "scan", cars=3, arrival_rate=6) < \
        _mean("avg_wait", "fcfs", cars=3, arrival_rate=6)


def test_unknown_strategy_is_rejected():
    with pytest.raises(ValueError):
        make_controller("random")
