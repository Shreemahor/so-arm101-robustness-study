"""No serial devices, no LeRobot imports."""
import json
import tempfile
import unittest
from pathlib import Path
from controller import Console, Sim, Guard, validate


class Trials(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r = Sim()
        self.c = Console(self.r, Path(tmp.name), 0)

    def keys(self, keys):
        for k in keys:
            self.c.tick("" if k == "." else k, self.c.prev + .034)

    def test_teach(self):
        self.keys("trd...a...s")
        self.assertEqual(self.r.p[0], 0)
        self.keys("va ")
        self.assertEqual(self.c.mode, "play")
        self.keys("."*20)
        self.assertEqual(self.c.mode, "idle")
        self.assertEqual(self.r.p[0], 0)
        self.assertTrue(any(p[0] for _, p in self.c.rows))

    def test_jog(self):
        self.keys("j+d..")
        self.assertEqual(self.r.p[0], 1)
        self.keys("pddd")
        self.assertEqual(self.r.p[0], 1)

    def test_points(self):
        self.keys("kjddddpksp")
        with self.assertRaises(Guard):
            self.keys("a")
        self.keys("jaaaapa ")
        self.keys("."*30)
        self.assertAlmostEqual(self.r.p[0], 1.02)
        self.keys("\x1b")
        old = self.r.read()
        self.keys("."*50)
        self.assertEqual(self.r.p, old)

    def test_timeout(self):
        self.keys("kksa" + "."*147)
        with self.assertRaises(Guard):
            self.keys(" ")

    def test_bad_data(self):
        self.keys("kks")
        doc = json.loads(self.c.files[0].read_text())
        for bad in [float("nan"), 120, "1", True]:
            doc["frames"][1][1][0] = bad
            with self.assertRaises(Guard):
                validate(doc, self.r)
        doc["frames"][1][1][0] = 80
        with self.assertRaises(Guard):
            validate(doc, self.r)
        doc["frames"][1][1][0] = 0
        doc["profile"] = "other"
        with self.assertRaises(Guard):
            validate(doc, self.r)

    def test_dashboard(self):
        from dashboard import screen
        for key, label in [(".", "READY"), ("t", "VIRTUAL LEADER"), ("r", "RECORDING"),
                           ("d", "Save and pause"), ("a", "REC"), ("s", "Saved"),
                           ("v", "To start"), ("a", "ARMED"), (" ", "PLAYBACK")]:
            self.keys(key)
            lines = screen(self.c, self.c.prev, 80, 24)
            self.assertIn(label, " ".join(lines))
            self.assertIn(chr(27)+"[", lines[0])
            small = screen(self.c, self.c.prev, 67, 18, False)
            self.assertLessEqual(len(small), 18)
            self.assertIn("Pause", small[-2])
            self.assertIn(self.c.notice[:65], " ".join(small))

    def test_virtual_keys(self):
        self.keys("trwi.eu.s")
        self.assertAlmostEqual(self.r.p[1],0)
        self.assertAlmostEqual(self.r.p[2],0)
        self.assertEqual(self.c.mode,"idle")

    def test_fast_continuous_leader(self):
        self.keys("tr")
        for _ in range(15):
            self.r.lead[0] += 2
            self.r.lead[2] += .3
            self.keys(".")
        self.assertEqual(self.c.mode, "teach")
        self.assertAlmostEqual(self.r.p[0], 30)
        self.assertAlmostEqual(self.r.p[2], 4.5)
        self.keys("s")
        doc = json.loads(self.c.files[0].read_text())
        self.assertAlmostEqual(doc["capture_s"][-1], 15*.034)
        self.assertAlmostEqual(validate(doc,self.r)[-1][0], 1.5)
        self.assertEqual(len(doc["observed"]),16)
        self.assertEqual(doc["observed"][-1][0],28.)

    def test_align_requires_explicit_reengagement(self):
        from dashboard import screen
        self.r.lead[0] = 40
        self.keys("t..")
        self.assertIn("Adjust"," ".join(screen(self.c, self.c.prev)))
        self.assertEqual(self.c.mode,"align")
        self.r.lead[0] = 2
        self.keys("..")
        self.assertEqual(self.r.p[0],0)
        self.assertEqual(self.c.mode,"align")
        self.keys("t.")
        self.assertEqual(self.r.p[0],2)
        self.keys("p")
        self.r.lead[0] = 16
        self.keys("t.")
        self.assertEqual(self.r.p[0],2)
        self.assertEqual(self.c.mode,"align")

    def test_jump_still_pauses(self):
        self.keys("t")
        self.r.lead[2] = 9
        with self.assertRaisesRegex(Guard,"elbow_flex leader jump"):
            self.keys(".")
        self.assertEqual(self.r.p[2], 0)

    def test_grip_endpoint_independent(self):
        self.r.p[5] = self.r.lead[5] = 100
        self.keys("t")
        self.r.lead[5] += 2
        self.r.lead[0] += .4
        self.keys(".")
        self.assertEqual(self.r.p[5], 100)
        self.assertAlmostEqual(self.r.p[0], .4)
        self.assertIn("calibrated limit", self.c.limited)

    def test_logged_elbow_values(self):
        self.r.p[2] = self.r.lead[2] = 45.04
        self.keys("t.")
        for gap in (3.2, 3.23, 4.08):
            for _ in range(25):
                self.r.p[2] = 48.44
                self.r.lead[2] = 48.44-gap
                self.keys(".")
                self.assertEqual(self.c.mode, "teach")
                self.assertAlmostEqual(self.r.p[2], 48.44-gap)
        self.assertAlmostEqual(self.c.goal[2],44.36)

    def test_moving_with_lag(self):
        self.keys("t")
        for _ in range(80):
            self.r.lead[2] += .6
            self.r.p[2] = self.r.lead[2]-5.
            self.keys(".")
        self.assertAlmostEqual(self.r.p[2],48)

    def test_static_offset_then_move(self):
        self.keys("t")
        for _ in range(40):
            self.r.p[2] = -3.20
            self.keys(".")
        self.r.lead[2] += .6
        self.keys(".")
        self.assertAlmostEqual(self.r.p[2], .6)

    def test_elbow_stuck(self):
        self.keys("t")
        with self.assertRaisesRegex(Guard, "elbow_flex no movement"):
            for _ in range(25):
                self.r.p[2] = 0.
                self.r.lead[2] += .6
                self.keys(".")

    def test_adapter_restores_jog_cap(self):
        from controller import Hardware
        from types import SimpleNamespace
        hw = Hardware.__new__(Hardware)
        config = SimpleNamespace(max_relative_target=3.)
        caps = []
        def verify(action):
            caps.append(config.max_relative_target)
            return action
        hw.f = SimpleNamespace(config=config,send_action=verify)
        hw.send(self.r.read(),teaching=True)
        hw.send(self.r.read())
        self.assertEqual(caps,[None,3.])
        hw.f.send_action = lambda _: 1/0
        with self.assertRaises(ZeroDivisionError):
            hw.send(self.r.read(),teaching=True)
        self.assertEqual(config.max_relative_target,3.)

    def test_strict_jog(self):
        self.keys("j")
        self.r.p[2] = 3.5
        with self.assertRaisesRegex(Guard, "elbow_flex feedback gap"):
            self.keys(".")

    def test_abnormal_separation(self):
        self.keys("t")
        self.r.p[2] = 15
        with self.assertRaisesRegex(Guard, "large separation"):
            self.keys(".")
        self.assertEqual(self.r.p[2],15)

    def test_retimed_round_trip(self):
        self.keys("tr")
        for x in (2.,4.,2.,0.):
            self.r.lead[2] = x
            self.keys(".")
        self.keys("sva ")
        self.keys("."*6)
        self.assertAlmostEqual(self.r.p[2],3.92)
        self.keys("."*8)
        self.assertEqual(self.c.mode,"idle")
        self.assertAlmostEqual(self.r.p[2],0)

    def test_jog_large_error_immediate(self):
        self.keys("j")
        self.r.p[2] = 4.2
        with self.assertRaisesRegex(Guard, "elbow_flex tracking error"):
            self.keys(".")

    def test_outside_sweep_startup(self):
        self.r.limits[2] = (-62.59, 62.59)
        self.r.p[2] = self.r.lead[2] = 63.1
        self.c = Console(self.r, self.c.folder, 0)
        self.keys(".")
        self.assertEqual(self.c.actual[2],63.1)
        self.assertEqual(self.r.p[2],63.1)
        with self.assertRaises(Guard):
            self.keys("k")
        self.keys("t.")
        self.assertAlmostEqual(self.r.p[2],62.59)

    def test_stall(self):
        self.keys("j")
        with self.assertRaises(Guard):
            self.c.tick("d", 1)
        self.assertEqual(self.r.p[0], 0)


if __name__ == "__main__":
    unittest.main()
