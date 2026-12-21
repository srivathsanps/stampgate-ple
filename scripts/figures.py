# SPDX-License-Identifier: Apache-2.0
"""Draws the writeup's data figures from measured runs. Never invents a number.

  uv run --no-project --with matplotlib python scripts/figures.py baseline
      failure breakdown of the organisers' published baseline
  uv run --no-project --with matplotlib python scripts/figures.py cost LABEL=DIR ...
      score vs. cost; DIR holds results.json files of one configuration (one per
      task or one for all). LABEL is "<model>/<configuration>".
  uv run --no-project --with matplotlib python scripts/figures.py failures CSV
      failure breakdown of your own runs, from a CSV with the columns
      task,score,points_lost,group (docs/baseline_failures.csv shows the form)
"""

import csv
import json
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # pylint: disable=wrong-import-position

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "figures"
INK, SOFT, GRID = "#191919", "#666666", "#e4e4e4"
SERIES = ["#257de0", "#f47230", "#00b894"]  # validated for all pairs
QUIET = "#b9bec5"
plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 11, "text.color": INK,
    "axes.edgecolor": GRID, "axes.labelcolor": SOFT, "xtick.color": SOFT,
    "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False,
})


def titles(fig, title, subtitle):
  fig.text(0.02, 0.965, title, size=15, weight="semibold", va="top")
  fig.text(0.02, 0.895, subtitle, size=10.5, color=SOFT, va="top")


def failures(path, title, subtitle, name, accent):
  """Horizontal bars: points lost by cause. `accent` marks the story's bars."""
  with open(path, encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
  groups = {}
  for r in rows:
    count, lost = groups.get(r["group"], (0, 0.0))
    groups[r["group"]] = (count + 1, lost + float(r["points_lost"]))
  order = sorted(groups.items(), key=lambda kv: kv[1][1])
  fig, ax = plt.subplots(figsize=(10, 1.9 + 0.55 * len(order)))
  fig.subplots_adjust(left=0.44, right=0.95, top=0.76, bottom=0.14)
  for y, (group, (count, lost)) in enumerate(order):
    ax.barh(y, lost, height=0.42, color=SERIES[0] if accent in group else QUIET)
    ax.text(lost + 0.07, y, f"{lost:.1f}", va="center", weight="semibold")
  ax.set_yticks(range(len(order)), [f"{g}  ({c} task{'s' * (c > 1)})" for g, (c, _) in order])
  ax.tick_params(length=0)
  ax.set_xlabel(f"Points lost (of {len(rows)} possible)")
  ax.xaxis.grid(True, color=GRID, linewidth=1)
  ax.set_axisbelow(True)
  ax.spines["bottom"].set_visible(False)
  titles(fig, title, subtitle)
  fig.savefig(OUT / name, dpi=200, facecolor="white")
  print(OUT / name)


def cost(pairs):
  from sg import llm  # pylint: disable=import-outside-toplevel

  points = []
  for pair in pairs:
    label, folder = pair.split("=", 1)
    model, _, configuration = label.partition("/")
    tasks = {}
    for path in pathlib.Path(folder).rglob("results.json"):
      for t in json.loads(path.read_text("utf-8"))["tasks"]:
        k = t.get("tokens") or {}
        usage = llm.Usage(k.get("input", 0), k.get("output", 0), k.get("cache", 0))
        tasks[t["id"]] = (t["score"], usage.cost(model))
    if not tasks:
      sys.exit(f"{folder}: no results.json")
    n = len(tasks)
    points.append((model, configuration, n, sum(s for s, _ in tasks.values()) / n,
                   sum(c for _, c in tasks.values()) / n))
  sizes = {p[2] for p in points}
  if len(sizes) > 1:
    print(f"warning: configurations cover different task counts {sizes}")
  models = list(dict.fromkeys(p[0] for p in points))
  if len(models) > len(SERIES):
    sys.exit("at most three models fit one plot; draw two")
  fig, ax = plt.subplots(figsize=(10, 5.6))
  fig.subplots_adjust(left=0.08, right=0.96, top=0.8, bottom=0.13)
  for m, color in zip(models, SERIES):
    mine = sorted((p for p in points if p[0] == m), key=lambda p: p[4])
    ax.plot([p[4] for p in mine], [p[3] for p in mine], color=color, linewidth=2,
            marker="o", markersize=9, markeredgecolor="white", markeredgewidth=2, label=m)
    for p in mine:
      ax.annotate(p[1], (p[4], p[3]), xytext=(0, 9), textcoords="offset points",
                  ha="center", size=9.5, color=INK)
  ax.set_xlabel("Mean cost per task, US$ at the organisers' fixed prices")
  ax.set_ylabel("Mean score")
  ax.set_xlim(left=0)
  ax.set_ylim(0, 1)
  ax.yaxis.grid(True, color=GRID, linewidth=1)
  ax.set_axisbelow(True)
  ax.legend(frameon=False, loc="lower right")
  titles(fig, "Score against cost", f"Dev tasks per configuration: {', '.join(map(str, sorted(sizes)))}")
  fig.savefig(OUT / "score_cost.png", dpi=200, facecolor="white")
  with open(OUT / "score_cost.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["model", "configuration", "tasks", "mean_score", "mean_cost_usd"])
    w.writerows((m, c, n, round(s, 4), round(d, 3)) for m, c, n, s, d in points)
  print(OUT / "score_cost.png")


if __name__ == "__main__":
  OUT.mkdir(parents=True, exist_ok=True)
  what, args = sys.argv[1], sys.argv[2:]
  if what == "baseline":
    failures(ROOT / "docs" / "baseline_failures.csv",
             "Over half of the lost points come from runs that had approved themselves",
             "Organisers' published baseline (Pi on Claude Opus 5.5), 29 dev tasks, mean 0.49."
             " Blue: the agent's own validator had passed.",
             "baseline_failures.png", "Own validator passed")
  elif what == "failures":
    failures(args[0], "Where the points were lost", "29 dev tasks, one run", "failures.png", "")
  elif what == "cost":
    cost(args)
