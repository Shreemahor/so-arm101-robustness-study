"""Append attempts in order. Commit scores atomically and never auto-repeat a run."""
import csv
from datetime import datetime
import os
from pathlib import Path

import replay_star_v1 as v
from study_paths import EMPTY, CENTER, LABEL, PLACE, ORDER_HASH, profile, schedule, require

RESULTS = v.ROOT/"experiment"
OUTCOMES = {"1":"success","2":"miss","3":"push","4":"slip","5":"release_failure",
            "6":"other_failure","i":"intervention","7":"wrong_position","8":"wrong_orientation",
            "9":"missed_reset","10":"distracted"}
INVALID = {"wrong_position","wrong_orientation","missed_reset","never_started","distracted"}
PILOT={"1":"success","2":"miss","3":"push","4":"slip","5":"release_failure","6":"other_failure"}
CHECK_LOG="V0-R2-checks.csv"
FIELDS = [*EMPTY, "run","kind","attempt","source","plan","sha256","trajectory_sha256","order_hash",
          "command_sequence","outcome","counts","samples","elapsed_s","video_status","note",
          "trace","video","timing","settings"]


def read_csv(path):
    if not path.exists():
        return []
    with path.open(newline="",encoding="utf-8") as f:
        reader=csv.DictReader(f)
        require(reader.fieldnames==FIELDS,"Unexpected log header. Keep the original CSV.")
        return list(reader)


def check_progress(rows):
    """Return 0/1/2 for verified progress, -1 for a stopped check."""
    require(len(rows)<=2,"Unexpected extra V0-R2 checks")
    for i,r in enumerate(rows):
        trial=(EMPTY,CENTER)[i]
        cfg=profile(trial["strategy"])
        require(all(r[k]==val for k,val in trial.items()) and r["order_hash"]==ORDER_HASH
                and r["kind"]==("star" if i else "empty") and
                all(r[k]==cfg[k] for k in ("plan","sha256","trajectory_sha256","source")),
                "V0-R2 check ID, order or path mismatch")
        if r["outcome"]=="pending":
            require(i==len(rows)-1 and r["counts"]=="pending","Unexpected pending check")
            return i
        require(r["counts"]=="no","Check cannot count as formal")
        if r["outcome"]=="unsafe":
            require(i==len(rows)-1,"Unexpected pass after unsafe check")
            return -1
        require(r["outcome"] in (PILOT.values() if i else ("clear",)) and
                r["command_sequence"]=="complete" and r["video_status"] in ("SAVED","REVIEW"),
                "Incomplete V0-R2 check")
    return len(rows)


class Study:
    def __init__(self,block,folder=RESULTS,*,through=None):
        self.first_block=block
        self.through=block if through is None else through
        require(0<=block<=self.through<=6 and (block>0 or not self.through),
                "Invalid study block range")
        self.folder=Path(folder)
        self.folder.mkdir(parents=True,exist_ok=True)
        self.order=schedule()
        self.file=self.folder/(CHECK_LOG if block==0 else "results.csv")
        self.rows=read_csv(self.file)
        self.current=None
        self.total=0
        if not block:
            require(not read_csv(self.folder/"results.csv"),"Formal attempts already started.")
            self.stage=check_progress(self.rows)
            if self.rows and self.rows[-1]["outcome"]=="pending":
                self.current=self.rows[-1]
            return
        for i,r in enumerate(self.rows):
            require(self.total<len(self.order),"Extra trial after T60")
            row=self.order[self.total]
            config=profile(row["strategy"])
            require(all(r[k]==val for k,val in row.items()) and r["order_hash"]==ORDER_HASH
                    and r["trajectory_sha256"]==config.get("trajectory_sha256","")
                    and all(r[k]==config[k] for k in ("plan","sha256","source")),
                    "Study log differs from locked schedule or motion profile.")
            if r["outcome"]=="pending":
                require(i==len(self.rows)-1 and r["counts"]=="pending","Unexpected pending score")
                self.current=r
            elif block:
                require(r["outcome"] in set(OUTCOMES.values())|INVALID and
                        r["counts"]==("no" if r["outcome"] in INVALID else "yes"),
                        "Unexpected trial score")
                self.total+=int(r["counts"]=="yes")
        require(self.total>=(block-1)*10,f"Finish Block {block-1} first. {self.total}/60 scored.")
        if not self.finished:
            require(check_progress(read_csv(self.folder/CHECK_LOG))==2,
                    "Block locked. Check-V0-R2.cmd needs a clear empty pass and a safe centered pilot.")

    @property
    def block(self):
        # The committed count is the cursor. Pending scores and retries stay
        # in the same block, including at T40 and T50.
        return min(self.through,1+self.total//10)

    @property
    def finished(self):
        return self.total>=self.through*10 if self.block else self.stage in (-1,2)

    @property
    def cleared(self):
        return bool(self.block) or self.stage==1

    @property
    def trial(self):
        require(not self.finished,"Block already finished")
        return self.order[self.total] if self.block else (EMPTY,CENTER)[self.stage]

    @property
    def retry_of(self):
        if not self.block or self.finished:
            return None
        previous=self.rows[:-1] if self.current else self.rows
        if previous and previous[-1]["trial_id"]==self.trial["trial_id"] and previous[-1]["counts"]=="no":
            return previous[-1]
        return None

    @property
    def title(self):
        if not self.block:
            return ("V0-R2   1/2   EMPTY CHECK" if not self.stage else "V0-R2   2/2   CENTER PILOT")
        tag=" RETRY" if self.retry_of else ""
        return f"BLOCK {self.block}   {self.trial['order_in_block']}/10   {self.trial['trial_id']}{tag}   {self.total}/60 scored"

    def render(self,title,instructions,bottom,color=96):
        t=self.trial
        location=PLACE[t["position"]] if self.cleared else "EMPTY  /  Remove star. Watch the entire return."
        # Keep placement and method visible through countdown, replay and scoring.
        head=f" {self.title}  |  {title}"
        if not self.block and title in ("CHECK HOME","HOME READY"):
            instructions=list(instructions)
            instructions[2]=" Watch tips from the side, especially 14-38 s. Stop on contact."
        if self.block and title in ("CHECK HOME","HOME READY"):
            instructions=list(instructions)
            if title=="HOME READY":
                instructions[0]=" [R] Confirm reset here, lettering toward you. Clear the path."
            if self.retry_of:
                instructions[2]=f" {self.trial['trial_id']} saved as {self.retry_of['outcome']}. Reset for the same position."
            elif self.block>self.first_block and self.total%10==0:
                instructions[2]=f" Block {self.block-1} saved. Check star for damage before Block {self.block}."
            elif self.rows:
                last=self.rows[-1]
                instructions[2]=f" Last: {last['trial_id']}  {last['outcome']} saved. Reset even within a pair."
        if title.startswith("REPLAY"):
            head=f" {self.title}  |  MOVING"
            if not self.block:
                instructions=[*instructions," Stop on ANY table touch, strain or unexpected movement."]
        v.show([head, " "+LABEL[t["strategy"]]+"   >   "+location,
                "-"*66,*instructions,"",*bottom,"-"*66,
                " P / Esc stops new commands. Keep physical cutoff accessible.",
                " Stay clear. Last target may remain active. No auto-repeat."],color)

    def write(self):
        tmp=self.file.with_suffix(".tmp")
        with tmp.open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=FIELDS)
            w.writeheader()
            w.writerows(self.rows)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.file)

    def metadata(self):
        t=self.trial
        return dict(**profile(t["strategy"]),trial=dict(t),order_hash=ORDER_HASH,
                    retry_of=self.retry_of["run"] if self.retry_of else None,
                    attempt=1+sum(x["trial_id"]==t["trial_id"] for x in self.rows),
                    orientation="lettering toward operator" if self.cleared else "no object",
                    run_type="formal" if self.block else ("center_pilot" if self.stage else "clearance"))

    def reserve(self,kind):
        require(not self.current and not self.finished,"A score is pending or this block is complete")
        require(kind==("star" if self.cleared else "empty"),"Wrong pass type")
        t=self.trial
        stem=t["trial_id"]+"-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        cfg=profile(t["strategy"])
        r=dict(t,run=stem,kind=kind,attempt=str(1+sum(x["trial_id"]==t["trial_id"] for x in self.rows)),
               source=cfg["source"],plan=cfg["plan"],sha256=cfg["sha256"],order_hash=ORDER_HASH,
               trajectory_sha256=cfg.get("trajectory_sha256",""),
               command_sequence="unconfirmed",outcome="pending",counts="pending",
               samples="0",elapsed_s="",video_status="unconfirmed",note="Interrupted before final log",
               trace=stem+".csv",video=stem+".mp4",timing=stem+".frames.tsv",settings=stem+".json")
        self.rows.append(r)
        self.current=r
        self.write()
        return self.folder/r["trace"]

    def record(self,cycle,reason):
        # Reuse the same trace columns and completion semantics as pilot runs.
        self.current["elapsed_s"]=f"{cycle.trace[-1][0]:.4f}" if cycle.trace else ""
        v.Book.record(self,cycle,reason)

    def save_video(self,status):
        self.current["video_status"]=status
        self.write()

    def score(self,outcome):
        r=self.current
        require(r is not None,"No pending score")
        if not self.block:
            updated=dict(r,outcome=outcome,counts="no")
            stage=check_progress([*self.rows[:-1],updated])
            r.update(updated)
            self.write()
            self.stage=stage
            self.current=None
            return
        require(outcome in set(OUTCOMES.values())|INVALID,"Unknown score")
        if outcome=="distracted":
            require(r["command_sequence"]=="complete","Score an interruption separately")
            r["note"]+=" Observer distracted. Review original video independently of retry."
        if outcome=="never_started":
            require(r["command_sequence"]!="complete" and int(r["samples"])==0,
                    "A started trial cannot be removed")
        valid=bool(self.block) and outcome not in INVALID
        r.update(outcome=outcome,counts="yes" if valid else "no")
        self.write()
        self.total+=int(valid)
        self.current=None
