"""Use a fake leader and follower only. No serial connections or actual keyboard."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from record_star import Capture, DirectFollow, KEYS, Pause, run_loop, recording_settings, main


class RecorderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.command = dict.fromkeys(KEYS, 0.)
        self.command["elbow_flex.pos"] = 59.
        self.feedback = dict(self.command)
        self.feedback["elbow_flex.pos"] = 63.1
        self.follower = Mock()
        self.follower.name = "so_follower"
        self.follower.action_features = dict.fromkeys(KEYS, float)
        self.follower.get_observation.return_value = self.feedback
        self.follower.send_action.side_effect = lambda action: action

    def test_v1_entrypoint_offline(self):
        from lerobot.motors.motors_bus import SerialMotorsBus
        from lerobot.robots.so_follower import SO101Follower
        from lerobot.teleoperators.so_leader import SO101Leader
        with (patch.object(SerialMotorsBus, "_open_bus", side_effect=AssertionError),
              patch("wrist_video.WristVideo"),
              patch.object(SO101Leader, "connect"), patch.object(SO101Follower, "connect"),
              patch.object(SO101Leader, "is_calibrated", True),
              patch.object(SO101Follower, "is_calibrated", True),
              patch("builtins.input", side_effect=["CONNECT", "t", "q"]),
              patch("record_star.run_loop", side_effect=Pause) as loop,
              patch("sys.argv", ["record_star.py", "--v1", "--hardware"])):
            main()
            c = loop.call_args.args[1]
            self.assertEqual(loop.call_args.kwargs["fps"], 60)
            self.assertIsNone(c.robot.config.max_relative_target)
            self.assertIsInstance(c.direct, DirectFollow)
            self.assertIn("my_follower_arm", json.loads(json.dumps(c.metadata))["calibration"])

    def test_v1_recording(self):
        self.assertEqual(recording_settings(False), (60, None))
        fps, limit = recording_settings(True)
        self.assertEqual((fps, limit), (60, None))
        keys = iter(["r", "", "p"])
        capture = Capture(self.follower, self.folder, lambda: next(keys),
                          metadata=dict(fps_requested=fps, max_relative_target=limit))
        self.follower.send_action.side_effect = lambda action: dict(action, **{"elbow_flex.pos": 62.1})
        leader = Mock()
        leader.get_action.return_value = self.command
        with self.assertRaises(Pause):
            run_loop(leader, capture, duration=3, fps=fps)
        take = next(self.folder.glob("star-v1-*.csv"))
        saved = json.loads(take.with_suffix(".json").read_text())
        self.assertEqual(saved["samples"], 2)
        self.assertEqual(saved["csv"], take.name)
        with take.open() as f:
            row = next(csv.DictReader(f))
            self.assertEqual(float(row["target_elbow_flex"]), 62.1)
            self.assertEqual(float(row["requested_elbow_flex"]), 59.)

    def guard(self):
        return DirectFollow({k[:-4]: Mock(range_min=895, range_max=3095) for k in KEYS})

    def test_direct_request_does_not_stick_at_one_degree(self):
        guard = self.guard()
        measured = dict(self.feedback, **{"elbow_flex.pos":95.0})
        for value in (95.,94.,93.,92.,91.,90.):
            request = dict(measured, **{"elbow_flex.pos":value})
            self.assertEqual(guard.prepare(request,measured), request)

    def test_direct_rejects_bad_start_and_jump_before_sending(self):
        capture = Capture(self.follower,self.folder,lambda:"",direct=self.guard())
        capture.get_observation()
        with self.assertRaises(Pause):
            capture.send_action(dict(self.command, **{"elbow_flex.pos":35.}))
        self.follower.send_action.assert_not_called()
        capture.send_action(self.command)
        with self.assertRaises(Pause):
            capture.send_action(dict(self.command, **{"wrist_flex.pos":13.}))
        self.follower.send_action.assert_called_once_with(self.command)

    def test_direct_rejects_lag_and_limits_endpoint(self):
        guard = self.guard()
        guard.prepare(self.command,self.feedback)
        guard.prepare(dict(self.command, **{"wrist_flex.pos":10.}), self.feedback)
        with self.assertRaises(Pause):
            guard.prepare(dict(self.command, **{"wrist_flex.pos":17.}), self.feedback)
        guard = self.guard()
        q = dict(self.command, **{"elbow_flex.pos":98.})
        out = guard.prepare(q,dict(q, **{"elbow_flex.pos":95.}))
        self.assertAlmostEqual(out["elbow_flex.pos"], 2200*180/4095)
        self.assertEqual(q["elbow_flex.pos"],98.)

    def test_stock_loop(self):
        import importlib.util
        if importlib.util.find_spec("lerobot") is None:
            self.skipTest("Use the LeRobot venv to run the native loop test")
        leader = Mock()
        leader.get_action.return_value = self.command
        keys = iter(["", "r", "", "", "s", "", "r", "", "p"])
        capture = Capture(self.follower,self.folder,lambda: next(keys))
        with self.assertRaises(Pause):
            run_loop(leader, capture, duration=3)
        self.assertEqual(self.follower.send_action.call_count,8)
        self.assertTrue(all(call.args[0] == self.command for call in self.follower.send_action.call_args_list))
        self.assertIsNone(capture.file)
        lengths = []
        for f in self.folder.glob("*.csv"):
            with f.open() as source:
                rows = list(csv.DictReader(source))
            lengths.append(len(rows))
            self.assertEqual(float(rows[0]["actual_elbow_flex"]),63.1)
            self.assertEqual(float(rows[0]["target_elbow_flex"]),59.)
            self.assertEqual(len(rows[0]),15)
            self.assertLess(float(rows[0]["sent_s"]),float(rows[1]["read_s"]))
        self.assertEqual(sorted(lengths),[2,3])

    def test_bad_reading(self):
        self.feedback["elbow_flex.pos"] = float("nan")
        capture = Capture(self.follower,self.folder,lambda:"")
        capture.get_observation()
        with self.assertRaises(ValueError):
            capture.send_action(self.command)
        self.follower.send_action.assert_not_called()
