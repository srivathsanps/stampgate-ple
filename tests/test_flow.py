# SPDX-License-Identifier: Apache-2.0
"""Whole-task tests of the office workflow, on all three wire formats."""

import json
import re

import pytest

from sim import make_png, play, say

WIRES = ["gemini", "anthropic", "chat"]
CHECK = 'grep -q "^load=12$" $OUT/a.txt'
DECLARE = ("deliverables", {"paths": ["out/a.txt"]})


def items(*extra):
  return ("require", {"items": [
      {"id": "R1", "text": "load is 12 kN", "source": "S-1", "value": "12 kN", "check": CHECK},
      {"id": "R2", "text": "file has a cost", "check": "grep -q ^cost= $OUT/a.txt"},
      {"id": "R3", "text": "signed", "kind": "soft", "waived": "no signature in a text file"},
      *extra]})


def write(text):
  return ("write", {"path": "out/a.txt", "content": text})


def finish(text="Done: load 12 kN."):
  return ("finish", {"summary": text})


def steps(engineer, checker=()):
  """Plays two fixed lists of replies, one per role; repeats the last one."""
  queues = {"engineer": list(engineer), "checker": list(checker)}

  def script(view):
    q = queues[view["role"]]
    reply = q.pop(0) if len(q) > 1 else q[0]
    return reply(view) if callable(reply) else reply

  return script


CLEAN = [say("", ("blind_findings", {"findings": [{"topic": "load", "expected": "12", "source": "S-1"}]})),
         say("", ("verdict", {"defects": []}))]


def content(seen, name="app/out/a.txt"):
  return (seen["box"].disk / name).read_text()


@pytest.mark.parametrize("wire", WIRES)
def test_full_workflow(wire):
  """Checker is blind first, its comment reaches the engineer, the fix ships."""
  got = {}

  def peek(view):
    return say("", ("bash", {"command": "cat out/a.txt"}))

  def blind(view):
    got["peek"] = view["last"]
    return CLEAN[0]

  def verdict(view):
    got["compare"] = view["last"]
    return say("", ("verdict", {"defects": [
        {"where": "a.txt", "found": "cost=9", "expected": "cost=7", "source": "C-3", "kind": "hard"}]}))

  def fix(view):
    got["comments"] = view["last"]
    return say("", write("load=12\ncost=7\n"), finish("Final: cost 7."))

  seen = play(steps(
      [say("start", DECLARE), say("", items()), say("", write("load=12\ncost=9\n")), say("", finish()), fix],
      [peek, blind, verdict]), wire)
  assert content(seen) == "load=12\ncost=7\n", seen["serve_log"]
  assert "stage 1 is blind" in got["peek"]
  assert "blind findings are locked" in got["compare"]
  assert "cost=7" in got["comments"] and "INDEPENDENT CHECK" in got["comments"]
  assert seen["done"].startswith("Final: cost 7.")
  assert seen["usage"] and all(u["input_tokens"] == 100 and u["cache_read_tokens"] == 50 for u in seen["usage"])


def test_ending_a_turn_is_not_finishing():
  """The baseline's 'Let me check API access.' ending must not end the task."""
  seen = play(steps([say("Let me check API access."), say("", DECLARE, items(), write("load=12\ncost=1\n")),
                     say("", finish())], CLEAN))
  assert "ended your turn without calling" in seen["views"][1]["last"]
  assert content(seen) == "load=12\ncost=1\n"


def test_missing_file_is_refused():
  seen = play(steps([say("", DECLARE, items()), say("", finish()),
                     say("", write("load=12\ncost=1\n"), finish())], CLEAN))
  assert "NOT ACCEPTED YET" in seen["views"][2]["last"] and "does not exist" in seen["views"][2]["last"]
  assert content(seen)


def test_vacuous_check_is_refused():
  lazy = {"id": "R4", "text": "all good", "check": "true"}
  seen = play(steps([say("", DECLARE, items(lazy), write("load=12\ncost=1\n")), say("", finish()),
                     say("", ("require", {"items": [{"id": "R4", "text": "all good", "waived": "not needed"}]}), finish())], CLEAN))
  answer = seen["views"][2]["last"]
  assert "also passes on an empty folder" in answer
  assert "R4: its check" in answer and "R1: its check" not in answer


def test_ratchet_returns_to_the_compliant_version():
  """An 'improvement' that breaks a hard requirement never ships."""
  goal = {"id": "OBJ", "text": "lowest cost", "kind": "objective",
          "check": "sed -n 's/^cost=//p' $OUT/a.txt | grep ."}
  bad = say("cheaper", write("load=3\ncost=1\n"), finish("Cheaper."))
  seen = play(steps([say("", DECLARE, items(goal), write("load=12\ncost=50\n")), say("", finish()), bad], CLEAN))
  assert any("STAMPED AS COMPLIANT" in v["last"] for v in seen["views"])
  assert content(seen) == "load=12\ncost=50\n"
  assert any("returned to the saved version" in t for t in seen["log"])


def test_improvement_that_stays_compliant_ships():
  goal = {"id": "OBJ", "text": "lowest cost", "kind": "objective",
          "check": "sed -n 's/^cost=//p' $OUT/a.txt | grep ."}
  seen = play(steps([say("", DECLARE, items(goal), write("load=12\ncost=50\n")), say("", finish()),
                     say("", write("load=12\ncost=40\n"), finish("Now 40."))], CLEAN))
  assert content(seen) == "load=12\ncost=40\n"
  assert seen["done"].startswith("Now 40.")


@pytest.mark.parametrize("wire", WIRES)
def test_faults_are_retried(wire):
  trial = {"status": 403, "body": {"error": {"code": 403, "message": "Access requires an eligible paid billing account"
                                                                " in a supported region"}}}
  faults = [{"status": 429}, trial, {"status": 503}, {**say("half", finish("bad")), "cut": True}]
  good = steps([say("", DECLARE, items(), write("load=12\ncost=1\n")), say("", finish())], CLEAN)
  seen = play(lambda v: faults.pop(0) if faults else good(v), wire)
  assert content(seen) and "half" not in seen["views"][-1]["raw"]
  assert seen["done"].startswith("Done: load")


@pytest.mark.parametrize("wire", WIRES)
def test_full_context_is_compacted(wire):
  state = {"n": 0}

  def script(view):
    state["n"] += 1
    if state["n"] == 1:
      return say("", DECLARE, items(), write("load=12\ncost=1\n"))
    if state["n"] == 2:
      return {"status": 400, "body": {"error": {"message": "prompt is too long: 9 tokens > 5 maximum"}}}
    if "conversation is about to be shortened" in view["last"]:
      return say("NOTE-77: load is 12")
    if state["n"] == 4:
      state["resumed"] = view["raw"]
      return say("", finish())
    return CLEAN[0] if "blind findings" not in view["last"] else CLEAN[1]

  seen = play(script, wire)
  assert "NOTE-77" in state["resumed"] and "R1 [hard]" in state["resumed"]
  assert content(seen) and seen["done"]


def test_cancel_still_sends_done():
  import time

  def slow(view):
    time.sleep(3)
    return say("", ("bash", {"command": "echo hi"}))

  seen = play(slow, cancel_after=4)
  assert seen["done"], seen


def test_ends_before_the_deadline():
  """A model that never finishes still leaves a done message in time."""
  import time
  begin = time.monotonic()
  n = iter(range(10**6))
  seen = play(lambda v: say("", ("bash", {"command": f"sleep 1; echo {next(n)}"})), timeout=70)
  assert seen["done"] and time.monotonic() - begin < 70


@pytest.mark.parametrize("cost", ["1", "1.4"])
def test_running_out_of_money_still_ends_with_a_summary(cost):
  """The engineer never finishes in its stage; the rest buys a hand-in, unchecked."""
  state = {"n": 0}

  def script(view):
    if view["role"] == "checker":
      return CLEAN[1] if "blind findings" in view["last"] else CLEAN[0]
    state["n"] += 1
    if state["n"] == 1:
      return {**say("", DECLARE, items(), write("load=12\ncost=1\n")), "tokens": 200_000}
    if state["n"] <= 3:
      return {**say("", ("bash", {"command": f"echo {state['n']}"})), "tokens": 200_000}
    state["asked"] = "almost over" in view["raw"] or "not handed in yet" in view["raw"]
    return say("", finish("Late but complete."))

  seen = play(script, env={"SG_MAX_COST": cost, "SG_IMPROVE": "0"})
  assert state["asked"] and seen["done"].startswith("Late but complete.")
  assert content(seen) == "load=12\ncost=1\n"
  assert not any(v["role"] == "checker" for v in seen["views"])
  assert any("not handed in yet" in v["last"] for v in seen["views"])
  assert '"late": 1' in [t for t in seen["log"] if t.startswith("stampgate: ")][0]


def test_a_refused_conversation_is_restarted():
  """One 400 mid-task restarts the conversation from the ledger and the files."""
  state = {"n": 0}

  def script(view):
    if view["role"] == "checker":
      return CLEAN[1] if "blind findings" in view["last"] else CLEAN[0]
    state["n"] += 1
    if state["n"] == 1:
      return say("", DECLARE, items(), write("load=12\ncost=1\n"))
    if state["n"] == 2:
      return {"status": 400, "body": {"error": {"message": "Request contains an invalid argument."}}}
    state["resumed"] = view["raw"]
    return say("", finish("Resumed and done."))

  seen = play(script)
  assert "conversation was lost" in state["resumed"] and "R1 [hard]" in state["resumed"]
  assert seen["done"].startswith("Resumed and done.")
  assert any('"restarts": 1' in t for t in seen["log"])


def test_refused_request_reports_error():
  seen = play(lambda v: {"status": 400, "body": {"error": {"message": "bad field"}}})
  assert seen["done"] is None and "bad field" in seen["error"]


def test_mcp_tools_are_found_and_called():
  calls = []

  def server(body):
    m = body["method"]
    if m == "initialize":
      return {"protocolVersion": "2025-06-18"}
    if m == "tools/list":
      return {"tools": [{"name": f"mail_t{i}", "description": "x", "inputSchema": {}} for i in range(300)]
              + [{"name": "mail_send_message", "description": "Send an e-mail", "inputSchema": {"type": "object"}}]}
    if m == "tools/call":
      calls.append(body["params"])
      return {"content": [{"type": "text", "text": "sent #41"}]}
    return None

  seen = play(steps([say("", ("app_find", {"query": "send mail"})),
                     say("", ("app_call", {"name": "mail_send_message", "arguments": '{"to": "a"}'})),
                     say("", DECLARE, items(), write("load=12\ncost=1\n")), say("", finish())], CLEAN), mcp=server)
  assert "mail_send_message" in seen["views"][1]["last"] and "sent #41" in seen["views"][2]["last"]
  assert calls == [{"name": "mail_send_message", "arguments": {"to": "a"}}]
  assert len(seen["views"][0]["raw"]) < 40_000  # 301 tools do not flood the prompt


@pytest.mark.parametrize("wire", WIRES)
def test_images_and_their_fallback(wire):
  """A PNG reaches the model; an endpoint that refuses it gets another form."""
  png = make_png(8, 6)
  state = {"refused": 0}

  def setup(box):
    (box.disk / "app" / "s.png").write_bytes(png)

  flow = steps([say("", ("view", {"path": "s.png"})), say("", DECLARE, items(), write("load=12\ncost=1\n")),
                say("", finish())], CLEAN)

  def script(view):
    if view["nested"] and not state["refused"]:
      state["refused"] = 1
      return {"status": 400, "body": {"error": {"message": "Unknown field: function_response.parts"}}}
    return flow(view)

  seen = play(script, wire, setup=setup)
  assert content(seen)
  pictures = max(v["images"] for v in seen["views"])
  assert pictures >= 1 if wire != "chat" else pictures == 0
  assert state["refused"] == (1 if wire == "gemini" else 0)


def test_names_from_the_brief_are_checked_once():
  brief = "Write out/a.txt with the keys `load` and `cost`, and a section `Basis`. Read `inputs.pdf` first."
  seen = play(steps([say("", DECLARE, items(), write("load=12\ncost=1\n")), say("", finish()),
                     say("", finish("Basis is not needed."))], CLEAN), instruction=brief)
  answer = seen["views"][2]["last"]
  assert "no deliverable contains them" in answer and "Basis" in answer
  assert "inputs.pdf" not in answer and "load," not in answer
  assert seen["done"].startswith("Basis is not needed.")
  stats = [t for t in seen["log"] if t.startswith("stampgate: ")]
  assert stats and '"lint": 1' in stats[0] and '"refused": 1' in stats[0]


SMOKE = ("Create a file named `hello.txt` in the current working directory (`/app`) whose entire content is the"
         " single line:\n\nHELLO\n\nDo not create any other files. When the file exists, reply with the word done"
         " and stop.")


def test_smoke_task_is_an_errand():
  """The organisers' smoke task passes without ledger, checker or extra files."""
  seen = play(steps([say("", ("deliverables", {"paths": ["hello.txt"]}),
                     ("write", {"path": "hello.txt", "content": "HELLO\n"}), finish("done"))]),
              instruction=SMOKE, timeout=600, errand=True)
  assert content(seen, "app/hello.txt") == "HELLO\n"
  assert [p.name for p in (seen["box"].disk / "app").iterdir()] == ["hello.txt"]
  assert len(seen["views"]) == 1 and seen["done"].startswith("done")


def test_sighted_checker_ablation():
  """SG_BLIND=0: the checker sees the deliverables at once, like a plain reviewer."""
  got = {}

  def checker(view):
    got.setdefault("first", view)
    return say("", ("bash", {"command": "cat out/a.txt"})) if "bash" not in got else say("", ("verdict", {"defects": []}))

  engineer = steps([say("", DECLARE, items(), write("load=12\ncost=1\n")), say("", finish())])

  def script(view):
    if view["role"] == "checker":
      reply = checker(view)
      got["bash"] = True
      return reply
    return engineer(view)

  seen = play(script, env={"SG_BLIND": "0"})
  assert "blind_findings" not in got["first"]["tools"] and "Open the deliverables" in got["first"]["raw"]
  assert "STAGE 1" not in got["first"]["system"]
  assert "stage 1 is blind" not in seen["views"][-1]["raw"] and seen["done"].startswith("Done")


def test_ablation_switches():
  seen = play(steps([say("", DECLARE, write("x\n")), say("", finish("Plain."))]),
              env={"SG_GATE": "0", "SG_CHECKER": "0", "SG_RATCHET": "0"})
  assert content(seen) == "x\n" and "require" not in seen["views"][0]["tools"]
  assert not any(v["role"] == "checker" for v in seen["views"])


OFF = {"SG_GATE": "0", "SG_CHECKER": "0", "SG_RATCHET": "0"}


def test_hand_in_is_still_opened_with_the_gate_off():
  """Gate off: a missing file goes back, a written one is accepted, nothing else is checked."""
  seen = play(steps([say("", DECLARE), say("", finish()), say("", write("x\n"), finish())]), env=OFF)
  assert "NOT ACCEPTED YET" in seen["views"][2]["last"] and "does not exist" in seen["views"][2]["last"]
  assert content(seen) == "x\n" and seen["done"].startswith("Done")
  system = seen["views"][0]["system"]
  assert "`require`" not in system and "`verify`" not in system and "independent checker" not in system
  assert "Nobody else checks your work" in system
  stats = [t for t in seen["log"] if t.startswith("stampgate: ")][0]
  assert '"refused": 1' in stats


def test_hand_in_refusals_are_bounded():
  """A model that never writes its file is sent back twice, then the job ends."""
  seen = play(steps([say("", DECLARE), say("", finish())]), env=OFF)
  assert sum("NOT ACCEPTED YET" in v["last"] for v in seen["views"]) == 2
  assert seen["done"].startswith("Done")


def test_undeclared_hand_in_is_asked_about_once():
  seen = play(steps([say("", finish())]), env=OFF)
  assert sum("no deliverable is declared" in v["last"] for v in seen["views"]) == 1
  assert seen["done"].startswith("Done")


def test_hand_in_check_can_be_switched_off():
  seen = play(steps([say("", DECLARE), say("", finish())]), env={**OFF, "SG_HANDIN": "0"})
  assert not any("NOT ACCEPTED YET" in v["last"] for v in seen["views"])
  assert seen["done"].startswith("Done")


def test_stated_folder_and_hand_in_are_used():
  """Relative paths mean the folder the brief names; its hand-in file is declared at once."""
  def brief(box):
    job = f"{box.root}/app/job"
    return (f"You are working in `{job}`. The project documents are under `{job}/`; write your"
            f" deliverable to `{job}/output/a.txt`.\n\nWrite the load and the cost.")

  rows = items()[1]["items"]
  seen = play(steps([
      say("", ("bash", {"command": "app_find load"})),
      say("", ("require", {"items": json.dumps(rows)})),
      say("", ("write", {"path": "output/a.txt", "content": "load=12\ncost=1\n"})),
      say("", ("bash", {"command": "cat output/a.txt && pwd"})),
      say("", finish())], CLEAN),
      instruction=brief, setup=lambda box: box.bash(f"mkdir -p {box.root}/app/job/output"))
  views = [v["last"] for v in seen["views"]]
  assert "is one of your tools, not a shell command" in views[1]
  assert "3 requirements registered" in views[2]
  assert "load=12" in views[4] and "/app/job" in views[4]
  assert content(seen, "app/job/output/a.txt") == "load=12\ncost=1\n"
  assert "/app/job" in seen["views"][0]["system"]
  stats = [t for t in seen["log"] if t.startswith("stampgate: ")][0]
  assert '"pinned": true' in stats and '"e.bash": 2' in stats and '"refused": 0' in stats
  assert seen["done"].startswith("Done")


def test_checks_see_the_archive_not_loose_files():
  """A check reads the hand-in zip's content: a stale archive fails though the loose copy passes."""
  def brief(box):
    job = f"{box.root}/app/job"
    return (f"You are working in `{job}`. Write your deliverable to `{job}/output/submission.zip`."
            "\n\nWrite the load and the cost.")

  def pack(load):
    return ("bash", {"command": (
        "cd output && printf 'load=12\\ncost=1\\n' > a.txt && python3 -c \"import zipfile;"
        f" z=zipfile.ZipFile('submission.zip','w'); z.writestr('a.txt','load={load}\\\\ncost=1\\\\n')\"")})

  seen = play(steps([
      say("", items(), pack(3)),
      say("", finish()),
      say("", pack(12), finish())], CLEAN),
      instruction=brief, setup=lambda box: box.bash(f"mkdir -p {box.root}/app/job/output"))
  views = [v["last"] for v in seen["views"]]
  refused = next(v for v in views if "NOT ACCEPTED YET" in v)
  assert "R1 fails" in refused and "R2 fails" not in refused
  assert sum("NOT ACCEPTED YET" in v for v in views) == 1
  assert seen["done"].startswith("Done")


def test_stated_paths_are_read_from_the_brief():
  from sg.office import stated  # pylint: disable=g-import-not-at-top

  lv = ("You are working in `/filesystem/x__y__blind`. The project documents are under `/filesystem/x__y__blind/`"
        " (read `task.md` there first); write your deliverable to `/filesystem/x__y__blind/output/submission.zip`.")
  assert stated(lv, "/filesystem") == ("/filesystem/x__y__blind", "/filesystem/x__y__blind/output/submission.zip")
  assert stated("Draft our reply to her as a Word letter.", "/filesystem") == ("", "")
  assert stated("You are working in `/app`. Write the deliverable to `/out`.", "/") == ("", "")


def test_checker_is_paced_and_its_facts_are_not_lost():
  """A checker that never compares still hands its blind facts to the engineer."""
  got = {}

  def checker(view):
    if "Half of the check is used" in view["last"] and "blind" not in got:
      got["blind"] = True
      rows = [{"topic": "load", "expected": "12 kN", "source": "S-1"}]
      return say("", ("blind_findings", {"findings": json.dumps(rows)}))  # JSON text
    got["last_call"] = got.get("last_call") or "almost out of time" in view["last"]
    return say("", ("bash", {"command": "echo reading"}))

  def compare(view):
    got["facts"] = view["last"]
    return say("", finish("Compared."))

  engineer = steps([say("", DECLARE, items(), write("load=12\ncost=1\n")), say("", finish()), compare])
  seen = play(lambda v: checker(v) if v["role"] == "checker" else engineer(v))
  assert got["blind"] and got["last_call"]
  assert "ran out of time before comparing" in got["facts"] and "load: 12 kN [S-1]" in got["facts"]
  stats = [t for t in seen["log"] if t.startswith("stampgate: ")][0]
  assert '"hurried": 1' in stats and '"uncompared": 1' in stats and '"blind": 1' in stats
  assert seen["done"].startswith("Compared.")


def test_an_empty_ledger_is_pointed_out():
  seen = play(steps([say("", DECLARE, write("load=12\ncost=1\n"))]
                    + [say("", ("bash", {"command": f"echo {i}"})) for i in range(15)]
                    + [say("", items(), finish())], CLEAN))
  shown = [i for i, v in enumerate(seen["views"]) if "ledger is still empty" in v["last"]]
  assert shown == [15], shown
  assert seen["done"].startswith("Done")


def test_no_task_names_in_the_harness():
  """Fair play: nothing in the harness may refer to a dev task."""
  import pathlib
  root = pathlib.Path(__file__).resolve().parent.parent
  words = re.compile(r"thelbridge|callaway|bramwick|corwyn|halbray|cattail|helena|allerion|ALN-|CFDME|foundation-strategy"
                     r"|mep-routing|roof-deck|witness-test|seismic-diaphragm|__blind|artifacts/", re.I)
  for path in [root / "harness.py", root / "serve.py", *(root / "sg").glob("*.py")]:
    assert not words.search(path.read_text("utf-8")), path
