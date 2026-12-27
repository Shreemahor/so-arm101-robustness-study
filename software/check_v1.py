"""Desktop smoke test. Only the wrist camera is real. No robot objects or serial ports."""
import csv
from datetime import datetime
import json
from pathlib import Path
import sys

from record_star import Capture, KEYS, Pause, ROOT, read_key, run_loop, recording_settings
from wrist_video import WristVideo, RATE


class ClockOnly:
    name = "synthetic_timing_check"
    action_features = dict.fromkeys(KEYS, float)

    def get_observation(self):
        return dict.fromkeys(KEYS, 0.)

    get_action = get_observation

    def send_action(self, action):
        return action


def verify(path):
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    video = meta["video"]
    if video["status"] != "SAVED":
        raise ValueError("Video needs review. " + ", ".join(video["notes"]))
    with path.open() as f:
        samples = list(csv.DictReader(f))
    with (path.parent/video["timing"]).open() as f:
        frames = list(csv.DictReader(f, delimiter="\t"))
    fps = meta.get("fps_requested", 20)
    if len(samples) != meta["samples"] or len(samples) < 14*fps or video["capture_s"] < 15:
        raise ValueError(f"Short or interrupted {fps} Hz timing check.")
    if not frames or len(frames) != video["decoded_frames"]:
        raise ValueError("Timing file and decoded MP4 have different lengths.")
    if abs(len(frames)/RATE - video["capture_s"]) > 1/RATE + .0001:
        raise ValueError("Video duration mismatch.")
    times = [float(row["sent_s"]) for row in samples]
    gaps = [b-a for a,b in zip(times, times[1:])]
    if min(gaps) < 0 or max(gaps) > .2 or abs(times[-1]-video["capture_s"]) > .2:
        raise ValueError("Timing mismatch in simulated control loop.")
    print(f"\n{len(samples)} simulated joint rows | {video['source_frames']} source frames | "
          f"{video['decoded_frames']} decoded MP4 frames")
    print(f"Clock {video['capture_s']:.3f}s | MP4 {video['playback_s']:.3f}s | "
          f"longest frame gap {video['max_gap_ms']} ms")


def run(folder):
    from lerobot.scripts import lerobot_teleoperate  # load before starting the camera
    cam = WristVideo()
    device = ClockOnly()
    count = 0
    fps, _ = recording_settings(True)
    def keys():
        nonlocal count
        count += 1
        if read_key() in ("q", "p", "\x1b"):
            raise KeyboardInterrupt
        return "r" if count == 1 else ("p" if count > fps*16 else "")
    check = Capture(device, folder, keys, metadata={"kind":"camera test, simulated arm data",
                                                   "fps_requested":fps}, video=cam)
    try:
        cam.open(folder)
        print("Checking 16 seconds. Leave camera still. Q cancels. R and S are automatic.")
        try:
            run_loop(device, check, duration=17, fps=fps)
        except Pause:
            pass
    finally:
        cam.close()
    if check.path is None:
        raise RuntimeError("Camera never became ready.")
    verify(check.path)
    return check.path


def main():
    print("CHECK V1   /   CAMERA ONLY   /   No robot connections")
    print("Keep both arms OFF. Close Camera and other camera apps. Leave USB2.0_CAM1 still.")
    print("Records the wrist view locally without audio. The terminal simulates the joint stream.")
    if input("Enter to begin or Q to cancel > ").strip():
        return 2
    folder = ROOT / "diagnostics" / "camera" / datetime.now().strftime("v1-check-%Y%m%d-%H%M%S-%f")
    print("Test folder", folder)
    try:
        path = run(folder)
    except (Exception, KeyboardInterrupt) as exc:
        print("\n[HOLD] Check incomplete or flagged.", str(exc))
        print("Do not start the main take yet. Keep this output for review.")
        return 1
    print("\n[PASS] Camera and timing checks passed. Review the video for flashes and framing.")
    print(path.with_suffix(".mp4"))
    print("If the view is clear, close this check and use Record-Star-V1.cmd.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
