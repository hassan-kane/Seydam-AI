"""Charte graphique : lecture d'un modèle, d'un logo ou d'un PDF, puis application aux documents."""
import io
import zipfile

import docx
import pytest
from docx.shared import Cm, RGBColor
from PIL import Image, ImageDraw
from pptx import Presentation

from seydam import charte as C
from seydam import documents as D
from seydam import office
from seydam import presentations as P
from seydam import presentations_modele as PM

BLEU, VERT, ORANGE = "0B3D91", "00843D", "FF6B00"


@pytest.fixture(autouse=True)
def dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "base", lambda: tmp_path / "charte")


def logo(couleur="#00843D", fmt="PNG"):
    im = Image.new("RGBA" if fmt == "PNG" else "RGB", (600, 200), (255, 255, 255, 0) if fmt == "PNG" else "white")
    ImageDraw.Draw(im).rectangle((60, 50, 540, 150), fill=couleur)
    b = io.BytesIO(); im.save(b, fmt)
    return b.getvalue()


def modele_pptx():
    """Modèle d'entreprise : thème, polices, logo dans le masque, une diapositive d'exemple."""
    prs = PM.modele()
    PM.theme(prs, {**C.DEFAUT, "dk2": BLEU, "accent1": VERT, "accent2": ORANGE}, "Georgia", "Verdana")
    C._pose_logo(prs.slide_master, prs.slide_master.part, logo(), 100000, 100000, 900000, 300000, False)
    PM.ajouter(prs, {"title": "Exemple à jeter", "bullets": ["x"]})
    b = io.BytesIO(); prs.save(b)
    return b.getvalue()


def test_palette_lisible():
    p = C.palette([ORANGE])
    assert p["accent1"] == ORANGE and C.contraste(p["dk2"], "FFFFFF") >= 8 and len({p[f"accent{i}"] for i in range(1, 7)}) == 6
    p = C.palette(["FFFFFF", "777777", BLEU, VERT])
    assert p["dk2"] == BLEU and p["accent1"] == VERT
    assert C.palette(["808080"]) == C.DEFAUT
    assert C.texte_sur("FFD200") != "FFFFFF" and C.texte_sur(BLEU) == "FFFFFF"


def test_modele_powerpoint():
    assert C.lire() is None and C.active() is None
    c = C.importer("Charte_ACME.potx", modele_pptx())
    assert c["trouve"] == ["couleurs", "polices", "modele", "logo"] and c["nom"] == "Charte ACME"
    assert (c["couleurs"]["dk2"], c["couleurs"]["accent1"], c["titres"], c["textes"]) == (BLEU, VERT, "Georgia", "Verdana") and c["logo"]
    _, d = office.create({"filename": "a.pptx", "slides": [{"layout": "title", "title": "Bilan"}, {"title": "Ventes", "rows": [["A", "B"], ["1", "2"]]}]})
    w = P.Pptx(d)
    assert [b["text"] for b in w.blocs() if b["type"] == "title"] == ["Bilan", "Ventes"]
    with zipfile.ZipFile(io.BytesIO(d)) as z:
        assert not any("Exemple" in z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
        t = z.read("ppt/theme/theme1.xml").decode()
    assert VERT in t and 'typeface="Georgia"' in t


def test_gabarit_potx(tmp_path):
    """Un vrai .potx déclare un autre type de contenu, que les bibliothèques refusent."""
    b = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(modele_pptx())) as z, zipfile.ZipFile(b, "w") as s:
        for n in z.namelist():
            s.writestr(n, z.read(n).replace(b"presentation.main+xml", b"template.main+xml") if n == "[Content_Types].xml" else z.read(n))
    with pytest.raises(ValueError):
        Presentation(io.BytesIO(b.getvalue()))
    assert ".pptx" in C.importer("m.potx", b.getvalue())["modeles"]
    assert Presentation(io.BytesIO(C.gabarit(C.lire(), ".pptx")))


def test_logo_seul_puis_document_word():
    c = C.importer("logo.jpg", logo(fmt="JPEG"))
    assert c["trouve"] == ["couleurs", "logo"] and C.contraste(c["couleurs"]["accent1"], VERT) < 1.2
    C.regler({"titres": "Georgia", "textes": "Verdana", "couleurs": {"dk2": "#0b3d91"}})
    _, d = office.create({"filename": "note.docx", "title": "Note", "blocks": [{"type": "heading", "level": 1, "text": "Un"}, {"type": "paragraph", "text": "Texte"},
                                                                               {"type": "table", "rows": [["A", "B"], ["1", "2"]]}]})
    x = docx.Document(io.BytesIO(d))
    assert x.styles["Heading 1"].font.color.rgb == RGBColor.from_string(BLEU) and x.styles["Heading 1"].font.name == "Georgia" and x.styles["Normal"].font.name == "Verdana"
    assert "w:drawing" in x.sections[0].header._element.xml and C.lire()["couleurs"]["accent1"] in x.tables[0]._tbl.xml
    assert [(p.text, p.style.name) for p in x.paragraphs][:3] == [("Note", "Title"), ("Un", "Heading 1"), ("Texte", "Normal")]
    _, d = office.create({"filename": "note.docx", "charte": False, "blocks": [{"type": "paragraph", "text": "Texte"}]})
    assert "w:drawing" not in docx.Document(io.BytesIO(d)).sections[0].header._element.xml
    import openpyxl
    _, d = office.create({"filename": "t.xlsx", "sheets": [{"name": "F", "headers": ["A"], "rows": [[1]]}]})
    ws = openpyxl.load_workbook(io.BytesIO(d)).active
    assert ws["A1"].fill.fgColor.rgb.endswith(C.lire()["couleurs"]["accent1"]) and ws["A2"].font.name == "Verdana"


def test_modele_word_garde_page_et_entete():
    m = docx.Document()
    m.sections[0].left_margin = Cm(4)
    m.sections[0].header.paragraphs[0].text = "ACME SA"
    m.styles["Heading 1"].font.color.rgb = RGBColor.from_string(ORANGE)
    m.add_heading("Exemple", 1); m.add_paragraph("à jeter")
    b = io.BytesIO(); m.save(b)
    assert ".docx" in C.importer("m.docx", b.getvalue())["modeles"]
    _, d = office.create({"filename": "a.docx", "title": "Offre", "blocks": [{"type": "paragraph", "text": "Bonjour"}]})
    x = docx.Document(io.BytesIO(d))
    assert [p.text for p in x.paragraphs if p.text] == ["Offre", "Bonjour"] and x.sections[0].header.paragraphs[0].text == "ACME SA"
    assert abs(x.sections[0].left_margin - Cm(4)) < 1000 and x.styles["Heading 1"].font.color.rgb == RGBColor.from_string(ORANGE)


def test_appliquer_a_un_document_ouvert():
    with pytest.raises(D.DocumentError, match="aucune charte"):
        D.Word(D.Word.nouveau([])).appliquer([{"op": "charte"}])
    C.importer("l.png", logo()); C.regler({"titres": "Georgia", "textes": "Verdana"})
    w = D.Word(D.Word.nouveau([{"type": "heading", "level": 2, "text": "Titre"}, {"type": "paragraph", "text": "Corps"}]))
    w.appliquer([{"op": "format", "all": True, "font": "Arial", "color": "#FF0000"}, {"op": "charte"}])
    assert "Arial" not in w.doc.element.xml and w.doc.styles["Heading 2"].font.name == "Georgia"
    w2 = P.Pptx(PM.nouveau([{"title": "T", "bullets": ["a"]}]))
    w2.appliquer([{"op": "format", "type": "title", "font": "Arial"}, {"op": "charte"}])
    w2.appliquer([{"op": "charte"}])
    d = w2.octets()
    with zipfile.ZipFile(io.BytesIO(d)) as z:
        assert "Arial" not in z.read("ppt/slides/slide1.xml").decode() and z.read("ppt/slideMasters/slideMaster1.xml").decode().count("Logo charte") == 1


def test_charte_en_pdf():
    c, p = C._pdf(_pdf("Couleur principale #00843D  Secondaire RVB 255 / 107 / 0"))
    assert c == [VERT, ORANGE] and p == ["Helvetica"]


def _pdf(t):
    """PDF minimal, une ligne de texte."""
    s = f"BT /F1 12 Tf 40 700 Td ({t}) Tj ET".encode()
    o = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
         b"<</Length %d>>stream\n" % len(s) + s + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    b, pos = b"%PDF-1.4\n", []
    for i, x in enumerate(o, 1):
        pos.append(len(b)); b += b"%d 0 obj" % i + x + b"endobj\n"
    return b + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in pos) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(b)


def test_refus_et_retrait():
    for nom, d in (("x.txt", b"a"), ("x.png", b"a"), ("x.pptx", b"a"), ("x.pdf", b"a")):
        with pytest.raises(D.DocumentError):
            C.importer(nom, d)
    assert C.lire() is None
    for b in ({"couleurs": {"accent1": "rouge"}}, {"couleurs": {"zz": "#000000"}}, {"titres": "<script>"}):
        with pytest.raises(D.DocumentError):
            C.regler(b)
    C.importer("l.png", logo())
    assert C.regler({"auto": False})["auto"] is False and C.active() is None and "charte" not in office.outil()["function"]["parameters"]["properties"]
    C.regler({"auto": True}); assert "charte" in office.outil()["function"]["parameters"]["properties"]
    assert not C.retirer("logo")["logo"] and C.retirer("tout") is None and C.lire() is None
