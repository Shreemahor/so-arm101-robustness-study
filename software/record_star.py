"""Record commands and feedback through LeRobot's stock teleop_loop on Windows."""
import argparse
import csv
from dataclasses import asdict
from datetime import datetime
import json
import math
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parent
JOINTS = "shoulder_pan shoulder_lift elbow_flex wrist_flex wrist_roll gripper".split()
KEYS = [name + ".pos" for name in JOINTS]


class Pause(Exception):
    pass


class Quit(Exception):
    pass


class DirectFollow:
    """Pass normal leader positions through, with start and discontinuity checks."""
    def __init__(self, calibration):
        self.bounds = {}
        for name in JOINTS[:-1]:
            c = calibration[name]
            if not 0 <= c.range_min < c.range_max <= 4095:
                raise ValueError(f"Invalid follower sweep for {name}")
            # LeRobot's STS3215 degree coordinates, centered at the saved midpoint.
            self.bounds[name+".pos"] = (c.range_max - c.range_min)*180/4095
        self.previous = None

    def prepare(self, action, obs):
        goals = dict(action)
        for k, limit in self.bounds.items():
            pos = action[k]
            goals[k] = max(-limit, min(limit, pos))
            if self.previous is not None and abs(pos-self.previous[k]) > 12:
                raise Pause(f"{k} leader jumped over 12 degrees in one sample. Check the arm.")
            max_gap = 8 if self.previous is None else 15
            if abs(goals[k]-obs[k]) > max_gap:
                raise Pause(f"{k} poses too far apart. Leader goal {goals[k]:.1f}, follower {obs[k]:.1f}. "
                            "Match the leader to the resting follower before T.")
        grip = "gripper.pos"
        if not 0 <= action[grip] <= 100:
            raise Pause("Invalid gripper request.")
        if self.previous is None and abs(action[grip]-obs[grip]) > 10:
            raise Pause("Match the gripper openings before T.")
        self.previous = dict(action)
        return goals


class Capture:
    """Record measured feedback, returned targets, and V1 requests before checks."""
    def __init__(self, follower, folder, key, clock=time.perf_counter, *, metadata=None, video=None,
                 direct=None):
        self.robot = follower
        self.name = follower.name
        self.action_features = follower.action_features
        self.folder, self.key, self.clock = folder, key, clock
        self.metadata = metadata
        self.video = video
        self.direct = direct
        self.file = None
        self.path = None
        self.count = 0
        self.last_status = 0

    def start(self):
        if self.video and not self.video.healthy():
            print("\n[NOT RECORDING] Camera unavailable. Still following. Return to rest.", flush=True)
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        prefix = "star-v1-" if self.metadata else "star-"
        self.path = self.folder / datetime.now().strftime(prefix + "%Y%m%d-%H%M%S-%f.csv")
        self.file = self.path.open("x", newline="", encoding="utf-8")
        self.writer = csv.writer(self.file)
        self.writer.writerow(["frame", "read_s", "sent_s"] +
                             [prefix+n for prefix in ("actual_", "target_") for n in JOINTS] +
                             (["requested_"+n for n in JOINTS] if self.metadata else []))
        self.count = 0
        self.last_status = 0
        self.start_time = self.clock()
        if self.video:
            try:
                self.video.start(self.path, self.start_time)
            except Exception as exc:
                self.file.close()
                self.file = None
                print(f"\n[NOT RECORDING] {exc}. Empty CSV only. Still following.", flush=True)
                return
            print("\n[REC] Wrist video + joints. S saves both. P saves both and pauses.", flush=True)
            return
        print("\n[REC] S saves this take. P saves and pauses.\n", flush=True)

    def save(self):
        if self.file is None:
            return
        end = self.clock()
        if self.video:
            self.video.finish(end, dict(self.metadata or {}, csv=self.path.name, samples=self.count))
        self.file.close()
        self.file = None
        print(f"\nSaved {self.count} samples to {self.path}", flush=True)
        if self.video:
            print("Video verification runs in the background. Keep this window open.", flush=True)
        elif self.metadata:
            try:
                with self.path.with_suffix(".json").open("x", encoding="utf-8") as out:
                    json.dump(dict(self.metadata, csv=self.path.name, samples=self.count), out, indent=2)
            except (OSError, TypeError, ValueError) as error:
                print(f"CSV saved. Could not save settings: {error}", flush=True)

    def get_observation(self):
        k = self.key()
        if k in ("p", "\x1b", "q"):
            raise Quit if k == "q" else Pause
        if k == "r" and self.file is None:
            self.start()
        elif k == "s" and self.file is not None:
            self.save()
            print("[LIVE] Still following. R new take | P pause | Q disconnect", flush=True)
        self.obs = self.robot.get_observation()
        self.read_at = self.clock()
        return self.obs

    def send_action(self, action):
        if not all(math.isfinite(action[k]) and math.isfinite(self.obs[k]) for k in KEYS):
            raise ValueError("Non-finite joint reading. Stopping.")
        requested = [action[k] for k in KEYS] if self.metadata and self.file is not None else []
        goals = self.direct.prepare(action, self.obs) if self.direct else action
        sent = self.robot.send_action(goals)
        if self.file is not None:
            now = self.clock()
            self.writer.writerow([self.count, self.read_at-self.start_time, now-self.start_time] +
                                 [d[k] for d in (self.obs, sent) for k in KEYS] + requested)
            self.count += 1
            if now-self.last_status >= .5:
                self.file.flush()
                self.last_status = now
                status = f" | {self.video.status()}" if self.video else ""
                print(f"[REC] {now-self.start_time:5.1f}s | {self.count} samples{status} | S save | P save + pause", flush=True)
        return sent


def read_key():
    import msvcrt
    result = ""
    while msvcrt.kbhit():
        k = msvcrt.getwch().lower()
        if k in ("\x00", "\xe0"):
            msvcrt.getwch()
        elif k in ("p", "q", "\x1b"):
            return k
        elif k in ("r", "s") and not result:
            result = k
    return result


def run_loop(leader, capture, duration=None, *, fps=60):
    from lerobot.scripts.lerobot_teleoperate import teleop_loop, make_default_processors
    teleop, action, observation = make_default_processors()
    if capture.direct:
        capture.direct.previous = None
    try:
        teleop_loop(teleop=leader, robot=capture, fps=fps, duration=duration,
                    teleop_action_processor=teleop, robot_action_processor=action,
                    robot_observation_processor=observation)
    finally:
        capture.save()


def recording_settings(v1):
    # Normal CLI defaults for both launchers. V1 also checks start and joint ranges.
    return 60, None


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--hardware", action="store_true")
    args.add_argument("--v1", action="store_true", help="60 Hz direct follow with synchronized video")
    options = args.parse_args()
    fps, limit = recording_settings(options.v1)
    if not options.hardware:
        print("Offline. Use --hardware to start the live recorder.")
        return
    print("STAR  /  Native LeRobot teleoperation  /  COM5 -> COM6")
    if options.v1:
        print("[V1 DIRECT] 60 Hz | no 1-degree relative cap | USB2.0_CAM1 640x480 YUY2")
        print("T follows immediately. Faster response. Match poses and grippers first.")
        print("First check small, slow movements with the path clear, before R.")
        print("Close Windows Camera. CONNECT checks the camera first, then connects the arms.")
        print("R starts joints + video. No audio or moving preview. Stay away from joint limits.")
        print("Saved arm ranges and jump checks cannot prevent collisions.")
    else:
        print("[Original] 60 Hz | no relative target limit. For V1 use Record-Star-V1.cmd.")
    print("Close other controllers. Rest both arms in matching poses. Clear the arm path.")
    print("Connection cycles torque. Keep the physical power cutoff accessible.")
    if input("Type CONNECT then Enter to connect: ").strip() != "CONNECT":
        return
    from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
    from lerobot.teleoperators.so_leader import SO101Leader, SO101LeaderConfig
    from lerobot.scripts import lerobot_teleoperate  # load dependencies before ports
    leader = SO101Leader(SO101LeaderConfig(port="COM5", id="my_leader_arm"))
    follower = SO101Follower(SO101FollowerConfig(port="COM6", id="my_follower_arm",
                                                 max_relative_target=limit))
    metadata = None
    if options.v1:
        metadata = dict(version="V1", kind="guided demonstration", fps_requested=fps,
                        follow_mode="direct_with_follower_bounds", start_gap_deg=8,
                        leader_step_guard_deg=12, tracking_gap_deg=15, start_grip_gap=10,
                        max_relative_target=limit, calibration={
                            device.id: {n: asdict(c) for n, c in device.calibration.items()}
                            for device in (leader, follower)})
    video = None
    if options.v1:
        from wrist_video import WristVideo
        video = WristVideo()
    capture = Capture(follower, ROOT/"recordings", read_key, metadata=metadata, video=video,
                      direct=DirectFollow(follower.calibration) if options.v1 else None)
    try:
        if video:
            try:
                video.open(capture.folder)
            except Exception as exc:
                print(f"[CAMERA CHECK FAILED] {exc}\nNo robot ports opened. Close Camera and retry.")
                return
        for device in (leader, follower):
            device.connect(calibrate=False)
            if not device.is_calibrated:
                raise RuntimeError("Motor and saved calibration do not match. Check device IDs.")
        while True:
            print("\n[PAUSED] No new commands. Last targets can stay active.")
            print("Match both poses first. T immediately follows the leader using stock LeRobot.")
            print("R record | S save, keep following | P save and pause | Q disconnect at rest")
            if options.v1:
                print("[V1] R at home > wait 2 s > grasp > lift > release off edge > home > wait 2 s > P")
            choice = input("T then Enter to follow, Q then Enter to quit: ").strip().lower()
            if choice == "q":
                break
            if choice != "t":
                continue
            if video and not video.healthy():
                print("[CAMERA] No current frames. Stay paused. Q at rest to disconnect.")
                continue
            print("[LIVE] Tap R to begin a take. S saves. P pauses. No Enter while live.")
            try:
                run_loop(leader, capture, fps=fps)
            except Pause as reason:
                if str(reason):
                    print(f"\n[PAUSED] {reason} No new target sent. Last targets may stay active.")
                continue
            except Quit:
                break
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        try:
            if follower.is_connected:
                follower.disconnect()
        finally:
            try:
                if leader.is_connected:
                    leader.disconnect()
            finally:
                if video:
                    video.close()


if __name__ == "__main__":
    main()
