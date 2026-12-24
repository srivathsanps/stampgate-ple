# Figures for the Stampgate writeup

Kept on this branch so that adding them does not change the harness tree that
the committed `artifacts/` were made with (see `docs/README.md` on `main`).

- `score_cost.png`, `score_cost.csv`: mean dev score against mean cost per task.
  The diamond is the shipped configuration (off + hand-in check, run of commit a3d6f86).
- `failures.png`: points lost by cause. (a) The shipped configuration, from the
  committed artifacts' manifest. (b) Gemma 4 26B, full harness, US$1 cap, from the
  harness's own counters.

The ablation numbers come from the `dev-set` workflow runs of commit f1452d1 and the
shipped numbers from commit a3d6f86, all judged by GLM 5.2, with costs from the
organisers' price table.
