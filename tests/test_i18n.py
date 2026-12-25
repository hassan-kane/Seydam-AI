"""Traductions de l'interface : catalogues complets et cohérents, codes d'erreur du serveur, préférence de langue."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import i18n_tool as T  # noqa: E402

LANGS = [l for l in T.languages() if l != "fr"]


def test_fr_contient_toutes_les_phrases_du_code():
    fr = T.load("fr")
    missing = [k for k in T.code_keys() if k not in fr]
    assert not missing, f"lance « python tests/i18n_tool.py sync » : {missing[:10]}"


def test_aucun_texte_francais_hors_de_tr():
    """Un texte écrit en dur dans une page resterait en français dans toutes les langues."""
    import re
    francais = re.compile(r"[éèêàùçôîœÉÀ]|\b(le|la|les|un|une|des|du|de|ton|ta|tes|et|ou|pour|dans|sur|avec|sans|aucun|Annuler|Supprimer|Installer|Fermer|Nom|Auteur|Licence|Enregistrer|Ajouter|Modifier|Retirer|Exporter)\b")
    appel = re.compile(r"""\b(tr|nt)\(("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`]*`)""")
    lieux = [re.compile(r">\s*([^<>${}`]{3,}?)\s*(?=<|\$\{)"), re.compile(r'(?:placeholder|title|aria-label)="([^"$]{3,})"'), re.compile(r"""\b(?:toast|confirm|alert)\(['"`]([^'"`]{4,})""")]
    trouves = []
    for f in sorted(T.UI.glob("*.js")):
        if f.name in T.JS_SKIP:
            continue
        for i, ligne in enumerate(f.read_text(encoding="utf-8").split("\n"), 1):
            if len(ligne) > 6000 or ligne.lstrip().startswith(("//", "*", "/*")):
                continue
            nue = appel.sub("TR(", ligne)
            trouves += [f"{f.name}:{i} {m[1][:60]}" for r in lieux for m in r.finditer(nue) if francais.search(m[1]) and not re.search(r"=>|&&|\|\||;$|\bconst\b|\(\)|= ", m[1])]
    assert not trouves, trouves[:12]


def test_codes_serveur_dans_fr():
    fr = T.load("fr")
    for k, v in T.server_codes().items():
        assert fr.get(k) == v, k


def test_pluriels_francais():
    fr = T.load("fr")
    for k, v in T.PLURALS.items():
        if k in fr:
            assert fr[k] == v, k


def test_langues_livrees():
    assert {"fr", "en", "de", "es", "it", "nl", "pl", "pt", "tr", "ru", "ar", "zh", "ja"} == set(T.languages())
    js = (T.UI / "i18n.js").read_text(encoding="utf-8")
    for l in T.languages():   # toute langue livrée est proposée dans le réglage
        assert f"{l}:" in js, l
        from seydam import agent, auth, recuperation
        assert l in auth.UI_LANGS and l in agent.UI_LANG_NAMES and l in recuperation.TEXTES and l in recuperation.MOTIFS, l
        assert f"\n  {l}: [" in (T.UI / "sw.js").read_text(encoding="utf-8"), l


@pytest.mark.parametrize("lang", LANGS)
def test_catalogue_complet_et_variables(lang):
    pb = T.problems(lang)
    assert not pb, f"{lang} : {len(pb)} problème(s), ex. {pb[:5]}"


@pytest.mark.parametrize("lang", T.languages())
def test_catalogue_json_valide(lang):
    cat = json.loads((T.LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    for k, v in cat.items():
        assert isinstance(v, (str, dict)), k
        if isinstance(v, dict):
            assert "other" in v, k


def test_classement_des_messages():
    from seydam import errors
    assert errors.classify("Dossier introuvable : C:/x") == ("workspace.not_found", {"path": "C:/x"})
    assert errors.classify("Réservé aux administrateurs.") == ("auth.admin_only", None)
    assert errors.classify("Existe déjà : src/a.py") == ("ide.exists", {"path": "src/a.py"})   # éditeur de code
    assert errors.classify("Commit impossible : rien à valider.") == ("ide.nothing_to_commit", None)
    assert errors.classify("texte inconnu") == (None, None)
    b = errors.body("Connexion requise.", code="login")
    assert b["code"] == "login" and b["msgCode"] == "auth.login_required"


def test_regle_de_langue_du_modele():
    from seydam import agent
    s = agent._system({}, [], [], False, "", "de")
    assert "langue du dernier message" in s and "allemand" in s
    assert "langue du dernier message" in agent._system({}, [], [], False, "")


# ── HTTP : préférence de langue par compte, codes d'erreur, ressources publiques ──
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401  (fixtures réutilisées)


def test_guides_vus_gardes_avec_le_compte(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    pc, tel = client(app), client(app)
    login(pc, "alice", PW); login(tel, "alice", PW)
    assert pc.put("/api/auth/prefs", json={"guides": ["studio", "inconnu", 3]}).json()["prefs"]["guides"] == ["studio"]
    assert tel.put("/api/auth/prefs", json={"guides": ["chat"]}).json()["prefs"]["guides"] == ["chat", "studio"]   # ajoutés, pas remplacés
    assert pc.put("/api/auth/prefs", json={"lang": "fr"}).json()["prefs"] == {"guides": ["chat", "studio"], "lang": "fr"}
    assert pc.put("/api/auth/prefs", json={"guides": "chat"}).json()["prefs"]["guides"] == ["chat", "studio"]


def test_prefs_par_compte_et_codes(app):
    from seydam import auth
    local = client(app, "127.0.0.1")
    assert local.put("/api/auth/prefs", json={"lang": "de"}).json()["prefs"] == {"lang": "de"}   # sans compte : « Cet ordinateur »
    r = local.put("/api/auth/prefs", json={"lang": "xx"})
    assert r.status_code == 400 and r.json()["code"] == "auth.bad_lang"
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    a, b = client(app), client(app)
    login(a, "alice", PW); login(b, "bob", PW2)
    assert a.put("/api/auth/prefs", json={"lang": "en"}).json()["prefs"]["lang"] == "en"
    assert b.get("/api/auth/prefs").json()["prefs"] == {}
    assert a.get("/api/status").json()["user"]["prefs"] == {"lang": "en"}
    r = client(app).get("/api/conversations")                       # garde : message + code historique + code de traduction
    assert r.status_code == 401 and r.json()["code"] == "login" and r.json()["msgCode"] == "auth.login_required"
    r = client(app).post("/api/auth/login", json={"name": "alice", "password": "faux mot de passe"})
    assert r.json()["code"] == "auth.bad_credentials"
    for path in ("/ui/i18n.js", "/ui/locales/en.json"):            # page de connexion : accessibles sans session
        assert client(app).get(path).status_code == 200, path
    assert client(app).get("/ui/locales/de.json").headers["cache-control"] == "no-cache"
