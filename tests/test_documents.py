"""Documents ouverts à côté de la conversation : lecture par blocs, modifications ciblées, versions."""
import io
import re
import zipfile

import docx
import pytest
from docx.shared import Pt, RGBColor

from seydam import documents as D


def word(remplir) -> bytes:
    d = docx.Document()
    remplir(d)
    b = io.BytesIO(); d.save(b)
    return b.getvalue()


def relire(w: D.Word):
    data = w.octets()
    return docx.Document(io.BytesIO(data)), D.Word(data)


@pytest.mark.parametrize("t", ["simple", "un **mot** gras", "*italique* et `code`", "***les deux***", "2 * 3 = 6", "a\\*b", "**gras *et ital* fin**",
                               "x ** y", "fin *", "été « oui »"])
def test_markdown_leger_aller_retour(t):
    net = lambda x: [(c, f) for c, f in D.analyser(x) if c != " "]   # le gras d'une espace ne se voit pas
    assert net(D.ecrire(D.analyser(t))) == net(t) and D.brut(D.ecrire(D.analyser(t))) == D.brut(t)


def test_etoiles_isolees_restent():
    assert D.brut("2 * 3 = 6") == "2 * 3 = 6" and D.brut("un **mot**") == "un mot"


@pytest.fixture
def riche():
    def f(d):
        d.add_heading("Rapport", 1)
        p = d.add_paragraph("Le chiffre est ")
        r = p.add_run("rouge"); r.font.color.rgb = RGBColor(255, 0, 0); r.font.size = Pt(20)
        p.add_run(" et ")
        p.add_run("gras").bold = True
        p.add_run(".")
        d.add_paragraph("Un", style="List Bullet"); d.add_paragraph("Deux", style="List Bullet")
        t = d.add_table(rows=2, cols=2); t.style = "Table Grid"
        for i, x in enumerate("ABCD"):
            t.cell(i // 2, i % 2).text = x
        d.sections[0].header.paragraphs[0].text = "En-tête"
        d.add_paragraph("Fin")
    return word(f)


def test_lecture_word(riche):
    b = D.Word(riche).blocs()
    assert [x["type"] for x in b] == ["heading", "paragraph", "bullet", "bullet", "table", "paragraph"]
    assert b[1]["text"] == "Le chiffre est rouge et **gras**." and b[4]["rows"] == [["A", "B"], ["C", "D"]] and b[0]["level"] == 1


def test_modifier_un_mot_garde_la_mise_en_forme_des_autres(riche):
    w = D.Word(riche)
    w.appliquer([{"op": "replace", "id": 2, "text": "Le nouveau chiffre est rouge et **gras** *vraiment*."}])
    d, _ = relire(w)
    p = d.paragraphs[1]
    r = next(x for x in p.runs if x.text == "rouge")
    assert r.font.color.rgb == RGBColor(255, 0, 0) and r.font.size == Pt(20)
    assert [x.text for x in p.runs if x.bold] == ["gras"] and [x.text for x in p.runs if x.italic] == ["vraiment"]
    assert p.text == "Le nouveau chiffre est rouge et gras vraiment." and d.sections[0].header.paragraphs[0].text == "En-tête"


def test_enlever_le_gras(riche):
    w = D.Word(riche)
    w.appliquer([{"op": "replace", "id": 2, "text": "Le chiffre est rouge et gras."}])
    assert not any(r.bold for r in relire(w)[0].paragraphs[1].runs)


def test_numeros_stables_pendant_une_serie(riche):
    """Les numéros désignent le document lu par le modèle, même après une insertion ou une suppression dans la même série."""
    w = D.Word(riche)
    w.appliquer([{"op": "insert", "after": 1, "blocks": [{"type": "paragraph", "text": "Intro"}, {"type": "heading", "level": 2, "text": "Partie"}]},
                 {"op": "delete", "id": 3}, {"op": "replace", "id": 6, "text": "Conclusion"}, {"op": "insert", "after": 1, "blocks": ["Suite"]}])
    _, w2 = relire(w)
    assert [(b["type"], b.get("text")) for b in w2.blocs()] == [
        ("heading", "Rapport"), ("paragraph", "Intro"), ("heading", "Partie"), ("paragraph", "Suite"),
        ("paragraph", "Le chiffre est rouge et **gras**."), ("bullet", "Deux"), ("table", None), ("paragraph", "Conclusion")]


def test_inserer_apres_un_bloc_supprime(riche):
    w = D.Word(riche)
    w.appliquer([{"op": "delete", "id": 6}, {"op": "insert", "after": 6, "blocks": ["Nouveau"]}])
    assert relire(w)[1].blocs()[-1]["text"] == "Nouveau"


def test_tableau_lignes_colonnes_et_cellules_intactes(riche):
    w = D.Word(riche)
    w.appliquer([{"op": "replace", "id": 5, "rows": [["A", "B", "Marge"], ["C", "D", "1"], ["E", "F", "2"]]}])
    d, w2 = relire(w)
    assert w2.blocs()[4]["rows"] == [["A", "B", "Marge"], ["C", "D", "1"], ["E", "F", "2"]] and d.tables[0].style.name == "Table Grid"
    w2.appliquer([{"op": "replace", "id": 5, "rows": [["A"]]}])
    assert relire(w2)[1].blocs()[4]["rows"] == [["A"]]


def test_type_et_chercher_remplacer(riche):
    w = D.Word(riche)
    assert w.appliquer([{"op": "style", "id": 6, "type": "heading", "level": 2}, {"op": "find_replace", "find": "rouge", "replace": "vert"}]) == 2
    d, w2 = relire(w)
    assert w2.blocs()[5]["level"] == 2 and next(r for r in d.paragraphs[1].runs if r.text == "vert").font.color.rgb == RGBColor(255, 0, 0)


def test_ce_qui_ne_peut_pas_etre_garde_est_protege(riche):
    from PIL import Image

    def f(d):
        b = io.BytesIO(); Image.new("RGB", (4, 4)).save(b, "PNG"); b.seek(0)
        d.add_paragraph("Photo ").add_run().add_picture(b)
        t = d.add_table(rows=2, cols=2); t.cell(0, 0).merge(t.cell(0, 1))
    w = D.Word(word(f))
    assert [b.get("fixe") for b in w.blocs()] == ["image", "fusion"] and w.alertes() == ["images"]
    for op in ({"op": "replace", "id": 1, "text": "x"}, {"op": "replace", "id": 2, "rows": [["a"]]}):
        with pytest.raises(D.DocumentError):
            w.appliquer([op])


def test_lien_conserve():
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    def f(d):
        p = d.add_paragraph("Voir ")
        h = OxmlElement("w:hyperlink"); h.set(qn("w:anchor"), "ici")
        r = p.add_run("le site"); h.append(r._r); p._p.append(h)
        p.add_run(" demain")
    w = D.Word(word(f))
    w.appliquer([{"op": "replace", "id": 1, "text": "Voir vite le site après-demain"}])
    d, _ = relire(w)
    h = d.paragraphs[0]._p.findall(qn("w:hyperlink"))
    assert len(h) == 1 and "".join(t.text for t in h[0].iter(qn("w:t"))) == "le site" and d.paragraphs[0].text == "Voir vite le site après-demain"


def test_word_cree_de_zero():
    data = D.Word.nouveau([{"type": "heading", "level": 2, "text": "A"}, {"type": "bullets", "items": ["x", "y"]}, {"type": "numbered", "text": "un"},
                           {"type": "table", "rows": [["N", "V"], ["a", 1]]}, {"type": "quote", "text": "q"}, {"type": "code", "text": "a = 1\nb"}, {"type": "page_break"}], "Titre")
    b = D.Word(data).blocs()
    assert [x["type"] for x in b] == ["heading", "heading", "bullet", "bullet", "numbered", "table", "quote", "paragraph", "page_break"]
    assert b[5]["rows"] == [["**N**", "**V**"], ["a", "1"]]


MD = "---\ntitre: x\n---\n\n# Titre\n\nUn  paragraphe\nsur deux lignes.\n\n- un\n- deux\n  suite\n\n1. a\n2. b\n\n| A | B |\n|:--|--:|\n| 1 | 2 |\n\n```py\nx = 1\n\ny\n```\n\n> cité\n\n***\nfin\n"


@pytest.mark.parametrize("src", [MD, MD.replace("\n", "\r\n"), "# Seul\n", "texte\n\n\n\nloin\n"])
def test_markdown_rendu_a_l_identique(src):
    assert D.Markdown(src.encode()).octets() == src.encode()


def test_markdown_modifie_seulement_le_bloc_vise():
    m = D.Markdown(MD.encode())
    ids = {b.get("text"): b["id"] for b in m.blocs()}
    t = next(b["id"] for b in m.blocs() if b["type"] == "table")
    m.appliquer([{"op": "replace", "id": ids["Titre"], "text": "Neuf"}, {"op": "insert", "after": ids["b"], "blocks": [{"type": "numbered", "text": "c"}]},
                 {"op": "replace", "id": t, "rows": [["A", "B"], ["1", "a|b"]]}, {"op": "delete", "id": ids["cité"]}])
    voulu = MD.replace("# Titre", "# Neuf").replace("2. b\n", "2. b\n3. c\n").replace("| 1 | 2 |", "| 1 | a\\|b |").replace("> cité\n\n", "")
    assert m.octets().decode() == voulu
    with pytest.raises(D.DocumentError):
        m.appliquer([{"op": "replace", "id": 1, "text": "x"}])


def test_conversion_entre_word_et_markdown(riche):
    md = D.convertir(".docx", riche, ".md").decode()
    assert md.startswith("# Rapport\n\nLe chiffre est rouge et **gras**.\n\n- Un\n- Deux\n\n| A | B |\n| --- | --- |\n| C | D |")
    b = D.Word(D.convertir(".md", md.encode(), ".docx")).blocs()
    assert [x["type"] for x in b] == ["heading", "paragraph", "bullet", "bullet", "table", "paragraph"]


@pytest.fixture
def maison(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "base", lambda: tmp_path / "documents")


def test_versions_et_retour(maison, riche):
    f = D.depuis_envoi("c1", "a" * 12, "Rapport 2026.docx", riche)
    assert D.depuis_envoi("c1", "a" * 12, "Rapport 2026.docx", riche)["id"] == f["id"] and f["name"] == "Rapport 2026.docx"
    f, _ = D.modifier("c1", f["id"], [{"op": "replace", "id": 1, "text": "Bilan"}], par="seydam")
    f, _ = D.modifier("c1", f["id"], [{"op": "replace", "id": 1, "text": "Bilan 2"}])
    f, _ = D.modifier("c1", f["id"], [{"op": "replace", "id": 1, "text": "Bilan 3"}])
    assert [v["n"] for v in f["versions"]] == [1, 2, 3] and f["rev"] == 4     # deux retouches rapprochées : une version
    assert D.octets(f, 1) == riche                                            # l'original est intact, à l'octet près
    d = D.comparer(f, 2)
    assert d[0]["etat"] == "modifie" and d[0]["avant"]["text"] == "Rapport" and not any("etat" in b for b in d[1:])
    with pytest.raises(D.Perime):
        D.modifier("c1", f["id"], [{"op": "delete", "id": 1}], rev=2)
    f = D.restaurer("c1", f["id"], 1)
    assert D.public(f)["blocs"][0]["text"] == "Rapport" and f["cur"] == 4


def test_changements_associes_au_bon_bloc(maison):
    f = D.creer("c1", "a.md", "# Chiffres\n\n- Nouveaux clients\n- Meilleure marge\n\nConclusion provisoire.\n".encode())
    f, _ = D.modifier("c1", f["id"], [{"op": "delete", "id": 2}, {"op": "delete", "id": 3}, {"op": "replace", "id": 4, "text": "Conclusion définitive."},
                                      {"op": "insert", "after": 4, "blocks": ["Merci."]}], par="seydam")
    assert [(b.get("etat"), b["text"]) for b in D.comparer(f)] == [(None, "Chiffres"), ("retire", "Nouveaux clients"), ("retire", "Meilleure marge"),
                                                                  ("modifie", "Conclusion définitive."), ("ajoute", "Merci.")]


def test_tout_ou_rien(maison, riche):
    f = D.creer("c1", "a.docx", riche)
    with pytest.raises(D.DocumentError):
        D.modifier("c1", f["id"], [{"op": "delete", "id": 1}, {"op": "delete", "id": 99}])
    assert D.fiche("c1", f["id"])["rev"] == 1


def test_anciennes_versions_elaguees_sauf_l_original(maison, monkeypatch):
    monkeypatch.setattr(D, "MAX_VERSIONS", 4)
    f = D.creer("c1", "a.md", b"# x\n")
    for i in range(8):
        f, _ = D.modifier("c1", f["id"], [{"op": "replace", "id": 1, "text": str(i)}], par="seydam")
    assert [v["n"] for v in f["versions"]] == [1, 7, 8, 9] and D.octets(f, 1) == b"# x\n"


def test_pour_le_modele_coupe_proprement(maison):
    f = D.creer("c1", "long.md", ("\n\n".join(f"## T{i}\n\n" + "mot " * 60 for i in range(60))).encode())
    t = D.pour_modele(f, limite=3000)
    assert "[1] (titre 2) T0" in t and "read_document" in t and "T40" in t and len(t) < 5500
    assert D.pour_modele(f, 119, 119).splitlines()[1:] == ["[119] (titre 2) T59"]


@pytest.mark.parametrize("cid,did", [("..", "a" * 12), ("c1", "../x"), ("c1/..", "a" * 12)])
def test_chemins_refuses(maison, cid, did):
    with pytest.raises(D.DocumentError):
        D.fiche(cid, did)
    for nom, data in (("x.docm", b""), ("x.docx", b"pas un zip"), ("x.exe", b"")):
        with pytest.raises(D.DocumentError):
            D.creer("c1", nom, data)


def _riche() -> bytes:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d = Document()
    d.add_heading("Titre", 1)
    for t in ("a", "b"):
        d.add_paragraph(t, style="List Bullet")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "x", "y"
    p = d.sections[0].footer.paragraphs[0]
    for typ, txt in (("begin", None), (None, "PAGE"), ("separate", None), ("res", "1"), ("end", None)):
        r = p.add_run(txt if typ == "res" else "")
        if typ in ("begin", "separate", "end"):
            e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), typ); r._r.append(e)
        elif typ is None:
            e = OxmlElement("w:instrText"); e.text = txt; r._r.append(e)
    b = io.BytesIO(); d.save(b)
    return b.getvalue()


def test_copie_d_affichage(maison):
    """Repères vers les blocs et règles de Word explicites ; le document gardé, lui, n'est pas touché."""
    f = D.creer("c1", "r.docx", _riche())
    avant = D.octets(f)
    with zipfile.ZipFile(io.BytesIO(D.Word(avant).affichage())) as z:
        corps = z.read("word/document.xml").decode()
        pied = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("word/footer"))
    for nom in ("sdm-1", "sdm-2", "sdm-3", "sdm-4-0-0", "sdm-4-0-1"):
        assert f'w:name="{nom}"' in corps
    assert 'w:after="0"' in corps                       # puces voisines sans espace
    assert pied.count('w:name="sdmp-PAGE"') == 1
    assert D.octets(f) == avant and b"sdm-" not in zipfile.ZipFile(io.BytesIO(avant)).read("word/document.xml")


def test_rendu_exact(maison, monkeypatch):
    from seydam import rendu
    f, vus = D.creer("c1", "r.docx", _riche()), []
    monkeypatch.setattr(rendu, "pdf", lambda b, ext=".docx": vus.append(1) or b"%PDF-essai")
    assert D.pdf(f) == D.pdf(f) == b"%PDF-essai" and len(vus) == 1          # gardé
    f, _ = D.modifier("c1", f["id"], [{"op": "replace", "id": 1, "text": "Autre"}], "toi")
    D.pdf(f)
    assert len(vus) == 2
    monkeypatch.undo()
    monkeypatch.setattr(rendu, "moteur", lambda ext=".docx": None)
    with pytest.raises(rendu.RenduError):
        rendu.pdf(b"")


def _w(ops, data=None):
    w = D.Word(data or _riche())
    w.appliquer(ops)
    return D.Word(w.octets())


def test_forme_d_un_passage():
    b = io.BytesIO(); d = docx.Document(); p = d.add_paragraph("Un mot "); p.add_run("important").bold = True; p.add_run(" ici."); d.save(b)
    w = _w([{"op": "format", "id": 1, "from": 3, "to": 9, "color": "#c80000", "size": 14, "font": "Arial"}], b.getvalue())
    runs = w.doc.paragraphs[0].runs
    assert "".join(r.text for r in runs) == "Un mot important ici."
    rouges = [r for r in runs if r.font.color.rgb == RGBColor(0xC8, 0, 0)]
    assert "".join(r.text for r in rouges) == "mot im" and all(r.font.size == Pt(14) and r.font.name == "Arial" for r in rouges)
    assert [r.text for r in runs if r.bold] == ["im", "portant"]
    w = _w([{"op": "format", "ids": [1], "text": "ici", "highlight": "yellow", "underline": True}], b.getvalue())
    assert [r.text for r in w.doc.paragraphs[0].runs if r.underline] == ["ici"]


def test_forme_des_titres_par_le_style():
    w = _w([{"op": "format", "type": "heading", "level": 1, "color": "1F5C8B", "font": "Georgia", "align": "center"},
            {"op": "insert", "after": 1, "blocks": [{"type": "heading", "level": 1, "text": "Suivant"}]}])
    st = w.doc.styles["Heading 1"]
    assert str(st.font.color.rgb) == "1F5C8B" and st.font.name == "Georgia" and st.paragraph_format.alignment == 1
    assert [p.style.name for p in w.doc.paragraphs[:2]] == ["Heading 1"] * 2


def test_forme_reglages_imbriques():
    w = _w([{"op": "format", "cible": {"type": "heading 1"}, "réglages": {"color": "#1F5C8B"}}, {"op": "page", "margins": {"left": 1, "right": 1}}])
    assert str(w.doc.styles["Heading 1"].font.color.rgb) == "1F5C8B" and round(w.doc.sections[0].left_margin.cm, 1) == 1.0


def test_demandes_du_modele_remises_d_aplomb():
    from seydam import mise_en_forme as M
    vide = {"bold": False, "italic": False, "underline": False, "before": 0, "indent": 0}
    ops, dit = M.du_modele([{"op": "format", "ids": [4], "color": "#FF0000", **vide}, {"op": "style", "id": 1, "type": "heading", "level": 1, "font": "Arial"},
                            {"op": "style", "id": 2, "font": "Arial"}, {"op": "replace", "id": 3, "text": "x"}])
    assert ops == [{"op": "format", "ids": [4], "color": "#FF0000"}, {"op": "style", "id": 1, "type": "heading", "level": 1}, {"op": "format", "id": 1, "font": "Arial"},
                   {"op": "format", "id": 2, "font": "Arial"}, {"op": "replace", "id": 3, "text": "x"}]
    assert "blocs [4] en entier : color=#FF0000" in dit
    assert M.du_modele([{"op": "format", "id": 1, "bold": False}])[0] == [{"op": "format", "id": 1, "bold": False}]     # « enlève le gras »
    w = _w([{"op": "format", "id": 4, "row": 0, "fill": "#1F3864"}, {"op": "page", "margin": 1.5}])
    assert str(w.doc.tables[0].cell(0, 0).paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"
    assert {round(getattr(w.doc.sections[0], k + "_margin").cm, 1) for k in ("top", "bottom", "left", "right")} == {1.5}


def test_forme_tableau_page_et_document():
    w = _w([{"op": "format", "id": 4, "row": 0, "col": 1, "fill": "#ffeecc", "align": "right"}, {"op": "format", "all": True, "font": "Verdana", "line": 1.5},
            {"op": "page", "size": "A4", "orientation": "landscape", "left": 1.5}])
    xml = w.corps.xml
    assert xml.count('w:fill="FFEECC"') == 1 and w.doc.tables[0].cell(0, 1).paragraphs[0].alignment == 2
    assert all(r.font.name == "Verdana" for p in w.doc.paragraphs for r in p.runs)
    from seydam import mise_en_forme as M
    assert M.page(w) == {**M.page(w), "size": "A4", "orientation": "landscape", "left": 1.5}
    w = _w([{"op": "format", "all": True, "clear": True}], w.octets())
    assert all(r.font.name is None for p in w.doc.paragraphs for r in p.runs)


@pytest.mark.parametrize("op", [{"op": "format", "id": 1}, {"op": "format", "id": 1, "color": "rouge"}, {"op": "format", "id": 1, "size": 999},
                                {"op": "format", "bold": True}, {"op": "format", "id": 1, "text": "absent", "bold": True}, {"op": "page"},
                                {"op": "page", "size": "B9"}, {"op": "page", "left": 10, "right": 10}, {"op": "format", "id": 1, "highlight": "x"}])
def test_forme_refusee(op):
    with pytest.raises(D.DocumentError):
        _w([op])


def test_forme_visible_dans_les_changements(maison):
    f = D.creer("c1", "r.docx", _riche())
    f, _ = D.modifier("c1", f["id"], [{"op": "format", "id": 2, "color": "#1F5C8B"}], "seydam")
    assert [b["id"] for b in D.comparer(f) if b.get("etat") == "forme"] == [2]
    assert D.public(f)["page"]["orientation"] == "portrait"


def test_ordre_des_champs_comme_dans_les_exemples():
    """Le moteur écrit les champs dans l'ordre du schéma : un exemple dans un autre ordre fait oublier des réglages."""
    for ext in (".docx", ".pptx"):
        f = D.outils(ext)[0]["function"]
        ordre, vus = list(f["parameters"]["properties"]["ops"]["items"]["properties"]), 0
        for m in re.finditer(r'\{"op":[^{}]*\}', f["description"]):
            cles = [k for k in re.findall(r'"(\w+)":', m[0])]
            assert all(k in ordre for k in cles) and cles == sorted(cles, key=ordre.index), m[0]
            vus += 1
        assert vus >= 5
