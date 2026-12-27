# SO-ARM101 Robustness Investigation

I investigated how *reliably* the **LeRobot SO-ARM101** can *pick up an object and release it* when it's *postion changed*, with a *Lateral Grasp* vs. a *Top-Down Grasp*, and after *60 trials*, I found that *Lateral* completing *4 more drops than Top-Down*, with the Center postion having a 12/12 success rate and RIght position having a 0/12 success rate, and therefore *postional offset mattered most* and *Top-Down was better at picking up the object but worse at dropping it.*

![](assets/follower.jpg)

*How reliably can my SO-ARM101 pick up the same star after its starting position changes?*

| What was Found           | Result      |
| ------------------------ | ----------- |
| Lateral success          | 53.3%       |
| Top-down success         | 40.0%       |
| Combined center success  | 100%        |
| Combined right success   | 0%          |
| Top-down failed releases | 7           |
| Strategy comparison      | p = 0.219   |
| Position comparison      | p = 0.00035 |

### Different Versions

**V0** - an original lateral grasping technique
After this, I improved star placement accuracy and I updated the calibration to be more accurate. **V1** - top-down grasping technique **V0-R** - V0 now that the star placement was more confirmed and the new calibration **V0-R2** - a programmatically enhanced version of V0-R so that the gripper does not (4mm up) graze the tabletop.

### Grasping Methods

**Lateral** - used for V0, V0-R, and V0-R2, involves the gripper being positioned vertically first then enclosing the star by getting into that position then moving in horizontally. **Top-Down** - used for V1, involves the gripper directly grabbing the star from above, with no lateral movement, like a claw machine.

### 5 Postions

**Center** - what I actually guided the follower to do. **Right** - 10mm offset to the right **Left** - 10mm offset to the left **Away** - 10mm offset towards the wall and away from me **Towards** - 10mm offset towards myself and away from the wall

### Success and Failure

**Success** is when the follower can pick up the star *and drop it off the table*. If it fails to pick up the star or fails to release it, that's a **Failure**.

![](assets/positions.png)

![](assets/carry-and-release.png)

## Unexpected!

### Positioning

Offset Direction Matters Most

All center attempts succeeded 12/12, which matches what I thought initially.

However, *All right attempts failed 0/12*, which means that offset direction was very signifanct.
I think that a part of this has to do with how the guided demonstrations with the follower were made - with the leader to the left, and me who's operating the leader to the left. *Since the trials were based on the guided demonstration and I did that with teleoperation with the leader, which was left of the follower, I was always looking from the left, so the both methods were biased to the left.* I haven't experimentally confirmed that this is the cause.

This most clearly explains the 2nd chart, comparing the 5 postions.

### Unusual Grasp

*Left Lateral* particularly picked up the star in an efficient and spectacularly different way!

Usually the star would be perpendicular to the gripper, but Lateral Grasping, V0-R2, in the Left position only managed to make the star parallel to the gripper.

It basically flipped the star like a pancake to hold it by the star's center.

This is was a suprising discovery.

### Star Wear

After repeated handling, halfway through the trials, the star got a crack and damaged. This might have caused why Top-down Left went from success to failure because it failed to release. 

The gripper might have gotten stuck in the star and failed, especially since the gripper did extend far enough to not touch the star, yet the star stuck on. There's not enough evidence to support this specifically, but this could explain the trend in the data.

## Reproducing my analysis

![IMG_20261223_103558808.jpg](assets/setup.jpg)

- 6 randomized blocks of 10 trials.
- One attempt per method & position combo for each block.
- 6 scored attempts per method & position combo.

## Guide

(technical report link)

(representative videos link)

(timeline)

## Limits

- star wear

- camera quality

- limited trials

- push vs. slip was subjective

## End

![](assets/crack.png)

There's more detail in this repository. Thanks to LeRobot for this amazing arm. I also had AI assistance in running statistical analysis and software.