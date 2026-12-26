**Repository:** https://github.com/srivathsanps/stampgate-ple (commit: top of the Kaggle writeup)
**Stage 2 model:** google-cloud/gemini-4-neon. **Artifacts:** google-cloud/gemma-4-26b, shipped configuration,
US$1 cap per task. **Dev judge:** GLM 5.2, because our free trial cannot call Claude Opus 5.5 (the
official judge) or sustain Gemini use (HTTP 403).

# Stampgate: a gate the model cannot talk its way past, and why it still passes wrong work

**Headline.** Engineering agents approve their own work: in the organisers' baseline, half of the lost points
come from runs whose own validator had passed. Stampgate takes "done" away from the model: the harness runs the
model's checks itself, refuses a hand-in that fails them, and gives the work to a checker that has not seen it.
We then switched these parts off with everything else fixed. On three models they did not pay: full minus off
was −0.032 ± 0.019 (GLM 5.2), −0.011 ± 0.013 (Gemma 4 26B) and −0.010 ± 0.008 (gpt-oss 120B), at up to 2.4
times the cost, and on rubric-graded memos they lost on every model. The reason is the finding: **a check the
model writes tests the model's own reading of the brief**, so with the gate on, 47% of the lost points still
came from work that had passed every check. Even a plain file test at hand-in first cost points: it refused
memos the grader reads, and the model's repairs destroyed them. We ship the lean loop with that test fixed
(0.063; 0.060 without it, 0.047 before the fix).

## 1. What goes wrong

We read every closing message of the 29 runs that ship with the submission template (Pi on Claude Opus 5.5,
mean 0.491).

![Baseline failures](figures/baseline_failures.png)

- **Self-approval (14 tasks, 53% of lost points).** The agent wrote a validator, it passed, the grader
  disagreed. Both pipe-routing runs reported zero clashes and scored 0.
- **No file (2 tasks, 14%).** One run optimised a foundation programme and never wrote the submission.
- **Unreadable file (1 task, 4%).** A cable study shipped 383 formula cells with no computed value.

## 2. The harness

![Architecture](figures/architecture.png)

In an engineering office, the person who did the calculation does not approve it. Stampgate copies that with
three parts:

- **Ledger and gate** (`SG_GATE`). The engineer registers each requirement with its source, its value and a
  shell command that proves it on the delivered files. Only `finish` ends a job: the harness runs every check
  on a fresh copy of the declared files (each `.zip` unpacked, as a grader receives it), then again on an empty
  folder, where a check that still passes proves nothing and is refused.
- **Blind checker** (`SG_CHECKER`). A fresh context gets the brief and the sources but not the deliverables,
  locks its own findings, then compares; the engineer must answer each comment from the cited source.
- **Ratchet** (`SG_RATCHET`). Every accepted version is saved; a later one that breaks a hard requirement is
  replaced by the best saved one.

**What ships.** These three ship off. What stays on is plain code: the brief's own folder (13 of 29 dev briefs
put it below the container's), the hand-in file the
brief names, declared up front, a reader for office, PDF and CAD files, a restart when the endpoint refuses a
request, and the **hand-in check**: `finish` goes back (twice at most) while a declared file is missing, empty
or unreadable to a grader.

## 3. One task next to a licensed engineer

*Solar supplemental review.* A utility must decide whether a 1.8 MW solar plant may connect to its grid. Its
procedure runs five screening tests (A to E); the plant failed Screen D, which compares its output with the
feeder's minimum load. The brief asks for the review memo. GLM 5.2, both configurations:

| Step | Licensed engineer | Stampgate | Held up? |
|---|---|---|---|
| The disputed number | Recompute Screen D as §4 defines it | Daytime minimum 2,400 kW from 8,760 intervals; the old 1,100 kW is the overnight minimum §4 excludes | Yes |
| The other screens | Re-run all five; a screen the record cannot decide is inconclusive | Full: no determination for A, B, C, E. Off: listed what each lacked, then called them "not failing" | No |
| The call | SRP-3 §2: inconclusive goes to a study agreement | Full: "return to applicant". Off: "advance without study agreement" | No |
| Second engineer | Reviews the call | Blind checker: 13 facts from the sources, no defect | No |

The full run scored 16 of 77 rubric points, the off run 28. Forty points rest on one procedural reading: what
the standard does with a screen the record cannot decide. The gate could not help: 9 of the 11 ledger checks
tested that the memo states the engineer's own conclusions; 2 recomputed the meter data. A check can prove a
number, not a decision, and the checker, the same model in a fresh context, shared the narrow reading. We did
not prompt "treat missing records as inconclusive": such items carry 3% of the rubric weight across the 14
rubric tasks (39% here), so it would be tuning to one task.

## 4. What each part is worth

| Model (cap per task) | Tasks × runs | Off | Full | Full − off (paired) | US$/task off / full |
|---|---|---|---|---|---|
| GLM 5.2 (US$6) | 6 × 2 | 0.268 | 0.236 | −0.032 ± 0.019 | 3.40 / 3.80 |
| Gemma 4 26B (US$1) | 29 × 1 | 0.064 | 0.053 | −0.011 ± 0.013 | 0.28 / 0.67 |
| gpt-oss 120B (US$1) | 29 × 1 | 0.021 | 0.011 | −0.010 ± 0.008 | 0.05 / 0.11 |

One switch-off per model was all we could afford, so counters show what each part did:

| Per task, full harness | GLM 5.2 | Gemma 4 26B | gpt-oss 120B |
|---|---|---|---|
| Hand-ins refused by the gate | 0.75 | 2.86 | 0.45 |
| Checks refused as vacuous (pass on an empty folder) | 1.58 | 4.72 | 0 |
| Defects the checker reported | 0.50 | 1.62 | 0 |
| Saved version restored | 0 | 0 | 0 |
| Called `finish` within its share of the budget | 2 of 6 (round 2) | 19 of 29 | 3 of 29 |

**The last guard, and what it taught us.** With the gate off, 3 of 29 Gemma runs called `finish` with no file
on disk and were accepted, and the prompt still described the tools that were off (Gemma called them 53
times). We kept the gate's file test alone as a hand-in check and rewrote the prompt. That lost: 0.047 against
0.064 (−0.017 ± 0.011). Of 16 refused hand-ins, 8 were memos saved as plain text under a `.docx` name. The
grader reads such files (four off-run memos were judged at 5,300 to 41,800 characters), but told its file was
unreadable, Gemma rebuilt it by hand: a 5,448-character memo became a two-line `.docx` pointing to a "text
version". Those 8 tasks fell by 0.065; the other 8 refusals (missing files, CSV and DXF a script cannot
parse) gained 0.017. **A refusal is worth only the repair it triggers**, so the test now reads such a file as
text, as the grader does. On one commit, with the test and without: 0.063 against 0.060 (+0.002 ± 0.009)
for US$0.23 against 0.22 per task. It refused 9 hand-ins (5 missing or empty, 4 unreadable, none plain
text), and those tasks ended where they did without it (−0.007): a safety net that now costs nothing, not a
gain. The new prompt alone moved the score by −0.003 ± 0.011 and the cost from US$0.28 to 0.22.

**Why the checker agreed, and how we cut.** The blind checker is a second reading of the brief by the same model,
and it mostly agreed (0.5 defects per task on GLM 5.2). VeriHarness (arXiv 2610.00972) finds same-model verification
pays where rollouts disagree, and that consensus hides errors; the solar memo is that consensus. We cut by the rule
RRSI (arXiv 2609.24972) automates: a part stays only if its gain clears the run-to-run noise (a standard error of
0.02 to 0.03 over six tasks) and pays for its tokens. Our next test follows: two rollouts, checked only where they
disagree.

## 5. Across models

**One effect holds on every model: on memos graded by a rubric, the full harness loses** (Gemma −0.031 ± 0.024
over 14 pairs, gpt-oss −0.021 ± 0.016 over 14, GLM −0.032 ± 0.042 over 4; pooled −0.027 ± 0.014). On files
graded by scripts it is neutral (Gemma +0.009 ± 0.009, gpt-oss 0.000, GLM −0.032 ± 0.022 over 8).

The gate's work differs by model: GLM 5.2 mostly passed its own checks; Gemma 4 26B was refused most, and its work
changed while its score did not; gpt-oss 120B usually stopped within about 23 calls and two minutes (22 of 29 off
runs never called `finish`).

| Off configuration | Score | US$/task | Tool calls | Input tokens (cached) | Output tokens | Minutes |
|---|---|---|---|---|---|---|
| GLM 5.2 (6 tasks) | 0.274 | 3.69 | 222 | 18.0 M (98%) | 169 k | 44 |
| Gemma 4 26B | 0.064 | 0.28 | 46 | 1.9 M (8%) | 31 k | 17 |
| gpt-oss 120B | 0.021 | 0.05 | 23 | 0.5 M (21%) | 21 k | 2 |

Model choice moved the score far more than any setting: on the six tasks all three ran, GLM scored 0.23 to 0.27
in four runs, Gemma 0.03 to 0.07, gpt-oss 0.02 to 0.03. GLM costs 13 times Gemma per task, 98% cached, because
it reads ten times as much.

## 6. Score against cost

![Score against cost](https://raw.githubusercontent.com/srivathsanps/stampgate-ple/figures/score_cost.png)

Gemma 4 26B, full harness, at three caps, over 28 tasks (one GitHub runner was lost):
US$0.25 → 0.038 (US$0.23 spent per task), US$1 → 0.054 (US$0.66), US$3 → 0.058 (US$1.24). The step from US$1
to US$3 is +0.004 ± 0.014 for twice the spend: the curve is **flat from about US$0.66 per task**. The shipped
configuration scores 0.064 on these tasks for US$0.24, left of the whole curve: that is why it ships.

**Headroom.** The best of the four Gemma runs, task by task, gives 0.091, but choosing between runs needs a
grader the harness lacks, or ten rollouts a task to compare (VeriHarness). The large headroom is the model: on the public leaderboard, Gemini 4 Neon with the
organisers' sample harnesses scores 0.54 to 0.60 on these tasks. Reading like GLM 5.2 (18 M input tokens, 98%
cached), it would cost about US$6 a task.

## 7. Where our runs lose points, and limits

![Failure breakdown](https://raw.githubusercontent.com/srivathsanps/stampgate-ple/figures/failures.png)

(a) In the shipped run, 46% of the lost points are memos that missed expert items, 33% files the script checks
gave 0, 17% partial credit and 4% the one run with no file. (b) In the full run, 47% came from work that passed
every check the model wrote (the baseline's self-approval, 53%, now with checks the harness ran), 35% from runs
that never called `finish`, 18% from hand-ins after the gate's fourth refusal. The gate moved the failure from "claims it passed" to "proved it passed", and the proof tests the model's reading.

Limits. Gemini 4 Neon passes the kit's smoke, MCP and cancel
tests, but our trial refused a six-task Neon dev run (HTTP 403), so we report no Neon dev score. The kit flags
an RSA key in four artifacts: it sits in the Wiki.js database dump the task's own application ships. The
artifact run set the model to Gemma and the cap to US$1 through `submission.yaml`; the committed file declares
Neon and US$45, its only difference from the harness that made the artifacts.
