"""V1 single-pass pilots. With no arguments, verify local files without opening devices."""
import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import sys
import time

from record_star import JOINTS, KEYS, ROOT
from replay_star import (Stop, require, gap, diff, ease, between, unpack, key,
                         NAMES, line, readings, SPEED, STABLE, HOME_TOL, COUNTDOWN, ENTRY)

SOURCE = ROOT/"recordings"/"star-v1-20261225-094029-240333.csv"
FOLDER = ROOT/"pilots"/"V1"
HASHES = {
    ".csv": "720fec0d6b122583f3d777de72658fc94c40dcbebd9a0f41f37699db7005a43c",
    ".json": "9ab8f08c8cfc047b8880c22ca8178ea15d8fbd2cfbc6dceb91fda15067bf3593",
    ".mp4": "2a81c9c7cdb2967eef77eabe33c770862194f252df681140dc20966edd0d6062",
    ".frames.tsv": "01b75da79bca519d2b3d14a3c4f739c83794ca111926126d509432be027f64a1",
}
FIRST, LAST = 135, 1880
GOAL = 5
CLOCK = time.perf_counter
PLAN = "V1-094029-half-speed-r1"
SCORES = {"1":"success", "2":"miss", "3":"push", "4":"slip", "5":"release_failure",
          "6":"other_failure", "7":"unscored"}


@dataclass(frozen=True)
class Step:
    dt: float
    goal: tuple
    frame: int
    fraction: float


def phase(i):
    for limit, name in [(645,"Approach"), (925,"Open and position"), (1040,"Close"),
                        (1300,"Lift and carry"), (1380,"Release"), (1540,"Withdraw")]:
        if i < limit:
            return name
    return "Return to rest"


def valid(p, limits, tolerance=0):
    require(len(p)==6, "Expected six joints")
    for name, x, (lo, hi) in zip(NAMES, p, limits):
        require(math.isfinite(x) and lo-tolerance <= x <= hi+tolerance,
                f"{name} outside reviewed range ({x:.2f})")


def check_step(a, b, dt):
    require(0 < dt <= .20, "Control timing interruption")
    require(gap(a,b) <= 1.5+1e-7, "Large command step")
    for name, distance, speed in zip(NAMES, diff(a,b), SPEED):
        require(abs(distance) <= dt*speed+1e-6, name+" command too fast")


@dataclass
class PathV1:
    steps: list
    limits: list
    calibration: dict
    home: tuple
    # Optional shared replay behavior. Pilot entry and return use the same home.
    phase_label: object = phase
    return_plan: object = None
    inspected_restart: bool = False

    @property
    def max_start_grip(self):
        return self.home[5]+HOME_TOL+(.5 if self.inspected_restart else 0.)

    def at_rest(self,pose):
        return (gap(pose[:5],self.home[:5])<=HOME_TOL and
                self.home[5]-HOME_TOL<=pose[5]<=self.max_start_grip)

    @property
    def duration(self):
        return ENTRY + sum(s.dt for s in self.steps)


def load(source=SOURCE):
    blobs = {}
    for ext, digest in HASHES.items():
        data = source.with_suffix(ext).read_bytes()
        require(hashlib.sha256(data).hexdigest()==digest, "Changed V1 source "+ext)
        if ext in (".csv", ".json"):
            blobs[ext] = data
    meta = json.loads(blobs[".json"])
    require(meta["csv"]==SOURCE.name and meta["version"]=="V1" and
            meta["video"]["status"]=="SAVED", "Wrong recording metadata")
    calibration = meta["calibration"]["my_follower_arm"]
    limits = []
    for i, name in enumerate(JOINTS):
        c = calibration[name]
        lo, hi = c["range_min"], c["range_max"]
        require(c["id"] == i+1 and c["drive_mode"]==0 and 0<=lo<hi<=4095,
                "Invalid calibration for "+name)
        radius = (hi-lo)*180/4095
        limits.append((-radius,radius) if i < 5 else (0.,100.))
    rows = list(csv.DictReader(io.StringIO(blobs[".csv"].decode("utf-8-sig"))))
    require(len(rows)==meta["samples"]==2012, "Incomplete V1 take")
    observations, targets, times = [], [], []
    for i, row in enumerate(rows):
        read, sent = float(row["read_s"]), float(row["sent_s"])
        require(int(row["frame"]) == i and 0<=read<=sent and
                (not i or times[-1]<read and 0<sent-times[-1]<.05), "Source timing error")
        observed, command, requested = [tuple(float(row[k+n]) for n in JOINTS)
                                        for k in ("actual_", "target_", "requested_")]
        valid(observed,limits)
        valid(command,limits)
        require(command==requested, "Changed command mapping")
        times.append(sent)
        observations.append(observed)
        targets.append(command)
    # Use the stable final rest for repeatability. The take started with a different roll.
    home = observations[-1]
    require(all(gap(x,home) <= .5 for x in observations[LAST:]), "Unstable end")
    require(all(gap(x,observations[0]) <= .5 for x in observations[:FIRST+1]), "Unstable start")
    require(gap(home,targets[LAST]) < .6, "Return target mismatch")
    require(gap(home,targets[FIRST]) < 9 and gap(home[:4],targets[FIRST][:4]) < 3,
            "Start/finish correction outside review")
    steps = [Step(0.,targets[FIRST],FIRST,1.)]
    for i in range(FIRST+1, LAST+1):
        a,b = targets[i-1:i+1]
        require(gap(a,b)<1.8, "Unexpected source discontinuity")
        dt = max(2*(times[i]-times[i-1]), *(abs(x)/s for x,s in zip(diff(b,a),SPEED)))
        pieces = max(1,math.ceil(gap(a,b)/1.5), math.ceil(dt/.05))
        for j in range(1,pieces+1):
            p = between(a,b,j/pieces)
            valid(p,limits)
            check_step(p,steps[-1].goal,dt/pieces)
            steps.append(Step(dt/pieces,p,i,j/pieces))
    return PathV1(steps,limits,calibration,home)


def check_calibration(robot, plan):
    require({n:asdict(c) for n,c in robot.calibration.items()}==plan.calibration,
            "Current follower calibration differs from the selected take")
    require(robot.config.use_degrees and robot.config.max_relative_target is None,
            "Unexpected follower units or clipping")


RETURN_TIMEOUT = "Return to rest not verified"


class GripperOutsideHome(Stop):
    """Arm is near home but the gripper failed the pre-torque check."""


class Home:
    def __init__(self, plan):
        self.plan, self.since = plan, None

    def update(self, pose, now):
        valid(pose, self.plan.limits, 1.5)
        if not self.plan.at_rest(pose):
            self.since = None
        elif self.since is None or gap(self.anchor,pose)>.5:
            self.since, self.anchor = now,pose
        return self.since is not None and now-self.since >= STABLE


class Cycle:
    """One non-resumable cycle. All intervals are minimum times. No catch-up."""
    def __init__(self, plan, pose, start):
        self.plan = plan
        valid(pose,plan.limits,1.5)
        require(plan.at_rest(pose), "Not at the selected rest pose")
        self.initial = tuple(min(hi,max(lo,x)) for x,(lo,hi) in zip(pose,plan.limits))
        self.last = self.initial
        self.index = 0
        self.start = self.previous = self.written = start
        self.label = "Align wrist at rest"
        self.stability = Home(plan.return_plan or plan)
        require(not self.stability.plan.inspected_restart,"Return must use the original home limits")
        self.finish = None
        self.done = False
        self.trace = []

    def tick(self, robot, now, cancel="", live=False):
        require(not self.done, "Already finished")
        require(cancel not in ("q","p","\x1b"), "Operator stopped the pass")
        require(0<now-self.previous<=.20, "Replay loop delayed")
        self.previous = now
        pose = unpack(robot.get_observation())
        valid(pose,self.plan.limits,1.5)
        if live:
            require(CLOCK()-now < .10, "Slow follower read")
        for i,(x,y) in enumerate(zip(pose,self.last)):
            require(abs(x-y) <= (10 if i==5 else 6),
                    f"{NAMES[i]} measured {x:.1f}, previous target {y:.1f}")
        if self.finish is not None:
            self.label = "Verifying return"
            self.done = self.stability.update(pose,now)
            require(self.done or now-self.finish<=3., RETURN_TIMEOUT)
            self.trace.append([now-self.start,"verify",1.,*pose,*self.last])
            return
        elapsed = now-self.start
        if elapsed < ENTRY:
            goal = between(self.initial,self.plan.steps[0].goal,ease(elapsed/ENTRY))
            frame, fraction = "entry", elapsed/ENTRY
        else:
            if self.index==0 and self.plan.inspected_restart:
                require(abs(pose[5]-self.plan.home[5])<=HOME_TOL,
                        "Gripper did not settle during entry. Stop and inspect before approach.")
            step = self.plan.steps[self.index]
            goal,frame,fraction = step.goal,step.frame,step.fraction
            self.label = self.plan.phase_label(frame)
            if now-self.written < step.dt:
                return
        valid(goal,self.plan.limits)
        check_step(goal,self.last,now-self.written)
        if live:
            require(key() not in ("p","q","\x1b"), "Operator stopped the pass")
        sent = unpack(robot.send_action(dict(zip(KEYS,goal))))
        require(gap(goal,sent)<1e-5, "Follower changed requested target")
        self.written = now
        self.last = goal
        self.trace.append([elapsed,frame,fraction,*pose,*sent])
        if frame!="entry":
            self.index += 1
            if self.index==len(self.plan.steps):
                self.finish = now

    def delay(self):
        if self.finish is not None or self.previous-self.start<ENTRY:
            return 1/60
        return min(.05,self.plan.steps[self.index].dt)



FIELDS = ["run","kind","pilot","source","plan","command_sequence","outcome","samples","note",
          "video_status","trace","video","timing","settings"]


class Book:
    """Reserve before motion. An unexpected process exit leaves an unscored row."""
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file = self.folder/"pilot_log.csv"
        self.rows = []
        if self.file.exists():
            with self.file.open(encoding="utf-8",newline="") as f:
                reader = csv.DictReader(f)
                require(reader.fieldnames==FIELDS,"Unexpected V1 log header")
                self.rows = list(reader)
            require(all(r["source"]==SOURCE.name and r["plan"]==PLAN for r in self.rows),
                    "Different trajectory in V1 pilot folder")
        self.current = None

    @property
    def count(self):
        return sum(r["kind"]=="star" for r in self.rows)

    @property
    def cleared(self):
        return bool(self.rows and self.rows[-1]["command_sequence"]=="complete" and
                    self.rows[-1]["video_status"] in ("SAVED","REVIEW") and
                    any(r["kind"]=="empty" and r["outcome"]=="clear" for r in self.rows) and
                    (self.rows[-1]["kind"]!="empty" or self.rows[-1]["outcome"]=="clear"))

    def write(self):
        tmp = self.file.with_suffix(".tmp")
        with tmp.open("w",newline="",encoding="utf-8") as f:
            w = csv.DictWriter(f,fieldnames=FIELDS)
            w.writeheader()
            w.writerows(self.rows)
        tmp.replace(self.file)

    def reserve(self, kind):
        require(self.current is None, "Previous score pending")
        require(self.count<GOAL and kind in ("empty","star"), "Pilot batch complete")
        require(kind=="empty" or self.cleared,"Clear an empty pass first")
        number = str(self.count+1) if kind=="star" else ""
        tag = "star-0"+number if number else "empty"
        stem = tag+"-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        r = dict(run=stem,kind=kind,pilot=number,source=SOURCE.name,plan=PLAN,
                 command_sequence="unconfirmed",outcome="unscored",samples=0,
                 note="No final result",video_status="unconfirmed",trace=stem+".csv",
                 video=stem+".mp4",timing=stem+".frames.tsv",settings=stem+".json")
        self.rows.append(r)
        self.current = r
        self.write()
        return self.folder/r["trace"]

    def record(self, cycle, reason):
        r = self.current
        r.update(command_sequence="complete" if cycle.done else "interrupted",
                 note=reason, samples=len(cycle.trace))
        with (self.folder/r["trace"]).open("x",newline="",encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["elapsed_s","source_frame","fraction"]+
                       [s+n for s in ("actual_","target_") for n in JOINTS])
            w.writerows(cycle.trace)
        self.write()

    def score(self, outcome, video_status):
        r = self.current
        require(r is not None, "No pending attempt")
        require(outcome in (("clear","unsafe","unscored") if r["kind"]=="empty"
                            else SCORES.values()), "Invalid outcome")
        if outcome in ("success","clear"):
            require(r["command_sequence"]=="complete", "Cannot pass an interrupted cycle")
        r.update(outcome=outcome, video_status=video_status)
        self.write()
        self.current = None


def show(lines, color=96):
    width = max(30,shutil.get_terminal_size().columns-2)
    body = [s[:width] for s in lines]
    body[0]=f"\033[1;{color}m{body[0]}\033[0m"
    sys.stdout.write("\033[H"+"\033[K\n".join(body)+"\033[K\033[J")
    sys.stdout.flush()


def panel(book, title, instructions, bottom, color=96):
    if hasattr(book, "render"):
        return book.render(title, instructions, bottom, color)
    show([f" V1   /   {title}    /   COM6    /    Star pilots {book.count}/{GOAL}",
          "-"*66,*instructions,"",*bottom,"","-"*66,
          " P / Esc stops new commands. No automatic recovery or repeat.",
          " Keep clear. Physical power cutoff within reach."], color)


def check_console():
    cols,rows = shutil.get_terminal_size()
    require(cols>=72 and rows>=18, "Enlarge terminal to at least 72 x 18")


def wait_ready(robot, video, plan, book):
    stable = Home(plan)
    kind = "star" if book.cleared else "empty"
    confirm = "r" if kind=="star" else "e"
    armed = deadline = None
    previous = painted = 0
    key()  # discard stale input before requesting a new confirmation
    while True:
        check_console()
        k = key()
        if k=="q":
            return None
        require(video.healthy(), "Camera stream unavailable")
        now = CLOCK()
        pose = unpack(robot.get_observation())
        require(CLOCK()-now < .1, "Delayed follower reading")
        if previous and now-previous > .2:
            stable = Home(plan)
            armed = deadline = None
        previous = now
        ready = stable.update(pose,now)
        if not ready or k in ("p","\x1b") or (armed and gap(pose,armed)>.5):
            armed = deadline = None
        elif deadline is not None:
            if k and k!=" ":
                armed = deadline = None
            elif now>=deadline:
                return kind,pose
        elif k==confirm:
            armed = pose
        elif armed and k==" ":
            deadline = now+COUNTDOWN
        if k or now-painted>.13:
            if not ready:
                title = "CHECK HOME"
                message = " Waiting for stable rest. No automatic search for home."
            elif deadline:
                title = "STARTING"
                message = f" Motion in {deadline-now:.1f}s. P or Esc cancels."
            elif armed:
                title = "ARMED   /   "+kind.upper()
                message = " [Space] One pass after a 3 s countdown. Clear the whole path."
            else:
                title = "HOME READY"
                message = (" [R] Confirm star reset on outline and correct orientation." if kind=="star"
                           else " [E] Confirm EMPTY path. Remove the star for this pass.")
            panel(book,title,[message," [Q] Disconnect at supported rest. Camera is ready.",
                " First check wrist cable, table, edge and floor clearance."],
                [line("Joint",NAMES),readings("Actual",pose),readings("Home",plan.home),
                 readings("Offset",diff(pose,plan.home))],92 if ready and not deadline else 93)
            painted = now
        time.sleep(.016)


def run_pass(robot, video, plan, book, kind, pose, *, metadata=None):
    check_console()
    require(video.healthy() and shutil.disk_usage(book.folder).free>=1024**3,
            "Camera unavailable or less than 1 GB free")
    path = book.reserve(kind)
    start = CLOCK()
    cycle = Cycle(plan,pose,start)
    reason = "Session interrupted"
    take = None
    try:
        video.start(path,start)
        painted = 0
        while not cycle.done:
            check_console()
            now = CLOCK()
            k = key()
            if k in ("p","q","\x1b"):
                raise Stop("Operator interrupted")
            # An abrupt automatic halt over the edge could strand a held object.
            # As in recording, video errors are visible and recorded independently.
            cycle.tick(robot,now,cancel=k,live=True)
            if now-painted>.12:
                panel(book,"REPLAY   /   "+kind.upper(),
                      [f" {cycle.label}   {cycle.index/len(plan.steps):.0%}   {now-start:.1f}s",
                       " "+video.status()," Watch the robot. P / Esc interrupts."],
                      [line("Joint",NAMES),readings("Target",cycle.last)],93)
                painted = now
            if not cycle.done:
                delay = cycle.delay()
                deadline = (cycle.written+delay if cycle.finish is None and now-start>=ENTRY
                            else now+delay)
                time.sleep(max(0.,deadline-CLOCK()))
        reason = "Return verified. Score physical outcome separately."
    except (Exception,KeyboardInterrupt) as exc:
        reason = str(exc) or "Keyboard interrupt"
    finally:
        end = CLOCK()
        meta = dict(kind=kind, pilot=book.current.get("pilot",""), source=SOURCE.name,
                    sha256=HASHES[".csv"], plan=PLAN, calibration=plan.calibration,
                    first=FIRST,last=LAST,entry_seconds=ENTRY,speed_limits=SPEED,
                    csv=path.name,samples=len(cycle.trace),return_verified=cycle.done,reason=reason)
        if metadata is not None:
            meta.update(metadata)
        take = video.finish(end,meta)
        book.record(cycle,reason)
    panel(book,"RETURN VERIFIED" if cycle.done else
          ("HOME NOT VERIFIED" if reason==RETURN_TIMEOUT else "INTERRUPTED"),
          [" "+reason," No more motion commands. Last target may remain active."],
          [" Saving video and checking playback..."," Stay clear of the follower."],92 if cycle.done else 91)
    status = "FAILED"
    if take and take.done.wait(30) and hasattr(take,"result"):
        status = take.result["status"]
    return cycle.done,reason,status



def score(book, done, reason, video_status):
    empty = book.current["kind"]=="empty"
    options = ({"1":"clear","2":"unsafe","7":"unscored"} if empty else SCORES)
    instructions = ([" [1] Clear path, no contact or snags", " [2] Contact / unsafe   [7] Unscored"]
                    if empty else [" [1] Lift, carry and release beyond the edge",
                                   " [2] Miss   [3] Pushed   [4] Dropped early",
                                   " [5] Release failed   [6] Other failure   [7] Unscored"])
    if not done:
        instructions = instructions[1:]
    key()
    while True:
        panel(book, "SCORE "+book.current["kind"].upper(),
              [" "+reason, " Camera: "+video_status+"   Q saves unscored.",
               " Last target may still be active. Keep the path clear."],
              instructions+[" Scores reflect the physical result. No auto-repeat."], 96 if done else 91)
        k = key()
        if k=="q":
            k="7"
            quit_after=True
        else:
            quit_after=False
        if k in options and (k!="1" or done):
            outcome=options[k]
            book.score(outcome,video_status)
            return quit_after or not done or video_status=="FAILED" or (empty and outcome!="clear")
        time.sleep(.08)


def connect_at_rest(follower, plan, *, choose_entry=None):
    # Same SO101Follower setup as stock connect(calibrate=False), but read and
    # confirm the calibrated rest pose BEFORE configure() can enable torque.
    # This reviewed device has no LeRobot cameras. Wrist video runs separately.
    check_calibration(follower,plan)
    require(not follower.cameras, "Unexpected robot camera configuration")
    follower.bus.connect()
    try:
        require(follower.is_calibrated, "Servo and saved follower calibration differ")
        if choose_entry is not None:
            plan = choose_entry(unpack(follower.get_observation()))
        home = Home(plan)
        start = CLOCK()
        while True:
            actual = unpack(follower.get_observation())
            now = CLOCK()
            require(now-start < 3, "Rest check timed out")
            if not plan.at_rest(actual):
                valid(actual,plan.limits,1.5)
                if gap(actual[:5],plan.home[:5])<=HOME_TOL:
                    raise GripperOutsideHome(
                        f"Gripper outside home. Actual {actual[5]:.2f}, home {plan.home[5]:.2f}.\n"
                        f"Maximum opening at rest: {plan.max_start_grip:.2f} gripper units. "
                        "Other five joints in range.\n"
                        "No configuration or target writes. Power off before inspection.")
                raise Stop("Outside home. No configuration or target writes.\n"+
                           line("Joint",NAMES)+"\n"+readings("Actual",actual)+"\n"+
                           readings("Home",plan.home)+"\n"+readings("Offset",diff(actual,plan.home)))
            if home.update(actual,now):
                break
            time.sleep(.025)
    except BaseException:
        follower.bus.disconnect(disable_torque=False)
        raise
    follower.configure()
    return plan


def live(plan):
    from dashboard import terminal
    from wrist_video import WristVideo
    from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
    book = Book(FOLDER)
    require(book.count<GOAL,"All five star pilots are logged. Review the batch before any more runs.")
    print("Close recorders and Camera. COM6 follower only. No leader needed.")
    print("Use the supported end pose from the second take. Keep the power cutoff accessible.")
    print("Check cable, table edge, drop zone and clamps. Connecting can cycle torque.")
    print("Remove the star for the empty pass." if not book.cleared else
          f"Next star pilot {book.count+1} of {GOAL}. Reset only when safe at rest.")
    print("Never enter the robot's sweep while it can move. Q disconnects at supported rest.")
    if input("Type CONNECT then Enter to open the camera and follower > ").strip()!="CONNECT":
        return
    check_console()
    robot=SO101Follower(SO101FollowerConfig(port="COM6", id="my_follower_arm",use_degrees=True))
    check_calibration(robot,plan)
    video = WristVideo()
    try:
        video.open(book.folder)
        connect_at_rest(robot,plan)
        with terminal():
            while book.count<GOAL:
                ready = wait_ready(robot,video,plan,book)
                if ready is None:
                    break
                done,reason,status=run_pass(robot,video,plan,book,*ready)
                halt=score(book,done,reason,status)
                if halt or book.count==GOAL:
                    key()
                    panel(book, "BATCH COMPLETE" if book.count==GOAL else "STOPPED",
                          [" "+reason, " No further passes in this session."],
                          [" [Q] Disconnect only at supported rest. Torque may release.",
                           " Keep clear. If unsafe use the physical power cutoff."], 93)
                    while key()!="q":
                        time.sleep(.05)
                    break
    finally:
        try:
            if robot.is_connected:
                robot.disconnect()
        finally:
            video.close()
    print(f"Disconnected. Star attempts {book.count}/{GOAL}. Results: {book.file}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware",action="store_true")
    args=parser.parse_args()
    plan=load()
    print("\nSO-ARM101  /  V1 REPLAY  /  FIVE STAR PILOTS")
    print("Selected:",SOURCE.name)
    print(f"Frames {FIRST}-{LAST} | {len(plan.steps)} path commands | at least {plan.duration:.1f}s per run")
    print(line("Joint",NAMES))
    print(readings("Home",plan.home))
    print("Each run needs confirmation and Space. P or Esc stops new commands.")
    if args.hardware:
        live(plan)
    else:
        print("Offline path check only. No devices opened.")


if __name__=="__main__":
    try:
        main()
    except (Stop, OSError, ValueError, RuntimeError) as exc:
        sys.exit("Stopped: "+str(exc))
