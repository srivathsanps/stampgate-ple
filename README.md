# Figures for the Stampgate writeup

Kept on this branch so that adding them does not change the harness tree that
the committed `artifacts/` were made with (see `docs/README.md` on `main`).

- `score_cost.png`, `score_cost.csv`: mean dev score against mean cost per task.
- `failures.png`: points lost by cause, Gemma 4 26B, full harness, US$1 cap.

All numbers come from the `dev-set` workflow runs of commit f1452d1, judged by
GLM 5.2, with costs from the organisers' price table.
