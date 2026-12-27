"""Check-Camera | isolated Windows camera tests. No LeRobot imports or serial ports."""
import argparse
import csv
from datetime import datetime
import json
import math
import os
from pathlib import Path
import queue
import shutil
import sys
import threading
import time

import cv2
import numpy as np

from camera_devices import names
from camera_quality import Screen, scan_file, thumbnail

ROOT = Path(__file__).resolve().parent / "diagnostics" / "camera"
MODES = {
    "1": (1280, 720, 30, "MJPG"),
    "2": (1920, 1080, 30, "MJPG"),
    "3": (640, 480, 30, "YUY2"),
}
COLORS = {"READY": 92, "DONE": 92, "TEST": 96, "CHECK": 93, "STOP": 91}
COLOR = False


class Cancelled(Exception):
    pass


def say(tag, message):
    label = f"[{tag}]"
    if COLOR:
        label = f"\033[{COLORS.get(tag, 96)}m{label}\033[0m"
    print(label, message, flush=True)


def session():
    folder = ROOT / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def json_save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def check_key():
    import msvcrt
    while msvcrt.kbhit():
        if msvcrt.getwch().lower() in ("q", "\x1b"):
            raise Cancelled


def progress(count, total):
    print(f"\r  Checking saved video   {count}/{total or '?'} frames   ", end="", flush=True)


def preview(image, name):
    # The installed OpenCV build has no HighGUI. This is a single unsaved still.
    import tkinter as tk
    from PIL import Image, ImageTk
    root = tk.Tk()
    try:
        root.title("Check-Camera   |   Confirm the wrist view")
        root.configure(bg="#102336")
        tk.Label(root, text=name + "    /    Still image", font=("Segoe UI", 13, "bold"),
                 fg="#68e3cd", bg="#102336", pady=12).pack()
        picture = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        picture.thumbnail((720, 405))
        pix = ImageTk.PhotoImage(picture, master=root)
        tk.Label(root, image=pix, bd=0).pack(padx=16)
        result = []
        def yes():
            result.append(True)
            root.quit()
        buttons = tk.Frame(root, bg="#102336")
        buttons.pack(padx=10, pady=15)
        tk.Button(buttons, text="Cancel", width=12, command=root.quit).pack(side="left", padx=8)
        tk.Button(buttons, text="Yes, this is the wrist camera", bg="#68e3cd", fg="#102336",
                  font=("Segoe UI", 11, "bold"), command=yes).pack(side="left", padx=8)
        root.protocol("WM_DELETE_WINDOW", root.quit)
        root.bind("<Escape>", lambda event: root.quit())
        root.lift()
        root.mainloop()
        return bool(result)
    finally:
        root.destroy()


def camera(index, name):
    devices = names()
    if not (0 <= index < len(devices)) or devices[index] != name:
        raise RuntimeError("Camera list changed. Relaunch and identify the wrist camera again.")
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError("Cannot open camera. Close Windows Camera and other webcam apps, then retry.")
    return cap


def warmup(cap, seconds=1.5, *, poll_keyboard=True):
    start = time.perf_counter()
    while time.perf_counter() - start < seconds + 4:
        if poll_keyboard:
            check_key()
        ok, frame = cap.read()
        if ok and frame is not None and time.perf_counter() - start >= seconds:
            return frame
        if not ok:
            time.sleep(.04)
    raise RuntimeError("Camera did not supply a frame. Check USB and Windows camera permissions.")


def choose():
    devices = names()
    if not devices:
        raise RuntimeError("No DirectShow cameras found. Check USB, then reopen this tool.")
    for index, name in enumerate(devices):
        print(f"    {index}    {name}")
    match = [i for i, name in enumerate(devices) if name.strip().casefold() == "usb2.0_cam1"]
    default = match[0] if len(match) == 1 else None
    suffix = f"  [Enter = {default}]" if default is not None else ""
    choice = input("Camera number to preview, or Q to cancel" + suffix + " > ").strip()
    if choice.lower() == "q":
        raise Cancelled
    if not choice and default is not None:
        index = default
    elif choice.isdecimal() and int(choice) < len(devices):
        index = int(choice)
    else:
        raise ValueError("No valid camera chosen. No stream opened.")
    name = devices[index]
    say("TEST", "Opening one still for confirmation. No files saved yet.")
    cap = camera(index, name)
    try:
        image = warmup(cap)
    finally:
        cap.release()
    if not preview(image, name):
        raise Cancelled
    return index, name


def mode_label(mode):
    w, h, fps, fmt = mode
    return f"{w}x{h}  {fps} fps  {fmt}"


def configure(cap, mode, *, poll_keyboard=True):
    w, h, fps, fmt = mode
    settings = [
        ("width", cv2.CAP_PROP_FRAME_WIDTH, w),
        ("height", cv2.CAP_PROP_FRAME_HEIGHT, h),
        ("fps", cv2.CAP_PROP_FPS, fps),
        ("format", cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fmt)),
    ]
    accepted = {k: bool(cap.set(prop, value)) for k, prop, value in settings}
    frame = warmup(cap) if poll_keyboard else warmup(cap, poll_keyboard=False)
    h_actual, w_actual = frame.shape[:2]
    code = cap.get(cv2.CAP_PROP_FOURCC)
    raw = int(code) if math.isfinite(code) and 0 < code < 2**32 else 0
    codec = raw.to_bytes(4, "little").decode("ascii", errors="replace").strip("\0 ")
    reported = cap.get(cv2.CAP_PROP_FPS)
    return dict(width=w_actual, height=h_actual, format=codec or "unknown",
                reported_fps=reported if math.isfinite(reported) else 0, accepted=accepted)


class Encoder:
    """Bounded queue keeps a slow disk from blocking reads or growing RAM forever."""
    def __init__(self, folder, size, fps):
        self.writer = cv2.VideoWriter(str(folder / "clip.mp4"), cv2.CAP_FFMPEG,
                                      cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        if not self.writer.isOpened():
            self.writer.release()
            raise RuntimeError("MP4 encoder failed to open. Check free space and folder access.")
        self.errors = []
        self.pending = queue.Queue(maxsize=12)
        self.thread = threading.Thread(target=self.write, daemon=True)
        self.thread.start()

    def write(self):
        try:
            while True:
                frame = self.pending.get()
                if frame is None:
                    return
                self.writer.write(frame)
        except Exception as exc:
            self.errors.append(str(exc))
        finally:
            self.writer.release()

    def submit(self, frame):
        if self.errors:
            raise RuntimeError(self.errors[0])
        try:
            self.pending.put_nowait(frame)
            return True
        except queue.Full:
            return False

    def close(self):
        while self.thread.is_alive():
            try:
                self.pending.put(None, timeout=.2)
                break
            except queue.Full:
                continue
        self.thread.join()
        if self.errors:
            raise RuntimeError(self.errors[0])


def sample(cap, folder, size, fps, duration, key=check_key, clock=time.perf_counter):
    screen = Screen()
    writer = Encoder(folder, size, fps)
    times, video_times = [], []
    failures = 0
    start = next_status = last_good = clock()
    try:
        with (folder / "frames.csv").open("x", newline="", encoding="utf-8") as log:
            rows = csv.writer(log)
            rows.writerow(["read_id", "arrival_s", "read_ok", "source_frame", "saved_frame"])
            while clock() - start < duration:
                key()
                ok, image = cap.read()
                now = clock()
                at = round(now - start, 6)
                if not ok or image is None:
                    rows.writerow([len(times)+failures, at, 0, "", ""])
                    failures += 1
                    if now - last_good > 2:
                        raise RuntimeError("No frames for over 2 seconds. Check the USB connection.")
                    time.sleep(.01)
                    continue
                if image.shape != (size[1], size[0], 3):
                    raise RuntimeError("The stream changed dimensions or pixel layout during capture.")
                last_good = now
                screen.push(thumbnail(image), at)
                encoded = writer.submit(image)
                rows.writerow([len(times)+failures, at, 1, len(times), len(video_times) if encoded else ""])
                times.append(at)
                if encoded:
                    video_times.append(at)
                if now >= next_status:
                    print(f"\r  {at:5.1f}/{duration}s   frames {len(times)}   flags {len(screen.events)}"
                          f"   read errors {failures}   Q stops    ", end="", flush=True)
                    log.flush()
                    next_status = now + .5
    finally:
        writer.close()
        print()
    if len(times) < 2:
        raise RuntimeError("Too few frames to compare.")
    gaps = np.diff(times)
    result = screen.save(folder, "incoming")
    result.update(measured_fps=round((len(times)-1)/(times[-1]-times[0]), 2),
                  read_errors=failures, queue_drops=len(times)-len(video_times),
                  max_gap_ms=round(float(max(gaps))*1000, 2),
                  long_gaps=int((gaps > 2.5 / fps).sum()), elapsed_s=times[-1])
    return result, video_times



def review(result):
    raw, saved = result["incoming"], result["saved"]
    actual = result["actual"]
    w, h, fps, codec = result["requested"]
    warnings = []
    if (w, h) != (actual["width"], actual["height"]):
        warnings.append("resolution changed")
    if actual["format"] != codec:
        warnings.append("format changed or unknown")
    if abs(raw["measured_fps"] - fps) > .10*fps:
        warnings.append("rate off target")
    if raw["long_gaps"] or raw["read_errors"] or raw["queue_drops"]:
        warnings.append("gaps or lost frames")
    if saved["frames"] != raw["frames"] or saved["frames"] != saved["container_frames"]:
        warnings.append("frame counts differ")
    if raw["events"] or saved["events"]:
        warnings.append("brief image changes")
    if raw["near_black"] or saved["near_black"]:
        warnings.append("near-black frames")
    if max(raw["longest_exact_repeat"], saved["longest_exact_repeat"]) >= 10:
        warnings.append("possible freeze")
    return warnings


def run_mode(folder, index, name, mode, seconds):
    folder.mkdir()
    result = dict(camera=name, index=index, requested=mode, seconds=seconds,
                  backend="DSHOW", output="mp4v", opencv=cv2.__version__)
    try:
        if shutil.disk_usage(folder).free < 1024**3:
            raise RuntimeError("Less than 1 GB free. Make room before recording.")
        cap = camera(index, name)
        try:
            actual = result["actual"] = configure(cap, mode)
            size = actual["width"], actual["height"]
            say("TEST", f"Received {size[0]}x{size[1]} | camera reports {actual['format']} "
                f"{actual['reported_fps']:.1f} fps | hold still")
            result["incoming"], times = sample(cap, folder, size, mode[2], seconds)
        finally:
            cap.release()
        say("TEST", "Camera released. Decoding the saved MP4 for comparison...")
        result["saved"] = scan_file(folder/"clip.mp4", folder, size, times, check_key, progress)
        print()
        result["warnings"] = review(result)
        result["status"] = "REVIEW" if result["warnings"] else "CANDIDATE"
    except (Cancelled, KeyboardInterrupt):
        result["status"] = "CANCELLED"
        raise
    except Exception as exc:
        result.update(status="FAILED", error=str(exc))
    finally:
        json_save(folder / "result.json", result)
    return result


def report(folder, results):
    fields = ["test", "status", "requested", "received", "measured_fps", "incoming_flags",
              "saved_flags", "read_errors", "long_gaps", "encoder_drops", "saved_frames", "notes"]
    candidates = []
    with (folder / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        rows = csv.writer(f)
        rows.writerow(fields)
        for key, data in results.items():
            a = data.get("actual", {})
            r, s = data.get("incoming", {}), data.get("saved", {})
            notes = data.get("error") or ", ".join(data.get("warnings", []))
            actual = f"{a['width']}x{a['height']} {a['format']}" if a else "-"
            rows.writerow([key, data["status"], mode_label(data["requested"]), actual,
                           r.get("measured_fps"), r.get("events"), s.get("events"),
                           r.get("read_errors"), r.get("long_gaps"), r.get("queue_drops"),
                           s.get("frames"), notes])
            if data["status"] == "CANDIDATE":
                candidates.append(key)
    return candidates


def main():
    global COLOR
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--list", action="store_true", help="list camera names without streaming")
    actions.add_argument("--analyze", type=Path, help="screen a local clip without accessing a camera")
    actions.add_argument("--interactive", action="store_true", help="start the guided camera check")
    args = parser.parse_args()
    if not (args.interactive or args.list or args.analyze):
        parser.print_help()
        return
    if args.list:
        for i, name in enumerate(names()):
            print(i, name)
        return
    if args.analyze:
        folder = session()
        print("Local file only. Saving analysis to", folder)
        data = scan_file(args.analyze, folder, progress=progress)
        print()
        json_save(folder/"result.json", dict(file=args.analyze.name, saved=data))
        say("DONE", f"{data['frames']} frames | {data['events']} suspicious changes. Review the examples.")
        return
    if sys.stdout.isatty() and os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.GetStdHandle.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.GetStdHandle(-11))
        mode = ctypes.c_uint()
        if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            COLOR = bool(kernel.SetConsoleMode(handle, mode.value | 4))
    print("\n  SO-ARM101    /    WRIST CAMERA CHECK    /    No robot control\n")
    say("READY", "Keep both arms off. Connect the webcam only. Close Windows Camera.")
    print("Leave the wrist still with the star and table visible. Keep lighting constant.")
    print("Tests save video locally without audio. No preview runs during recording.\n")
    index, name = choose()
    print("\n  A    Compare all three modes, 15 seconds each (recommended)")
    for k, mode in MODES.items():
        print(f"  {k}    {mode_label(mode)}    60-second confirmation")
    choice = input("\nEnter for A, 1/2/3 for a longer test, or Q to cancel > ").strip().upper() or "A"
    if choice == "Q":
        raise Cancelled
    if choice not in ("A", *MODES):
        raise ValueError("Invalid selection. No recording started.")
    plan = list(MODES) if choice == "A" else [choice]
    seconds = 15 if choice == "A" else 60
    folder = session()
    print("\nSaving under", folder)
    print("Q stops testing in the terminal. Leave the camera connected until it closes.")
    results = {}
    candidates = []
    for key in plan:
        check_key()
        print()
        say("TEST", f"Mode {key} | request {mode_label(MODES[key])} for {seconds}s")
        row = results[key] = run_mode(folder/("mode-"+key), index, name, MODES[key], seconds)
        candidates = report(folder, results)
        if row["status"] == "FAILED":
            say("CHECK", row["error"])
            if "Camera list changed" in row["error"]:
                break
            continue
        incoming, saved = row["incoming"], row["saved"]
        say("CHECK" if row["warnings"] else "READY",
            f"{row['status']} | {incoming['measured_fps']} fps | "
            f"flags before encoding {incoming['events']} | in MP4 {saved['events']}")
        if row["warnings"]:
            print("  Review:", ", ".join(row["warnings"]))
    print()
    say("DONE", "Results saved in " + str(folder))
    if candidates:
        print("No automatic flags for mode(s)", ", ".join(candidates))
        if choice == "A":
            print("Review the video, then rerun this tool and select", candidates[0],
                  "for a longer check.")
        else:
            print("Watch clip.mp4 for flashes before choosing this mode.")
    else:
        print("No confirmed candidate. Review summary.csv and any examples before proceeding.")
    print("Flags are screening clues. This tool does not change the recorder.")


if __name__ == "__main__":
    try:
        main()
    except (Cancelled, KeyboardInterrupt, EOFError):
        say("STOP", "Cancelled. Any partial clips are for inspection only.")
        sys.exit(2)
    except Exception as exc:
        say("STOP", str(exc))
        sys.exit(1)
