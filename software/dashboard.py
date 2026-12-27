"""PowerShell dashboard. Rendering never polls or commands the robot."""
import ctypes
import shutil
import sys
from contextlib import contextmanager

ESC = "\033["
SIM_KEYS = "adwieufgzxoc"
JOG_KEYS = "adwserfgzxoc"
JOINTS = ("Pan", "Lift", "Elbow", "Wrist", "Roll", "Grip")
COLORS = dict(blue=96, ok=92, warn=93, danger=91, accent=95, text=97, muted=37)


def clean(s):
    return "".join(c if c.isprintable() else " " for c in str(s))


def screen(c, now, width=80, height=24, color=True):
    lines = []
    w = max(1, min(width-1, 94))

    def add(s, tone="text", bold=False):
        s = clean(s)[:w]
        if color:
            s = f"{ESC}{'1;' if bold else ''}{COLORS[tone]}m{s}{ESC}0m"
        lines.append(s)

    def rule():
        add("-"*w, "blue")

    mode = c.mode
    sim = c.sim
    rec = bool(c.record)
    name = {"align":"ALIGN", "idle":"READY", "teach":"RECORDING" if rec else "TELEOP",
            "jog":"JOINT CONTROL", "armed":"ARMED", "play":"PLAYBACK"}[mode]
    if mode == "idle" and c.tone == "danger":
        name = "PAUSED"
    badge = "SIM  /  No hardware connected" if sim else "LIVE  /  COM5 leader + COM6 follower"
    add(f" {badge}    |    {name}    |    SO-101", "blue" if sim else "danger", True)
    if w < 66 or height < 18:
        add(" P / Esc pause   Q quit", "warn")
        add(" Enlarge to 67 x 18 or more", "warn")
        add(c.notice, "danger")
        return lines[:height]
    rule()
    if mode == "idle":
        if c.tone == "danger":
            tip = "Check the warning below before re-engaging."
        elif c.details:
            tip = "Match Start using J, then P. Check clearance before arming."
        elif c.points:
            tip = "Move with T or J, pause with P, then K to add a pose."
        elif c.files:
            tip = "V checks the selected path. T starts a new demonstration."
        else:
            tip = "Start with T to teach a motion, J to jog or K for pose 1."
        add(" NEXT   "+tip, "ok", True)
        add(" [T] Teleoperate     [J] Jog joints     [K] Capture waypoint", "blue")
        add(f" [U] Undo   [/] Segment {c.duration:2}s   [S] Save waypoints ({len(c.points)})")
        add(" [N] Next file       [V] Preview        [A] Arm one replay", "blue")
    elif mode == "align":
        add(" ALIGN   No movement commands are being sent.", "warn", True)
        add(" Match Leader to Actual. Adjust shows how far to move.", "blue")
        add(" Aim for 3 or less in each column. Tap T when aligned.")
        add(" [P] Cancel   A/D W/I E/U F/G Z/X O/C adjust virtual leader" if sim else " [P] Cancel    Only move the leader arm.")
    elif mode == "teach":
        add(" VIRTUAL LEADER   Tap the key pairs below. No arm will move." if sim
            else " DIRECT   COM6 follows COM5 positions. Move slowly.", "blue" if sim else "warn", True)
        if rec:
            add(f" REC  {now-c.started:5.1f} / 180s    {len(c.record)} frames    [S] Save and pause", "danger", True)
            add(" Finish near your starting pose for easier replay.", "ok")
            add(" [P] or Esc discards this take.", "warn")
        else:
            add(" [R] Begin recording     [P] Pause for waypoint capture", "ok", True)
            add(" Try D then A to move pan out and back." if sim else
                " Match poses before T. Fast moves can replay more slowly.")
            add(" Move to your starting pose, then press R.")
    elif mode == "jog":
        add(" JOG   Tap a key below to move one joint. Holding repeats.", "warn", True)
        add(f" Step  {c.step:.1f}    [-] 0.5   [+] 1.0    [P] Finish jogging", "blue")
        add(" First key decreases, second increases. Watch actual values.")
        add(" To save a waypoint, pause with P then press K.", "ok")
    elif mode == "armed":
        add(f" ARMED   {max(0,c.deadline-now):.1f}s left    [Space] Play once", "danger", True)
        add(" [Esc] Cancel   |   Other commands also cancel", "warn")
        add(" Check the entire path is clear before pressing Space.")
        add(" No automatic repeat.")
    else:
        end = c.times[-1]
        pct = min(1, (now-c.start)/end)
        n = int(28*pct)
        add(f" PLAY   [{'#'*n}{'-'*(28-n)}]  {pct:4.0%}   {end*(1-pct):.1f}s left", "accent", True)
        add(" [P] or Esc interrupts playback.", "warn")
        add(" Last targets stay active. Check the physical result.")
        add(" Replay ends in Ready.")
    rule()
    def row(label, vals, tone="text"):
        add(f" {label:9}" + "".join(f"{v:>9}" for v in vals), tone)
    def numbers(label, vals, tone="text"):
        row(label, [f"{v:.1f}" for v in vals], tone)
    row("Joint", JOINTS, "blue")
    numbers("Actual", c.actual)
    if mode == "align":
        numbers("Leader", c.leader_now, "blue")
        numbers("Adjust", [x-y for x,y in zip(c.actual, c.leader_now)], "ok" if c.matched else "warn")
    elif mode == "teach" and not sim:
        numbers("Target", c.goal, "blue")
    if mode == "jog" or (sim and mode == "teach"):
        pairs = JOG_KEYS if mode == "jog" else SIM_KEYS
        row("- / +", [a.upper()+"/"+b.upper() for a,b in zip(pairs[::2],pairs[1::2])], "ok")
    if c.details and mode in ("idle", "armed", "jog"):
        first = c.rows[0][1]
        numbers("Start", first, "accent")
        delta = [y-x for x,y in zip(c.actual,first)]
        numbers("To start", delta, "warn" if max(map(abs,delta))>1 else "ok")
        if height >= 22 and mode == "idle":
            numbers("Min", c.low)
            numbers("Max", c.high)
            numbers("End", c.rows[-1][1])
    add(" Pan through roll in degrees   /   Grip on a 0-100 scale", "muted")
    rule()
    if c.files:
        add(f" Path {c.index+1}/{len(c.files)}   {c.files[c.index].name}", "accent")
    elif rec:
        add(" Recording in memory. Press S before leaving teleoperation.", "warn")
    else:
        add(" No saved paths yet. Use T then R to record.", "muted")
    if c.details:
        add(f" {len(c.rows)} frames   Replay {c.times[-1]:.2f}s   Start tolerance: 1 per joint", "muted")
    lines = lines[:height-3]
    add(" "+(c.limited or c.notice), "warn" if c.limited else c.tone, True)
    if c.help and height >= 22:
        add(" Teach: T > R > move > S     Replay: V > A > Space", "blue")
        add(" Poses: K > J > move > P > K > S    [ shorter   ] longer")
    footer = " [P/Esc] Pause   [?] Help   [Q] Quit" + ("" if sim else " (releases torque)")
    lines = lines[:height-2]
    add(footer, "warn", True)
    add(" Tap keys without Enter. Restart with --hardware for live mode." if sim
        else " Pause holds last target. Keep physical power cutoff accessible.", "muted" if sim else "danger")
    return lines


@contextmanager
def terminal():
    kernel = ctypes.windll.kernel32
    handle = ctypes.c_void_p(kernel.GetStdHandle(-11))
    mode = ctypes.c_ulong()
    if not sys.stdout.isatty() or not kernel.GetConsoleMode(handle, ctypes.byref(mode)) or not kernel.SetConsoleMode(handle, mode.value | 4):
        raise SystemExit("Open in Windows Terminal with PowerShell. Console display unavailable.")
    try:
        sys.stdout.write(ESC+"?1049h"+ESC+"?25l")
        previous = []
        def draw(c, now):
            cols, rows = shutil.get_terminal_size()
            view = screen(c, now, cols, rows, True)
            changes = []
            for i in range(min(rows, max(len(previous), len(view)))):
                line = view[i] if i < len(view) else ""
                if i >= len(previous) or previous[i] != line:
                    changes.append(f"{ESC}{i+1};1H{line}{ESC}K")
            if changes:
                sys.stdout.write("".join(changes))
                sys.stdout.flush()
            previous[:] = view
        yield draw
    finally:
        sys.stdout.write(ESC+"0m"+ESC+"?25h"+ESC+"?1049l")
        sys.stdout.flush()
        kernel.SetConsoleMode(handle, mode.value)
