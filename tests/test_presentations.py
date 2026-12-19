"""Présentations : création, lecture, modifications qui gardent la mise en forme, ordre des diapositives."""
import io

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Cm, Pt

from seydam import presentations as P
from seydam import presentations_modele as PM
from seydam.documents import DocumentError

DIAPOS = [{"layout": "title", "title": "Bilan 2026", "subtitle": "Comité de direction"},
          {"title": "Points clés", "bullets": ["Ventes en hausse", ["Nord", "Sud"], "**Marge** stable"], "notes": "Dire merci."},
          {"layout": "section", "title": "Chiffres"},
          {"title": "Tableau", "rows": [["Mois", "Ventes"], ["Janvier", "10"], ["Février", "12"]]},
          {"title": "Graphique", "chart": {"type": "column", "categories": ["T1", "T2"], "series": [{"name": "Ventes", "values": [10, "12,5"]}]}},
          {"title": "Comparer", "columns": [{"title": "Avant", "bullets": ["a"]}, {"title": "Après", "bullets": ["b"]}]}]


@pytest.fixture(scope="module")
def data():
    return PM.nouveau(DIAPOS)


def _m(data, ops):
    w = P.Pptx(data)
    w.appliquer(ops)
    return P.Pptx(w.octets())


def _id(w, texte):
    return next(b["id"] for b in w.blocs() if b.get("text", "").startswith(texte))


def _titres(w):
    return [next((b["text"] for b in w.blocs() if b["slide"] == k + 1 and b["type"] == "title"), None) for k in range(len(w.diapos))]


def test_creation(data):
    w = P.Pptx(data)
    assert w.prs.slide_width == PM.L169 and _titres(w) == ["Bilan 2026", "Points clés", "Chiffres", "Tableau", "Graphique", "Comparer"]
    bl = w.blocs()
    assert next(b["text"] for b in bl if b["slide"] == 2 and b["type"] == "text") == "Ventes en hausse\n\tNord\n\tSud\n**Marge** stable"
    assert w.diapositives()[1]["notes"] == "Dire merci."
    assert [b["type"] for b in bl if b["slide"] in (4, 5)] == ["title", "table", "title", "chart"]
    assert not any(b.get("vide") for b in bl)
    assert all(0 <= v <= 1.001 for b in bl for v in (b["box"][0], b["box"][1], b["box"][0] + b["box"][2], b["box"][1] + b["box"][3]))


def test_le_texte_garde_sa_mise_en_forme():
    prs = Presentation()
    z = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(Cm(1), Cm(1), Cm(10), Cm(3))
    p = z.text_frame.paragraphs[0]
    p.add_run().text = "Un mot "
    r = p.add_run(); r.text = "rouge"; r.font.color.rgb = RGBColor(200, 0, 0); r.font.size = Pt(30)
    p.add_run().text = " ici"
    b = io.BytesIO(); prs.save(b)
    w = _m(b.getvalue(), [{"op": "replace", "id": 1, "text": "Deux mots rouge là\nNouvelle ligne"}])
    ps = w.diapos[0].shapes[0].text_frame.paragraphs
    assert [x.text for x in ps] == ["Deux mots rouge là", "Nouvelle ligne"]
    assert [(x.text, x.font.size) for x in ps[0].runs if x.font.size] == [("rouge", Pt(30))]


def test_diapositives_ajouter_deplacer_copier_supprimer(data):
    w = _m(data, [{"op": "insert_slide", "after": 1, "slides": [{"title": "A", "bullets": ["x"]}, {"title": "B", "bullets": ["y"]}]}, {"op": "delete_slide", "slide": 3},
                  {"op": "move_slide", "slide": 6, "after": 0}])
    assert _titres(w) == ["Comparer", "Bilan 2026", "A", "B", "Points clés", "Tableau", "Graphique"]
    w = _m(data, [{"op": "duplicate_slide", "slide": 2}])
    assert _titres(w)[:4] == ["Bilan 2026", "Points clés", "Points clés", "Chiffres"] and len(w.diapos) == 7


def test_tableau_et_remplacement(data):
    w = P.Pptx(data)
    t = next(b["id"] for b in w.blocs() if b["type"] == "table")
    lignes = [["Mois", "Ventes", "Marge"], ["Janvier", "10", "3"], ["Février", "12", "4"], ["Mars", "15", "5"]]
    w = _m(data, [{"op": "replace", "id": t, "rows": lignes}, {"op": "find_replace", "find": "Ventes", "replace": "Recettes"}])
    b = next(b for b in w.blocs() if b["type"] == "table")
    assert [[c.strip("*") for c in r] for r in b["rows"]] == [["Mois", "Recettes", "Marge"], *lignes[1:]] and abs(sum(b["cols"]) - 1) < 0.01
    assert _id(w, "Recettes en hausse")


def test_forme_fond_place_notes(data):
    i = _id(P.Pptx(data), "Ventes en hausse")
    w = _m(data, [{"op": "format", "ids": [i], "text": "hausse", "color": "#C80000", "bold": True}, {"op": "format", "type": "title", "font": "Georgia"},
                  {"op": "background", "slide": 2, "color": "#FFEECC"}, {"op": "move", "id": i, "x": 2, "y": 5}, {"op": "notes", "slide": 1, "text": "Bonjour"}, {"op": "add", "slide": 3, "text": "Note"}])
    z = next(sh for _, sh, _ in w.num.values() if sh.has_text_frame and sh.text_frame.text.startswith("Ventes"))
    assert [r.text for r in z.text_frame.paragraphs[0].runs if r.font.bold] == ["hausse"] and round(z.left / P.EMU, 1) == 2.0
    assert all(r.font.name == "Georgia" for _, sh, _ in w.num.values() if w.genre(sh) == "title" for p in sh.text_frame.paragraphs for r in p.runs)
    assert w.diapositives()[0]["notes"] == "Bonjour" and any(b.get("text") == "Note" and b["slide"] == 3 for b in w.blocs())


def test_theme(data):
    w = P.Pptx(data)
    PM.theme(w.prs, {"accent1": "AA3300"}, "Georgia", "Arial")
    x = next(r.target_part for r in P.Pptx(w.octets()).prs.slide_master.part.rels.values() if r.reltype.endswith("/theme")).blob.decode()
    assert "AA3300" in x and 'typeface="Georgia"' in x and 'typeface="Arial"' in x


@pytest.mark.parametrize("op", [{"op": "x"}, {"op": "replace", "id": 999, "text": "a"}, {"op": "delete_slide", "slide": 99}, {"op": "format", "bold": True}, {"op": "insert_slide", "after": 99, "title": "a"},
                                {"op": "add", "slide": 1, "kind": "chart", "categories": ["a"], "series": [{"name": "s", "values": [1, 2]}]}, {"op": "move", "id": 1}])
def test_refus(data, op):
    with pytest.raises(DocumentError):
        P.Pptx(data).appliquer([op])


def test_pour_modele(data):
    t = P.pour_modele(P.Pptx(data), "a.pptx", 1)
    assert "── Diapositive 2 ──" in t and "(titre) Points clés" in t and "| Janvier | 10 |" in t and "opération notes) Dire merci." in t
    assert "from=2" in P.pour_modele(P.Pptx(data), "a.pptx", 1, limite=90)


# ── dans le panneau ──
from seydam import documents as D  # noqa: E402


@pytest.fixture
def maison(tmp_path, monkeypatch):
    monkeypatch.setattr(D.P, "home", tmp_path)


def test_ouvrir_modifier_comparer(maison, data, monkeypatch):
    from seydam import rendu
    f = D.creer("c1", "Bilan.pptx", data)
    p = D.public(f)
    assert f["name"] == "Bilan.pptx" and round(p["page"]["w"], 1) == 33.9 and len(p["page"]["diapos"]) == 6
    i, j = _id(P.Pptx(data), "Points clés"), _id(P.Pptx(data), "Bilan 2026")
    f, _ = D.modifier("c1", f["id"], [{"op": "replace", "id": i, "text": "Points forts"}, {"op": "format", "id": j, "color": "#FF0000"}, {"op": "delete_slide", "slide": 3}], "seydam")
    c = D.comparer(f)
    assert next(b for b in c if b.get("text") == "Points forts")["avant"]["text"] == "Points clés"
    assert next(b for b in c if b.get("text") == "Bilan 2026")["etat"] == "forme"
    assert [b["text"] for b in c if b.get("etat") == "retire"] == ["Chiffres"]
    vus = []
    monkeypatch.setattr(rendu, "pdf", lambda b, ext=".docx": vus.append(ext) or b"%PDF-essai")
    assert D.pdf(f) == b"%PDF-essai" and vus == [".pptx"]
    assert "── Diapositive 1 ──" in D.pour_modele(f)


def test_convertie_en_document(data):
    md = D.convertir(".pptx", data, ".md").decode()
    assert md.index("# Points clés") < md.index("- Ventes en hausse") < md.index("> Dire merci.") < md.index("# Tableau") and "| Janvier | 10 |" in md
    assert D.Word(D.convertir(".pptx", data, ".docx")).blocs()[0]["text"] == "Bilan 2026"
    with pytest.raises(DocumentError):
        D.convertir(".md", b"# a", ".pptx")


def test_creation_par_le_modele():
    from seydam import office
    _, t = office.create({"filename": "t.pptx", "slides": [{"title": "T", "rows": {"headers": ["A", "B"], "rows": [["1", 2]]}}]})
    assert [[c.strip("*") for c in r] for r in P.Pptx(t).blocs()[1]["rows"]] == [["A", "B"], ["1", "2"]]
    nom, d = office.create({"filename": "plan", "slides": DIAPOS})
    assert nom == "plan.pptx" and len(P.Pptx(d).diapos) == 6
    with pytest.raises(ValueError):
        office.create({"filename": "a.pptx"})
    assert [t["function"]["name"] for t in D.outils(".pptx")] == ["edit_document", "read_document"] and "insert_slide" in str(D.outils(".pptx")) and "insert_slide" not in str(D.outils(".docx"))


def test_selection_avec_sous_niveau(data):
    i = _id(P.Pptx(data), "Ventes en hausse")          # « Ventes en hausse\n\tNord… » : Nord commence à 18
    w = _m(data, [{"op": "format", "id": i, "from": 18, "to": 22, "color": "#00AA00"}])
    z = next(sh for _, sh, _ in w.num.values() if sh.has_text_frame and sh.text_frame.text.startswith("Ventes"))
    assert [r.text for p in z.text_frame.paragraphs for r in p.runs if r.font.color and r.font.color.type] == ["Nord"]


def test_travers_du_modele_rattrapes(data):
    from seydam import mise_en_forme as M
    ops, dit = M.du_modele([{"op": "format", "type": "title", "color": "#00FF00", "fill": "#FFFFFF", "bold": False, "italic": False, "line": 0}], True)
    assert ops == [{"op": "format", "type": "title", "color": "#00FF00"}] and "fill" not in dit
    assert M.du_modele([{"op": "replace", "id": 1, "text": "A\\nB"}], True)[0][0]["text"] == "A\nB"
    i, t = _id(P.Pptx(data), "Ventes en hausse"), next(b["id"] for b in P.Pptx(data).blocs() if b["type"] == "table")
    ops, _ = M.du_modele([{"op": "replace", "id": i, "text": "Sales up\nNorth\nSouth\nStable margin"}], True)
    w = _m(data, [*ops, {"op": "add_rows", "id": t, "rows": [["Mars", "15"]]}])
    assert any(b.get("text") == "Sales up\n\tNorth\n\tSouth\nStable margin" for b in w.blocs())
    assert next(b["rows"] for b in w.blocs() if b["type"] == "table")[-1] == ["Mars", "15"]
    with pytest.raises(DocumentError, match="add_rows"):
        P.Pptx(data).appliquer([{"op": "add", "slide": 4, "rows": [["Mars", "15"]]}])
