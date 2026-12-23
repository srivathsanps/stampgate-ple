# SPDX-License-Identifier: Apache-2.0
"""Tool schemas, kept to the JSON Schema subset every sponsored model accepts."""

from __future__ import annotations

from typing import Any


def tool(name: str, description: str, required: list[str], /, **props: Any) -> dict[str, Any]:
  return {
      "name": name,
      "description": description,
      "parameters": {"type": "object", "properties": props, "required": required},
  }


def text(description: str) -> dict[str, Any]:
  return {"type": "string", "description": description}


def whole(description: str) -> dict[str, Any]:
  return {"type": "integer", "description": description}


def rows(description: str, required: list[str], /, **props: Any) -> dict[str, Any]:
  return {
      "type": "array",
      "description": description,
      "items": {"type": "object", "properties": props, "required": required},
  }


BASH = tool(
    "bash",
    "Run a bash command in the project container. Every call is a new shell in"
    " the working directory; only files persist.",
    ["command"],
    command=text("The command or script."),
    timeout_sec=whole("Stop after this many seconds (default 180, at most 600)."),
)
READ = tool(
    "read",
    "Read any document as numbered text lines: text, PDF (with page marks),"
    " DOCX (with tables, headers, comments, deleted text), XLSX (values and"
    " formulas of every sheet, hidden ones included), PPTX, EML, ZIP listing,"
    " DXF (layers with states and total lengths, every text with its position,"
    " block references with attributes, dimensions, geometry by layer).",
    ["path"],
    path=text("File path."),
    start=whole("First line to show (default 1)."),
    count=whole("Number of lines (default 400)."),
)
VIEW = tool(
    "view",
    "Look at a page of a PDF, an image, an Office file or a DXF drawing as a"
    " picture (for DXF, page 1 is model space and 2.. the paper layouts). Use"
    " region to zoom into a drawing: fractions of the page from the top left.",
    ["path"],
    path=text("File path."),
    page=whole("Page number, from 1."),
    region={
        "type": "array",
        "items": {"type": "number"},
        "description": "[x0, y0, x1, y1] between 0 and 1; whole page if absent.",
    },
    dpi=whole("Resolution (default 110 for a page, 250 for a region)."),
)
WRITE = tool(
    "write",
    "Create or overwrite a text file; parent folders are created.",
    ["path", "content"],
    path=text("File path."),
    content=text("The whole content."),
    append={"type": "boolean", "description": "Add to the end instead."},
)
EDIT = tool(
    "edit",
    "Replace exact text in a file.",
    ["path", "old_text", "new_text"],
    path=text("File path."),
    old_text=text("Text that occurs exactly once, unless all is true."),
    new_text=text("Its replacement."),
    all={"type": "boolean", "description": "Replace every occurrence."},
)
DELIVERABLES = tool(
    "deliverables",
    "Declare the exact paths of all files the brief asks you to deliver. Call"
    " again to correct the list.",
    ["paths"],
    paths={"type": "array", "items": {"type": "string"}, "description": "Paths."},
)
REQUIRE = tool(
    "require",
    "Add requirements to the ledger, or update them by id. The harness runs"
    " each check itself with $OUT set to the deliverable folder.",
    ["items"],
    items=rows(
        "Requirements.",
        ["id", "text"],
        id=text("Short stable id, such as R12."),
        text=text("What must hold."),
        kind={
            "type": "string",
            "enum": ["hard", "soft", "objective", "assumption"],
            "description": (
                "hard (default), soft, the one objective, or an assumption: a"
                " reading you chose where the sources allow another."
            ),
        },
        source=text("Document and clause, sheet, page or cell."),
        value=text(
            "The limit or value with its unit, as the source states it. For an"
            " assumption: the other reading and what it would change."
        ),
        check=text(
            "Shell command: exit 0 only if $OUT/<file> meets it. For the"
            " objective, print the number."
        ),
        goal={"type": "string", "enum": ["min", "max"], "description": "Objective only."},
        waived=text("Why this cannot be checked by a command, or does not apply."),
    ),
)
VERIFY = tool(
    "verify",
    "Run every registered check on the current files and test the deliverables"
    " for structural defects.",
    [],
    show_all={"type": "boolean", "description": "List passing items as well."},
)
FINISH = tool(
    "finish",
    "Hand the job in. The harness tests the files and runs all checks first;"
    " problems come back to you.",
    ["summary"],
    summary=text(
        "Closing message for the client, graded with the files: the decision and"
        " key results with numbers, what each file is and its path, the"
        " governing documents, assumptions, and open points."
    ),
)
FINISH_PLAIN = tool(
    "finish",
    "Hand the job in. The harness first opens every declared file; one that is"
    " missing, empty or unreadable comes back to you.",
    ["summary"],
    summary=FINISH["parameters"]["properties"]["summary"],
)
APP_FIND = tool(
    "app_find",
    "Search the project's application tools by words or name; shows arguments.",
    ["query"],
    query=text("Words describing the action, or a tool name."),
)
APP_CALL = tool(
    "app_call",
    "Run one of the project's application tools.",
    ["name", "arguments"],
    name=text("Tool name as app_find shows it."),
    arguments=text("The arguments as a JSON object in a string."),
)
BLIND = tool(
    "blind_findings",
    "Submit what the sources require and what the results should be, before"
    " seeing the deliverables.",
    ["findings"],
    findings=rows(
        "The consequential facts.",
        ["topic", "expected", "source"],
        topic=text("The quantity, decision or requirement."),
        expected=text("Value with unit, or the required decision."),
        source=text("Document and clause, sheet, page or cell."),
        method=text("How you got it."),
        kind={"type": "string", "enum": ["hard", "soft"]},
    ),
)
VERDICT = tool(
    "verdict",
    "Submit the defects found by comparing the deliverables with the sources.",
    ["defects"],
    defects=rows(
        "Real defects only; may be empty.",
        ["where", "found", "expected", "source"],
        where=text("File and place."),
        found=text("What the deliverable says."),
        expected=text("What it should say."),
        source=text("Document and clause, sheet, page or cell that proves it."),
        kind={"type": "string", "enum": ["hard", "soft"]},
        fix=text("The correction."),
    ),
)

LOOK = [BASH, READ, VIEW]
APPS = [APP_FIND, APP_CALL]
