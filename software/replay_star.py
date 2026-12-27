"""SO-101 home-to-home pilot. Without --hardware this only inspects the CSV."""
import argparse
import csv
import hashlib
import io
import math
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime

from record_star import JOINTS, KEYS, ROOT

SOURCE = ROOT / "recordings" / "star-20261224-082145-587861.csv"
DIGEST = "57d34338c07f1851023e3318e4b87434f573c858188869ec826f9927193e1e8e"
FIRST, LAST = 260, 2920  # trim only idle time at both ends
PICK, WITHDRAW = 715, 2291
SPEED = (20.,)*5 + (35.,)
HOME_TOL = 4.
STABLE = .5
ENTRY = 2.
COUNTDOWN = 3.
NAMES = ["Pan", "Lift", "Elbow", "Wrist", "Roll", "Grip"]
SWEEP = [(1528,2646,-1504),(2032,3309,1131),(623,2047,-946),
         (2045,3760,594),(0,4095,-1881),(2035,3419,1268)]
LIMITS = [(-180*(b-a)/4095, 180*(b-a)/4095) for a,b,_ in SWEEP[:5]] + [(0.,100.)]


class Stop(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def unpack(data):
    v = tuple(float(data[k]) for k in KEYS)
    require(all(map(math.isfinite, v)), "Invalid reading")
    return v


def check_target(p):
    require(len(p)==6 and all(map(math.isfinite,p)), "Invalid target")
    for n, x, (lo,hi) in zip(NAMES,p,LIMITS):
        require(lo<=x<=hi, n+" outside reviewed range")


def diff(a,b):
    return tuple(x-y for x,y in zip(a,b))


def gap(a,b):
    return max(map(abs,diff(a,b)))


def between(a,b,f):
    if f <= 0:
        return a
    if f >= 1:
        return b
    return tuple(x+(y-x)*f for x,y in zip(a,b))


def ease(x):
    x = min(1., max(0., x))
    return x*x*(3-2*x)


def phase(i):
    if i < PICK:
        return "Approach"
    if i < 1310:
        return "Open and position"
    if i < 1440:
        return "Grasp and lift"
    if i < 1740:
        return "Carry"
    if i < 1880:
        return "Release"
    if i <= WITHDRAW:
        return "Withdraw"
    return "Return home"


@dataclass(frozen=True)
class Point:
    t: float
    target: tuple
    measured: tuple
    frame: int | str
    label: str


def load(path=SOURCE):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest()==DIGEST,
            "Recording changed. Inspect before replay.")
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    require(len(rows)==3571, "Incomplete take")
    points = []
    elapsed = 0.

    def add(target, actual, frame, label, dt):
        nonlocal elapsed
        check_target(target)
        if points:
            delta = diff(target,points[-1].target)
            require(max(map(abs,delta))<=1.5,"Abrupt command at "+str(frame))
            elapsed += max(dt, max(abs(d)/v for d,v in zip(delta,SPEED)))
        points.append(Point(elapsed,target,actual,frame,label))

    home = tuple(float(rows[0]["actual_"+k]) for k in JOINTS)
    check_target(home)
    for i in range(FIRST,LAST+1):
        row = rows[i]
        require(int(row["frame"])==i,"Frame sequence mismatch")
        t = float(row["sent_s"])
        cmd,obs = [tuple(float(row[prefix+k]) for k in JOINTS)
                   for prefix in ("target_","actual_")]
        check_target(obs)
        dt = t-prev if points else 0.
        if points:
            require(0<dt<.05,"Timing gap")
        # Smoothly join the measured approach and return during quiet
        # intervals on either side of the verified grasp/transport segment.
        mix = min(ease((i-PICK+35)/35), ease((WITHDRAW+35-i)/35))
        if mix>0:
            check_target(cmd)
        add(between(obs,cmd,mix),obs,i,phase(i),2*dt)
        prev=t
    require(gap(home,points[0].target)<.25,"Start differs from recorded home")
    finish=points[-1].target
    require(gap(finish,home)<=HOME_TOL,"Recorded return was not near home")
    # Correct the small wrist difference at rest, not via a shortcut
    # through the pickup area. This final blend is not a recorded frame.
    for j in range(1,61):
        p=between(finish,home,ease(j/60))
        add(p,p,"settle","Settle at home",2/60)
    return points


def check_calibration(f):
    for i,n in enumerate(JOINTS):
        c=f.calibration[n]
        require((c.range_min,c.range_max,c.homing_offset)==SWEEP[i] and
                c.id==i+1 and c.drive_mode==0, n+" calibration changed. Review recording.")


def describe(points):
    print("STAR   /   HOME TO HOME   /   COM6 follower only")
    print(SOURCE.name)
    print(f"Recorded frames {FIRST}-{LAST} | about {points[-1].t+ENTRY:.0f}s plus home check")
    print("Space starts one cycle after a 3s countdown. P or Esc cancels.")
    print("First pass EMPTY. Watch wrist, table edge and camera cable.")
    print("No movement to find home. No automatic repeat or recovery.")


def key(*,single=False):
    import msvcrt
    result=""
    while msvcrt.kbhit():
        k=msvcrt.getwch().lower()
        if k in ("\x00","\xe0"):
            msvcrt.getwch()
        elif k in ("p","\x1b","q"):
            result="p" if k!="q" else "q"
        elif not result:
            result=k
        # Score entry needs to retain queued digits and Enter. Motion polling
        # keeps the original drain-and-prioritize-stop behavior.
        if single:
            break
    return result


def line(label, x):
    return f" {label:<9}"+"".join(f"{n:>9}" for n in x)


def readings(label, x):
    return line(label,[f"{n:.1f}" for n in x])


class Session:
    def __init__(self, points, folder):
        self.points, self.folder = points, folder
        self.home = points[-1].target
        self.mode = "hold"
        self.last = self.actual = None
        self.prev = self.still_since = None
        self.note = "First pass empty. Keep clear of the whole path."
        self.trace = []
        self.done = self.pending = self.ready = False
        self.index = 0
        self.completed = 0
        self.label = "Check home"

    def observe(self, actual, now):
        self.actual = actual
        self.outside = next((i for i,(x,(lo,hi)) in enumerate(zip(actual,LIMITS))
                             if not lo-1.5<=x<=hi+1.5),None)
        self.near = self.outside is None and gap(actual,self.home)<=HOME_TOL
        if not self.near:
            self.still_since = None
        elif self.still_since is None or gap(actual,self.anchor)>.5:
            self.still_since, self.anchor = now,actual
        self.ready = self.near and now-self.still_since>=STABLE

    def stop(self, reason):
        if self.pending:
            return
        self.pending = self.mode in ("run","verify")
        self.mode = "hold"
        self.note = reason
        self.ready = False
        self.still_since = None

    def persist(self, result):
        if not self.pending:
            return
        self.folder.mkdir(parents=True,exist_ok=True)
        path = self.folder/(self.run_id+".csv")
        with path.open("x",newline="",encoding="utf-8") as f:
            w=csv.writer(f)
            w.writerow(["elapsed_s","source_frame"]+["actual_"+n for n in JOINTS]+["target_"+n for n in JOINTS])
            w.writerows(self.trace)
        with (self.folder/"pilot_log.csv").open("a",newline="",encoding="utf-8") as f:
            w=csv.writer(f)
            if f.tell()==0:
                w.writerow(["take","trace","command_sequence","outcome","samples","note"])
            w.writerow([SOURCE.name,path.name,"complete" if self.done else "interrupted",
                        result,len(self.trace),self.note])
        self.pending=False
        self.note="Saved "+path.name

    def start(self,now):
        # Never move a distant arm to home. Only ease from a verified
        # near-home reading. A tiny overshoot may be present at rest.
        self.initial=tuple(max(lo,min(hi,x)) for x,(lo,hi) in zip(self.actual,LIMITS))
        require(gap(self.initial,self.actual)<=1.5,"Outside sweep at rest. Inspect pose.")
        self.begin=self.last_action=now
        self.last=self.initial
        self.trace=[]
        self.index=0
        self.done=False
        self.mode="run"
        self.run_id=datetime.now().strftime("home-%Y%m%d-%H%M%S-%f")
        self.note="One cycle only. Keep clear until home is verified."
        self.label="Align at home"

    def tick(self,robot,k,now):
        if k in ("p","q","\x1b"):
            self.stop("Cancelled. Last target may remain active.")
            return
        if self.mode!="hold":
            require(0<now-self.prev<=.20,"Timing interruption. Inspect arm.")
        elif self.prev is not None and now-self.prev>.2:
            self.still_since=None
        self.prev=now
        self.observe(unpack(robot.get_observation()),now)
        if self.mode in ("countdown", "run", "verify") and getattr(robot, "live", False):
            require(time.monotonic()-now<.20,"Delayed sensor reading. Inspect arm.")
        if self.mode=="run":
            self.replay(robot,now)
        elif self.mode=="verify":
            if self.ready:
                self.done=True
                self.completed+=1
                self.stop("Home verified. Score the observed pickup and release.")
            elif now-self.finished>3:
                self.stop("Home not confirmed. No further commands.")
        elif self.pending:
            if k in ("1","2","3","4"):
                if k=="2" and not self.done:
                    self.note="Interrupted. Choose 1, 3 or 4."
                else:
                    self.persist({"1":"empty","2":"success","3":"failure","4":"unscored"}[k])
        elif self.mode=="countdown":
            if not self.ready or gap(self.actual,self.armed_at)>.5:
                self.stop("Pose changed. Countdown cancelled.")
            elif k and k!=" ":
                self.stop("Cancelled. No replay started.")
            elif now>=self.deadline:
                self.start(now)
        elif k==" " and self.ready:
            self.mode="countdown"
            self.armed_at=self.actual
            self.deadline=now+COUNTDOWN
            self.note="Clear the arm path. P / Esc cancels."

    def replay(self,robot,now):
        dt=now-self.last_action
        elapsed=now-self.begin
        if elapsed<ENTRY:
            target=between(self.initial,self.points[0].target,ease(elapsed/ENTRY))
            expected=target
            frame="entry"
        else:
            pt=self.points[self.index]
            previous=self.points[max(0,self.index-1)].t
            if dt+1e-6<pt.t-previous:
                return
            target,expected,frame,self.label=pt.target,pt.measured,pt.frame,pt.label
        check_target(target)
        for j,(x,y) in enumerate(zip(self.actual,expected)):
            require(abs(x-y)<=(10 if j==5 else 6),
                    f"{NAMES[j]} measured {x:.1f}, expected {y:.1f}. Held.")
        for d,v in zip(diff(target,self.last),SPEED):
            require(abs(d)<=v*dt+.002,"Command step too fast")
        require(gap(target,self.last)<=1.5,"Unexpected command step")
        sent=unpack(robot.send_action(dict(zip(KEYS,target))))
        require(gap(sent,target)<1e-5,"Device changed target")
        self.last=target
        self.last_action=now
        self.trace.append([round(elapsed,6),frame,*self.actual,*target])
        if frame!="entry":
            self.index+=1
            if self.index==len(self.points):
                self.mode="verify"
                self.finished=now
                self.still_since=None
                self.ready=False

    def panel(self,now):
        title={"hold":"HOME READY" if self.ready else "CHECK HOME",
               "countdown":"STARTING","run":"REPLAY","verify":"VERIFY HOME"}[self.mode]
        if self.pending:
            title="HOME VERIFIED" if self.done else "INTERRUPTED"
        body=[f" STAR    /    {title}    /    COM6    /    Verified cycles {self.completed}","-"*65]
        if self.pending:
            body+=[" [1] Empty test   "+("[2] Success" if self.done else "           ")+"   [3] Failure   [4] Unscored",
                   " Score this pass. No repeat until you press Space again."]
        elif self.mode=="run":
            body+=[f" {self.label:<21} {self.index/len(self.points):5.1%}    {now-self.begin:5.1f}s",
                   " [P / Esc] Interrupt. Stops new commands, no auto-return."]
        elif self.mode=="countdown":
            body+=[f" Motion in {max(0,self.deadline-now):.1f}s    [P / Esc] Cancel",
                   " Keep hands clear. Watch table edge and cable."]
        elif self.mode=="verify":
            body+=[" Waiting for stable home readings.", " Keep clear until stopped."]
        elif self.ready:
            body+=[" [Space] One pass in 3 seconds    [Q] Quit at rest",
                   " Check the X and drop area. Keep clear before Space." if self.completed
                   else " First test empty. Watch the wrist and camera cable."]
        elif self.near:
            body+=[" Checking that home is stable...", " No motion requested."]
        else:
            j=self.outside if self.outside is not None else max(range(6),key=lambda i:abs(self.actual[i]-self.home[i]))
            body+=[f" {NAMES[j]} away from home. Start disabled. No auto-move.",
                   " Check pose at rest. Do not force powered joints."]
        body+=["",line("Joint",NAMES),readings("Actual",self.actual)]
        if self.mode=="run":
            body.append(readings("Target",self.last))
        else:
            body.extend([readings("Home",self.home),readings("Offset",diff(self.actual,self.home))])
        body+=["",self.note,"-"*65," [P/Esc] Hold last command   [Q] Quit at rest (torque off)",
               " Software pause is not an emergency stop. Keep cutoff clear."]
        return body

class Follower:
    live=True

    def __init__(self):
        from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
        self.f=SO101Follower(SO101FollowerConfig(port="COM6",id="my_follower_arm",use_degrees=True))
        check_calibration(self.f)

    def connect(self):
        self.f.connect(calibrate=False)
        require(self.f.is_calibrated,"Device calibration mismatch. Inspect before continuing.")

    def close(self):
        if self.f.is_connected:
            self.f.disconnect()

    def get_observation(self):
        return self.f.get_observation()

    def send_action(self,data):
        return self.f.send_action(data)


def display(ui,now):
    lines=ui.panel(now)
    color=91 if ui.mode!="hold" else 92 if ui.ready else 96
    lines[0]=f"\033[1;{color}m{lines[0]}\033[0m"
    lines[-4]=f"\033[93m{lines[-4]}\033[0m"
    sys.stdout.write("\033[H"+"\033[K\n".join(lines)+"\033[K\033[J")
    sys.stdout.flush()


def live(points):
    from dashboard import terminal
    print("Close other arm programs. Start the follower at supported home.")
    print("The leader is unused. Remove the star for the first pass.")
    print("Connection cycles torque. Keep a physical power cutoff accessible.")
    print("P / Esc holds the last command. Disconnect only at supported rest.")
    if input("Type CONNECT and press Enter to enable hardware: ").strip()!="CONNECT":
        return
    ui=Session(points,ROOT/"pilots")
    robot=Follower()
    try:
        with terminal():
            robot.connect()
            key()
            painted=0
            ui.tick(robot,"",time.monotonic())
            while True:
                now=time.monotonic()
                k=key()
                cols,rows=shutil.get_terminal_size()
                if k=="q" and ui.mode=="hold":
                    break
                if cols<68 or rows<18:
                    ui.stop("Window too small. Stopped.")
                    if now-painted>.3:
                        print("\033[H\033[JPaused. Enlarge to 68 x 18 or more.",flush=True)
                        painted=now
                    time.sleep(.05)
                    continue
                old=ui.mode
                try:
                    ui.tick(robot,k,now)
                except Stop as err:
                    ui.stop(str(err))
                if k or old!=ui.mode or now-painted>.1:
                    display(ui,now)
                    painted=now
                if ui.mode=="run" and now-ui.begin>=ENTRY:
                    i=ui.index
                    deadline=ui.last_action+points[i].t-points[max(0,i-1)].t
                    time.sleep(max(0,min(.017,deadline-time.monotonic())))
                else:
                    time.sleep(max(0,1/60-(time.monotonic()-now)))
    finally:
        try:
            robot.close()
        finally:
            if ui.mode in ("run","verify"):
                ui.stop("Session interrupted")
            if ui.pending:
                ui.persist("unscored")
    print("Disconnected. Pilot results are under pilots.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware",action="store_true")
    args=parser.parse_args()
    try:
        path=load()
        describe(path)
        if args.hardware:
            live(path)
        else:
            print("Offline preview. No robot connection.")
    except (Stop,FileNotFoundError) as err:
        sys.exit(f"Stopped: {err}")
