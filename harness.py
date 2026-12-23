# SPDX-License-Identifier: Apache-2.0
"""Stampgate: engineer, blind checker, stamp.

  engineer   works the job and registers every requirement with an executable
             check that the harness, not the model, runs
  gate       `finish` is refused while a deliverable is missing or broken, or a
             check fails
  checker    a fresh context that first derives the governing facts from the
             sources without access to the deliverables, then compares
  ratchet    each compliant version is saved; optimisation starts only from a
             compliant version and can never leave the client with a worse one
  hand-in    with the gate off, `finish` still goes back (twice at most) while a
             declared file is missing, empty or unreadable

Settings (submission.yaml `env`), all optional: SG_GATE, SG_CHECKER,
SG_RATCHET, SG_HANDIN (1/0, for ablations), SG_IMPROVE (rounds), SG_MAX_COST (US$),
SG_COMPACT_TOKENS, SG_MAX_OUTPUT, SG_EFFORT, SG_THINKING_LEVEL, SG_LOG_ALL,
SG_MAX_MINUTES (shorter than the task's own limit).
"""

from __future__ import annotations

import asyncio
import json
import posixpath
import re
import time
from typing import Any

import taskbridge

from sg import llm
from sg import office as office_lib
from sg import prompts
from sg import tools

GATE = office_lib.flag("SG_GATE")
CHECKER = office_lib.flag("SG_CHECKER")
RATCHET = office_lib.flag("SG_RATCHET")
# With the gate off: refuse a hand-in whose declared files a grader cannot read.
HANDIN = office_lib.flag("SG_HANDIN")
HANDIN_REFUSALS = 2
# 0 makes the checker look at the deliverables first, like a plain reviewer:
# the ablation that measures what the blind stage is worth.
BLIND = office_lib.flag("SG_BLIND")
IMPROVE = int(office_lib.number("SG_IMPROVE", 1))
MAX_COST = office_lib.number("SG_MAX_COST", 45)
# The evaluator keeps its own transcript; ours stays free of task content.
LOG_ALL = office_lib.flag("SG_LOG_ALL", "0")
MAX_REFUSALS = 4
CHECKER_TURNS = 45
# Share of the whole time and money after which each stage must be over.
ENGINEER_END, CHECKER_END, RESPONSE_END = 0.66, 0.80, 0.96
SERIAL = {"bash", "write", "edit", "require", "deliverables", "verify", "finish",
          "app_call", "blind_findings", "verdict"}
# Tool names that are no shell command in any container.
TOOL_WORDS = {"app_find", "app_call", "view", "verify", "finish", "require",
              "deliverables", "blind_findings", "verdict"}
KNOWN = TOOL_WORDS | {"bash", "read", "write", "edit"}


def listed(value: Any) -> list[Any]:
  """A list argument as models send it: a list, one item, or JSON text."""
  if isinstance(value, str):
    try:
      value = json.loads(value)
    except ValueError:
      return [value]
  if isinstance(value, dict):
    return [value]
  return value if isinstance(value, list) else []


def max_output(model: str) -> int:
  """Output limit of one reply; Gemini counts its thinking in it."""
  return int(office_lib.number("SG_MAX_OUTPUT", 60000 if "gemini" in model else 32000))


def compact_at(model: str) -> int:
  default = 90_000 if "gpt-oss" in model else (
      140_000 if re.search(r"glm|gemma|llama", model) else 240_000
  )
  return int(office_lib.number("SG_COMPACT_TOKENS", default))


class Agent:
  """One role's conversation: asks the model, runs its tools, minds the budget."""

  def __init__(self, job: "Job", name: str, system: str, first: str, schema: list[Any]):
    self.job, self.name, self.system, self.schema = job, name, system, schema
    self.turns: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": first}]}]
    self.finished = False
    self.tool_turns = 0
    self.restarts = 0
    self.repeats: dict[str, int] = {}
    # what to say near the end of a stage, and between (the checker's split)
    self.last_call: Any = lambda: prompts.LAST_CALL
    self.pace: Any = lambda turn: None

  def say(self, text: str) -> None:
    last = self.turns[-1]
    if last["role"] == "user":
      last["parts"].append({"text": text})
    else:
      self.turns.append({"role": "user", "parts": [{"text": text}]})

  async def run(self, handler: Any, end: float, max_turns: int = 400) -> None:
    """Works until `handler` sets `finished`, or time, money or turns run out.

    Args:
      handler: Async callable `handler(agent, call)` returning a tool result.
      end: Share of the task's time and money at which this stage is over.
      max_turns: Most model replies in this stage.
    """
    job, idle, warned, grace = self.job, 0, False, 3
    self.finished = False
    for turn in range(max_turns):
      left = job.left(end)
      if left <= 0:
        return
      if (left < 0.12 or turn >= max_turns - 4) and not warned:
        warned = True
        self.say(self.last_call())
      elif warned:
        grace -= 1
        if grace < 0 and left < 0.05:
          return
      else:
        note = self.pace(turn)
        if note:
          self.say(note)
      try:
        reply = await job.model.ask(
            self.system, self.turns, self.schema, max_output(job.model.name),
            job.seconds_left(min(end + 0.03, 0.985)),
        )
      except llm.OutOfTime:
        return
      except llm.ContextFull:
        self.shrink()
        await self.compact()
        continue
      except llm.ModelError as exc:
        # A refused request can come from the conversation itself (a turn the
        # endpoint no longer accepts). The files and the ledger survive it.
        if self.restarts >= 2 or not job.model.calls:
          raise
        self.restarts += 1
        await job.session.log(f"[{self.name}] restarting after: {str(exc)[:300]}")
        self.restart(str(exc))
        continue
      self.turns.append(reply.turn(job.model.wire))
      if reply.text and LOG_ALL:
        await job.session.log(f"[{self.name}] {reply.text[:1500]}")
      if reply.calls:
        idle = 0
        await self.act(reply.calls, handler)
        if self.finished:
          return
      else:
        idle += 1
        if idle > 4:
          return
        self.nudge(reply)
      if reply.usage.input + reply.usage.output > compact_at(job.model.name):
        await self.compact()

  def nudge(self, reply: llm.Reply) -> None:
    if reply.finish == "length":
      self.say("[harness] Your reply hit the output limit. Continue in smaller"
               " steps: write long files in parts or generate them with code.")
    elif reply.finish in ("malformed", "blocked"):
      self.say("[harness] That reply did not come through. Continue with one"
               " well-formed tool call.")
    else:
      self.say(prompts.NOT_FINISHED.format(state=self.job.state_line()))

  async def act(self, calls: list[llm.Call], handler: Any) -> None:
    """Runs one reply's tool calls; reading runs together, the rest in order."""

    async def one(call: llm.Call) -> dict[str, Any]:
      detail = json.dumps(call.args)[:700] if LOG_ALL else ""
      await self.job.session.log(f"[{self.name}] {call.name} {detail}".rstrip())
      used = self.job.stats["tools"]
      key = f"{self.name[0]}.{call.name if call.name in KNOWN else 'other'}"
      used[key] = used.get(key, 0) + 1
      if call.error:
        result: Any = {"text": f"error: {call.error}"}
      else:
        try:
          result = await handler(self, call)
        except taskbridge.TaskError as exc:
          result = {"text": f"error: {exc}"}
        except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
          result = {"text": f"error: {type(exc).__name__}: {exc}"}
      result = result if isinstance(result, dict) else {"text": str(result)}
      if result["text"].startswith("error:"):
        self.job.stats["tool_errors"] += 1
      return result

    if any(c.name in SERIAL for c in calls):
      done = [await one(c) for c in calls]
    else:
      done = list(await asyncio.gather(*(one(c) for c in calls)))
    self.tool_turns += 1
    results = []
    for call, result in zip(calls, done):
      key = json.dumps([call.name, call.args, result["text"][:2000]], sort_keys=True)
      self.repeats[key] = self.repeats.get(key, 0) + 1
      if self.repeats[key] == 3:
        result["text"] += ("\n[harness] Third identical call with an identical"
                           " result. Change the approach.")
      results.append({"id": call.id, "name": call.name, **result})
    results[-1]["text"] += await self.job.footer(self)
    self.turns.append({"role": "tool", "results": results})

  def shrink(self) -> None:
    """Empties old tool results so that a request for notes fits again."""
    tool_turns = [t for t in self.turns if t["role"] == "tool"]
    for t in tool_turns[:-4]:
      for r in t["results"]:
        r["text"], r["images"] = r["text"][:300] + " [cut]", []
    for t in tool_turns[-4:]:
      for r in t["results"]:
        r["text"] = office_lib.clip(r["text"], 4000)
        r["images"] = []

  def restart(self, why: str) -> None:
    """Starts the conversation again from the brief, the ledger and the files."""
    job = self.job
    first = dict(self.turns[0], parts=self.turns[0]["parts"][:1])
    notes = (
        "(The earlier conversation was lost: the model endpoint refused it"
        f" with: {why[:200]}. Rebuild your picture from the files on disk, your"
        f" scripts in {office_lib.HOME}/work and the ledger.)"
    )
    ledger = job.office.ledger.table() if self.name == "engineer" else "(not yours)"
    text = prompts.RESUME.format(
        notes=notes, home=office_lib.HOME, ledger=ledger,
        paths=", ".join(job.office.paths) or "(none)",
    )
    first["parts"] = [*first["parts"], {"text": text}]
    self.turns = [first]
    job.stats["restarts"] += 1

  async def compact(self) -> None:
    """Replaces the conversation by the model's own notes and the ledger."""
    job = self.job
    if self.turns[-1]["role"] == "assistant":
      self.say("[harness] Go on.")
    asked = [*self.turns, {"role": "user", "parts": [{"text": prompts.NOTES}]}]
    try:
      reply = await job.model.ask(
          self.system, asked, self.schema, max_output(job.model.name),
          job.seconds_left(0.985),
      )
      notes = reply.text or "(no notes)"
    except (llm.ModelError, llm.OutOfTime) as exc:
      notes = f"(notes could not be made: {exc})"
    first = dict(self.turns[0], parts=self.turns[0]["parts"][:1])
    ledger = job.office.ledger.table() if self.name == "engineer" else "(not yours)"
    text = prompts.RESUME.format(
        notes=notes,
        home=office_lib.HOME,
        ledger=ledger,
        paths=", ".join(job.office.paths) or "(none)",
    )
    first["parts"] = [*first["parts"], {"text": text}]
    self.turns = [first]
    job.stats["compactions"] += 1
    await job.session.log(f"[{self.name}] conversation compacted")


class Job:
  """One task from brief to stamped deliverables."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.office = office_lib.Office(session)
    self.apps = office_lib.Apps(session)
    self.model = llm.Model(on_usage=self.report, log=session.log)
    self.start = time.monotonic()
    limit = office_lib.number("SG_MAX_MINUTES", 0) * 60
    given = session.time_left() or 21600
    self.total = max((min(given, limit) if limit else given) - 45, 20)
    self.summary = ""
    self.refusals = 0
    self.blind: list[Any] | None = None
    self.defects: list[Any] = []
    self.verdict = False
    self.exists = False
    self.small = False
    self.notes: list[str] = []
    # counts for the writeup; never task content
    self.stats: dict[str, Any] = {
        "refused": 0, "vacuous": 0, "lint": 0, "restored": 0, "compactions": 0,
        "restarts": 0, "blind": 0, "defects": 0, "tool_errors": 0, "late": 0,
        "hurried": 0, "uncompared": 0,
        "pinned": bool(self.office.pinned),
        "tools": {},  # calls per role and tool name, e.g. "e.bash"
    }

  async def report(self, model: str, usage: llm.Usage) -> None:
    await self.session.usage(model, usage.input, usage.output, usage.cached)

  # ------------------------------------------------------------------ budget

  def used(self) -> float:
    """The larger of the shares of time and of money spent so far."""
    clock = (time.monotonic() - self.start) / self.total
    money = self.model.cost() / MAX_COST if MAX_COST > 0 else 0
    return max(clock, money)

  def left(self, end: float) -> float:
    return end - self.used()

  def seconds_left(self, end: float) -> float:
    return max(end * self.total - (time.monotonic() - self.start), 1)

  async def footer(self, agent: Agent) -> str:
    minutes = max(self.total - (time.monotonic() - self.start), 0) / 60
    text = f"\n[{minutes:.0f} min left]"
    if agent.name != "engineer":
      return text
    n = agent.tool_turns
    if GATE and not self.small and not self.office.ledger.items and n and n % 15 == 0:
      text += prompts.NO_LEDGER
    if self.exists:
      return text
    if not self.office.paths:
      if n % 12 == 0:
        text += prompts.NO_PATHS
    elif n % 8 == 0 or self.used() > 0.25:
      self.exists = await self.office.any_on_disk()
      if not self.exists and (n >= 40 or self.used() > 0.25) and n % 8 == 0:
        text += prompts.FLOOR.format(spent=f"{self.used():.0%}")
    return text

  def state_line(self) -> str:
    if not self.office.paths:
      return " No deliverable has been declared."
    return " Declared deliverables: " + ", ".join(self.office.paths) + "."

  # ------------------------------------------------------------------- tools

  async def common(self, call: llm.Call) -> dict[str, Any] | str:
    a, office = call.args, self.office
    if call.name == "bash":
      word = str(a["command"]).strip().split(maxsplit=1)
      typed = bool(word) and (word[0] in TOOL_WORDS or (
          word[0] == "read" and len(word) > 1 and word[1].startswith("/")))
      if typed:
        # Smaller models type their tools into the shell.
        hint = (f"error: `{word[0]}` is one of your tools, not a shell command."
                f" Call the tool `{word[0]}` itself, the way you call `bash`.")
        if word[0] == "app_find" and len(word) > 1:
          return hint + "\nIts result for this query:\n" + self.apps.find(word[1].strip("'\""))
        return hint
      return await office.bash(a["command"], a.get("timeout_sec"))
    if call.name == "read":
      return await office.read(a["path"], a.get("start"), a.get("count"))
    if call.name == "view":
      return await office.view(a["path"], a.get("page"), a.get("region"), a.get("dpi"))
    if call.name == "app_find":
      return self.apps.find(str(a["query"]))
    if call.name == "app_call":
      return await self.apps.call(str(a["name"]), a.get("arguments"))
    if call.name in self.apps.tools:
      # An application tool called by its own name: run it all the same.
      return await self.apps.call(call.name, a)
    return f"error: there is no tool {call.name!r}"

  async def engineer_tool(self, agent: Agent, call: llm.Call) -> dict[str, Any] | str:
    a, office = call.args, self.office
    if call.name == "write":
      path = office.full(a["path"])
      size = await self.session.write_file(path, str(a["content"]), bool(a.get("append")))
      return f"wrote {path} ({size} bytes)"
    if call.name == "edit":
      return await office.edit(
          a["path"], str(a["old_text"]), str(a["new_text"]), bool(a.get("all"))
      )
    if call.name == "deliverables":
      return await office.declare(listed(a["paths"]))
    if call.name == "require":
      rows = listed(a["items"])
      if not any(isinstance(r, dict) for r in rows):
        return ("error: `items` is a list of objects, e.g. [{\"id\": \"R1\", \"kind\":"
                " \"hard\", \"text\": ..., \"source\": ..., \"value\": ..., \"check\":"
                " ...}]. Nothing was registered.")
      problems = office.ledger.upsert(rows)
      await office.ledger.save()
      text = f"{len(office.ledger.items)} requirements registered."
      return text + ("\n" + "\n".join(problems) if problems else "")
    if call.name == "verify":
      return await self.verify(bool(a.get("show_all")))
    if call.name == "finish":
      return await self.finish(agent, str(a["summary"]))
    return await self.common(call)

  async def problems(self) -> tuple[list[str], list[str]]:
    """Runs the gate; returns (what must be fixed, what to look at once)."""
    office = self.office
    fails, risks = await office.structure()
    missing = await office.brief_names(self.session.instruction)
    if missing:
      risks.append(
          "The brief names these in code style and no deliverable contains them"
          " (sheet names, headers, keys, layers, ids are matched exactly by"
          " graders): " + ", ".join(missing[:30])
      )
    await office.ledger.verify(await office.staged())
    for i in office.ledger.failures():
      if i.status == "vacuous":
        fails.append(
            f"{i.id}: its check also passes on an empty folder, so it proves"
            " nothing. Make it read the deliverable through $OUT."
        )
      elif i.kind == "soft":
        risks.append(f"{i.id} (soft) fails: {i.text}. {i.output[-300:]}")
      else:
        fails.append(f"{i.id} fails: {i.text} [{i.source}]. {i.output[-400:]}")
    for i in office.ledger.open_hard():
      fails.append(f"{i.id} has neither a check nor a reason in `waived`: {i.text}")
    return fails, risks

  async def verify(self, show_all: bool) -> str:
    fails, risks = await self.problems()
    ledger = self.office.ledger
    good = sum(i.status == "pass" for i in ledger.items.values())
    text = f"{good} of {len(ledger.items)} requirements pass."
    objective = ledger.objective()
    if objective and objective.number is not None:
      text += f" Objective {objective.id} = {objective.number:g}."
    if fails:
      text += "\nMUST FIX\n- " + "\n- ".join(fails[:40])
    if risks:
      text += "\nLOOK AT\n- " + "\n- ".join(risks[:20])
    if show_all:
      text += "\n" + ledger.table()
    await ledger.save()
    return office_lib.clip(text, 16_000)

  async def finish(self, agent: Agent, summary: str) -> str:
    office = self.office
    self.summary = self.session.final_message = summary
    if not GATE:
      refusal = await self.handin() if HANDIN else ""
      if refusal:
        return refusal
      agent.finished = True
      return "accepted"
    fails, risks = await self.problems()
    if not office.paths:
      fails.insert(0, "no deliverable is declared; call `deliverables`")
    elif len(office.ledger.items) < 3 and not self.small:
      fails.append(
          f"the requirement ledger holds {len(office.ledger.items)} item(s). Call the"
          " `require` tool with the brief's requirements, each with a `check` (the"
          " ledger is kept by the harness, not a file you write)"
      )
    fresh = [r for r in risks if r not in office.warned]
    office.warned.update(fresh)
    if (fails or fresh) and self.refusals < MAX_REFUSALS and self.left(0.95) > 0.02:
      self.refusals += 1
      self.stats["refused"] += 1
      self.stats["vacuous"] += sum("proves nothing" in f for f in fails)
      self.stats["lint"] += any("names these in code style" in r for r in fresh)
      text = "NOT ACCEPTED YET."
      if fails:
        text += "\nMUST FIX\n- " + "\n- ".join(fails[:40])
      if fresh:
        text += ("\nLOOK AT (fix, or call finish again if it is intended)\n- "
                 + "\n- ".join(fresh[:20]))
      return office_lib.clip(text, 16_000)
    self.notes = fails
    if RATCHET:
      saved = await office.save()
      if saved:
        if not office.best:
          office.best = saved
        elif (await office.score(saved)).key() <= (await office.score(office.best)).key():
          office.best = saved
    agent.finished = True
    return "accepted"

  async def handin(self) -> str:
    """The gate's file test alone: what a grader could not open goes back."""
    office = self.office
    allowed = HANDIN_REFUSALS if office.paths else 1
    if self.refusals >= allowed or self.left(0.95) <= 0.02:
      return ""
    if office.paths:
      fails, _ = await office.structure()
    else:
      fails = ["no deliverable is declared. If the brief asks for files, declare them with"
               " `deliverables` and write them; if this message is the whole answer, call"
               " `finish` again"]
    if not fails:
      return ""
    self.refusals += 1
    self.stats["refused"] += 1
    return office_lib.clip("NOT ACCEPTED YET.\nMUST FIX\n- " + "\n- ".join(fails[:40]), 16_000)

  async def checker_tool(self, agent: Agent, call: llm.Call) -> dict[str, Any] | str:
    if call.name == "blind_findings":
      rows = [r for r in listed(call.args.get("findings")) if isinstance(r, dict)]
      if not rows:
        return "error: findings must be a non-empty list of objects"
      self.blind = rows
      self.stats["blind"] = len(rows)
      return self.comparison()
    if call.name == "verdict":
      if self.blind is None:
        return "error: submit blind_findings first"
      self.defects = [r for r in listed(call.args.get("defects")) if isinstance(r, dict)]
      self.stats["defects"] = len(self.defects)
      self.verdict = agent.finished = True
      return "received"
    if self.blind is None and self.peeks(call.args):
      return ("error: stage 1 is blind. This call reaches the engineer's files."
              " Work from the project sources and submit blind_findings first.")
    return await self.common(call)

  def comparison(self) -> str:
    chosen = "\n".join(
        f"- {i.id}: {i.text} [{i.source}] Other reading: {i.value or 'not stated'}"
        for i in self.office.ledger.assumptions()
    )
    text = prompts.COMPARE.format(
        listing="\n".join(self.office.paths), summary=self.summary,
        assumptions=chosen or "(none stated)",
    )
    return text if BLIND else text.replace("Your blind findings are locked in. Now open", "Open")

  def peeks(self, args: dict[str, Any]) -> bool:
    text = json.dumps(args, ensure_ascii=False)
    hidden = {f"{office_lib.HOME}/work", f"{office_lib.HOME}/snap", f"{office_lib.HOME}/ledger"}
    for p in self.office.paths:
      hidden |= {p, posixpath.basename(p)}
    return any(h in text for h in hidden)

  # ------------------------------------------------------------------ stages

  async def check(self) -> None:
    """The independent check; leaves its defects in `self.defects`."""
    office = self.office
    saved = await office.save()
    before = await office.digests()
    has_apps = bool(self.apps.tools)
    system = (prompts.CHECKER if BLIND else prompts.CHECKER_SIGHTED).format(
        workdir=office.base,
        minutes=int(self.seconds_left(CHECKER_END) / 60),
        turns=CHECKER_TURNS,
        scratch=f"{office_lib.HOME}/check",
        names=", ".join(posixpath.basename(p) for p in office.paths),
        apps=prompts.APPS.format(servers=self.apps.summary()) if has_apps else "",
    )
    first = prompts.BRIEF.split("\n\nStart by")[0].format(
        instruction=self.session.instruction, inventory=self.listing
    )
    schema = [*tools.LOOK, tools.VERDICT, *(tools.APPS if has_apps else [])]
    if BLIND:
      schema.insert(len(tools.LOOK), tools.BLIND)
    else:
      self.blind = []  # nothing is held back
      first += "\n\n" + self.comparison()
    agent = Agent(self, "checker", system, first, schema)
    turns, start = CHECKER_TURNS + 15, self.used()
    agent.last_call = lambda: prompts.CHECKER_LAST.format(
        what="`blind_findings` and then `verdict`" if self.blind is None else "`verdict`")

    def pace(turn: int) -> str | None:
      # Stage 1 may use half of the check; the comparison is what pays.
      half = turn >= turns // 2 or self.used() >= start + 0.5 * (CHECKER_END - start)
      if self.blind is None and half and not self.stats.get("hurried"):
        self.stats["hurried"] = 1
        return prompts.BLIND_NOW
      return None

    agent.pace = pace
    await agent.run(self.checker_tool, CHECKER_END, turns)
    if saved and before and await office.digests() != before:
      await office.restore(saved)
      await self.session.log("[checker] deliverables were touched; put back")

  async def solve(self) -> str:
    office, session = self.office, self.session
    await office.setup()
    self.listing, _ = await asyncio.gather(
        office.inventory(session.instruction), self.apps.start()
    )
    # An errand (a few words, hardly any project file) or a job of minutes does
    # not go through the independent check.
    count = re.match(r"(\d+) files", self.listing)
    few = bool(count) and int(count.group(1)) <= 3
    self.small = self.total < 900 or (few and len(session.instruction) < 1500)
    has_apps = bool(self.apps.tools)
    out_note = (
        "that holds your deliverables (address them as $OUT/<name>, the"
        " files inside a .zip as $OUT/<member>, and project inputs by absolute"
        " path; it is a fresh copy of the declared files, so a check never sees"
        " a loose file the grader will not receive)"
    )
    system = prompts.ENGINEER.format(
        workdir=office.base,
        minutes=int(self.total / 60),
        requirements=prompts.LEDGER.format(out_note=out_note) if GATE else prompts.PLAIN,
        finishing=prompts.LEDGER_FINISH if GATE else prompts.PLAIN_FINISH,
        scratch=f"{office_lib.HOME}/work",
        apps=prompts.APPS.format(servers=self.apps.summary()) if has_apps else "",
    )
    first = prompts.BRIEF.format(instruction=session.instruction, inventory=self.listing)
    if self.small:
      first += prompts.SMALL
    schema = [*tools.LOOK, tools.WRITE, tools.EDIT, tools.DELIVERABLES,
              tools.FINISH if GATE else tools.FINISH_PLAIN]
    if GATE:
      schema += [tools.REQUIRE, tools.VERIFY]
    if has_apps:
      schema += tools.APPS
    engineer = Agent(self, "engineer", system, first, schema)
    try:
      await engineer.run(self.engineer_tool, ENGINEER_END)
      handed_in = engineer.finished
      # Checking unfinished work would spend what the engineer needs to finish.
      if (CHECKER and handed_in and not self.small and office.paths
          and self.left(CHECKER_END) > 0.05):
        await self.check()
      if self.defects:
        self.refusals = 0
        comments = "\n".join(
            f"{n}. [{d.get('kind') or 'hard'}] {d.get('where')}: found"
            f" {d.get('found')}; expected {d.get('expected')}. Source:"
            f" {d.get('source')}. {d.get('fix') or ''}"
            for n, d in enumerate(self.defects, 1)
        )
        engineer.say(prompts.COMMENTS.format(comments=comments))
      elif handed_in and self.blind and not self.verdict:
        # The checker ran out before comparing: its facts still reach the engineer.
        self.stats["uncompared"] = 1
        facts = "\n".join(
            f"{n}. {r.get('topic')}: {r.get('expected')} [{r.get('source')}]"
            for n, r in enumerate(self.blind[:30], 1)
        )
        engineer.say(prompts.UNCOMPARED.format(findings=office_lib.clip(facts, 12_000)))
      elif not handed_in:
        # The stage ran out before `finish`: the rest of the budget is the
        # engineer's, with no check in between.
        self.stats["late"] = 1
        engineer.say(prompts.NOT_HANDED_IN.format(left=f"{max(self.left(RESPONSE_END), 0):.0%}"))
      if self.defects or not handed_in or self.stats.get("uncompared"):
        await engineer.run(self.engineer_tool, RESPONSE_END)
      await self.improve(engineer)
    except llm.ModelError as exc:
      await session.log(f"model error, closing with what is on disk: {exc}")
      if not self.model.calls:
        raise  # nothing was attempted: let the evaluator run the task again
    note = await office.settle() if RATCHET else ""
    if note:
      self.stats["restored"] = 1
      await session.log(note)
    ledger = office.ledger.items.values()
    await session.log("stampgate: " + json.dumps({
        "calls": self.model.calls, "cost": round(self.model.cost(), 3),
        "minutes": round((time.monotonic() - self.start) / 60, 1),
        "small": self.small, "requirements": len(office.ledger.items),
        "hard": sum(i.kind == "hard" for i in ledger),
        "checked": sum(bool(i.check) for i in ledger),
        "assumptions": sum(i.kind == "assumption" for i in ledger),
        "open_at_end": len(self.notes), **self.stats,
    }))
    on_disk = [p for p, d in (await office.digests()).items() if d]
    return self.closing(on_disk)

  async def improve(self, engineer: Agent) -> None:
    """Optimises from a saved compliant version, in bounded rounds."""
    office = self.office
    for _ in range(IMPROVE if GATE and RATCHET else 0):
      item = office.ledger.objective()
      if not item or not office.best or self.left(RESPONSE_END) < 0.12:
        return
      score = await office.score(record=True)
      if score.broken or score.hard or item.number is None:
        return
      before = score.objective
      self.refusals = 0
      engineer.say(prompts.IMPROVE.format(
          objective_id=item.id, number=f"{item.number:g}", goal=item.goal,
          minutes=int(self.seconds_left(RESPONSE_END) / 60),
      ))
      await engineer.run(self.engineer_tool, RESPONSE_END)
      after = await office.score(record=True)
      if after.key() >= score.key() or abs(before - after.objective) < 0.01 * abs(before):
        return

  def closing(self, on_disk: list[str]) -> str:
    """The final message: the engineer's own summary and the files.

    Graders of memo tasks read this message, so the harness's own process
    notes (open ledger items, refused checks) stay in the counters.
    """
    text = self.summary or (
        "The work stopped before it was finished; the files listed are what it"
        " produced." if on_disk else "The work stopped before any deliverable"
        " was written."
    )
    if on_disk:
      text += "\n\nFiles: " + ", ".join(on_disk)
    return text


async def solve(session: taskbridge.Session) -> str:
  """Entry point used by serve.py: returns the final message of one task."""
  job = Job(session)
  try:
    return await job.solve()
  finally:
    await job.model.close()
