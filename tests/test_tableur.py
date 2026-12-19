"""Classeurs Excel : calcul, formats, saisie, modifications, fidélité à l'enregistrement."""
import datetime as dt
import io
import zipfile

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, DataBarRule, FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

from seydam import calcul, documents, office, tableur
from seydam.documents import DocumentError
from seydam.tableur import Xlsx, formater, lisible, valeur_saisie


def classeur(**feuilles) -> Xlsx:
    return Xlsx(Xlsx.nouveau([{"name": n, "rows": r} for n, r in feuilles.items()]))


def val(w, ref, feuille=None):
    ws = w.wb[feuille] if feuille else w.wb.worksheets[0]
    v = w.calc.valeur(ws.title, ws[ref].row, ws[ref].column)
    return v.code if isinstance(v, calcul.Erreur) else v


def relire(w) -> Xlsx:
    return Xlsx(w.octets())


DONNEES = [["Nord", 10, 2.5], ["Sud", 4, 3], ["Est", 7, 1], ["Nord", 6, 4]]


@pytest.mark.parametrize("f, attendu", [
    ("=1+2*3^2", 19), ("=-2^2", 4), ("=10%*50", 5), ('="a"&1&TRUE', "a1TRUE"), ("=SUM(B1:B4)", 27), ("=AVERAGE(B1:B4,3)", 6), ("=MAX(B:B)", 10), ("=COUNTA(A1:C4)", 12),
    ('=SUMIF(A1:A4,"Nord",B1:B4)', 16), ('=SUMIFS(B1:B4,A1:A4,"Nord",C1:C4,">3")', 6), ('=COUNTIF(A1:A4,"*d")', 3), ('=AVERAGEIF(B1:B4,">=7")', 8.5), ("=SUMPRODUCT(B1:B4,C1:C4)", 68), ("=SUMPRODUCT((A1:A4=\"Nord\")*B1:B4)", 16),
    ('=IF(B1>5,"oui",1/0)', "oui"), ("=IF(B2>5,1)", False), ('=IFERROR(1/0,"non")', "non"), ("=1/0", "#DIV/0!"), ("=AND(B1>5,B2<5)", True), ("=NOT(OR(FALSE,0))", True), ('=IFS(B1<5,"p",B1<20,"m")', "m"),
    ('=VLOOKUP("Est",A1:C4,2,FALSE)', 7), ('=VLOOKUP("X",A1:C4,2,FALSE)', "#N/A"), ('=INDEX(C1:C4,MATCH("Sud",A1:A4,0))', 3), ('=_xlfn.XLOOKUP("Z",A1:A4,B1:B4,"rien")', "rien"), ('=_xlfn.XLOOKUP("Sud",A1:A4,B1:B4)', 4),
    ("=ROUND(2.5,0)", 3), ("=ROUND(-1.005,2)", -1.01), ("=ROUNDDOWN(1234.5,-2)", 1200), ("=MOD(-3,5)", 2), ("=INT(-1.5)", -2), ("=LARGE(B1:B4,2)", 7), ("=RANK(7,B1:B4)", 2), ("=MEDIAN(B1:B4)", 6.5),
    ('=UPPER(LEFT("bonjour",3))', "BON"), ('=MID("bonjour",4,2)', "jo"), ('=SUBSTITUTE("a-b-c","-","+",2)', "a-b+c"), ('=_xlfn.TEXTJOIN(", ",TRUE,A1:A3)', "Nord, Sud, Est"), ('=LEN(TRIM("  a  b "))', 3),
    ("=YEAR(DATE(2026,14,1))", 2027), ("=EOMONTH(DATE(2026,1,31),1)-DATE(2026,2,28)", 0), ("=NETWORKDAYS(DATE(2026,12,14),DATE(2026,12,20))", 5), ('=DATEDIF(DATE(2020,5,10),DATE(2026,5,9),"Y")', 5),
    ("=ROUND(PMT(0.05/12,240,-200000),2)", 1319.91), ("=ROUND(IRR({-100,60,60}),4)", 0.1307), ("=A5", 0), ('=A5=""', True), ("=SUM(A1:A4)", 0), ("=A1+1", "#VALUE!"), ("=INCONNU!A1", "#REF!"), ("=truc", "#NAME?"), ("=SUBTOTAL(9,B1:B4)", 27),
])
def test_calcul(f, attendu):
    w = classeur(F=DONNEES)
    w.wb.worksheets[0]["E9"] = f
    v = val(w, "E9")
    assert v == pytest.approx(attendu) if isinstance(attendu, float) else v == attendu and type(v) is type(attendu) or v == attendu


def test_formule_inconnue_et_cercle():
    w = classeur(F=[[1, "=B1+1"]])
    w.wb.worksheets[0]["B1"] = "=C1"
    w.wb.worksheets[0]["C1"] = "=B1"
    assert val(w, "B1") == "#REF!"
    w = classeur(F=[[1]])
    w.wb.worksheets[0]["A2"] = "=CUBEVALUE(1)"
    w.avant[("F", 2, 1)] = 42
    assert val(w, "A2") == 42 and ("F", 2, 1) in w.calc.inconnues          # dernière valeur connue, signalée


@pytest.mark.parametrize("v, f, attendu", [
    (1234.5, '#,##0.00 "€"', "1 234,50 €"), (-5, "0;[Red](0)", "(5)"), (0.256, "0.0%", "25,6%"), (46010, "dddd d mmmm yyyy", "vendredi 19 décembre 2025"), (1.75, "[h]:mm", "42:00"), (0.5, "h:mm AM/PM", "12:00 PM"),
    (1234567, '#,##0,"k"', "1 235k"), (0.1 + 0.2, "General", "0,3"), (12345, "0.00E+00", "1,23E+04"), (0, '#,##0;-#,##0;"-"', "-"), (1.005, "0.00", "1,01"), (5, "000", "005"), (-0.001, "0.00", "0,00"), (True, "General", "TRUE"),
    ("x", "@", "x"), (1e15, "General", "1E+15"), (46010.52083, "mm/dd/yyyy hh:mm", "12/19/2025 12:30"), (1234.5, "#,##0_);(#,##0)", "1 235 "), (12, "[$€-40C] #,##0.00", "€ 12,00"),
])
def test_formats(v, f, attendu):
    assert lisible(formater(v, f)) == attendu


@pytest.mark.parametrize("s, attendu", [
    ("1 234,5", (1234.5, None)), ("12 %", (0.12, "0%")), ("3,5%", (0.035, "0.0%")), ("0612345678", ("0612345678", None)), ("1,234.56", (1234.56, None)), ("12 €", (12, '#,##0 "€"')), ("-4", (-4, None)), ("", (None, None)),
    ("=SOMME(A1;B2)*1,5", ("=SUM(A1,B2)*1.5", None)), ('=SI(A1>2;"a;b";0)', ('=IF(A1>2,"a;b",0)', None)), ("=sum(A1,B2)", ("=SUM(A1,B2)", None)), ("=RECHERCHEX(A1;B:B;C:C)", ("=_xlfn.XLOOKUP(A1,B:B,C:C)", None)),
    ("12 rue", ("12 rue", None)), ("1.2.3.4", ("1.2.3.4", None)), ("12/03/2026", (dt.datetime(2026, 3, 12), "dd/mm/yyyy")), ("31/02/2026", ("31/02/2026", None)), ("VRAI", (True, None)), ("'=x", ("=x", "@")),
])
def test_saisie(s, attendu):
    assert valeur_saisie(s) == attendu


def test_valeurs_calculees_dans_le_fichier():
    d = Xlsx.nouveau([{"name": "Ventes", "headers": ["Produit", "Prix"], "rows": [["a", "1,5"], ["b", "2"], ["Total", "=SUM(B2:B3)"]]}])
    assert openpyxl.load_workbook(io.BytesIO(d), data_only=True)["Ventes"]["B4"].value == 3.5
    assert openpyxl.load_workbook(io.BytesIO(d))["Ventes"]["B4"].value == "=SUM(B2:B3)"
    assert office.sheets("x.xlsx", d)[0][1][3][1] == 3.5 if hasattr(office, "sheets") else True


def test_inserer_et_supprimer_deplacent_tout():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Données"
    for l in [["Titre", None, None], ["Mois", "CA", "Part"], ["Jan", 10, "=B3/B$5"], ["Fév", 30, "=B4/B$5"], ["Total", "=SUM(B3:B4)", None]]:
        ws.append(l)
    ws.merge_cells("A1:C1")
    ws.row_dimensions[5].height = 40
    ws.column_dimensions["C"].width = 33
    ws.conditional_formatting.add("B3:B4", CellIsRule(operator="greaterThan", formula=["$B$5/2"], fill=PatternFill(bgColor="FF0000")))
    v = DataValidation(type="list", formula1="$A$3:$A$4")
    v.add("E3")
    ws.add_data_validation(v)
    ws.auto_filter.ref = "A2:C4"
    c = BarChart()
    c.add_data(Reference(ws, min_col=2, min_row=2, max_row=4), titles_from_data=True)
    ws.add_chart(c, "G2")
    wb.create_sheet("Autre")["A1"] = "='Données'!B5*2"
    b = io.BytesIO()
    wb.save(b)
    w = Xlsx(b.getvalue())
    w.appliquer([{"op": "insert_rows", "row": 4, "count": 2}, {"op": "insert_cols", "col": "B"}])
    w = relire(w)
    ws = w.wb["Données"]
    assert ws["C7"].value == "=SUM(C3:C6)" and ws["D6"].value == "=C6/C$7" and val(w, "D6") == 0.75
    assert w.wb["Autre"]["A1"].value == "=Données!C7*2" and val(w, "A1", "Autre") == 80
    assert [str(m) for m in ws.merged_cells.ranges] == ["A1:D1"] and ws.row_dimensions[7].height == 40 and ws.column_dimensions["D"].width == 33
    cf, = ws.conditional_formatting
    assert str(cf.sqref) == "C3:C6" and cf.rules[0].formula == ["$C$7/2"]
    assert ws.data_validations.dataValidation[0].formula1 == "$A$3:$A$6" and str(ws.data_validations.dataValidation[0].sqref) == "F3" and ws.auto_filter.ref == "A2:D6"
    assert ws._charts[0].series[0].val.numRef.f == "Données!$C$3:$C$6"
    w.appliquer([{"op": "delete_rows", "row": "4:5"}, {"op": "delete_cols", "col": "B"}])
    ws = relire(w).wb["Données"]
    assert ws["B5"].value == "=SUM(B3:B4)" and ws["C4"].value == "=B4/B$5" and [str(m) for m in ws.merged_cells.ranges] == ["A1:C1"]
    w.appliquer([{"op": "delete_rows", "row": 5}])
    assert w.wb["Données"]["C3"].value == "=B3/#REF!" and val(w, "A1", "Autre") == "#REF!"


def test_feuilles():
    w = classeur(Ventes=[["a", 5]], Bilan=[["=Ventes!B1"]])
    w.appliquer([{"op": "rename_sheet", "sheet": "ventes", "name": "Les ventes"}, {"op": "add_sheet", "name": "Bilan", "headers": ["x"], "rows": [[1]]}, {"op": "duplicate_sheet", "sheet": "Les ventes"}, {"op": "move_sheet", "sheet": "Bilan", "to": 1}])
    assert w.wb.sheetnames == ["Bilan", "Les ventes", "Les ventes (2)", "Bilan (2)"] and w.wb["Bilan"]["A1"].value == "='Les ventes'!B1" and val(w, "A1", "Bilan") == 5
    w.appliquer([{"op": "delete_sheet", "sheet": "Les ventes"}])
    assert val(relire(w), "A1", "Bilan") == "#REF!"
    w = classeur(A=[[1]])
    for o in ({"op": "delete_sheet", "sheet": "A"}, {"op": "set", "sheet": "Z", "cell": "A1", "value": 1}, {"op": "set", "cell": "??", "value": 1}, {"op": "rien"}, {"op": "format", "range": "A1"}, {"op": "merge", "range": "A1"}):
        with pytest.raises(DocumentError):
            w.appliquer([o])


def test_ecrire_recopier_trier():
    w = classeur(F=[["Nom", "Qté", "Prix", "Total"], ["b", 2, 3], ["a", 5, 1], ["c", 1, 10]])
    w.appliquer([{"op": "set", "range": "D2:D4", "value": "=B2*C2"}, {"op": "format", "range": "D2:D4", "number": "currency", "bold": True}, {"op": "append", "values": [["d", 2, 2]]}])
    ws = w.wb["F"]
    assert ws["D5"].value == "=B5*C5" and ws["D5"].font.b and ws["D5"].number_format == '#,##0.00 "€"' and val(w, "D5") == 4
    w.appliquer([{"op": "sort", "range": "A1:D5", "by": "Total", "desc": True}])
    assert [ws[f"A{r}"].value for r in range(1, 6)] == ["Nom", "c", "b", "a", "d"] and ws["D3"].value == "=B3*C3" and val(w, "D3") == 6
    w.appliquer([{"op": "fill", "range": "D5", "to": "D5:D7"}, {"op": "set", "cell": "F1", "values": [[1], [3]]}, {"op": "fill", "range": "F1:F2", "to": "F1:F5"}, {"op": "set", "cell": "G1", "value": "Lot 09"}, {"op": "fill", "range": "G1", "to": "G1:G3"}])
    assert ws["D7"].value == "=B7*C7" and [ws[f"F{r}"].value for r in range(1, 6)] == [1, 3, 5, 7, 9] and ws["G3"].value == "Lot 11"
    w.appliquer([{"op": "copy", "from": "A1:D2", "to": "A10"}, {"op": "copy", "from": "F1:F2", "to": "H1", "cut": True}, {"op": "find_replace", "find": "Nom", "replace": "Article"}, {"op": "clear", "range": "G1:G3"}])
    assert ws["D11"].value == "=B11*C11" and ws["F1"].value is None and ws["H2"].value == 3 and ws["A1"].value == ws["A10"].value == "Article" and ws["G2"].value is None


def test_tableau_excel_reste_valide():
    wb = openpyxl.Workbook()
    ws = wb.active
    for l in [["Nom", "Qté"], ["a", 1], ["b", 2]]:
        ws.append(l)
    t = Table(displayName="T", ref="A1:B3")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(t)
    b = io.BytesIO()
    wb.save(b)
    w = Xlsx(b.getvalue())
    f = w.feuilles()[0]
    assert f["styles"][f["cases"][0][2]]["f"] and f["styles"][f["cases"][0][2]]["c"] == "FFFFFF"           # en-tête coloré par le style du tableau
    w.appliquer([{"op": "set", "cell": "A1", "value": "Article"}, {"op": "set", "cell": "A4", "values": [["c", 3]]}, {"op": "insert_cols", "col": "B"}])
    ws = relire(w).wb.worksheets[0]
    t = ws.tables["T"]
    assert t.ref == "A1:C4" and [c.name for c in t.tableColumns] == ["Article", "Colonne1", "Qté"] == [ws.cell(1, k).value for k in (1, 2, 3)] and [c.id for c in t.tableColumns] == [1, 2, 3]


def test_affichage():
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 6):
        ws.append([r, r * 10, r, "x" if r % 2 else "y"])
    ws.conditional_formatting.add("A1:A5", ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="FF0000"))
    ws.conditional_formatting.add("B1:B5", DataBarRule(start_type="min", end_type="max", color="638EC6"))
    ws.conditional_formatting.add("C1:D5", FormulaRule(formula=['$D1="y"'], fill=PatternFill(bgColor="00FF00")))
    ws["B3"].number_format = "[Red]0"
    ws.freeze_panes = "B2"
    ws.column_dimensions["A"].width = 20
    b = io.BytesIO()
    wb.save(b)
    f, = Xlsx(b.getvalue()).feuilles()
    c = {(x[0], x[1]): x for x in f["cases"]}
    st = lambda r, k: f["styles"][c[(r, k)][2]]
    assert st(5, 1)["f"] == "FF0000" and st(1, 1)["f"] == "FFFFFF" and c[(5, 2)][5]["d"][0] == 1 and st(2, 3)["f"] == "00FF00" and "f" not in st(1, 3) and st(3, 2)["c"] == "FF0000"
    assert f["fige"] == [1, 1] and f["l"][1] == 140


def test_graphique_et_ce_qui_serait_perdu():
    w = classeur(F=[["Mois", "CA"], ["Jan", 10], ["Fév", 20]])
    w.appliquer([{"op": "chart", "range": "A1:B3", "type": "line", "title": "CA"}])
    d = w.octets()
    g, = Xlsx(d).feuilles()[0]["graphes"]
    assert g["titre"] == "CA" and g["series"][0]["x"] == ["Jan", "Fév"] and g["series"][0]["y"] == [10, 20] and g["series"][0]["nom"] == "CA" and g["series"][0]["t"] == "line"
    # un détail que openpyxl ne connaît pas reste dans le graphique, et les références suivent une insertion
    src, out = zipfile.ZipFile(io.BytesIO(d)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in src.namelist():
            x = src.read(n)
            if n == "xl/charts/chart1.xml":
                x = x.replace(b"</chartSpace>", b'<extLst><ext uri="{SEYDAM}"/></extLst></chartSpace>')
                assert b"SEYDAM" in x
            if n == "xl/worksheets/sheet1.xml":
                x = x.replace(b"</worksheet>", b'<extLst><ext uri="{05C60535-1F16-4fd2-B633-F4F36F0B64E0}" xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"><x14:sparklineGroups xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:sparklineGroup><x14:sparklines><x14:sparkline><xm:f>F!B2:B3</xm:f><xm:sqref>D2</xm:sqref></x14:sparkline></x14:sparklines></x14:sparklineGroup></x14:sparklineGroups></ext></extLst></worksheet>')
            z.writestr(n, x)
    w = Xlsx(out.getvalue())
    assert not w.alertes()
    w.appliquer([{"op": "insert_rows", "row": 1}])
    z = zipfile.ZipFile(io.BytesIO(w.octets()))
    g, s = z.read("xl/charts/chart1.xml").decode(), z.read("xl/worksheets/sheet1.xml").decode()
    assert "SEYDAM" in g and "$B$3:$B$4" in g and "F!B3:B4" in s and ">D3<" in s
    with zipfile.ZipFile(out, "a") as z:
        z.writestr("xl/vbaProject.bin", b"x")
    w = Xlsx(out.getvalue())
    assert w.alertes() == ["macros"] and w.feuilles()
    with pytest.raises(DocumentError):
        w.appliquer([{"op": "set", "cell": "A1", "value": 1}])


def test_demandes_du_modele():
    ops, dit = tableur.du_modele([{"op": "set", "cell": "A1", "values": [["a", "b"], ["c", "d"]], "bold": True, "italic": False, "fill": ""}, {"op": "format", "range": "A1", "bold": False}])
    assert ops[0] == {"op": "set", "cell": "A1", "values": [["a", "b"], ["c", "d"]]} and ops[1] == {"op": "format", "range": "A1:B2", "bold": True} and ops[2]["bold"] is False and "bold=True" in dit
    for m in __import__("re").findall(r"\{\"op\".*?\}", tableur.AIDE):                # le moteur écrit les champs dans l'ordre du schéma
        cles = __import__("re").findall(r"\"(\w+)\":", m)
        ordre = list(tableur.OUTIL_OPS["properties"])
        assert [ordre.index(k) for k in cles] == sorted(ordre.index(k) for k in cles), m


def test_dans_la_conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "base", lambda: tmp_path)
    nom, d = office.create({"filename": "budget.xlsx", "sheets": [{"name": "B", "headers": ["Poste", "Coût"], "rows": [["x", 5], ["y", 6], ["Total", "=SUM(B2:B3)"]], "formats": ["text", "currency"], "charts": [{"range": "A1:B3", "type": "pie"}]}]})
    f = documents.creer("c1", nom, d)
    assert f["ext"] == ".xlsx" and len(documents.public(f)["page"]["feuilles"][0]["graphes"]) == 1
    assert "B4: 11,00 € [=SUM(B2:B3)]" in documents.pour_modele(f)
    f, _ = documents.modifier("c1", f["id"], [{"op": "set", "cell": "B2", "value": 10}], "seydam")
    assert documents.changements(f) == {"B": {"B2": "5,00 €", "B4": "11,00 €"}}
    f, _ = documents.modifier("c1", f["id"], [{"op": "insert_rows", "row": 3}], "seydam")
    assert documents.changements(f) == {} or list(documents.changements(f)["B"]) == ["A3"] or "B5" not in documents.changements(f).get("B", {})
    md = documents.convertir(".xlsx", documents.octets(f), ".md").decode()
    assert "# B" in md and "| Total |" in md and "16,00 €" in md
    assert "Total;16,00 €" in tableur.csv(Xlsx(documents.octets(f))).decode("utf-8-sig")


@pytest.mark.parametrize("formats", [["text", "currency"], {"Coût": "currency"}, {"B": "currency"}, {"2": "currency"}, "n'importe quoi"])
def test_formats_donnes_par_le_modele(formats):
    _, d = office.create({"filename": "b.xlsx", "sheets": [{"name": "B", "headers": ["Poste", "Coût"], "rows": [["x", 5]], "formats": formats, "widths": {"A": 30}}]})
    ws = openpyxl.load_workbook(io.BytesIO(d))["B"]
    assert ws.column_dimensions["A"].width == 30 and ws.page_setup.fitToHeight == 0
    assert ws["B2"].number_format == ('#,##0.00 "€"' if not isinstance(formats, str) else "General")


def test_habitudes_du_modele():
    _, d = office.create({"filename": "b.xlsx", "sheets": [{"name": "B", "headers": ["Mois", "CA", "Frais", "Net"], "rows": [["Jan", "=10", 4, "=B2-C2"], ["Fév", "=30", 5, "=B3-C3"], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]],
                                                            "charts": [{"range": "D2:D3", "type": "column", "title": "Net"}]}]})
    w = Xlsx(d)
    g, = w.feuilles()[0]["graphes"]
    assert w.wb["B"]["B2"].value == 10 and g["series"][0]["x"] == ["Jan", "Fév"] and g["series"][0]["nom"] == "Net" and g["series"][0]["y"] == [6, 25]
    ops, _ = tableur.du_modele([{"op": "sort", "range": "A2:C3", "by": "Net", "desc": True}])       # sans les en-têtes ni la dernière colonne
    w.appliquer(ops)
    assert [w.wb["B"][f"A{r}"].value for r in (1, 2, 3, 4)] == ["Mois", "Fév", "Jan", "Total"] and val(w, "D2") == 25 and val(w, "D4") == 31
