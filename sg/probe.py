# SPDX-License-Identifier: Apache-2.0
"""Runs inside the task container: reads project files and tests deliverables.

Standard library only; better extractors are used when the container has them.

  probe.py inventory ROOT...        list project files with revision hints
  probe.py read PATH [START COUNT]  any document (DXF too) as numbered text lines
  probe.py render PATH PAGE DPI X0 Y0 X1 Y1 OUT   a page or region as PNG
  probe.py gate PATH...             structural defects of deliverables, JSON
  probe.py digest PATH...           content digest of deliverables, JSON
  probe.py stage DEST OUT PATH...   what a grader receives, archives unpacked
"""

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache", ".apps_data",
             "proc", "sys", "dev"}
OLD = re.compile(r"supersed|obsolete|void|archive|\bold\b|draft|prior|previous|"
                 r"not.for.construction|withdrawn", re.I)
REV = re.compile(r"(?:^|[_\-\s.(])(rev|r|v|ver|mod|addendum|issue)[_\-\s.]?"
                 r"([0-9]{1,3}|[A-H])(?=[_\-\s.)]|$)", re.I)
MARK = re.compile(r"\bTODO\b|\bTBD\b|\bFIXME\b|lorem ipsum|\[(?:insert|your|"
                  r"name|date|enter)[^\]]{0,40}\]|<(?:insert|your)[^>]{0,40}>|"
                  r"\?\?\?", re.I)
MARK_X = re.compile(r"\bXXX+\b")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
TEXT = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".py", ".xml",
        ".html", ".htm", ".eml", ".ifc", ".dxf", ".log", ".ini", ".toml", ".inp",
        ".geojson", ".svg", ".rst", ".tex", ".js", ".css", ".sql", ".epw"}


def files_under(path):
  if os.path.isfile(path):
    yield path
    return
  for base, dirs, names in os.walk(path):
    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
    for name in sorted(names):
      yield os.path.join(base, name)


# --------------------------------------------------------------- inventory


def inventory(roots):
  rows, families = [], {}
  for root in roots:
    for path in files_under(root):
      try:
        size = os.path.getsize(path)
      except OSError:
        continue
      name = os.path.basename(path)
      hints = []
      if OLD.search(path):
        hints.append("maybe superseded")
      rev = REV.search(os.path.splitext(name)[0])
      if rev:
        stem = (os.path.dirname(path), REV.sub("", os.path.splitext(name)[0]).lower())
        families.setdefault(stem, []).append(path)
      rows.append([path, size, hints])
  many = {p for g in families.values() if len(g) > 1 for p in g}
  for row in rows:
    if row[0] in many:
      row[2].append("several revisions exist")
  print("%d files" % len(rows))
  last = None
  for path, size, hints in rows[:400]:
    folder, name = os.path.split(path)
    if folder != last:
      print(folder + "/")
      last = folder
    print("  %s  %s%s" % (name, human(size), ("  <" + "; ".join(hints) + ">") if hints else ""))
  if len(rows) > 400:
    print("... %d more files" % (len(rows) - 400))


def human(n):
  return "%d B" % n if n < 1024 else ("%.0f KB" % (n / 1024.0) if n < 1 << 20 else "%.1f MB" % (n / 1048576.0))


# -------------------------------------------------------------------- read


def docx_lines(data):
  if not zipfile.is_zipfile(io.BytesIO(data)) and b"\0" not in data[:4096]:
    # Plain text saved under a .docx name. A document reader opens it as text, and
    # that text is what a grader receives, so it is read here the same way.
    return data.decode("utf-8", "replace").splitlines()
  z = zipfile.ZipFile(io.BytesIO(data))
  names = z.namelist()
  parts = [n for n in names if re.match(r"word/(header|footer|comments|footnotes)\d*\.xml$", n)]
  out = []

  def text(node):
    bits = []
    for e in node.iter():
      if e.tag == W + "t":
        bits.append(e.text or "")
      elif e.tag == W + "tab":
        bits.append("\t")
      elif e.tag == W + "br":
        bits.append("\n")
      elif e.tag == W + "delText":
        bits.append("[deleted: %s]" % (e.text or ""))
    return "".join(bits)

  def walk(node):
    for child in node:
      if child.tag == W + "p":
        out.append(text(child))
      elif child.tag == W + "tbl":
        for row in child.iter(W + "tr"):
          out.append(" | ".join(text(c).replace("\n", " ") for c in row.findall(W + "tc")))
      elif child.tag in (W + "sdt", W + "sdtContent"):
        walk(child)

  for name in ["word/document.xml"] + sorted(parts):
    root = ET.fromstring(z.read(name))
    if name != "word/document.xml":
      out.append("--- %s" % name)
    body = root.find(W + "body")
    walk(body if body is not None else root)
  return out


def xlsx_sheets(data):
  """Yields (sheet name, state, [(cell, formula, value)]) without openpyxl."""
  z = zipfile.ZipFile(io.BytesIO(data))
  shared = []
  if "xl/sharedStrings.xml" in z.namelist():
    for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(S + "si"):
      shared.append("".join(t.text or "" for t in si.iter(S + "t")))
  rels = {}
  for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
    target = r.get("Target", "")
    rels[r.get("Id")] = target.lstrip("/") if target.startswith("/") else "xl/" + target
  for sheet in ET.fromstring(z.read("xl/workbook.xml")).iter(S + "sheet"):
    part = rels.get(sheet.get(R + "id"), "")
    cells = []
    if part in z.namelist():
      for c in ET.fromstring(z.read(part)).iter(S + "c"):
        f, v, kind = c.find(S + "f"), c.find(S + "v"), c.get("t")
        value = v.text if v is not None else None
        if kind == "s" and value is not None:
          value = shared[int(value)]
        elif kind == "inlineStr":
          value = "".join(t.text or "" for t in c.iter(S + "t"))
        formula = ("=" + (f.text or "(shared)")) if f is not None else None
        if value is not None or formula:
          cells.append((c.get("r"), formula, value))
    yield sheet.get("name"), sheet.get("state") or "visible", cells


def run(args, timeout=120):
  try:
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return p.stdout if p.returncode == 0 else None
  except (OSError, subprocess.TimeoutExpired):
    return None


def pdf_lines(path):
  data = run(["pdftotext", "-layout", path, "-"])
  pages = data.decode("utf-8", "replace").split("\f") if data else None
  if pages is None:
    try:
      import pymupdf as fitz
    except ImportError:
      try:
        import fitz
      except ImportError:
        return ["(no PDF text extractor here; use view to look at the pages)"]
    pages = [p.get_text() for p in fitz.open(path)]
  if pages and not pages[-1].strip():
    pages = pages[:-1]
  out = []
  for n, page in enumerate(pages, 1):
    lines = [l.rstrip() for l in page.splitlines()]
    out.append("=== page %d of %d%s" % (n, len(pages), "" if any(lines) else "  (no text layer: use view)"))
    blank = False
    for l in lines:
      if l or not blank:
        out.append(l)
      blank = not l
  return out


def dxf_pairs(text):
  """(group code, value) pairs of an ASCII DXF; resynchronises on a stray line."""
  lines = text.splitlines()
  i = 0
  while i + 1 < len(lines):
    try:
      code = int(lines[i].strip())
    except ValueError:
      i += 1
      continue
    yield code, lines[i + 1].strip()
    i += 2


def dxf_text(value):
  """Plain text of a TEXT or MTEXT value, without formatting codes."""
  s = re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), value)
  s = s.replace("\\P", " / ").replace("\\~", " ").replace("\\\\", "\x00")
  s = re.sub(r"\\S([^;]*);", lambda m: re.sub(r"[\^#/]", "/", m.group(1)), s)
  s = re.sub(r"\\[ACcFfHQTWp][^;]*;", "", s)
  s = re.sub(r"\\[LlOoKkNX]", "", s).replace("\\{", "\x01").replace("\\}", "\x02")
  s = s.replace("{", "").replace("}", "").replace("\x00", "\\").replace("\x01", "{").replace("\x02", "}")
  for code, char in (("%%c", "\u00d8"), ("%%d", "\u00b0"), ("%%p", "\u00b1"), ("%%u", ""), ("%%o", "")):
    s = re.sub(re.escape(code), char, s, flags=re.I)
  return " ".join(s.split())


def dxf_entities(pairs):
  """Yields entities as dicts: type, codes [(code, value)], space, block, and their
  vertices / attributes folded in (POLYLINE+VERTEX, INSERT+ATTRIB)."""
  section, block, ent, owner, header, var = None, None, None, None, {}, None
  for code, value in pairs:
    if code == 0:
      if ent is not None:
        if ent["type"] in ("VERTEX", "ATTRIB") and owner is not None:
          owner["children"].append(ent)
        else:
          yield ent
      ent = None
      if value == "SECTION":
        section = "?"
      elif value == "ENDSEC":
        section = None
      elif value == "EOF":
        break
      elif value == "BLOCK":
        block = "?"
      elif value == "ENDBLK":
        block = None
      elif value == "SEQEND":
        owner = None
      elif section in ("ENTITIES", "BLOCKS", "TABLES"):
        ent = {"type": value, "codes": [], "children": [], "block": block, "section": section}
        if value in ("POLYLINE", "INSERT"):
          owner = ent
        elif value not in ("VERTEX", "ATTRIB"):
          owner = None
    elif section == "?" and code == 2:
      section = value
    elif section == "HEADER":
      if code == 9:
        var = value
      elif var:
        header.setdefault(var, []).append((code, value))
    elif block == "?" and code == 2:
      block = value
    elif ent is not None:
      ent["codes"].append((code, value))
  if ent is not None:
    yield ent
  yield {"type": "$HEADER", "header": header}


def _g(ent, code, default=None, cast=str):
  for c, v in ent["codes"]:
    if c == code:
      try:
        return cast(v)
      except ValueError:
        return default
  return default


def _pts(ent):
  """Vertices [(x, y, bulge)] of a polyline, LWPOLYLINE or old-style POLYLINE."""
  if ent["type"] == "POLYLINE":
    return [(_g(v, 10, 0.0, float), _g(v, 20, 0.0, float), _g(v, 42, 0.0, float)) for v in ent["children"]]
  pts = []
  for c, v in ent["codes"]:
    try:
      if c == 10:
        pts.append([float(v), 0.0, 0.0])
      elif c == 20 and pts:
        pts[-1][1] = float(v)
      elif c == 42 and pts:
        pts[-1][2] = float(v)
    except ValueError:
      continue
  return [tuple(p) for p in pts]


def _length(pts, closed):
  import math
  total = 0.0
  ring = pts + pts[:1] if closed and len(pts) > 2 else pts
  for (x0, y0, b), (x1, y1, _) in zip(ring, ring[1:]):
    chord = math.hypot(x1 - x0, y1 - y0)
    if b:
      theta = 4 * math.atan(abs(b))
      total += chord * theta / (2 * math.sin(theta / 2)) if theta else chord
    else:
      total += chord
  return total


def dxf_lines(data):
  """A drawing as text: header, layers with counts and lengths, every text in
  reading order with its position, block references with attributes, dimensions,
  and the geometry by layer."""
  import math
  try:
    text = data.decode("utf-8")
  except UnicodeDecodeError:
    text = data.decode("cp1252", "replace")
  if text.startswith("AutoCAD Binary DXF"):
    return ["(binary DXF: read it with ezdxf in bash)"]
  ents = list(dxf_entities(dxf_pairs(text)))
  header = ents.pop()["header"]
  n = lambda v: ("%.4f" % v).rstrip("0").rstrip(".") or "0"
  units = {0: "unitless", 1: "inches", 2: "feet", 4: "mm", 5: "cm", 6: "m"}
  u = next((int(v) for c, v in header.get("$INSUNITS", []) if c == 70 and v.lstrip("-").isdigit()), None)
  out = ["=== DXF %s, units %s; a structured reading by the harness (raw group codes: cat the file)" % (
      next((v for c, v in header.get("$ACADVER", []) if c == 1), "?"),
      units.get(u, "not stated") if u is not None else "not stated")]
  ext = [dict(header.get(k, [])) for k in ("$EXTMIN", "$EXTMAX")]
  if all(e.get(10) and e.get(20) and abs(float(e[10])) < 1e19 for e in ext):
    out.append("extents (%s, %s) to (%s, %s)" % (ext[0][10], ext[0][20], ext[1][10], ext[1][20]))
  layers = {}
  for e in ents:
    if e["section"] == "TABLES" and e["type"] == "LAYER":
      color, flags = _g(e, 62, 7, int), _g(e, 70, 0, int)
      state = ", ".join(s for s, on in (("off", color < 0), ("frozen", flags & 1), ("locked", flags & 4)) if on)
      layers[_g(e, 2, "?")] = {"note": state, "count": {}, "length": 0.0}
  drawn = [e for e in ents if e["section"] in ("ENTITIES", "BLOCKS") and e["type"] not in ("ENDBLK", "BLOCK")]
  paper = lambda e: _g(e, 67, 0, int) == 1 or (e["block"] or "").lower().startswith("*paper_space")
  shown = [e for e in drawn if e["block"] is None or paper(e)]  # what the sheets show directly
  texts, inserts, dims, geometry = [], [], [], {}
  for e in shown:
    kind, layer = e["type"], _g(e, 8, "0")
    info = layers.setdefault(layer, {"note": "not in layer table", "count": {}, "length": 0.0})
    info["count"][kind] = info["count"].get(kind, 0) + 1
    x, y = _g(e, 10, 0.0, float), _g(e, 20, 0.0, float)
    where = "paper" if paper(e) else "model"
    if kind in ("TEXT", "MTEXT", "ATTDEF"):
      body = "".join(v for c, v in e["codes"] if c == 3) + (_g(e, 1, "") or "")
      if kind == "ATTDEF":
        body = "attribute %s default %r" % (_g(e, 2, "?"), body)
      if body.strip():
        texts.append((where, -y, x, "(%s, %s) %s %s: %s" % (n(x), n(y), where, layer, dxf_text(body))))
    elif kind == "INSERT":
      attrs = "; ".join("%s=%s" % (_g(a, 2, "?"), dxf_text(_g(a, 1, "") or "")) for a in e["children"])
      scale = (_g(e, 41, 1.0, float), _g(e, 42, 1.0, float))
      inserts.append("(%s, %s) %s %s: block %r%s%s%s" % (
          n(x), n(y), where, layer, _g(e, 2, "?"),
          "" if scale == (1.0, 1.0) else " scale %s x %s" % (n(scale[0]), n(scale[1])),
          " rotated %s deg" % n(_g(e, 50, 0.0, float)) if _g(e, 50, 0.0, float) else "",
          " | " + attrs if attrs else ""))
    elif kind == "DIMENSION":
      shown_text = dxf_text(_g(e, 1, "") or "")
      measured = _g(e, 42, None, float)
      if measured is None and _g(e, 13) is not None and _g(e, 14) is not None:
        measured = math.hypot(_g(e, 14, 0.0, float) - _g(e, 13, 0.0, float),
                              _g(e, 24, 0.0, float) - _g(e, 23, 0.0, float))
      dims.append("(%s, %s) %s: measures %s%s" % (
          n(_g(e, 11, x, float)), n(_g(e, 21, y, float)), layer,
          n(measured) if measured is not None else "?",
          "" if shown_text in ("", "<>") else ", shows %r" % shown_text))
    else:
      length, desc = None, None
      if kind == "LINE":
        x1, y1 = _g(e, 11, 0.0, float), _g(e, 21, 0.0, float)
        length = math.hypot(x1 - x, y1 - y)
        desc = "LINE (%s, %s) to (%s, %s)" % (n(x), n(y), n(x1), n(y1))
      elif kind in ("LWPOLYLINE", "POLYLINE"):
        pts, closed = _pts(e), bool(_g(e, 70, 0, int) & 1)
        length = _length(pts, closed)
        coords = " ".join("(%s, %s)" % (n(p[0]), n(p[1])) for p in pts[:12])
        desc = "%s %d points%s: %s%s" % (kind, len(pts), ", closed" if closed else "", coords,
                                          " ..." if len(pts) > 12 else "")
      elif kind == "ARC":
        r, a0, a1 = _g(e, 40, 0.0, float), _g(e, 50, 0.0, float), _g(e, 51, 0.0, float)
        length = r * math.radians((a1 - a0) % 360 or 360)
        desc = "ARC centre (%s, %s) r %s from %s to %s deg" % (n(x), n(y), n(r), n(a0), n(a1))
      elif kind == "CIRCLE":
        desc = "CIRCLE centre (%s, %s) r %s" % (n(x), n(y), n(_g(e, 40, 0.0, float)))
      if length is not None:
        info["length"] += length
        desc += ", length %s" % n(length)
      if desc:
        geometry.setdefault(layer, []).append(desc)
  out.append("=== layers: name, state, entities, total length of lines, polylines and arcs")
  for name in sorted(layers):
    info = layers[name]
    counts = ", ".join("%s %d" % kv for kv in sorted(info["count"].items())) or "empty"
    out.append("%s%s: %s%s" % (name, " (%s)" % info["note"] if info["note"] else "", counts,
                               ", length %s" % n(info["length"]) if info["length"] else ""))
  out.append("=== text, top to bottom and left to right: (x, y) space layer: text")
  out += [t[3] for t in sorted(texts)]
  if inserts:
    out.append("=== block references: (x, y) space layer: block, attributes")
    out += inserts
  if dims:
    out.append("=== dimensions: (text position) layer: measured value")
    out += dims
  used = {_g(e, 2) for e in shown if e["type"] == "INSERT"}
  defined = {}
  for e in drawn:
    if e["block"] and not e["block"].startswith("*"):
      d = defined.setdefault(e["block"], [0, []])
      d[0] += 1
      if e["type"] in ("TEXT", "MTEXT", "ATTDEF"):
        d[1].append(dxf_text(_g(e, 2 if e["type"] == "ATTDEF" else 1, "") or ""))
  if defined:
    out.append("=== block definitions: name, entities, the text or attribute tags inside")
    out += ["%s: %d entities%s" % (k, v[0], "; " + ", ".join(t for t in v[1] if t)[:300] if v[1] else "")
            for k, v in sorted(defined.items()) if k in used or v[1]]
  out.append("=== geometry by layer (first 40 per layer)")
  for layer in sorted(geometry):
    rows = geometry[layer]
    out += ["%s %s" % (layer, r) for r in rows[:40]]
    if len(rows) > 40:
      out.append("%s ... %d more" % (layer, len(rows) - 40))
  return out


def dxf_pdf(path, page):
  """Draws a DXF layout (1 = model space, 2.. = the paper layouts) as a PDF."""
  try:
    import ezdxf
    from ezdxf.addons.drawing import Frontend, RenderContext, config, layout, pymupdf
  except ImportError:
    sys.exit("no DXF renderer here (needs ezdxf and pymupdf); read gives the text, blocks and geometry")
  doc = ezdxf.readfile(path)
  names = [name for name in doc.layout_names_in_taborder() if name.lower() != "model"]
  sheets = [doc.modelspace()] + [doc.paperspace(name) for name in names]
  if not 1 <= page <= len(sheets):
    sys.exit("layout %d of %d does not exist (1 = model space, then %s)" % (page, len(sheets), ", ".join(names) or "no paper layouts"))
  backend = pymupdf.PyMuPdfBackend()
  cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
                             color_policy=config.ColorPolicy.BLACK)
  Frontend(RenderContext(doc), backend, config=cfg).draw_layout(sheets[page - 1])
  data = backend.get_pdf_bytes(layout.Page(0, 0, layout.Units.mm), settings=layout.Settings(fit_page=True))
  out = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
  out.write(data)
  out.close()
  print("layout %d of %d: %s" % (page, len(sheets), (["model space"] + names)[page - 1]))
  return out.name


def lines_of(path):
  ext = os.path.splitext(path)[1].lower()
  if ext == ".pdf":
    return pdf_lines(path)
  if os.path.isdir(path):
    return sorted(os.listdir(path))
  with open(path, "rb") as f:
    data = f.read()
  if ext == ".dxf":
    return dxf_lines(data)
  if ext in (".docx", ".docm"):
    return docx_lines(data)
  if ext in (".xlsx", ".xlsm"):
    out = []
    for name, state, cells in xlsx_sheets(data):
      out.append("=== sheet %r%s" % (name, "" if state == "visible" else "  (%s)" % state))
      row, bits = None, []
      for ref, formula, value in cells:
        number = re.sub(r"\D", "", ref)
        if number != row:
          if bits:
            out.append(" | ".join(bits))
          row, bits = number, []
        shown = "" if value is None else str(value)
        if formula:
          shown = "%s {%s}" % (shown if value is not None else "NO CACHED VALUE", formula)
        bits.append("%s: %s" % (ref, shown))
      if bits:
        out.append(" | ".join(bits))
    return out
  if ext == ".pptx":
    z = zipfile.ZipFile(io.BytesIO(data))
    out = []
    for n in sorted(x for x in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", x)):
      out.append("=== " + n)
      out += [t.text for t in ET.fromstring(z.read(n)).iter() if t.tag.endswith("}t") and t.text]
    return out
  if zipfile.is_zipfile(path):
    return ["%s  %d" % (i.filename, i.file_size) for i in zipfile.ZipFile(path).infolist()]
  if ext == ".eml":
    import email
    from email import policy
    m = email.message_from_bytes(data, policy=policy.default)
    out = ["%s: %s" % (k, m[k]) for k in ("From", "To", "Cc", "Date", "Subject") if m[k]]
    body = m.get_body(("plain", "html"))
    out += [""] + (body.get_content().splitlines() if body else [])
    out += ["[attachment: %s]" % a.get_filename() for a in m.iter_attachments()]
    return out
  if b"\0" in data[:4096]:
    return ["(binary file, %d bytes; use bash with a suitable library)" % len(data)]
  return data.decode("utf-8", "replace").splitlines()


def read(path, start=1, count=400):
  lines = lines_of(path)
  start = max(start, 1)
  used = 0
  for n, line in enumerate(lines[start - 1:start - 1 + count], start):
    line = line if len(line) < 3000 else line[:3000] + " ...[line cut]"
    used += len(line) + 7
    if used > 60000:
      print("[stopped at line %d of %d; read on with start=%d]" % (n - 1, len(lines), n))
      return
    print("%5d  %s" % (n, line))
  if start - 1 + count < len(lines):
    print("[%d lines in all; read on with start=%d]" % (len(lines), start + count))


# ------------------------------------------------------------------ render


def render(path, page, dpi, box, out):
  ext = os.path.splitext(path)[1].lower()
  if ext in (".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".odt"):
    folder = tempfile.mkdtemp()
    for tool in ("soffice", "libreoffice"):
      if run([tool, "--headless", "--convert-to", "pdf", "--outdir", folder, path], 180) is not None:
        break
    made = [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".pdf")]
    if not made:
      sys.exit("cannot convert %s to a page image here" % path)
    path, ext = made[0], ".pdf"
  if ext == ".dxf":
    path, ext, page = dxf_pdf(path, page), ".pdf", 1
  try:
    import pymupdf as fitz
  except ImportError:
    try:
      import fitz
    except ImportError:
      fitz = None
  if ext in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
    try:
      import PIL  # a picture keeps its own pixels
      fitz = None
    except ImportError:
      pass
  if fitz:
    doc = fitz.open(path)
    if not 1 <= page <= len(doc):
      sys.exit("page %d of %d does not exist" % (page, len(doc)))
    p = doc[page - 1]
    r = p.rect
    clip = fitz.Rect(r.x0 + box[0] * r.width, r.y0 + box[1] * r.height,
                     r.x0 + box[2] * r.width, r.y0 + box[3] * r.height)
    zoom = dpi / 72.0
    zoom = min(zoom, 2000.0 / max(clip.width, clip.height, 1))
    p.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip).save(out)
    print("page %d of %d, %.0f x %.0f pt" % (page, len(doc), r.width, r.height))
    return
  if ext == ".pdf":
    stem = out[:-4]
    if run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(page), "-l", str(page), "-singlefile", path, stem]) is None:
      sys.exit("no PDF renderer here")
    path = stem + ".png"
  try:
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    im = im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))
    im.thumbnail((2000, 2000))
    im.save(out)
  except ImportError:
    if path != out:
      with open(path, "rb") as f, open(out, "wb") as g:
        g.write(f.read())
  print("image ready")


# -------------------------------------------------------------------- gate


def defects(name, data, depth=0):
  """Returns [(severity, message)]: 'fail' breaks a grader, 'warn' is a risk."""
  ext = os.path.splitext(name)[1].lower()
  found = []
  if not data:
    if os.path.basename(name.rsplit(" > ", 1)[-1]).startswith("."):
      return []  # an empty .keep only holds a folder open; no reader opens it
    return [("fail", "%s is empty" % name)]
  text = None
  try:
    if ext in (".xlsx", ".xlsm"):
      blank, broken, total = [], [], 0
      for sheet, _, cells in xlsx_sheets(data):
        for ref, formula, value in cells:
          total += 1
          if formula and value is None:
            blank.append("%s!%s" % (sheet, ref))
          if isinstance(value, str) and re.match(r"#(REF|DIV/0|VALUE|NAME|N/A|NUM|NULL)", value):
            broken.append("%s!%s=%s" % (sheet, ref, value))
      if not total:
        found.append(("fail", "%s has no filled cells" % name))
      if blank:
        found.append(("fail", "%s: %d formula cells hold no computed value (%s); a reader of values sees "
                      "them empty. Recalculate with LibreOffice headless, or write the values." %
                      (name, len(blank), ", ".join(blank[:4]))))
      if broken:
        found.append(("fail", "%s: error values in cells (%s)" % (name, ", ".join(broken[:4]))))
      text = "\n".join(str(v) for _, _, c in xlsx_sheets(data) for _, _, v in c if v)
    elif ext in (".docx", ".docm"):
      text = "\n".join(docx_lines(data))
      if len(text.strip()) < 40:
        found.append(("fail", "%s holds almost no text" % name))
    elif ext == ".json":
      json.loads(data.decode("utf-8-sig"))
    elif ext in (".csv", ".tsv"):
      text = data.decode("utf-8-sig")
      rows = [r for r in csv.reader(io.StringIO(text), delimiter="\t" if ext == ".tsv" else ",") if r]
      if len(rows) < 2:
        found.append(("warn", "%s has no data rows" % name))
      off = [n + 1 for n, r in enumerate(rows) if n and len(r) != len(rows[0])]
      if off:
        # a reader by header (csv.DictReader, pandas) shifts or rejects these rows
        found.append(("fail", "%s: %d rows do not have the header's %d columns (rows %s); quote fields "
                      "that contain the delimiter, or write the file with the csv module" %
                      (name, len(off), len(rows[0]), ", ".join(map(str, off[:5])))))
    elif ext == ".pdf":
      if not data.startswith(b"%PDF") or b"%%EOF" not in data[-2048:]:
        found.append(("fail", "%s is not a complete PDF" % name))
    elif ext == ".py":
      compile(data.decode("utf-8"), name, "exec")
    elif ext == ".dxf":
      body = data.decode("utf-8", "replace")
      if "ENTITIES" not in body or not body.rstrip().endswith("EOF"):
        found.append(("fail", "%s is not a complete DXF" % name))
    elif ext == ".ifc":
      body = data.decode("utf-8", "replace")
      if "ISO-10303-21;" not in body[:200] or "END-ISO-10303-21;" not in body[-200:]:
        found.append(("fail", "%s is not a complete IFC file" % name))
    elif ext == ".zip" and depth < 2:
      z = zipfile.ZipFile(io.BytesIO(data))
      bad = z.testzip()
      if bad:
        found.append(("fail", "%s: member %s is corrupt" % (name, bad)))
      members = [i for i in z.infolist() if not i.is_dir()]
      if not members:
        found.append(("fail", "%s is an empty archive" % name))
      tops = {i.filename.split("/")[0] for i in members}
      if len(tops) == 1 and all("/" in i.filename for i in members):
        found.append(("warn", "%s: everything sits in one folder %r; check whether the files belong at the "
                      "archive root" % (name, tops.pop())))
      for i in members:
        found += defects("%s > %s" % (name, i.filename), z.read(i), depth + 1)
    elif ext in (".md", ".txt", ".html"):
      text = data.decode("utf-8", "replace")
  except Exception as exc:  # any parser failure is the defect we look for
    found.append(("fail", "%s cannot be opened as %s: %s: %s" % (name, ext, type(exc).__name__, exc)))
  if text:
    hits = sorted({m.group(0) for p in (MARK, MARK_X) for m in p.finditer(text)})
    if hits:
      found.append(("warn", "%s still holds placeholder text: %s" % (name, ", ".join(hits[:5]))))
  return found


def gate(paths):
  out = []
  for path in paths:
    if not os.path.exists(path):
      out.append(["fail", "%s does not exist" % path])
      continue
    targets = list(files_under(path))
    if not targets:
      out.append(["fail", "%s is an empty folder" % path])
    for t in targets[:60]:
      with open(t, "rb") as f:
        out += [list(x) for x in defects(t, f.read())]
  print(json.dumps(out))


def texts(name, data, depth=0):
  """Yields the searchable text of a deliverable: content, sheet and member names."""
  ext = os.path.splitext(name)[1].lower()
  yield os.path.basename(name)
  try:
    if ext in (".xlsx", ".xlsm"):
      for sheet, _, cells in xlsx_sheets(data):
        yield sheet
        yield "\n".join(str(v) for _, _, v in cells if v is not None)
        yield "\n".join(f for _, f, _ in cells if f)  # a brief may name the functions to use
    elif ext in (".docx", ".docm"):
      yield "\n".join(docx_lines(data))
    elif ext == ".zip" and depth < 2:
      z = zipfile.ZipFile(io.BytesIO(data))
      for i in z.infolist():
        if not i.is_dir():
          for t in texts(i.filename, z.read(i), depth + 1):
            yield t
    elif ext == ".pdf":
      with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(data)
      yield "\n".join(pdf_lines(f.name))
      os.unlink(f.name)
    elif b"\0" not in data[:4096]:
      yield data.decode("utf-8", "replace")
  except Exception:  # an unreadable file is the structure test's business
    return


def names(listing, paths):
  """Prints the brief's names that no deliverable contains, as JSON."""
  with open(listing, encoding="utf-8") as f:
    wanted = json.load(f)
  found = []
  for path in paths:
    for t in files_under(path) if os.path.exists(path) else []:
      with open(t, "rb") as f:
        found += list(texts(t, f.read()))
  blob = "\n".join(found).lower()
  squeezed = re.sub(r"[\s_\-]+", "", blob)
  missing = [w for w in wanted
             if w.lower() not in blob and re.sub(r"[\s_\-]+", "", w.lower()) not in squeezed]
  print(json.dumps(missing))


STAGE_LIMIT = 300 << 20  # bytes a staged copy may unpack


def stage(dest, out, paths):
  """Lays out what a grader receives: each deliverable at its place under `out`,
  a .zip also unpacked beside itself. Checks then see the archive's content,
  not stale loose files. Prints "staged", or nothing when it cannot be built."""
  import shutil
  shutil.rmtree(dest, ignore_errors=True)
  os.makedirs(dest)
  budget = STAGE_LIMIT
  for path in paths:
    if not os.path.exists(path):
      continue
    rel = os.path.relpath(path, out)
    if rel.startswith(".."):
      return
    target = os.path.join(dest, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if path.lower().endswith(".zip") and zipfile.is_zipfile(path):
      beside = os.path.realpath(os.path.dirname(target))
      with zipfile.ZipFile(path) as z:
        for info in z.infolist():
          spot = os.path.realpath(os.path.join(beside, info.filename))
          budget -= info.file_size
          if budget < 0:
            return
          if not spot.startswith(beside + os.sep) or info.is_dir():
            continue
          os.makedirs(os.path.dirname(spot), exist_ok=True)
          with z.open(info) as src, open(spot, "wb") as dst:
            shutil.copyfileobj(src, dst)
  for path in paths:  # a deliverable itself wins over a member of the same name
    if not os.path.exists(path):
      continue
    target = os.path.join(dest, os.path.relpath(path, out))
    if os.path.isdir(path):
      shutil.copytree(path, target, dirs_exist_ok=True)
    else:
      shutil.copy2(path, target)
  print("staged")


def digest(paths):
  out = {}
  for path in paths:
    h = hashlib.sha256()
    if os.path.exists(path):
      for t in files_under(path):
        with open(t, "rb") as f:
          h.update(t.encode("utf-8", "replace") + b"\0" + hashlib.sha256(f.read()).digest())
      out[path] = h.hexdigest()[:16]
    else:
      out[path] = None
  print(json.dumps(out))


if __name__ == "__main__":
  if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
  what, a = sys.argv[1], sys.argv[2:]
  if what == "inventory":
    inventory(a)
  elif what == "read":
    read(a[0], *(int(x) for x in a[1:3]))
  elif what == "render":
    render(a[0], int(a[1]), int(a[2]), [float(x) for x in a[3:7]], a[7])
  elif what == "gate":
    gate(a)
  elif what == "names":
    names(a[0], a[1:])
  elif what == "digest":
    digest(a)
  elif what == "stage":
    stage(a[0], a[1], a[2:])
