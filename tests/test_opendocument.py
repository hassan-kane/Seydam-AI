"""OpenDocument (.odt, .ods, .odp) : ouvrir à côté de la conversation et enregistrer, sans suite bureautique."""
import datetime as dt
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import office_samples as S  # noqa: E402

from seydam import config, documents, office, opendocument  # noqa: E402

ROUGE = "C80000"


def _oct(d):
    s = io.BytesIO(); d.save(s)
    return s.getvalue()


def _word():
    import docx
    from docx.shared import RGBColor
    from PIL import Image
    d = docx.Document(); d.add_heading("Été", 2)
    p = d.add_paragraph("Du "); r = p.add_run("gras rouge"); r.bold = True; r.font.color.rgb = RGBColor.from_string(ROUGE)
    p.add_run("  deux espaces\tet tab"); p.alignment = 1
    for t, s in (("un", "List Bullet"), ("un-un", "List Bullet 2"), ("deux", "List Bullet"), ("premier", "List Number")):
        d.add_paragraph(t, style=s)
    t = d.add_table(3, 3); t.cell(0, 0).merge(t.cell(0, 1)).text = "large"; t.cell(1, 2).merge(t.cell(2, 2)).text = "haute"; t.cell(2, 0).text = "coin"
    b = io.BytesIO(); Image.new("RGB", (40, 20)).save(b, "PNG"); b.seek(0); d.add_picture(b)
    return _oct(d)


def test_word_aller_retour():
    import docx
    odt = opendocument.exporter(".docx", _word())
    z = zipfile.ZipFile(io.BytesIO(odt))
    assert z.namelist()[0] == "mimetype" and z.infolist()[0].compress_type == 0 and z.read("mimetype") == b"application/vnd.oasis.opendocument.text"
    ext, data, perdu = opendocument.importer(".odt", odt)
    d = docx.Document(io.BytesIO(data))
    assert ext == ".docx" and perdu == [] and len(d.inline_shapes) == 1
    P = [(p.style.name, p.text) for p in d.paragraphs if p.text]
    assert P == [("Heading 2", "Été"), ("Normal", "Du gras rouge  deux espaces\tet tab"), ("List Bullet", "un"), ("List Bullet 2", "un-un"), ("List Bullet", "deux"), ("List Number", "premier")]
    r = next(r for r in d.paragraphs[1].runs if r.text == "gras rouge")
    assert r.bold and str(r.font.color.rgb) == ROUGE and d.paragraphs[1].alignment == 1
    t = d.tables[0]
    assert t.cell(0, 0)._tc is t.cell(0, 1)._tc and t.cell(1, 2)._tc is not t.cell(0, 2)._tc and t.cell(2, 2).text == "haute" and t.cell(2, 0).text == "coin"


def test_fusion_ecrite_avec_ses_deux_mesures_et_des_largeurs():
    """Word déclare le fichier endommagé sans l'un ou l'autre."""
    x = zipfile.ZipFile(io.BytesIO(opendocument.exporter(".docx", _word()))).read("content.xml").decode()
    assert x.count("number-columns-spanned") == x.count("number-rows-spanned") == 2 and x.count("style:column-width") >= 1


def test_classeur_aller_retour():
    import openpyxl
    wb = openpyxl.Workbook(); w = wb.active; w.title = "Ventes d'été"
    w["A1"], w["A2"], w["B1"], w["C1"], w["D1"] = 1234.5, 2, "=SUM(A1:A2)*2", dt.date(2026, 2, 1), '=IF(A1>1,"oui; [non]","x")'
    w["A1"].number_format = '#,##0.00 "€"'; w["A2"].number_format = "0.0%"; w["C1"].number_format = "dd/mm/yyyy"
    w["E1"] = "=1"; w["E1"].data_type = "s"; w.merge_cells("A4:B5"); w["A4"] = "fusion"; w["H40"] = True
    wb.create_sheet("Bilan")["A1"] = "=SUM('Ventes d''été'!A1:A2)"
    ods = opendocument.exporter(".xlsx", _oct(wb))
    x = zipfile.ZipFile(io.BytesIO(ods)).read("content.xml").decode()
    assert 'office:value="2473.0"' in x and "of:=SUM([.A1:.A2])*2" in x       # valeur calculée écrite avec la formule
    v = openpyxl.load_workbook(io.BytesIO(opendocument.importer(".ods", ods)[1]))
    w = v["Ventes d'été"]
    assert (w["A1"].value, w["A2"].value, w["B1"].value, w["D1"].value) == (1234.5, 2, "=SUM(A1:A2)*2", '=IF(A1>1,"oui; [non]","x")')
    assert w["A1"].number_format == '#,##0.00"\xa0€"' or "€" in w["A1"].number_format
    assert w["A2"].number_format == "0.0%" and w["C1"].value.date() == dt.date(2026, 2, 1) and w["C1"].number_format == "dd/mm/yyyy"
    assert w["E1"].value == "=1" and w["E1"].data_type == "s"     # un texte qui ressemble à une formule reste un texte
    assert w["H40"].value is True and [str(z) for z in w.merged_cells.ranges] == ["A4:B5"] and v["Bilan"]["A1"].value == "=SUM('Ventes d''été'!A1:A2)"


@pytest.mark.parametrize("odf,xl", [("of:=SUM([.A1:.B2];1)", "=SUM(A1:B2,1)"), ("of:=[$Feuille2.$A$1]+[.B2]", "=Feuille2!$A$1+B2"), ("of:=[$'Un d''eux'.A1]", "='Un d''eux'!A1"),
                                    ('of:=IF([.A1]="[.B1];";1;2)', '=IF(A1="[.B1];",1,2)'), ("of:=[.A1:.A1048576]", "=A1:A1048576"), ("of:=[.#REF!]", None), ("truc", None)])
def test_formules(odf, xl):
    assert opendocument.formule_excel(odf) == xl


def test_feuille_remplie_jusqu_au_bout_ne_bloque_pas():
    """Les tableurs écrivent un million de lignes vides d'un coup, parfois avec un style."""
    ns = " ".join(f'xmlns:{k}="{v}"' for k, v in opendocument.NS.items())
    x = (f'<office:document-content {ns}><office:automatic-styles><style:style style:name="f" style:family="table-cell"><style:table-cell-properties fo:background-color="#ff0000"/></style:style></office:automatic-styles>'
         '<office:body><office:spreadsheet><table:table table:name="A"><table:table-column table:number-columns-repeated="16384" table:default-cell-style-name="f"/>'
         '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:style-name="f" table:number-columns-repeated="16384"/></table:table-row>'
         '<table:table-row><table:table-cell office:value-type="float" office:value="7"/></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>')
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("content.xml", x)
    assert len(opendocument.importer(".ods", b.getvalue())[1]) < 100_000


def test_presentation_aller_retour():
    from pptx import Presentation

    from seydam import presentations_modele
    data = presentations_modele.nouveau([{"layout": "title", "title": "Bonjour", "subtitle": "Suite"}, {"layout": "content", "title": "Points", "bullets": ["un", "deux"], "notes": "à dire"}], "T", None)
    p = Presentation(io.BytesIO(opendocument.importer(".odp", opendocument.exporter(".pptx", data))[1])); q = Presentation(io.BytesIO(data))
    assert len(p.slides) == 2 and [s.shapes.title.text for s in p.slides] == ["Bonjour", "Points"] and p.slides[1].notes_slide.notes_text_frame.text == "à dire"
    a, b = p.slides[1].shapes.title, q.slides[1].shapes.title
    assert abs(a.left - b.left) < 10_000 and abs(a.width - b.width) < 10_000 and abs(p.slide_width - q.slide_width) < 10_000
    assert "un\ndeux" in office.read("a.pptx", _oct(p))


@pytest.mark.parametrize("ext,vu", [(".odt", ".docx"), (".ods", ".xlsx"), (".odp", ".pptx")])
def test_ouvert_a_cote_puis_enregistre(tmp_path, monkeypatch, ext, vu):
    monkeypatch.setattr(config.P, "home", tmp_path)
    spec = {".odt": {"blocks": [{"type": "paragraph", "text": "Bonjour"}]}, ".ods": {"sheets": [{"name": "A", "headers": ["x"], "rows": [[1]]}]}, ".odp": {"slides": [{"layout": "title", "title": "Bonjour"}]}}[ext]
    nom, data = office.create({"filename": "essai" + ext, **spec})
    assert nom == "essai" + ext and zipfile.ZipFile(io.BytesIO(data)).read("mimetype").decode() == opendocument.MIME[ext]
    f = documents.creer("a" * 12, nom, data)
    p = documents.public(f)
    assert f["name"] == "essai" + vu and p["origine"] == {"ext": ext, "perdu": []} and p["blocs"] is not None
    assert zipfile.ZipFile(io.BytesIO(documents.convertir(vu, documents.octets(f), ext))).read("mimetype").decode() == opendocument.MIME[ext]


@pytest.mark.parametrize("data", [b"", b"PK pas un zip", S.docx() if hasattr(S, "docx") else b"x"])
def test_fichier_abime(data):
    for ext in opendocument.VERS:
        with pytest.raises(documents.DocumentError, match="illisible"):
            opendocument.importer(ext, data)


def test_mot_de_passe():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("content.xml", "xx"); z.writestr("META-INF/manifest.xml", "<m><encryption-data/></m>")
    with pytest.raises(documents.DocumentError, match="mot de passe"):
        opendocument.importer(".odt", b.getvalue())
