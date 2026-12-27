"""Wrist video for V1. Acquisition, encoding and verification never run in the arm loop."""
import csv
import json
from pathlib import Path
import queue
import shutil
import tempfile
import threading
import time

import cv2
import numpy as np

from camera_devices import names
from camera_quality import Screen, thumbnail
from check_camera import camera, configure

NAME = "USB2.0_CAM1"
SIZE = (640, 480)
RATE = 30
MODE = (*SIZE, RATE, "YUY2")
CLOCK = time.perf_counter


def open_writer(path):
    writer = cv2.VideoWriter(str(path), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"mp4v"), RATE, SIZE)
    if not writer.isOpened():
        writer.release()
        raise RuntimeError("Cannot open the MP4 encoder")
    return writer


def decode_count(path):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        count = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame.shape[:2] != SIZE[::-1]:
                raise ValueError("Unexpected saved video dimensions")
            count += 1
        return count
    finally:
        cap.release()


def preflight(folder):
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < 1024**3:
        raise RuntimeError("Need at least 1 GB free for recording")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)/"test.mp4"
        writer = open_writer(path)
        try:
            for _ in range(3):
                writer.write(np.zeros((480, 640, 3), np.uint8))
        finally:
            writer.release()
        if decode_count(path) != 3:
            raise RuntimeError("MP4 readback failed")


def save_json(path, data):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


class Timeline:
    """Map host arrivals to the 30 fps timeline. Never compress gaps out of the clip."""
    def __init__(self, write, rows):
        self.write = write
        self.rows = rows
        rows.writerow(["video_frame", "video_s", "source_frame", "arrival_s", "held"])
        self.pending = None
        self.count = self.holds = self.superseded = 0

    def flush_until(self, end):
        if self.pending is None:
            return
        i, at, frame = self.pending
        for slot in range(self.count, end):
            held = slot > self.count
            self.write(frame)
            self.rows.writerow([slot, f"{slot/RATE:.6f}", i, f"{at:.6f}", int(held)])
            self.holds += int(held)
        self.count = max(self.count, end)

    def push(self, i, at, image):
        # Use the first post-R frame for any leading slots. For two arrivals
        # in the same slot keep the more recent one, and report the omission.
        slot = int(at*RATE)
        if self.pending is not None:
            if slot <= self.count:
                self.superseded += 1
            self.flush_until(slot)
        self.pending = i, at, image

    def finish(self, duration):
        if self.pending is None:
            raise RuntimeError("No camera frames arrived during the take")
        self.flush_until(max(self.count+1, round(duration*RATE)))


class Take:
    def __init__(self, path, start, device):
        self.path = Path(path)
        self.start = start
        self.device = device
        self.pending = queue.Queue(maxsize=32)
        self.ended = threading.Event()
        self.done = threading.Event()
        self.received = self.drops = self.errors = 0
        self.error = ""
        self.meta = {}
        self.thread = threading.Thread(target=self._run, name="V1-encode", daemon=True)
        self.thread.start()

    def offer(self, at, frame):
        if at < self.start:
            return
        self.received += 1
        try:
            self.pending.put_nowait((self.received-1, at-self.start, frame))
        except queue.Full:
            self.drops += 1

    def finish(self, stop, metadata):
        self.duration = stop - self.start
        self.meta = metadata
        self.ended.set()

    def _run(self):
        video = self.path.with_suffix(".mp4")
        timing = self.path.with_suffix(".frames.tsv")
        report = dict(self.device, file=video.name, timing=timing.name, output_fps=RATE,
                      clock="host perf_counter, seconds since R, delivery rather than exposure")
        screen = Screen()
        arrivals = []
        try:
            if video.exists() or timing.exists():
                raise FileExistsError("Existing take files would be overwritten")
            with timing.open("x", newline="", encoding="utf-8") as stream:
                writer = open_writer(video)
                try:
                    timeline = Timeline(writer.write, csv.writer(stream, delimiter="\t"))
                    while not self.ended.is_set() or not self.pending.empty():
                        try:
                            i, at, frame = self.pending.get(timeout=.05)
                        except queue.Empty:
                            continue
                        arrivals.append(at)
                        screen.push(thumbnail(frame), at, index=i)
                        timeline.push(i, at, frame)
                    timeline.finish(self.duration)
                finally:
                    writer.release()
            decoded = decode_count(video)
            gaps = np.diff([0, *arrivals, self.duration])
            report.update(decoded_frames=decoded, expected_frames=timeline.count,
                          playback_s=timeline.count/RATE, held_frames=timeline.holds,
                          same_slot_omissions=timeline.superseded,
                          max_gap_ms=round(float(max(gaps))*1000, 2),
                          gaps_over_83ms=int((gaps>2.5/RATE).sum()),
                          visual_flags=screen.events, near_black=screen.dark,
                          longest_exact_repeat=screen.longest_repeat)
            if decoded != timeline.count:
                raise RuntimeError("MP4 frame count did not match the timing file")
        except Exception as exc:
            self.error = str(exc)
            self.ended.wait()
        try:
            notes = []
            if self.error:
                notes.append(self.error)
            if self.errors or self.drops:
                notes.append("read errors or queue drops")
            if screen.events or screen.dark or screen.longest_repeat >= 10:
                notes.append("check image changes or possible freezes")
            if report.get("max_gap_ms", 0) > 200:
                notes.append("camera gap over 200 ms")
            if self.duration < 1 or self.received < self.duration * 15:
                notes.append("short take or low frame rate")
            if abs(report.get("playback_s", 0)-self.duration) > 1/RATE+1e-5:
                notes.append("check video duration")
            status = "FAILED" if self.error else ("REVIEW" if notes else "SAVED")
            report.update(status=status, notes=notes, capture_s=self.duration,
                          source_frames=self.received, read_errors=self.errors, queue_drops=self.drops,
                          source_fps=round(self.received/max(.001,self.duration), 2))
            save_json(self.path.with_suffix(".json"), dict(self.meta, video=report))
            self.result = report
            print(f"\n[VIDEO {status}] {video.name} | {self.received} received | "
                  f"{report.get('held_frames',0)} held | {report.get('gaps_over_83ms',0)} gaps >83 ms"
                  + (" | " + ", ".join(notes) if notes else ""), flush=True)
        except Exception as exc:
            self.error = str(exc)
            print(f"\n[VIDEO ERROR] Could not save final settings: {exc}", flush=True)
        finally:
            self.done.set()


class WristVideo:
    def __init__(self):
        self.active = None
        self.takes = []
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.last = 0.
        self.error = ""
        self.thread = None

    def open(self, folder):
        preflight(folder)
        matches = [(i, n) for i, n in enumerate(names()) if n.strip().casefold()==NAME.casefold()]
        if len(matches) != 1:
            raise RuntimeError("Expected exactly one USB2.0_CAM1. Check USB or run Check-Camera.cmd.")
        self.index, self.name = matches[0]
        self.thread = threading.Thread(target=self._read, name="V1-camera", daemon=True)
        self.thread.start()
        if not self.ready.wait(12) or not self.healthy():
            self.close()
            raise RuntimeError(self.error or "Camera startup timed out")
        print(f"[CAMERA READY] {self.name} | 640x480 YUY2 | {self.device['startup_fps']} fps measured",
              flush=True)

    def _read(self):
        cap = None
        try:
            cap = camera(self.index, self.name)
            actual = configure(cap, MODE, poll_keyboard=False)
            if (actual["width"], actual["height"], actual["format"]) != (640, 480, "YUY2"):
                raise RuntimeError(f"Camera substituted another mode: {actual}")
            self.device = dict(camera=self.name, index=self.index, requested=MODE, actual=actual,
                               backend="DSHOW", codec="mp4v")
            warm = []
            self.last = CLOCK()
            while not self.stop.is_set():
                ok, image = cap.read()
                now = CLOCK()
                if not ok or image is None:
                    with self.lock:
                        if self.active:
                            self.active.errors += 1
                    if now - self.last > 1:
                        raise RuntimeError("Camera stopped supplying frames")
                    time.sleep(.01)
                    continue
                if image.shape != (480, 640, 3):
                    raise RuntimeError("Camera frame size changed")
                self.last = now
                if not self.ready.is_set():
                    warm.append(now)
                    if now - warm[0] >= 2:
                        rate = (len(warm)-1)/(now-warm[0])
                        if rate < 15 or max(np.diff(warm)) > .25:
                            raise RuntimeError("Camera timing unstable at startup. Run Check-Camera.cmd.")
                        self.device["startup_fps"] = round(rate, 2)
                        self.ready.set()
                with self.lock:
                    if self.active:
                        self.active.offer(now, image)
        except Exception as exc:
            self.error = str(exc)
            with self.lock:
                if self.active:
                    self.active.errors += 1
            print(f"\n[CAMERA ERROR] {exc}  Arm controls are independent.", flush=True)
        finally:
            self.ready.set()
            if cap is not None:
                cap.release()

    def healthy(self):
        return self.ready.is_set() and not self.error and not self.stop.is_set() and CLOCK()-self.last < .5

    def start(self, path, start):
        with self.lock:
            if self.active or not self.healthy():
                raise RuntimeError(self.error or "Camera feed unavailable")
            self.active = Take(path, start, self.device)
            self.takes.append(self.active)

    def finish(self, stop, metadata):
        with self.lock:
            take, self.active = self.active, None
            if take:
                take.finish(stop, metadata)
        return take

    def status(self):
        take = self.active
        if not self.healthy() or (take and take.error):
            return "VIDEO ERROR | return to rest and save"
        if take:
            return f"video {take.received} | errors {take.errors + take.drops}"
        return "camera ready"

    def close(self):
        self.stop.set()
        self.finish(CLOCK(), {"interrupted": True})
        if self.thread:
            self.thread.join(3)
            if self.thread.is_alive():
                print("[CAMERA] Driver did not respond to shutdown.")
        for take in self.takes:
            if not take.done.wait(30):
                print("[VIDEO] Verification timed out. Inspect", take.path)
