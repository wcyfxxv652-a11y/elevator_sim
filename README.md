# Elevator Control System Simulation Using Python

**Group 04 · ET80363 Python Programming · Year 2 Electronics and Telecommunication Engineering**

![The live simulator: three cars, the landing display, live performance figures and the door safety tests](docs/gui_three_cars.png)

*The live simulator window: three cars running SCAN/LOOK, the landing display for floor 5, and a door-blocked safety test on car A.*

## Video walkthrough

A 5-minute video explaining step by step how our code runs, from `python main.py` to the final performance report. Click the picture to watch it.

[![Watch the video walkthrough](docs/video_thumbnail.png)](docs/elevator_sim_walkthrough.mp4)

[Download or watch the video (MP4, 17 MB)](docs/elevator_sim_walkthrough.mp4)

This is a 100% Python simulator of a multi-floor elevator system. You can watch the cars move in real time, test door safety and compare control strategies without any physical equipment.

**Main idea.** Today's landing displays only tell you which floor the elevator is on. This simulator adds a **landing display** that also shows, for every car:

- the number of people on board,
- the free spaces left and the rated capacity,
- a **FULL** warning,
- roughly when the car will arrive.

---

## 1. Quick start

1. Install **Python 3.11 or newer** from python.org. On Windows, tick *"Add Python to PATH"*. Tkinter comes with it.
2. Open a terminal in this folder and install the libraries:

   ```
   pip install -r requirements.txt
   ```
3. Start the live simulator:

   ```
   python main.py
   ```

> **Linux only:** if you see "No module named tkinter", run `sudo apt install python3-tk`.

## 2. All commands

| Command | What it does |
|---|---|
| `python main.py` | Opens the live graphical simulator. |
| `python main.py gui --cars 3 --strategy fcfs` | Opens the simulator with different starting settings. |
| `python main.py demo` | Runs a scripted text demo (Prototype 1) that prints every event and saves `results/demo_movement.png`. |
| `python main.py run --profile up_peak --cars 3` | Runs one simulated hour without a window and prints the performance report. Add `-v` to see every event. |
| `python main.py compare --profile down_peak` | Runs all three strategies on the **same** passengers and prints a side-by-side table. |
| `python main.py experiment` | Runs the full study: 30 seeded runs × 3 strategies × 3 traffic profiles × 2 buildings (540 runs, about 30 s). It writes CSV files and charts to `results/`. |
| `python main.py experiment --quick` | Runs a shorter version of the study as a quick check. |
| `pytest` | Runs the 53 automated tests. |

These options work with every command: `--strategy {fcfs,nearest,scan}`, `--profile {uniform,up_peak,down_peak}`, `--floors`, `--cars`, `--capacity`, `--rate` (passengers per minute), `--duration` (seconds), `--seed`, `--config file.json`. With `experiment`, they narrow the study: for example, `--strategy scan --cars 3` runs only that strategy and building.

## 3. Using the live simulator

Screenshots of the window are in `docs/`:

- `gui_three_cars.png`: three cars running, with a blocked-door test on car A.
- `gui_capacity_test.png`: 11 people for a car of 8, showing FULL and 3 left behind.

| Area | What it shows |
|---|---|
| **Building** (left) | One shaft per car, drawn to scale. The door leaves slide open and closed. Each car shows `people/capacity`, and its outline turns green (space), amber (almost full) or red (FULL). Hall buttons ▲▼ light up when pressed. Waiting people are dots: **blue = going up, red = going down**. Click a floor to select it. |
| **Landing display** | What a person standing on the chosen floor sees. For each car it shows the direction, current floor, people on board, free spaces or FULL, and the arrival status (`≈ 12 s`, `arriving`, `HERE - OPEN`, `LEAVING`, `next trip` if full). |
| **Car status** | A live table of each car's state-machine state, door position, distance travelled and stops. |
| **Live performance** | Waiting and journey times, utilisation, people left behind, door re-openings, door alarms, and **safety violations** (should always read `0 ✔`). |
| **Settings** | Strategy, traffic profile, cars (1–4), floors (3–40), capacity, arrival rate and seed. Click *Apply and restart* to use them. |
| **Add passengers** | Puts N people at a floor with a chosen destination. Use more people than the capacity to test the FULL behaviour. |
| **Door safety tests** | Blocks the door sensor of a car for 5 s, or for 20 s, which also sets off the door alarm after 15 s. |
| **Event log** | A time-stamped list of everything that happens. |
| **Save movement chart** | Saves a floor-against-time chart of the last 10 minutes to `results/`. |

The speed slider runs from ×0.5 to ×30. *Random passengers* switches the random traffic on or off, so you can test with only your own passengers.

### Suggested 5-minute demonstration (for the presentation)

1. Run `python main.py`. Click **Start** and let it run at ×2 for a minute. Point out the cars, the doors and the landing display.
2. **Capacity:** untick *Random passengers*. Under *Add passengers*, enter **From 0 to 7, 12 people** and click *Add*. The car takes 8 and shows **FULL** in red. The landing display on floor 0 shows `FULL`, and the log says *"4 person(s) left at floor 0 for the next trip"*.
3. **Door safety:** while a car has its doors open, click **Block 5 s**. The car stays put and shows *BLOCKED*. Then click **Block 20 s**: after 15 s the log shows *ALARM*. The car never moves with an open door, and the *Safety violations* counter stays at 0.
4. **Strategies:** set Cars = 3 and Strategy = FCFS, then restart. Then switch to SCAN/LOOK and compare the live figures.
5. **Evidence:** show `results/comparison_3_cars.png` and the `pytest` output (53 passed).

## 4. Project structure

The structure follows the block diagram in proposal section 6.1.

```
elevator-simulation/
├── main.py                 command-line entry point (gui / demo / run / compare / experiment)
├── config.json             every parameter (proposal 6.2); edit it, no code changes needed
├── requirements.txt
├── elevator_sim/
│   ├── config.py           SimConfig + ExperimentConfig, loading and validation
│   ├── models.py           Direction, ElevatorState (6 FSM states), Passenger, HallCall
│   ├── traffic.py          TrafficGenerator - seeded Poisson arrivals, 3 profiles   [Traffic Generator]
│   ├── building.py         floors, hall calls, dispatch loop, ETA estimate           [Request Queue]
│   ├── controllers.py      FCFSController, NearestCarController, ScanController     [Controller / Dispatcher]
│   ├── elevator.py         Elevator finite-state machine + door safety rules        [Elevator Model (FSM)]
│   ├── metrics.py          waiting/journey time, distance, utilisation, ...         [Metrics Collector]
│   ├── safety.py           SafetyMonitor - invariant checks every scan cycle
│   ├── simulation.py       SimPy environment: traffic process + controller scan cycle
│   ├── experiment.py       30-seed batch runs, Pandas summary, paired comparison
│   ├── report.py           Matplotlib charts                                         [Report]
│   └── gui.py              Tkinter live animation + landing display                  [GUI]
├── tests/                  pytest: 53 tests
├── docs/                   screenshots of the window and the video walkthrough
└── results/                generated CSV files and charts
```

## 5. How it works

### 5.1 Mechanism vs policy

The **elevator** (`elevator.py`) is the mechanism: it moves, opens doors and carries people. The **controller** (`controllers.py`) is the policy. It answers three questions:

- `dispatch(call)`: which car should answer a new hall call?
- `next_direction(car)`: standing at a floor, which way should the car go?
- `should_stop(car, floor)`: while passing a floor, should the car stop?

A new strategy is one small subclass. Add it to `CONTROLLERS` and it works with the GUI, the tests and the experiments.

### 5.2 Elevator state machine

```
          request exists                arrived at a stop
   IDLE ─────────────────► MOVING_UP / MOVING_DOWN ─────────────► DOORS_OPENING
    ▲                                                                   │ 2 s
    │ doors fully closed                                                ▼
    └──────────────── DOORS_CLOSING ◄──── hold 4 s, no one moving ── DOORS_OPEN
                           │                                         (1 s per person
                           └── passenger arrives / door blocked ──►   in or out)
                               back to DOORS_OPENING (re-open rule)
```

### 5.3 Time and SimPy

Two SimPy processes run side by side:

- the **traffic generator**, which creates passengers with exponential gaps (Poisson arrivals);
- the **controller scan cycle**, which calls `Building.step()` every 0.1 s, the way a real elevator controller (PLC) scans its inputs.

### 5.4 The three strategies

- **FCFS:** serves requests strictly in the order the buttons were pressed. The car drives straight to the oldest request.
- **Nearest-Car:** sends each call to the closest car, and each car always heads for its closest request (shortest-seek-first).
- **SCAN/LOOK (collective control):** keeps the current direction and serves every cabin call and same-direction hall call on the way. It reverses at the last request (LOOK). With several cars, calls go to the car with the lowest **estimated time of arrival**. A full car is never chosen. Every 2 s, assignments are re-checked and handed to a car that has become at least 5 s quicker (*dynamic re-assignment*).

### 5.5 Safety rules in software

- **Door hold time:** the doors stay fully open for at least 4 s. The hold restarts each time someone gets in or out.
- **Capacity check:** boarding stops at the rated capacity. Extra people stay on the landing, their call goes back to the dispatcher, and they are counted as *left behind*.
- **Full-load bypass:** a full car ignores hall calls until people get off.
- **Door re-open:** a passenger arriving, or a blocked door sensor, while the doors are closing sends them back to *opening*.
- **Blocked-door alarm:** if the door is blocked for 15 s, an alarm is raised.
- **Safety monitor:** checks these rules every scan cycle and records any violation:
  1. never move unless the doors are fully closed;
  2. never leave floors 0 to N-1;
  3. never exceed capacity;
  4. doors open only when the car is level with a floor;
  5. a moving car always has a direction.

### 5.6 Metrics

| Metric | Definition |
|---|---|
| Waiting time | From pressing the hall button to boarding. |
| Journey time | From pressing the hall button to stepping out at the destination. |
| Distance | Floors travelled by all cars. |
| Stops | Number of door cycles. |
| Reversals | Number of times a car changed travel direction. |
| Utilisation | Share of time a car was not idle. |
| Occupancy | Average load while moving, as a % of capacity. |
| Left behind | People refused because the car was full. |
| Door re-openings and alarms | Counts of each door safety event. |
| Long waits | Waits longer than the 300 s starvation limit. |

## 6. Testing (proposal 4.3)

Run `pytest`. All **53 tests** pass.

| Proposal requirement | Tests |
|---|---|
| Scenario tests with known answers | A call from floor 1 to floor 5 takes exactly 4.1 s of waiting and 21.1 s of journey (0.1 s scan + 2 s travel + 2 s doors ...), and a call on the car's own floor is answered in 2.1 s. |
| Edge cases | Simultaneous calls, a call on the current floor, top and bottom floors, all floors requested at once. Each is checked for all three strategies. |
| Capacity | 12 people for a car of 8: exactly 8 board, 4 are left behind, everyone is delivered and the load never goes above 8. |
| Door safety | Re-open when someone arrives while closing. A blocked door keeps the car at the floor and raises the alarm after 15 s. Blocking during closing reverses the doors. |
| Invariant checks | The safety monitor catches deliberately broken states (moving with open doors, overload, outside the shaft). 3-car random runs for every strategy and profile finish with 0 violations and everyone delivered. |
| Repeatability | The same seed gives identical results, a different seed gives different results, and every strategy gets identical passengers. |
| Strategy behaviour | SCAN serves in sweep order, FCFS in button order and Nearest-Car the closest call first. A full car is never dispatched. SCAN beats FCFS on journey time (1 car) and on waiting time (3 cars). |
| Configuration and traffic | Bad settings and typos in `config.json` are rejected. Up-peak trips mostly start at the lobby and down-peak trips mostly end there. The arrival count matches the Poisson rate. |

## 7. Results

Results from `python main.py experiment`: 30 seeded runs per case, one simulated hour each, 0.5 s scan cycle. Run *i* of every strategy uses the same seed, so all three strategies get identical passengers.

**3 cars, 6 passengers/min** (mean of 30 runs):

| Traffic | Strategy | Avg wait | Max wait | Avg journey |
|---|---|---|---|---|
| Uniform | FCFS | 17.8 s | 69.4 s | 46.9 s |
| | Nearest-Car | 14.3 s | 137.1 s | 47.1 s |
| | **SCAN/LOOK** | **13.0 s** | **63.8 s** | **34.1 s** |
| Morning up-peak | FCFS | 9.5 s | 51.5 s | 45.6 s |
| | Nearest-Car | 18.6 s | 95.9 s | 59.5 s |
| | **SCAN/LOOK** | **9.0 s** | **41.7 s** | **39.0 s** |
| Evening down-peak | FCFS | 17.5 s | 60.0 s | 43.0 s |
| | Nearest-Car | 16.1 s | 155.1 s | 50.7 s |
| | **SCAN/LOOK** | **12.4 s** | **52.0 s** | **36.1 s** |

**1 car, 2 passengers/min:**

| Traffic | Strategy | Avg wait | Max wait | Avg journey |
|---|---|---|---|---|
| Uniform | FCFS | 37.6 s | 115.4 s | 79.0 s |
| | Nearest-Car | 25.3 s | 152.6 s | 56.5 s |
| | SCAN/LOOK | 32.5 s | 117.6 s | 54.6 s |
| Morning up-peak | FCFS | 24.9 s | 95.5 s | 59.7 s |
| | Nearest-Car | 19.3 s | 86.7 s | 48.8 s |
| | SCAN/LOOK | 23.3 s | 83.2 s | 48.8 s |
| Evening down-peak | FCFS | 32.1 s | 95.2 s | 64.3 s |
| | Nearest-Car | 22.1 s | 124.0 s | 52.2 s |
| | SCAN/LOOK | 27.0 s | 87.8 s | 52.1 s |

### SCAN/LOOK vs FCFS on the same passengers (average waiting time)

| Cars | Traffic | Reduction | Mean saving ± 95% CI | SCAN better in |
|---|---|---|---|---|
| 1 | Uniform | 13.5% | 5.1 ± 1.4 s | 29 of 30 runs |
| 1 | Morning up-peak | 6.5% | 1.6 ± 0.6 s | 24 of 30 runs |
| 1 | Evening down-peak | 15.9% | 5.1 ± 0.8 s | 30 of 30 runs |
| 3 | Uniform | 26.7% | 4.7 ± 0.4 s | 30 of 30 runs |
| 3 | Morning up-peak | 5.7% | 0.5 ± 0.2 s | 25 of 30 runs |
| 3 | Evening down-peak | 29.1% | 5.1 ± 0.3 s | 30 of 30 runs |

There were **0 safety violations** in all 540 runs, and every passenger was delivered.

### How to read these results honestly

- **SCAN/LOOK beats FCFS on average waiting time in every case**, which is the outcome proposal 5.4 expected. It also gives clearly shorter journeys because it collects people on the way.
- **With 3 cars, SCAN/LOOK is best on every waiting and journey measure.**
- **With 1 car, Nearest-Car has the lowest average wait, but its longest waits are much worse** (up to 153 s against 118 s). It keeps serving whoever is closest and makes far-away people wait: the starvation problem from proposal 2.4. SCAN/LOOK trades a few seconds of average wait for fairness. This is the same result as disk scheduling in operating systems (SSTF vs SCAN, reference [3]).
- FCFS travels the most floors because it drives back and forth without collecting people on the way, which means more energy.

### Charts in `results/`

| File | Content |
|---|---|
| `comparison_1_car.png`, `comparison_3_cars.png` | Six panels: average and maximum wait, journey time, distance, utilisation, people left behind. |
| `wait_spread_*.png` | Box plots of every passenger's wait. |
| `movement_3_cars.png`, `demo_movement.png` | Floor against time, like the appendix figure in the proposal. |

## 8. Assumptions and limits (proposal 8.2)

- Passengers are counted, not weighed. Boarding takes a fixed 1 s per person.
- Cars move at a constant 1 floor per 2 s. Acceleration is ignored.
- Arrivals are a Poisson process. Cars and floors are identical, and nothing breaks down.
- The electrical drive, the motor and the hardware safety circuits are not modelled (proposal 2.2).

**Notes for the report.**

- The batch experiments use a 0.5 s scan cycle to run faster. The live window uses 0.1 s. All door and travel times are multiples of 0.5 s, so the results match.
- The SCAN/LOOK controller adds load-aware ETA dispatching and dynamic re-assignment for multiple cars.

## 9. Configuration (`config.json`)

The `simulation` section holds the building and timing values from proposal 6.2: floors, cars, capacity, travel, door and boarding times, strategy, profile, arrival rate, duration and seed.

The `experiment` section sets the number of runs, the duration, and the building set-ups to compare.

Invalid values, and misspelt keys such as `"flors"`, are rejected with a clear message.

## 10. Python concepts used (Python Crash Course, 3rd ed.)

| Concept | Chapter | Where it is used |
|---|---|---|
| Classes and inheritance | Ch. 9 | `Elevator`, `Building`, and the `Controller` base class with three subclasses |
| Dictionaries and lists | Ch. 3, 4, 6 | Waiting queues, hall calls, cabin calls |
| if/elif chains | Ch. 5 | The state machine in `Elevator.step()` |
| Functions | Ch. 8 | Helpers throughout the project |
| JSON files and exceptions | Ch. 10 | `config.json`, `ValueError` for bad settings |
| pytest | Ch. 11 | The `tests/` folder |
| Matplotlib charts | Ch. 15 | `report.py` |
| Code style | Ch. 4 | PEP 8 |
