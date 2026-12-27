# Reproduce the analysis offline

Open [Start.html](Start.html) for the six figures. The PNG files also stand alone. The viewer works locally and links to the corresponding CSVs. Keep the folders together.

## Rebuild

Install dependencies with `python -m pip install -r requirements.txt` from this folder. Then run `python -B "Analysis Scripts/rebuild.py"` with Python 3.13 and Matplotlib 3.10.3, the versions used here. This regenerates the tables, charts and viewer. It never connects to hardware. The scripts are specific to the verified dataset.

The build reads [results.csv](../data/results.csv) and [release-measures.csv](../data/release-measures.csv) from the adjacent data folder. It checks their SHA-256 digests and joins by run name. When the analysis folder is copied by itself, it checks and uses [Attempts.csv](Processed%20Data/Attempts.csv) instead. This 63-row extract retains all three excluded attempts. The original scores remain untouched.

## Checks behind the figures

- **Position.** Sum each mark’s successes across both methods and six blocks. The totals are 12, 9, 0, 4 and 3 for center, left, right, away and toward. The sum of squares is 250. Count results at least this uneven under all 120 permutations of the five pairs per block, independently across blocks. The calculation preserves both strategies within each pair.
- **Dependence.** The block differences in wins were 0, 0, 1, 1, 1 and 1. Flipping the sign of each whole block independently gives 8 of 64 assignments at least as extreme. This assumes blocks can exchange the path labels under the null.
- **Retries.** T03, T15 and T51 were retried for distraction. All three retries failed. Assigning hypothetical binary outcomes to the three original attempts gives a lateral lead of 2–5 wins out of 30. Removing their paired slots leaves 27 pairs. Removing T37’s pair instead checks the inspected-restart change.
- **Release.** Peak opening uses the maximum measured reading over source frames 1300–1419 for V1 and 1400–1519 for V0-R2. Units are normalized, not millimeters. Final home verification is independent of release. Video gaps and dark footage limit visual attribution. Push and slip are single observer labels that can overlap physically.

[Matched trials](Processed%20Data/Pairs.csv) · [Intervals](Processed%20Data/Rates.csv) · [Outcome counts](Processed%20Data/Outcomes.csv) · [Blocks](Processed%20Data/Blocks.csv)
