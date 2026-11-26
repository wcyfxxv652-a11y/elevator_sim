# Elevator Simulation

A discrete-time (1 s per tick) simulation of a bank of elevators serving an office
building over a working day, analysed with **pandas** and animated with **matplotlib**.

![Peak animation](output/peak.gif)

## What it models

- **Time-varying traffic** — morning up-peak, lunch, evening down-peak, plus
  background inter-floor trips (Poisson arrivals).
- **Collective-control cars** — keep travelling while there are requests ahead,
  then reverse; capacity limit; door and boarding times.
- **Group dispatcher** — a cost function assigns every hall call to the car
  expected to reach it soonest.

Every passenger's trip (arrive, wait, board, ride, exit) is logged into a pandas
DataFrame, summarised and exported to CSV; the busiest window can be animated to a GIF.

## Quick start

```bash
pip install -r requirements.txt
python elevator_sim.py                      # 12 floors, 4 cars, 07:00-19:00
python elevator_sim.py --elevators 3 --floors 20
python elevator_sim.py --animate            # watch the busiest 15 minutes
python elevator_sim.py --save-anim output/peak.gif
python elevator_sim.py --help               # all options
```

The run prints a summary (passengers, delivered, wait / ride / journey times)
and the passenger flow per hour.

## Output files (`output/`)

| File | Contents |
|---|---|
| `summary.csv` | Headline metrics |
| `passengers.csv` | One row per passenger: arrival, boarding, alighting, wait, ride, journey |
| `peak.gif` | Animation of the busiest 15 minutes (`--save-anim`) |
