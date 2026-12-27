"""Read either the archived log or the compact standalone input, never both as trials."""
from pathlib import Path
from collections import Counter
import csv
import hashlib

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "Processed Data"
PLOTS = ROOT / "Charts"
DATA.mkdir(exist_ok=True)
PLOTS.mkdir(exist_ok=True)
FORMAL = ROOT.parent / "data"
L, T = METHODS = ("Lateral", "Top-down")
PLACES = ("Center", "Left", "Right", "Away", "Toward")
BLOCKS = range(1, 7)
OUTCOMES = ("success", "push", "slip", "release_failure")


def write(name, rows):
    with (DATA / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Unexpected input version: {path}")
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load():
    if not FORMAL.exists():
        return read(DATA / "Attempts.csv", "10de7427c08cb66355e648c07102324819da58565b43cd6b098435fd2b0dde91")
    log = read(FORMAL / "results.csv", "16dabc1e5750c47431c32d0f48dfe18cfa62a8032b31f255269a85ef7d7bb9f8")
    measures = read(FORMAL / "release-measures.csv",
                    "6a0116d2b0f4a5e39651e9fa8317900a25eb9d7f338171802edc7a3c71d22f48")
    by_run = {r["run"]: r for r in measures}
    rows = []
    for r in log:
        g = by_run[r["run"]]
        assert all(g[k] == r[k] for k in ("trial_id", "outcome", "attempt", "strategy", "counts", "position", "block"))
        m = {"Lateral_R2": L, "Top_down_V1": T}[r["strategy"]]
        rows.append(dict(trial=r["trial_id"], attempt=r["attempt"], scored=r["counts"], block=r["block"],
                         pair=r["pair_id"], position=r["position"], method=m, outcome=r["outcome"],
                         peak=g["release_peak"], target=g["release_target"], home=g["return_verified"]))
    write("Attempts.csv", rows)
    return rows


def select(rows, **filters):
    return [r for r in rows if all(r[k] == str(v) for k, v in filters.items())]


def win(r):
    return r["outcome"] == "success"


def carried(r):
    return r["outcome"] in ("success", "release_failure")


def stuck(r):
    return r["outcome"] == "release_failure"


raw = load()
rows = select(raw, scored="yes")
assert len(raw) == 63 and [r["trial"] for r in rows] == [f"T{i:02d}" for i in range(1, 61)]
assert [r["trial"] for r in select(raw, scored="no")] == ["T03", "T15", "T51"]
assert {r["outcome"] for r in rows} == set(OUTCOMES)
pairs = []
for n in range(1, 31):
    a, b = select(rows, pair=f"P{n:02d}")
    assert a["position"] == b["position"] and a["block"] == b["block"]
    assert {a["method"], b["method"]} == set(METHODS)
    pairs.append((a, b) if a["method"] == L else (b, a))
assert Counter((r["block"], r["position"], r["method"]) for r in rows) == Counter(
    (str(i), p, m) for i in BLOCKS for p in PLACES for m in METHODS)
groups = [select(rows, method=m) for m in METHODS]
wins = [sum(map(win, g)) for g in groups]
carries = [sum(map(carried, g)) for g in groups]
retained = [sum(map(stuck, g)) for g in groups]
