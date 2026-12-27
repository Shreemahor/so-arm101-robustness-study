"""No devices. Exercise the production state machine with the original CSV."""
import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from replay_star import (Session, load, KEYS, Stop, SOURCE, FIRST, LAST, PICK, WITHDRAW,
                         SPEED, check_target, gap)


class Fake:
    """No leader interface. All tests must run using the follower alone."""
    def __init__(self,p):
        self.actual=p
        self.writes=[]

    def get_observation(self):
        return dict(zip(KEYS,self.actual))

    def send_action(self,data):
        self.actual=tuple(data[k] for k in KEYS)
        self.writes.append(self.actual)
        return data


@unittest.skipUnless(SOURCE.is_file(),"Requires the original local recording")
class Pilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path=load()

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.s=Session(self.path,self.folder)
        self.robot=Fake(self.s.home)
        self.t=0

    def tick(self,k="",dt=.017):
        self.t+=dt
        self.s.tick(self.robot,k,self.t)

    def wait(self,n):
        for _ in range(n):
            self.tick()

    def start(self):
        self.wait(35)
        self.assertTrue(self.s.ready)
        self.tick(" ")
        self.assertEqual(self.s.mode,"countdown")
        self.wait(177)
        self.assertEqual(self.s.mode,"run")

    def finish(self,measured=False):
        for i in range(8000):
            if measured and self.s.mode=="run":
                self.robot.actual=self.path[self.s.index].measured
            if measured and self.s.mode=="verify":
                self.robot.actual=self.s.home
            self.tick(dt=.015+.002*(i%4))
            if self.s.pending:
                break
        self.assertTrue(self.s.done)
        self.assertEqual(self.s.mode,"hold")
        self.assertTrue(self.s.pending)

    def test_return_then_repeat(self):
        for score in ("1","2"):
            self.start()
            self.finish()
            self.assertEqual(self.robot.writes[-len(self.path):],[p.target for p in self.path])
            self.assertEqual(self.robot.writes[-1],self.s.home)
            n=len(self.robot.writes)
            self.tick(" ")
            self.wait(10)
            self.tick(score)
            self.wait(200)
            self.assertEqual(self.s.mode,"hold")
            self.assertEqual(len(self.robot.writes),n)
        self.assertEqual(self.s.completed,2)
        with (self.folder/"pilot_log.csv").open() as f:
            rows=list(csv.DictReader(f))
        self.assertEqual([r["outcome"] for r in rows],["empty","success"])
        self.assertNotEqual(rows[0]["trace"],rows[1]["trace"])

    def test_measurements_with_lag(self):
        self.start()
        self.finish(measured=True)

    def test_off_home_locked(self):
        self.robot.actual=self.path[PICK-FIRST].measured
        self.wait(80)
        for k in "ta   ":
            self.tick(k)
        self.assertEqual(self.s.mode,"hold")
        self.assertFalse(self.robot.writes)

    def test_countdown_cancel(self):
        self.wait(35)
        self.tick(" ")
        self.wait(140)
        self.tick("p")
        self.wait(40)
        self.assertFalse(self.robot.writes)
        self.assertEqual(self.s.mode,"hold")

    def test_countdown_drift(self):
        self.wait(35)
        self.tick(" ")
        self.robot.actual=(1.5,*self.s.home[1:])
        self.wait(200)
        self.assertFalse(self.robot.writes)
        self.assertEqual(self.s.mode,"hold")

    def test_stable_start_required(self):
        for i in range(60):
            self.robot.actual=(float(i%2),*self.s.home[1:])
            self.tick(" ")
        self.assertFalse(self.s.ready)
        self.assertEqual(self.s.mode,"hold")

    def test_previous_finish_pose(self):
        self.robot.actual=self.path[-61].measured
        self.start()
        self.finish()

    def test_small_overrun_at_rest(self):
        start=list(self.s.home)
        start[2]=63.1
        self.robot.actual=tuple(start)
        self.start()
        self.finish()
        for x in self.robot.writes:
            check_target(x)

    def test_stop_in_return(self):
        self.start()
        for i in range(8000):
            self.tick()
            if self.s.label=="Return home":
                break
        self.assertEqual(self.s.label,"Return home")
        n=len(self.robot.writes)
        self.tick("\x1b")
        self.tick("2")
        self.assertTrue(self.s.pending)
        self.tick("3")
        self.tick(" ")
        self.wait(200)
        self.assertEqual(len(self.robot.writes),n)
        self.assertIn("interrupted,failure",(self.folder/"pilot_log.csv").read_text())

    def test_home_requires_sensor_confirmation(self):
        self.start()
        for _ in range(8000):
            self.tick()
            if self.s.mode=="verify":
                break
        self.assertEqual(self.s.mode,"verify")
        self.robot.actual=(6.,*self.s.home[1:])
        self.wait(200)
        self.assertFalse(self.s.done)
        self.assertFalse(self.s.ready)
        self.assertTrue(self.s.pending)
        self.assertEqual(self.s.completed,0)

    def test_large_error_before_send(self):
        self.start()
        self.robot.actual=self.path[PICK-FIRST].measured
        with self.assertRaisesRegex(Stop,"measured"):
            self.tick()
        self.assertFalse(self.robot.writes)

    def test_loop_lag(self):
        self.start()
        with self.assertRaisesRegex(Stop,"Timing interruption"):
            self.tick(dt=.21)

    def test_reject_edited_recording(self):
        other=self.folder/"changed.csv"
        other.write_bytes(SOURCE.read_bytes()+b" ")
        with self.assertRaisesRegex(Stop,"changed"):
            load(other)

    def test_source_and_rates(self):
        with SOURCE.open() as f:
            rows=list(csv.DictReader(f))
        self.assertEqual([p.frame for p in self.path[:-60]],list(range(FIRST,LAST+1)))
        for pt in self.path:
            check_target(pt.target)
            if type(pt.frame) is int and PICK<=pt.frame<=WITHDRAW:
                row=rows[pt.frame]
                self.assertEqual(pt.target,tuple(float(row["target_"+k[:-4]]) for k in KEYS))
        for a,b in zip(self.path,self.path[1:]):
            self.assertLessEqual(gap(a.target,b.target),1.5)
            for x,y,v in zip(a.target,b.target,SPEED):
                self.assertLessEqual(abs(x-y),v*(b.t-a.t)+1e-7)
        self.assertEqual(self.s.home,self.path[0].target)
