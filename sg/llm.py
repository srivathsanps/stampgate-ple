# SPDX-License-Identifier: Apache-2.0
"""Model adapters: one neutral conversation format, three wire formats.

Neutral turns
  {"role": "user", "parts": [{"text": str} | {"image": b64, "mime": str}]}
  {"role": "assistant", "text": str, "calls": [Call], "raw": Any, "wire": str}
  {"role": "tool", "results": [{"id", "name", "text", "images": [{"image", "mime"}]}]}

`raw` keeps the provider's own content blocks so thinking signatures go back
byte for byte; it is only replayed to the wire format that produced it.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import re
import time
from typing import Any

import httpx

RETRY_WAITS = (4, 10, 25, 60, 120, 180)
# A free-trial Google Cloud project refuses premium models now and then with
# this 403; the sponsored gateway does not. Worth waiting for, not giving up on.
TRIAL_REFUSAL = re.compile(r"eligible paid billing account", re.I)
CONTEXT_FULL = re.compile(
    r"context.{0,20}(length|window|limit)|too many tokens|prompt is too long"
    r"|(input|prompt|request)[^.]{0,60}(too long|exceed)"
    r"|exceed[^.]{0,60}(token|context)",
    re.I,
)
# US$ per million tokens (input, output, cached input): the organisers' fixed
# table (Kaggle discussion 761530). Used for budgets and reports only.
PRICES = {
    "gemini-4-carbon": (4.0, 20.0, 0.20),
    "gemini-4-neon": (3.0, 15.0, 0.15),
    "gemini-4-hydrogen": (1.5, 7.5, 0.075),
    "gemini-4-argon": (4.0, 20.0, 0.20),
    "gemini-3.8-flash": (1.5, 7.5, 0.15),
    "gemini-3.1-pro-preview": (2.0, 12.0, 0.20),
    "gemma-4-26b": (0.15, 0.60, 0.015),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "gpt-oss-120b": (0.09, 0.36, 0.09),
    "glm-5.2": (1.4, 4.4, 0.14),
    "llama-4-maverick": (0.35, 1.15, 0.35),
}


class ModelError(Exception):
  """The endpoint refused a request and repeating it would not help."""


class ContextFull(ModelError):
  """The conversation no longer fits the model's window."""


class Transient(Exception):
  """A fault worth retrying: 429, 5xx, a dropped or unfinished stream."""

  def __init__(self, message: str, wait: float | None = None):
    super().__init__(message)
    self.wait = wait


class OutOfTime(Exception):
  """The time given to a model call ran out."""


@dataclasses.dataclass
class Call:
  id: str
  name: str
  args: dict[str, Any]
  error: str = ""


@dataclasses.dataclass
class Usage:
  """Token counts; `input` includes the cached part."""

  input: int = 0
  output: int = 0
  cached: int = 0

  def add(self, other: "Usage") -> None:
    self.input += other.input
    self.output += other.output
    self.cached += other.cached

  def cost(self, model: str) -> float:
    price = next((v for k, v in PRICES.items() if k in model), (0, 0, 0))
    fresh = max(self.input - self.cached, 0)
    return (
        fresh * price[0] + self.output * price[1] + self.cached * price[2]
    ) / 1e6


@dataclasses.dataclass
class Reply:
  text: str = ""
  calls: list[Call] = dataclasses.field(default_factory=list)
  finish: str = "stop"  # stop | tool | length | blocked | malformed
  usage: Usage = dataclasses.field(default_factory=Usage)
  raw: Any = None

  def turn(self, wire: str) -> dict[str, Any]:
    return {
        "role": "assistant",
        "text": self.text,
        "calls": self.calls,
        "raw": self.raw,
        "wire": wire,
    }


def parse_args(text: str) -> tuple[dict[str, Any], str]:
  """Reads a JSON arguments string; returns (arguments, error)."""
  try:
    value = json.loads(text or "{}")
  except ValueError as exc:
    return {}, f"the arguments are not valid JSON ({exc}); send the call again"
  if not isinstance(value, dict):
    return {}, "the arguments must be a JSON object; send the call again"
  return value, ""


async def events(response: httpx.Response):
  """Yields the JSON payloads of a server-sent event stream."""
  data: list[str] = []
  async for line in response.aiter_lines():
    if line.startswith("data:"):
      data.append(line[5:].lstrip())
    elif not line.strip() and data:
      joined, data = "\n".join(data), []
      if joined == "[DONE]":
        yield None
        continue
      try:
        yield json.loads(joined)
      except ValueError:
        raise Transient("unreadable event in the stream") from None
  if data and data != ["[DONE]"]:
    try:
      yield json.loads("\n".join(data))
    except ValueError:
      raise Transient("the stream was cut inside an event") from None


def stream_error(event: dict[str, Any]) -> None:
  """Raises when an event carries an error object."""
  err = event.get("error")
  if err:
    text = json.dumps(err)[:600]
    if CONTEXT_FULL.search(text):
      raise ContextFull(text)
    raise Transient(f"error inside the stream: {text}")


# ---------------------------------------------------------------- Gemini API


class Gemini:
  """`streamGenerateContent`, replaying content parts with their signatures."""

  wire = "gemini"

  def __init__(self, model: str):
    self.model = model
    self.base = os.environ["GOOGLE_GEMINI_BASE_URL"].rstrip("/")
    self.key = os.environ.get("GEMINI_API_KEY", "none")
    # Unset, the gateway applies the documented maximum (HIGH).
    self.level = os.environ.get("SG_THINKING_LEVEL", "")
    self.nested_images = "gemini-4" in model or "gemini-3" in model

  def request(self, system, turns, tools, max_out):
    contents: list[dict[str, Any]] = []
    for t in turns:
      if t["role"] == "user":
        contents.append({
            "role": "user",
            "parts": [
                {"text": p["text"]}
                if "text" in p
                else {"inlineData": {"mimeType": p["mime"], "data": p["image"]}}
                for p in t["parts"]
            ],
        })
      elif t["role"] == "assistant":
        if t.get("wire") == self.wire and t.get("raw"):
          parts = t["raw"]
        else:
          parts = [{"text": t["text"]}] if t["text"] else []
          parts += [
              {"functionCall": {"name": c.name, "args": c.args}}
              for c in t["calls"]
          ]
        contents.append({"role": "model", "parts": parts or [{"text": "."}]})
      else:
        parts, loose = [], []
        for r in t["results"]:
          answer = {"name": r["name"], "response": {"result": r["text"]}}
          if r["id"] and not r["id"].startswith("sg-"):
            answer["id"] = r["id"]
          images = [
              {"inlineData": {"mimeType": i["mime"], "data": i["image"]}}
              for i in r.get("images") or []
          ]
          if images and self.nested_images:
            answer["parts"] = images
          else:
            loose += images
          parts.append({"functionResponse": answer})
        contents.append({"role": "user", "parts": parts})
        if loose:
          contents.append({
              "role": "user",
              "parts": [{"text": "Image output of the call above:"}, *loose],
          })
    config: dict[str, Any] = {"maxOutputTokens": max_out}
    if self.level:
      config["thinkingConfig"] = {"thinkingLevel": self.level}
    body: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": config,
    }
    if tools:
      body["tools"] = [{
          "functionDeclarations": [
              {
                  "name": x["name"],
                  "description": x["description"],
                  "parameters": x["parameters"],
              }
              for x in tools
          ]
      }]
    url = f"{self.base}/v1beta/models/{self.model}:streamGenerateContent?alt=sse"
    return url, {"x-goog-api-key": self.key}, body

  def alternate(self, message: str) -> bool:
    """Changes how requests are built after a 400; False when out of ideas."""
    if self.nested_images and re.search(r"parts|inline|image|function", message, re.I):
      self.nested_images = False
      return True
    if self.level:
      self.level = ""
      return True
    return False

  async def read(self, response) -> Reply:
    reply, parts, finish = Reply(), [], ""
    async for event in events(response):
      if event is None:
        break
      stream_error(event)
      meta = event.get("usageMetadata")
      if meta:
        reply.usage = Usage(
            meta.get("promptTokenCount") or 0,
            (meta.get("candidatesTokenCount") or 0)
            + (meta.get("thoughtsTokenCount") or 0),
            meta.get("cachedContentTokenCount") or 0,
        )
      if (event.get("promptFeedback") or {}).get("blockReason"):
        finish = "SAFETY"
      for candidate in (event.get("candidates") or [])[:1]:
        finish = candidate.get("finishReason") or finish
        for part in (candidate.get("content") or {}).get("parts") or []:
          last = parts[-1] if parts else None
          if (
              last is not None
              and set(part) <= {"text", "thought", "thoughtSignature"}
              and set(last) <= {"text", "thought"}
              and "text" in last
              and bool(part.get("thought")) == bool(last.get("thought"))
          ):
            last["text"] += part.get("text") or ""
            if part.get("thoughtSignature"):
              last["thoughtSignature"] = part["thoughtSignature"]
          else:
            parts.append(dict(part))
    if not finish:
      raise Transient("the stream ended without a finish reason")
    reply.raw = [
        p for p in parts if not p.get("thought") or p.get("thoughtSignature")
    ]
    reply.text = "".join(
        p.get("text") or "" for p in parts if not p.get("thought")
    ).strip()
    for n, p in enumerate(parts):
      call = p.get("functionCall")
      if call:
        reply.calls.append(
            Call(
                call.get("id") or f"sg-{time.monotonic_ns()}-{n}",
                call.get("name") or "",
                call.get("args") or {},
            )
        )
    if reply.calls:
      reply.finish = "tool"
    elif finish == "MAX_TOKENS":
      reply.finish = "length"
    elif finish == "STOP":
      reply.finish = "stop"
    elif "FUNCTION_CALL" in finish or "TOOL_CALL" in finish:
      reply.finish = "malformed"
    else:
      reply.finish = "blocked"
    return reply


# -------------------------------------------------------- Anthropic Messages


class Anthropic:
  """Messages API with explicit cache marks and replayed thinking blocks."""

  wire = "anthropic"

  def __init__(self, model: str):
    self.model = model
    self.base = os.environ["ANTHROPIC_BASE_URL"].rstrip("/")
    self.key = os.environ.get("ANTHROPIC_API_KEY", "none")
    self.images = True

  def request(self, system, turns, tools, max_out):
    mark = {"cache_control": {"type": "ephemeral"}}

    def picture(p):
      source = {"type": "base64", "media_type": p["mime"], "data": p["image"]}
      return {"type": "image", "source": source}

    messages: list[dict[str, Any]] = []
    for t in turns:
      if t["role"] == "user":
        content = [
            {"type": "text", "text": p["text"]} if "text" in p else picture(p)
            for p in t["parts"]
            if "text" in p or self.images
        ]
        role = "user"
      elif t["role"] == "assistant":
        role = "assistant"
        if t.get("wire") == self.wire and t.get("raw"):
          content = t["raw"]
        else:
          content = [{"type": "text", "text": t["text"]}] if t["text"] else []
          content += [
              {"type": "tool_use", "id": c.id, "name": c.name, "input": c.args}
              for c in t["calls"]
          ]
        content = content or [{"type": "text", "text": "."}]
      else:
        role, content = "user", []
        for r in t["results"]:
          inner = [{"type": "text", "text": r["text"] or "(no output)"}]
          if self.images:
            inner += [picture(i) for i in r.get("images") or []]
          content.append(
              {"type": "tool_result", "tool_use_id": r["id"], "content": inner}
          )
      if messages and messages[-1]["role"] == role == "user":
        messages[-1]["content"] = messages[-1]["content"] + content
      else:
        messages.append({"role": role, "content": content})
    # Marks: the system prompt, the newest user turn, and the one before it, so
    # a turn that adds many blocks still finds the previous prefix.
    marked = 0
    for m in reversed(messages):
      if m["role"] == "user" and marked < 2:
        m["content"] = [*m["content"][:-1], {**m["content"][-1], **mark}]
        marked += 1
    body: dict[str, Any] = {
        "model": self.model,
        "max_tokens": max_out,
        "stream": True,
        "system": [{"type": "text", "text": system, **mark}],
        "messages": messages,
    }
    effort = os.environ.get("SG_EFFORT")
    if effort:
      body["output_config"] = {"effort": effort}
    if tools:
      body["tools"] = [
          {
              "name": x["name"],
              "description": x["description"],
              "input_schema": x["parameters"],
          }
          for x in tools
      ]
    headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
    return f"{self.base}/v1/messages", headers, body

  def alternate(self, message: str) -> bool:
    if self.images and re.search(r"image", message, re.I):
      self.images = False
      return True
    return False

  async def read(self, response) -> Reply:
    reply, blocks, stop, partial = Reply(), {}, "", {}
    done = False
    async for event in events(response):
      if event is None:
        break
      kind = event.get("type")
      if kind == "error" or event.get("error"):
        stream_error(event)
      elif kind == "message_start":
        self._usage(reply.usage, event["message"].get("usage") or {})
      elif kind == "content_block_start":
        blocks[event["index"]] = dict(event["content_block"])
      elif kind == "content_block_delta":
        block, delta = blocks[event["index"]], event["delta"]
        if delta["type"] == "text_delta":
          block["text"] = block.get("text", "") + delta["text"]
        elif delta["type"] == "thinking_delta":
          block["thinking"] = block.get("thinking", "") + delta["thinking"]
        elif delta["type"] == "signature_delta":
          block["signature"] = block.get("signature", "") + delta["signature"]
        elif delta["type"] == "input_json_delta":
          i = event["index"]
          partial[i] = partial.get(i, "") + delta["partial_json"]
      elif kind == "message_delta":
        stop = (event.get("delta") or {}).get("stop_reason") or stop
        self._usage(reply.usage, event.get("usage") or {})
      elif kind == "message_stop":
        done = True
    if not done or not stop:
      raise Transient("the stream ended before message_stop")
    raw = []
    for i in sorted(blocks):
      block = blocks[i]
      if block["type"] == "tool_use":
        args, error = block.get("input") or {}, ""
        if i in partial:
          args, error = parse_args(partial[i])
        block["input"] = args
        reply.calls.append(Call(block["id"], block["name"], args, error))
      elif block["type"] == "text":
        if not (block.get("text") or "").strip():
          continue
        reply.text += block["text"]
      raw.append(block)
    reply.raw, reply.text = raw, reply.text.strip()
    reply.finish = (
        "tool" if reply.calls
        else {"max_tokens": "length", "refusal": "blocked"}.get(stop, "stop")
    )
    return reply

  @staticmethod
  def _usage(usage: Usage, new: dict[str, Any]) -> None:
    if new.get("input_tokens") is not None:
      cached = new.get("cache_read_input_tokens") or 0
      written = new.get("cache_creation_input_tokens") or 0
      usage.input = new["input_tokens"] + cached + written
      usage.cached = cached
    if new.get("output_tokens"):
      usage.output = new["output_tokens"]


# ------------------------------------------------------ OpenAI Chat Completions


class Chat:
  """Chat Completions, for the open-weight models and any local server."""

  wire = "chat"

  def __init__(self, model: str):
    self.model = model
    self.base = os.environ["MODEL_BASE_URL"].rstrip("/")
    self.key = os.environ.get("MODEL_API_KEY", "none")
    self.images = os.environ.get("SG_IMAGES", "auto") != "off" and not re.search(
        r"gpt-oss|glm|llama", model
    )

  def request(self, system, turns, tools, max_out):
    def picture(p):
      url = f"data:{p['mime']};base64,{p['image']}"
      return {"type": "image_url", "image_url": {"url": url}}

    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for t in turns:
      if t["role"] == "user":
        if all("text" in p for p in t["parts"]) or not self.images:
          text = "\n\n".join(p["text"] for p in t["parts"] if "text" in p)
          messages.append({"role": "user", "content": text})
        else:
          messages.append({
              "role": "user",
              "content": [
                  {"type": "text", "text": p["text"]}
                  if "text" in p
                  else picture(p)
                  for p in t["parts"]
              ],
          })
      elif t["role"] == "assistant":
        m: dict[str, Any] = {"role": "assistant", "content": t["text"] or None}
        if t["calls"]:
          m["tool_calls"] = [
              {
                  "id": c.id,
                  "type": "function",
                  "function": {"name": c.name, "arguments": json.dumps(c.args)},
              }
              for c in t["calls"]
          ]
        elif not t["text"]:
          m["content"] = "."
        messages.append(m)
      else:
        shown = []
        for r in t["results"]:
          text = r["text"] or "(no output)"
          if r.get("images") and not self.images:
            text += "\n[this model takes no images; use text extraction]"
          messages.append(
              {"role": "tool", "tool_call_id": r["id"], "content": text}
          )
          shown += [picture(i) for i in r.get("images") or []]
        if shown and self.images:
          note = {"type": "text", "text": "Image output of the call above:"}
          messages.append({"role": "user", "content": [note, *shown]})
    body: dict[str, Any] = {
        "model": self.model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": max_out,
    }
    effort = os.environ.get("SG_EFFORT")
    if effort:
      body["reasoning_effort"] = effort
    if tools:
      body["tools"] = [
          {
              "type": "function",
              "function": {
                  "name": x["name"],
                  "description": x["description"],
                  "parameters": x["parameters"],
              },
          }
          for x in tools
      ]
    headers = {"Authorization": f"Bearer {self.key}"}
    return f"{self.base}/chat/completions", headers, body

  def alternate(self, message: str) -> bool:
    if self.images and re.search(r"image|multimodal|vision", message, re.I):
      self.images = False
      return True
    return False

  async def read(self, response) -> Reply:
    reply, calls, finish = Reply(), {}, ""
    async for event in events(response):
      if event is None:
        break
      stream_error(event)
      u = event.get("usage")
      if u:
        details = u.get("prompt_tokens_details") or {}
        reply.usage = Usage(
            u.get("prompt_tokens") or 0,
            u.get("completion_tokens") or 0,
            details.get("cached_tokens") or 0,
        )
      for choice in (event.get("choices") or [])[:1]:
        finish = choice.get("finish_reason") or finish
        delta = choice.get("delta") or {}
        reply.text += delta.get("content") or ""
        for c in delta.get("tool_calls") or []:
          index = c.get("index", len(calls))
          slot = calls.setdefault(index, {"id": "", "name": "", "args": ""})
          function = c.get("function") or {}
          slot["id"] = slot["id"] or c.get("id") or ""
          slot["name"] += function.get("name") or ""
          slot["args"] += function.get("arguments") or ""
    if not finish:
      raise Transient("the stream ended without a finish reason")
    reply.text = re.sub(
        r"<think>.*?(</think>|$)", "", reply.text, flags=re.S
    ).strip()
    for n, slot in sorted(calls.items()):
      args, error = parse_args(slot["args"])
      name = slot["name"].split("<|")[0]
      ident = slot["id"] or f"sg-{time.monotonic_ns()}-{n}"
      reply.calls.append(Call(ident, name, args, error))
    if reply.calls:
      reply.finish = "tool"
    else:
      table = {"length": "length", "content_filter": "blocked"}
      reply.finish = table.get(finish, "stop")
    return reply


# -------------------------------------------------------------------- client


class Model:
  """Sends turns to the declared model with retries, budgets and accounting."""

  def __init__(self, on_usage=None, log=None):
    self.name = os.environ.get("MODEL_NAME", "")
    if os.environ.get("GOOGLE_GEMINI_BASE_URL"):
      self.adapter: Any = Gemini(self.name)
    elif os.environ.get("ANTHROPIC_BASE_URL"):
      self.adapter = Anthropic(self.name)
    else:
      self.adapter = Chat(self.name)
    self.wire = self.adapter.wire
    self.total, self.calls = Usage(), 0
    self.on_usage, self.log = on_usage, log
    # Any reply may think for minutes before its first byte.
    timeout = httpx.Timeout(connect=60, read=1500, write=300, pool=60)
    self.http = httpx.AsyncClient(timeout=timeout)

  async def close(self) -> None:
    await self.http.aclose()

  def cost(self) -> float:
    return self.total.cost(self.name)

  async def ask(
      self,
      system: str,
      turns: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      max_out: int = 32000,
      time_left: float | None = None,
  ) -> Reply:
    """Returns one complete reply, retrying transient faults.

    Raises:
      ContextFull: The conversation must be compacted first.
      ModelError: The endpoint refuses the request for good.
      OutOfTime: `time_left` seconds passed.
    """
    try:
      async with asyncio.timeout(time_left):
        return await self._ask(system, turns, tools, max_out)
    except TimeoutError:
      raise OutOfTime() from None

  async def _ask(self, system, turns, tools, max_out) -> Reply:
    attempt = 0
    while True:
      try:
        reply = await self._once(system, turns, tools, max_out)
        self.calls += 1
        self.total.add(reply.usage)
        if self.on_usage:
          await self.on_usage(self.name, reply.usage)
        return reply
      except Transient as exc:
        if attempt >= 12:
          raise ModelError(f"gave up after {attempt} retries: {exc}") from None
        wait = exc.wait or RETRY_WAITS[min(attempt, len(RETRY_WAITS) - 1)]
        attempt += 1
        if self.log:
          await self.log(f"model retry {attempt} in {wait:.0f}s: {exc}")
        await asyncio.sleep(wait * float(os.environ.get("SG_RETRY_SCALE", "1")))

  async def _once(self, system, turns, tools, max_out) -> Reply:
    while True:
      url, headers, body = self.adapter.request(system, turns, tools, max_out)
      try:
        async with self.http.stream(
            "POST", url, headers=headers, json=body
        ) as response:
          if response.status_code == 200:
            return await self.adapter.read(response)
          text = (await response.aread()).decode("utf-8", "replace")[:2000]
          status = response.status_code
          after = response.headers.get("retry-after", "")
      except httpx.HTTPError as exc:
        raise Transient(f"{type(exc).__name__}: {exc}") from None
      if status in (408, 409, 425, 429) or status >= 500 or (
          status == 403 and TRIAL_REFUSAL.search(text)
      ):
        wait = float(after) if after.isdigit() else None
        raise Transient(f"HTTP {status}: {text[:300]}", wait)
      if CONTEXT_FULL.search(text):
        raise ContextFull(text)
      if status == 400 and self.adapter.alternate(text):
        if self.log:
          await self.log(f"HTTP 400, request rebuilt: {text[:300]}")
        continue
      raise ModelError(f"HTTP {status}: {text}")
