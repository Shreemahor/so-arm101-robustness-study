"""Cross-check trial evidence using only the Python standard library. No device access."""
import csv
import hashlib
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def read(path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle, delimiter="\t" if path.suffix == ".tsv" else ","))


def check(condition, label):
    if not condition:
        raise ValueError(label)


def main():
    log = read(DATA / "results.csv")
    slots = read(DATA / "trial-order.csv")
    measurements = read(DATA / "release-measures.csv")
    index = read(DATA / "trial-index.csv")
    scored = [r for r in log if r["counts"] == "yes"]
    check(len(log) == len(measurements) == len(index) == 63, "Attempt count")
    check(len(scored) == len(slots) == 60, "Scored count")
    check([r["trial_id"] for r in log if r["counts"] == "no"] == ["T03","T15","T51"], "Retries")
    check(len({r["run"] for r in log}) == 63, "Run names")
    check(len({(r["block"], r["position"], r["strategy"]) for r in scored}) == 60, "Blocks")
    for r, slot in zip(scored, slots):
        for key in ("trial_id", "block", "pair_id", "position", "order_in_block", "x_mm", "y_mm"):
            check(r[key] == slot[key], (r["trial_id"], key))
        check(r["strategy"] == {"Lateral_R":"Lateral_R2"}.get(slot["strategy"],slot["strategy"]), r["trial_id"])
    measures = {m["run"]:m for m in measurements}
    lookup = {r["trace"]:r for r in index}
    samples = frames = 0
    for r in log:
        run = r["run"]
        m = measures[run]
        item = lookup[r["trace"]]
        check(item["trial"] == r["trial_id"] and item["timing"] == r["timing"], run)
        for k in ("outcome","attempt","counts","position","block"):
            check(m[k] == r[k] == item[k], (run,k))
        trace = read(DATA / "traces" / r["trace"])
        timing = read(DATA / "timing" / r["timing"])
        check(len(trace) == int(r["samples"]), run)
        check(len(timing) == int(m["frames"]), run)
        check(sum(int(x["held"]) for x in timing) == int(m["held"]), run)
        a = 1200 if r["strategy"] == "Top_down_V1" else 1300
        points = [(int(x["source_frame"]),x) for x in trace if x["source_frame"].isdigit()]
        carry = [float(x["actual_gripper"]) for i,x in points if a <= i < a+100]
        drop = [x for i,x in points if a+100 <= i < a+220]
        values = dict(carry_median=median(carry), release_peak=max(float(x["actual_gripper"]) for x in drop),
                      release_target=max(float(x["target_gripper"]) for x in drop),
                      last_grip=float(trace[-1]["actual_gripper"]))
        for name, value in values.items():
            check(round(value, 4) == float(m[name]), (run, name))
        samples += len(trace)
        frames += len(timing)
    clips = read(ROOT / "videos/clip-index.csv")
    check(len({c["trial"] for c in clips}) == len(clips) == 6, "Video selection")
    for c in clips:
        record, = [r for r in scored if r["trial_id"] == c["trial"]]
        check(record["video"] == c["original_file"] and record["outcome"] == c["score"], c["trial"])
        check(lookup[record["trace"]]["public_video"] == c["selected_copy"], c["trial"])
        with (ROOT / "videos" / c["selected_copy"]).open("rb") as f:
            check(hashlib.file_digest(f, "sha256").hexdigest() == c["public_sha256"], c["trial"])
    print("63 attempts, 60 scored,", samples, "trace rows,", frames, "timing rows, six video digests verified.")
    print("Completed drops", dict(Counter(r["strategy"] for r in scored if r["outcome"] == "success")))


if __name__ == "__main__":
    main()

