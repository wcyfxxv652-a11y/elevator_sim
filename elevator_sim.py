from dataclasses import dataclass, field
from pathlib import Path
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
UP, DOWN = 1, -1
CAPACITY, TRAVEL, DOOR, BOARD = 10, 10, 4, 1  # riders per car; seconds per floor / doors / passenger
START_HOUR, HOURS, SEED = 7.0, 12.0, 42
CLOCK0 = pd.Timestamp("2026-01-05") + pd.Timedelta(hours=START_HOUR)  # clock time of t = 0

@dataclass
class Passenger:
    pid: int; arrival: int; origin: int; dest: int; board: int = -1; alight: int = -1
@dataclass
class Car:
    floor: int = 0; dir: int = 0; timer: int = 0; moving: bool = False
    riders: list = field(default_factory=list)
    def position(self): return self.floor + (self.dir * (1 - self.timer / TRAVEL) if self.moving else 0)
def traffic(hour):
    """Arrival rate (passengers/min, 12-floor building) and trip mix [from lobby, to lobby, inter-floor]."""
    bump = lambda mu, s: np.exp(-((hour - mu) / s) ** 2)
    m, l, e = bump(8.75, 0.6), bump(12.5, 0.7), bump(17.25, 0.6)
    mix = np.array([0.3 + 9 * m + 3 * l * (hour > 12.5), 0.3 + 9 * e + 3 * l * (hour <= 12.5), 1.0])
    return 1.5 + 14 * m + 7 * l + 12 * e, mix / mix.sum()

class Simulation:
    def __init__(self, floors, elevators):
        self.floors, self.rng, self.cars = floors, np.random.default_rng(SEED), [Car() for _ in range(elevators)]
        self.queues = {(f, d): [] for f in range(floors) for d in (UP, DOWN)}
        self.passengers, self.assigned, self.delivered, self.t = [], {}, 0, 0
    def spawn(self):
        (rate, mix), top, r = traffic(START_HOUR + self.t / 3600), self.floors - 1, self.rng
        for _ in range(r.poisson(rate * top / 11 / 60)):
            o, d = ((0, int(r.integers(1, top + 1))) if (kind := r.choice(3, p=mix)) == 0 else
                    (int(r.integers(1, top + 1)), 0) if kind == 1 else tuple(map(int, r.choice(self.floors, 2, replace=False))))
            self.passengers.append(p := Passenger(len(self.passengers), self.t, o, d)); self.queues[(o, UP if d > o else DOWN)].append(p)
    def cost(self, car, f):  # distance to a hall call, penalised if the car is heading away from it or is full
        return abs(car.position() - f) + self.floors * (((f - car.position()) * car.dir < 0) + 2 * (len(car.riders) >= CAPACITY))
    def step(self, car, calls):
        car.timer = max(car.timer - 1, 0)
        if car.timer: return
        if car.moving: car.floor, car.moving = car.floor + car.dir, False
        stops = {p.dest for p in car.riders} | {f for f, _ in calls}
        ahead = lambda d: d != 0 and any((s - car.floor) * d > 0 for s in stops)
        here = [d for f, d in calls if f == car.floor] if len(car.riders) < CAPACITY else []
        if not ahead(car.dir):  # keep going while there is work ahead, otherwise turn or head for the nearest stop
            car.dir = (car.dir if car.dir in here else here[0] if here else -car.dir if ahead(-car.dir) else
                       int(np.sign(min(stops, key=lambda s: abs(s - car.floor)) - car.floor)) if stops else 0)
        out = [p for p in car.riders if p.dest == car.floor]
        q, n = self.queues.get((car.floor, car.dir), []), CAPACITY - len(car.riders) + len(out)
        boarding, q[:n] = q[:n], []
        for p in out: p.alight = self.t
        for p in boarding: p.board = self.t
        car.riders, self.delivered = [p for p in car.riders if p.dest != car.floor] + boarding, self.delivered + len(out)
        for d in (UP, DOWN):  # this car has served these calls, or can't right now: free it so the dispatcher re-plans
            if car in (cs := self.assigned.get((car.floor, d), [])): cs.remove(car)
        if out or boarding: car.timer = DOOR + (len(out) + len(boarding)) * BOARD
        elif car.dir: car.moving, car.timer = True, TRAVEL
    def run(self):
        horizon, trace = int(HOURS * 3600), []
        while self.t < horizon or (self.delivered < len(self.passengers) and self.t < horizon + 3600):
            if self.t < horizon: self.spawn()
            for k, q in self.queues.items():  # send enough of the cheapest cars to carry everyone waiting (one per CAPACITY)
                if not q: self.assigned.pop(k, None); continue
                cars = self.assigned.setdefault(k, [])
                spare = sorted((c for c in self.cars if c not in cars), key=lambda c: self.cost(c, k[0]))
                cars += spare[:max(0, -(-len(q) // CAPACITY) - len(cars))]
            for i, car in enumerate(self.cars):
                self.step(car, [k for k, cs in self.assigned.items() if car in cs])
                trace.append((self.t, i, car.position(), len(car.riders)))
            self.t += 1
        p = pd.DataFrame([vars(x) for x in self.passengers]).replace(-1, np.nan)
        p["up"], p["wait"] = p["dest"] > p["origin"], p["board"] - p["arrival"]
        p["ride"], p["journey"] = p["alight"] - p["board"], p["alight"] - p["arrival"]
        return p, pd.DataFrame(trace, columns=["t", "car", "position", "load"])

def animate(pax, trace, floors, elevators, minutes=15, speed=1, interval=100):  # sim seconds per frame, ms per frame
    """Animate the busiest `minutes` of the day: cars move between floors, waiting counts per floor."""
    t0 = int(np.bincount(pax["arrival"] // (minutes * 60)).argmax()) * minutes * 60
    pos, load = (trace[(trace["t"] >= t0) & (trace["t"] < t0 + minutes * 60)].pivot(index="t", columns="car", values=v) for v in ("position", "load"))
    arrival, origin, up, board = (pax[c].fillna(np.inf).to_numpy() for c in ("arrival", "origin", "up", "board"))
    fig, ax = plt.subplots(figsize=(4 + 1.1 * elevators, 0.55 * floors + 2))
    ax.set(xlim=(-2.6, elevators - 0.3), ylim=(-0.6, floors - 0.4), xticks=[])
    ax.set_yticks(range(floors), ["L"] + [str(f) for f in range(1, floors)])
    ax.text(-1.65, floors - 0.45, "waiting  ▲ / ▼", ha="center", va="bottom", fontsize=9)
    rects = [ax.add_patch(plt.Rectangle((c - 0.35, 0), 0.7, 0.8, ec="k")) for c in range(elevators)]
    labels = [ax.text(c, 0, "", ha="center", va="center", fontweight="bold") for c in range(elevators)]
    waits = [ax.text(-1.65, f, "", ha="center", va="center") for f in range(floors)]
    def update(t):
        for c in range(elevators):
            y, n = pos.at[t, c], load.at[t, c]
            rects[c].set_y(y - 0.4); rects[c].set_facecolor(plt.cm.RdYlGn_r(0.15 + 0.85 * n / CAPACITY))
            labels[c].set_position((c, y)); labels[c].set_text(str(n))
        waiting = (arrival <= t) & (board > t)
        ups, downs = (np.bincount(origin[waiting & m].astype(int), minlength=floors) for m in (up, ~up))
        for f in range(floors): waits[f].set_text(f"{ups[f] or '·'}  /  {downs[f] or '·'}")
        ax.set_title(f"{CLOCK0 + pd.to_timedelta(t, unit='s'):%H:%M:%S}   (number in car = passengers aboard)")
    anim = FuncAnimation(fig, update, frames=pos.index[::speed], interval=interval)  # keep a reference while showing
    plt.show()
if __name__ == "__main__":
    floors, elevators = max(2, int(input("Number of floors: "))), max(1, int(input("Number of elevators: ")))
    pax, trace = Simulation(floors, elevators).run()
    summary = pd.Series({"passengers": len(pax), "delivered": pax["alight"].notna().sum(),
                         "mean wait (s)": pax["wait"].mean(), "95th pct wait (s)": pax["wait"].quantile(0.95),
                         "max wait (s)": pax["wait"].max(), "mean ride (s)": pax["ride"].mean(),
                         "mean journey (s)": pax["journey"].mean()})
    print(summary.round(1).to_string())
    (out := Path(__file__).parent / "output").mkdir(exist_ok=True)
    pax.to_csv(out / "passengers.csv", index=False); summary.to_csv(out / "summary.csv", header=["value"])
    animate(pax, trace, floors, elevators)
