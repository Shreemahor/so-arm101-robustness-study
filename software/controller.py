"""SO-101 experiment console. Default mode has no hardware dependencies."""
import argparse
import shutil
from dashboard import terminal, SIM_KEYS, JOG_KEYS
import bisect
import json
import math
import time
from datetime import datetime
from pathlib import Path

NAMES = "shoulder_pan shoulder_lift elbow_flex wrist_flex wrist_roll gripper".split()
KEYS = [n + ".pos" for n in NAMES]
ROOT = Path(__file__).resolve().parent
HZ = 30
SPEED = [20]*5 + [35]  # degrees/s, then gripper scale units/s
EPS = 1e-6
TEACH_HZ = 60
ALIGN = 3.0  # entry only, degrees or grip scale units


class Guard(Exception):
    pass


def check(ok, why):
    if not ok:
        raise Guard(why)


def vector(data):
    return [float(data[k]) for k in KEYS]


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def measured(values):
    # A calibration sweep defines the target range, not all possible readings.
    check(isinstance(values, list) and len(values)==6 and all(map(finite,values)),
          "Invalid follower reading")
    return values


def pose(p, limits):
    check(isinstance(p, list) and len(p) == 6, "Expected six joints")
    for n, x, (lo, hi) in zip(NAMES, p, limits):
        check(finite(x) and lo <= x <= hi, f"{n} outside {lo:.2f}..{hi:.2f}")
    return p


def distance(a, b):
    return max(abs(x-y) for x, y in zip(a, b))


def check_gap(a, b, limit, reason):
    for n, x, y in zip(NAMES, a, b):
        check(abs(x-y) <= limit+EPS, f"{n} {reason}: {abs(x-y):.2f} > {limit}")


def seconds(a, b):
    return max(abs(x-y)/v for x, y, v in zip(a, b, SPEED))


def blend(a, b, fraction):
    return [x+(y-x)*fraction for x, y in zip(a, b)]


class Sim:
    profile = "sim"
    limits = [(-90, 90)]*5 + [(0, 100)]

    def __init__(self):
        self.p = [0.0]*5 + [50.0]
        self.lead = self.p.copy()

    def read(self):
        return self.p.copy()

    def leader(self):
        return self.lead.copy()

    def send(self, p, *, teaching=False):
        self.p = p.copy()
        return self.read()

    def close(self):
        pass


class Hardware:
    def __init__(self):
        from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
        from lerobot.teleoperators.so_leader import SO101Leader, SO101LeaderConfig
        self.f = SO101Follower(SO101FollowerConfig(port="COM6", id="my_follower_arm",
                            use_degrees=True, max_relative_target=3.0))
        self.l = SO101Leader(SO101LeaderConfig(port="COM5", id="my_leader_arm", use_degrees=True))
        for device in (self.f, self.l):
            check(set(device.calibration) == set(NAMES), "Missing calibration. Check IDs.")
        cal = self.f.calibration
        self.profile = ["my_follower_arm", [[cal[n].id, cal[n].homing_offset,
                        cal[n].range_min, cal[n].range_max, cal[n].drive_mode] for n in NAMES]]
        self.limits = []
        for n in NAMES[:-1]:
            span = (cal[n].range_max-cal[n].range_min)*180/4095
            check(0 < span <= 180, "Invalid calibration span")
            self.limits.append((-span, span))
        self.limits.append((0, 100))

    def connect(self):
        for d in (self.l, self.f):
            d.connect(calibrate=False)
            check(d.is_calibrated, "Calibration mismatch. Stop and check hardware.")

    def read(self):
        return vector(self.f.get_observation())

    def leader(self):
        return vector(self.l.get_action())

    def send(self, p, *, teaching=False):
        # Stock SO-101 direct position commands for manual teaching only.
        # Autonomous and jog writes retain LeRobot's 3-unit clamp.
        if not teaching:
            return vector(self.f.send_action(dict(zip(KEYS, p))))
        previous = self.f.config.max_relative_target
        try:
            self.f.config.max_relative_target = None
            return vector(self.f.send_action(dict(zip(KEYS, p))))
        finally:
            self.f.config.max_relative_target = previous

    def close(self):
        try:
            if self.f.is_connected:
                self.f.disconnect()
        finally:
            if self.l.is_connected:
                self.l.disconnect()


def validate(doc, robot):
    check(isinstance(doc, dict) and doc.get("profile") == robot.profile
          and doc.get("format") == "so101-deg-v1" and doc.get("keys") == KEYS,
          "Wrong arm, calibration, simulation or format")
    rows = doc.get("frames")
    check(isinstance(rows, list) and 2 <= len(rows) <= 12000, "Need 2..12000 frames")
    last = None
    for row in rows:
        check(isinstance(row, list) and len(row) == 2, "Invalid frame")
        t, p = row
        check(finite(t) and 0 <= t <= 1800, "Invalid time or over 30 minutes")
        pose(p, robot.limits)
        if last is None:
            check(t == 0, "Start time must be zero")
        else:
            dt = t-last[0]
            check(dt > 0 and seconds(last[1], p) <= dt+EPS, "Nonmonotonic or too fast")
        last = row
    return rows


def sample(rows, times, t):
    if t >= times[-1]:
        return rows[-1][1]
    i = bisect.bisect_right(times, t)
    a, p = rows[i-1]
    b, q = rows[i]
    return blend(p, q, (t-a)/(b-a))


class Console:
    def __init__(self, robot, folder, now):
        self.robot, self.folder = robot, folder
        self.sim = isinstance(robot, Sim)
        self.mode = "idle"
        self.prev = now
        self.goal = measured(robot.read())
        self.points, self.record, self.files = [], [], []
        self.step = 0.5
        self.duration = 2
        self.actual = self.goal
        self.limited = ""
        self.progress = {}
        self.details = self.help = False
        self.message("Simulation ready. T uses keyboard input." if self.sim else "Live. Check readings before motion.")
        self.refresh()

    def message(self, text, tone="ok"):
        self.notice, self.tone = text, tone

    def refresh(self):
        self.files = sorted(self.folder.glob("*.json"), reverse=True)
        self.index = 0

    def save(self, kind, frames):
        doc = dict(format="so101-deg-v1", profile=self.robot.profile, keys=KEYS,
                   kind=kind, frames=frames)
        if kind == "demo":
            # Preserve the capture clock separately. Only replay is slowed.
            doc["capture_s"] = [t for t, _ in frames]
            doc["observed"] = self.measured
            doc["mapping"] = "absolute"
            replay = [[0., frames[0][1]]]
            for (t0, a), (t1, b) in zip(frames, frames[1:]):
                replay.append([replay[-1][0]+max(t1-t0, seconds(a, b)), b])
            doc["frames"] = replay
        validate(doc, self.robot)
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / (datetime.now().strftime("%Y%m%d-%H%M%S-%f")+f"-{kind}.json")
        with path.open("x") as f:
            json.dump(doc, f, allow_nan=False)
        self.refresh()
        self.details = False
        self.message("Saved " + path.name + "   V previews replay.")

    def preview(self):
        check(self.files, "No saved paths")
        path = self.files[self.index]
        check(path.stat().st_size < 8000000, "File too large")
        with path.open() as f:
            self.rows = validate(json.load(f), self.robot)
        self.times = [t for t, p in self.rows]
        self.low = [min(col) for col in zip(*(p for _,p in self.rows))]
        self.high = [max(col) for col in zip(*(p for _,p in self.rows))]
        self.details = True
        self.message("Preview only. To start shows the adjustment needed.")

    def fault(self, err):
        # Save the reason even after the alternate terminal screen closes.
        event = f"{datetime.now().isoformat(timespec='seconds')} {self.mode} {err}"
        self.pause()
        self.message(f"PAUSED  {err}", "danger")
        if not self.sim:
            try:
                with (ROOT/"last-pause.txt").open("w", encoding="utf-8") as f:
                    print(event, file=f)
                    for name, actual, goal in zip(NAMES, self.actual, self.goal):
                        print(f"{name}: measured {actual:.2f}, prior target {goal:.2f}", file=f)
            except OSError:
                pass

    def leader_pose(self):
        raw = self.robot.leader()
        check(len(raw) == 6 and all(finite(v) for v in raw), "Invalid leader reading")
        # Calibrated ranges differ between arms. Never extrapolate.
        bounded = [max(lo, min(hi, x)) for x,(lo,hi) in zip(raw,self.robot.limits)]
        self.limited = ""
        for n,x,y in zip(NAMES,raw,bounded):
            if abs(x-y) > EPS:
                self.limited = f"{n} at calibrated limit. Reverse direction."
                break
        return bounded

    def align(self, actual, engage):
        self.details = False
        self.mode = "align"
        self.goal = actual
        self.leader_now = self.leader_pose()
        self.matched = distance(self.leader_now, actual) <= ALIGN
        if not self.matched:
            self.message("Move only the leader to match Actual. P cancels.", "warn")
        elif engage:
            self.mode = "teach"
            self.progress.clear()
            self.message("Virtual leader active. Tap D to see pan change." if self.sim
                         else "Direct position control active. Move slowly.", "warn")
        else:
            self.message("Aligned. Press T to follow or P to cancel.")

    def monitor(self, target, actual, now):
        # Look for a stationary joint while the operator is moving away.
        # An existing load-dependent offset alone cannot trip this test.
        for i, name in enumerate(NAMES):
            if name == "gripper":  # contact is expected during grasping
                continue
            error = target[i]-actual[i]
            # Bound even a fast pull against a stationary arm before timeout.
            check(abs(error) <= 14, f"{name} large separation. Check for obstruction.")
            step = target[i]-self.goal[i]
            direction = 1 if error > 0 else -1
            if abs(error) < 3 or step*direction < -EPS:
                self.progress.pop(i, None)
                continue
            start, position, initial, sign = self.progress.get(
                i, (now, actual[i], self.goal[i], direction))
            if sign != direction or (actual[i]-position)*direction >= .25:
                start, position, initial, sign = now, actual[i], self.goal[i], direction
            if (target[i]-initial)*direction < 3:
                start = now
            self.progress[i] = start, position, initial, sign
            check(now-start < .35, f"{name} no movement. Check for obstruction.")

    def virtual_input(self, k):
        if self.sim and k and k in SIM_KEYS:
            i = SIM_KEYS.index(k)
            lo, hi = self.robot.limits[i//2]
            value = self.robot.lead[i//2] + (.5 if i%2 else -.5)
            self.robot.lead[i//2] = max(lo, min(hi, value))

    def teach(self, k, now, actual):
        if k == "s" and self.record:
            self.save("demo", self.record)
            self.pause()
            return
        self.virtual_input(k)
        target = self.leader_pose()
        check_gap(target, self.leader_now, 7, "leader jump")
        self.leader_now = target
        self.monitor(target, actual, now)
        if self.record:
            check(now-self.started <= 180, "Recording timeout")
        self.goal = pose(self.robot.send(target, teaching=True), self.robot.limits)
        if k == "r" and not self.record:
            self.started = now
            self.measured = []
            self.message("Recording. S saves. Replay may be slower.", "danger")
        elif not self.record:
            return
        self.record.append([now-self.started, self.goal])
        self.measured.append(actual)

    def pause(self):
        self.progress = {}
        self.limited = ""
        self.mode = "idle"
        self.record = []

    def tick(self, k, now):
        dt = now-self.prev
        self.prev = now
        if k == "?" and self.mode != "armed":
            self.help = not self.help
            self.message("Help toggled. Enlarge to 80 x 24 for all shortcuts.")
            k = ""
        if k in ("p", "\x1b"):
            recording = bool(self.record)
            self.pause()
            self.message("Paused. Last target retained. Unsaved take discarded." if recording else "Paused. Last target retained.", "warn")
            return
        actual = measured(self.robot.read())
        self.actual = actual
        if self.mode == "align":
            self.virtual_input(k)
            self.align(actual, k == "t")
            return
        if self.mode != "idle":
            check(0 < dt <= .25, "Loop stalled")
            if self.mode == "teach":
                self.teach(k, now, actual)
                return
            check_gap(actual, self.goal, 4, "tracking error")
        if self.mode == "armed":
            pose(actual, self.robot.limits)
            check(now <= self.deadline, "Arm timeout")
            check(distance(actual, self.rows[0][1]) <= 1, "Start mismatch")
            if k == " ":
                self.mode, self.start = "play", now
                self.message("Playing once.", "accent")
            elif k:
                self.pause()
                self.message("Playback cancelled.", "warn")
            return
        target = None
        if self.mode == "play":
            elapsed = now-self.start
            target = sample(self.rows, self.times, elapsed)
        elif self.mode == "idle":
            if k == "t":
                self.align(actual, True)
            elif k == "j":
                pose(actual, self.robot.limits)
                self.mode, self.goal = "jog", actual
                self.jog = actual.copy()
                self.message("Jog active. Tap keys individually.")
            elif k == "k":
                pose(actual, self.robot.limits)
                t = 0 if not self.points else self.points[-1][0]+self.duration
                if self.points:
                    need = seconds(self.points[-1][1], actual)
                    check(need <= self.duration, f"Increase segment to at least {math.ceil(need)}s")
                self.points.append([t, actual])
                self.details = False
                self.message(f"Pose {len(self.points)} captured at {t}s.")
            elif k == "u" and self.points:
                self.points.pop()
                self.message("Last pose removed.", "warn")
            elif k in ("[", "]"):
                self.duration = max(1, min(30, self.duration+(1 if k == "]" else -1)))
            elif k == "s":
                self.save("points", self.points)
                self.points = []
            elif k == "n" and self.files:
                self.index = (self.index+1) % len(self.files)
                self.details = False
                self.message("Selection changed. V previews the path.")
            elif k in ("v", "a"):
                self.preview()
                if k == "a":
                    pose(actual, self.robot.limits)
                    check(distance(actual, self.rows[0][1]) <= 1, "Move to start first (within 1 unit)")
                    self.mode, self.deadline, self.goal = "armed", now+5, actual
                    self.message("Press Space only when ready.", "danger")
            return
        elif self.mode == "jog":
            if k in ("+", "=", "-"):
                self.step = 1 if k != "-" else .5
            target = self.jog.copy()
            if k and k in JOG_KEYS:
                i = JOG_KEYS.index(k)
                target[i//2] = self.goal[i//2] + self.step*(1 if i%2 else -1)
                self.jog = pose(target, self.robot.limits)
        pose(target, self.robot.limits)
        budget = min(dt, .05)
        need = seconds(self.goal, target)
        if self.mode == "play":
            check(need <= budget+.10, "Replay falling behind")
        cmd = blend(self.goal, target, min(1, budget/max(need, EPS)))
        check_gap(cmd, actual, 3, "feedback gap")
        if cmd != self.goal:
            sent = self.robot.send(cmd)
            check(distance(sent, cmd) < EPS, "Hardware clipped target")
            self.goal = cmd
        if self.mode == "play" and elapsed >= self.times[-1] and distance(self.goal, target) < EPS:
            self.pause()
            self.message("Playback finished. Check outcome. A arms another run.")


def main():
    import msvcrt
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", action="store_true")
    args = parser.parse_args()
    if args.hardware:
        print("COM5 leader / COM6 follower. Connection can cycle torque. Rest both arms, clear workspace.")
        if input("Type CONNECT to enable hardware: ") != "CONNECT":
            return
        robot = Hardware()
    else:
        robot = Sim()
    label = "LIVE" if args.hardware else "SIM"
    try:
        with terminal() as draw:
            if args.hardware:
                robot.connect()
            ui = Console(robot, ROOT/"trajectories"/label, time.monotonic())
            painted = 0
            while True:
                now = time.monotonic()
                k = ""
                while msvcrt.kbhit():
                    key = msvcrt.getwch().lower()
                    if key in ("\x00", "\xe0"):
                        msvcrt.getwch()
                        continue
                    if key in ("p", "\x1b", "q"):
                        k = key
                    elif not k:
                        k = key
                if k == "q":
                    break
                cols, rows = shutil.get_terminal_size()
                if cols < 67 or rows < 18:
                    if ui.mode != "idle":
                        ui.pause()
                        ui.message("Paused on resize. Unfinished take discarded.", "warn")
                    k = ""
                before = ui.mode
                try:
                    ui.tick(k, now)
                except (Guard, json.JSONDecodeError) as err:
                    ui.fault(err)
                if k or ui.mode != before or now-painted >= .09:
                    draw(ui, now)
                    painted = now
                rate = TEACH_HZ if ui.mode == "teach" else HZ
                time.sleep(max(0, 1/rate-(time.monotonic()-now)))
    finally:
        robot.close()
        print("\nDisconnected.")


if __name__ == "__main__":
    main()
