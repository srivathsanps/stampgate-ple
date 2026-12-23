**Repository:** https://github.com/srivathsanps/stampgate-ple (commit named in the Kaggle writeup)
**Stage 2 model:** google-cloud/gemini-4-neon. **Artifacts:** google-cloud/gemma-4-26b, shipped configuration,
US$1 cap per task. **Dev judge:** GLM 5.2. Our Google Cloud free trial refuses Claude Opus 5.5 (the official
judge) and sustained Gemini Neon use, so every dev number here is judged by GLM 5.2; the organisers re-score
our artifacts.

# Stampgate: take "done" away from the model, then measure what that buys

**Headline.** Stampgate is a harness in which the model cannot declare its own work finished: the harness
runs the model's checks itself, refuses a hand-in that fails them, and gives the work to a checker that has
not seen it. Measured with everything else held fixed on three models, these parts did not raise the dev
score (GLM 5.2 −0.032 ± 0.019, Gemma 4 26B −0.011 ± 0.013, gpt-oss 120B −0.010 ± 0.008) and cost up to
2.4 times as much per task. **The submitted harness therefore ships them switched off**, and this writeup
is about why they failed: a check written by the model tests the model's own reading of the brief. The
second lesson is about measurement: one configuration moved by up to 0.16 on one task between two runs.

## 1. What goes wrong

We read every closing message of the 29 runs that ship with the submission template (Pi on Claude Opus 5.5,
mean 0.491).

![Baseline failures](figures/baseline_failures.png)

- **Self-approval (14 tasks, 53% of lost points).** The agent wrote a validator, it passed, the grader
  disagreed. These runs scored 0.00 to 1.00 (mean 0.44). Both pipe-routing runs reported zero clashes and
  scored 0.
- **No file (2 tasks, 14%).** One run optimised a foundation programme and never wrote the submission.
- **Unreadable file (1 task, 4%).** A cable study shipped 383 formula cells with no computed value.

## 2. The harness

![Architecture](figures/architecture.png)

In an engineering office, the person who did the calculation does not approve it. Stampgate copies that.

**Ledger and gate** (`SG_GATE`). The engineer registers each requirement with its source, its value and a
shell command that proves it on the delivered files. Only `finish` ends a job: the harness runs every
check itself on a fresh copy of the declared files (each `.zip` unpacked, as a grader receives it), then
again on an empty folder, where a check that still passes proves nothing and is refused. It also opens
every file and refuses formulas without values, malformed CSV rows and missing names from the brief.

**Blind checker** (`SG_CHECKER`). A fresh context gets the brief and the sources but not the deliverables,
locks its own findings, then compares. The engineer must answer each comment from the cited source.

**Ratchet** (`SG_RATCHET`). Every accepted version is saved; a later one that breaks a hard requirement is
replaced by the best saved one.

**What ships.** The three parts above are one setting each and ship off. What stays on: the brief's own
folder (in 13 of 29 dev briefs it sits below the container's folder, and our first run lost a task by
resolving against the wrong one), the hand-in file the brief names, declared before the model starts, a
reader for office files, and a restart from the brief and the files on disk when the endpoint refuses a
request.

## 3. One task next to a licensed engineer

*Solar supplemental review.* A utility failed a 1.8 MW solar application on Screen D (100% of minimum
load). The brief asks for the supplemental review memo. GLM 5.2, both configurations:

| Step | Licensed engineer | Stampgate | Held up? |
|---|---|---|---|
| Governing documents | Procedure SRP-3 Rev 3, superseded editions set aside | Read the old memo, SRP-3, queue reports and meter export first | Yes |
| The disputed number | Recompute Screen D as §4 defines it | Daytime minimum 2,400 kW from 8,760 intervals; the old 1,100 kW is the overnight minimum §4 excludes | Yes |
| The other screens | Re-run all five; a screen the record cannot decide is inconclusive | Full: no determination for A, B, C, E. Off: listed what each lacked, then called them "not failing" | No |
| The call | SRP-3 §2: inconclusive goes to a study agreement | Full: "return to applicant". Off: "advance without study agreement" | No |
| Second engineer | Reviews the call | Blind checker: 13 facts from the sources, no defect | No |

The full run scored 16 of 77 rubric points, the off run 28. Forty points rest on one procedural reading:
what the standard does with a screen the record cannot decide. The gate could not help: 9 of the 11
ledger checks tested that the memo states the engineer's own conclusions; 2 recomputed the meter data. A
check can prove a number; it cannot prove a decision. The checker, the same model in a fresh context,
shared the narrow reading.

We were tempted to add "treat missing records as inconclusive" to the prompt. Across the 14 rubric tasks,
items about missing records carry 3% of the weight (39% in this one), so we left it out: it would have been
tuning to one task.

## 4. What each part is worth

| Model (cap per task) | Tasks × runs | Off | Full | Full − off (paired) | US$/task off / full |
|---|---|---|---|---|---|
| GLM 5.2 (US$6) | 6 × 2 | 0.268 | 0.236 | −0.032 ± 0.019 | 3.40 / 3.80 |
| Gemma 4 26B (US$1) | 29 × 1 | 0.064 | 0.053 | −0.011 ± 0.013 | 0.28 / 0.67 |
| gpt-oss 120B (US$1) | 29 × 1 | 0.021 | 0.011 | −0.010 ± 0.008 | 0.05 / 0.11 |

We could afford one switch-off per model, not one per part, so the counters show what each part did:

| Per task, full harness | GLM 5.2 | Gemma 4 26B | gpt-oss 120B |
|---|---|---|---|
| Hand-ins refused by the gate | 0.75 | 2.86 | 0.45 |
| Checks refused as vacuous (pass on an empty folder) | 1.58 | 4.72 | 0 |
| Defects the checker reported | 0.50 | 1.62 | 0 |
| Saved version restored | 0 | 0 | 0 |
| Called `finish` within its share of the budget | 2 of 6 (round 2) | 19 of 29 | 3 of 29 |

**What failed, and what we changed.** The first full harness lost to its ablation on GLM (0.229 against
0.262). The counters showed why: the checker started on unfinished work and spent what the engineer
needed (one task shipped a half-done file, 0.114), and in three tasks it ran out before comparing. We let
it check only handed-in work, paced it, and passed uncompared findings to the engineer. The rerun fixed
the half-done file (0.269) but not the gap: 0.242 against 0.274.

**Noise.** Between the two GLM rounds the same configuration moved by 0.16 (solar, off), 0.08 (footing) and
0.07 (roof deck). With six tasks the standard error of a difference is about 0.02 to 0.03, as large as any
effect we measured.

## 5. Across models

**Nothing helped every model; nothing helped one.** The reasons differ, and the counters show them.
GLM 5.2 mostly passed its own checks (0.75 refusals, 0.5 defects per task), so its work barely changed.
Gemma 4 26B was refused 2.9 times and given 1.6 defects per task: its work changed and its score did not,
because the fixes answered checks it had written about its own reading. gpt-oss 120B seldom reached the
gate: it ended 22 of 29 off runs and 26 of 29 full runs without calling `finish`, answering in prose after
about 23 tool calls and two minutes. A harness built on a `finish` tool helps only a model that uses tools
as designed.

| Off configuration | Score | US$/task | Tool calls | Input tokens (cached) | Output tokens | Minutes |
|---|---|---|---|---|---|---|
| GLM 5.2 (6 tasks) | 0.274 | 3.69 | 222 | 18.0 M (98%) | 169 k | 44 |
| Gemma 4 26B | 0.064 | 0.28 | 46 | 1.9 M (8%) | 31 k | 17 |
| gpt-oss 120B | 0.021 | 0.05 | 23 | 0.5 M (21%) | 21 k | 2 |

Model choice moved the score far more than any setting: on the six tasks all three ran, GLM scored 0.23 to
0.27 across its four runs, Gemma 0.03 to 0.07, gpt-oss 0.02 to 0.03. GLM costs 13 times what Gemma does per
task although 98% of its input is served from cache, because it reads ten times as much; 92% of Gemma's
input was fresh.

## 6. Score against cost

![Score against cost](https://raw.githubusercontent.com/srivathsanps/stampgate-ple/figures/score_cost.png)

Gemma 4 26B, full harness, at three caps, over the 28 tasks every run finished (one GitHub runner was lost):
US$0.25 → 0.038 (US$0.23 spent per task), US$1 → 0.054 (US$0.66), US$3 → 0.058 (US$1.24). The step from
US$1 to US$3 is +0.004 ± 0.014 for twice the spend: the curve is **flat from about US$0.66 per task**. The
off configuration reaches 0.062 for US$0.29, left of the whole curve, which is why it ships.

**Headroom.** Taking the best of the four Gemma runs task by task gives 0.091, so about 0.03 is available
from choosing between runs, but choosing needs a grader the harness does not have. The large headroom is
the model. If Neon reads like GLM 5.2 (18 M input tokens, 98% cached, 170 k output), a task costs about
US$6 at Neon's prices, well inside the US$45 cap.

## 7. Where our runs lose points, and limits

![Failure breakdown](https://raw.githubusercontent.com/srivathsanps/stampgate-ple/figures/failures.png)

In the Gemma full run, 47% of the lost points come from 14 tasks where every check the model wrote passed
at hand-in: the baseline's self-approval (53%), now with checks the harness ran instead of a validator the
model claimed. 35% come from 10 tasks that never called `finish` before their share of the budget ran out,
18% from 5 tasks handed in after the gate's fourth refusal with checks still failing. The gate moved the
failure from "claims it passed" to "proved it passed", and the proof tests the model's reading.

Limits. The checker is the same model as the engineer. Every dev number is judged by GLM 5.2, not the
official judge. We could not run Neon beyond the kit's smoke and MCP tests on our free trial. The artifact
run set the model to Gemma and the cap to US$1 through `submission.yaml`; the committed file declares Neon
and US$45, the only difference between the harness that made the artifacts and the one submitted.
