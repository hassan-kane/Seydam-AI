"""Sentinelle : centre de sécurité (état, corrections, annulation, risques acceptés, journal). Données de démonstration."""
import json
import sys
import time

import pytest

from seydam import sentinelle
from seydam.sentinelle import centre, rapport, remediation
from test_auth import PW, PW2, app, client, login  # noqa: F401
from test_auth import home as home_auth  # noqa: F401
from test_sentinelle import TOUTES, web  # noqa: F401

M = {"nom": "demonstration-windows", "systeme": "windows"}


def constat(code, niveau="attention", cat="parefeu", **v):
    return {"code": code, "niveau": niveau, "categorie": cat, "vars": v, "preuves": [], "commandes": []}


def rap(*constats, cats=TOUTES, t=None):
    return {"id": "a" * 12, "t": t or time.time(), "constats": list(constats), "lectures": {c: {"etat": "ok"} for c in cats}, "categories": list(cats)}


def analyser(c):
    r = c.post("/api/sentinelle/analyses", json={"categories": TOUTES, "consentement": True})
    assert r.status_code == 200, r.text
    return c.get("/api/sentinelle/centre").json()


def action(e, code):
    return next(a for a in e["actions"] if a["code"] == code)


def demande(e, a, **x):
    return {"rapport": e["rapport"]["id"], "cle": a["cle"], "empreinte": a["remede"]["empreinte"], "consentement": True, **x}


def test_etats(home_auth):
    assert centre.etat(None, M)["etat"] == "inconnu"
    assert centre.etat(rap(), M)["etat"] == "protege"
    assert centre.etat(rap(constat("maj.redemarrage", cat="mises_a_jour")), M)["etat"] == "corriger"
    assert centre.etat(rap(constat("partages.smb1", "critique", "partages")), M)["etat"] == "danger"
    # jamais « protégé » si un domaine n'a pas été lu, ou si la vérification est ancienne
    e = centre.etat(rap(cats=["parefeu", "reseau", "partages"]), M)
    assert e["etat"] == "incomplet" and {d["id"] for d in e["domaines"] if d["etat"] == "protege"} == {"reseau"}
    e = centre.etat(rap(t=time.time() - 8 * 86400), M)
    assert e["etat"] == "incomplet" and e["perime"]


def test_corrections_liste_fermee():
    cmd = remediation.commande
    assert cmd("parefeu.profils_inactifs", "windows", {"profils": "Public, Private"}) == "Set-NetFirewallProfile -Profile Public,Private -Enabled True"
    for mauvais in ("Public; calc", "Public' -x", "", "Tous", None):   # rapport modifié sur le disque : rien n'est construit
        assert cmd("parefeu.profils_inactifs", "windows", {"profils": mauvais}) is None
    assert cmd("inconnu", "windows", {}) is None and cmd("partages.smb1", "linux", {}) is None
    for (code, s), c in remediation.CORRECTIFS.items():
        v = {"profils": "Public", "port": 5900}
        assert code in sentinelle.textes.CONSTATS and '"' not in c.faire(v) and c.effet and c.risque
        assert c.defaire is None or c.defaire(v) != c.faire(v)
    # aucun bouton n'affaiblit l'antivirus
    assert all(remediation.CORRECTIFS[k].defaire is None for k in remediation.CORRECTIFS if k[0].startswith("antivirus"))
    assert all(code in sentinelle.textes.CONSTATS for code, _ in remediation.GUIDES)


def test_corriger_verifier_annuler(web):
    from seydam import auth
    c = client(web, "127.0.0.1")
    assert c.get("/api/sentinelle/centre").json()["etat"] == "inconnu"
    e = analyser(c)
    assert e["etat"] == "danger" and e["local"] and e["peutCorriger"]
    a = action(e, "parefeu.profils_inactifs")
    assert a["remede"]["type"] == "auto" and a["remede"]["annulable"]
    # sans accord, avec une autre commande que celle montrée, ou sur un autre rapport : rien
    for x, st in (({"consentement": False}, 400), ({"empreinte": "0" * 24}, 400), ({"rapport": "b" * 12}, 409), ({"cle": "0" * 16}, 409)):
        assert c.post("/api/sentinelle/corriger", json=demande(e, a, **x)).status_code == st, x
    assert c.get("/api/sentinelle/centre").json()["journal"] == []
    r = c.post("/api/sentinelle/corriger", json=demande(e, a))
    assert r.status_code == 200 and r.json() == {"confirme": True}
    e2 = c.get("/api/sentinelle/centre").json()
    assert "parefeu.profils_inactifs" not in {x["code"] for x in e2["actions"]} and len(e2["actions"]) == len(e["actions"]) - 1
    j = e2["journal"][0]
    assert j["type"] == "corrige" and j["confirme"] and j["annulation"]["commande"].endswith("-Enabled False")
    assert c.post("/api/sentinelle/corriger", json=demande(e, a)).status_code == 409   # déjà corrigé
    ann = {"entree": j["id"], "empreinte": j["annulation"]["empreinte"]}
    assert c.post("/api/sentinelle/annuler", json=ann).status_code == 400   # accord aussi pour annuler
    assert c.post("/api/sentinelle/annuler", json={**ann, "consentement": True}).status_code == 200
    e3 = c.get("/api/sentinelle/centre").json()
    assert action(e3, "parefeu.profils_inactifs") and [x["type"] for x in e3["journal"]] == ["annule", "corrige"]
    assert c.post("/api/sentinelle/annuler", json={**ann, "consentement": True}).status_code == 409
    ev = [(x["event"], x["etape"]) for x in auth.audit_tail(50) if x["event"] in ("sentinelle_correction", "sentinelle_annulation")]
    assert ev[::-1] == [("sentinelle_correction", "demande"), ("sentinelle_correction", "fait"), ("sentinelle_annulation", "demande"), ("sentinelle_annulation", "fait")]


@pytest.mark.parametrize("issue,statut,code", [("refus", 409, "sentinelle.refused"), ("delai", 409, "sentinelle.timeout"),
                                               ("echec", 400, "sentinelle.failed"), ("absent", 400, "sentinelle.no_elevation")])
def test_correction_non_faite(web, monkeypatch, issue, statut, code):
    c = client(web, "127.0.0.1")
    e = analyser(c)
    monkeypatch.setattr(sentinelle, "corriger", lambda *a: issue)
    r = c.post("/api/sentinelle/corriger", json=demande(e, action(e, "partages.bureau_distant")))
    assert r.status_code == statut and r.json()["code"] == code
    e = c.get("/api/sentinelle/centre").json()
    assert action(e, "partages.bureau_distant") and e["journal"][0]["type"] == "echec" and not e["journal"][0]["annulation"]


def test_correction_sans_effet_signalee(web, monkeypatch):
    c = client(web, "127.0.0.1")
    e = analyser(c)
    monkeypatch.setattr(sentinelle, "corriger", lambda *a: "ok")   # la commande aboutit, mais un réglage d'entreprise la neutralise
    r = c.post("/api/sentinelle/corriger", json=demande(e, action(e, "partages.bureau_distant")))
    assert r.json() == {"confirme": False}


def test_qui_peut_corriger(web):
    from seydam import auth, auth_web, iam
    assert "sentinelle.corriger" in iam.ADMIN_PERMS and "sentinelle.corriger" not in iam.BUILTIN["membre"]["perms"]
    alice = auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    a, b = client(web, "127.0.0.1"), client(web, "127.0.0.1")
    login(a, "alice", PW); login(b, "bob", PW2)
    e = analyser(a)
    d = demande(e, action(e, "parefeu.profils_inactifs"))
    assert b.post("/api/sentinelle/corriger", json=d).status_code == 403
    # clé d'API : lecture possible, jamais de modification de la machine
    cle = {"Authorization": "Bearer " + auth.create_api_key(alice["id"], "essai")}
    api = client(web, "127.0.0.1")
    assert api.get("/api/sentinelle/centre", headers=cle).status_code == 200
    assert api.post("/api/sentinelle/corriger", json=d, headers=cle).json()["code"] == "sentinelle.no_api_key"
    # depuis un autre appareil : la demande d'autorisation s'afficherait devant personne
    loin = client(web, "192.0.2.7")
    login(loin, "alice", PW)
    assert loin.get("/api/sentinelle/centre").json()["local"] is False
    for route in ("corriger", "ouvrir"):
        assert loin.post(f"/api/sentinelle/{route}", json=d).json()["code"] == "sentinelle.local_only"
    assert auth_web.rule_for("/api/sentinelle/corriger", "POST") == ("sentinelle.use",)


def test_risque_accepte_puis_repris(web):
    c = client(web, "127.0.0.1")
    e = analyser(c)
    a = action(e, "partages.dossiers")
    assert a["remede"] == {"type": "guide", "libelle": "Ouvrir les réglages réseau"}
    assert c.post("/api/sentinelle/ouvrir", json={"rapport": e["rapport"]["id"], "cle": a["cle"]}).status_code == 200
    assert c.post("/api/sentinelle/risques", json={"rapport": e["rapport"]["id"], "cle": a["cle"]}).status_code == 200
    e = analyser(c)   # le choix tient aux analyses suivantes
    assert [x["code"] for x in e["acceptes"]] == ["partages.dossiers"] and e["journal"][0]["type"] == "accepte"
    # un partage de plus : ce n'est plus le même risque
    assert centre.cle(a) != centre.cle({**a, "vars": {"noms": "Photos, Compta"}})
    assert c.delete(f"/api/sentinelle/risques/{a['cle']}").status_code == 200
    assert action(c.get("/api/sentinelle/centre").json(), "partages.dossiers")


def test_journal_modifie_sur_le_disque_ne_lance_rien(web):
    """Le journal est un simple fichier : une commande glissée dedans n'est jamais reprise."""
    c = client(web, "127.0.0.1")
    e = {"id": "x1", "t": 1, "type": "corrige", "code": "parefeu.profils_inactifs", "vars": {"profils": "Public; calc"}, "categorie": "parefeu",
         "niveau": "critique", "machine": M, "annulation": {"commande": "calc", "empreinte": "z"}}
    f = centre._fichier(); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"entrees": [e]}), encoding="utf-8")
    assert c.get("/api/sentinelle/centre").json()["journal"][0]["annulation"] is None
    assert c.post("/api/sentinelle/annuler", json={"entree": "x1", "empreinte": "z", "consentement": True}).status_code == 409


def test_relecture_ne_rajeunit_pas_l_analyse(home_auth, monkeypatch):
    monkeypatch.setenv("SEYDAM_SENTINELLE_DEMO", "windows")
    ex = sentinelle.executeur()
    r = rapport.analyser(ex, ["parefeu", "partages"])
    t = r["t"]
    ex.appels.clear()
    rapport.relire(ex, r, "parefeu")
    assert r["t"] == t and r["verifie"] >= t and ex.appels == ["windows.parefeu"]   # une seule catégorie relue


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_attente_et_code_de_sortie_windows():
    """Mécanisme d'attente seulement : verbe « open », donc aucune demande de droits et rien de modifié."""
    assert remediation._lancer_windows(r"C:\Windows\System32\cmd.exe", "/c exit 3", "open") == 3
    assert remediation._lancer_windows(r"C:\absent\rien.exe", "", "open") == "echec"
