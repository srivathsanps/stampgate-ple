# SPDX-License-Identifier: Apache-2.0
"""The requirement ledger: every requirement carries a check the harness runs.

A model's sentence "all checks pass" is not evidence. Evidence here is a shell
command that the harness itself runs against the files on disk:

  positive run   OUT=<deliverable folder>  must exit 0
  negative run   OUT=<an empty folder>     must not exit 0

A check that also passes with no deliverable proves nothing and is refused.
Because a check reaches the files only through $OUT, the same ledger can score
any saved version of the deliverable, which is what the ratchet relies on.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import math
import os
import re
import shlex
from typing import Any

HOME = os.environ.get("SG_HOME", "/tmp/.sg")
VOID = f"{HOME}/void"
KINDS = ("hard", "soft", "objective", "assumption")


@dataclasses.dataclass
class Item:
  id: str
  text: str
  kind: str = "hard"
  source: str = ""
  value: str = ""
  check: str = ""
  goal: str = "min"  # for an objective: min or max
  waived: str = ""
  status: str = "open"  # open | pass | fail | vacuous
  output: str = ""
  number: float | None = None
  control: str = ""  # the check text whose negative run was done
  vacuous: bool = False


@dataclasses.dataclass
class Score:
  """How good one saved version is; lower sorts better."""

  broken: int = 0
  hard: int = 0
  soft: int = 0
  objective: float = 0.0

  def key(self) -> tuple[float, ...]:
    return (self.broken, self.hard, self.soft, self.objective)


class Ledger:
  """Holds the items and runs their checks in the task container."""

  def __init__(self, session: Any, parallel: int = 4):
    self.session = session
    self.items: dict[str, Item] = {}
    self.version = 0
    self._slots = asyncio.Semaphore(parallel)

  def upsert(self, rows: list[Any]) -> list[str]:
    """Adds or updates items; returns the problems found in the input."""
    problems = []
    for n, row in enumerate(rows):
      if not isinstance(row, dict) or not str(row.get("id") or "").strip():
        problems.append(f"item {n}: needs an id")
        continue
      ident = str(row["id"]).strip()[:40]
      item = self.items.get(ident) or Item(ident, "")
      for field in ("text", "source", "value", "check", "waived"):
        if row.get(field) is not None:
          setattr(item, field, str(row[field]).strip())
      kind = str(row.get("kind") or item.kind).lower()
      item.kind = kind if kind in KINDS else "hard"
      item.goal = "max" if str(row.get("goal") or item.goal) == "max" else "min"
      if not item.text:
        problems.append(f"{ident}: needs text")
        continue
      if item.kind == "objective":
        for other in [i for i in self.items.values() if i.kind == "objective"]:
          if other.id != ident:
            problems.append(f"{ident}: {other.id} is already the objective")
            item.kind = "soft"
      item.status, item.output = "open", ""
      self.items[ident] = item
      self.version += 1
    return problems

  def objective(self) -> Item | None:
    return next((i for i in self.items.values() if i.kind == "objective"), None)

  async def _exec(self, item: Item, out: str) -> tuple[int, str]:
    command = f"export OUT={shlex.quote(out)}\n{item.check}"
    async with self._slots:
      result = await self.session.exec(command, 180)
    if result.get("timed_out"):
      return 124, "the check ran longer than 180 s"
    return int(result.get("exit_code") or 0), str(result.get("output") or "")

  async def _run(self, item: Item, out: str, record: bool) -> tuple[str, float]:
    code, output = await self._exec(item, out)
    status, number = ("pass" if code == 0 else "fail"), math.inf
    if item.kind == "objective" and code == 0:
      found = re.findall(r"-?\d[\d,]*\.?\d*(?:[eE][-+]?\d+)?", output)
      if found:
        number = float(found[-1].replace(",", ""))
      else:
        status, output = "fail", "an objective's check must print a number"
    if record and item.control != item.check:
      control, _ = await self._exec(item, VOID)
      item.control, item.vacuous = item.check, control == 0
    if item.vacuous:
      status = "vacuous"
    if record:
      item.status, item.output = status, output[-600:].strip()
      item.number = number if math.isfinite(number) else None
    return status, number

  async def verify(self, out: str, record: bool = True) -> Score:
    """Runs every check with $OUT = `out`; returns the score of that version."""
    items = [
        i
        for i in self.items.values()
        if i.check and not i.waived and i.kind != "assumption"
    ]
    done = await asyncio.gather(*(self._run(i, out, record) for i in items))
    score = Score()
    for item, (status, number) in zip(items, done):
      if item.kind == "objective":
        worst = math.inf
        good = number if item.goal == "min" else -number
        score.objective = good if status == "pass" else worst
      elif status != "pass":
        if item.kind == "hard":
          score.hard += 1
        else:
          score.soft += 1
    return score

  def open_hard(self) -> list[Item]:
    """Hard items nobody can verify yet: no check and no stated reason."""
    return [
        i
        for i in self.items.values()
        if i.kind == "hard" and not i.check and not i.waived
    ]

  def assumptions(self) -> list[Item]:
    return [i for i in self.items.values() if i.kind == "assumption"]

  def failures(self) -> list[Item]:
    return [
        i
        for i in self.items.values()
        if i.check and not i.waived and i.status in ("fail", "vacuous")
        and i.kind != "assumption"
    ]

  def table(self, limit: int = 12000) -> str:
    """Compact text of the ledger for the model."""
    rows = []
    for i in self.items.values():
      state = f"waived: {i.waived}" if i.waived else (
          "" if i.kind == "assumption" else i.status if i.check else "NO CHECK"
      )
      value = f" = {i.value}" if i.value else ""
      rows.append(f"{i.id} [{i.kind}] {state} | {i.text}{value} | {i.source}")
    text = "\n".join(rows) or "(empty)"
    return text if len(text) <= limit else text[:limit] + "\n[cut]"

  async def save(self) -> None:
    rows = [
        {k: getattr(i, k) for k in ("id", "kind", "text", "value", "source",
                                    "check", "status", "waived", "output")}
        for i in self.items.values()
    ]
    await self.session.write_file(
        f"{HOME}/ledger.json", json.dumps(rows, indent=1, ensure_ascii=False)
    )
