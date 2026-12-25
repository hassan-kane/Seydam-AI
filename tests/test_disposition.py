"""Disposition des écrans : ce qui a déjà cassé une fois et ne se voit qu'à certaines tailles."""
import pathlib
import re

UI = pathlib.Path(__file__).resolve().parents[1] / "seydam" / "ui"


def lire(nom):
    return (UI / nom).read_text(encoding="utf-8")


def blocs(css, debut):
    """Contenu des blocs dont l'en-tête commence par `debut` (accolades équilibrées)."""
    for m in re.finditer(re.escape(debut), css):
        i = css.index("{", m.start())
        n, j = 1, i + 1
        while n:
            n += {"{": 1, "}": -1}.get(css[j], 0)
            j += 1
        yield css[i + 1:j - 1]


def test_colonnes_du_studio_selon_sa_place_seulement():
    """Deux systèmes (écran et place réelle) se contredisaient : le Studio finissait écrasé dans un coin."""
    css = lire("style.css")
    assert not [b for b in blocs(css, "@media (max-width") if ".st-body" in b]
    assert any(".st-body" in b for b in blocs(css, "@container studio"))


def test_code_toujours_dans_sa_colonne():
    """Panneau latéral masqué, le code glissait dans une colonne de largeur nulle."""
    assert re.search(r"\.ide > \.ide-main \{ grid-column: 3; \}", lire("ide.css"))


def test_barre_de_saisie_sur_deux_lignes():
    assert "classList.toggle('deux', barre.scrollWidth > barre.clientWidth)" in lire("app.js")
    assert ".toolbar.deux { flex-wrap: wrap; }" in lire("style.css")


def test_un_seul_panneau_a_cote_de_la_conversation():
    doc, ide, nav = lire("documents.js"), lire("ide.js"), lire("navigateur.js")
    montrer = doc[doc.index("async function montrer"):][:600]
    assert "IDE?.fermerDock" in montrer and "Navigateur?.fermerDock" in montrer
    assert "Documents?.fermer()" in ide[ide.index("function openAtelier"):][:500]
    assert "Documents?.fermer()" in nav[nav.index("function ouvrirDock"):][:300]
    app = lire("app.js")
    assert "Documents?.quitter(null)" in app[app.index("function setMode"):][:2500]


def test_l_editeur_ne_capte_pas_les_autres_bibliotheques():
    js = lire("ide.js")
    assert js.index("define.amd = undefined") > js.index("vs/editor/editor.main")


def test_design_ferme_ses_menus_en_partant():
    js = lire("design.js")
    assert "closeMenus()" in js[js.index("function unmount"):][:160]


def test_pastille_du_selecteur_suit_les_boutons():
    """Sur téléphone, la barre retire ses libellés après coup : la pastille gardait l'ancienne largeur et couvrait trois espaces."""
    js = lire("app.js")
    corps = js[js.index("const ajusterBarre"):js.index("let prevu = 0")]
    assert corps.index("classList.add('s' + n)") < corps.index("placeModeThumb()")


def test_page_de_connexion_sur_petit_telephone():
    """Écran de 320 px : la colonne grandissait avec son contenu et la carte sortait de l'écran."""
    bloc = next(blocs(lire("style.css"), ".auth-page {"))
    assert "grid-template-columns: minmax(0, 1fr)" in bloc
