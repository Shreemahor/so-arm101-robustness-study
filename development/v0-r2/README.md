# V0-R2 · Raising the low part of the lateral path

V0-R2 reuses the [V0-R demonstration](../v0-r/star-v1-20261225-105545-034190.csv). There is no separate V0-R2 guided take. The aim was to keep the lateral grasp recognizable and remove the fingertip graze.

| Source frame interval | Nominal correction |
|---|---|
| Through 365 | Original path |
| 365–460 | Smooth rise to 4 mm |
| 460–1150 | Maintain the 4 mm offset |
| 1150–1240 | Smooth return to the original path |
| After 1240 | Original path |

The [correction code](../../software/lateral_r2.py) uses the arm geometry to change shoulder lift, elbow flex and wrist flex. It preserves pitch, pan, roll and gripper commands. It can lengthen a step for speed limits. The nominal offset is a model calculation. Actual tip clearance was assessed visually.

The [command changes](Command-Changes.csv) align the original and revised paths step by step. [V0-R2 targets](V0-R2-targets.csv) holds the reconstructed corrected path. Its fingerprint is recorded beside it.

The [check log](V0-R2-checks.csv) records a clear empty test followed by one successful centered pickup and drop. The second check was planned as a sanity check even if the star was missed. Both runs are outside the formal 60.
