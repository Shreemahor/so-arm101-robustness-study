"""V1 offline replay checks. Never use serial ports or a live camera."""
import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import replay_star_v1 as v


class Follower:
    def __init__(self,pose,lag=False):
        self.pose=pose
        self.target=pose
        self.writes=[]
        self.lag=lag
        self.stuck=False

    def get_observation(self):
        if not self.stuck:
            self.pose=v.between(self.pose,self.target,.3 if self.lag else 1)
        return dict(zip(v.KEYS,self.pose))

    def send_action(self,goals):
        self.target=v.unpack(goals)
        self.writes.append(self.target)
        return goals


@unittest.skipUnless(v.SOURCE.is_file(),"Needs the local V1 demonstration")
class V1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan=v.load()

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.book=v.Book(self.folder)
        self.robot=Follower(self.plan.home,lag=True)
        self.cycle=v.Cycle(self.plan,self.plan.home,0.)

    def test_frozen_targets_and_rate(self):
        with v.SOURCE.open() as f:
            source=list(csv.DictReader(f))
        full=[s for s in self.plan.steps if s.fraction==1.]
        self.assertEqual([s.frame for s in full],list(range(v.FIRST,v.LAST+1)))
        for s in full:
            self.assertEqual(tuple(float(source[s.frame]["target_"+k]) for k in v.JOINTS),s.goal)
        for a,b in zip(self.plan.steps,self.plan.steps[1:]):
            v.check_step(a.goal,b.goal,b.dt)
            v.valid(b.goal,self.plan.limits)
        self.assertLess(v.gap(full[-1].goal,self.plan.home),.6)
        self.assertGreater(self.plan.duration,60)

    def test_tamper(self):
        p=self.folder/v.SOURCE.name
        p.write_bytes(v.SOURCE.read_bytes()+b"\n")
        with self.assertRaisesRegex(v.Stop,"Changed"):
            v.load(p)

    def test_real_config_without_ports(self):
        from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
        from lerobot.motors.motors_bus import SerialMotorsBus
        with patch.object(SerialMotorsBus, "_open_bus", side_effect=AssertionError):
            r=SO101Follower(SO101FollowerConfig(port="COM6",id="my_follower_arm",use_degrees=True))
            if not r.calibration:
                self.skipTest("No local calibration")
            v.check_calibration(r,self.plan)
            for p in self.plan.steps:
                vals=r.bus._unnormalize(dict(enumerate(p.goal,1)))
                for i,k in enumerate(v.JOINTS,1):
                    self.assertTrue(r.calibration[k].range_min <= vals[i] <= r.calibration[k].range_max)
            r.calibration["wrist_flex"].range_min += 1
            with self.assertRaises(v.Stop):
                v.check_calibration(r,self.plan)

    def test_off_home_and_unsteady(self):
        pose=list(self.plan.home)
        pose[4]+=8.35
        with self.assertRaises(v.Stop):
            v.Cycle(self.plan,tuple(pose),0)
        h=v.Home(self.plan)
        for n in range(80):
            self.assertFalse(h.update((self.plan.home[0]+n%2,*self.plan.home[1:]),n/60))
        self.assertFalse(self.robot.writes)

    def test_off_home_before_enable(self):
        r=Mock(is_calibrated=True,cameras={})
        r.get_observation.return_value=dict.fromkeys(v.KEYS,0.)
        with patch.object(v,"check_calibration"),self.assertRaises(v.Stop):
            v.connect_at_rest(r,self.plan)
        r.configure.assert_not_called()
        r.bus.disconnect.assert_called_once_with(disable_torque=False)
        r.send_action.assert_not_called()

    def test_countdown_cancel_and_drift(self):
        for change in (False,True):
            clock=[0.]
            def sleep(t):
                clock[0]+=t
                if change and clock[0]>.9:
                    self.robot.target=(4.,*self.plan.home[1:])
            self.robot=Follower(self.plan.home)
            keys=iter([""]*36+["e"," "]+[""]*26+["" if change else "p"]+[""]*218+["q"])
            with patch.object(v,"key",side_effect=lambda:next(keys)),patch.object(v,"CLOCK",side_effect=lambda:clock[0]), \
                 patch.object(v.time,"sleep",side_effect=sleep),patch.object(v,"panel"),patch.object(v,"check_console"):
                self.assertIsNone(v.wait_ready(self.robot,Mock(),self.plan,self.book))
            self.assertFalse(self.robot.writes)

    def test_operator_stop_and_timing(self):
        for op in ["q","p","\x1b"]:
            with self.assertRaises(v.Stop):
                self.cycle.tick(self.robot,.01,op)
        with self.assertRaises(v.Stop):
            self.cycle.tick(self.robot,.21)
        self.assertFalse(self.robot.writes)

    def test_stuck_joint_and_no_success_on_interrupt(self):
        self.robot.stuck=True
        with self.assertRaisesRegex(v.Stop,"previous target"):
            for i in range(1,1400):
                self.cycle.tick(self.robot,i*.017)
        self.book.reserve("empty")
        self.book.record(self.cycle,"stuck")
        with self.assertRaises(v.Stop):
            self.book.score("clear","SAVED")
        self.book.score("unsafe","SAVED")
        self.assertFalse(self.book.cleared)
        self.assertFalse(v.Book(self.folder).cleared)

    def test_video_and_one_cycle_per_confirmation(self):
        clock=[0.]
        def sleep(t):
            clock[0]+=t+.0003
        def now():
            clock[0]+=.00001
            return clock[0]
        camera=Mock()
        camera.status.return_value="simulated"
        camera.finish.return_value.result={"status":"SAVED"}
        with self.assertRaises(v.Stop):
            self.book.reserve("star")
        with patch.object(v,"CLOCK",side_effect=now),patch.object(v,"key",return_value=""), \
             patch.object(v.time,"sleep",side_effect=sleep),patch.object(v,"panel"),patch.object(v,"check_console"):
            for i in range(6):
                kind="empty" if i==0 else "star"
                done,reason,status=v.run_pass(self.robot,camera,self.plan,self.book,kind,self.robot.pose)
                self.assertTrue(done,reason)
                self.assertEqual(status,"SAVED")
                trace=self.folder/self.book.current["trace"]
                self.assertEqual(camera.start.call_args.args[0],trace)
                self.assertEqual(camera.finish.call_args.args[1]["csv"],trace.name)
                with trace.open() as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(rows[-1]["source_frame"],"verify")
                self.assertEqual(self.robot.writes[-len(self.plan.steps):],[p.goal for p in self.plan.steps])
                self.assertEqual(camera.start.call_count,i+1)
                self.assertEqual(camera.finish.call_count,i+1)
                self.book.score("clear" if i==0 else ("miss" if i%2 else "success"),status)
                self.book=v.Book(self.folder)
                self.assertEqual(self.book.count,i)
        with self.assertRaises(v.Stop):
            self.book.reserve("star")

    def test_unscored_after_crash_never_clears_empty_gate(self):
        self.book.reserve("empty")
        book=v.Book(self.folder)
        self.assertFalse(book.cleared)
        self.assertEqual(book.rows[0]["outcome"],"unscored")
