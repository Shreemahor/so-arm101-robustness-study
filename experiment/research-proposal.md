# SO-ARM101 reliability and robustness investigation

**Research question**

> How reliably can my SO-ARM101 perform a repeatable pick-and-place task under variations in object position, and how effectively can I improve its reliability using my existing hardware?

This is a reconstruction of the original proposal from the investigator’s planning notes. The formal protocol records the choices made as the project developed.

| Parameter | Original plan |
|---|---|
| Start | December 22, 2026 |
| Original deadline | January 4, 2027 |
| Revised deadline | December 31, 2026 |
| Budget | $0 in additional purchases |
| Hardware | Existing leader, follower, camera and computer |
| Primary field | Robotics engineering |
| Supporting fields | Statistics, automation and experimental design |
| Requirement | Reproducible engineering investigation |
| Optional | Publication, machine learning and GPU use |

## What the follower has to do

The follower has to pick up the five-point star and deliberately release it beyond the edge so it falls to the floor. A push off the table misses the point of the task. “Wherever the star may be” was the initial ambition. The experiment tests a defined neighborhood around the center.

## Four stages

1. Use the leader to demonstrate a pickup and drop. Check that the follower can do it at all.
2. Move the starting position a little to the left, right, toward me and away from me. See how repeatable the recorded motion is.
3. Change the grasp or the motion, test it, and compare the two versions under the same placement conditions.
4. Describe the evidence, what went wrong, what I learned and whether I want to keep investigating robotics.

## Intended record

Keep the procedure, baseline and revised versions, at least 60 evaluation attempts, a results table and representative successful and unsuccessful videos. The planned outputs also include comparison charts, a short technical report, a postmortem, a decision about continuing robotics and a GitHub repository.

The original setup is in [Original Setup](../assets/setup.jpg).
