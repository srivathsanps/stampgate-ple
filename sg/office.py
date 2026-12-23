# SPDX-License-Identifier: Apache-2.0
"""Everything the harness itself does inside the task container.

Reading and rendering project files, testing deliverables for structural
defects, saving versions, and putting the best version back (the ratchet).
"""

from __future__ import annotations

import base64
import json
import os
import pathlib
import posixpath
import re
import shlex
from typing import Any

import taskbridge

from sg import ledger as ledger_lib

HOME = ledger_lib.HOME
PROBE = pathlib.Path(__file__).with_name("probe.py")
CLIP = 30_000  # characters of one tool result
SNAP_LIMIT_MB = 400


def clip(text: str, limit: int = CLIP) -> str:
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  cut = len(text) - limit
  return f"{text[:head]}\n[... {cut} characters cut ...]\n{text[-(limit - head):]}"


class Office:
  """The task container, the declared deliverables and their saved versions."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.ledger = ledger_lib.Ledger(session)
    # Briefs often name a working folder below the container's own one, and
    # the file to hand in; relative paths mean that folder, as the brief says.
    workdir, deliverable = stated(session.instruction or "", session.workdir)
    self.base = workdir or session.workdir
    self.pinned = [deliverable] if deliverable else []
    self.paths: list[str] = list(self.pinned)
    self.python = "python3"
    self.snaps: list[str] = []
    self.best = ""  # the saved version to return to
    self.warned: set[str] = set()
    self._count = 0

  # ---------------------------------------------------------------- plumbing

  async def sh(self, command: str, timeout: int = 120) -> tuple[int, str]:
    r = await self.session.exec(command, timeout)
    code = 124 if r.get("timed_out") else int(r.get("exit_code") or 0)
    return code, str(r.get("output") or "")

  async def setup(self) -> None:
    await self.session.write_file(f"{HOME}/probe.py", PROBE.read_bytes())
    await self.sh(f"mkdir -p {HOME}/void {HOME}/snap {HOME}/work {HOME}/check")
    for name in ("python3", "python", "/usr/bin/python3"):
      code, _ = await self.sh(f"{name} -c 'import zipfile'", 60)
      if code == 0:
        self.python = name
        return
    self.python = ""

  async def probe(self, *args: Any, timeout: int = 200) -> tuple[int, str]:
    if not self.python:
      return 127, "python3 is not available in this container; use bash"
    words = " ".join(shlex.quote(str(a)) for a in args)
    # A script imports from its own folder first, never from the project folder.
    return await self.sh(f"{self.python} {HOME}/probe.py {words}", timeout)

  async def inventory(self, instruction: str) -> str:
    """Lists the project files under the working directory and named folders."""
    roots = [self.session.workdir]
    for path in re.findall(r"(?<![\w.])/[A-Za-z][\w./-]+", instruction):
      path = path.rstrip("./")
      top = "/".join(path.split("/")[:3])
      if top not in ("/usr/bin", "/tmp") and not path.startswith(("/usr", "/etc")):
        roots.append(top)
    keep: list[str] = []
    for root in sorted({posixpath.normpath(r) for r in roots}, key=len):
      if not any(root == k or root.startswith(k.rstrip("/") + "/") for k in keep):
        keep.append(root)
    if "/" in keep:
      keep = ["/app"]
    _, text = await self.probe("inventory", *keep)
    return clip(text, 16_000)

  # ------------------------------------------------------------ deliverables

  @property
  def out(self) -> str:
    """The folder a check sees as $OUT."""
    parents = [posixpath.dirname(p) for p in self.paths]
    return posixpath.commonpath(parents) if parents else HOME + "/void"

  async def declare(self, paths: list[Any]) -> str:
    good, notes = list(self.pinned), []
    for p in paths:
      p = str(p).strip()
      if not p:
        continue
      p = self.full(p)
      code, n = await self.sh(
          f"[ -d {shlex.quote(p)} ] && find {shlex.quote(p)} -type f | head -400 | wc -l"
      )
      if p.count("/") < 2 or (code == 0 and int(n.strip() or 0) >= 400):
        notes.append(f"{p} is not specific enough: name the files themselves")
      elif p not in good:
        good.append(p)
    if good:
      if good != self.paths:
        self.snaps, self.best = [], ""
      self.paths = good
    listing = "\n".join(self.paths) or "(none)"
    text = (f"Declared:\n{listing}\nChecks see $OUT: a fresh copy of these files as"
            f" they sit under {self.out}, each .zip also unpacked beside itself"
            " (what a grader receives)")
    if self.pinned:
      text += f"\n{self.pinned[0]} is the file the brief asks for; it stays declared."
    return text + ("\n" + "\n".join(notes) if notes else "")

  async def staged(self, base: str = "") -> str:
    """The folder a check sees as $OUT for one version: what a grader receives,
    each declared file at its place and a .zip also unpacked beside itself."""
    plain = base + self.out
    if not self.paths or not self.python:
      return plain
    dest = f"{HOME}/view/{posixpath.basename(base) if base else 'live'}"
    code, text = await self.probe(
        "stage", dest, plain, *(base + p for p in self.paths), timeout=300
    )
    lines = text.strip().splitlines()
    return dest if code == 0 and lines and lines[-1] == "staged" else plain

  async def digests(self) -> dict[str, str | None]:
    if not self.paths:
      return {}
    _, text = await self.probe("digest", *self.paths)
    try:
      return json.loads(text.strip().splitlines()[-1])
    except (ValueError, IndexError):
      return {}

  async def any_on_disk(self) -> bool:
    tests = " || ".join(f"[ -e {shlex.quote(p)} ]" for p in self.paths)
    return bool(tests) and (await self.sh(tests))[0] == 0

  async def structure(self, base: str = "") -> tuple[list[str], list[str]]:
    """Returns (defects that break a reader, risks) of a version on disk."""
    if not self.paths:
      return [], []
    code, text = await self.probe("gate", *(base + p for p in self.paths))
    if not self.python:
      missing = [
          p for p in self.paths
          if (await self.sh(f"[ -s {shlex.quote(base + p)} ]"))[0]
      ]
      return [f"{p} does not exist or is empty" for p in missing], []
    try:
      rows = json.loads(text.strip().splitlines()[-1])
    except (ValueError, IndexError):
      return [], [f"the structure test did not run (exit {code}): {text[-300:]}"]
    fails = [m for s, m in rows if s == "fail"]
    return fails, [m for s, m in rows if s == "warn"]

  async def brief_names(self, instruction: str) -> list[str]:
    """Names the brief sets in code style that no deliverable contains."""
    wanted = brief_names(instruction, self.paths)
    if not wanted or not self.paths or not self.python:
      return []
    listing = f"{HOME}/work/brief_names.json"
    await self.session.write_file(listing, json.dumps(wanted))
    code, text = await self.probe("names", listing, *self.paths)
    try:
      return json.loads(text.strip().splitlines()[-1]) if code == 0 else []
    except (ValueError, IndexError):
      return []

  # ----------------------------------------------------------------- ratchet

  async def score(self, base: str = "", record: bool = False):
    """Scores a version (the live files, or a saved one) on today's ledger."""
    broken, _ = await self.structure(base)
    result = await self.ledger.verify(await self.staged(base), record)
    result.broken = len(broken)
    return result

  async def save(self) -> str:
    """Copies the deliverables aside; returns the saved version's folder."""
    if not self.paths:
      return ""
    names = " ".join(shlex.quote(p) for p in self.paths)
    _, size = await self.sh(f"du -scm {names} 2>/dev/null | tail -1 | cut -f1")
    if not size.strip().isdigit() or int(size) > SNAP_LIMIT_MB:
      return ""
    self._count += 1
    folder = f"{HOME}/snap/{self._count}"
    commands = [f"mkdir -p {folder}"]
    for p in self.paths:
      q, parent = shlex.quote(p), shlex.quote(folder + posixpath.dirname(p))
      commands.append(f"if [ -e {q} ]; then mkdir -p {parent} && cp -a {q} {parent}/; fi")
    code, _ = await self.sh(" && ".join(commands), 300)
    if code:
      return ""
    self.snaps.append(folder)
    return folder

  async def restore(self, folder: str) -> bool:
    """Puts a saved version back, replacing the live deliverables."""
    if not folder:
      return False
    commands = ["set -e"]
    for p in self.paths:
      q, saved = shlex.quote(p), shlex.quote(folder + p)
      parent = shlex.quote(posixpath.dirname(p))
      # copy first, swap after: an interrupted restore never loses the file
      commands.append(
          f"if [ -e {saved} ]; then mkdir -p {parent}; rm -rf {q}.sgnew; "
          f"cp -a {saved} {q}.sgnew; rm -rf {q}; mv {q}.sgnew {q}; fi"
      )
    return (await self.sh("\n".join(commands), 300))[0] == 0

  async def settle(self) -> str:
    """Keeps the better of the live files and the best saved version."""
    if not self.best:
      return ""
    live = await self.score()
    saved = await self.score(self.best)
    if saved.key() < live.key():
      if await self.restore(self.best):
        return (
            "The harness returned to the saved version: the later one was"
            f" worse (saved {saved.key()}, later {live.key()} as [structure,"
            " hard, soft, objective])."
        )
    return ""

  # ------------------------------------------------------------------- tools

  async def bash(self, command: str, timeout: Any = None) -> str:
    seconds = taskbridge.positive_int(timeout, 180, 600)
    if self.base != self.session.workdir:
      command = f"cd {shlex.quote(self.base)} 2>/dev/null\n{command}"
    r = await self.session.exec(command, seconds)
    text = str(r.get("output") or "")
    if len(text) > CLIP:
      self._count += 1
      where = f"{HOME}/work/output_{self._count}.txt"
      await self.session.write_file(where, text)
      text = clip(text) + f"\n[longer output kept in {where}]"
    head = "timed out" if r.get("timed_out") else f"exit {r.get('exit_code')}"
    return f"[{head}]\n{text}"

  async def read(self, path: str, start: Any = None, count: Any = None) -> str:
    code, text = await self.probe(
        "read",
        self.full(path),
        taskbridge.positive_int(start, 1),
        taskbridge.positive_int(count, 400, 2000),
    )
    if code:
      text = "error: " + "\n".join(text.strip().splitlines()[-2:])
    return clip(text, 62_000)

  async def view(self, path: str, page: Any, region: Any, dpi: Any) -> dict[str, Any]:
    box = [0.0, 0.0, 1.0, 1.0]
    if isinstance(region, list) and len(region) == 4:
      try:
        box = [min(max(float(x), 0.0), 1.0) for x in region]
      except (TypeError, ValueError):
        return {"text": "error: region is four fractions [x0, y0, x1, y1]"}
      if box[2] - box[0] < 0.005 or box[3] - box[1] < 0.005:
        return {"text": "error: region must have x1 > x0 and y1 > y0"}
    # a zoomed region is worth more resolution than a whole sheet
    wide = max(box[2] - box[0], box[3] - box[1])
    dots = taskbridge.positive_int(dpi, 110 if wide > 0.6 else 250, 600)
    self._count += 1
    target = f"{HOME}/work/view_{self._count}.png"
    code, text = await self.probe(
        "render", self.full(path), taskbridge.positive_int(page, 1), dots, *box, target
    )
    if code:
      return {"text": "error: " + "\n".join(text.strip().splitlines()[-2:])}
    data = await self.session.read_file(target)
    kind = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
    image = {"image": base64.b64encode(data).decode(), "mime": kind}
    return {"text": text.strip(), "images": [image]}

  async def edit(self, path: str, old: str, new: str, every: bool) -> str:
    full = self.full(path)
    text = (await self.session.read_file(full)).decode("utf-8")
    n = text.count(old) if old else 0
    if n == 0:
      return "error: old_text does not occur in the file"
    if n > 1 and not every:
      return f"error: old_text occurs {n} times; add context or set all=true"
    await self.session.write_file(full, text.replace(old, new))
    return f"replaced {n} occurrence(s) in {full}"

  def full(self, path: str) -> str:
    return posixpath.normpath(posixpath.join(self.base, str(path).strip()))


class Apps:
  """The task's MCP servers behind two small tools instead of a huge catalog."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.clients: dict[str, taskbridge.MCPClient] = {}
    self.tools: dict[str, tuple[str, dict[str, Any]]] = {}

  async def start(self) -> None:
    for spec in self.session.mcp_servers:
      name = str(spec.get("name") or "apps")
      client = taskbridge.MCPClient(self.session, spec["url"], client="stampgate")
      try:
        await client.initialize()
        found = await client.list_tools()
      except (taskbridge.MCPError, taskbridge.TaskError) as exc:
        await self.session.log(f"mcp server {name}: {exc}")
        continue
      self.clients[name] = client
      for t in found:
        key = t["name"] if t["name"] not in self.tools else f"{name}.{t['name']}"
        self.tools[key] = (name, t)

  def summary(self) -> str:
    counts: dict[str, int] = {}
    for server, _ in self.tools.values():
      counts[server] = counts.get(server, 0) + 1
    groups: dict[str, int] = {}
    for key in self.tools:
      prefix = re.split(r"[_.\-]", key)[0]
      groups[prefix] = groups.get(prefix, 0) + 1
    top = sorted(groups.items(), key=lambda kv: -kv[1])[:40]
    servers = ", ".join(f"{s} ({n} tools)" for s, n in counts.items())
    return f"{servers}. Tool name groups: " + ", ".join(f"{g} ({n})" for g, n in top)

  def find(self, query: str, limit: int = 8) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 1]
    scored = []
    for key, (_, t) in self.tools.items():
      name, body = key.lower(), t["description"].lower()
      score = sum(4 * (w in name) + (w in body) for w in words)
      if query.strip().lower() == name:
        score += 100
      if score:
        scored.append((-score, key))
    scored.sort()
    if not scored:
      names = ", ".join(sorted(self.tools))
      return "no match. All tool names: " + clip(names, 8000)
    rows = []
    for _, key in scored[:limit]:
      t = self.tools[key][1]
      schema = clip(json.dumps(t["inputSchema"], ensure_ascii=False), 3000)
      rows.append(f"{key}: {clip(t['description'], 900)}\n  arguments: {schema}")
    more = ", ".join(k for _, k in scored[limit : limit + 25])
    return "\n\n".join(rows) + (f"\n\nAlso matching: {more}" if more else "")

  async def call(self, name: str, arguments: Any) -> dict[str, Any]:
    if name not in self.tools:
      return {"text": f"error: no tool {name!r}. " + self.find(name, 3)}
    if isinstance(arguments, str):
      try:
        arguments = json.loads(arguments or "{}")
      except ValueError:
        return {"text": "error: arguments must be a JSON object"}
    server, t = self.tools[name]
    try:
      result = await self.clients[server].call_tool(t["name"], arguments or {})
    except taskbridge.MCPError as exc:
      return {"text": f"error: {exc}"}
    texts, images = [], []
    for item in result.get("content") or []:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        texts.append(str(item.get("text") or ""))
      elif kind == "image" and item.get("data"):
        mime = item.get("mimeType") or "image/png"
        images.append({"image": item["data"], "mime": mime})
      else:
        texts.append(clip(json.dumps(item), 4000))
    if not texts and result.get("structuredContent") is not None:
      texts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
    text = clip("\n".join(texts) or "(no content)")
    if result.get("isError"):
      text = "error: " + text
    return {"text": text, "images": images[:4]}


WORKING_IN = re.compile(r"\byou are working in `(/[^`\s]+)`", re.I)
HAND_IN = re.compile(
    r"\b(?:write|save|put|place|deliver)\s+(?:your|the)\s+(?:final\s+)?deliverables?\s+"
    r"(?:to|at|in|as)\s+`(/[^`\s]+\.[A-Za-z0-9]{2,5})`",
    re.I,
)


def stated(instruction: str, workdir: str) -> tuple[str, str]:
  """The working folder and the one file to hand in, where the brief names them.

  Only absolute paths in code style count; anything vaguer leaves the
  container's working directory and an empty declaration in place.
  """
  head = instruction[:3000]
  folder = WORKING_IN.search(head)
  base = posixpath.normpath(folder.group(1)) if folder else ""
  if base.count("/") < 2:
    base = ""
  target = HAND_IN.search(head)
  path = posixpath.normpath(target.group(1)) if target else ""
  if path.count("/") < 2:
    path = ""
  return base, path


NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.%#()\- ]{1,48}")
INPUT_FILE = re.compile(r"\.[A-Za-z0-9]{2,5}$")


def brief_names(instruction: str, paths: list[str]) -> list[str]:
  """Code-style names in the brief that a deliverable is expected to carry.

  Sheet names, column headers, keys, layer names and ids written in backticks.
  Paths, commands and file names (except the deliverables' own) are left out:
  those name inputs, not content.
  """
  own = {posixpath.basename(p).lower() for p in paths}
  out = []
  for token in re.findall(r"`([^`\n]{2,50})`", instruction):
    token = token.strip()
    if not NAME.fullmatch(token) or token.count(" ") > 3:
      continue
    if INPUT_FILE.search(token) and token.lower() not in own:
      continue
    if token not in out:
      out.append(token)
  return out[:200]


def flag(name: str, default: str = "1") -> bool:
  """Reads an on/off setting; used for the ablation runs."""
  return os.environ.get(name, default).lower() not in ("0", "off", "false", "")


def number(name: str, default: float) -> float:
  try:
    return float(os.environ.get(name, default))
  except ValueError:
    return default
