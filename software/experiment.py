"""Guided clearance and formal blocks. Device access requires --hardware and CONNECT."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
import sys
import time

from dashboard import terminal
import replay_star_v1 as v
from study_log import Study, RESULTS, OUTCOMES, INVALID, PILOT
from study_paths import LATERAL, TOP, LABEL, PLACE, paths, empty_entry, require

RECONNECT = "recheck_home"


@contextmanager
def exclusive(folder):
    import msvcrt
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/"session.lock").open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:
            raise v.Stop("Another experiment window is open. Use only one.") from exc
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)


def score(book):
    """Require a second, distinct confirmation. Q preserves the pending row."""
    r=book.current
    done=r["command_sequence"]=="complete"
    status=r["video_status"]
    can_clear=done and status in ("SAVED","REVIEW")
    choices={"x":"unsafe"}
    if book.block:
        choices=dict(OUTCOMES)
        tips=[" [1] Unassisted lift + carry + release beyond edge",
              " [2] Miss   [3] Push   [4] Slip   [5] Failed release",
              " [6] Other failure   [I] Intervention",
              " Setup errors only: [7] Position  [8] Orientation  [9] No reset"]
        if done:
            tips.append(" [10] Distracted / missed observation. Queue same trial.")
        else:
            del choices["10"]
        if not done and int(r["samples"])==0:
            choices["n"]="never_started"
            tips.append(" [N] Only if NO motion commands were issued")
    elif book.stage==1:
        tips=[" [X] Table touch, abnormal path, strain, help or unsure"]
        if can_clear:
            choices.update(PILOT)
            tips.extend([" Only if motion was normal and clear, jaws now empty:",
                         " [1] Success    [2] Miss    [3] Push    [4] Slip",
                         " [5] Release issue    [6] Other task failure",
                         " A safe miss is valid. No repeat needed."])
        else:
            tips.append(" Incomplete recording or motion. Cannot approve this check.")
    else:
        choices["2"]="unsafe"
        tips=[" [2 / X] Any graze, contact, snag, strain or unsure"]
        if can_clear:
            choices["1"]="clear"
            tips.insert(0," [1] Clear from start to finish, no contact or snag")
        else:
            tips.insert(0," Incomplete recording or motion. Cannot approve this check.")
    selection=None
    v.key()
    while True:
        if selection:
            result=choices[selection]
            effect=("Keep footage. Retry same slot." if result=="distracted" else
                    "Exclude setup error. Same slot next." if result in INVALID else
                    "Counts toward 60." if book.block else "No formal trial counted.")
            body=[f" Selected: {result.upper()}   {effect}",
                  " [Enter] Save score     [Backspace] Change"]
            if not done and result=="success":
                body.append(" Confirm only if full release succeeded BEFORE interruption.")
            if selection=="1" and "10" in choices:
                body.append(" Press 0 for [10] Distracted, or Enter to confirm success.")
            if selection=="10":
                body.append(" Reset and confirm again with R then Space. No auto-motion.")
            if book.block and selection=="5":
                body.append(" Counts once. Inspect the gripper before the next trial.")
        else:
            body=tips
        book.render("SCORE" if done else ("HOME NOT VERIFIED" if r["note"]==v.RETURN_TIMEOUT else "INTERRUPTED"),
                    [f" {r['command_sequence']}  |  Camera: {status}  |  {r['samples']} trace rows",
                     " "+r["note"]," [Q] Leave pending and quit. Reopen to finish scoring."],
                    body,96 if done else 91)
        k=v.key(single=True)
        if k=="q":
            return True
        if k=="\x08":
            selection=None
        elif k=="0" and selection=="1" and "10" in choices:
            selection="10"
        elif k in choices:
            selection=k
        elif k=="\r" and selection:
            book.score(choices[selection])
            return (not done or status not in ("SAVED","REVIEW")
                    or choices[selection] in ("unsafe","intervention"))
        time.sleep(.08)


def ready(book,robot,video,plan):
    # A fresh reset and explicit confirmation are mandatory even for the second
    # member of a pair. Never queue the following pass or blindly resume a path.
    require(book.current is None and not book.finished,"Not ready for a new pass")
    return v.wait_ready(robot,video,plan,book)


def after_release(book,verified):
    """No device writes here. An unverified return requires a fresh connection."""
    last=book.rows[-1]
    lines=[f" {last['trial_id']} saved as RELEASE FAILURE   |   {book.total}/60",
           f" Next: {book.trial['trial_id']}   {LABEL[book.trial['strategy']]}   {PLACE[book.trial['position']]}",
           " Home verified." if verified else " Home NOT verified. Reconnect and recheck all joints.",
           " Stay clear. Last target may be active. Use cutoff if unsafe.",
           " At supported rest only (disconnect may release torque):",
           " [D] Disconnect for power-off inspection. Keep window open.",
           " [Q] Disconnect and exit. The next trial is saved."]
    if verified:
        lines.append(" [C] Continue only if already empty, clear and at rest.")
    v.key()
    while True:
        v.show(lines,93)
        k=v.key()
        if k=="d":
            return RECONNECT
        if k=="q":
            return "quit"
        if k=="c" and verified:
            return "continue"
        time.sleep(.06)


def restart_plan(book,plan):
    """After a checked release failure, allow a small gripper offset at entry only."""
    if book.block and book.rows:
        last=book.rows[-1]
        if (last["outcome"]=="release_failure" and
                (last["command_sequence"]=="complete" or last["note"]==v.RETURN_TIMEOUT)):
            return replace(plan,inspected_restart=True,return_plan=plan)
    return plan


def session(book,plans,rest):
    v.check_console()
    if book.current:
        r=book.current
        print(f"\nPENDING SCORE: {r['run']} | {r['command_sequence']}")
        print("Check the previous physical outcome. No devices will open for scoring.")
        print(book.folder/r["video"])
        if input("Type SCORE then Enter to review, or Enter alone to quit > ").strip()=="SCORE":
            with terminal():
                score(book)
        if book.block or book.current:
            print("Reopen the same launcher when ready. No automatic replay.")
        elif book.stage==2:
            print("2/2 checks logged. Block 1 enabled.")
        elif book.stage==-1:
            print("STOP. Block 1 remains locked.")
        return
    print("\n"+book.title+"  |  COM6 follower only, USB2.0_CAM1")
    if book.block:
        print("Next:",LABEL[book.trial["strategy"]]," / ",PLACE[book.trial["position"]])
        if book.through>book.first_block:
            print("Blocks 4-6 share this window. Each trial still needs R and Space.")
            print("Inspect the cracked tip with power off. Stop if loose or spreading.")
            print("Q at supported rest saves your place. Reopen Blocks-4-6.cmd to resume.")
        if book.rows and book.rows[-1]["outcome"]=="release_failure":
            print(book.rows[-1]["trial_id"],"already counted as a failed release. No repeat.")
            print("Power off before inspection. Check that the star is free and the jaws are empty.")
            print("Use the normal near-closed rest. Never force the jaws or touch them powered.")
            print("Stop if jammed, misaligned or damaged. Keep clear before restoring power.")
            print("CONNECT confirms power-off inspection, empty aligned jaws and clear path.")
            entry=restart_plan(book,plans[book.trial["strategy"]])
            if entry.inspected_restart:
                print(f"First start only: grip up to {entry.max_start_grip:.2f}. Normal limit "
                      f"{entry.return_plan.max_start_grip:.2f} before approach and on return.")
        if book.retry_of:
            print("Retry queued. Previous run saved as",book.retry_of["outcome"]+". Reset before R and Space.")
        print("CONNECT confirms four offsets of 10 mm from center, lettering toward you.")
        print("If the distance differs, quit before scoring. Leave results.csv closed.")
        print("Check the full sweep and drop zone for both paths. Use the V1 home.")
        print("Reset only with motion stopped and access safe. Q to disconnect at rest.")
    elif book.stage==1:
        print("EMPTY CHECK PASSED. Test 2/2 is one unscored centered star run.")
        print("With power off, set the star on CENTER, lettering toward you.")
        print("Clear the workspace before restoring power. Use the shared V1 home.")
        print("R confirms reset, Space starts the countdown. A safe miss is valid.")
    else:
        print("Remove the star. Start at supported V1 rest or the lateral take's END.")
        print(v.readings("Lat end",rest))
        print("Watch the wrist, elbow, camera, cable and shared-home transition.")
    print("Close Camera and other robot apps. Connection can cycle torque.")
    print("Keep clear. Have the physical power cutoff within reach.")
    print("P or Esc stops sending targets. Last target can remain active.")
    if input("Type CONNECT then Enter when ready, or Enter alone to quit > ").strip().upper()!="CONNECT":
        return
    while True:
        try:
            return device_session(book,plans,rest)
        except v.GripperOutsideHome as exc:
            # The failed preflight closed the bus and the camera. Keep the
            # measurement on screen instead of burying it under the checklist.
            print("\nGRIPPER CHECK PAUSED  | ",book.title)
            print(exc)
            print("Disconnected. No attempt started. Your scores are unchanged.")
            print("1. At supported rest, power OFF. The star can eject. Stay clear.")
            print("2. Check for empty, aligned jaws at normal near-closed rest.")
            print("   Never force them. If jammed, damaged or already closed but")
            print("   still reading open, quit and save the reading for review.")
            print("3. Stand clear and restore power. CHECK reconnects and tests")
            print("   all six joints. Torque can cycle. No replay until R + Space.")
            if input("Type CHECK to confirm empty jaws and reconnect, or Enter to exit > ").strip().upper()!="CHECK":
                return


def device_session(book,plans,rest):
    from wrist_video import WristVideo
    from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
    robot=SO101Follower(SO101FollowerConfig(port="COM6",id="my_follower_arm",use_degrees=True))
    video=WristVideo()
    plan=restart_plan(book,plans[book.trial["strategy"]])
    v.check_calibration(robot,plan)
    next_action=None
    try:
        video.open(book.folder)
        choose=None if book.cleared else lambda pose: empty_entry(plan,rest,pose)
        plan=v.connect_at_rest(robot,plan,choose_entry=choose)
        first_pass=True
        with terminal():
            while not book.finished:
                if book.block and not first_pass:
                    plan=plans[book.trial["strategy"]]
                first_pass=False
                launch=ready(book,robot,video,plan)
                if launch is None:
                    break
                meta=dict(book.metadata(),entry_home=plan.home,return_home=plans[TOP].home)
                if plan.inspected_restart:
                    meta["release_recovery"]=dict(previous=book.rows[-1]["trial_id"],
                        start_grip=launch[1][5],max_start_grip=plan.max_start_grip,
                        max_return_grip=plan.return_plan.max_start_grip)
                done,reason,status=v.run_pass(robot,video,plan,book,*launch,metadata=meta)
                book.save_video(status)
                halt=score(book)
                # A missed drop is a task outcome. Preserve any independent
                # hardware fault. Only a final home timeout gets a reset prompt.
                if (book.block and not book.finished and not book.current
                        and book.rows[-1]["outcome"]=="release_failure"
                        and status in ("SAVED","REVIEW") and (done or reason==v.RETURN_TIMEOUT)):
                    next_action=after_release(book,done)
                    if next_action=="continue":
                        next_action=None
                        continue
                    break
                if not halt and book.retry_of:
                    # Keep the same scheduled slot. The next loop performs a new
                    # home check and waits for a fresh R and Space confirmation.
                    continue
                if halt or not book.block or book.finished:
                    if book.current:
                        message="Score pending. Reopen this launcher to review."
                    elif not book.block:
                        message={-1:"STOP. Check not cleared. Block 1 remains locked.",
                                 1:"1/2 clear. Q at rest disconnects before center setup.",
                                 2:"2/2 logged. Block 1 enabled. No formal attempts counted."}[book.stage]
                    elif halt:
                        message=f"Stopped. {book.total}/60 logged. Inspect before more trials."
                    elif book.finished:
                        message=("Study complete. 60/60 scored. No further passes."
                                 if book.total==60 else
                                 f"Block {book.block} complete. 10/10 logged. {book.total}/60 overall.")
                    v.show([" "+message," "+reason," Video: "+status,
                            " No more commands. Last target can remain active.",
                            " Stay clear. Use the physical cutoff if unsafe.",
                            " [Q] Disconnect only at supported rest. Torque can release."],
                           92 if done and not halt and book.rows[-1]["outcome"]!="unsafe" else 93)
                    v.key()
                    while v.key()!="q":
                        time.sleep(.05)
                    break
    finally:
        try:
            if robot.is_connected:
                robot.disconnect()
        finally:
            video.close()
    print("Disconnected. Log:",book.file)
    return next_action


def run_block(book,plans,rest):
    while not book.finished:
        if session(book,plans,rest)!=RECONNECT:
            return
        print("Trial progress saved. No automatic movement. Enter alone exits.")
        book=Study(book.first_block,book.folder,through=book.through)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--block",type=int,required=True,choices=range(7),help="0 = empty check")
    parser.add_argument("--through",type=int,help="Keep the same session open through Block 6")
    parser.add_argument("--hardware",action="store_true")
    parser.add_argument("--r2-check",action="store_true",help="V0-R2 clearance and centered pilot")
    args=parser.parse_args()
    require(args.through is None or (args.block,args.through)==(4,6),
            "Combined launcher supports Blocks 4 through 6 only")
    require(not args.r2_check or args.block==0,"Checks cannot start a formal block")
    require(not args.hardware or args.block!=0 or args.r2_check,
            "V0-R retired after tabletop contact. Use Check-V0-R2.cmd.")
    plans,rest=paths()
    print("\nSO-ARM101   /   POSITION STUDY   /   FROZEN PATHS")
    for name,p in plans.items():
        print(f"{LABEL[name]:16} {len(p.steps)} steps   {p.duration:.1f}s minimum")
    print(v.line("Joint",v.NAMES))
    print(v.readings("Home",plans[TOP].home))
    if args.block==0:
        print("V0-R2 +4 mm nominal lift, not measured clearance. Stop for any graze.")
        print("1/2 EMPTY   >   2/2 CENTER   |   Neither counts toward 60.")
    if not args.hardware:
        from study_paths import schedule
        for t in schedule():
            if args.block<=int(t["block"])<=(args.through or args.block):
                print("Block",t["block"],t["trial_id"],LABEL[t["strategy"]],PLACE[t["position"]])
        print("Offline only. No camera or robot opened.")
        return
    with exclusive(RESULTS):
        book=Study(args.block,through=args.through) if args.through else Study(args.block)
        if not args.block:
            if book.stage==-1:
                raise v.Stop("V0-R2 did not clear. Inspect the last check before any further motion.")
            if book.finished:
                print("Both V0-R2 checks already complete. No repeat. Use Block-1.cmd.")
                return
            previous=book.stage
            session(book,plans,rest)
            if previous==0 and book.stage==1:
                # Reconnect only on a new explicit confirmation after a clear pass.
                session(Study(0),plans,rest)
            return
        if book.finished:
            print(f"Requested trials already complete. No repeat. {book.total}/60 scored.")
            return
        run_block(book,plans,rest)


if __name__=="__main__":
    try:
        main()
    except (v.Stop, OSError, ValueError, RuntimeError, KeyboardInterrupt, EOFError) as exc:
        sys.exit("Stopped: "+(str(exc) or "Operator exit"))
