"""PDF : retouche du texte sur place, annotations, formulaires, caviardage, pages."""
import base64
import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject as N, NumberObject, TextStringObject

from seydam import documents
from seydam.documents import DocumentError
from seydam.pdf import Pdf, extraire, plan, pour_modele

PAGE1 = b"""BT /F1 24 Tf 60 760 Td (Rapport annuel) Tj ET
BT /F1 11 Tf 60 700 Td 14 TL (Les ventes de 2025 ont progresse dans toutes les regions,) Tj T* (avec un bon second semestre.) Tj ET
BT /F1 11 Tf 60 640 Td [(Code ) -20 (secret : 4) 10 (2)] TJ ET
BT /F1 11 Tf 400 640 Td (1 200) Tj ET"""


def fabriquer(*pages: bytes, champs=False) -> bytes:
    w = PdfWriter()
    for c in pages or (PAGE1, b"BT /F1 12 Tf 60 700 Td (Deuxieme page) Tj ET"):
        p = w.add_blank_page(595, 842)
        f = w._add_object(DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"), N("/BaseFont"): N("/Helvetica"), N("/Encoding"): N("/WinAnsiEncoding")}))
        s = DecodedStreamObject()
        s.set_data(c)
        p[N("/Resources")] = DictionaryObject({N("/Font"): DictionaryObject({N("/F1"): f})})
        p[N("/Contents")] = w._add_object(s)
    if champs:
        p, l = w.pages[0], ArrayObject()
        vide = DecodedStreamObject()
        vide.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Form"), N("/BBox"): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(12), FloatObject(12)])})
        v = w._add_object(vide)
        for nom, sorte, y, plus in (("nom", "/Tx", 500, {}), ("accord", "/Btn", 460, {N("/AP"): DictionaryObject({N("/N"): DictionaryObject({N("/Oui"): v, N("/Off"): v})})}),
                                    ("pays", "/Ch", 420, {N("/Opt"): ArrayObject([TextStringObject("France"), TextStringObject("Mali")]), N("/Ff"): NumberObject(1 << 17)})):
            l.append(w._add_object(DictionaryObject({N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N(sorte), N("/T"): TextStringObject(nom),
                                                     N("/Rect"): ArrayObject(FloatObject(x) for x in (60, y, 260, y + 20)), **plus})))
        p[N("/Annots")] = l
        w._root_object[N("/AcroForm")] = DictionaryObject({N("/Fields"): ArrayObject(l), N("/DA"): TextStringObject("/Helv 0 Tf 0 g")})
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def faire(data, *ops):
    d = Pdf(data)
    d.appliquer(list(ops))
    return Pdf(d.octets())


def numero(d, t):
    return next(b["id"] for b in d.blocs() if t in b["text"])


def texte(d, i=0):
    return PdfReader(io.BytesIO(d.octets())).pages[i].extract_text()


def test_lecture():
    d = Pdf(fabriquer())
    b = d.blocs()
    assert [x["text"] for x in b] == ["Rapport annuel", "Les ventes de 2025 ont progresse dans toutes les regions, avec un bon second semestre.", "Code secret : 42", "1 200", "Deuxieme page"]
    assert b[0]["type"] == "heading" and b[4]["page"] == 1
    assert "### Page 2" in pour_modele(d, "a.pdf", 1) and "[3] Code secret : 42 | [4] 1 200" in pour_modele(d, "a.pdf", 1)


def test_remplacer_ne_bouge_pas_le_reste():
    a = Pdf(fabriquer())
    avant = {b["text"]: b["rect"] for b in a.blocs()}
    d = faire(fabriquer(), {"op": "replace", "id": 1, "text": "Bilan de l'été 2026"})
    ap = {b["text"]: b["rect"] for b in d.blocs()}
    assert "Rapport" not in texte(d)
    assert ap["Bilan de l'été 2026"][0] == pytest.approx(60, abs=0.5)
    for t in ("Code secret : 42", "1 200"):
        assert ap[t] == avant[t]


def test_remplacer_partout_et_mise_en_forme():
    d = faire(fabriquer(), {"op": "find_replace", "find": "2025", "replace": "2026"})
    assert "2026" in texte(d) and "2025" not in texte(d)
    d = faire(fabriquer(), {"op": "format", "ids": [1], "color": "#C00000", "size": 30})
    b = d.blocs()[0]
    assert b["couleur"] == "C00000" and b["taille"] == 30


def test_remplacer_et_colorer_le_meme_bloc():
    d = faire(fabriquer(), {"op": "replace", "id": 1, "text": "Bilan"}, {"op": "format", "ids": [1, 3], "color": "#8B0000"})
    b = d.blocs()
    assert b[0]["text"] == "Bilan" and b[0]["couleur"] == b[2]["couleur"] == "8B0000"


def test_texte_trop_long_refuse_sans_rien_changer():
    d = Pdf(fabriquer())
    with pytest.raises(DocumentError, match="ne tient pas"):
        d.appliquer([{"op": "replace", "id": 2, "text": "mot " * 900}])


def test_caviardage_enleve_les_lettres():
    d = faire(fabriquer(), {"op": "redact", "text": "42"}, {"op": "redact", "text": "Rapport"})
    brut = b"".join(p.get_contents().get_data() for p in PdfReader(io.BytesIO(d.octets())).pages)
    assert "42" not in texte(d) and "Rapport" not in texte(d) and "Code secret" in texte(d).replace("  ", " ")
    assert b"Rapport" not in brut


def test_annotations_deplacer_effacer_figer():
    png = io.BytesIO()
    from PIL import Image
    Image.new("RGBA", (40, 20), (0, 0, 200, 128)).save(png, "PNG")
    img = base64.b64encode(png.getvalue()).decode()
    d = faire(fabriquer(), {"op": "highlight", "id": 2, "text": "ventes"}, {"op": "note", "id": 1, "text": "À revoir"}, {"op": "text", "page": 1, "x": 50, "y": 50, "text": "Validé"},
              {"op": "ink", "page": 1, "paths": [[[10, 10], [20, 30], [40, 10]]]}, {"op": "shape", "page": 2, "shape": "arrow", "rect": [10, 10, 90, 90]},
              {"op": "image", "page": 2, "x": 100, "y": 100, "width": 80, "data": img, "signature": True})
    assert [a["type"] for a in d.notes()] == ["Highlight", "Text", "FreeText", "Ink", "Line", "Stamp"]
    d = faire(d.octets(), {"op": "move_note", "page": 1, "n": 2, "rect": [200, 200, 260, 220]}, {"op": "delete_note", "page": 1, "n": 0}, {"op": "delete_note", "page": 1, "n": 1})
    assert [a["type"] for a in d.notes()] == ["FreeText", "Ink", "Line", "Stamp"] and d.notes()[0]["rect"] == [200, 200, 260, 220]
    d = faire(d.octets(), {"op": "flatten"})
    assert d.notes() == [] and "/XObject" in d.pages[1]["/Resources"]


def test_formulaire():
    d = faire(fabriquer(champs=True), {"op": "fill", "field": "nom", "value": "Awa Diop"}, {"op": "fill", "field": "accord", "value": True}, {"op": "fill", "field": "pays", "value": "mali"})
    assert {c["nom"]: c["valeur"] for c in d.champs()} == {"nom": "Awa Diop", "accord": "Oui", "pays": "Mali"}
    with pytest.raises(DocumentError, match="choix inconnu"):
        Pdf(fabriquer(champs=True)).appliquer([{"op": "fill", "field": "pays", "value": "Mars"}])
    with pytest.raises(DocumentError, match="champ inconnu"):
        Pdf(fabriquer(champs=True)).appliquer([{"op": "fill", "field": "x", "value": "1"}])


def test_pages():
    d = faire(fabriquer(), {"op": "move_page", "pages": "2", "to": 1}, {"op": "insert_page", "after": 1}, {"op": "append", "data": base64.b64encode(fabriquer()).decode()})
    assert len(d.pages) == 5 and "Deuxieme" in texte(d, 0) and texte(d, 1).strip() == "" and "Rapport" in texte(d, 2)
    d = faire(d.octets(), {"op": "delete_pages", "pages": "2,4-5"})
    assert len(d.pages) == 2
    assert faire(d.octets(), {"op": "rotate", "pages": "1"}).vue()["pages"][0]["rot"] == 90
    assert len(Pdf(extraire(d.octets(), "2")).pages) == 1
    with pytest.raises(DocumentError, match="au moins une page"):
        d.appliquer([{"op": "delete_pages", "pages": "1-2"}])


def test_fichiers_refuses():
    for x in (b"", b"pas un pdf", b"%PDF-1.4\n"):
        with pytest.raises(DocumentError):
            Pdf(x)
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(fabriquer())))
    w.encrypt("essai-local")
    b = io.BytesIO()
    w.write(b)
    with pytest.raises(DocumentError, match="mot de passe"):
        Pdf(b.getvalue())


def test_versions_et_conversion(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "base", lambda: tmp_path)
    f = documents.creer("conv", "essai.pdf", fabriquer(), par="toi")
    f, _ = documents.modifier("conv", f["id"], [{"op": "replace", "id": 1, "text": "Nouveau titre"}], "seydam")
    v = documents.public(f)
    assert v["n"] == 2 and v["pdf"] and len(v["page"]["pages"]) == 2
    assert documents.comparer(f)[0]["etat"] == "modifie"
    assert "# Nouveau titre" in documents.convertir(".pdf", documents.octets(f), ".md").decode()
    assert [x["type"] for x in plan(Pdf(documents.octets(f)))][0] == "heading"
    assert "redact" in documents.outils(".pdf")[0]["function"]["description"]
