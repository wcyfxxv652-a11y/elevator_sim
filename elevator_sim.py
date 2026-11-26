"""Elevator group simulation: passengers arrive on floors, wait, ride a car and
get off at their destination. 1 simulated second per tick."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

UP, DOWN, NONE = 1, -1, 0
IDLE, MOVING, DOORS = "idle", "moving", "doors"
BASE_DATE = pd.Timestamp("2026-01-05")  # an arbitrary Monday, for clock times


# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------
@dataclass
class Config:
    floors: int = 6           # floor 0 is the lobby
    elevators: int = 1
    capacity: int = 10        # passengers per car
    travel_time: int = 10     # seconds per floor
    door_time: int = 4        # seconds to open + close doors
    board_time: int = 1       # seconds per passenger boarding / alighting
    start_hour: float = 7.0
    hours: float = 12.0
    traffic_scale: float = 1.0
    seed: int = 42


@dataclass
class Passenger:
    pid: int
    arrival: int      # second the passenger reaches the hall
    origin: int
    dest: int
    board: int = -1   # second they step into a car
    alight: int = -1  # second they step out at dest
    car: int = -1

    @property
    def direction(self) -> int:
        return UP if self.dest > self.origin else DOWN


@dataclass
class Car:
    cid: int
    floor: int = 0
    direction: int = NONE
    state: str = IDLE
    timer: int = 0
    riders: list = field(default_factory=list)
    car_stops: set = field(default_factory=set)    # floors riders asked for
    hall_stops: set = field(default_factory=set)   # (floor, dir) calls assigned to us

    def targets(self) -> set:
        return self.car_stops | {f for f, _ in self.hall_stops}

    def has_targets_ahead(self, d: int) -> bool:
        return d != NONE and any((f - self.floor) * d > 0 for f in self.targets())

    def position(self, travel_time: int) -> float:
        if self.state == MOVING:
            return self.floor + self.direction * (1 - self.timer / travel_time)
        return float(self.floor)


def traffic_profile(hour: float) -> tuple[float, np.ndarray]:
    """Arrival rate (passengers/min, 12-floor building) and the mix of
    trip types [incoming from lobby, outgoing to lobby, inter-floor]."""
    def bump(mu, sigma):
        return np.exp(-((hour - mu) / sigma) ** 2)

    morning, lunch, evening = bump(8.75, 0.6), bump(12.5, 0.7), bump(17.25, 0.6)
    rate = 1.5 + 14 * morning + 7 * lunch + 12 * evening
    w_in = 0.3 + 9 * morning + (3 * lunch if hour > 12.5 else 0)
    w_out = 0.3 + 9 * evening + (3 * lunch if hour <= 12.5 else 0)
    mix = np.array([w_in, w_out, 1.0])
    return rate, mix / mix.sum()


class Simulation:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.cars = [Car(i) for i in range(cfg.elevators)]
        self.queues = {(f, d): [] for f in range(cfg.floors) for d in (UP, DOWN)}
        self.assigned: dict[tuple[int, int], int] = {}
        self.passengers: list[Passenger] = []
        self.trace: list[tuple] = []   # (t, car, position, load) for the animation
        self.delivered = 0
        self.t = 0

    # ---- passengers arrive -----------------------------------------------
    def spawn(self) -> None:
        cfg = self.cfg
        rate, mix = traffic_profile(cfg.start_hour + self.t / 3600)
        lam = rate * cfg.traffic_scale * (cfg.floors - 1) / 11 / 60
        top = cfg.floors - 1
        for _ in range(self.rng.poisson(lam)):
            kind = self.rng.choice(3, p=mix)
            if kind == 0:
                o, d = 0, int(self.rng.integers(1, top + 1))
            elif kind == 1:
                o, d = int(self.rng.integers(1, top + 1)), 0
            else:
                o, d = (int(x) for x in self.rng.choice(cfg.floors, 2, replace=False))
            p = Passenger(len(self.passengers), self.t, o, d)
            self.passengers.append(p)
            self.queues[(o, p.direction)].append(p)

    # ---- hall calls are given to the car that can arrive soonest ---------
    def cost(self, car: Car, f: int, d: int) -> float:
        """Rough estimate of seconds until `car` could pick up call (f, d)."""
        cfg = self.cfg
        pos = car.position(cfg.travel_time)
        targets = car.targets()
        stop_penalty = cfg.door_time + 2 * cfg.board_time
        if not targets and car.state != MOVING:
            c = abs(pos - f) * cfg.travel_time
        else:
            cd = car.direction or (UP if f > pos else DOWN)
            ahead = (f - pos) * cd
            on_the_way = cd == d and (ahead > 0 or (ahead == 0 and car.state != MOVING))
            if on_the_way:
                travel = ahead
                stops = sum(0 < (x - pos) * cd < ahead for x in targets)
            else:  # finish the current run, then come back
                reach = max([(x - pos) * cd for x in targets] + [0.0])
                travel = reach + abs(pos + reach * cd - f)
                stops = len(targets)
            c = travel * cfg.travel_time + stops * stop_penalty
        if len(car.riders) >= cfg.capacity:
            c += 600
        return c

    def dispatch(self) -> None:
        for key, q in self.queues.items():
            if q and key not in self.assigned:
                best = min(self.cars, key=lambda c: self.cost(c, *key))
                self.assigned[key] = best.cid
                best.hall_stops.add(key)

    def release(self, key: tuple[int, int]) -> None:
        cid = self.assigned.pop(key, None)
        if cid is not None:
            self.cars[cid].hall_stops.discard(key)

    def drop_stale(self, car: Car) -> None:
        for key in [k for k in car.hall_stops if not self.queues[k]]:
            self.release(key)

    # ---- car controller --------------------------------------------------
    def choose_direction(self, car: Car) -> int:
        d = car.direction
        if car.has_targets_ahead(d):
            return d
        here = [hd for f, hd in car.hall_stops if f == car.floor]
        if here:
            return d if d in here else here[0]
        if car.has_targets_ahead(-d):
            return -d
        targets = car.targets()
        if not targets:
            return NONE
        nearest = min(targets, key=lambda f: (abs(f - car.floor), f))
        return UP if nearest > car.floor else DOWN if nearest < car.floor else NONE

    def serviceable_here(self, car: Car) -> bool:
        if car.floor in car.car_stops:
            return True
        key = (car.floor, car.direction)
        return (car.direction != NONE and key in car.hall_stops
                and bool(self.queues[key]) and len(car.riders) < self.cfg.capacity)

    def board(self, car: Car) -> int:
        if car.direction == NONE:
            return 0
        key = (car.floor, car.direction)
        q = self.queues[key]
        space = self.cfg.capacity - len(car.riders)
        if not q or space <= 0:
            return 0
        boarding = q[:space]
        del q[:space]
        for p in boarding:
            p.board, p.car = self.t, car.cid
            car.riders.append(p)
            car.car_stops.add(p.dest)
        self.release(key)  # served, or full and the rest need another car
        return len(boarding)

    def open_doors(self, car: Car) -> None:
        leaving = [p for p in car.riders if p.dest == car.floor]
        for p in leaving:
            p.alight = self.t
            car.riders.remove(p)
        self.delivered += len(leaving)
        car.car_stops.discard(car.floor)
        self.drop_stale(car)
        car.direction = self.choose_direction(car)
        boarded = self.board(car)
        car.state = DOORS
        car.timer = self.cfg.door_time + (len(leaving) + boarded) * self.cfg.board_time

    def decide(self, car: Car) -> None:
        """Called whenever a car is at a floor and free to act."""
        self.drop_stale(car)
        car.direction = self.choose_direction(car)
        if self.serviceable_here(car):
            self.open_doors(car)
            return
        for key in [k for k in car.hall_stops if k[0] == car.floor]:
            self.release(key)  # can't serve it from here (e.g. full); re-dispatch
        if not car.has_targets_ahead(car.direction):
            targets = car.targets()
            if not targets:
                car.direction, car.state = NONE, IDLE
                return
            nearest = min(targets, key=lambda f: (abs(f - car.floor), f))
            car.direction = UP if nearest > car.floor else DOWN
        car.state, car.timer = MOVING, self.cfg.travel_time

    def step_car(self, car: Car) -> None:
        if car.state == MOVING:
            car.timer -= 1
            if car.timer > 0:
                return
            car.floor += car.direction
        elif car.state == DOORS:
            car.timer -= 1
            if car.timer > 0:
                return
            late = self.board(car)  # people who arrived while the doors were open
            if late:
                car.timer = late * self.cfg.board_time
                return
        car.state = IDLE
        self.decide(car)

    # ---- main loop -------------------------------------------------------
    def run(self, max_drain: int = 3600) -> "Results":
        horizon = int(self.cfg.hours * 3600)
        tt = self.cfg.travel_time
        while True:
            if self.t < horizon:
                self.spawn()
            elif self.delivered == len(self.passengers) or self.t >= horizon + max_drain:
                break
            self.dispatch()
            for car in self.cars:
                self.step_car(car)
                self.trace.append((self.t, car.cid, car.position(tt), len(car.riders)))
            self.t += 1
        return Results.from_sim(self)


# --------------------------------------------------------------------------
# Results: passenger counts and flow (arrive -> wait -> board -> ride -> exit)
# --------------------------------------------------------------------------
@dataclass
class Results:
    cfg: Config
    passengers: pd.DataFrame
    trace: pd.DataFrame

    @classmethod
    def from_sim(cls, sim: Simulation) -> "Results":
        t0 = BASE_DATE + pd.to_timedelta(sim.cfg.start_hour, unit="h")
        pax = pd.DataFrame([vars(p) for p in sim.passengers])
        for col in ("board", "alight", "car"):
            pax[col] = pax[col].where(pax[col] >= 0)
        pax["direction"] = np.where(pax["dest"] > pax["origin"], "up", "down")
        pax["wait"] = pax["board"] - pax["arrival"]
        pax["ride"] = pax["alight"] - pax["board"]
        pax["journey"] = pax["alight"] - pax["arrival"]
        pax["time"] = t0 + pd.to_timedelta(pax["arrival"], unit="s")
        trace = pd.DataFrame(sim.trace, columns=["t", "car", "position", "load"])
        return cls(sim.cfg, pax, trace)

    def summary(self) -> pd.Series:
        p = self.passengers
        return pd.Series({
            "passengers": len(p),
            "delivered": p["alight"].notna().sum(),
            "mean wait (s)": p["wait"].mean(),
            "95th pct wait (s)": p["wait"].quantile(0.95),
            "max wait (s)": p["wait"].max(),
            "mean ride (s)": p["ride"].mean(),
            "mean journey (s)": p["journey"].mean(),
        })

    def by_period(self, freq: str = "1h") -> pd.DataFrame:
        return (self.passengers.set_index("time").resample(freq)
                .agg(arrivals=("pid", "size"),
                     mean_wait=("wait", "mean"),
                     mean_journey=("journey", "mean")))

    def busiest_window(self, minutes: int = 15) -> float:
        """Clock hour at which the busiest `minutes`-long window starts."""
        ts = self.by_period(f"{minutes}min")["arrivals"].idxmax()
        return ts.hour + ts.minute / 60

    def export(self, outdir: Path) -> None:
        self.passengers.to_csv(outdir / "passengers.csv", index=False)
        self.summary().to_csv(outdir / "summary.csv", header=["value"])


# --------------------------------------------------------------------------
# Animation (matplotlib)
# --------------------------------------------------------------------------
def animate(res: Results, start_hour: float, minutes: float, speed: int,
            save: Path | None = None):
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter
    from matplotlib.patches import Rectangle

    cfg, pax = res.cfg, res.passengers
    t0 = int((start_hour - cfg.start_hour) * 3600)
    t1 = min(t0 + int(minutes * 60), int(res.trace["t"].max()) + 1)
    win = res.trace[(res.trace["t"] >= t0) & (res.trace["t"] < t1)]
    pos = win.pivot(index="t", columns="car", values="position")
    load = win.pivot(index="t", columns="car", values="load")

    arrival = pax["arrival"].to_numpy()
    board = pax["board"].fillna(np.inf).to_numpy()
    origin = pax["origin"].to_numpy()
    up = (pax["direction"] == "up").to_numpy()

    fig, ax = plt.subplots(figsize=(4 + 1.1 * cfg.elevators, 0.55 * cfg.floors + 2))
    ax.set_xlim(-2.6, cfg.elevators - 0.3)
    ax.set_ylim(-0.6, cfg.floors - 0.4)
    ax.set_xticks([])
    ax.set_yticks(range(cfg.floors), ["L" if f == 0 else str(f) for f in range(cfg.floors)])
    for f in range(cfg.floors + 1):
        ax.axhline(f - 0.5, color="0.85", lw=0.8)
    for c in range(cfg.elevators):
        ax.axvspan(c - 0.4, c + 0.4, color="0.95", zorder=0)
    ax.axvline(-0.7, color="0.5")
    ax.text(-1.65, cfg.floors - 0.45, "waiting  ▲ / ▼", ha="center", va="bottom", fontsize=9)

    cmap = plt.cm.RdYlGn_r
    rects, labels = [], []
    for c in range(cfg.elevators):
        r = Rectangle((c - 0.35, 0), 0.7, 0.8, ec="k", lw=1)
        ax.add_patch(r)
        rects.append(r)
        labels.append(ax.text(c, 0, "", ha="center", va="center", fontsize=9, fontweight="bold"))
    wait_text = [ax.text(-1.65, f, "", ha="center", va="center", fontsize=10) for f in range(cfg.floors)]
    title = ax.set_title("", pad=22)

    def update(t):
        for c in range(cfg.elevators):
            y, n = pos.at[t, c], load.at[t, c]
            rects[c].set_y(y - 0.4)
            rects[c].set_facecolor(cmap(0.15 + 0.85 * n / cfg.capacity))
            labels[c].set_position((c, y))
            labels[c].set_text(f"{n}")
        waiting = (arrival <= t) & (board > t)
        ups = np.bincount(origin[waiting & up], minlength=cfg.floors)
        downs = np.bincount(origin[waiting & ~up], minlength=cfg.floors)
        for f in range(cfg.floors):
            wait_text[f].set_text(f"{ups[f] or '·'}  /  {downs[f] or '·'}")
        clock = BASE_DATE + pd.to_timedelta(cfg.start_hour, unit="h") + pd.to_timedelta(t, unit="s")
        title.set_text(f"{clock:%H:%M:%S}   (number in car = passengers aboard)")
        return rects + labels + wait_text + [title]

    anim = FuncAnimation(fig, update, frames=range(t0, t1, max(1, speed)), interval=50, blit=False)
    if save:
        anim.save(save, writer=PillowWriter(fps=20))
        print(f"saved animation -> {save}")
    else:
        plt.show()
    return anim


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--floors", type=int, default=12)
    ap.add_argument("--elevators", type=int, default=4)
    ap.add_argument("--capacity", type=int, default=10)
    ap.add_argument("--hours", type=float, default=12.0, help="simulated hours from --start-hour")
    ap.add_argument("--start-hour", type=float, default=7.0)
    ap.add_argument("--traffic", type=float, default=1.0, help="traffic multiplier")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--outdir", type=Path, default=Path(__file__).parent / "output")
    ap.add_argument("--animate", action="store_true", help="animate the busiest 15 minutes")
    ap.add_argument("--anim-start", type=float, help="clock hour to start the animation (e.g. 8.5)")
    ap.add_argument("--anim-minutes", type=float, default=15)
    ap.add_argument("--anim-speed", type=int, default=4, help="simulated seconds per frame")
    ap.add_argument("--save-anim", type=Path, help="write the animation to a .gif instead of showing it")
    args = ap.parse_args()

    if args.save_anim:
        matplotlib.use("Agg")

    cfg = Config(floors=args.floors, elevators=args.elevators, capacity=args.capacity,
                 hours=args.hours, start_hour=args.start_hour,
                 traffic_scale=args.traffic, seed=args.seed)
    args.outdir.mkdir(parents=True, exist_ok=True)

    print(f"Simulating {cfg.floors} floors, {cfg.elevators} elevators, "
          f"{cfg.hours:g} h from {cfg.start_hour:05.2f} ...")
    res = Simulation(cfg).run()

    print("\n=== Summary ===")
    print(res.summary().round(1).to_string())
    print("\n=== Passenger flow by hour ===")
    print(res.by_period("1h").round(1).to_string())

    res.export(args.outdir)
    print(f"\nwrote passengers.csv and summary.csv -> {args.outdir}")

    if args.animate or args.save_anim:
        start = args.anim_start if args.anim_start is not None else res.busiest_window(15)
        animate(res, start, args.anim_minutes, args.anim_speed, args.save_anim)


if __name__ == "__main__":
    main()
