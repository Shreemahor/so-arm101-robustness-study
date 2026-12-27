"""Read-only SO-101 leader test. No follower driver, torque changes or motor goals."""
import csv
from datetime import datetime
import json
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parent
NAMES = "shoulder_pan shoulder_lift elbow_flex wrist_flex wrist_roll gripper".split()
WRISTS = ("wrist_flex", "wrist_roll")
JUMP = 10.0  # Diagnostic flag for a slow hand test, not a motion limit.
STEPS = (
    (0, "REST", "Leave the leader at a comfortable midrange pose."),
    (5, "GRIP", "Keep the wrist still. Slowly open and relax the gripper."),
    (13, "BEND", "Keep grip still. Bend the wrist slightly, well short of the problem angle."),
    (22, "HOLD", "Stay well inside easy travel. Hold the wrist still and gently open the grip."),
    (31, "REST", "Rest the leader. The check ends automatically."),
)
GRIP_STEPS = (
    (0, "REST", "Hold still. Wait for the GRIP prompt."),
    (3, "GRIP", "Keep wrist still. Gently open and relax ONLY the gripper twice."),
    (11, "REST", "Rest the leader. Saving the check."),
)


def grip_result(samples):
    if not samples:
        return "No GRIP samples recorded."
    grip, bend = zip(*samples)
    span = max(grip) - min(grip)
    result = f"Grip span {span} ticks | Wrist bend span {max(bend)-min(bend):.2f} deg"
    if span == 0:
        result += "\nNo gripper change recorded. Note whether the handle actually moved."
    return result


def inspect_sample(raw, previous, leader_limits, follower_limits):
    flags = []
    numbers = {}
    for joint in NAMES:
        value = raw[joint]
        delta = value - previous[joint] if previous else None
        numbers[joint + "_ticks"] = value
        numbers[joint + "_delta"] = delta
        if not 0 <= value <= 4095:
            flags.append(f"{joint} outside single-turn range")
        if joint not in WRISTS:
            continue
        lo, hi = leader_limits[joint]
        flo, fhi = follower_limits[joint]
        # Same degree conversion as the local LeRobot 0.6.2 STS3215 driver.
        angle = (value - (lo + hi) / 2) * 360 / 4095
        projected = int(angle * 4095 / 360 + (flo + fhi) / 2)
        numbers[joint + "_deg"] = round(angle, 4)
        numbers[joint + "_projected_follower_ticks"] = projected
        if delta is not None and abs(delta) * 360 / 4095 > JUMP:
            flags.append(f"{joint} abrupt reading {previous[joint]} -> {value}")
        if not lo <= value <= hi:
            flags.append(f"{joint} beyond leader calibration")
        if not flo <= projected <= fhi:
            flags.append(f"{joint} projected outside follower calibration")
    return numbers, " | ".join(flags)


def read_limits(leader):
    other = leader.calibration_dir.parents[1] / "robots/so_follower/my_follower_arm.json"
    reference = json.loads(other.read_text(encoding="utf-8-sig"))
    leader_limits = {j: (leader.calibration[j].range_min, leader.calibration[j].range_max)
                     for j in WRISTS}
    follower_limits = {j: (reference[j]["range_min"], reference[j]["range_max"]) for j in WRISTS}
    for bounds in (leader_limits, follower_limits):
        for lo, hi in bounds.values():
            if not 0 <= lo < hi <= 4095:
                raise ValueError("Invalid wrist calibration. Stop here.")
    return leader_limits, follower_limits


def monitor(bus, limits, output, quit_requested, clock=time.perf_counter, sleep=time.sleep,
            *, grip_only=False):
    steps, duration = (GRIP_STEPS, 12) if grip_only else (STEPS, 35)
    grip_samples = []
    previous = last_stage = writer = None
    test_start = settled_at = anchor = None
    initial_overrun = True
    start = clock()
    next_status = 0
    print("\n[SETUP] Leader only. Stay away from the problem position.")
    print("If it moves freely, ease the wrist away from the end toward a comfortable bend.")
    print("Stop moving as soon as HOLD HERE appears. No sweep. No exact angle needed.")
    print("Anywhere between -45 and +45 deg is fine. Hold still for 2 seconds.")
    print("Never force it. Q ends the check. Setup times out after 45 seconds.")
    while True:
        elapsed = clock() - start
        if quit_requested():
            print("\nCheck ended early by user.")
            return
        if test_start is None:
            if elapsed >= 45:
                print("\nSetup ended. Timed test did not start. Do not force the wrist.")
                return
            stage = None
        else:
            if elapsed - test_start >= duration:
                print(f"\n[DONE] {duration} seconds complete. No wrist flags during the timed test.")
                print(grip_result(grip_samples))
                return
            stage = next(row for row in reversed(steps) if elapsed - test_start >= row[0])
        if last_stage != stage:
            print(f"\n[{stage[1]}] {stage[2]}", flush=True)
            last_stage = stage
        raw = bus.sync_read("Present_Position", normalize=False)
        read_time = clock() - start
        numbers, warning = inspect_sample(raw, previous, *limits)
        row = dict(seconds=round(read_time, 6), phase=stage[1] if stage else "SETUP",
                   **numbers, flag=warning)
        if writer is None:
            writer = csv.DictWriter(output, fieldnames=list(row))
            writer.writeheader()
        writer.writerow(row)
        if stage and stage[1] == "GRIP":
            grip_samples.append((raw["gripper"], numbers["wrist_flex_deg"]))
        # Log a pre-existing bend overrun while returning to midrange. Once
        # inside the sweep, any excursion stops the check, even during setup.
        initial_overrun = initial_overrun and warning == "wrist_flex beyond leader calibration"
        stop = bool(warning) and not initial_overrun
        if stage is None and not stop:
            bend = numbers["wrist_flex_deg"]
            if warning or abs(bend) > 45:
                settled_at = anchor = None
                status = "Toward middle only"
            else:
                if anchor is None:
                    print("\n>>> HOLD HERE. Keep wrist still. Wait for GRIP. <<<", flush=True)
                    next_status = 0
                if anchor is None or abs(bend - anchor) > 2:
                    anchor, settled_at = bend, read_time
                status = f"HOLD HERE {max(0, 2 - (read_time - settled_at)):.1f}s"
                if read_time - settled_at >= 2:
                    test_start = read_time
        else:
            status = "STOP" if stop else f"{stage[1]} {read_time - test_start:4.1f}/{duration}s"
        if stop or read_time >= next_status:
            output.flush()
            print(f"\r{status:20} Bend {numbers['wrist_flex_deg']:+6.1f} deg  "
                  f"Roll {numbers['wrist_roll_deg']:+6.1f} deg  Grip {raw['gripper']:4d} ticks  "
                  "Q quit  ", end="", flush=True)
            next_status = read_time + .15
        if stop:
            print("\n[STOP] Rest the leader. " + warning)
            if stage is None:
                print("Still in SETUP. The timed test never started.")
            return
        previous = dict(raw)
        sleep(max(0, 1 / 60 - (clock() - start - elapsed)))


def check(leader, folder, quit_requested, *, grip_only=False):
    limits = read_limits(leader)
    bus = leader.bus
    # Use the bus directly. SO101Leader.connect would configure the motors.
    bus.connect()
    try:
        torque = bus.sync_read("Torque_Enable", normalize=False)
        if any(torque[j] != 0 for j in NAMES):
            raise RuntimeError("Leader torque is on. Do not move it. No settings changed.")
        if not bus.is_calibrated:
            raise RuntimeError("COM5 does not match the saved leader calibration. Check the device.")
        folder.mkdir(exist_ok=True, parents=True)
        path = folder / datetime.now().strftime("leader-%Y%m%d-%H%M%S-%f.csv")
        with path.open("x", newline="", encoding="utf-8") as output:
            print("Saving readings to", path, flush=True)
            print("Leader wrist bend sweep in ticks", limits[0]["wrist_flex"])
            monitor(bus, limits, output, quit_requested, grip_only=grip_only)
    finally:
        bus.disconnect(disable_torque=False)


def main():
    print("WRIST CHECK   |   LEADER ONLY   |   COM5")
    print("Close every robot program. Follower must be OFF with power and USB disconnected.")
    print("Only the leader should be connected. Begin at rest, away from either wrist limit.")
    print("Never seek the jump or push against resistance. Stop moving if anything feels wrong.")
    print("GRIP     12 seconds after setup. Keep the wrist still. Recommended now.")
    print("LEADER   35 seconds after setup. Includes a small wrist bend.")
    choice = input("Type GRIP or LEADER then Enter. Enter alone cancels: ").strip().upper()
    if choice not in ("GRIP", "LEADER"):
        return
    try:
        import msvcrt
        from lerobot.teleoperators.so_leader import SO101Leader, SO101LeaderConfig
        leader = SO101Leader(SO101LeaderConfig(port="COM5", id="my_leader_arm", use_degrees=True))
        check(leader, ROOT / "diagnostics",
              lambda: msvcrt.kbhit() and msvcrt.getwch().lower() in ("q", "\x1b"),
              grip_only=choice == "GRIP")
    except KeyboardInterrupt:
        print("\nInterrupted.")
    except Exception as exc:
        print(f"\n[STOP] {exc}")
    finally:
        print("Keep the follower disconnected. This check cannot clear it for live use.")


if __name__ == "__main__":
    main()
