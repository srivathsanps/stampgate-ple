# SPDX-License-Identifier: Apache-2.0
"""Sorts the points lost by the organisers' published baseline run.

Input: the `artifacts/` of physical-engineerings-last-exam/submission-template
(Pi on Claude Opus 5.5, all 29 dev tasks), which holds each task's reward, files
and closing message. The groups below were assigned by reading every closing
message; `docs/baseline_failures.csv` lists them with the reward for checking.

  python scripts/baseline_failures.py <submission-template folder>
"""

import csv
import json
import pathlib
import sys

NO_FILE = "No deliverable on disk"
UNREADABLE = "Own validator passed, formula cells empty"
GATE = "Own validator passed, all-or-nothing gate failed"
PASSED = "Own validator passed, hidden checks failed"
OTHER = "No validator claimed, expert items missed"
VALIDATED = {
    "data-hall-mep-routing": GATE,
    "data-hall-mep-routing-offset": GATE,
    "mv-conveyance-study": UNREADABLE,
    **{t: PASSED for t in (
        "roof-deck-design", "eor-review-corrections", "wind-diaphragm-shear",
        "seismic-diaphragm-shear", "division-26-specifications",
        "data-hall-device-takeoff", "cooling-water-flush-plan",
        "frame-extension-method", "lv-cable-sizing",
        "heat-rejection-life-cycle-cost", "data-center-site-model")},
}


def main():
  root = pathlib.Path(sys.argv[1]) / "artifacts"
  tasks = json.loads((root / "manifest.json").read_text("utf-8"))["tasks"]
  rows = []
  for name, t in sorted(tasks.items(), key=lambda kv: kv[1]["reward"]):
    group = NO_FILE if not t["files"] else VALIDATED.get(name, OTHER)
    rows.append((name, t["reward"], round(1 - t["reward"], 6), group))
  out = pathlib.Path(__file__).resolve().parent.parent / "docs" / "baseline_failures.csv"
  with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["task", "score", "points_lost", "group"])
    w.writerows(rows)
  lost = sum(r[2] for r in rows)
  print(f"mean {sum(r[1] for r in rows) / len(rows):.3f}, points lost {lost:.2f} of {len(rows)}")
  for g in (NO_FILE, GATE, UNREADABLE, PASSED, OTHER):
    mine = [r for r in rows if r[3] == g]
    s = sum(r[2] for r in mine)
    scores = [r[1] for r in mine]
    print(f"{g}: {len(mine)} tasks, {s:.2f} points ({s / lost:.0%}), scores {min(scores):.2f}-{max(scores):.2f}")
  own = [r for r in rows if r[0] in VALIDATED]
  s = sum(r[2] for r in own)
  rest = [r for r in rows if r[0] not in VALIDATED and r[3] != NO_FILE]
  print(f"delivered without such a claim: {len(rest)} tasks, mean score {sum(r[1] for r in rest) / len(rest):.3f}")
  print(f"own validator passed: {len(own)} tasks, mean score {sum(r[1] for r in own) / len(own):.3f}, "
        f"{s:.2f} points = {s / lost:.0%} of all lost")


main()
