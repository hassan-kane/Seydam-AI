"""Lecture et création de documents bureautiques (fichiers d'essai fabriqués, jamais ceux de l'utilisateur)."""
import io

from seydam import office
from seydam.kits import docs
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import office_samples as S  # noqa: E402


def test_pdf_text_by_page():
    t = office.read("a.pdf", S.pdf(["Facture n° 42 — total 31,99 €", "Conditions générales"]))
    assert "## Page 1" in t and "Facture n° 42" in t and "31,99 €" in t and "## Page 2" in t


def test_pdf_single_page_and_scanned():
    assert office.read("a.pdf", S.pdf(["Bonjour"])).strip() == "Bonjour"
    t = office.read("scan.pdf", S.pdf([""]))
    assert t.startswith(office.NO_TEXT) and "vision" in t
    assert office.read("x.pdf", b"pas un pdf") is None


def test_docx_headings_lists_tables():
    t = office.read("r.docx", S.docx())
    assert "# Rapport annuel" in t and "12 %" in t and "- Point fort" in t and "| Région | Ventes |" in t and "| Nord | 1200 |" in t


def test_xlsx_sheets_summary_and_csv():
    t = office.read("v.xlsx", S.xlsx())
    assert "Feuille « Ventes » — 5 lignes, 2 colonnes" in t and "En-têtes : Mois, Montant" in t and "| M2 | 20 |" in t and "=SUM(B2:B4)" in t and "Feuille « Notes »" in t
    p = office.data_profile("v.xlsx", S.xlsx(100))
    assert "2 feuille(s)" in p and "aperçu des 30 premières lignes sur 102" in p and "pd.read_excel" in p
    c = office.read("c.csv", "a;b\n1;2\n".encode())
    assert "| a | b |" in c and "| 1 | 2 |" in c


def test_big_sheet_is_truncated():
    t = office.read("big.xlsx", S.xlsx(500))
    assert "lignes de plus non affichées" in t and t.count("\n| M") <= office.MAX_ROWS + 1


def test_pptx_odf_rtf():
    p = office.read("s.pptx", S.pptx())
    assert "## Diapositive 1 — Stratégie 2027" in p and p.count("Stratégie 2027") == 1 and "Ouvrir deux magasins" in p and "Notes : Parler du budget" in p
    assert "## Compte rendu" in office.read("c.odt", S.odt()) and "Réunion du lundi." in office.read("c.odt", S.odt())
    o = office.read("b.ods", S.ods())
    assert "Feuille « Budget »" in o and "| Loyer | 800 |" in o
    assert "Bienvenue" in office.read("p.odp", S.odp())
    r = office.read("l.rtf", S.rtf())
    assert "Lettre de motivation" in r and "très intéressé" in r


def test_docs_kit_uses_office_reader():
    assert "Rapport annuel" in docs.read_bytes("r.docx", S.docx())
    assert "Stratégie 2027" in docs.read_bytes("s.pptx", S.pptx())
    assert docs.read_bytes("x.docx", b"abime") is None
    assert ".xlsx" in docs.DOC_EXT and ".pptx" in docs.DOC_EXT


def test_create_docx_and_xlsx_read_back():
    name, data = office.create({"filename": "compte-rendu.docx", "title": "Compte rendu", "blocks": [
        {"type": "heading", "text": "Décisions", "level": 2}, {"type": "paragraph", "text": "Budget validé."},
        {"type": "bullets", "items": ["Recruter", "Former"]}, {"type": "numbered", "items": ["Étape 1"]},
        {"type": "table", "rows": [["Qui", "Quoi"], ["Ana", "Devis"]]}, {"type": "page_break"}]})
    assert name == "compte-rendu.docx"
    t = office.read(name, data)
    assert "Compte rendu" in t and "## Décisions" in t and "- Recruter" in t and "| Ana | Devis |" in t
    name, data = office.create({"filename": "budget.xlsx", "sheets": [{"name": "Budget", "headers": ["Poste", "Coût"],
                                                                         "rows": [["Loyer", 800], ["Repas", "250"], ["Total", "=SUM(B2:B3)"]]}]})
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(data))["Budget"]
    assert ws["A1"].value == "Poste" and ws["A1"].font.bold and ws["B3"].value == 250 and ws["B4"].value == "=SUM(B2:B3)"


def test_create_rejects_empty_and_fixes_extension():
    import pytest
    with pytest.raises(ValueError):
        office.create({"filename": "vide.docx"})
    with pytest.raises(ValueError):
        office.create({"filename": "vide.xlsx"})
    assert office.create({"filename": "x.pdf", "sheets": [{"name": "A", "rows": [[1]]}]})[0] == "x.xlsx"
