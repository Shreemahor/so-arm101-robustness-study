# Experiment software

This source snapshot documents the Windows and LeRobot 0.6.2 setup used to record and replay the grasps. For the reproducible study, start with the [offline analysis](../analysis/README.md).

**Hardware boundary** — The capture, controller and replay programs can command motors. The recorded geometry, calibration, rest pose and table clearance are specific to one arm. The hardware launchers, device calibration and full recording bundles are omitted. The original code retains its checks for those files and is included for review. Do not use these trajectories to drive another arm.

| Component | Source |
|---|---|
| Operator controls | [Controller](controller.py) and [terminal display](dashboard.py) |
| Demonstrations | [Recording](record_star.py) and [wrist camera](wrist_video.py) |
| Diagnostics | [Camera modes](camera-modes.csv), [leader check](check_leader.py) and [early elbow pause](last-pause.txt) |
| Replay | [First implementation](replay_star.py) and [V1](replay_star_v1.py) |
| Path correction | [Kinematics](lateral_r2.py) and [frozen paths](study_paths.py) |
| Formal study | [Runner](experiment.py), [scoring and resume logic](study_log.py) and [original audit](verify_study.py) |

The [historical tests](historical-tests/) document development checks. Several depend on the original private fixtures, file layout or local hardware settings. The [public verification script](../analysis/verify.py) runs independently of this software.
