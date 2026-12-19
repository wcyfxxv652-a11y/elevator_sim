"""Safety monitor, configuration and traffic generator."""
import json

import numpy as np
import pytest
import simpy

from elevator_sim.building import Building
from elevator_sim.config import ExperimentConfig, SimConfig, load_config
from elevator_sim.controllers import make_controller
from elevator_sim.experiment import apply_overrides, paired_comparison, run_experiment
from elevator_sim.models import ElevatorState, Passenger
from elevator_sim.safety import SafetyMonitor
from elevator_sim.traffic import TrafficGenerator


def make_building(**settings) -> Building:
    cfg = SimConfig().with_overrides(**settings)
    return Building(cfg, make_controller(cfg.strategy))


# ---------------------------------------------------------------- safety monitor
def test_monitor_catches_a_car_moving_with_open_doors():
    b = make_building()
    car = b.elevators[0]
    car.state, car.direction, car.door_pos = ElevatorState.MOVING_UP, 1, 0.5
    b.safety.check(b)
    assert b.safety.violations[0].rule == SafetyMonitor.RULES[0]


def test_monitor_catches_overload_and_out_of_shaft():
    b = make_building(capacity=2)
    car = b.elevators[0]
    car.passengers = [Passenger(i, 0, 5, 0.0) for i in range(3)]
    car.floor = 12
    b.safety.check(b)
    rules = {v.rule for v in b.safety.violations}
    assert SafetyMonitor.RULES[1] in rules and SafetyMonitor.RULES[2] in rules


def test_monitor_is_quiet_for_a_normal_car():
    b = make_building()
    b.safety.check(b)
    assert b.safety.ok and b.safety.checks == 1


# ---------------------------------------------------------------- configuration
def test_invalid_settings_are_rejected():
    with pytest.raises(ValueError):
        SimConfig(floors=2).validate()
    with pytest.raises(ValueError):
        SimConfig(strategy="fastest").validate()
    with pytest.raises(ValueError):
        SimConfig(time_step=5).validate()


def test_overrides_ignore_missing_values():
    cfg = SimConfig().with_overrides(cars=None, floors=12)
    assert cfg.cars == 1 and cfg.floors == 12


def test_config_file_is_read_and_typos_are_reported(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"simulation": {"floors": 15, "cars": 2},
                                "experiment": {"runs": 3}}))
    sim, exp = load_config(good)
    assert (sim.floors, sim.cars, exp.runs) == (15, 2, 3)

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"simulation": {"flors": 15}}))
    with pytest.raises(ValueError, match="flors"):
        load_config(bad)


def test_named_config_file_must_exist(tmp_path):
    with pytest.raises(ValueError, match="not found"):
        load_config(tmp_path / "wrong-name.json")


def test_experiment_uses_command_line_options():
    exp = ExperimentConfig(runs=1)
    assert apply_overrides(exp) == exp
    one = apply_overrides(exp, strategy="scan", profile="up_peak", cars=3, duration=120)
    assert (one.strategies, one.profiles, one.duration) == (["scan"], ["up_peak"], 120)
    assert one.scenarios == [{"cars": 3, "arrival_rate": 6.0}]
    assert apply_overrides(exp, cars=2, arrival_rate=4).scenarios == [
        {"cars": 2, "arrival_rate": 4}]
    assert [s["arrival_rate"] for s in apply_overrides(exp, arrival_rate=4).scenarios] == [4, 4]


def test_comparison_is_empty_when_only_one_strategy_ran():
    exp = apply_overrides(ExperimentConfig(runs=1), strategy="scan", profile="uniform",
                          cars=1, duration=120)
    runs, _ = run_experiment(SimConfig(), exp, progress=None)
    assert len(runs) == 1 and paired_comparison(runs).empty


def test_project_config_file_is_valid():
    sim, exp = load_config()
    assert sim.floors == 10 and exp.runs == 30


def test_passenger_needs_two_different_floors():
    with pytest.raises(ValueError):
        Passenger(1, 4, 4, 0.0)


# ---------------------------------------------------------------- traffic
def _generate(profile, n=3000):
    cfg = SimConfig().with_overrides(traffic_profile=profile, seed=5)
    gen = TrafficGenerator(simpy.Environment(), None, cfg)
    return [gen.pick_trip() for _ in range(n)]


@pytest.mark.parametrize("profile", ["uniform", "up_peak", "down_peak"])
def test_trips_are_valid(profile):
    for origin, destination in _generate(profile):
        assert 0 <= origin < 10 and 0 <= destination < 10 and origin != destination


def test_up_peak_mostly_starts_at_the_lobby():
    trips = _generate("up_peak")
    share = sum(1 for o, _ in trips if o == 0) / len(trips)
    assert 0.78 < share < 0.90       # 80 % from the lobby + some inter-floor trips


def test_down_peak_mostly_ends_at_the_lobby():
    trips = _generate("down_peak")
    share = sum(1 for _, d in trips if d == 0) / len(trips)
    assert 0.78 < share < 0.90


def test_arrivals_follow_the_requested_rate():
    cfg = SimConfig().with_overrides(arrival_rate=6, duration=3600, seed=9)
    env = simpy.Environment()
    b = Building(cfg, make_controller("scan"), record_events=False)
    gen = TrafficGenerator(env, b, cfg)
    env.process(gen.run())
    env.run(until=3600)
    expected = 6 * 60
    assert abs(len(b.passengers) - expected) < 4 * np.sqrt(expected)   # Poisson spread
