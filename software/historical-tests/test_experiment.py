"""Offline only. Never connects a camera or a motor bus."""
import csv
import json
import math
from contextlib import nullcontext
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch

import experiment as e
import replay_star_v1 as v
import study_paths as s
import lateral_r2 as r2
from study_log import Study,read_csv
from test_replay_v1 import Follower


class StudyTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def empty(self):
        check=Study(0,self.folder)
        check.reserve("empty")
        check.record(Mock(done=True,trace=[]),"test")
        check.save_video("SAVED")
        check.score("clear")

    def clear(self):
        self.empty()
        check=Study(0,self.folder)
        check.reserve("star")
        check.record(Mock(done=True,trace=[]),"test")
        check.save_video("SAVED")
        check.score("miss")

    def test_schedule(self):
        rows=s.schedule()
        self.assertEqual(len(rows),60)
        for i,row in enumerate(rows):
            self.assertEqual(row["trial_id"],f"T{i+1:02d}")
            self.assertEqual(int(row["block"]),1+i//10)
            self.assertEqual(int(row["order_in_block"]),1+i%10)
            self.assertEqual(row["pair_id"],f"P{i//2+1:02d}")
            self.assertEqual((int(row["x_mm"]),int(row["y_mm"])),dict(
                Center=(0,0),Left=(-10,0),Right=(10,0),Toward=(0,-10),Away=(0,10))[row["position"]])
        for a,b in zip(rows[::2],rows[1::2]):
            self.assertEqual(a["position"],b["position"])
            self.assertEqual({a["strategy"],b["strategy"]},set(s.LABEL))
        for b in range(6):
            self.assertEqual(len({(r["strategy"],r["position"]) for r in rows[10*b:10*b+10]}),10)
        self.assertEqual(set(Counter((r["strategy"],r["position"]) for r in rows[::2]).values()),{3})
        file=self.folder/"tamper.csv"
        file.write_bytes(s.ORDER.read_bytes().replace(b"T01",b"T02"))
        with self.assertRaises(v.Stop):
            s.schedule(file)

    def test_gates_and_score_recovery(self):
        with self.assertRaises(v.Stop):
            Study(1,self.folder)
        check=Study(0,self.folder)
        check.reserve("empty")
        check.record(Mock(done=False,trace=[]),"stop")
        check.save_video("SAVED")
        with self.assertRaises(v.Stop):
            check.score("clear")
        check.score("unsafe")
        with self.assertRaises(v.Stop):
            Study(1,self.folder)
        with self.assertRaises(v.Stop):
            Study(0,self.folder).reserve("star")
        self.folder=self.folder/"separate-successful-case"
        self.clear()
        with self.assertRaises(v.Stop):
            Study(2,self.folder)
        b=Study(1,self.folder)
        b.reserve("star")
        b.record(Mock(done=True,trace=[]),"complete")
        b.save_video("SAVED")
        b=Study(1,self.folder)
        with self.assertRaises(v.Stop):
            b.reserve("star")
        with patch.object(v,"key",side_effect=["","7","\r"]),patch.object(v,"show"),patch.object(v.time,"sleep"):
            self.assertFalse(e.score(b))
        b=Study(1,self.folder)
        self.assertEqual(b.trial["trial_id"],"T01")
        b.reserve("star")
        self.assertEqual(b.current["attempt"],"2")
        b.record(Mock(done=False,trace=[[.1]]),"stop")
        with self.assertRaises(v.Stop):
            b.score("never_started")
        b.score("intervention")
        self.assertEqual(Study(1,self.folder).trial["trial_id"],"T02")

    def test_retry_first_and_second_blocks(self):
        self.clear()
        for n in range(1,21):
            block=1 if n<=10 else 2
            b=Study(block,self.folder)
            self.assertEqual(b.total,n-1)
            self.assertEqual(b.trial["trial_id"],f"T{n:02d}")
            if n in (3,10,11,20):
                t=b.trial.copy()
                original=b.reserve("star")
                b.record(Mock(done=True,trace=[]),"done")
                b.save_video("REVIEW")
                keys=["","1","0","\r"] if n!=11 else ["","9","\r"]
                with patch.object(v,"key",side_effect=keys),patch.object(v,"show"),patch.object(v.time,"sleep"):
                    self.assertFalse(e.score(b))
                self.assertEqual(b.trial,t)
                self.assertFalse(b.finished)
                b=Study(block,self.folder)
                self.assertIn("RETRY",b.title)
                self.assertEqual(b.metadata()["retry_of"],original.stem)
                self.assertEqual(b.metadata()["attempt"],2)
                self.assertEqual(b.total,n-1)
                self.assertEqual(b.trial,t)
                self.assertEqual(b.retry_of["outcome"],"missed_reset" if n==11 else "distracted")
                if n==10:
                    with self.assertRaises(v.Stop):
                        Study(2,self.folder)
            b.reserve("star")
            b.record(Mock(done=True,trace=[]),"test")
            b.save_video("SAVED")
            b.score("miss")
        self.assertEqual(b.total,20)
        self.assertTrue(b.finished)
        self.assertEqual(len(read_csv(b.file)),24)

    def test_type_ten_quickly_and_preserve_stop_priority(self):
        import sys
        self.clear()
        b=Study(1,self.folder)
        b.reserve("star")
        b.record(Mock(done=True,trace=[]),"test")
        b.save_video("SAVED")
        queued=list("10\r")
        keyboard=Mock()
        keyboard.kbhit.side_effect=lambda:bool(queued)
        keyboard.getwch.side_effect=lambda:queued.pop(0)
        with patch.dict(sys.modules,{"msvcrt":keyboard}):
            self.assertEqual([v.key(single=True) for _ in range(3)],["1","0","\r"])
            queued.extend("10p")
            self.assertEqual(v.key(),"p")
            with patch.object(v,"show",side_effect=lambda *x:queued.extend("10\r") if not queued else None), \
                 patch.object(v.time,"sleep"):
                self.assertFalse(e.score(b))
        self.assertEqual(b.rows[0]["outcome"],"distracted")
        self.assertEqual(b.total,0)

    def test_no_distracted_score_for_interruptions(self):
        self.clear()
        b=Study(1,self.folder)
        b.reserve("star")
        b.record(Mock(done=False,trace=[[.1]]),"operator stop")
        with self.assertRaises(v.Stop):
            b.score("distracted")
        b.score("intervention")
        self.assertEqual(b.total,1)

    def test_failed_release_and_intervention_are_distinct(self):
        self.clear()
        b=Study(1,self.folder)
        for key,score,stop in [("5","release_failure",False),("i","intervention",True)]:
            b.reserve("star")
            b.record(Mock(done=True,trace=[]),"verified")
            b.save_video("REVIEW")
            with patch.object(v,"key",side_effect=["",key,"\r"]),patch.object(v,"show"),patch.object(v.time,"sleep"):
                self.assertEqual(e.score(b),stop)
            self.assertEqual(b.rows[-1]["outcome"],score)
            self.assertEqual(b.rows[-1]["counts"],"yes")
        self.assertEqual(Study(1,self.folder).trial["trial_id"],"T03")

    def test_unverified_return_cannot_continue_in_place(self):
        self.clear()
        b=Study(1,self.folder)
        b.reserve("star")
        b.record(Mock(done=False,trace=[]),v.RETURN_TIMEOUT)
        b.save_video("REVIEW")
        b.score("release_failure")
        with patch.object(v,"key",side_effect=["","c","d"]),patch.object(v,"show"),patch.object(v.time,"sleep"):
            self.assertEqual(e.after_release(b,False),e.RECONNECT)
        self.assertEqual(Study(1,self.folder).trial["trial_id"],"T02")

    def test_all_sixty_and_duplicate_prevention(self):
        self.clear()
        for block in range(1,7):
            for j in range(10):
                b=Study(block,self.folder)
                self.assertIn(f"{j+1}/10",b.title)
                b.reserve("star")
                b.record(Mock(done=True,trace=[]),"test")
                b.save_video("SAVED")
                b.score("success" if j%2 else "miss")
            b=Study(block,self.folder)
            self.assertTrue(b.finished)
            with self.assertRaises(v.Stop):
                b.reserve("star")
        self.assertEqual(len(read_csv(b.file)),60)

    def halfway(self):
        self.clear()
        for n in (1,2,3):
            b=Study(n,self.folder)
            while not b.finished:
                b.reserve("star")
                b.record(Mock(done=True,trace=[]),"verified")
                b.save_video("REVIEW")
                b.score("success")

    def test_t36_open_gripper_reset_or_exit(self):
        from lerobot.robots import so_follower
        self.halfway()
        b=Study(4,self.folder,through=6)
        for n in range(31,37):
            b.reserve("star")
            b.record(Mock(done=n<36,trace=[]),"verified" if n<36 else v.RETURN_TIMEOUT)
            b.save_video("REVIEW")
            b.score("success" if n<36 else "release_failure")
        saved=b.file.read_bytes()
        plans,rest=s.paths()
        plan=plans[s.TOP]
        for answer in ("","CHECK"):
            blocked=Mock(is_calibrated=True,cameras={},is_connected=False)
            blocked.get_observation.return_value=dict(zip(v.KEYS,(1.758,-90.901,93.275,48.659,1.363,9.36)))
            at_rest=Mock(is_calibrated=True,cameras={},is_connected=True)
            at_rest.get_observation.return_value=dict(zip(v.KEYS,(*plan.home[:5],4.68)))
            cameras=[Mock(),Mock()]
            def reply(prompt):
                if "CONNECT" in prompt:
                    return "CONNECT"
                self.assertIn("CHECK",prompt)
                blocked.bus.disconnect.assert_called_once_with(disable_torque=False)
                cameras[0].close.assert_called_once()
                return answer
            with patch.object(so_follower,"SO101Follower",side_effect=[blocked,at_rest]), \
                 patch("wrist_video.WristVideo",side_effect=cameras), \
                 patch("builtins.input",side_effect=reply) as ask,patch("builtins.print") as log, \
                 patch.object(v,"check_console"),patch.object(v,"check_calibration"), \
                 patch.object(e,"terminal",side_effect=lambda:nullcontext()), \
                 patch.object(v,"wait_ready",return_value=None) as wait,patch.object(v,"run_pass") as run:
                e.run_block(b,plans,rest)
            self.assertEqual(ask.call_count,2)
            self.assertIn("Actual 9.36",str(log.call_args_list))
            self.assertIn("Maximum opening at rest: 4.98",str(log.call_args_list))
            blocked.configure.assert_not_called()
            blocked.send_action.assert_not_called()
            at_rest.send_action.assert_not_called()
            run.assert_not_called()
            if answer:
                wait.assert_called_once_with(at_rest,cameras[1],e.restart_plan(b,plan),b)
                at_rest.configure.assert_called_once()
                at_rest.disconnect.assert_called_once()
            else:
                wait.assert_not_called()
                at_rest.configure.assert_not_called()
            self.assertEqual(b.file.read_bytes(),saved)
            self.assertEqual(b.trial["trial_id"],"T37")
            self.assertEqual(b.total,36)

    def test_combined_blocks_retry_pending_and_resume(self):
        with self.assertRaises(v.Stop):
            Study(4,self.folder,through=6)
        self.halfway()
        b=Study(4,self.folder,through=6)
        for n in range(31,61):
            self.assertEqual(b.block,(n-1)//10+1)
            self.assertEqual(b.trial,s.schedule()[n-1])
            self.assertIn(f" {(n-1)%10+1}/10 ",b.title)
            if n in (40,50,60):
                b.reserve("star")
                b.record(Mock(done=True,trace=[]),"verified")
                b.save_video("REVIEW")
                b=Study(4,self.folder,through=6)
                self.assertEqual(b.current["trial_id"],f"T{n}")
                b.score("distracted")
                self.assertEqual(b.total,n-1)
                self.assertIn("RETRY",b.title)
                self.assertFalse(b.finished)
            b.reserve("star")
            b.record(Mock(done=True,trace=[]),"verified")
            b.save_video("SAVED")
            b.score("miss")
            if n in (40,50):
                self.assertFalse(b.finished)
                self.assertIn(f"BLOCK {n//10+1}   1/10",b.title)
                self.assertTrue(Study(n//10,self.folder).finished)
            if n in (43,54):
                b=Study(4,self.folder,through=6)
        self.assertTrue(b.finished)
        self.assertTrue(Study(4,self.folder,through=6).finished)
        self.assertEqual(b.total,60)
        with self.assertRaises(v.Stop):
            b.reserve("star")

    def test_combined_preserves_range_after_release_reconnect(self):
        self.halfway()
        b=Study(4,self.folder,through=6)
        ids=[]
        def simulated_session(book,plans,rest):
            ids.append(book.trial["trial_id"])
            self.assertEqual((book.first_block,book.through),(4,6))
            if len(ids)==3:
                return
            for j in range(10):
                book.reserve("star")
                book.record(Mock(done=j<9,trace=[]),"verified" if j<9 else v.RETURN_TIMEOUT)
                book.save_video("REVIEW")
                book.score("success" if j<9 else "release_failure")
            self.assertFalse(book.finished)
            return e.RECONNECT
        with patch.object(e,"session",side_effect=simulated_session),patch("builtins.print"):
            e.run_block(b,None,None)
        self.assertEqual(ids,["T31","T41","T51"])

    def test_windows_lock(self):
        import sys
        if sys.platform!="win32":
            self.skipTest("Windows only")
        with e.exclusive(self.folder):
            with self.assertRaises(v.Stop):
                with e.exclusive(self.folder):
                    self.fail("Double launch")
        with e.exclusive(self.folder):
            pass

    def test_center_gate_and_recovery(self):
        self.empty()
        with self.assertRaises(v.Stop):
            Study(1,self.folder)
        b=Study(0,self.folder)
        self.assertEqual(b.trial,s.CENTER)
        self.assertTrue(b.cleared)
        with self.assertRaises(v.Stop):
            b.reserve("empty")
        b.reserve("star")
        b.record(Mock(done=True,trace=[]),"complete")
        b.save_video("REVIEW")
        b=Study(0,self.folder)
        with patch.object(v,"key",side_effect=["","q"]),patch.object(v,"show"):
            self.assertTrue(e.score(b))
        with self.assertRaises(v.Stop):
            Study(1,self.folder)
        b=Study(0,self.folder)
        with patch.object(v,"key",side_effect=["","2","\r"]),patch.object(v,"show"),patch.object(v.time,"sleep"):
            self.assertFalse(e.score(b))
        self.assertEqual(b.stage,2)
        self.assertTrue(Study(0,self.folder).finished)
        self.assertEqual([r["counts"] for r in read_csv(b.file)],["no","no"])
        self.assertEqual(Study(1,self.folder).trial["trial_id"],"T01")
        with self.assertRaises(v.Stop):
            Study(0,self.folder).reserve("star")

    def test_contact_or_interruption_on_center_blocks_formal(self):
        for done,status in [(True,"SAVED"),(False,"SAVED"),(True,"FAILED")]:
            self.folder=self.folder/"fresh"
            self.empty()
            b=Study(0,self.folder)
            b.reserve("star")
            b.record(Mock(done=done,trace=[]),"test")
            b.save_video(status)
            if not done or status=="FAILED":
                with self.assertRaises(v.Stop):
                    b.score("miss")
            with patch.object(v,"key",side_effect=["","x","\r"]),patch.object(v,"show"),patch.object(v.time,"sleep"):
                self.assertTrue(e.score(b))
            with self.assertRaises(v.Stop):
                Study(1,self.folder)

    def test_clearance_does_not_transfer(self):
        self.clear()
        f=Study(0,self.folder).file
        f.write_text(f.read_text().replace(r2.DIGEST,"invalid"))
        with self.assertRaises(v.Stop):
            Study(1,self.folder)


@unittest.skipUnless(s.SOURCE.is_file() and v.SOURCE.is_file(),"Needs local guided takes")
class PathsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans,cls.rest=s.paths()
        cls.lat=cls.plans[s.LATERAL]
        cls.top=cls.plans[s.TOP]

    def test_source_and_home(self):
        orig,top,rest=s.original_paths()
        self.assertEqual(self.top.steps,v.load().steps)
        with s.SOURCE.open() as f:
            rows=list(csv.DictReader(f))
        raw=[t for t in orig.steps if isinstance(t.frame,int) and t.fraction==1.]
        self.assertEqual([t.frame for t in raw],list(range(s.FIRST,s.LAST+1)))
        for t in raw:
            self.assertEqual(t.goal,tuple(float(rows[t.frame]["target_"+k]) for k in v.JOINTS))
        self.assertEqual(self.lat.steps[-1].goal,self.top.steps[-1].goal)
        self.assertEqual(self.lat.home,self.top.home)
        self.assertGreater(v.gap(self.rest,self.lat.home),v.HOME_TOL)
        with self.assertRaises(v.Stop):
            v.Cycle(self.lat,self.rest,0.)
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/s.SOURCE.name
            file.write_bytes(s.SOURCE.read_bytes()+b"\n")
            with self.assertRaises(v.Stop):
                s.paths(file)

    def test_r2_translation(self):
        # Independently project the URDF vectors into radial and upward axes.
        def fk(g):
            a,b,c=map(math.radians,g[1:4])
            radial=112.57*math.sin(a)+28*math.cos(a)+5.2*math.sin(a+b)+134.9*math.cos(a+b)
            z=112.57*math.cos(a)-28*math.sin(a)+5.2*math.cos(a+b)-134.9*math.sin(a+b)
            return radial,z,a+b+c
        old,_,_=s.original_paths()
        self.assertEqual(len(old.steps),len(self.lat.steps))
        self.assertEqual(r2.fingerprint(self.lat.steps),r2.DIGEST)
        self.assertLess(self.lat.duration-old.duration,.01)
        for before,after in zip(old.steps,self.lat.steps):
            a,b=before.goal,after.goal
            self.assertEqual((before.frame,before.fraction),(after.frame,after.fraction))
            self.assertGreaterEqual(after.dt,before.dt)
            self.assertEqual((a[0],a[4:]),(b[0],b[4:]))
            if not isinstance(before.frame,int) or before.frame<=365 or before.frame>1240:
                self.assertEqual(before,after)
            x,z,pitch=fk(a)
            xx,zz,pp=fk(b)
            self.assertAlmostEqual(x,xx)
            self.assertAlmostEqual(pitch,pp)
            self.assertAlmostEqual(zz-z,r2.rise(before))
            if isinstance(before.frame,int) and 461<=before.frame<=1150:
                self.assertAlmostEqual(zz-z,4.)
        with patch.object(r2,"DIGEST","wrong"),self.assertRaises(v.Stop):
            r2.corrected(old)

    def test_two_stage_session_disconnect_and_resume(self):
        # Exercise the launcher control flow without hardware. Replay itself
        # is tested command by command in test_simulated_empty_and_blocks.
        import sys
        from lerobot.robots import so_follower
        from contextlib import redirect_stdout
        import io
        for scores,expected in [(["1","2"],2),(["2"],-1)]:
            with TemporaryDirectory() as tmp:
                devices=[]
                def follower(*args,**kwargs):
                    if devices:
                        devices[-1].disconnect.assert_called_once()
                    devices.append(Mock(is_connected=True))
                    return devices[-1]
                def run(robot,video,plan,b,kind,pose,metadata):
                    self.assertIs(plan,self.lat)
                    self.assertEqual(kind,"star" if len(devices)==2 else "empty")
                    b.reserve(kind)
                    b.record(Mock(done=True,trace=[]),"test")
                    return True,"verified","SAVED"
                keys=[k for choice in scores for k in ["",choice,"\r","","q"]]
                with patch.object(sys,"argv",["experiment.py","--block","0","--r2-check","--hardware"]), \
                     patch.object(e,"paths",return_value=(self.plans,self.rest)), \
                     patch.object(e,"exclusive",return_value=nullcontext()), \
                     patch.object(e,"Study",side_effect=lambda n:Study(n,tmp)), \
                     patch.object(e,"terminal",side_effect=lambda:nullcontext()), \
                     patch.object(so_follower,"SO101Follower",side_effect=follower), \
                     patch("wrist_video.WristVideo"),patch("builtins.input",side_effect=["CONNECT"]*len(scores)), \
                     patch.object(v,"key",side_effect=keys),patch.object(v,"check_console"), \
                     patch.object(v,"check_calibration"),patch.object(v,"show"),patch.object(v.time,"sleep"), \
                     patch.object(v,"connect_at_rest",return_value=self.lat), \
                     patch.object(v,"wait_ready",side_effect=lambda a,b,c,d:("star" if d.cleared else "empty",c.home)), \
                     patch.object(v,"run_pass",side_effect=run),redirect_stdout(io.StringIO()):
                    e.main()
                self.assertEqual(len(devices),len(scores))
                devices[-1].disconnect.assert_called_once()
                self.assertEqual(Study(0,tmp).stage,expected)

    def test_actual_calibration_without_serial(self):
        from lerobot.robots.so_follower import SO101Follower,SO101FollowerConfig
        from lerobot.motors.motors_bus import SerialMotorsBus
        with patch.object(SerialMotorsBus,"_open_bus",side_effect=AssertionError):
            r=SO101Follower(SO101FollowerConfig(port="COM6",id="my_follower_arm",use_degrees=True))
            if not r.calibration:
                self.skipTest("No local calibration")
            for p in self.plans.values():
                v.check_calibration(r,p)
                for step in p.steps:
                    vals=r.bus._unnormalize(dict(enumerate(step.goal,1)))
                    for i,joint in enumerate(v.JOINTS,1):
                        self.assertTrue(r.calibration[joint].range_min<=vals[i]<=r.calibration[joint].range_max)

    def test_gripper_only_home_refusal_no_writes(self):
        robot=Mock(is_calibrated=True,cameras={})
        last=(1.84615,-90.9011,93.1868,48.5714,1.36264,8.32760)
        robot.get_observation.return_value=dict(zip(v.KEYS,last))
        with patch.object(v,"check_calibration"),self.assertRaises(v.GripperOutsideHome):
            v.connect_at_rest(robot,self.lat)
        robot.configure.assert_not_called()
        robot.send_action.assert_not_called()
        robot.bus.disconnect.assert_called_once_with(disable_torque=False)
        robot.get_observation.return_value=dict(zip(v.KEYS,(last[0]+20,*last[1:])))
        with patch.object(v,"check_calibration"),self.assertRaises(v.Stop) as problem:
            v.connect_at_rest(robot,self.lat)
        self.assertNotIsInstance(problem.exception,v.GripperOutsideHome)
        robot.configure.assert_not_called()

    def test_inspected_restart_only_at_entry(self):
        row=dict(outcome="release_failure",command_sequence="interrupted",note=v.RETURN_TIMEOUT)
        b=Mock(block=4,rows=[row],cleared=True)
        for base in (self.top,self.lat):
            plan=e.restart_plan(b,base)
            self.assertIs(plan.steps,base.steps)
            pose=(*base.home[:5],4.68)
            self.assertFalse(base.at_rest(pose))
            self.assertTrue(plan.at_rest(pose))
            self.assertFalse(plan.at_rest((*pose[:5],4.99)))
            self.assertFalse(plan.at_rest((pose[0]+4.01,*pose[1:])))
            robot=Follower(pose,lag=True)
            clock=[0.]
            def advance(dt):
                clock[0]+=dt
            with patch.object(v,"CLOCK",side_effect=lambda:clock[0]),patch.object(v.time,"sleep",side_effect=advance), \
                 patch.object(v,"check_console"),patch.object(v,"panel"), \
                 patch.object(v,"key",side_effect=[""]*40+["r"," "]+[""]*220):
                self.assertEqual(v.wait_ready(robot,Mock(),plan,b),("star",pose))
            self.assertFalse(robot.writes)
            cycle=v.Cycle(plan,pose,0.)
            self.assertIs(cycle.stability.plan,base)
            for n in range(1,125):
                cycle.tick(robot,n/60)
            self.assertGreater(cycle.index,0)
            self.assertLess(robot.pose[5],base.max_start_grip)
            self.assertFalse(cycle.stability.update(pose,3))
            self.assertFalse(cycle.stability.update(pose,4))
            stuck=Follower(pose)
            cycle=v.Cycle(plan,pose,0.)
            with self.assertRaisesRegex(v.Stop,"did not settle"):
                for n in range(1,125):
                    # Only the gripper is stuck. The other joints track the entry.
                    stuck.target=(*stuck.target[:5],pose[5])
                    cycle.tick(stuck,n/60)
            self.assertEqual(cycle.index,0)
        row["note"]="Slow follower read"
        self.assertIs(e.restart_plan(b,self.top),self.top)
        row.update(outcome="success",command_sequence="complete")
        self.assertIs(e.restart_plan(b,self.top),self.top)

    def test_block_release_recovery(self):
        from lerobot.robots import so_follower
        from contextlib import redirect_stdout
        import io
        # Model both the T11 timeout and a verified release failure. Other
        # hardware faults must never enter the recheck loop automatically.
        for done,reason,keys,expected in [
            (False,v.RETURN_TIMEOUT,["","c","d"],["T11","T12"]),
            (True,"verified",["","c"],["T11","T12"]),
            (False,"Slow follower read",["","q"],["T11"])]:
            with TemporaryDirectory() as tmp:
                check=Study(0,tmp)
                for kind,score in [("empty","clear"),("star","success")]:
                    check.reserve(kind)
                    check.record(Mock(done=True,trace=[]),"verified")
                    check.save_video("SAVED")
                    check.score(score)
                first=Study(1,tmp)
                for i in range(10):
                    first.reserve("star")
                    first.record(Mock(done=True,trace=[]),"verified")
                    first.save_video("SAVED")
                    first.score("miss")
                devices=[]
                seen=[]
                def follower(*args,**kwargs):
                    if devices:
                        devices[-1].disconnect.assert_called_once()
                    devices.append(Mock(is_connected=True))
                    return devices[-1]
                def ready(robot,video,p,b):
                    seen.append(b.trial["trial_id"])
                    if len(seen)>1:
                        if reason==v.RETURN_TIMEOUT:
                            self.assertIs(p.return_plan,self.lat)
                            self.assertTrue(p.inspected_restart)
                        else:
                            self.assertIs(p,self.lat)
                        return None
                    self.assertIs(p,self.top)
                    return "star",p.home
                def run(robot,video,plan,b,kind,pose,metadata):
                    b.reserve(kind)
                    b.record(Mock(done=done,trace=[]),reason)
                    return done,reason,"REVIEW"
                with patch.object(e,"terminal",side_effect=lambda:nullcontext()), \
                     patch.object(so_follower,"SO101Follower",side_effect=follower), \
                     patch("wrist_video.WristVideo"),patch("builtins.input",return_value="CONNECT"), \
                     patch.object(v,"key",side_effect=["","5","\r",*keys]),patch.object(v,"check_console"), \
                     patch.object(v,"check_calibration"),patch.object(v,"show"),patch.object(v.time,"sleep"), \
                     patch.object(v,"connect_at_rest",side_effect=lambda r,p,**kw:p), \
                     patch.object(v,"wait_ready",side_effect=ready), \
                     patch.object(v,"run_pass",side_effect=run),redirect_stdout(io.StringIO()):
                    e.run_block(Study(2,tmp),self.plans,self.rest)
                self.assertEqual(seen,expected)
                self.assertEqual(len(devices),2 if reason==v.RETURN_TIMEOUT else 1)
                devices[-1].disconnect.assert_called_once()
                b=Study(2,tmp)
                self.assertEqual(b.total,11)
                self.assertEqual(b.rows[-1]["outcome"],"release_failure")
                self.assertEqual(b.trial["trial_id"],"T12")

    def test_simulated_empty_and_blocks(self):
        now=[0.]
        def clock():
            now[0]+=.00001
            return now[0]
        def sleep(dt):
            now[0]+=dt+.0003
        camera=Mock()
        camera.status.return_value="simulated"
        camera.finish.return_value.result={"status":"SAVED"}
        robot=Follower(self.rest,lag=True)
        with TemporaryDirectory() as tmp,patch.object(v,"CLOCK",new=clock),patch.object(v.time,"sleep",new=sleep), \
             patch.object(v,"key",new=lambda:""),patch.object(v,"check_console",new=lambda:None), \
             patch.object(v,"show",new=lambda *a:None):
            for n in range(22):
                b=Study(0 if n<2 else 1+(n-2)//10,tmp)
                p=self.plans[b.trial["strategy"]]
                if not n:
                    p=s.empty_entry(p,self.rest,robot.pose)
                done,reason,status=v.run_pass(robot,camera,p,b,"star" if n else "empty",robot.pose,metadata=b.metadata())
                self.assertTrue(done,reason)
                self.assertLess(v.gap(robot.pose,self.top.home),.6)
                self.assertEqual(robot.writes[-len(p.steps):],[t.goal for t in p.steps])
                meta=camera.finish.call_args.args[1]
                self.assertEqual(meta["trial"],b.trial)
                self.assertEqual(meta["source"],b.current["source"])
                self.assertEqual(meta["sha256"],b.current["sha256"])
                self.assertTrue(meta["return_verified"])
                self.assertTrue((b.folder/b.current["trace"]).is_file())
                json.dumps(meta,allow_nan=False)
                b.save_video(status)
                b.score("clear" if not n else "miss")
            self.assertTrue(b.finished)
            self.assertEqual(b.total,20)
            self.assertEqual(camera.start.call_count,22)
