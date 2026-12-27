# Reading the trial data

[Results](results.csv) contains 63 physical attempts on December 25, 2026. Filter on **counts = yes** for the 60 scored trials. T03, T15 and T51 each have one excluded attempt and one scored retry. Use **run** as the unique key. The operator recorded success only after an unassisted pickup, carry and drop off the table.

| File | Purpose |
|---|---|
| [Trial index](trial-index.csv) | Public file map, outcome, trial number, attempt and block |
| [Original schedule](trial-order.csv) | Prespecified order. The planned dates were superseded. Lateral_R became Lateral_R2 before scoring. |
| [Results](results.csv) | Unmodified experiment log including original archive filenames |
| [Release measurements](release-measures.csv) | Gripper readings, return verification and camera timing by run |
| [Early T03 entry](before-T03-observation-correction.csv) | Provenance of the corrected distraction label. Do not append these rows. |
| [Joint traces](traces/) | Elapsed seconds, source motion frames, measured and target positions |
| [Frame timing](timing/) | Playback index, camera arrival time in seconds and repeated-frame flag |
| [Six videos](../videos/README.md) | Full-length public encodings, matched by trial |

The original log names private settings and source videos. The public index names the distributed files. Joint angles use degrees and the gripper uses normalized units. A source motion frame in a trace and a camera source frame in the timing file use different clocks. A held frame repeats the previous image.

All clips received a camera review flag. Across 129,735 playback frames, 44,642 were held. In 31 recordings at least one camera gap exceeded 200 ms. Camera quality limits retrospective interpretation. The primary labels come from the operator.

[Protocol](../experiment/protocol.md) · [Scoring](../experiment/scoring.md) · [Offline checks](../analysis/README.md)
