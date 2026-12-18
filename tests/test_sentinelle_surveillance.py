"""Sentinelle : fermeture d'un port et surveillance facultative. Données de démonstration."""
import json
import time

import pytest

from seydam import sentinelle, sentinelle_web
from seydam.sentinelle import centre, demo, rapport, remediation, surveillance
from test_auth import app, client  # noqa: F401
from test_auth import home as home_auth  # noqa: F401
from test_sentinelle import web  # noqa: F401
from test_sentinelle_centre import M, action, analyser, constat, demande, rap


# ── Fermer un port ────────────────────────────────────────────────────────────
def test_commande_de_fermeture():
    cmd = remediation.commande("reseau.port", "windows", {"port": 5900})
    assert "-Action Block" in cmd and "-Direction Inbound" in cmd and cmd.count("Seydam-Sentinelle-Port-5900") == 2
    assert remediation.commande("reseau.port", "windows", {"port": 5900}, annuler=True) == "Remove-NetFirewallRule -Name Seydam-Sentinelle-Port-5900"
    for mauvais in ("5900", "5900; calc", 0, 70000, True, None, 1.5):
        assert remediation.commande("reseau.port", "windows", {"port": mauvais}) is None


def test_fermer_puis_rouvrir_un_port(web):
    c = client(web, "127.0.0.1")
    e = analyser(c)
    vnc = lambda e: next((a for a in e["actions"] if a["code"] == "reseau.port" and a["vars"]["port"] == 5900), None)  # noqa: E731
    assert vnc(e)["remede"]["type"] == "attente"   # pare-feu coupé : une règle ne protégerait de rien
    assert c.post("/api/sentinelle/corriger", json=demande(e, action(e, "parefeu.profils_inactifs"))).json() == {"confirme": True}
    e = c.get("/api/sentinelle/centre").json()
    assert c.post("/api/sentinelle/corriger", json=demande(e, vnc(e))).json() == {"confirme": True}
    e = c.get("/api/sentinelle/centre").json()
    assert vnc(e) is None and any(a["code"] == "reseau.port" and a["vars"]["port"] == 3389 for a in e["actions"])   # l'autre port reste signalé
    r = c.get(f"/api/sentinelle/rapports/{e['rapport']['id']}").json()
    assert next(x for x in r["constats"] if x["code"] == "reseau.port_bloque")["vars"]["port"] == 5900
    j = e["journal"][0]
    assert c.post("/api/sentinelle/annuler", json={"entree": j["id"], "empreinte": j["annulation"]["empreinte"], "consentement": True}).status_code == 200
    assert vnc(c.get("/api/sentinelle/centre").json())


def test_regle_sans_effet_avec_un_autre_pare_feu():
    c = {**constat("reseau.port", "critique", "reseau", port=5900, service="VNC")}
    r = rap(c)
    for pf, attendu in (({"etat": "ok", "actif": True, "profilsInactifs": [], "tiers": True}, None), ({"etat": "indisponible"}, None),
                        ({"etat": "ok", "actif": True, "profilsInactifs": [], "tiers": False}, "auto")):
        x = centre._remede(c, {**r, "donnees": {"parefeu": pf}}, M)
        assert (x and x["type"]) == attendu


def test_un_risque_accepte_ne_revient_pas_chaque_jour():
    a = constat("maj.anciennes", cat="mises_a_jour", jours=62, date="2026-10-17")
    assert centre.cle(a) == centre.cle({**a, "vars": {"jours": 63, "date": "2026-10-17"}})


# ── Surveillance ──────────────────────────────────────────────────────────────
@pytest.fixture
def vieillir(monkeypatch):
    """Fait croire que la dernière analyse date de deux jours."""
    def f():
        r = centre.dernier(M)
        r["t"] -= 2 * 86400
        rapport.enregistrer(r)
    return f


def test_desactivee_par_defaut_et_accord(web, vieillir):
    c = client(web, "127.0.0.1")
    assert c.put("/api/sentinelle/surveillance", json={"actif": True, "heures": 24, "consentement": True}).json()["code"] == "sentinelle.check_first"
    assert analyser(c)["surveillance"]["actif"] is False
    vieillir()
    assert sentinelle_web.passage() is False and len(rapport.liste()) == 1   # rien n'est lu sans activation
    for mauvais in ({"consentement": False}, {"heures": 1}):
        r = c.put("/api/sentinelle/surveillance", json={"actif": True, "heures": 24, "consentement": True, **mauvais})
        assert r.json()["code"] == "sentinelle.confirm_watch"
    assert c.put("/api/sentinelle/surveillance", json={"actif": True, "heures": 24, "consentement": True}).status_code == 200
    assert sentinelle_web.passage() is True and sentinelle_web.passage() is False   # due une fois, puis plus avant 24 h
    r = rapport.liste()[0]
    assert r["auto"] and r["auteur"] is None and r["categories"] == centre.dernier(M)["categories"]
    c.put("/api/sentinelle/surveillance", json={"actif": False})
    vieillir()
    assert sentinelle_web.passage() is False


def test_alertes_seulement_pour_du_nouveau(web, vieillir, monkeypatch):
    c = client(web, "127.0.0.1")
    analyser(c)
    c.put("/api/sentinelle/surveillance", json={"actif": True, "heures": 24, "consentement": True})
    vieillir(); assert sentinelle_web.passage()
    assert c.get("/api/sentinelle/centre").json()["alertes"] == [] and c.get("/api/status").json()["sentinelleAlertes"] == 0
    # un port, un port dynamique et un compte administrateur apparaissent
    vrai = demo.jeu_courant

    def change(s):
        d = vrai(s)
        r = json.loads(d["commandes"]["windows.reseau"])
        r["tcp"] += [{"a": "0.0.0.0", "b": p, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 5120} for p in (4444, 50999)]
        d["commandes"]["windows.reseau"] = json.dumps(r)
        a = json.loads(d["commandes"]["windows.comptes"]); a["a"].append({"n": "DEMO\\intrus", "t": "User", "s": "Local"})
        d["commandes"]["windows.comptes"] = json.dumps(a)
        return d
    monkeypatch.setattr(demo, "jeu_courant", change)
    vieillir(); assert sentinelle_web.passage()
    al = {e["code"]: e for e in c.get("/api/sentinelle/centre").json()["alertes"]}
    assert al["alerte.port"]["vars"]["noms"] == "tcp/4444" and "intrus" in al["alerte.admin"]["vars"]["noms"] and al["alerte.admin"]["niveau"] == "critique"
    n = c.get("/api/status").json()["sentinelleAlertes"]
    assert n == len(al)
    assert c.post("/api/sentinelle/alertes/vues").status_code == 200 and c.get("/api/status").json()["sentinelleAlertes"] == 0
    # le port se ferme puis se rouvre : déjà connu, pas de nouvelle alerte
    monkeypatch.setattr(demo, "jeu_courant", vrai); vieillir(); assert sentinelle_web.passage()
    monkeypatch.setattr(demo, "jeu_courant", change); vieillir(); assert sentinelle_web.passage()
    assert "alerte.port" not in {e["code"] for e in c.get("/api/sentinelle/centre").json()["alertes"]}


def test_echec_signale_sans_insister(web, vieillir, monkeypatch):
    c = client(web, "127.0.0.1")
    analyser(c)
    c.put("/api/sentinelle/surveillance", json={"actif": True, "heures": 24, "consentement": True})
    vieillir()
    appels = []
    monkeypatch.setattr(rapport, "analyser", lambda *a, **k: appels.append(1) or 1 / 0)
    assert sentinelle_web.passage() is False and sentinelle_web.passage() is False and len(appels) == 1
    assert c.get("/api/sentinelle/centre").json()["surveillance"]["erreur"] == "ZeroDivisionError"
    assert surveillance.due(centre.dernier(M), time.time() + 3601)
    assert not sentinelle_web._EN_COURS.locked()


def test_rapports_automatiques_elagues(web, monkeypatch):
    monkeypatch.setattr(surveillance, "RAPPORTS_AUTO", 2)
    for i in range(4):
        r = rapport.analyser(sentinelle.executeur(), ["parefeu"])
        rapport.enregistrer({**r, "t": r["t"] + i, "auto": i != 0})
    surveillance.elaguer()
    assert [r["auto"] for r in rapport.liste()] == [True, True, False]   # l'analyse manuelle, plus ancienne, est gardée
