"""Read-only audit of the completed 60-trial study. No serial or camera input.

Run python -B verify_study.py from the original project with the raw files present.
Pass --manifest PATH to write a new file of SHA-256 hashes after a clean audit.
"""
import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
import cv2
import study_paths as s
from study_log import Study
from replay_star_v1 import JOINTS


def read(path, sep=","):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=sep))


def audit(manifest=None):
    b=Study(4, through=6)
    d=b.folder
    plans,_=s.paths()
    rows=[r for r in b.rows if r["counts"]=="yes"]
    errors=[]
    def check(ok,msg):
        if not ok:
            errors.append(msg)
    check(b.finished and b.total==60 and b.current is None,"Incomplete schedule")
    check([r["trial_id"] for r in rows]==[f"T{i:02d}" for i in range(1,61)],"IDs")
    check(Counter((r["block"],r["strategy"],r["position"]) for r in rows)==
          Counter((str(k),m,p) for k in range(1,7) for m in plans for p in s.PLACE),"Balance")
    check(len(set(r["run"] for r in b.rows))==len(b.rows),"Duplicate run")
    extras=[r for r in b.rows if r["counts"]!="yes"]
    check([(r["trial_id"],r["outcome"]) for r in extras]==
          [(i,"distracted") for i in ("T03","T15","T51")],"Exclusions")
    files=[b.file,s.ORDER]
    for key,ext in (("settings",".json"),("video",".mp4"),("timing",".frames.tsv"),("trace",".csv")):
        expected={r["run"]+ext for r in b.rows}
        check(expected=={r[key] for r in b.rows}=={f.name for f in d.glob("T[0-9][0-9]-*"+ext)},key)
        files.extend(d/name for name in sorted(expected))
    if errors:
        raise ValueError(errors)
    frames=samples=held=0
    issues=Counter()
    for i,r in enumerate(b.rows):
        name=r["run"]
        p=plans[r["strategy"]]
        j=json.loads((d/r["settings"]).read_text(encoding="utf-8"))
        v=j["video"]
        check(all(j["trial"][k]==r[k] for k in s.schedule()[0]) and
              all(j[k]==r[k] for k in ("plan","source","sha256","order_hash")) and
              j["csv"]==r["trace"] and j["calibration"]==p.calibration and
              j["return_verified"]==(r["command_sequence"]=="complete") and
              (j["reason"]==r["note"] or (r["outcome"]=="distracted" and
                  j["reason"].startswith("Return verified.") and r["note"].startswith("Return verified."))) and
              j.get("attempt",1 if i<3 else None)==int(r["attempt"]),name+" metadata")
        if int(r["attempt"])>1:
            check(b.rows[i-1]["trial_id"]==r["trial_id"] and b.rows[i-1]["counts"]=="no"
                  and j.get("retry_of")==b.rows[i-1]["run"],name+" retry")
        trace=read(d/r["trace"])
        samples+=len(trace)
        times=[float(a["elapsed_s"]) for a in trace]
        check(len(trace)==int(r["samples"])==j["samples"] and
              abs(times[-1]-float(r["elapsed_s"]))<.0001 and
              all(a<b for a,b in zip(times,times[1:])),name+" times")
        check(all(math.isfinite(float(a[h+k])) for a in trace for k in JOINTS
                  for h in ("actual_","target_")),name+" nonfinite")
        core=[a for a in trace if a["source_frame"] not in ("entry","verify")]
        check(len(core)==len(p.steps) and all(a["source_frame"]==str(t.frame) and
              abs(float(a["fraction"])-t.fraction)<1e-7 and
              all(abs(float(a["target_"+k])-x)<1e-5 for k,x in zip(JOINTS,t.goal))
              for a,t in zip(core,p.steps)),name+" frozen targets")
        if j["return_verified"]:
            check(all(abs(float(trace[-1]["actual_"+k])-x)<=s.v.HOME_TOL
                      for k,x in zip(JOINTS,p.home)),name+" final pose")
        else:
            check(r["outcome"]=="release_failure" and r["note"]==s.v.RETURN_TIMEOUT,name+" interruption")
        timing=read(d/r["timing"],"\t")
        check(v["file"]==r["video"] and v["timing"]==r["timing"] and v["status"]==r["video_status"],name+" links")
        check(all(int(a["video_frame"])==n and abs(float(a["video_s"])-n/v["output_fps"])<1e-5
                  and 0<=int(a["source_frame"])<v["source_frames"] for n,a in enumerate(timing))
              and all(float(y["arrival_s"])>=float(x["arrival_s"]) for x,y in zip(timing,timing[1:])), name+" timing map")
        check(sum(int(a["held"]) for a in timing)==v["held_frames"],name+" held count")
        held+=v["held_frames"]
        issues.update(v["notes"])
        cap=cv2.VideoCapture(str(d/r["video"]))
        count=0
        try:
            while True:
                ok,img=cap.read()
                if not ok:
                    break
                if img.shape[:2]!=(480,640):
                    raise ValueError(name+" frame size")
                count+=1
        finally:
            cap.release()
        check(count==len(timing)==v["expected_frames"]==v["decoded_frames"] and count>0,name+" frames")
        frames+=count
        if (i+1)%10==0:
            print(i+1,"decoded,",len(errors),"flags",errors[:2],flush=True)
    print("Trials",len(rows),"attempts",len(b.rows),"samples",samples,"frames",frames,"held",held)
    print("Review reasons",issues)
    print(Counter((r["strategy"],r["outcome"]) for r in rows))
    if errors:
        raise ValueError(errors)
    if manifest:
        lines=[hashlib.sha256(f.read_bytes()).hexdigest()+"  "+f.relative_to(s.ROOT).as_posix()+"\n" for f in files]
        with Path(manifest).open("x",encoding="utf-8",newline="") as out:
            out.writelines(lines)
    print("PASS. File and command checks only. Scores remain operator observations.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest")
    audit(parser.parse_args().manifest)
