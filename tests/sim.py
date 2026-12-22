# SPDX-License-Identifier: Apache-2.0
"""A stand-in evaluator and a scripted model, for tests without Docker or keys.

`evaluate` speaks the evaluator's side of the serve protocol against a real
`serve.py` process and runs its requests in a local bash. `Brain` answers the
harness's model calls over HTTP in any of the three wire formats, following a
Python script instead of a neural network. Neither says anything about how well
a real model does the work; they test the harness's own behaviour.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import threading
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import websockets

ROOT = pathlib.Path(__file__).resolve().parent.parent
KIT = os.environ.get("PLE_KIT", "")
if KIT:
  sys.path.insert(0, KIT)
  from kit import protocol as kit_protocol  # validates every frame we send
else:
  kit_protocol = None


def find_bash() -> str:
  for p in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash") or ""):
    if p and os.path.exists(p):
      return p
  raise RuntimeError("bash is needed")


BASH = find_bash()


class Box:
  """A throwaway 'task container': a folder, a bash, a python3."""

  made: list["Box"] = []

  def __init__(self):
    self.made.append(self)
    self.id = uuid.uuid4().hex[:10]
    self.root = f"/tmp/sgtest_{self.id}"
    self.bin = f"{self.root}/bin"
    self.home = f"{self.root}/sg"
    python = sys.executable.replace("\\", "/")
    self.bash(
        f"mkdir -p {self.bin} {self.root}/app; "
        f"printf '#!/bin/bash\\nexec \"{python}\" \"$@\"\\n' > {self.bin}/python3; "
        f"chmod +x {self.bin}/python3"
    )
    self.windows = os.name == "nt"
    self.disk = pathlib.Path(self.bash(f"cygpath -w {self.root} 2>/dev/null || echo {self.root}")[1].strip())

  def bash(self, command: str, timeout: float = 60, cwd: str = "/tmp"):
    script = f"export PATH={self.bin}:$PATH\ncd {cwd}\n{command}"
    try:
      p = subprocess.run(
          [BASH, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
          timeout=timeout, check=False, stdin=subprocess.DEVNULL,
      )
      return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
      return 124, ""

  def local(self, path: str) -> pathlib.Path:
    if path.startswith(self.root):
      return self.disk / path[len(self.root) :].lstrip("/")
    raise FileNotFoundError(path)

  def close(self) -> None:
    shutil.rmtree(self.disk, ignore_errors=True)


async def evaluate(port, box, instruction, *, timeout=3600, cancel_after=None, mcp=None):
  """Plays the evaluator for one task; returns everything it saw."""
  seen = {"requests": [], "log": [], "usage": [], "done": None, "error": None, "bad": []}
  url = f"ws://127.0.0.1:{port}"
  for _ in range(100):
    try:
      ws = await websockets.connect(url, max_size=16 << 20, ping_interval=None)
      break
    except OSError:
      await asyncio.sleep(0.1)
  else:
    raise RuntimeError("the server never listened")
  servers = [{"name": "apps", "url": "http://127.0.0.1:8000/mcp/", "transport": "streamable-http"}] if mcp else []
  async with ws:
    await ws.send(json.dumps({
        "type": "task", "protocol": 1, "session": box.id, "instruction": instruction,
        "workdir": f"{box.root}/app", "mcp_servers": servers,
        "limits": {"agent_timeout_sec": timeout, "exec_timeout_sec": 600,
                   "max_output_bytes": 100000, "max_write_bytes": 10000000},
    }))

    async def answer(m):
      kind, reply = m["type"], {"type": "result", "id": m["id"]}
      try:
        if kind == "exec":
          code, out = await asyncio.to_thread(
              box.bash, m["command"], min(m.get("timeout_sec") or 120, 600), f"{box.root}/app"
          )
          reply |= {"exit_code": code, "output": out, "truncated": False, "timed_out": code == 124}
        elif kind == "read_file":
          data = box.local(m["path"]).read_bytes()
          reply |= {"ok": True, "content_b64": base64.b64encode(data).decode(), "size": len(data), "truncated": False}
        elif kind == "write_file":
          p = box.local(m["path"])
          p.parent.mkdir(parents=True, exist_ok=True)
          with open(p, "ab" if m.get("append") else "wb") as f:
            f.write(base64.b64decode(m["content_b64"]))
          reply |= {"ok": True, "size": p.stat().st_size}
        elif kind == "http":
          body = json.loads(base64.b64decode(m["body_b64"]))
          result = mcp(body)
          text = "" if result is None else json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result})
          reply |= {"ok": True, "status": 200 if text else 202, "headers": {"Mcp-Session-Id": "s1"},
                    "body_b64": base64.b64encode(text.encode()).decode(), "truncated": False}
      except OSError as exc:
        reply |= {"ok": False, "error": str(exc)}
      try:
        await ws.send(json.dumps(reply))
      except websockets.ConnectionClosed:
        pass

    async def canceller():
      await asyncio.sleep(cancel_after)
      await ws.send(json.dumps({"type": "cancel", "reason": "timeout"}))

    tasks = {asyncio.create_task(canceller())} if cancel_after else set()
    try:
      async for frame in ws:
        m = json.loads(frame)
        kind = m.get("type")
        if kind in ("exec", "read_file", "write_file", "http"):
          if kit_protocol:
            try:
              kit_protocol.check_request(m)
            except ValueError as exc:
              seen["bad"].append(f"{kind}: {exc}")
          seen["requests"].append(m)
          tasks.add(asyncio.create_task(answer(m)))
        elif kind == "log":
          seen["log"].append(m["text"])
        elif kind == "usage":
          if kit_protocol:
            kit_protocol.check_usage(m)
          seen["usage"].append(m)
        elif kind == "done":
          seen["done"] = m["final_message"]
          break
        elif kind == "error":
          seen["error"] = m["message"]
          break
    except websockets.ConnectionClosed:
      pass
    for t in tasks:
      t.cancel()
  return seen


# ------------------------------------------------------------------ the model


def say(text="", *calls):
  """One scripted reply: text and (name, arguments) pairs."""
  return {"text": text, "calls": list(calls)}


class Brain:
  """HTTP server that answers model calls from a script.

  `script(view)` gets the request in a neutral form and returns `say(...)`, or
  a fault: {"status": 429}, {"status": 400, "body": ...}, {"cut": True}.
  """

  def __init__(self, script, wire):
    self.script, self.wire, self.views = script, wire, []
    self.lock = threading.Lock()
    brain = self

    class Handler(BaseHTTPRequestHandler):
      protocol_version = "HTTP/1.1"

      def log_message(self, *args):
        pass

      def do_POST(self):  # pylint: disable=invalid-name
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with brain.lock:
          view = brain.neutral(body)
          brain.views.append(view)
          reply = brain.script(view)
        if reply.get("status"):
          data = json.dumps(reply.get("body") or {"error": {"message": "try later"}}).encode()
          self.send_response(reply["status"])
          self.send_header("Content-Length", str(len(data)))
          self.end_headers()
          self.wfile.write(data)
          return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        chunks = brain.encode(reply)
        if reply.get("cut"):
          chunks = chunks[:-1] if brain.wire == "gemini" else chunks[:-3]
        for c in chunks:
          self.wfile.write(c.encode())
        self.wfile.flush()
        self.close_connection = True

    self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
    threading.Thread(target=self.server.serve_forever, daemon=True).start()

  def close(self):
    self.server.shutdown()

  def env(self):
    env = {"MODEL_NAME": {"gemini": "gemini-4-neon", "anthropic": "claude-opus-5-5"}.get(self.wire, "gpt-oss-120b"),
           "MODEL_BASE_URL": self.url + "/v1", "MODEL_API_KEY": "k"}
    if self.wire == "gemini":
      env |= {"GOOGLE_GEMINI_BASE_URL": self.url, "GEMINI_API_KEY": "k"}
    if self.wire == "anthropic":
      env |= {"ANTHROPIC_BASE_URL": self.url, "ANTHROPIC_API_KEY": "k"}
    return env

  def neutral(self, body):
    """Checks the request's shape and returns {system, tools, last, all, images}."""
    raw = json.dumps(body)
    if self.wire == "gemini":
      system = body["systemInstruction"]["parts"][0]["text"]
      turns = body["contents"]
      roles = [t["role"] for t in turns]
      for t in turns:
        for p in t["parts"]:
          if t["role"] == "model" and "functionCall" in p:
            assert p.get("thoughtSignature") == "sig", "lost a thought signature"
      last = json.dumps(turns[-1]["parts"], ensure_ascii=False)
      tools = [d["name"] for d in body["tools"][0]["functionDeclarations"]]
      nested = any("parts" in p.get("functionResponse", {}) for t in turns for p in t["parts"])
      images = raw.count("inlineData")
    elif self.wire == "anthropic":
      system, turns = body["system"][0]["text"], body["messages"]
      roles = [t["role"] for t in turns]
      assert raw.count("cache_control") <= 4
      assert all(a != b for a, b in zip(roles, roles[1:])), "roles must alternate"
      open_calls = set()
      for t in turns:
        for b in t["content"]:
          if b["type"] == "tool_use":
            open_calls.add(b["id"])
          if b["type"] == "tool_result":
            open_calls.remove(b["tool_use_id"])
      assert not open_calls, "a tool call has no result"
      last = json.dumps(turns[-1]["content"], ensure_ascii=False)
      tools, nested, images = [t["name"] for t in body["tools"]], False, raw.count('"type": "image"')
    else:
      system, turns = body["messages"][0]["content"], body["messages"][1:]
      tail = []
      for t in reversed(turns):
        if t["role"] == "assistant":
          break
        tail.append(t)
      last = json.dumps(tail, ensure_ascii=False)
      tools, nested, images = [t["function"]["name"] for t in body["tools"]], False, raw.count("image_url")
      roles = [t["role"] for t in turns]
    return {"system": system, "tools": tools, "last": last, "raw": raw, "nested": nested,
            "images": images, "roles": roles, "role": "checker" if "verdict" in tools else "engineer"}

  def encode(self, reply):
    text, calls, size = reply["text"], reply["calls"], reply.get("tokens", 100)
    out = []
    if self.wire == "gemini":
      parts = ([{"text": text}] if text else []) + [
          {"functionCall": {"name": n, "args": a}, "thoughtSignature": "sig"} for n, a in calls]
      for p in parts:
        out.append({"candidates": [{"content": {"role": "model", "parts": [p]}}]})
      out.append({"candidates": [{"content": {"parts": []}, "finishReason": "STOP"}],
                  "usageMetadata": {"promptTokenCount": size, "candidatesTokenCount": 5,
                                    "thoughtsTokenCount": 5, "cachedContentTokenCount": size // 2}})
      return [f"data: {json.dumps(e)}\r\n\r\n" for e in out]
    if self.wire == "anthropic":
      out.append({"type": "message_start", "message": {"usage": {
          "input_tokens": size // 2, "cache_read_input_tokens": size // 2, "output_tokens": 1}}})
      blocks = [({"type": "thinking", "thinking": "", "signature": ""},
                 [{"type": "thinking_delta", "thinking": "hm"}, {"type": "signature_delta", "signature": "sig"}])]
      if text:
        blocks.append(({"type": "text", "text": ""}, [{"type": "text_delta", "text": text}]))
      for n, a in calls:
        s = json.dumps(a)
        half = len(s) // 2
        blocks.append(({"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:8], "name": n, "input": {}},
                       [{"type": "input_json_delta", "partial_json": x} for x in (s[:half], s[half:])]))
      for i, (start, deltas) in enumerate(blocks):
        out.append({"type": "content_block_start", "index": i, "content_block": start})
        out += [{"type": "content_block_delta", "index": i, "delta": d} for d in deltas]
        out.append({"type": "content_block_stop", "index": i})
      out.append({"type": "message_delta", "delta": {"stop_reason": "tool_use" if calls else "end_turn"},
                  "usage": {"output_tokens": 10}})
      out.append({"type": "message_stop"})
      return [f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in out]
    if text:
      out.append({"choices": [{"delta": {"content": text}}]})
    for i, (n, a) in enumerate(calls):
      out.append({"choices": [{"delta": {"tool_calls": [
          {"index": i, "id": "c" + uuid.uuid4().hex[:8], "function": {"name": n, "arguments": ""}}]}}]})
      out.append({"choices": [{"delta": {"tool_calls": [{"index": i, "function": {"arguments": json.dumps(a)}}]}}]})
    out.append({"choices": [{"delta": {}, "finish_reason": "tool_calls" if calls else "stop"}]})
    out.append({"choices": [], "usage": {"prompt_tokens": size, "completion_tokens": 10,
                                         "prompt_tokens_details": {"cached_tokens": size // 2}}})
    return [f"data: {json.dumps(e)}\n\n" for e in out] + ["data: [DONE]\n\n"]


def make_png(width: int, height: int) -> bytes:
  """A valid grey PNG whose left half is darker."""

  def chunk(kind, data):
    crc = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

  row = b"\0" + bytes([40] * (width // 2) + [220] * (width - width // 2))
  head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
  return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
          + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b""))


def free_port() -> int:
  import socket  # pylint: disable=g-import-not-at-top

  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    return s.getsockname()[1]


def play(script, wire="gemini", instruction="Write out/a.txt", env=None, setup=None, **kw):
  """Runs one whole task against a real serve.py process."""
  box, brain, port = Box(), Brain(script, wire), free_port()
  if not kw.pop("errand", False):  # enough project files to be a real job
    box.bash("for i in 1 2 3 4 5; do echo x > doc_$i.txt; done", cwd=f"{box.root}/app")
  if setup:
    setup(box)
  if callable(instruction):  # a brief that names folders of this box
    instruction = instruction(box)
  full = {k: v for k, v in os.environ.items() if not k.upper().startswith(("SG_", "MODEL_", "ANTHROPIC", "GEMINI", "GOOGLE_", "OPENAI"))}
  full |= {"PORT": str(port), "SG_HOME": box.home, "SG_RETRY_SCALE": "0.01",
           "PYTHONDONTWRITEBYTECODE": "1", "NO_PROXY": "*", **brain.env(), **(env or {})}
  log = open(box.disk / "serve.log", "wb")
  server = subprocess.Popen([sys.executable, str(ROOT / "serve.py")], env=full, stdout=log, stderr=log, cwd=ROOT)
  try:
    seen = asyncio.run(asyncio.wait_for(evaluate(port, box, instruction, **kw), 200))
  finally:
    server.terminate()
    server.wait(10)
    log.close()
    brain.close()
  seen["box"], seen["views"] = box, brain.views
  seen["serve_log"] = (box.disk / "serve.log").read_text("utf-8", "replace")
  assert not seen["bad"], seen["bad"]
  return seen
