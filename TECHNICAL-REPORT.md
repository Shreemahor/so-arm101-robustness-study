# SO-ARM101 Robustness Study

## Abstract

***I investigated how reliably the LeRobot SO-ARM101 can pick up an object and release it when it's postion changed, with a Lateral Grasp vs. a Top-Down Grasp, and after 60 trials, I found that Lateral completing 4 more drops than Top-Down, with the Center postion having a 12/12 success rate and RIght position having a 0/12 success rate, and therefore postional offset mattered most and Top-Down was better at picking up the object but worse at dropping it.***

## Introduction

I wanted to see how reliable the SO-ARM101 was, and how it would perform when the object that it needs to pick up is slighlty off-centered. This is important, because the SO-ARM101 models an industrial robotic arm, which needs to be highly reliable for consistent use, and in the real world, items are often never at the exact predicted position. 

*How reliably can my SO-ARM101 pick up the same star after its starting position changes?*

My initial expectations were that a Top Down grasp would perform better than a lateral grasp.
I also thought that all 4 offset positions would be equally unreliable than the center, which would be significantly more reliable.

## Experimental Setup

![My Setup](assets/setup.jpg)

- Leader on Left
- Follower on Right
- Each trial, the Star is reset to the marked pad
- A camera from the follower's POV starts recording once a trial starts

LeRobot 0.6.2 and Python were used too.

## Methodology

### Different Versions

**V0** - an original lateral grasping technique
After this, I improved star placement accuracy and I updated the calibration to be more accurate.
**V1** - top-down grasping technique
**V0-R** - V0 now that the star placement was more confirmed and the new calibration
**V0-R2** - a programmatically enhanced version of V0-R so that the gripper does not (4mm up) graze the tabletop.

### Grasping Methods

**Lateral** - used for V0, V0-R, and V0-R2, involves the gripper being positioned vertically first then enclosing the star by getting into that position then moving in horizontally.
**Top-Down** - used for V1, involves the gripper directly grabbing the star from above, with no lateral movement, like a claw machine.

### 5 Postions

**Center** - what I actually guided the follower to do.
**Right** - 10mm offset to the right
**Left** - 10mm offset to the left
**Away** - 10mm offset towards the wall and away from me
**Towards** - 10mm offset towards myself and away from the wall

### Success and Failure

**Success** is when the follower can pick up the star *and drop it off the table*. If it fails to pick up the star or fails to release it, that's a **Failure**.

### Other Experimental Details

- 6 randomized blocks of 10 trials.
- One attempt per method & position combo for each block.
- 6 scored attempts per method & position combo.
- 63 physical attempts, of which 60 were scored - a few times, I was distracted and wasn't exactly watching when the follower made contact with the star, this happened 3 times, and for each of these attempts, I reattempted it.
- Difference between 2 methods was > 5% and not statistically significant. Stastical methods used were 95% confidence intervals, McNemar's test for grasping strategies, and a permutation test for object positions. Also, at the end, the data was intepreted using a 95% confidence interval.

## Results

| What was Found           | Result      |
| ------------------------ | ----------- |
| Lateral success          | 53.3%       |
| Top-down success         | 40.0%       |
| Combined center success  | 100%        |
| Combined right success   | 0%          |
| Top-down failed releases | 7           |
| Strategy comparison      | p = 0.219   |
| Position comparison      | p = 0.00035 |

![](assets/overall.png) ![](assets/positions.png)

![](assets/stages.png)

## What I think

### Not-Releasing?

*Top-down aquired more stars but couldn't drop the star!*

I think that this is due to the nature of the grasping method - it's better at picking up but worse at releasing, but also due to some other factors I discuss in Limits.

### Offset Direction Matters Most

All center attempts succeeded 12/12, which matches what I thought initially.

However, *All right attempts failed 0/12*, which means that offset direction was very signifanct.
I think that a part of this has to do with how the guided demonstrations with the follower were made - with the leader to the left, and me who's operating the leader to the left. *Since the trials were based on the guided demonstration and I did that with teleoperation with the leader, which was left of the follower, I was always looking from the left, so the both methods were biased to the left.* I haven't experimentally confirmed that this is the cause.

This most clearly explains the 2nd chart, comparing the 5 postions.

### Unusual Grasp

*Left Lateral* particularly picked up the star in an efficient and spectacularly different way!

Usually the star would be perpendicular to the gripper, but Lateral Grasping, V0-R2, in the Left position only managed to make the star parallel to the gripper.

It basically flipped the star like a pancake to hold it by the star's center.

This is was a suprising discovery.

### Limits

1. Star Wear
   
   - After repeated handling, halfway through the trials, the star got a crack and damaged. This might have caused why Top-down Left went from success to failure because it failed to release. The gripper might have gotten stuck in the star and failed, especially since the gripper did extend far enough to not touch the star, yet the star stuck on. There's not enough evidence to support this specifically, but this could explain the trend in the data.

2. Camera Quality
   
   - The intial usb cam from the follower kept glitching out and fragmenting. I solved this by reducing to a 640 by 480 resolution and chaging the format to YUY2, but it's still noteworthy.

3. Limited Trials
   
   - For this study I had, 30 for each method, and 12 for each position, but I could have had more trials to test hypotheses like the star wear further.

4. Push vs Slip was Subjective
   
   - Originally, I planned on categorizing through push vs. slip, but often a failure containted both, and whether it was a push or slip depended on the observer's opinion and their position, so it became subjective.

## Conclusion

### How reliable was the arm?

It was quite reliable to always succeed at center, and quite reliable to always fail at right.

Lateral was quite reialbe to always succeed at left too.

The other positions were unreliable, especially Top-down's left.

### Did your proposed improvement work?

My proposed improvement did not improve overall success rate (picking and dropping), but it did increase picking up rate alone - as the first part of the third chart shows.

### What would you investigate next?

Perhaps, a V2 using computer vision with the camera to account for positional discrepencies.

I did have AI assistance for software development, debugging, and running statistical analysis.
