"""Screen a stationary camera feed for brief frame corruption. No hardware access."""
import csv
from pathlib import Path
import cv2
import numpy as np


def thumbnail(frame):
    # Preserve colour shifts. Nearest-neighbour avoids processing every HD pixel.
    return cv2.resize(frame, (160, 90), interpolation=cv2.INTER_NEAREST)


def change(a, b):
    # 16 by 9 local patches, mean absolute difference per channel in 8-bit levels.
    delta = cv2.absdiff(a, b)
    return delta.reshape(9, 10, 16, 10, 3).mean(axis=(1, 3, 4))


class Screen:
    """Report candidate events, never repair or discard evidence."""
    def __init__(self):
        self.recent = []
        self.events = []
        self.examples = []
        self.count = self.repeats = self.longest_repeat = self.dark = 0

    def push(self, image, seconds, index=None):
        i = self.count if index is None else index
        self.count += 1
        item = (i, seconds, image)
        self.recent.append(item)
        if len(self.recent) > 4:
            self.recent.pop(0)
        if image.mean() < 10:
            self.dark += 1
        if len(self.recent) < 2:
            return
        prev = self.recent[-2][2]
        self.repeats = self.repeats + 1 if np.array_equal(prev, image) else 0
        self.longest_repeat = max(self.repeats, self.longest_repeat)
        if len(self.recent) < 3:
            return
        # A corrupted patch departs from, then returns to, a similar scene.
        # Check both one-frame and two-frame disturbances. The neighbours
        # must agree in the affected region to reject most ordinary motion.
        middle = self.recent[-2]
        for width in (1, 2):
            if len(self.recent) < width + 2:
                break
            before = self.recent[-width-2]
            first = self.recent[-width-1]
            left = change(before[2], first[2])
            right = change(middle[2], image)
            baseline = change(before[2], image)
            affected = (np.minimum(left, right) > 25) & (baseline < 12)
            patches = int(affected.sum())
            if patches < 4:
                continue
            if self.events and first[0] <= self.events[-1][0] + self.events[-1][2] - 1:
                break
            self.events.append((first[0], round(first[1], 5), width, patches))
            if len(self.examples) < 6:
                self.examples.append((first[0], before[2], first[2], image))
            break

    def save(self, folder, prefix):
        with (folder / (prefix + "-flags.csv")).open("x", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["first_frame_zero_based", "seconds", "duration_frames", "affected_patches_of_144"])
            w.writerows(self.events)
        if self.examples:
            rows = []
            for index, *frames in self.examples:
                strip = cv2.resize(np.hstack(frames), (960, 180), interpolation=cv2.INTER_LINEAR)
                banner = np.full((32, 960, 3), (44, 32, 21), dtype=np.uint8)
                for ix, label in enumerate(("Before", f"Flagged frame {index}", "After")):
                    cv2.putText(banner, label, (ix*320+10, 23), cv2.FONT_HERSHEY_SIMPLEX,
                                .57, (240, 240, 240), 1, cv2.LINE_AA)
                rows.extend((banner, strip))
            path = folder / (prefix + "-examples.jpg")
            path.write_bytes(cv2.imencode(".jpg", np.vstack(rows))[1].tobytes())
        return dict(frames=self.count, events=len(self.events), near_black=self.dark,
                    longest_exact_repeat=self.longest_repeat)


def scan_file(path, folder, expected=None, source_times=None, key=None, progress=None):
    """Decode a local video to EOF. This entry point never accepts a camera index."""
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Select an existing local video file")
    reader = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    screen = Screen()
    try:
        if not reader.isOpened():
            raise ValueError("Could not decode " + path.name)
        fps = reader.get(cv2.CAP_PROP_FPS)
        total = int(reader.get(cv2.CAP_PROP_FRAME_COUNT))
        while True:
            if key and screen.count % 10 == 0:
                key()
            ok, frame = reader.read()
            if not ok:
                break
            if expected is not None and frame.shape[1::-1] != expected:
                raise ValueError("Saved frame dimensions changed")
            i = screen.count
            if source_times and i < len(source_times):
                at = source_times[i]
            else:
                at = reader.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if not at and fps > 0:
                    at = i / fps
            screen.push(thumbnail(frame), at)
            if progress and screen.count % 60 == 0:
                progress(screen.count, total)
    finally:
        reader.release()
    if not screen.count:
        raise ValueError("No decodable frames")
    result = screen.save(folder, "saved")
    result.update(container_frames=total, container_fps=fps)
    return result
