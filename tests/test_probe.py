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
