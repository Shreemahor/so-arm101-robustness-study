"""Offline only. No acquisition hardware, camera streams or motor connections."""
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

import record_star as recorder
from wrist_video import Take, Timeline, WristVideo, preflight


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "dummy.csv"

    def test_gaps_are_holds_and_do_not_speed_up_video(self):
        stream = StringIO()
        written = []
        timeline = Timeline(written.append, csv.writer(stream, delimiter="\t"))
        for i, at in enumerate([.01, .053, .201]):
            timeline.push(i, at, i)
        timeline.finish(.3)
        self.assertEqual(written, [0,1,1,1,1,1,2,2,2])
        self.assertEqual(timeline.holds, 6)
        rows = list(csv.DictReader(StringIO(stream.getvalue()), delimiter="\t"))
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[2]["held"], "1")
        self.assertEqual(rows[2]["arrival_s"], "0.053000")

    def test_two_arrivals_in_single_slot_are_reported(self):
        written = []
        timeline = Timeline(written.append, csv.writer(StringIO()))
        timeline.push(0, .01, "first")
        timeline.push(1, .02, "later")
        timeline.finish(.033)
        self.assertEqual(written, ["later"])
        self.assertEqual(timeline.superseded, 1)

    def test_encoder_and_metadata(self):
        preflight(self.folder)
        take = Take(self.path, 12., {"camera":"simulated"})
        for i in range(20):
            take.offer(12+i*.05, np.full((480,640,3), 90+i, np.uint8))
        take.finish(13., {"samples":20, "calibration":{"demo":True}})
        self.assertTrue(take.done.wait(8))
        report = json.loads(self.path.with_suffix(".json").read_text())
        self.assertEqual(report["video"]["status"], "SAVED")
        self.assertEqual(report["calibration"], {"demo":True})
        self.assertEqual(report["video"]["decoded_frames"], 30)
        self.assertEqual(report["video"]["held_frames"], 10)
        self.assertEqual(report["video"]["source_frames"], 20)

    def test_empty_take_preserves_metadata(self):
        take = Take(self.path, 0., {})
        take.finish(.05, {"samples":1})
        self.assertTrue(take.done.wait(5))
        self.assertEqual(take.result["status"], "FAILED")
        self.assertEqual(json.loads(self.path.with_suffix(".json").read_text())["samples"], 1)

    def test_bad_camera_prevents_connection(self):
        from lerobot.motors.motors_bus import SerialMotorsBus
        with (patch("wrist_video.WristVideo.open", side_effect=RuntimeError("camera unavailable")),
              patch.object(SerialMotorsBus, "_open_bus",side_effect=AssertionError) as bus,
              patch("sys.argv", ["record_star.py", "--v1", "--hardware"]),
              patch("builtins.input", return_value="CONNECT")):
            recorder.main()
            bus.assert_not_called()

    def test_camera_must_be_unambiguous(self):
        with patch("wrist_video.names", return_value=["USB2.0_CAM1","USB2.0_CAM1"]), \
                patch("wrist_video.camera") as open_camera:
            with self.assertRaises(RuntimeError):
                WristVideo().open(self.folder)
            open_camera.assert_not_called()

    def test_wrong_camera_format_cannot_pass(self):
        with (patch("wrist_video.names", return_value=["USB2.0_CAM1"]),
              patch("wrist_video.camera") as open_camera,
              patch("wrist_video.configure", return_value=dict(width=640,height=480,format="MJPG"))):
            with self.assertRaisesRegex(RuntimeError, "substituted"):
                WristVideo().open(self.folder)
            open_camera.return_value.release.assert_called_once()

    def test_start_save_pause_and_quit(self):
        keys = iter(["r","s","r","p","r","q"])
        cam = Mock()
        robot = Mock()
        robot.get_observation.return_value = dict.fromkeys(recorder.KEYS, 1.)
        robot.send_action.side_effect = lambda action: action
        capture = recorder.Capture(robot, self.folder, lambda: next(keys), metadata={"V1": True},video=cam)
        for expected in (recorder.Pause, recorder.Quit):
            with self.assertRaises(expected):
                try:
                    while True:
                        capture.send_action(capture.get_observation())
                finally:
                    capture.save()
        self.assertEqual(cam.start.call_count, 3)
        self.assertEqual(cam.finish.call_count, 3)
        self.assertEqual(len(list(self.folder.glob("*.csv"))), 3)
        for a, b in zip(cam.start.call_args_list,cam.finish.call_args_list):
            self.assertEqual(a.args[0].name, b.args[1]["csv"])
            self.assertLessEqual(a.args[1],b.args[0])
            self.assertEqual(b.args[1]["samples"],1)
