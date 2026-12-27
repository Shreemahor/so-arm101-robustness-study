# Scoring rubric

The operator judged the physical result while watching the follower. The program logged the completion of the motion sequence separately. An empty return, saved video or successful pickup alone did not guarantee a successful trial.

| Key | Stored outcome | Meaning |
|---|---|---|
| 1 | success | Unassisted pickup, carry and deliberate release beyond the edge |
| 2 | miss | Failed to capture the star |
| 3 | push | Displaced the star instead of securing it, including a push from outside the jaws |
| 4 | slip | Star entered the grip and escaped before the intended release |
| 5 | release_failure | Star reached the drop point but stayed caught during the intended release |
| 6 | other_failure | Another task failure |
| I | intervention | Operator assistance or intervention |
| 7 | wrong_position | Invalid initial mark |
| 8 | wrong_orientation | Invalid initial orientation |
| 9 | missed_reset | Star was not reset |
| 10 | distracted | Operator missed the observation and the same slot was queued again |
| N | never_started | Available only with no motion commands and zero samples |

The formal runner retains real failures. Setup errors, missed observations and confirmed non-starts are excluded from the scored denominator. No observation was changed just because pushing and slipping were hard to separate.

## Exceptions actually encountered

- T03, T15 and T51 each have one distracted first attempt and one scored retry. All six attempts appear in the results log. [The early T03 record](../data/before-T03-observation-correction.csv) documents the original key 9 entry.
- T11, T29, T36, T45 and T58 have interrupted sequences because return verification timed out. Each was a counted failed release. T42 and T54 also failed to release and passed the home check.
- The empty and center checks have separate scoring rules. The score numbers above apply only to the formal experiment.
