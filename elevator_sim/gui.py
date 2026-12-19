"""Live graphical simulator (Tkinter) - proposal 4.1 'Live graphical interface'.

What the window shows
  * The building: every shaft, the cars moving in real time, door leaves
    sliding open and closed, people waiting on each floor, lit hall buttons.
  * The LANDING DISPLAY: what a person standing on a floor would see. For
    every car: its floor, direction, people on board, free spaces, capacity
    and roughly when it will arrive. Today's elevators only show the floor
    number; showing the load is the main idea of this project.
  * A live car-status table and live performance figures.
  * Buttons to add passengers, block a door (safety tests) and change settings.
"""
from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .config import PROFILE_NAMES, PROFILES, STRATEGIES, STRATEGY_NAMES, SimConfig
from .models import Direction
from .simulation import Simulation

# ---- colours -------------------------------------------------------------
BG = "#eef2f7"          # window background – soft blue-grey
SHAFT = "#dbe4f0"       # elevator shaft
LINE = "#b8c4d6"        # floor lines and borders
TEXT = "#1e293b"        # main text – dark navy
MUTED = "#64748b"       # labels and hints – slate grey
DOOR = "#475569"        # car doors – steel grey
CAR_INSIDE = "#e0f2fe"  # inside of car – light sky blue
LAMP_OFF = "#cbd5e1"    # hall-call lamp off
LAMP_ON = "#f59e0b"     # hall-call lamp on – amber
UP_COLOR = "#2563eb"    # going up – royal blue
DOWN_COLOR = "#e11d48"  # going down – rose red
SELECTED = "#dbeafe"    # highlighted floor
GOOD, WARNING, CRITICAL = "#16a34a", "#f59e0b", "#dc2626"   # load: green / amber / red
LED_BG, LED, LED_DIM = "#0b1220", "#22d3ee", "#0e7490"      # landing display: cyan on dark navy

RESULTS = Path(__file__).resolve().parent.parent / "results"


def load_status(car) -> tuple[str, str]:
    """Colour and word for how full a car is (never colour alone)."""
    if car.is_full:
        return CRITICAL, "FULL"
    if car.load / car.capacity >= 0.75:
        return WARNING, "ALMOST FULL"
    return GOOD, "SPACE"


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class SimulationGUI:
    FRAME_MS = 40          # 25 frames per second
    MAX_GUI_CARS = 4

    def __init__(self, root: tk.Tk, config: SimConfig):
        self.root = root
        self.base_cfg = config.with_overrides(cars=min(config.cars, self.MAX_GUI_CARS))
        self.sim: Simulation | None = None
        self.running = False
        self.frame = 0
        self._new_events: list[str] = []

        root.title("Elevator Control System Simulation - Group 04 (ET80363)")
        root.configure(bg=BG)
        root.minsize(1180, 700)
        self._make_vars(config)
        self._build_layout()
        self.restart()
        root.after(self.FRAME_MS, self._tick)

    # ================================================================ setup
    def _make_vars(self, cfg: SimConfig) -> None:
        self.var_strategy = tk.StringVar(value=STRATEGY_NAMES[cfg.strategy])
        self.var_profile = tk.StringVar(value=PROFILE_NAMES[cfg.traffic_profile])
        self.var_cars = tk.IntVar(value=min(cfg.cars, self.MAX_GUI_CARS))
        self.var_floors = tk.IntVar(value=cfg.floors)
        self.var_capacity = tk.IntVar(value=cfg.capacity)
        self.var_rate = tk.DoubleVar(value=cfg.arrival_rate)
        self.var_seed = tk.IntVar(value=cfg.seed)
        self.var_speed = tk.DoubleVar(value=2.0)
        self.var_random = tk.BooleanVar(value=True)
        self.var_landing = tk.IntVar(value=0)
        self.var_from = tk.IntVar(value=0)
        self.var_to = tk.IntVar(value=5)
        self.var_group = tk.IntVar(value=1)
        self.var_test_car = tk.StringVar(value="A")

    def _build_layout(self) -> None:
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        # ---------- toolbar
        bar = ttk.Frame(root, padding=(10, 8))
        bar.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.btn_run = ttk.Button(bar, text="▶  Start", width=10, command=self.toggle_run)
        self.btn_run.pack(side="left")
        ttk.Button(bar, text="↺  Restart", command=self.apply_settings).pack(side="left", padx=6)
        ttk.Label(bar, text="Speed").pack(side="left", padx=(14, 4))
        ttk.Scale(bar, from_=0.5, to=30, variable=self.var_speed, length=170,
                  command=lambda _=None: self._show_speed()).pack(side="left")
        self.lbl_speed = ttk.Label(bar, width=6)
        self.lbl_speed.pack(side="left", padx=(4, 14))
        ttk.Checkbutton(bar, text="Random passengers", variable=self.var_random,
                        command=self._toggle_random).pack(side="left")
        self.lbl_clock = ttk.Label(bar, font=("TkFixedFont", 13, "bold"))
        self.lbl_clock.pack(side="right")
        self.lbl_mode = ttk.Label(bar, foreground=MUTED)
        self.lbl_mode.pack(side="right", padx=14)
        self._show_speed()

        # ---------- column 0: the building
        self.canvas = tk.Canvas(root, bg="white", highlightthickness=1,
                                highlightbackground=LINE, width=380, height=600)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=(10, 6), pady=(0, 10))
        self.canvas.bind("<Button-1>", self._on_canvas_click)

        # ---------- column 1: landing display, car table, statistics
        mid = ttk.Frame(root)
        mid.grid(row=1, column=1, sticky="ns", padx=6, pady=(0, 10))

        land = ttk.LabelFrame(mid, text=" Landing display - what people waiting on a floor see ",
                              padding=8)
        land.pack(fill="x")
        row = ttk.Frame(land)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="I am standing on floor").pack(side="left")
        self.spin_landing = ttk.Spinbox(row, from_=0, to=9, width=4, textvariable=self.var_landing)
        self.spin_landing.pack(side="left", padx=6)
        ttk.Label(row, text="(or click a floor in the building)", foreground=MUTED).pack(side="left")
        self.led = tk.Canvas(land, bg=LED_BG, width=420, height=180, highlightthickness=0)
        self.led.pack(fill="x")

        cars_box = ttk.LabelFrame(mid, text=" Car status ", padding=8)
        cars_box.pack(fill="x", pady=(8, 0))
        cols = ("car", "floor", "state", "dir", "load", "free", "door", "dist", "stops")
        heads = ("Car", "Floor", "State", "Dir", "Load", "Free", "Door", "Dist", "Stops")
        widths = (34, 46, 100, 32, 44, 40, 58, 40, 44)
        self.tree = ttk.Treeview(cars_box, columns=cols, show="headings", height=4)
        for col, head, width in zip(cols, heads, widths):
            self.tree.heading(col, text=head)
            self.tree.column(col, width=width, anchor="center", stretch=False)
        self.tree.pack(fill="x")

        stats = ttk.LabelFrame(mid, text=" Live performance ", padding=8)
        stats.pack(fill="x", pady=(8, 0))
        self.stat_labels: dict[str, ttk.Label] = {}
        items = [("passengers", "Passengers created"), ("served", "Delivered"),
                 ("waiting", "Waiting now"), ("onboard", "Riding now"),
                 ("avg_wait", "Average wait"), ("max_wait", "Longest wait"),
                 ("avg_journey", "Average journey"), ("utilisation", "Utilisation"),
                 ("distance", "Floors travelled"), ("stops", "Stops"),
                 ("left_behind", "Left behind (full)"), ("door_reopens", "Door re-openings"),
                 ("door_alarms", "Door alarms"), ("safety", "Safety violations")]
        for i, (key, text) in enumerate(items):
            r, c = divmod(i, 2)
            ttk.Label(stats, text=text + ":", foreground=MUTED).grid(
                row=r, column=c * 2, sticky="w", padx=(0 if c == 0 else 16, 4), pady=1)
            label = ttk.Label(stats, text="-", font=("TkDefaultFont", 10, "bold"))
            label.grid(row=r, column=c * 2 + 1, sticky="w")
            self.stat_labels[key] = label

        # ---------- column 2: settings, manual tests, event log
        right = ttk.Frame(root)
        right.grid(row=1, column=2, sticky="ns", padx=(6, 10), pady=(0, 10))
        right.rowconfigure(3, weight=1)

        st = ttk.LabelFrame(right, text=" Settings (applied on Restart) ", padding=(8, 4))
        st.grid(row=0, column=0, sticky="ew")
        ttk.Label(st, text="Strategy").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(st, textvariable=self.var_strategy, state="readonly", width=19,
                     values=[STRATEGY_NAMES[s] for s in STRATEGIES]).grid(
            row=0, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=2)
        ttk.Label(st, text="Traffic").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Combobox(st, textvariable=self.var_profile, state="readonly", width=19,
                     values=[PROFILE_NAMES[p] for p in PROFILES]).grid(
            row=1, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=2)
        pairs = [
            ("Cars", ttk.Spinbox(st, from_=1, to=self.MAX_GUI_CARS, width=5,
                                 textvariable=self.var_cars)),
            ("Floors", ttk.Spinbox(st, from_=3, to=40, width=5, textvariable=self.var_floors)),
            ("Capacity", ttk.Spinbox(st, from_=1, to=20, width=5,
                                     textvariable=self.var_capacity)),
            ("People/min", ttk.Spinbox(st, from_=0, to=30, increment=0.5, width=5,
                                       textvariable=self.var_rate)),
            ("Seed", ttk.Spinbox(st, from_=0, to=99999, width=5, textvariable=self.var_seed)),
        ]
        for i, (text, widget) in enumerate(pairs):
            r, c = divmod(i, 2)
            ttk.Label(st, text=text).grid(row=2 + r, column=c * 2, sticky="w", pady=2,
                                          padx=(0 if c == 0 else 10, 0))
            widget.grid(row=2 + r, column=c * 2 + 1, sticky="w", padx=(6, 0), pady=2)
        ttk.Button(st, text="Apply and restart", command=self.apply_settings).grid(
            row=4, column=2, columnspan=2, sticky="ew", padx=(10, 0), pady=2)

        man = ttk.LabelFrame(right, text=" Add passengers (manual test) ", padding=(8, 4))
        man.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        ttk.Label(man, text="From").grid(row=0, column=0, sticky="w")
        self.spin_from = ttk.Spinbox(man, from_=0, to=9, width=4, textvariable=self.var_from)
        self.spin_from.grid(row=0, column=1, padx=4)
        ttk.Label(man, text="to").grid(row=0, column=2)
        self.spin_to = ttk.Spinbox(man, from_=0, to=9, width=4, textvariable=self.var_to)
        self.spin_to.grid(row=0, column=3, padx=4)
        ttk.Label(man, text="people").grid(row=0, column=4)
        ttk.Spinbox(man, from_=1, to=30, width=4, textvariable=self.var_group).grid(
            row=0, column=5, padx=4)
        ttk.Button(man, text="Add", width=6, command=self.add_manual).grid(row=0, column=6)
        ttk.Label(man, text="Tip: more people than the capacity shows FULL.",
                  foreground=MUTED).grid(row=1, column=0, columnspan=7, sticky="w", pady=(2, 0))

        safe = ttk.LabelFrame(right, text=" Door safety tests (20 s also sets off the alarm) ",
                              padding=(8, 4))
        safe.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        ttk.Label(safe, text="Car").grid(row=0, column=0, sticky="w")
        self.combo_car = ttk.Combobox(safe, textvariable=self.var_test_car, state="readonly",
                                      width=4)
        self.combo_car.grid(row=0, column=1, padx=4, sticky="w")
        ttk.Button(safe, text="Block 5 s", command=lambda: self.block_door(5)).grid(
            row=0, column=2, padx=2)
        ttk.Button(safe, text="Block 20 s", command=lambda: self.block_door(20)).grid(
            row=0, column=3, padx=2)
        ttk.Button(safe, text="Clear", width=6, command=self.clear_block).grid(
            row=0, column=4, padx=2)
        self.lbl_monitor = ttk.Label(safe, foreground=MUTED)
        self.lbl_monitor.grid(row=1, column=0, columnspan=5, sticky="w", pady=(2, 0))

        log = ttk.LabelFrame(right, text=" Event log ", padding=6)
        log.grid(row=3, column=0, sticky="nsew", pady=(6, 0))
        log.rowconfigure(0, weight=1)
        log.columnconfigure(0, weight=1)
        self.log_list = tk.Listbox(log, width=44, height=4, font=("TkFixedFont", 9),
                                   activestyle="none", borderwidth=0, highlightthickness=0)
        self.log_list.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log, orient="vertical", command=self.log_list.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_list.configure(yscrollcommand=scroll.set)
        ttk.Button(right, text="Save movement chart (last 10 min)",
                   command=self.save_chart).grid(row=4, column=0, sticky="ew", pady=(6, 0))

    # ============================================================ actions
    def _read_settings(self) -> SimConfig:
        names_s = {v: k for k, v in STRATEGY_NAMES.items()}
        names_p = {v: k for k, v in PROFILE_NAMES.items()}
        try:
            values = dict(strategy=names_s[self.var_strategy.get()],
                          traffic_profile=names_p[self.var_profile.get()],
                          cars=int(self.var_cars.get()), floors=int(self.var_floors.get()),
                          capacity=int(self.var_capacity.get()),
                          arrival_rate=float(self.var_rate.get()),
                          seed=int(self.var_seed.get()))
        except (tk.TclError, ValueError, KeyError):
            raise ValueError("Please enter whole numbers in the settings boxes.")
        if values["cars"] > self.MAX_GUI_CARS:
            raise ValueError(f"The window can draw at most {self.MAX_GUI_CARS} cars.")
        # In the window, random passengers keep coming until the user stops.
        return self.base_cfg.with_overrides(duration=10_000_000, **values)

    def apply_settings(self) -> None:
        try:
            cfg = self._read_settings()
        except ValueError as error:
            messagebox.showerror("Settings", str(error))
            return
        self.base_cfg = cfg
        self.restart()

    def restart(self) -> None:
        cfg = self.base_cfg.with_overrides(duration=10_000_000)
        self.sim = Simulation(cfg, record_trace=True)
        self.sim.building.event_listener = self._on_event
        if self.sim.traffic:
            self.sim.traffic.enabled = self.var_random.get()
        top = cfg.floors - 1
        for spin in (self.spin_landing, self.spin_from, self.spin_to):
            spin.configure(to=top)
        for var, default in ((self.var_landing, 0), (self.var_from, 0), (self.var_to, top)):
            if self._int(var, -1) > top or self._int(var, -1) < 0:
                var.set(default)
        names = [car.name for car in self.sim.building.elevators]
        self.combo_car.configure(values=names)
        if self.var_test_car.get() not in names:
            self.var_test_car.set(names[0])
        self.log_list.delete(0, "end")
        self._new_events.clear()
        self.lbl_mode.configure(text=f"{STRATEGY_NAMES[cfg.strategy]}  |  "
                                     f"{PROFILE_NAMES[cfg.traffic_profile]}  |  "
                                     f"{cfg.cars} car(s), {cfg.floors} floors, "
                                     f"capacity {cfg.capacity}")
        self.tree.delete(*self.tree.get_children())
        for car in self.sim.building.elevators:
            self.tree.insert("", "end", iid=str(car.cid))
        self._redraw()

    def toggle_run(self) -> None:
        self.running = not self.running
        self.btn_run.configure(text="⏸  Pause" if self.running else "▶  Start")

    def _toggle_random(self) -> None:
        if self.sim and self.sim.traffic:
            self.sim.traffic.enabled = self.var_random.get()

    def _show_speed(self) -> None:
        self.lbl_speed.configure(text=f"×{self.var_speed.get():.1f}")

    def add_manual(self) -> None:
        top = self.sim.cfg.floors - 1
        origin, dest = self._int(self.var_from, -1), self._int(self.var_to, -1)
        count = self._int(self.var_group, 1)
        if not (0 <= origin <= top and 0 <= dest <= top) or origin == dest:
            messagebox.showwarning("Add passengers",
                                   f"Choose two different floors between 0 and {top}.")
            return
        for _ in range(max(1, min(count, 50))):
            self.sim.add_passenger(origin, dest)
        self.var_landing.set(origin)
        self._redraw()

    def _selected_car(self):
        for car in self.sim.building.elevators:
            if car.name == self.var_test_car.get():
                return car
        return self.sim.building.elevators[0]

    def block_door(self, seconds: float) -> None:
        car = self._selected_car()
        car.obstruct(self.sim.now, seconds)
        self.sim.building.log(f"TEST: door sensor blocked for {seconds:.0f} s", car)

    def clear_block(self) -> None:
        car = self._selected_car()
        car.clear_obstruction()
        self.sim.building.log("TEST: door sensor cleared", car)

    def save_chart(self) -> None:
        from .report import movement_chart   # imported here: only needed on click
        trace = [(t, p) for t, p in self.sim.building.trace if t >= self.sim.now - 600]
        if len(trace) < 2:
            messagebox.showinfo("Movement chart", "Run the simulation for a moment first.")
            return
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / f"gui_movement_{time.strftime('%Y%m%d_%H%M%S')}.png"
        movement_chart(trace, self.sim.cfg.floors, path,
                       title=f"Car movement - {STRATEGY_NAMES[self.sim.cfg.strategy]}")
        messagebox.showinfo("Movement chart", f"Saved to:\n{path}")

    def _on_event(self, t: float, text: str) -> None:
        self._new_events.append(f"{clock(t)}  {text}")

    def _on_canvas_click(self, event) -> None:
        floors = self.sim.cfg.floors
        top, bottom = 50, 14
        fh = (self.canvas.winfo_height() - top - bottom) / floors
        level = floors - 1 - int((event.y - top) // fh)
        if 0 <= level < floors:
            self.var_landing.set(level)
            self.var_from.set(level)
            self._redraw()

    @staticmethod
    def _int(var, default: int) -> int:
        try:
            return int(var.get())
        except (tk.TclError, ValueError):
            return default

    # ============================================================ main loop
    def _tick(self) -> None:
        try:
            if self.running:
                self.sim.advance(self.FRAME_MS / 1000 * self.var_speed.get())
            self.frame += 1
            self._redraw(full=self.frame % 5 == 0)
        except Exception as error:     # never freeze silently
            self.running = False
            self.btn_run.configure(text="▶  Start")
            if not getattr(self, "_error_shown", False):
                self._error_shown = True
                messagebox.showerror("Simulation error", repr(error))
        self.root.after(self.FRAME_MS, self._tick)

    def _redraw(self, full: bool = True) -> None:
        self._draw_building()
        self._draw_landing_display()
        self._update_tree()
        self.lbl_clock.configure(text=f"t = {clock(self.sim.now)}")
        if self._new_events:
            for line in self._new_events[-200:]:
                self.log_list.insert("end", line)
            self._new_events.clear()
            excess = self.log_list.size() - 300
            if excess > 0:
                self.log_list.delete(0, excess - 1)
            self.log_list.see("end")
        if full:
            self._update_stats()

    # ============================================================ drawing
    def _draw_building(self) -> None:
        c = self.canvas
        c.delete("all")
        b = self.sim.building
        W, H = max(c.winfo_width(), 200), max(c.winfo_height(), 200)
        floors, cars = b.floors, b.elevators
        top, bottom = 50, 14
        fh = (H - top - bottom) / floors
        size = max(7, min(11, int(fh * 0.27)))

        def y_of(level: float) -> float:          # top edge of a floor band
            return top + (floors - 1 - level) * fh

        people_x0, people_w = 66, 96
        shaft_x0 = people_x0 + people_w + 8
        gap = 10
        shaft_w = max(46, min(110, (W - shaft_x0 - 10) / len(cars) - gap))

        selected = self._int(self.var_landing, 0)
        if 0 <= selected < floors:
            c.create_rectangle(0, y_of(selected), W, y_of(selected) + fh,
                               fill=SELECTED, outline="")

        for f in range(floors):
            y = y_of(f)
            mid_y = y + fh / 2
            c.create_line(0, y + fh, W, y + fh, fill=LINE)
            c.create_text(20, mid_y, text=str(f), fill=TEXT, font=("TkDefaultFont", size + 1, "bold"))
            r = max(3.5, min(7, fh * 0.16))
            if f < floors - 1:
                on = (f, Direction.UP) in b.hall_calls
                cy = mid_y - r - 1
                c.create_polygon(46 - r, cy + r, 46 + r, cy + r, 46, cy - r,
                                 fill=LAMP_ON if on else LAMP_OFF, outline="")
            if f > 0:
                on = (f, Direction.DOWN) in b.hall_calls
                cy = mid_y + r + 1
                c.create_polygon(46 - r, cy - r, 46 + r, cy - r, 46, cy + r,
                                 fill=LAMP_ON if on else LAMP_OFF, outline="")
            ups, downs = b.count_waiting(f, Direction.UP), b.count_waiting(f, Direction.DOWN)
            dots = [UP_COLOR] * ups + [DOWN_COLOR] * downs
            dot = max(3, min(5, fh * 0.12))
            for i, color in enumerate(dots[:8]):
                x = people_x0 + 4 + i * (dot * 2 + 3)
                c.create_oval(x - dot, mid_y - dot, x + dot, mid_y + dot, fill=color, outline="")
            if len(dots) > 8:
                c.create_text(people_x0 + 4 + 8 * (dot * 2 + 3), mid_y, anchor="w",
                              text=f"+{len(dots) - 8}", fill=TEXT, font=("TkDefaultFont", size))

        for i, car in enumerate(cars):
            x0 = shaft_x0 + i * (shaft_w + gap)
            x1 = x0 + shaft_w
            xm = (x0 + x1) / 2
            c.create_rectangle(x0, top, x1, H - bottom, fill=SHAFT, outline=LINE)
            color, word = load_status(car)
            c.create_text(xm, 14, text=f"Car {car.name}", fill=TEXT,
                          font=("TkDefaultFont", 10, "bold"))
            c.create_text(xm, 33, text=f"{car.direction.arrow} {round(car.position)}",
                          fill=TEXT, font=("TkFixedFont", 11, "bold"))

            pos = car.position
            cy0, cy1 = y_of(pos) + fh * 0.06, y_of(pos) + fh * 0.94
            cx0, cx1 = x0 + 5, x1 - 5
            c.create_rectangle(cx0, cy0, cx1, cy1, fill=CAR_INSIDE, outline=color, width=3)
            leaf = ((cx1 - cx0) / 2 - 2) * (1 - car.door_pos)
            if leaf > 0.5:
                c.create_rectangle(cx0 + 2, cy0 + 2, cx0 + 2 + leaf, cy1 - 1, fill=DOOR, outline="")
                c.create_rectangle(cx1 - 2 - leaf, cy0 + 2, cx1 - 2, cy1 - 1, fill=DOOR, outline="")
            # one dot per person on board, then the numbers
            body = (cy0 + cy1) / 2 + (5 if car.is_obstructed(self.sim.now) else 0)
            c.create_text(xm, body - (size * 0.7 if fh > 40 else 0),
                          text=f"{car.load}/{car.capacity}", fill=TEXT,
                          font=("TkDefaultFont", size + 2, "bold"))
            if fh > 40:
                c.create_text(xm, body + size * 0.9, text=word, fill=TEXT,
                              font=("TkDefaultFont", max(7, size - 2), "bold"))
            if car.is_obstructed(self.sim.now):
                c.create_rectangle(cx0 + 2, cy0 + 2, cx1 - 2, cy0 + 15, fill=CRITICAL,
                                   outline="")
                c.create_text(xm, cy0 + 8.5, text="BLOCKED", fill="white",
                              font=("TkDefaultFont", 7, "bold"))

        c.create_text(people_x0, top - 12, anchor="w", text="● up  ", fill=UP_COLOR,
                      font=("TkDefaultFont", 8, "bold"))
        c.create_text(people_x0 + 40, top - 12, anchor="w", text="● down", fill=DOWN_COLOR,
                      font=("TkDefaultFont", 8, "bold"))
        c.create_text(people_x0, top - 28, anchor="w", text="Waiting", fill=MUTED,
                      font=("TkDefaultFont", 8))

    def _arrival_text(self, car, floor: int) -> str:
        b = self.sim.building
        if car.floor == floor and car.state.is_door_state:
            return {"DOORS_OPENING": "ARRIVED", "DOORS_OPEN": "HERE - OPEN",
                    "DOORS_CLOSING": "LEAVING"}[car.state.name]
        calls = [c for c in b.hall_calls.values()
                 if c.floor == floor and c.assigned_car == car.cid]
        if calls:
            if car.is_full:
                return "next trip"
            eta = b.estimate_eta(car, floor, calls[0].direction)
            return "arriving" if eta < 1.5 else f"≈ {eta:.0f} s"
        if floor in car.cabin_calls:
            return "stops here"
        return ""

    def _draw_landing_display(self) -> None:
        c = self.led
        c.delete("all")
        b = self.sim.building
        floor = min(max(self._int(self.var_landing, 0), 0), b.floors - 1)
        W = max(c.winfo_width(), 300)
        rows = len(b.elevators)
        height = 66 + rows * 34 + 10
        if int(c.cget("height")) != height:
            c.configure(height=height)
        big = ("Courier", 15, "bold")
        mono = ("Courier", 11, "bold")
        c.create_text(12, 16, anchor="w", text=f"FLOOR {floor}", fill=LED, font=big)
        up, down = b.count_waiting(floor, Direction.UP), b.count_waiting(floor, Direction.DOWN)
        c.create_text(W - 12, 16, anchor="e", fill=LED,
                      text=f"waiting here  ▲ {up}   ▼ {down}", font=mono)
        heads = [(12, "CAR"), (46, "DIR"), (80, "AT"), (124, "ON BOARD"), (222, "SPACE"),
                 (316, "ARRIVAL")]
        for x, text in heads:
            c.create_text(x, 46, anchor="w", text=text, fill=LED_DIM, font=("Courier", 9, "bold"))
        c.create_line(10, 56, W - 10, 56, fill=LED_DIM)
        for i, car in enumerate(b.elevators):
            y = 74 + i * 34
            c.create_text(12, y, anchor="w", text=car.name, fill=LED, font=big)
            c.create_text(46, y, anchor="w", text=car.direction.arrow, fill=LED, font=big)
            c.create_text(80, y, anchor="w", text=f"{round(car.position)}", fill=LED, font=big)
            c.create_text(124, y, anchor="w", text=f"{car.load}/{car.capacity}",
                          fill=LED, font=big)
            color, _ = load_status(car)
            space = "FULL" if car.is_full else f"{car.spaces} free"
            c.create_rectangle(222, y - 11, 229, y + 11, fill=color, outline="")
            c.create_text(235, y, anchor="w", text=space, fill=LED, font=mono)
            c.create_text(316, y, anchor="w", text=self._arrival_text(car, floor),
                          fill=LED, font=("Courier", 10, "bold"))

    def _update_tree(self) -> None:
        now = self.sim.now
        for car in self.sim.building.elevators:
            door = ("blocked" if car.is_obstructed(now)
                    else "closed" if car.door_pos == 0 else
                    "open" if car.door_pos >= 1 else f"{car.door_pos * 100:.0f}%")
            self.tree.item(str(car.cid), values=(
                car.name, f"{car.position:.1f}", car.state.value, car.direction.arrow,
                f"{car.load}/{car.capacity}", car.spaces, door, car.distance, car.stops))

    def _update_stats(self) -> None:
        b = self.sim.building
        s = b.metrics.summary(b)
        values = {
            "passengers": s["passengers"], "served": s["served"],
            "waiting": b.total_waiting, "onboard": b.total_on_board,
            "avg_wait": f"{s['avg_wait']:.1f} s", "max_wait": f"{s['max_wait']:.1f} s",
            "avg_journey": f"{s['avg_journey']:.1f} s",
            "utilisation": f"{s['utilisation']:.0f} %",
            "distance": s["distance"], "stops": s["stops"],
            "left_behind": s["left_behind"], "door_reopens": s["door_reopens"],
            "door_alarms": s["door_alarms"],
        }
        for key, value in values.items():
            self.stat_labels[key].configure(text=str(value))
        bad = s["safety_violations"]
        self.stat_labels["safety"].configure(
            text="0 ✔" if not bad else f"{bad} ✘",
            foreground=GOOD if not bad else CRITICAL)
        self.lbl_monitor.configure(
            text=f"Safety monitor: {bad} violation(s) in {b.safety.checks:,} checks")


def launch(config: SimConfig) -> None:
    root = tk.Tk()
    style = ttk.Style(root)
    if "clam" in style.theme_names() and root.tk.call("tk", "windowingsystem") == "x11":
        style.theme_use("clam")
    style.configure("Treeview", rowheight=22)
    SimulationGUI(root, config)
    width = min(1500, root.winfo_screenwidth() - 40)     # never wider than the screen
    height = min(900, root.winfo_screenheight() - 80)
    root.geometry(f"{width}x{height}+10+10")
    try:                                   # open maximised where the OS allows it
        if root.tk.call("tk", "windowingsystem") == "x11":
            root.attributes("-zoomed", True)
        else:
            root.state("zoomed")
    except tk.TclError:
        pass
    root.mainloop()
