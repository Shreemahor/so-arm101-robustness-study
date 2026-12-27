"""Offline samples only. These tests never create a serial port."""
import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch, call

from check_leader import NAMES, check, inspect_sample, monitor, grip_result


LIMITS = (dict(wrist_flex=(2008, 3582), wrist_roll=(0, 4095)),
          dict(wrist_flex=(2045, 3760), wrist_roll=(0, 4095)))
REST = dict(dict.fromkeys(NAMES, 2048), wrist_flex=2795)


class CheckTests(unittest.TestCase):
    def simulate(self, positions, *, grip_only=False):
        bus = Mock()
        samples = iter(positions)
        bus.sync_read.side_effect = lambda *a, **kw: dict(REST, wrist_flex=next(samples, 2795))
        output = StringIO()
        now = [0.]
        def advance(_):
            now[0] += .25
        with patch("builtins.print"):
            monitor(bus, LIMITS, output, lambda: False, lambda: now[0], advance, grip_only=grip_only)
        return list(csv.DictReader(StringIO(output.getvalue())))

    def test_grip_mode_never_prompts_bending(self):
        rows = self.simulate([3620, *range(3580, 2795, -50)], grip_only=True)
        self.assertEqual({r["phase"] for r in rows}, {"SETUP", "REST", "GRIP"})
        timed = [float(r["seconds"]) for r in rows if r["phase"] != "SETUP"]
        self.assertTrue(11 <= timed[-1] - timed[0] <= 12)
        self.assertEqual(sum(r["phase"] == "GRIP" for r in rows), 32)

    def test_grip_summary(self):
        self.assertIn("No gripper change", grip_result([(2047, 1), (2047, 1)]))
        result = grip_result([(2047, -1), (2300, .25), (2080, -1)])
        self.assertIn("253 ticks", result)
        self.assertIn("1.25 deg", result)

    def test_grip_mode_still_stops_for_wrist_jump(self):
        rows = self.simulate([2795] * 28 + [3300], grip_only=True)
        self.assertEqual(rows[-1]["phase"], "GRIP")
        self.assertIn("abrupt", rows[-1]["flag"])

    def test_observed_start_then_gentle_return(self):
        rows = self.simulate([3620, 3620, *range(3580, 2795, -50)])
        self.assertIn("beyond leader", rows[0]["flag"])
        self.assertEqual(rows[0]["wrist_flex_projected_follower_ticks"], "3727")
        self.assertEqual(rows[0]["phase"], "SETUP")
        self.assertEqual({r["phase"] for r in rows}, {"SETUP","REST","GRIP","BEND","HOLD"})
        self.assertGreaterEqual(float(rows[-1]["seconds"]), 37)

    def test_no_start_outside_range(self):
        rows = self.simulate([3620] * 200)
        self.assertEqual({r["phase"] for r in rows}, {"SETUP"})
        self.assertLess(float(rows[-1]["seconds"]), 45)

    def test_stop_for_jump_or_projection_during_setup(self):
        self.assertEqual(len(self.simulate([3620, 3480])), 2)
        self.assertEqual(len(self.simulate([3789])), 1)
        self.assertEqual(len(self.simulate([3620, 3580, 3584])), 3)

    def test_stop_during_timed_test(self):
        rows = self.simulate([2795] * 12 + [2520])
        self.assertEqual(rows[-1]["phase"], "REST")
        self.assertIn("abrupt", rows[-1]["flag"])

    def test_grip_does_not_trigger_wrist_flag(self):
        values, warning = inspect_sample(dict(REST, gripper=2456), REST, *LIMITS)
        self.assertEqual(warning, "")
        self.assertEqual(values["wrist_flex_deg"], 0)
        self.assertEqual(values["gripper_delta"], 408)

    def test_outside_calibration(self):
        values, warning = inspect_sample(dict(REST, wrist_flex=3789), None, *LIMITS)
        self.assertAlmostEqual(values["wrist_flex_deg"], 87.3846)
        self.assertEqual(values["wrist_flex_projected_follower_ticks"], 3896)
        self.assertIn("beyond leader", warning)
        self.assertIn("outside follower", warning)

    def test_roll_boundary(self):
        _, warning = inspect_sample(dict(REST, wrist_roll=1), dict(REST, wrist_roll=4094), *LIMITS)
        self.assertIn("wrist_roll abrupt reading 4094 -> 1", warning)

    def test_extreme_negative(self):
        _, warning = inspect_sample(dict(REST, wrist_flex=-3), REST, *LIMITS)
        self.assertIn("outside single-turn", warning)

    @patch("check_leader.read_limits", return_value=LIMITS)
    def test_stops_before_more_reads_and_saves_jump(self, _):
        bus = Mock(is_calibrated=True)
        bus.sync_read.side_effect = [dict.fromkeys(NAMES, 0), REST, dict(REST, wrist_flex=2500)]
        with TemporaryDirectory() as temp:
            check(Mock(bus=bus), Path(temp), lambda: False)
            with next(Path(temp).glob("*.csv")).open() as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertIn("wrist_flex abrupt", rows[-1]["flag"])
        self.assertEqual(rows[-1]["wrist_flex_delta"], "-295")
        self.assertEqual(bus.method_calls,
                         [call.connect(), call.sync_read("Torque_Enable", normalize=False),
                          call.sync_read("Present_Position", normalize=False),
                          call.sync_read("Present_Position", normalize=False),
                          call.disconnect(disable_torque=False)])

    @patch("check_leader.read_limits", return_value=LIMITS)
    def test_refuses_enabled_torque_or_calibration_mismatch(self, _):
        for torque, calibrated in [(1, True), (0, False)]:
            bus = Mock(is_calibrated=calibrated)
            bus.sync_read.return_value = dict.fromkeys(NAMES, torque)
            with self.assertRaises(RuntimeError):
                check(Mock(bus=bus), None, lambda: False)
            bus.sync_read.assert_called_once_with("Torque_Enable", normalize=False)
            bus.disconnect.assert_called_once_with(disable_torque=False)
