# Stampgate

An agent harness for the [Physical-Engineering's Last Exam](https://ple-bench.com)
competition, and a measurement of one idea: copy how an engineering office
protects itself from its own mistakes (one engineer does the job, a checker who
has not seen it reworks the key facts, nothing leaves without a stamp), then
switch each part off and see what it was worth. Measured on three models, the
stamp did not pay, so the submitted harness ships the lean loop and keeps the
stamp one setting away. The writeup is [`docs/README.md`](docs/README.md).

![Architecture](docs/figures/architecture.png)

## Why it is built this way

In the organisers' published baseline run (Pi on Claude Opus 5.5, 29 dev tasks,
mean 0.491) 14 runs reported that their own validator had passed. Those runs
averaged 0.44 and account for 53% of all points lost. An agent that writes its
own tests repeats its own misreading in them. Two more runs scored zero because
they ended without writing any file.
[`docs/baseline_failures.csv`](docs/baseline_failures.csv) lists every task;
`scripts/baseline_failures.py` recomputes the figures.

| Failure | Answer | Ships |
|---|---|---|
| The turn ends, the work is not done | Only `finish` ends a job | on |
| The file is missing, empty or cannot be opened | `finish` goes back while a declared file is missing or broken, inside archives too; text saved under an office name is read as text, as a grader reads it | on (`SG_HANDIN`) |
| Workbooks with formulas but no values | The same hand-in check opens every workbook | on |
| The hand-in lands in the wrong folder | Paths resolve against the folder the brief names; its hand-in file is declared first | on |
| The model endpoint refuses a request mid-task | The conversation restarts from the brief and the files | on |
| "All checks pass" is a sentence | Each requirement carries a shell command that the harness runs | off (`SG_GATE`) |
| The check proves nothing | It also runs on an empty folder and must fail there | off (`SG_GATE`) |
| A sheet, header or key named in the brief is missing | Every name the brief writes in code style is searched for in the files | off (`SG_GATE`) |
| The check repeats the misreading | A fresh context derives the facts first, with the deliverables locked | off (`SG_CHECKER`) |
| Optimising breaks a hard limit | Compliant versions are saved; the best one ships | off (`SG_RATCHET`) |

## Files

| File | Purpose |
|---|---|
| `submission.yaml` | Model, install and serve commands, settings |
| `serve.py`, `harness.py` | Server, and the stages: engineer, checker, response, improvement |
| `sg/ledger.py` | Requirements and their executable checks |
| `sg/office.py` | Project files, gate, saved versions, application (MCP) tools |
| `sg/probe.py` | Standard-library script that reads and tests files in the task container |
| `sg/llm.py` | Gemini, Anthropic and Chat Completions adapters with retries and prices |
| `sg/prompts.py`, `sg/tools.py` | Everything the model reads |
| `taskbridge.py` | The organisers' protocol client, unchanged (Apache-2.0, Google LLC) |
| `tests/` | A stand-in evaluator and a scripted model; no Docker or key needed |

## Test

```bash
pip install -r requirements.txt pytest pytest-xdist openpyxl python-docx
PLE_KIT=../ple pytest tests -n 4      # PLE_KIT: a clone of google-research/ple; validates every frame
```

These tests cover the harness's own behaviour with a scripted model. They say
nothing about scores. For those, run the organisers' evaluation, locally with
Docker or with the `dev-set` workflow in `.github/workflows/`:

```bash
uv run python -m kit check ../stampgate-ple
uv run python eval/run.py ../stampgate-ple
```

## What ships, and the settings

The submitted `submission.yaml` switches the gate, the checker and the ratchet
off. On GLM 5.2, Gemma 4 26B and gpt-oss 120B they did not raise the dev score
and cost 2 to 2.4 times as much per task on the two smaller models
([`docs/README.md`](docs/README.md), section 4). What stays on: the brief's own
folder and pinned hand-in file, the hand-in check (the gate's file test alone,
two refusals at most), the file reader, and restarts after a refused model
request. On Gemma 4 26B the hand-in check scored 0.063 against 0.060 without it:
a safety net that costs nothing, not a gain (section 4).

`SG_GATE=1`, `SG_CHECKER=1` and `SG_RATCHET=1` switch the parts back on;
`SG_HANDIN=0` lets `finish` through unopened; `SG_IMPROVE=0` removes the
improvement round. `SG_MAX_COST` limits the US$ spent on a task. `harness.py`
lists the rest.

## Fair play

The harness contains no task names, answers or task-specific branches
(`tests/test_flow.py::test_no_task_names_in_the_harness`), never reads graders or
`artifacts/`, and logs tool names only, not task content.

Apache-2.0.
