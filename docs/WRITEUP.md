<!-- DRAFT for the Kaggle Writeup (limit 2,000 words). Every [FILL] needs a number
from your own runs. Do not submit while one is left. Baseline figures are measured
from the organisers' published template and can be recomputed. -->

**Repository:** [FILL: GitHub URL]  **Commit:** [FILL: 40-character SHA]
**Stage 2 model:** google-cloud/gemini-4-neon. **Artifacts generated with:** [FILL model]. **Dev judge:** [FILL model].

# Stampgate: agents approve their own mistakes, so we stopped asking them

**Headline.** In the organisers' published baseline, half of the runs said that their own validator had passed. Those runs lost 53% of all the points that were lost. Stampgate moves the decision "this is done" from the model to the harness, and moves checking to a context that has not seen the work. On the 29 dev tasks this changed the mean score from [FILL: same model, everything off] to [FILL: full harness] at [FILL] US$ per task.

## 1. What goes wrong

We started with the 29 runs that ship with the submission template (Pi on Claude Opus 5.5, mean 0.491) and read every closing message.

![Baseline failures](figures/baseline_failures.png)

- **Self-approval (14 tasks, 53% of lost points).** The agent wrote a validator, the validator passed, the grader disagreed. Mean score 0.44, against 0.62 for the 13 runs that delivered without such a claim. The two groups contain different kinds of tasks, so this is not a causal estimate. It does show that a passing self-check carries little information: those scores run from 0.00 to 1.00. In both pipe-routing tasks the agent reported zero clashes and scored 0.
- **No file (2 tasks, 14%).** One run optimised a foundation programme down to about $450,000 and never wrote the submission. Another stopped after 22 steps with the sentence "Let me check API access."
- **Unreadable file (1 task, 4%).** A cable study was delivered with 383 formula cells that hold no computed value. A program that reads values sees them as empty.

Opening every delivered file found only that one broken workbook. The other 26 deliveries were structurally sound and wrong in substance. Better file checks alone cannot fix this benchmark.

The scoring makes it sharper. Design tasks score `0.4 p + 0.6 G O'`, where one broken hard constraint sets `G = 0`. The PLE paper reports that its best configuration meets 91% of constraints, but only 41% of its designs meet all the hard ones. The last few constraints are worth more than the first ninety percent.

## 2. The harness

![Architecture](figures/architecture.png)

Engineering offices solved this problem long ago: the person who did the calculation does not approve it.

**The engineer** works in a normal tool loop, with one extra duty. Each requirement goes into a ledger when it is read, with its source, its value and a shell command that proves it on the delivered files.

**Evidence, not claims.** The harness runs those commands itself, again after every change. It also runs each one on an empty folder. A check that passes there proves nothing and is refused. This negative control is cheap and needs no model.

**The blind checker** is a fresh context with the brief and the project files. While the deliverables are locked, it works out which documents govern, the binding limits and the expected results. Only then may it compare. It also settles the readings that the engineer had to choose. Its comments are advice: the engineer must open the cited source and may rebut.

**The brief, checked by machine.** Graders match sheet names, column headers, keys and layer names exactly. The harness collects every name that the brief writes in code style and searches the delivered files for it, inside archives and workbooks too. Paths and input file names are left out. A missing name comes back once as a warning; the engineer fixes it or confirms that it does not belong in the file.

**The folder the brief names.** In 13 of the 29 dev briefs, the brief names a working folder below the container's own and the one file to hand in (`…/output/submission.zip`). Our first real run resolved `output/submission.zip` against the container's folder and wrote to a path that no grader reads. The organisers' graders already accept a doubled path (`/filesystem/filesystem/…`) for four tasks, a trace of the same slip by earlier agents. Stampgate now resolves relative paths, shell commands and prompts against the folder the brief names, and declares the named file before the model starts, so the gate tests the file that is graded.

**The ratchet.** An accepted version is saved. If the brief asks for the cheapest or smallest design, optimisation starts only now. Because checks address the files through a variable, the same ledger can score any saved version, and the best one ships.

**Failures that do not end the job.** A refused model request restarts the conversation from the brief, the ledger and the files on disk, and the run continues. The baseline lost a whole task when its agent stopped mid-sentence. Here, only `finish` ends a job, and a deadline ends it with a clean hand-in.

## 3. One task, next to a licensed engineer

[FILL: choose a dev task from your own runs. Suggested: a task with a hard-constraint gate where the checker changed the outcome. Cover: what a licensed engineer does first, what the agent did first, the governing document, the drawing or clause that decided it, the checker's blind finding, the correction, and the score with and without the checker. Quote the ledger row.]

| Step | Licensed engineer | Stampgate | Held up? |
|---|---|---|---|
| Establish governing documents | Transmittal, revision block | [FILL] | [FILL] |
| Read the critical drawing | Scales and callouts, twice | [FILL] | [FILL] |
| Apply the clause | Edition, load basis, footnotes | [FILL] | [FILL] |
| Check | A second engineer | Blind checker | [FILL] |

## 4. What each part is worth

| Configuration | Mean score | US$ per task | Tasks |
|---|---|---|---|
| Everything off | [FILL] | [FILL] | [FILL] |
| + ledger and gate | [FILL] | [FILL] | [FILL] |
| + ratchet and improvement | [FILL] | [FILL] | [FILL] |
| + blind checker (full) | [FILL] | [FILL] | [FILL] |

The paper finds that a single task varies by 15 points between runs, so differences on few tasks mean little. [FILL: number of repeats, and which differences exceed the spread.]

**What failed.** The first full harness lost to its own ablation. On six dev tasks with GLM 5.2 and a US$6 cap per task, everything off scored 0.262 and the full harness 0.229. The counters showed why. In two tasks the engineer had not called `finish` when its share of the budget ran out, and the checker started on unfinished work and spent what the engineer needed: one of them shipped a half-done file (0.114 against 0.269). In three tasks the checker submitted its blind findings and then ran out of turns before it compared anything. Three changes followed. The checker now runs only on work that was handed in; it is told to lock its blind findings at half its share; and blind findings that were never compared go to the engineer as facts to check. [FILL: rerun result with these changes.]

## 5. Other models

| Model | Everything off | Full | US$ per task (full) |
|---|---|---|---|
| [FILL model A] | [FILL] | [FILL] | [FILL] |
| [FILL model B] | [FILL] | [FILL] | [FILL] |

[FILL: which parts help every model, which help only one.]

## 6. Score against cost

![Score against cost](figures/score_cost.png)

[FILL: where the curve flattens and the remaining headroom.] Costs use the organisers' fixed price table.

## 7. Limits

The checker is the same model as the engineer, so it can share a misreading that comes from the model and not from the context. A ledger is only as complete as the reading behind it. [FILL: failure breakdown of your own runs, figure `failures.png`.]
