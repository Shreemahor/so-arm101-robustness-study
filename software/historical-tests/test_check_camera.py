"""Offline camera checks with generated frames, temporary files and fake devices."""
import csv
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

import check_camera as app
from camera_quality import Screen, scan_file, thumbnail


def frame(i, glitch=False):
    image = np.full((180, 320, 3), 96 + i % 4, np.uint8)
    if glitch:
        image[90:, :160] = (225, 40, 140)
    return image


class CameraTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_static_and_slow_changes(self):
        s = Screen()
        for i in range(60):
            s.push(thumbnail(frame(i) + i), i/30)
        self.assertFalse(s.events)

    def test_displaced_region_one_or_two_frames(self):
        for width in (1, 2):
            s = Screen()
            for i in range(10):
                s.push(thumbnail(frame(i, 3 <= i < 3+width)), i/30)
            self.assertEqual([e[:3] for e in s.events], [(3, .1, width)])

    def test_freeze_and_darkness(self):
        s = Screen()
        for i in range(12):
            s.push(np.zeros((90, 160, 3), np.uint8), i/30)
        self.assertEqual(s.longest_repeat, 11)
        self.assertEqual(s.dark, 12)

    def test_written_video_and_flags(self):
        cap = Mock()
        ticks = [0]
        def read():
            i = ticks[0]
            ticks[0] += 1
            time.sleep(.003)
            return True, frame(i, i == 6)
        cap.read.side_effect = read
        raw, stamps = app.sample(cap, self.folder, (320, 180), 30, 1,
                                 key=lambda: None, clock=lambda: ticks[0]/30)
        data = scan_file(self.folder/"clip.mp4", self.folder, (320, 180), stamps)
        self.assertEqual(raw["frames"], 30)
        self.assertEqual(raw["measured_fps"], 30)
        self.assertEqual(raw["queue_drops"], 0)
        self.assertEqual(raw["events"], 1)
        self.assertEqual(data["frames"], 30)
        self.assertEqual(data["events"], 1)
        for prefix in ("incoming", "saved"):
            self.assertTrue((self.folder/(prefix+"-examples.jpg")).exists())
            with (self.folder/(prefix+"-flags.csv")).open() as f:
                self.assertEqual(next(csv.DictReader(f))["first_frame_zero_based"], "6")

    def test_changed_list_cannot_open_another_camera(self):
        with patch.object(app, "names", return_value=["other"]), patch.object(app.cv2, "VideoCapture") as op:
            with self.assertRaisesRegex(RuntimeError, "changed"):
                app.camera(0, "USB2.0_CAM1")
            op.assert_not_called()

    def test_no_automatic_choice_for_unknown_name(self):
        with patch.object(app, "names", return_value=["Laptop camera"]), patch("builtins.input", return_value=""), \
             patch.object(app,"camera") as op:
            with self.assertRaises(ValueError):
                app.choose()
            op.assert_not_called()

    def test_refusing_still_releases_camera(self):
        with patch.object(app, "names", return_value=["USB2.0_CAM1"]), patch("builtins.input", return_value=""), \
             patch.object(app, "camera") as op, patch.object(app, "warmup"), \
             patch.object(app, "preview", return_value=False):
            with self.assertRaises(app.Cancelled):
                app.choose()
            op.return_value.release.assert_called_once()

    def test_interrupted_capture_is_not_a_candidate(self):
        folder = self.folder/"check"
        with patch.object(app, "camera") as op, patch.object(app, "configure", side_effect=app.Cancelled):
            with self.assertRaises(app.Cancelled):
                app.run_mode(folder, 0, "fake", app.MODES["1"], 15)
            op.return_value.release.assert_called_once()
        self.assertEqual(json.loads((folder/"result.json").read_text())["status"], "CANCELLED")

    def test_actual_size_from_frame_not_request(self):
        cap = Mock()
        cap.get.return_value = 0
        with patch.object(app, "warmup", return_value=frame(0)):
            result = app.configure(cap, app.MODES["2"])
        self.assertEqual((result["width"], result["height"]), (320, 180))
        self.assertEqual(result["format"], "unknown")

    def test_review_and_summary(self):
        base = dict(frames=450, events=0, near_black=0, longest_exact_repeat=0)
        data = dict(requested=app.MODES["1"], actual=dict(width=1280, height=720, format="MJPG"),
                    incoming=dict(base, measured_fps=30, read_errors=0, queue_drops=0, long_gaps=0),
                    saved=dict(base, container_frames=450), status="CANDIDATE")
        self.assertEqual(app.review(data), [])
        self.assertEqual(app.report(self.folder, {"1":data}), ["1"])
        data["actual"]["width"] = 640
        data["incoming"]["measured_fps"] = 15
        data["incoming"]["queue_drops"] = 1
        data["saved"]["frames"] = 449
        data["saved"]["events"] = 1
        self.assertEqual(len(app.review(data)), 5)
