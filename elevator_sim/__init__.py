"""Elevator Control System Simulation (Group 04, ET80363 Python Programming).

Package layout (matches the architecture in proposal section 6.1):
    config       settings and validation
    models       Direction, ElevatorState, Passenger, HallCall
    traffic      TrafficGenerator      - Poisson arrivals, seeded
    controllers  FCFS / Nearest-Car / SCAN-LOOK  - the dispatcher (policy)
    elevator     Elevator              - finite-state machine (mechanism)
    building     Building              - request queue + scan cycle
    metrics      Metrics               - waiting time, distance, utilisation ...
    safety       SafetyMonitor         - invariant checks
    simulation   Simulation            - SimPy environment
    experiment   batch runs with Pandas
    report       Matplotlib charts
    gui          SimulationGUI         - Tkinter live animation
"""
from .config import SimConfig, load_config
from .simulation import Simulation

__all__ = ["SimConfig", "load_config", "Simulation"]
__version__ = "1.0.0"
