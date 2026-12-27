<h1 align="center">SO-ARM101 Robustness Investigation</h1>

<p align="center">
  <em>How reliably can my SO-ARM101 pick up the same star after its starting position changes?</em>
</p>

<p align="center">
  <a href="https://shreemahor.github.io/so-arm101-robustness-study/">
    Project Website
  </a>
</p>

<p align="center">
  <a href="videos/README.md"><img src="assets/header/center-vs-right.gif" width="768" alt="Two wrist views of the same lateral motion. T09 lifts the centered star. In T27, the star starts 10 mm to the right and slips out."></a>
  <br>
  <sub>Same lateral motion - Two starting positions - 2x speed</sub>
</p>

## What I found

I investigated how reliably the **LeRobot SO-ARM101** can pick up an object and release it when its position changes. I compared a lateral grasp with a top-down grasp.

After **60 scored trials**, I found that the center position had a **12/12** success rate across both grasps. Just **10 mm to the right**, it was **0/12**.

Lateral completed **4 more drops** than top-down. In my trials, top-down was better at picking up the object but worse at dropping it.

| Grasp           | Carried to the edge | Failed to release | Successful drops  |
|:--------------- | -------------------:| -----------------:| -----------------:|
| Lateral (V0-R2) | 16                  | 0                 | **16/30 (53.3%)** |
| Top-down (V1)   | 19                  | 7                 | **12/30 (40.0%)** |

The difference in success rates between the two methods wasn't statistically significant. The difference across the five starting positions was.

<p align="center">
  <a href="analysis/Methods.md">Strategy comparison</a>   <code>p = 0.219</code>   /   <a href="analysis/Methods.md">Position comparison</a>   <code>p = 0.00035</code>
</p>

## How I tested it

<p align="center">
  <img src="assets/setup.jpg" width="61%" alt="Leader on the left and follower on the right, with the star on the marked surface">
  <img src="assets/follower.jpg" width="34.31%" alt="The follower positioned above the star">
</p>

I used the leader to guide the follower through each grasp at the center. During the trials, the follower replayed the same motion for that grasp wherever I put the star. The wrist camera recorded what happened.

**Success** is when the follower can pick up the star *and drop it off the table*. If it fails to pick up the star or fails to release it, that's a **Failure**.

### Different Versions

| Version                                  | What changed                                                                                                                                 |
|:---------------------------------------- |:-------------------------------------------------------------------------------------------------------------------------------------------- |
| [**V0**](development/v0/trial-index.csv) | An original lateral grasping technique.<br>After this, I improved star placement accuracy and I updated the calibration to be more accurate. |
| [**V1**](development/v1/README.md)       | Top-down grasping technique.                                                                                                                 |
| [**V0-R**](development/v0-r/README.md)   | I recorded V0 again with more consistent star placement and the new calibration.                                                             |
| [**V0-R2**](development/v0-r2/README.md) | I raised the low part of the V0-R path by 4 mm through software so the gripper would clear the tabletop.                                     |

### Grasping Methods

| Lateral - V0, V0-R and V0-R2                                                                | Top-Down - V1                                                                                  |
|:------------------------------------------------------------------------------------------- |:---------------------------------------------------------------------------------------------- |
| The gripper is positioned vertically first, then moves in horizontally to enclose the star. | The gripper grabs the star directly from above, with no lateral movement, like a claw machine. |

### 5 Positions

**Center** is what I actually guided the follower to do. For the other four positions, I moved the star **10 mm** to the left, to the right, away from me (towards the wall), or towards myself (away from the wall).

[![Successful drops out of six trials at each of the five marks, shown separately for lateral and top-down](assets/positions.png)](analysis/Charts/02-Position.png)

[![Completed drops and failed releases by grasp, with top-down release outcomes at Left and Away across six blocks](assets/carry-and-release.png)](analysis/Charts/03-Stages.png)

## Unexpected!

### Positioning

All center attempts succeeded, which matches what I thought initially. What I didn't expect was that *all 12 attempts on the right would fail*.

I think that a part of this has to do with how the guided demonstrations with the follower were made. The leader was to the left of the follower, and I was to the left of the leader. Since I was always looking from the left, I wonder if both methods were biased to the left. I haven't experimentally confirmed that this is the cause.

### Unusual Grasp

*Left Lateral* particularly picked up the star in an efficient and spectacularly different way!

Usually the star would be perpendicular to the gripper, but with the lateral grasp in the left position, the star ended up parallel to the gripper.

*It basically flipped the star like a pancake to hold it by the star's center.*

<p align="center">
  <a href="observations/photos.md#lateral-grip"><img src="assets/approach.jpg" width="32%" alt="The jaws approach the star"></a>
  <a href="observations/photos.md#lateral-grip"><img src="assets/turn.jpg" width="32%" alt="The star turns between the jaws"></a>
  <a href="observations/photos.md#lateral-grip"><img src="assets/parallel-grip.jpg" width="32%" alt="The star sits parallel to the gripper after lifting"></a>
</p>

### Star Wear

Halfway through the trials, I noticed a crack in one end of the star. I wondered if this might explain why, with Top-Down Left, the gripper went from dropping the star to not letting go.

The gripper might have gotten stuck in the star. I saw one finger open far enough that it didn't seem to touch the star anymore, yet the star stuck to the other one. There's not enough evidence to support this specifically, but this could explain the trend in the data.

<p align="center">
  <a href="observations/photos.md#retained-star"><img src="assets/finger-contact.jpg" width="44%" alt="One gripper finger sits between two points of the star"></a>
  <a href="observations/object-degradation.md"><img src="assets/crack.png" width="34.1%" alt="A crack through one point of the star"></a>
</p>

## Reproducing my analysis

- 6 randomized blocks of 10 trials.
- One attempt per method & position combo for each block.
- 6 scored attempts per method & position combo.

I made 63 physical attempts and scored 60. Three times, I was distracted and I missed seeing how the follower made contact with the star, so I repeated those attempts. I kept all 63 in the [trial log](data/trial-index.csv).

[Experimental procedure](experiment/protocol.md) / [Scoring rules](experiment/scoring.md) / [Results CSV](data/results.csv) / [Rebuild the analysis](analysis/README.md#run-locally)

## Guide

| Explore         | Links                                                                                                                                           |
|:--------------- |:----------------------------------------------------------------------------------------------------------------------------------------------- |
| **Study**       | [Technical report](TECHNICAL-REPORT.md) / [Experimental design](experiment/experimental-design.md) / [Grasp development](development/README.md) |
| **Recordings**  | [Six representative videos](videos/README.md) / [Photos](observations/photos.md)                                                                |
| **Timeline**    | [Overview](assets/SO101-Overview.png) / [Detailed 170-event map](assets/SO101-Event-Map.html) / [How to open the map](assets/README.md)         |
| **Analysis**    | [Charts and tables](analysis/README.md) / [Statistical methods](analysis/Methods.md) / [Trial data](data/README.md)                             |
| **Engineering** | [Software](software/README.md) / [Research journal](observations/research-journal.md) / [Hypotheses](observations/hypotheses.md)                |

## Limits

- star wear
- camera quality
- limited trials
- push vs. slip was subjective

## What I learned

- A pickup is only half of the task. It can fail to drop it too.
- I should plan for weird failures like not releasing and make sure that I'm better equipped to handle it.

---

There's more detail in this repository. Thanks to LeRobot for this amazing arm. I also had AI assistance with the software and statistical analysis.
