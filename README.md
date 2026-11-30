# Elevator Simulation

A discrete-time (1 s per tick) simulation of a bank of elevators serving an office
building over a working day (07:00–19:00), analysed with **pandas** and animated with
**matplotlib**.

![Peak animation](output/peak.gif)

## What it models

- **Time-varying traffic** — morning up-peak, lunch, evening down-peak, plus
  background inter-floor trips (Poisson arrivals).
- **Collective-control cars** — keep travelling while there are requests ahead,
  then reverse; capacity limit; door and boarding times.
- **Group dispatcher** — each hall call gets the cheapest car(s) by distance, with a
  penalty for cars heading away or full; enough cars are sent to carry everyone waiting.

Every passenger's trip (arrive, wait, board, ride, exit) is logged into a pandas
DataFrame, summarised and exported to CSV, then the busiest 15 minutes are animated.

## Quick start

```bash
pip install -r requirements.txt
python elevator_sim.py
```

The script asks for the number of floors (floor 0 is the lobby) and elevators,
prints a summary (passengers, delivered, wait / ride / journey times), writes the
CSVs and opens the animation. Capacity, timings, hours and the random seed are
constants at the top of `elevator_sim.py`.

## Output files (`output/`)

| File | Contents |
|---|---|
| `summary.csv` | Headline metrics |
| `passengers.csv` | One row per passenger: arrival, boarding, alighting, wait, ride, journey |
| `peak.gif` | Example animation of a busy 15 minutes |
