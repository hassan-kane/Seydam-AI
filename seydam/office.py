"""Documents bureautiques : lecture (Word, Excel, PowerPoint, OpenDocument, PDF, RTF) en Markdown pour le modèle,
et création de fichiers Word et Excel à partir d'une description JSON."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

WORD_EXT = {".docx", ".docm", ".odt", ".rtf"}
SHEET_EXT = {".xlsx", ".xlsm", ".xls", ".ods", ".csv", ".tsv"}
SLIDE_EXT = {".pptx", ".odp"}
OFFICE_EXT = WORD_EXT | SHEET_EXT | SLIDE_EXT | {".pdf"}
MAX_ROWS = 200      # lignes montrées par feuille (le fichier entier reste disponible pour run_python)
MAX_COLS = 30
NO_TEXT = "[PDF sans texte]"


def _md_cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace("|", "\\|").replace("\n", " ").strip()


def _md_table(rows: list[list]) -> str:
    rows = [r[:MAX_COLS] for r in rows if any(c not in (None, "") for c in r)]
    if not rows:
        return "(vide)"
    w = max(len(r) for r in rows)
    rows = [list(r) + [None] * (w - len(r)) for r in rows]
    out = ["| " + " | ".join(_md_cell(c) or " " for c in rows[0]) + " |", "|" + "---|" * w]
    out += ["| " + " | ".join(_md_cell(c) for c in r) + " |" for r in rows[1:]]
    return "\n".join(out)


# ── Lecture ───────────────────────────────────────────────────────────────────
def _docx(data: bytes) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(io.BytesIO(data))
    out = []
    for el in d.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, d)
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            m = re.match(r"(?:Heading|Titre)\s*(\d)", style)
            if m:
                out.append("#" * min(int(m[1]), 6) + " " + t)
            elif style in ("Title", "Titre"):
                out.append("# " + t)
            elif "List" in style or "Liste" in style:
                out.append("- " + t)
            else:
                out.append(t)
        elif tag == "tbl":
            tb = Table(el, d)
            out.append(_md_table([[c.text for c in r.cells] for r in tb.rows]))
    return "\n\n".join(out)


def _sheet_md(name: str, rows: list[list]) -> str:
    rows = [r for r in rows if any(c not in (None, "") for c in r)]
    ncol = max((len(r) for r in rows), default=0)
    head = f"## Feuille « {name} » — {len(rows)} lignes, {ncol} colonnes"
    if not rows:
        return head + "\n(vide)"
    head += "\nEn-têtes : " + ", ".join(_md_cell(c) for c in rows[0][:MAX_COLS] if c not in (None, ""))
    body = _md_table(rows[:MAX_ROWS + 1])
    more = f"\n(… {len(rows) - MAX_ROWS - 1} lignes de plus non affichées : utilise run_python avec pandas pour tout analyser.)" if len(rows) > MAX_ROWS + 1 else ""
    return f"{head}\n\n{body}{more}"


def sheets(name: str, data: bytes) -> list[tuple[str, list[list]]]:
    """Feuilles d'un classeur : [(nom, lignes)]. Valeurs calculées (pas les formules)."""
    ext = Path(name).suffix.lower()
    if ext in (".csv", ".tsv"):
        text = data.decode("utf-8-sig", "replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel_tab if ext == ".tsv" else csv.excel
        return [(Path(name).stem, list(csv.reader(io.StringIO(text), dialect)))]
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        # valeurs calculées par Excel ; une formule jamais calculée (fichier créé par un programme) est montrée telle quelle
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        wf = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
        try:
            out = []
            for ws, fs in zip(wb.worksheets, wf.worksheets):
                rows = []
                for rv, rf in zip(ws.iter_rows(values_only=True), fs.iter_rows(values_only=True)):
                    rows.append([f if v is None and isinstance(f, str) and f.startswith("=") else v for v, f in zip(rv, rf)])
                out.append((ws.title, rows))
            return out
        finally:
            wb.close(); wf.close()
    if ext == ".xls":
        import xlrd
        wb = xlrd.open_workbook(file_contents=data)
        return [(s.name, [s.row_values(i) for i in range(s.nrows)]) for s in wb.sheets()]
    if ext == ".ods":
        return _ods(data)
    return []


def _odf_xml(data: bytes) -> ET.Element:
    return ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("content.xml"))


def _odf_text(el: ET.Element) -> str:
    return "".join(el.itertext()).strip()


def _ods(data: bytes) -> list[tuple[str, list[list]]]:
    ns = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0", "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0"}
    rep = "{%s}number-columns-repeated" % ns["table"]
    out = []
    for t in _odf_xml(data).iter("{%s}table" % ns["table"]):
        rows = []
        for r in t.iter("{%s}table-row" % ns["table"]):
            row = []
            for c in r.iter("{%s}table-cell" % ns["table"]):
                v = c.get("{%s}value" % ns["office"]) or _odf_text(c)
                row += [v] * min(int(c.get(rep, "1")), MAX_COLS)
            while row and row[-1] in ("", None):
                row.pop()
            rows.append(row)
        out.append((t.get("{%s}name" % ns["table"]) or "Feuille", rows))
    return out


def _odt(data: bytes) -> str:
    text_ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    out = []
    for el in _odf_xml(data).iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if el.tag.startswith("{%s}" % text_ns) and tag in ("h", "p"):
            t = _odf_text(el)
            if t:
                lvl = int(el.get("{%s}outline-level" % text_ns, "1") or 1)
                out.append(("#" * min(lvl, 6) + " " + t) if tag == "h" else t)
    return "\n\n".join(out)


def _pptx(data: bytes) -> str:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    out = []
    for i, s in enumerate(prs.slides, 1):
        title = s.shapes.title.text.strip() if s.shapes.title is not None and s.shapes.title.has_text_frame else ""
        parts = [f"## Diapositive {i}" + (f" — {title}" if title else "")]
        for sh in s.shapes:
            if sh.has_text_frame and (s.shapes.title is None or sh.shape_id != s.shapes.title.shape_id):
                t = "\n".join(p.text for p in sh.text_frame.paragraphs if p.text.strip())
                if t:
                    parts.append(t)
            if getattr(sh, "has_table", False) and sh.has_table:
                parts.append(_md_table([[c.text for c in r.cells] for r in sh.table.rows]))
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            n = s.notes_slide.notes_text_frame.text.strip()
            if n:
                parts.append(f"Notes : {n}")
        out.append("\n".join(parts))
    return "\n\n".join(out)


def _odp(data: bytes) -> str:
    draw = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
    out = []
    for i, page in enumerate(_odf_xml(data).iter("{%s}page" % draw), 1):
        lines = [_odf_text(p) for p in page.iter() if p.tag.rsplit("}", 1)[-1] in ("p", "h") and _odf_text(p)]
        out.append(f"## Diapositive {i}\n" + "\n".join(lines))
    return "\n\n".join(out)


def _pdf(data: bytes) -> str | None:
    from pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:  # noqa: BLE001
                return "[PDF protégé par un mot de passe : son texte ne peut pas être lu. Demande à l'utilisateur une version non protégée.]"
        pages = [(p.extract_text() or "").strip() for p in r.pages]
    except Exception:  # noqa: BLE001 — PDF corrompu
        return None
    if not any(pages):
        return (f"{NO_TEXT} Ce PDF de {len(pages)} page(s) ne contient aucun texte lisible (document scanné ou fait d'images). "
                "Dis-le à l'utilisateur et propose-lui d'envoyer une capture ou une photo des pages, que le modèle de vision peut lire.")
    if len(pages) == 1:
        return pages[0]
    return "\n\n".join(f"## Page {i}\n{t}" for i, t in enumerate(pages, 1) if t)


def _rtf(data: bytes) -> str:
    t = data.decode("latin-1", "replace")
    t = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes.fromhex(m[1]).decode("cp1252", "replace"), t)
    t = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m[1]) % 65536), t)
    t = re.sub(r"\{\\\*[^{}]*\}|\{\\(fonttbl|colortbl|stylesheet|info)[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", t)
    t = re.sub(r"\\(par|line)\b ?", "\n", t)
    t = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def read(name: str, data: bytes) -> str | None:
    """Texte Markdown d'un document bureautique ou PDF ; None si le format n'est pas géré ou le fichier illisible."""
    ext = Path(name).suffix.lower()
    try:
        if ext == ".pdf":
            return _pdf(data)
        if ext in (".docx", ".docm"):
            return _docx(data)
        if ext == ".odt":
            return _odt(data)
        if ext == ".rtf":
            return _rtf(data)
        if ext in SHEET_EXT:
            return "\n\n".join(_sheet_md(n, r) for n, r in sheets(name, data)) or None
        if ext == ".pptx":
            return _pptx(data)
        if ext == ".odp":
            return _odp(data)
    except (zipfile.BadZipFile, KeyError, ValueError, ET.ParseError, OSError):  # fichier abîmé ou mal nommé
        return None
    except Exception:  # noqa: BLE001 — bibliothèque tierce sur un fichier inattendu
        return None
    return None


def data_profile(name: str, data: bytes) -> str:
    """Résumé d'un classeur pour le modèle (feuilles, tailles, en-têtes, aperçu), comme le kit Données pour les CSV."""
    sh = sheets(name, data)
    lines = [f"Classeur « {name} » : {len(sh)} feuille(s). Disponible dans le bac à sable : pd.read_excel('{name}', sheet_name=None) pour tout lire."]
    for n, rows in sh:
        rows = [r for r in rows if any(c not in (None, "") for c in r)]
        lines.append("")
        lines.append(_sheet_md(n, rows[:31]) if len(rows) > 31 else _sheet_md(n, rows))
        if len(rows) > 31:
            lines[-1] = lines[-1].split("\n(…")[0] + f"\n(aperçu des 30 premières lignes sur {len(rows)})"
    return "\n".join(lines)


# ── Création ──────────────────────────────────────────────────────────────────
PRESENTATION = ("PowerPoint : slides = liste de {layout (title pour l'ouverture, section pour un intercalaire, content), title, subtitle?, bullets? (une liste dans la liste = sous-puces), "
                "columns? (deux objets {title, bullets}), rows? (tableau, 1re ligne = en-têtes), chart? ({type: column|bar|line|pie|area|doughnut, categories, series:[{name, values}]}), notes?}. "
                "Six puces courtes au plus par diapositive, les détails dans notes ; tout est dans la langue de la demande. N'invente pas de chiffres : sans source, présente-les comme des exemples à remplacer.")
TOOL = {"type": "function", "function": {
    "name": "create_document",
    "description": "Crée un fichier Word (.docx), PowerPoint (.pptx), Markdown (.md) ou Excel (.xlsx). Word, PowerPoint et Markdown s'ouvrent à côté de la conversation, Excel se télécharge. "
                   "Word et Markdown : blocks = liste de {type: heading (text, level 1-4) | paragraph (text) | bullets (items) | numbered (items) | table (rows, la 1re ligne = en-têtes) | page_break}. "
                   + PRESENTATION + " Excel : sheets = liste de {name, headers, rows, widths?} ; une cellule qui commence par « = » est une formule (ex. =SUM(B2:B10)).",
    "parameters": {"type": "object", "properties": {
        "filename": {"type": "string", "description": "nom du fichier avec extension .docx, .pptx, .md ou .xlsx"},
        "title": {"type": "string", "description": "titre du document (facultatif)"},
        "blocks": {"type": "array", "items": {"type": "object"}},
        "slides": {"type": "array", "items": {"type": "object"}, "description": "PowerPoint : les diapositives"},
        "sheets": {"type": "array", "items": {"type": "object"}}},
        "required": ["filename"]}}}


def _cell_value(v):
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("="):
            return s
        if re.fullmatch(r"-?\d+(?:[.,]\d+)?", s):
            return float(s.replace(",", ".")) if re.search(r"[.,]", s) else int(s)
    return v


def _xlsx_build(spec: dict, ch: dict | None = None) -> bytes:
    import openpyxl
    from .charte import texte_sur
    fond, police = (ch["couleurs"]["accent1"], ch["textes"]) if ch else ("1F5C8B", None)
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for i, sh in enumerate(spec.get("sheets") or [{"name": "Feuille1"}]):
        ws = wb.create_sheet(re.sub(r"[\[\]:*?/\\]", "_", str(sh.get("name") or f"Feuille{i + 1}"))[:31])
        headers = sh.get("headers") or []
        if headers:
            ws.append([str(h) for h in headers])
            for c in ws[1]:
                c.font = Font(bold=True, color=texte_sur(fond), **({"name": police} if police else {})); c.fill = PatternFill("solid", fgColor=fond)
            ws.freeze_panes = "A2"
        for r in sh.get("rows") or []:
            ws.append([_cell_value(v) for v in (r if isinstance(r, list) else [r])])
        for r in ws.iter_rows(min_row=2 if headers else 1) if police else ():
            for c in r:
                c.font = Font(name=police)
        widths = sh.get("widths") or []
        for j in range(1, ws.max_column + 1):
            col = get_column_letter(j)
            w = widths[j - 1] if j - 1 < len(widths) else min(60, max(8, *(len(str(c.value or "")) + 2 for c in ws[col])))
            ws.column_dimensions[col].width = w
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def outil() -> dict:
    """Outil de création, avec ce que le modèle doit savoir de la charte graphique quand il y en a une."""
    import json
    from . import charte
    c = charte.active()
    if not c:
        return TOOL
    t = json.loads(json.dumps(TOOL))
    t["function"]["description"] += charte.pour_outil(c)
    t["function"]["parameters"]["properties"]["charte"] = {"type": "boolean", "description": "false seulement si l'utilisateur demande un document sans la charte"}
    return t


def create(spec: dict) -> tuple[str, bytes]:
    """(nom, contenu) du fichier décrit par spec. Lève ValueError si la description est inutilisable."""
    from . import charte
    ch = charte.active() if spec.get("charte") is not False else None
    name = re.sub(r'[<>:"|?*\\/]', "_", str(spec.get("filename") or "").strip()) or "document.docx"
    ext = Path(name).suffix.lower()
    if ext not in (".docx", ".xlsx", ".md", ".pptx"):
        ext = ".xlsx" if spec.get("sheets") else ".pptx" if spec.get("slides") else ".docx"
        name = Path(name).stem + ext
    if ext == ".pptx":
        if not spec.get("slides"):
            raise ValueError("slides est vide : décris chaque diapositive (layout, title, bullets…).")
        from . import presentations_modele
        return name, presentations_modele.nouveau(spec["slides"], str(spec.get("title") or ""), ch)
    if ext in (".docx", ".md"):
        if not (spec.get("blocks") or spec.get("title")):
            raise ValueError("blocks est vide : décris le contenu du document.")
        from . import documents
        blocs = documents._blocs_propres(spec["blocks"]) if spec.get("blocks") else []
        if ch and ext == ".docx":
            return name, charte.word(blocs, str(spec.get("title") or ""), ch)
        return name, documents.FORMATS[ext].nouveau(blocs, str(spec.get("title") or ""))
    if not spec.get("sheets"):
        raise ValueError("sheets est vide : décris au moins une feuille (name, headers, rows).")
    return name, _xlsx_build(spec, ch)
