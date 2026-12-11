"""Fichiers d'essai fabriqués de toutes pièces (aucun fichier réel de l'utilisateur) : PDF, Word, Excel, PowerPoint, OpenDocument, RTF."""
import io
import zipfile


def pdf(pages: list[str]) -> bytes:
    """PDF minimal valide, une ligne de texte par page (accents en WinAnsi)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for t in pages:
        raw = t.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        stream = b"BT /F1 14 Tf 72 720 Td (" + raw + b") Tj ET" if t else b""
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {len(objs)} 0 R >>")
        kids.append(len(objs))
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + (o if isinstance(o, bytes) else o.encode()) + b"\nendobj\n")
    x = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs))
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode())
    return out.getvalue()


def docx() -> bytes:
    import docx as d
    doc = d.Document()
    doc.add_heading("Rapport annuel", 1)
    doc.add_paragraph("Le chiffre d'affaires progresse de 12 %.")
    doc.add_paragraph("Point fort", style="List Bullet")
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Région", "Ventes", "Nord", "1200"
    b = io.BytesIO(); doc.save(b); return b.getvalue()


def xlsx(rows: int = 3) -> bytes:
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Ventes"
    ws.append(["Mois", "Montant"])
    for i in range(rows):
        ws.append([f"M{i + 1}", (i + 1) * 10])
    ws.append(["Total", f"=SUM(B2:B{rows + 1})"])
    wb.create_sheet("Notes").append(["Remarque", "ok"])
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def pptx() -> bytes:
    from pptx import Presentation
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Stratégie 2027"
    s.placeholders[1].text = "Ouvrir deux magasins"
    s.notes_slide.notes_text_frame.text = "Parler du budget"
    b = io.BytesIO(); p.save(b); return b.getvalue()


def _odf(mime: str, body: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("mimetype", mime)
        z.writestr("content.xml", '<?xml version="1.0" encoding="UTF-8"?><office:document-content '
                   'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
                   'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0">'
                   f"<office:body>{body}</office:body></office:document-content>")
    return b.getvalue()


def odt() -> bytes:
    return _odf("application/vnd.oasis.opendocument.text",
                '<office:text><text:h text:outline-level="2">Compte rendu</text:h><text:p>Réunion du lundi.</text:p></office:text>')


def ods() -> bytes:
    return _odf("application/vnd.oasis.opendocument.spreadsheet",
                '<office:spreadsheet><table:table table:name="Budget"><table:table-row><table:table-cell><text:p>Poste</text:p></table:table-cell>'
                '<table:table-cell><text:p>Coût</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell><text:p>Loyer</text:p></table:table-cell>'
                '<table:table-cell office:value="800"><text:p>800</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet>')


def odp() -> bytes:
    return _odf("application/vnd.oasis.opendocument.presentation",
                '<office:presentation><draw:page><draw:frame><draw:text-box><text:p>Bienvenue</text:p></draw:text-box></draw:frame></draw:page></office:presentation>')


def rtf() -> bytes:
    return rb"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\f0 Lettre de motivation\par Je suis tr\'e8s int\'e9ress\'e9.\par}"
