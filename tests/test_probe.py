# SPDX-License-Identifier: Apache-2.0
"""The in-container probe on real Office files made with real libraries."""

import json
import pathlib
import subprocess
import sys
import zipfile

import docx
import openpyxl
import pytest

from sim import make_png

PROBE = pathlib.Path(__file__).resolve().parent.parent / "sg" / "probe.py"


def probe(*args):
  p = subprocess.run([sys.executable, "-I", str(PROBE), *map(str, args)],
                     capture_output=True, text=True, encoding="utf-8", check=False)
  assert p.returncode == 0, p.stderr
  return p.stdout


def gate(*paths):
  return json.loads(probe("gate", *paths))


@pytest.fixture(name="book")
def make_book(tmp_path):
  wb = openpyxl.Workbook()
  ws = wb.active
  ws.title = "Loads"
  ws.append(["item", "kN"])
  ws.append(["dead", 12.5])
  ws["C2"] = "=B2*2"
  hidden = wb.create_sheet("Old")
  hidden.sheet_state = "hidden"
  hidden["A1"] = "superseded"
  path = tmp_path / "calc.xlsx"
  wb.save(path)
  return path


def test_xlsx_text_shows_formulas_and_hidden_sheets(book):
  text = probe("read", book)
  assert "B2: 12.5" in text and "NO CACHED VALUE {=B2*2}" in text
  assert "'Old'  (hidden)" in text


def test_gate_finds_formulas_without_values(book):
  (severity, message), = gate(book)
  assert severity == "fail" and "Loads!C2" in message


def test_gate_looks_inside_archives(book, tmp_path):
  z = tmp_path / "submission.zip"
  with zipfile.ZipFile(z, "w") as f:
    f.write(book, "calc.xlsx")
    f.writestr("plan.dxf", "0\nSECTION\n2\nENTITIES\n")
    f.writestr("run.py", "def f(:\n")
    f.writestr("ok.json", "{}")
  text = json.dumps(gate(z))
  assert "383" not in text
  assert "Loads!C2" in text and "not a complete DXF" in text and "run.py cannot be opened" in text
  assert "ok.json" not in text


def test_docx_tables_and_placeholders(tmp_path):
  d = docx.Document()
  d.add_paragraph("Memo to the client about the footing settlement, for signature.")
  t = d.add_table(rows=1, cols=2)
  t.cell(0, 0).text, t.cell(0, 1).text = "settlement", "TBD"
  path = tmp_path / "memo.docx"
  d.save(path)
  assert "settlement | TBD" in probe("read", path)
  assert gate(path) == [["warn", f"{path} still holds placeholder text: TBD"]]


def test_clean_text_with_x_marks_is_not_flagged(tmp_path):
  p = tmp_path / "a.md"
  p.write_text("Deck type 1.5xx, bolts per detail xx.")
  assert gate(p) == []


def test_missing_and_empty(tmp_path):
  (tmp_path / "e.csv").write_text("")
  text = json.dumps(gate(tmp_path / "no.docx", tmp_path / "e.csv"))
  assert "does not exist" in text and "is empty" in text


def test_plain_text_under_a_docx_name_is_read_as_text(tmp_path):
  # A reader opens such a file as text; refusing it made a weak model swap a full
  # memo for an almost empty real .docx.
  memo = tmp_path / "memo.docx"
  memo.write_text("MEMORANDUM\nTo: the client\nThe fill under Lift 6 is rejected: 91% < 95%.\n")
  assert gate(memo) == []
  assert "Lift 6 is rejected" in probe("read", memo)
  stub = tmp_path / "stub.docx"
  stub.write_text("Memo\n")
  assert gate(stub) == [["fail", f"{stub} holds almost no text"]]
  broken = tmp_path / "broken.docx"
  broken.write_bytes(b"PK\x03\x04" + b"\0" * 40)
  assert "cannot be opened as .docx" in json.dumps(gate(broken))


def test_an_empty_keep_file_is_not_a_defect(tmp_path):
  archive = tmp_path / "submission.zip"
  with zipfile.ZipFile(archive, "w") as z:
    z.writestr(".keep", "")
    z.writestr("output/.gitkeep", "")
    z.writestr("schedule.csv", "")
  rows = gate(archive)
  assert rows == [["fail", f"{archive} > schedule.csv is empty"]]


def test_inventory_marks_revisions(tmp_path):
  for n in ("S-101_Rev1.pdf", "S-101_Rev2.pdf", "notes.txt", "superseded_criteria.pdf"):
    (tmp_path / n).write_text("x")
  text = probe("inventory", tmp_path)
  assert text.count("several revisions exist") == 2 and "maybe superseded" in text


def test_render_crops_a_region(tmp_path):
  image = pytest.importorskip("PIL.Image")
  (tmp_path / "plan.png").write_bytes(make_png(80, 60))
  probe("render", tmp_path / "plan.png", 1, 110, 0.5, 0, 1, 0.5, tmp_path / "out.png")
  out = image.open(tmp_path / "out.png")
  assert out.size == (40, 30) and out.getpixel((5, 5)) == (220, 220, 220)


def test_names_are_found_inside_archives_and_workbooks(book, tmp_path):
  z = tmp_path / "submission.zip"
  with zipfile.ZipFile(z, "w") as f:
    f.write(book, "calc.xlsx")
    f.writestr("plan.dxf", "0\nLAYER\n2\nS-DECK-ZONE\n")
  wanted = tmp_path / "names.json"
  wanted.write_text(json.dumps(["Loads", "item", "S-DECK-ZONE", "calc.xlsx", "Diaphragm", "zone id"]))
  missing = json.loads(probe("names", wanted, z))
  assert missing == ["Diaphragm", "zone id"]


def test_csv_rows_off_the_header_fail_inside_an_archive(tmp_path):
  bad = "circuit,class,length\nB-01,Raceway, interior,50\nB-02,\"Raceway, interior\",60\n"
  archive = tmp_path / "submission.zip"
  with zipfile.ZipFile(archive, "w") as z:
    z.writestr("wire_schedule.csv", bad)
    z.writestr("ok.csv", "a,b\n1,\"x, y\"\n")
  rows = gate(archive)
  assert [s for s, m in rows if "wire_schedule.csv" in m] == ["fail"]
  assert "rows 2" in rows[0][1] and not any("ok.csv" in m for _, m in rows)


@pytest.fixture(name="drawing")
def make_drawing(tmp_path):
  ezdxf = pytest.importorskip("ezdxf")
  doc = ezdxf.new("R2018", setup=True)
  doc.header["$INSUNITS"] = 2
  doc.layers.add("E-RTE-B01")
  doc.layers.add("OLD").off()
  block = doc.blocks.new("PANEL")
  block.add_circle((0, 0), 1)
  block.add_attdef("NAME", (0, -2))
  msp = doc.modelspace()
  msp.add_lwpolyline([(0, 0, 0), (10, 0, 1), (10, 10, 0)], format="xyb", dxfattribs={"layer": "E-RTE-B01"})
  msp.add_line((0, 0), (3, 4), dxfattribs={"layer": "E-RTE-B01"})
  msp.add_mtext("{\\fArial|b1;Feeder} F-2\\P%%c 2 in", dxfattribs={"insert": (1, 50)})
  msp.add_text("old note", dxfattribs={"layer": "OLD"}).set_placement((0, 60))
  msp.add_blockref("PANEL", (20, 20)).add_auto_attribs({"NAME": "LP-1A"})
  msp.add_linear_dim(base=(0, -5), p1=(0, 0), p2=(10, 0)).render()
  doc.paperspace("Layout1").add_text("SHEET E-601 REV 4").set_placement((100, 10))
  path = tmp_path / "plan.dxf"
  doc.saveas(path)
  return path


def test_dxf_reads_as_layers_text_blocks_and_lengths(drawing):
  text = probe("read", drawing, 1, 400)
  assert "units feet" in text
  assert "E-RTE-B01: LINE 1, LWPOLYLINE 1, length 30.708" in text  # a bulge is an arc
  assert "OLD (off): TEXT 1" in text
  assert text.index("old note") < text.index("Feeder F-2 / \u00d8 2 in") < text.index("SHEET E-601 REV 4")
  assert "paper 0: SHEET E-601 REV 4" in text and "block 'PANEL' | NAME=LP-1A" in text
  assert "measures 10" in text


def test_dxf_layouts_render(drawing, tmp_path):
  pytest.importorskip("pymupdf")
  assert "model space" in probe("render", drawing, 1, 110, 0, 0, 1, 1, tmp_path / "m.png")
  assert "Layout1" in probe("render", drawing, 2, 110, 0, 0, 1, 1, tmp_path / "p.png")
  assert (tmp_path / "m.png").read_bytes()[:4] == b"\x89PNG"


def test_names_include_the_functions_a_workbook_uses(tmp_path):
  wb = openpyxl.Workbook()
  wb.active.append([1, 2, "=SUMPRODUCT(A1:B1)"])
  wb.save(tmp_path / "calc.xlsx")
  wanted = tmp_path / "names.json"
  wanted.write_text(json.dumps(["SUMPRODUCT", "VLOOKUP"]))
  assert json.loads(probe("names", wanted, tmp_path / "calc.xlsx")) == ["VLOOKUP"]


def test_stage_lays_out_what_a_grader_receives(tmp_path):
  out = tmp_path / "output"
  out.mkdir()
  (out / "a.txt").write_text("load=3\n")  # loose and stale: also inside the zip
  (out / "notes.txt").write_text("scratch\n")  # loose, never declared
  with zipfile.ZipFile(out / "submission.zip", "w") as z:
    z.writestr("a.txt", "load=12\n")
    z.writestr("calc/b.csv", "x,y\n1,2\n")
    z.writestr("../escape.txt", "no")
  memo = tmp_path / "memo.txt"
  memo.write_text("memo\n")
  dest = tmp_path / "view"
  printed = probe("stage", dest, tmp_path, out / "submission.zip", memo)
  assert printed.strip() == "staged"
  assert (dest / "output" / "a.txt").read_text() == "load=12\n"
  assert (dest / "output" / "calc" / "b.csv").exists()
  assert (dest / "output" / "submission.zip").exists()
  assert (dest / "memo.txt").read_text() == "memo\n"
  assert not (dest / "output" / "notes.txt").exists()
  assert not (tmp_path / "escape.txt").exists() and not (dest / "escape.txt").exists()
