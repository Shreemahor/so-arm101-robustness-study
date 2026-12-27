"""V0-R2: a bounded vertical translation of V0-R using the SO-101 follower URDF.

https://github.com/TheRobotStudio/SO-ARM100/blob/main/Simulation/SO101/so101_new_calib.urdf
The shoulder-lift frame's +x points down. With pan fixed, the two-link
plane is (down, transverse) in mm. The elbow has a fixed +pi/2 rotation.
Keep shoulder + elbow + wrist pitch fixed so the entire distal assembly
translates, including both jaws at every recorded opening.
"""
import cmath
from dataclasses import replace
import hashlib
import math

import replay_star_v1 as v

PLAN = "V0-R2-105545-z4mm-365-460-1150-1240"
UPPER = complex(-112.57, -28.)
FORE = 1j * complex(-134.9, 5.2)
LIFT_MM = 4.
WINDOW = (365,460,1150,1240)
DIGEST = "8087b29478c0f6030725febaa3d3167515c8db812f9c975b359e6a205c1abe00"


def rise(step):
    if not isinstance(step.frame,int):
        return 0.
    # A subdivided command lies between source frames k-1 and k.
    f=step.frame-1+step.fraction
    start,full,hold,end=WINDOW
    t=max(0.,min(1.,(f-start)/(full-start),(end-f)/(end-hold)))
    return LIFT_MM*t*t*t*(10+t*(-15+6*t))


def wrist(goal):
    shoulder,elbow=map(math.radians,goal[1:3])
    return cmath.rect(1,shoulder)*(UPPER+FORE*cmath.rect(1,elbow))


def translate(goal,mm):
    if mm==0:
        return goal
    v.require(0<mm<=4., "Outside reviewed vertical shift")
    target=wrist(goal)-mm
    c=(abs(target)**2-abs(UPPER)**2-abs(FORE)**2)/(2*abs(UPPER)*abs(FORE))
    v.require(-1<c<1,"Unreachable V0-R2 wrist target")
    # Select the same bent-elbow branch as the frozen lateral recording.
    e=math.acos(c)-cmath.phase(FORE/UPPER)
    s=cmath.phase(target/(UPPER+FORE*cmath.rect(1,e)))
    shoulder,elbow=map(math.degrees,(s,e))
    pitch=sum(goal[1:4])-shoulder-elbow
    revised=(goal[0],shoulder,elbow,pitch,goal[4],goal[5])
    v.require(v.gap(revised,goal)<1.7 and abs(wrist(revised)-target)<1e-7
              and abs(sum(revised[1:4])-sum(goal[1:4]))<1e-8,"Unexpected V0-R2 geometry")
    return revised


def fingerprint(steps):
    # Normalize sub-tick floating point differences between platforms.
    h=hashlib.sha256()
    for st in steps:
        values=",".join(f"{x:.8f}" for x in (st.dt,st.fraction,*st.goal))
        h.update(f"{st.frame},{values}\n".encode("ascii"))
    return h.hexdigest()


def revised_steps(original):
    out=[]
    for step in original.steps:
        goal=translate(step.goal,rise(step))
        v.valid(goal,original.limits)
        dt=step.dt
        if out:
            prev=out[-1].goal
            if goal!=step.goal or prev!=original.steps[len(out)-1].goal:
                dt=max(dt,*(abs(x)/speed for x,speed in zip(v.diff(goal,prev),v.SPEED)))
            v.check_step(goal,prev,dt)
        out.append(replace(step,dt=dt,goal=goal))
    return out


def corrected(original):
    steps=revised_steps(original)
    v.require(fingerprint(steps)==DIGEST,"V0-R2 path changed. Review before replay.")
    return replace(original,steps=steps)
