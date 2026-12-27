"""Frozen SO-101 study design and motion profiles. No hardware imports."""
from dataclasses import replace
import csv
import hashlib
import io
import json
import math

import replay_star_v1 as v
import lateral_r2 as r2
from replay_star_v1 import require, ROOT

ORDER = ROOT / "trial-order.csv"
ORDER_HASH = "4801e4e5e31e4ebc926f2cd3b45fcaa134993ed5f2e637f5006454421b5bb7e2"
LATERAL, TOP = "Lateral_R2", "Top_down_V1"
LABEL = {LATERAL: "V0-R2 LATERAL", TOP: "V1  TOP-DOWN"}
PLACE = {"Center":"CENTER  /  On the original center mark",
         "Left":"LEFT  /  10 mm left of center",
         "Right":"RIGHT  /  10 mm right of center",
         "Toward":"TOWARD  /  10 mm toward you",
         "Away":"AWAY  /  10 mm away from you, toward the wall"}
SOURCE = ROOT / "recordings" / "star-v1-20261225-105545-034190.csv"
HASHES = {
    ".csv":"1026c7217e0be29584c4cbb3ef9b98b75fa039a1c314eca8c887c6cb7fedbef6",
    ".json":"7849f84a9d29dc15e59d37d312d402170ebb6868663792a5ec6c9e018637cd2b",
    ".mp4":"62728fb161e3eb636440d0c2e4f0a16063cc2671853631c392ee1991e0db43a1",
    ".frames.tsv":"765bce92e8f59f889dff26bf75e1ab7081bf741d94e6abad64842947123caa59",
}
FIRST, LAST = 235, 1960
PLAN = r2.PLAN
EMPTY = dict(trial_id="R2-EMPTY",planned_date="",block="0",order_in_block="0",
             pair_id="",strategy=LATERAL,position="Empty",x_mm="",y_mm="")
CENTER = dict(EMPTY,trial_id="R2-CENTER",position="Center",x_mm="0",y_mm="0")


def schedule(path=ORDER):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest()==ORDER_HASH, "Study order changed. Restore trial-order.csv.")
    rows=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    for row in rows:
        if row["strategy"]=="Lateral_R":
            row["strategy"]=LATERAL
    return rows


def profile(strategy):
    require(strategy in LABEL, "Unknown strategy")
    source, hashes, name, start, end = ((SOURCE,HASHES,PLAN,FIRST,LAST) if strategy==LATERAL
                                         else (v.SOURCE,v.HASHES,v.PLAN,v.FIRST,v.LAST))
    result=dict(source=source.name,sha256=hashes[".csv"],plan=name,first=start,last=end)
    if strategy==LATERAL:
        result.update(trajectory_sha256=r2.DIGEST,nominal_lift_mm=r2.LIFT_MM,
                      ramp_frames=r2.WINDOW,geometry="SO101/so101_new_calib.urdf")
    return result


def phase(frame):
    if isinstance(frame,str):
        return "Align for lateral start" if frame=="align" else "Settle at shared home"
    for end,name in [(600,"Approach"),(1040,"Open and slide in"),(1110,"Close"),
                     (1410,"Lift and carry"),(1470,"Release"),(1580,"Withdraw")]:
        if frame<end:
            return name
    return "Return to rest"


def original_paths(source=SOURCE):
    top = v.load()
    blobs = {}
    for ext,digest in HASHES.items():
        data = source.with_suffix(ext).read_bytes()
        require(hashlib.sha256(data).hexdigest()==digest,"Changed V0-R recording "+ext)
        if ext!=".mp4":
            blobs[ext]=data
    meta = json.loads(blobs[".json"])
    require(meta["csv"]==SOURCE.name and meta["calibration"]["my_follower_arm"]==top.calibration,
            "V0-R and V1 must use the same calibration")
    video=meta["video"]
    require(video["status"]=="SAVED" and video["expected_frames"]==video["decoded_frames"]==
            len(blobs[".frames.tsv"].splitlines())-1==1075,"Incomplete V0-R video")
    rows=list(csv.DictReader(io.StringIO(blobs[".csv"].decode("utf-8-sig"))))
    require(len(rows)==meta["samples"]==2135, "Incomplete V0-R recording")
    ts, goals, actual = [], [], []
    for i,row in enumerate(rows):
        read,sent=float(row["read_s"]),float(row["sent_s"])
        require(int(row["frame"])==i and 0<=read<=sent and
                (not i or ts[-1]<read and 0<sent-ts[-1]<.05),"V0-R sample timing changed")
        pose,goal,request=[tuple(float(row[tag+"_"+joint]) for joint in v.JOINTS)
                           for tag in ("actual","target","requested")]
        v.valid(pose,top.limits)
        v.valid(goal,top.limits)
        # The leader requested up to 0.132 degrees beyond the elbow limit at rest.
        # Only measured, in-range sent commands with no clipping enter playback.
        require(request==goal or (i<232 and request[:2]+request[3:]==goal[:2]+goal[3:]
                and goal[2]==top.limits[2][1] and 0<request[2]-goal[2]<.133),
                "Unexpected mapping in lateral recording")
        actual.append(pose)
        goals.append(goal)
        ts.append(sent)
    rest=actual[-1]
    require(max(v.gap(x,rest) for x in actual[LAST:])<.5 and v.gap(goals[LAST],rest)<.6,
            "Lateral finish is not stable")
    common=top.steps[-1].goal
    steps=[v.Step(0.,common,"align",1.)]

    def add(dt,goal,frame,fraction):
        v.valid(goal,top.limits)
        v.check_step(goal,steps[-1].goal,dt)
        steps.append(v.Step(dt,goal,frame,fraction))

    def align(goal,label):
        start=steps[-1].goal
        require(v.gap(start,goal)<10.1,"Unreviewed rest transition")
        for j in range(1,61):
            add(1/30,v.between(start,goal,v.ease(j/60)),label if j<60 else
                (FIRST if label=="align" else label),j/60)

    align(goals[FIRST],"align")
    for i in range(FIRST+1,LAST+1):
        a,b=goals[i-1:i+1]
        require(v.gap(a[:5],b[:5])<1.8 and abs(a[5]-b[5])<2.36,"Lateral discontinuity")
        dt=max(2*(ts[i]-ts[i-1]),*(abs(x)/s for x,s in zip(v.diff(b,a),v.SPEED)))
        n=max(1,math.ceil(v.gap(a,b)/1.5),math.ceil(dt/.05))
        for j in range(1,n+1):
            add(dt/n,v.between(a,b,j/n),i,j/n)
    align(common,"home")
    lat=replace(top,steps=steps,phase_label=phase)
    return lat,top,rest


def paths(source=SOURCE):
    lat,top,rest=original_paths(source)
    return {LATERAL:r2.corrected(lat),TOP:top},rest


def empty_entry(plan,rest,pose):
    # Only the independent check may begin at the lateral demonstration's end.
    # Regardless of entry, use the V1 home for the return verification.
    if v.gap(pose,plan.home)<=v.HOME_TOL:
        return plan
    if v.gap(pose,rest)<=v.HOME_TOL:
        return replace(plan,home=rest,return_plan=plan)
    return plan  # normal home check will reject this pose
