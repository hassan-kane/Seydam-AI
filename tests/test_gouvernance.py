"""Gouvernance de la donnée, pilotage et conseiller de modèles.

Couvre : détection et masquage des données sensibles (Luhn, IBAN, NIR, clés…), ré-injection (y compris au fil d'un flux
coupé au milieu d'un jeton), règles de sortie sur chaque chemin (providers.request, discussion, relais /v1, tâches
programmées), journal des envois sans aucune donnée personnelle, quotas, coûts, rétention, et conseiller de modèles sur des
machines simulées (8, 12 et 24 Go de VRAM, Mac 16 et 64 Go, processeur seul).

Un faux serveur « externe » (API /v1/chat/completions) (renvoie en écho ce qu'il reçoit, en petits morceaux) permet de vérifier
ce qui sort réellement de la machine.
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402

from seydam import auth_web, conseiller, config, gouvernance, masquage, pilotage, providers, store  # noqa: E402

KEY = "cle-externe-tres-secrete-4242"
G = 1024 ** 3
EMAIL, TEL, IBAN, CARTE = "alice.martin@exemple.fr", "06 12 34 56 78", "FR76 3000 6000 0112 3456 7890 189", "4111 1111 1111 1111"


# ── Faux serveur externe (écho) ───────────────────────────────────────────────
class Echo:
    """API /v1/chat/completions : répond « Reçu : <dernier message> » en morceaux de 4 caractères (les jetons sont coupés)."""

    def __init__(self):
        self.seen = []
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

            def do_GET(self):
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    return self._json(401, {"error": "clé"})
                self._json(200, {"object": "list", "data": [{"id": "modele-ext", "object": "model"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                fake.seen.append(body)
                last = (body.get("messages") or [{}])[-1]
                text = last.get("content") if isinstance(last.get("content"), str) else ""
                reply = "Reçu : " + text[-120:]
                if not body.get("stream"):
                    return self._json(200, {"choices": [{"message": {"role": "assistant", "content": reply}}],
                                            "usage": {"prompt_tokens": 50, "completion_tokens": 7}})
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Connection", "close")
                self.end_headers(); self.close_connection = True
                for i in range(0, len(reply), 4):
                    self.wfile.write(f"data: {json.dumps({'choices': [{'index': 0, 'delta': {'content': reply[i:i + 4]}}]})}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(f"data: {json.dumps({'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 50, 'completion_tokens': 7}})}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()

        self.port = free_port()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.port}/v1"

    def stop(self):
        self.httpd.shutdown(); self.httpd.server_close()


@pytest.fixture
def home(tmp_path, monkeypatch):
    assert ".seydam-ai" not in str(tmp_path)
    for k in ("home", "logs", "library", "conversations", "models"):
        monkeypatch.setattr(config.P, k, tmp_path / k if k != "home" else tmp_path)
    monkeypatch.setattr(config.P, "state", tmp_path / "state.json")
    pilotage._CACHE.clear(); pilotage._ALERTES.clear(); providers._DOWN.clear()
    yield tmp_path
    pilotage._CACHE.clear()


def _externe(st, url, name="Nuage"):
    """API externe (HTTPS exigé à l'ajout) pointée ensuite sur le faux serveur local, pour les tests."""
    st["providers"]["allowExternal"] = True
    srv = providers.add(st, name, "https://api.exemple.invalid/v1", "external", KEY)
    srv["url"] = url
    srv["models"] = [{"id": "modele-ext", "enabled": True}]
    config.save(st)
    return srv


# ── Masquage ──────────────────────────────────────────────────────────────────
def test_luhn_iban_nir():
    assert masquage.luhn("4111111111111111") and not masquage.luhn("4111111111111112")
    assert masquage.iban_ok("FR7630006000011234567890189") and not masquage.iban_ok("FR7630006000011234567890188")
    assert masquage.nir_ok("185057800608491") and not masquage.nir_ok("185057800608492")


def test_detection_et_faux_positifs():
    t = (f"Écris à {EMAIL} ou au {TEL} (+44 20 7946 0958). IBAN {IBAN}, carte {CARTE}, NIR 1 85 05 78 006 084 91, "
         "serveur 192.168.1.20 et 2001:db8::1, clé sk-proj-AbCdEf1234567890XyZabc, AKIAIOSFODNN7EXAMPLE, token=Zx81Lm02")
    types = sorted({x[2] for x in masquage.trouver(t)})
    assert types == ["CARTE", "CLE", "EMAIL", "IBAN", "IP", "NIR", "TEL"], masquage.trouver(t)
    propre = ("Version 3.11.4 du 12/05/2024, prix 1 299,99 €, commande n° 2024-118, modèle qwen3-30b-a3b, "
              "carte 4111 1111 1111 1112 (Luhn faux), ratio 0.75, port 8080, heure 10:30:15")
    assert masquage.trouver(propre) == [], masquage.trouver(propre)


def test_masquage_reversible_et_stable():
    tbl = masquage.Table()
    a = masquage.masquer_texte(f"Contact : {EMAIL}, tél. {TEL}", tbl)[0]
    b = masquage.masquer_texte(f"Rappel : {EMAIL}", tbl)[0]
    assert EMAIL not in a + b and TEL.replace(" ", "") not in (a + b).replace(" ", "")
    assert "[EMAIL_1]" in a and "[EMAIL_1]" in b and "[TEL_1]" in a  # même valeur → même jeton
    assert masquage.reinjecter("Écris à [EMAIL_1] ou [TEL_1].", tbl) == f"Écris à {EMAIL} ou {TEL}."
    # dans du JSON brut (arguments d'outil, relais /v1) : valeur échappée
    tbl2 = masquage.Table(); masquage.masquer_texte('mot de passe : "pa\\ss"' + " " + EMAIL, tbl2)
    assert json.loads('{"a": "' + masquage.reinjecter("[EMAIL_1]", tbl2, json_echappe=True) + '"}')["a"] == EMAIL


def test_reinjection_au_fil_du_flux():
    tbl = masquage.Table(); masquage.masquer_texte(EMAIL + " " + IBAN, tbl)
    morceaux = ["Envoie à [EM", "AIL", "_1", "] le virement sur [IB", "AN_1]", " merci ["]
    r = masquage.Reinjecteur(tbl)
    out = "".join(r(m) for m in morceaux) + r.fin()
    assert out == f"Envoie à {EMAIL} le virement sur {IBAN} merci [", out


def test_masquage_du_corps_complet():
    tbl = masquage.Table()
    body = {"messages": [{"role": "system", "content": "Tu aides."},
                         {"role": "user", "content": [{"type": "text", "text": f"Mon e-mail : {EMAIL}"}]},
                         {"role": "assistant", "tool_calls": [{"function": {"name": "f", "arguments": json.dumps({"to": EMAIL})}}]}]}
    out, n = masquage.masquer_corps(body, tbl)
    s = json.dumps(out, ensure_ascii=False)
    assert EMAIL not in s and n["EMAIL"] >= 2 and EMAIL in json.dumps(body)  # l'original n'est pas modifié


# ── Règles de sortie ──────────────────────────────────────────────────────────
def test_regles_par_defaut_et_validation(home):
    cfg = gouvernance.charger()
    assert cfg["defaut"] == "interne" and gouvernance.permis("interne", "externe", cfg)
    assert not gouvernance.permis("confidentiel", "externe", cfg) and gouvernance.permis("confidentiel", "serveur", cfg)
    assert not gouvernance.permis("secret", "serveur", cfg) and gouvernance.permis("secret", "local", cfg)
    assert {k: r["masquage"] for k, r in cfg["regles"].items()} == {"public": "non", "interne": "externe", "confidentiel": "externe", "secret": "externe"}
    with pytest.raises(ValueError):  # une étiquette plus sensible ne peut pas sortir plus loin
        gouvernance.modifier({"regles": {"secret": {"sortie": "externe"}}})
    with pytest.raises(ValueError):
        gouvernance.modifier({"defaut": "tres-secret"})
    assert gouvernance.plus_stricte("public", None, "confidentiel", "interne") == "confidentiel"
    c = {"id": "abcdef0123456789", "messages": []}
    assert gouvernance.etiquette_conversation(c) == "interne"
    gouvernance.modifier({"defaut": "confidentiel"})
    assert gouvernance.etiquette_conversation(c) == "confidentiel"
    assert gouvernance.etiquette_conversation({**c, "label": "secret"}) == "secret"
    # une étiquette posée explicitement compte (la baisser sous le défaut demande gouvernance.admin, vérifié à la pose) ;
    # le projet de la conversation l'élève
    assert gouvernance.etiquette_conversation({**c, "label": "public"}) == "public"
    gouvernance.modifier({}); cfg = gouvernance.charger(); cfg["espaces"][gouvernance._norm_path(str(home))] = "secret"; gouvernance.enregistrer(cfg)
    assert gouvernance.etiquette_conversation({**c, "label": "public", "workspace": {"path": str(home)}}) == "secret"


def test_refus_vers_api_externe_et_journal(home):
    fake = Echo()
    try:
        st = config.load(); srv = _externe(st, fake.url)
        tgt = lambda lab: {"remote": srv["id"], "upstream": "modele-ext", "id": f"@{srv['id']}/modele-ext",  # noqa: E731
                           "gouv": {"uid": "u1", "label": lab, "source": "discussion"}}
        body = {"messages": [{"role": "user", "content": f"Écris à {EMAIL}"}]}
        for lab in ("confidentiel", "secret"):
            with pytest.raises(gouvernance.Refus) as e:
                providers.request(tgt(lab), body, state=config.load())
            assert "API externe" in str(e.value) or "machine" in str(e.value)
        assert not fake.seen
        audit = (home / "logs" / "audit.log").read_text(encoding="utf-8")
        assert "envoi_refuse" in audit and EMAIL not in audit
        # « public » : jamais masqué, part tel quel, journalisé sans contenu
        url, hdr, sent = providers.request(tgt("public"), body, state=config.load())
        assert sent["messages"][0]["content"].endswith(EMAIL) and hdr["Authorization"] == f"Bearer {KEY}"
        # « interne » : masqué vers les API externes, sans aucun réglage
        t = tgt("interne")
        url, hdr, sent = providers.request(t, body, state=config.load())
        assert EMAIL not in json.dumps(sent) and "[EMAIL_1]" in sent["messages"][0]["content"]
        assert gouvernance.reinjecter("Réponse pour [EMAIL_1]", t) == f"Réponse pour {EMAIL}"
        gouvernance.completer(t, {"prompt_tokens": 12, "completion_tokens": 34})
        rows = gouvernance.lire_journal()
        assert len(rows) == 2 and rows[0]["masque"] and rows[0]["masques"] == {"EMAIL": 1}
        assert rows[0]["jetonsEntree"] == 12 and rows[0]["jetonsSortie"] == 34 and not rows[0]["estime"]
        assert rows[1]["masque"] is False and rows[1]["etiquette"] == "public" and rows[1]["sorte"] == "externe"
        # jamais de donnée personnelle dans les journaux ni dans l'export
        for f in (home / "logs").glob("*"):
            assert EMAIL not in f.read_text(encoding="utf-8"), f
        assert EMAIL not in gouvernance.exporter_csv(rows)
    finally:
        fake.stop()


def test_serveur_local_jamais_bloque(home):
    st = config.load()
    srv = providers.add(st, "GPU local", "http://127.0.0.1:9/v1", "server", None)
    config.save(st)
    assert gouvernance.destination(srv) == "local"
    url, _, sent = providers.request({"remote": srv["id"], "upstream": "m", "gouv": {"label": "secret"}}, {"messages": []}, state=config.load())
    assert sent["model"] == "m"


def test_alternative_et_etiquette_des_documents(home):
    st = config.load(); srv = _externe(st, "http://127.0.0.1:9/v1")
    st["models"] = [{"id": "qwen3-8b", "name": "Qwen3 8B"}]
    ext = f"@{srv['id']}/modele-ext"
    assert gouvernance.modele_permis(st, "interne", ext) and not gouvernance.modele_permis(st, "confidentiel", ext)
    assert gouvernance.alternative(st, "confidentiel", ext, None, "qwen3-8b") == "qwen3-8b"
    assert gouvernance.alternative(st, "confidentiel", ext, {ext}, None) is None
    msg = gouvernance.message_refus("confidentiel", "externe", "Nuage")
    from seydam import errors
    assert errors.classify(msg) == ("gouv.refused_external", {"label": "confidentiel", "name": "Nuage"})
    assert errors.classify(gouvernance.message_refus("secret", "serveur", "GPU"))[0] == "gouv.refused_local"
    # un document d'une collection « confidentiel » élève l'étiquette de l'envoi
    gouvernance.modifier({"bibliotheque": "confidentiel"})
    t = {"gouv": {"label": "interne", "uid": None}}
    gouvernance.elever_sources(t, [{"kind": "doc", "file": str(home / "library" / "note.md")}])
    assert t["gouv"]["label"] == "confidentiel"


def test_etiquette_par_equipe_et_droit_de_baisser(home, monkeypatch):
    from seydam import auth, iam
    monkeypatch.setattr(iam, "user_teams", lambda d, uid: ["finance"] if uid == "u-fin" else [])
    monkeypatch.setattr(auth, "get_user", lambda uid, d=None: {"id": uid})
    monkeypatch.setattr(auth, "can", lambda u, p, d=None: bool(u and u.get("admin")) and p == "gouvernance.admin")
    gouvernance.modifier({"equipes": {"finance": "confidentiel"}})
    assert gouvernance.defaut_utilisateur("u-fin") == "confidentiel" and gouvernance.defaut_utilisateur("u-autre") == "interne"
    assert not gouvernance.peut_poser({"id": "u-fin"}, "interne") and gouvernance.peut_poser({"id": "u-fin"}, "secret")
    assert gouvernance.peut_poser({"id": "u-fin", "admin": True}, "public")


def test_permissions_des_routes():
    assert auth_web.rule_for("/api/gouvernance", "PUT") == ("gouvernance.admin",)
    assert auth_web.rule_for("/api/gouvernance/retention/purger", "POST") == ("gouvernance.admin",)
    assert auth_web.rule_for("/api/gouvernance/journal", "GET") == ("audit.read",)
    assert auth_web.rule_for("/api/gouvernance/moi", "GET") == ()
    assert auth_web.rule_for("/api/pilotage", "GET") == ("pilotage.read", "pilotage.admin")
    assert auth_web.rule_for("/api/pilotage/reglages", "PUT") == ("pilotage.admin",)
    assert auth_web.rule_for("/api/conseiller", "GET") == ("modeles.admin",)


# ── Pilotage : coûts, énergie, quotas ─────────────────────────────────────────
def test_couts_et_tableau(home, monkeypatch):
    monkeypatch.setattr(pilotage, "_nvidia_watts", lambda: None)
    pilotage.modifier({"prix": {"nuage": {"entree": 2.5, "sortie": 10}}, "kwh": 0.3})
    pilotage.enregistrer("u1", "@nuage/modele-ext", "nuage", "externe", 1_000_000, 100_000, 1200, 300, "discussion")
    pilotage.enregistrer("u1", "qwen3-8b", "local", "local", 2000, 500, 3600_000, 100, "atelier", gen_ms=3600_000,
                         state={"hardware": {"gpus": [{"vendor": "nvidia", "name": "RTX 4070", "vram": 12 * G, "integrated": False}]}})
    recs = pilotage.lire()
    assert len(recs) == 2 and recs[1]["wh"] > 50 and recs[1]["puissanceOrigine"] == "estimée"
    cfg = pilotage.charger()
    assert pilotage.cout_api(recs[0], cfg) == pytest.approx(3.5)
    assert pilotage.cout_energie(recs[1], cfg) == pytest.approx(recs[1]["wh"] / 1000 * 0.3)
    tb = pilotage.tableau("mois")
    assert tb["total"]["requetes"] == 2 and tb["total"]["coutApi"] == pytest.approx(3.5)
    assert {r["cle"] for r in tb["modele"]} == {"@nuage/modele-ext", "qwen3-8b"} and len(tb["jour"]) == 30
    assert {r["cle"] for r in tb["source"]} == {"discussion", "atelier"}
    csv = pilotage.exporter_csv(recs)
    assert csv.splitlines()[0].startswith("date,uid") and "3.5" in csv
    monkeypatch.setattr(pilotage, "_nvidia_watts", lambda: 187.5)
    pilotage._POWER.update(t=0)
    assert pilotage.puissance() == (187.5, "mesurée")
    pilotage.modifier({"puissance": 250})
    assert pilotage.puissance() == (250.0, "réglée")


def test_quotas_blocage_alerte_et_equipe(home, monkeypatch):
    from seydam import iam
    monkeypatch.setattr(iam, "user_teams", lambda d, uid: ["ventes"] if uid == "u2" else [])
    assert pilotage.verifier("u1")["etat"] == "ok"
    pilotage.modifier({"quotas": {"defaut": {"jetonsJour": 1000, "action": "bloquer"}, "equipes": {"ventes": {"jetonsJour": 500, "action": "alerter"}}}})
    pilotage.enregistrer("u1", "m", "local", "local", 900, 50, 10)
    assert pilotage.verifier("u1")["etat"] == "ok"
    pilotage.enregistrer("u1", "m", "local", "local", 40, 20, 10)
    v = pilotage.verifier("u1")
    assert v["etat"] == "bloque"
    from seydam import errors
    assert errors.classify(v["message"]) == ("quota.tokens", {"used": "1010", "limit": "1000"})
    with pytest.raises(pilotage.QuotaDepasse):
        pilotage.exiger("u1")
    # équipe en alerte seulement : le quota par défaut ne s'applique plus au membre
    pilotage.enregistrer("u2", "m", "local", "local", 600, 0, 10)
    assert pilotage.exiger("u2")["etat"] == "alerte"
    audit = (home / "logs" / "audit.log").read_text(encoding="utf-8")
    assert "quota_bloque" in audit and "quota_alerte" in audit
    # budget du mois (coût des API)
    pilotage.modifier({"prix": {"nuage": {"entree": 1000, "sortie": 0}}, "quotas": {"utilisateurs": {"u3": {"budgetMois": 1, "action": "bloquer"}}}})
    pilotage.enregistrer("u3", "@nuage/x", "nuage", "externe", 2000, 0, 10)
    assert pilotage.verifier("u3")["etat"] == "bloque" and "Budget" in pilotage.verifier("u3")["message"]


# ── Rétention ─────────────────────────────────────────────────────────────────
def test_retention_jamais_sans_reglage_puis_purge(home):
    vieux = time.time() - 40 * 86400
    a = store.new("ancienne confidentielle"); a["label"] = "confidentiel"; a["updated"] = vieux; store.save(a, touch=False)
    b = store.new("ancienne interne"); b["updated"] = vieux; store.save(b, touch=False)
    c = store.new("récente confidentielle"); c["label"] = "confidentiel"; store.save(c)
    d = store.new("ancienne en cours"); d["label"] = "confidentiel"; d["updated"] = vieux; store.save(d, touch=False)
    gouvernance._ecrire({"id": "x1", "t": vieux, "uid": "u"}); gouvernance._ecrire({"id": "x1", "fin": True, "jetonsSortie": 3})
    gouvernance._ecrire({"id": "x2", "t": time.time(), "uid": "u"})
    # rien de réglé : rien ne bouge, la tâche n'est même pas due
    assert gouvernance.purger()["conversations"] == 0 and not gouvernance.purge_due(time.time())
    assert all(store.get(x["id"]) for x in (a, b, c, d))
    gouvernance.modifier({"retention": {"conversations": {"confidentiel": 30}, "envois": 30}})
    assert gouvernance.purge_due(time.time())
    sim = gouvernance.purger(busy=lambda cid: cid == d["id"], simuler=True)
    assert sim["conversations"] == 1 and sim["envois"] == 1 and store.get(a["id"])
    res = gouvernance.purger(busy=lambda cid: cid == d["id"])
    assert res["conversations"] == 1 and res["envois"] == 1
    assert store.get(a["id"]) is None and store.get(b["id"]) and store.get(c["id"]) and store.get(d["id"])
    assert [r["id"] for r in gouvernance.lire_journal()] == ["x2"]
    assert "retention_purge" in (home / "logs" / "audit.log").read_text(encoding="utf-8")
    assert not gouvernance.purge_due(time.time())  # une fois par jour


# ── Conseiller de modèles ─────────────────────────────────────────────────────
def _hw(gpu=None, ram=32, cores=8, apple=False):
    g = []
    if apple:
        usable = ram * G * (0.66 if ram <= 36 else 0.75)
        g = [{"vendor": "apple", "name": "Apple GPU", "vram": usable, "freeVram": usable, "unified": True, "integrated": False, "bandwidthGBs": 400 if ram > 32 else 120}]
    elif gpu:
        g = [{"vendor": "nvidia", "name": gpu[0], "vram": gpu[1] * G, "freeVram": (gpu[1] - 0.5) * G, "bandwidthGBs": gpu[2], "integrated": False}]
    return {"os": {"platform": "darwin" if apple else "win32", "arch": "arm64" if apple else "amd64", "name": "t"},
            "cpu": {"name": "CPU", "physicalCores": cores, "logicalCores": cores * 2, "features": {}},
            "ram": {"total": ram * G, "free": ram * G / 2, "bandwidthGBs": 400 if apple and ram > 32 else (120 if apple else 80), "channels": 2},
            "gpus": g, "disk": {"free": 500 * G}}


MACHINES = {"8 Go": _hw(("RTX 4060", 8, 272)), "12 Go": _hw(("RTX 4070", 12, 504)), "24 Go": _hw(("RTX 4090", 24, 1008), 64, 16),
            "Mac 16 Go": _hw(ram=16, apple=True), "Mac 64 Go": _hw(ram=64, apple=True, cores=12), "processeur seul": _hw(ram=32, cores=8)}


@pytest.mark.parametrize("nom", list(MACHINES))
def test_conseiller_ensemble_complet(home, nom):
    hw = MACHINES[nom]
    p = conseiller.proposer(config.load(), hw=hw, watch=[], voice_installed=False, tts_langs=[], embedder_installed=False, free=500 * G)
    slots = [e["slot"] for e in p["elements"]]
    assert {"general", "code", "reasoning", "vision", "voix", "documents"} <= set(slots), slots
    gen = next(e for e in p["elements"] if e["slot"] == "general")
    assert gen["id"] and gen["tps"] >= conseiller.MIN_TPS and gen["bytes"] > 0 and gen["license"] and "ok" in gen["commercial"]
    mem = (hw["gpus"][0]["vram"] if hw["gpus"] else 0) + hw["ram"]["total"]
    for e in p["elements"]:
        if not e.get("id"):
            continue
        assert e["action"] and e["action"]["url"] in ("/api/models/install", "/api/hub/install", "/api/voice/install", "/api/voice/tts/install",
                                                     "/api/embedder/install")  # installer seulement, jamais supprimer
        assert e["bytes"] < mem, (nom, e)
        if not hw["gpus"]:
            assert e.get("mode") in (None, "cpu"), (nom, e)
    assert p["telechargement"] == sum({e["id"]: e["bytes"] for e in p["elements"] if e.get("id")}.values())
    assert p["assezDePlace"] and p["aInstaller"] >= 4
    # disque trop petit : signalé, rien n'est lancé
    assert not conseiller.proposer(config.load(), hw=hw, watch=[], voice_installed=False, tts_langs=[], embedder_installed=False,
                                   free=p["telechargement"])["assezDePlace"]


def test_conseiller_ignore_la_memoire_occupee_a_l_instant(home):
    hw = _hw(("RTX 5070 Ti", 12, 672))
    hw["gpus"][0]["freeVram"] = 300 * 1024 ** 2  # un autre programme occupe la carte au moment de la détection
    hw["ram"]["free"] = 2 * G
    p = conseiller.proposer(config.load(), hw=hw, watch=[], voice_installed=True, tts_langs=["fr", "en"], embedder_installed=True, free=500 * G)
    assert all(e["id"] for e in p["elements"] if e["slot"] in ("general", "code", "reasoning", "vision")), p["elements"]


def test_conseiller_garde_l_installe_et_les_raisons(home):
    st = config.load()
    st["hardware"] = MACHINES["12 Go"]
    first = conseiller.proposer(st, watch=[], voice_installed=True, tts_langs=["fr", "en"], embedder_installed=True, free=500 * G)
    pick = next(e for e in first["elements"] if e["slot"] == "general")
    voix = [e for e in first["elements"] if e["slot"] in ("voix", "documents")]
    assert all(e["installed"] and not e["action"] and e["bytes"] == 0 for e in voix)
    config.save(st)
    assert conseiller.raison(st) == "premier"
    conseiller.marquer_vu(st, watch_run=100.0)
    assert conseiller.raison(st, 100.0) is None and conseiller.raison(st, 200.0) == "veille"
    assert conseiller.detecter(st, detect=lambda: MACHINES["24 Go"]) is True
    assert conseiller.raison(st, 100.0) == "materiel" and conseiller.materiel(st) == MACHINES["24 Go"]
    assert pick["id"]


# ── Parcours réels : serveur lancé, faux serveur externe ──────────────────────
PROV = r'''
import sys
from seydam import config, providers
st = config.load()
st["providers"]["allowExternal"] = True
srv = providers.add(st, "Nuage", "https://api.exemple.invalid/v1", "external", sys.argv[2])
srv["url"] = sys.argv[1]
config.save(st)
print(providers.test(srv["id"]))
'''


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    echo = Echo()
    home = tmp_path_factory.mktemp("home")
    assert ".seydam-ai" not in str(home)
    notes = tmp_path_factory.mktemp("notes")
    model = home / "m.gguf"
    model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "-c", PROV, echo.url, KEY], cwd=ROOT, env=env, check=True, capture_output=True)
    log = open(home / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/status", timeout=2).json()["status"] == "ready":
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("serveur non prêt : " + (home / "serve.log").read_text(encoding="utf-8", errors="replace")[-2000:])
    yield {"base": base, "home": home, "echo": echo}
    proc.kill()
    echo.stop()


def chat(base, content, label=None, cid=None):
    ev = []
    body = {"content": content, "attachments": [], "conversationId": cid,
            "settings": {"temperature": 0, "maxTokens": 256, "autoModel": False, **({"label": label} if label else {})}}
    with httpx.stream("POST", f"{base}/api/chat", json=body, timeout=90) as r:
        if r.status_code != 200:
            r.read()
            return [{"type": "http", "status": r.status_code, "body": r.json()}]
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev.append(json.loads(line[6:]))
    return ev


def of(ev, t):
    return [e for e in ev if e["type"] == t]


def _use_external(base):
    s = httpx.get(f"{base}/api/status").json()
    ext = next(m["id"] for m in s["models"] if m.get("remote"))
    if s["model"]["id"] != ext:
        assert httpx.post(f"{base}/api/model", json={"id": ext}, timeout=30).json()["ok"]
    return ext


def test_discussion_confidentielle_jamais_vers_l_api_externe(stack):
    base, echo = stack["base"], stack["echo"]
    ext = _use_external(base)
    n0 = len(echo.seen)
    ev = chat(base, f"Analyse ce contrat pour {EMAIL}", label="confidentiel")
    assert len(echo.seen) == n0, "rien ne doit partir vers l'API externe"
    sw = [e for e in of(ev, "tool_end") if e["name"] == "switch_model"]
    assert sw and "gouvernance" in sw[-1]["summary"] and of(ev, "model")[-1]["id"] == "qwen3-8b" and not of(ev, "error"), ev
    cid = of(ev, "conversation")[0]["id"] if of(ev, "conversation") else None
    if cid:
        assert httpx.get(f"{base}/api/conversations/{cid}").json()["label"] == "confidentiel"
    # le refus est journalisé sans contenu ; la consommation locale est notée
    assert EMAIL not in (stack["home"] / "logs" / "audit.log").read_text(encoding="utf-8") if (stack["home"] / "logs" / "audit.log").exists() else True
    assert ext


def test_masquage_reel_et_reinjection_dans_la_reponse(stack):
    base, echo = stack["base"], stack["echo"]
    _use_external(base)  # « interne », l'étiquette par défaut, est masquée d'office
    n0 = len(echo.seen)
    ev = chat(base, f"Réponds à {EMAIL} au {TEL}, IBAN {IBAN}")
    recu = echo.seen[n0:]
    assert recu, ev
    dump = json.dumps(recu, ensure_ascii=False)
    assert EMAIL not in dump and IBAN not in dump and "[EMAIL_1]" in dump and "[IBAN_1]" in dump
    text = "".join(e["text"] for e in of(ev, "delta"))
    assert EMAIL in text and IBAN in text and "[EMAIL_1]" not in text, text   # ré-injecté, même coupé en morceaux de 4
    assert any(e.get("code") == "gouv.masked" for e in of(ev, "notice"))
    # journal des envois : masquage oui, aucune donnée personnelle ; consommation notée pour le pilotage
    j = httpx.get(f"{base}/api/gouvernance/journal", timeout=10).json()["rows"]
    assert j and j[0]["masque"] and j[0]["masques"].get("EMAIL") and j[0]["sorte"] == "externe"
    for f in (stack["home"] / "logs").glob("*"):
        if f.is_file():
            t = f.read_text(encoding="utf-8", errors="replace")
            assert EMAIL not in t and IBAN not in t and KEY not in t, f
    tb = httpx.get(f"{base}/api/pilotage?periode=jour", timeout=10).json()
    assert tb["total"]["requetes"] >= 1 and any(r["cle"] == "externe" for r in tb["sorte"])
    csv = httpx.get(f"{base}/api/gouvernance/journal?format=csv", timeout=10).text
    assert csv.startswith("date,") and EMAIL not in csv


def test_relais_v1_regle_et_masquage(stack):
    base, echo = stack["base"], stack["echo"]
    ext = _use_external(base)
    body = {"model": ext, "messages": [{"role": "user", "content": f"Contacte {EMAIL}"}]}
    n0 = len(echo.seen)
    r = httpx.post(f"{base}/v1/chat/completions", json=body, headers={"X-Seydam-Etiquette": "secret"}, timeout=30)
    assert r.status_code == 403 and r.json()["error"]["type"] == "governance" and len(echo.seen) == n0
    r = httpx.post(f"{base}/v1/chat/completions", json=body, timeout=30).json()
    assert EMAIL in r["choices"][0]["message"]["content"] and EMAIL not in json.dumps(echo.seen[-1])
    # en flux : les jetons coupés entre deux événements sont ré-injectés
    txt = ""
    with httpx.stream("POST", f"{base}/v1/chat/completions", json={**body, "stream": True}, timeout=30) as s:
        for line in s.iter_lines():
            if line.startswith("data: ") and line != "data: [DONE]":
                for ch in json.loads(line[6:]).get("choices") or []:
                    txt += (ch.get("delta") or {}).get("content") or ""
    assert EMAIL in txt and "[EMAIL" not in txt and EMAIL not in json.dumps(echo.seen[-1])


def test_tache_programmee_suit_la_regle(stack):
    base, echo = stack["base"], stack["echo"]
    ext = _use_external(base)
    t = httpx.post(f"{base}/api/schedule", json={"name": "Rapport", "prompt": f"Résume les mails de {EMAIL}", "label": "secret",
                                                 "model": ext, "schedule": {"type": "once", "at": time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() + 7200))}},
                   timeout=10)
    assert t.status_code == 200, t.text
    tid = t.json()["id"]
    assert t.json().get("label") == "secret" or scheduler_label(stack, tid) == "secret"
    n0 = len(echo.seen)
    r = httpx.post(f"{base}/api/schedule/{tid}/run", json={}, timeout=120)
    assert r.status_code == 200, r.text
    for _ in range(120):
        tasks = httpx.get(f"{base}/api/schedule", timeout=10).json()["tasks"]
        last = next(x for x in tasks if x["id"] == tid).get("lastRun") or {}
        if last.get("status"):
            break
        time.sleep(0.5)
    assert last.get("status"), "la tâche n'a pas tourné"
    assert len(echo.seen) == n0, "une tâche « secret » ne quitte pas la machine"
    if last.get("convId"):  # repli sur le modèle local, ou refus clair
        c = httpx.get(f"{base}/api/conversations/{last['convId']}", timeout=10).json()
        assert c.get("label") == "secret"


def scheduler_label(stack, tid):
    tasks = json.loads((stack["home"] / "schedule.json").read_text(encoding="utf-8")) if (stack["home"] / "schedule.json").exists() else []
    return next((t.get("label") for t in (tasks.get("tasks") if isinstance(tasks, dict) else tasks) if t["id"] == tid), None)


def test_quota_bloque_la_discussion(stack):
    base = stack["base"]
    r = httpx.put(f"{base}/api/pilotage/reglages", json={"quotas": {"defaut": {"jetonsJour": 1, "action": "bloquer"}}}, timeout=10)
    assert r.status_code == 200, r.text
    try:
        ev = chat(base, "Bonjour")
        assert ev[0]["type"] == "http" and ev[0]["status"] == 429 and ev[0]["body"]["code"] == "quota.tokens"
        r = httpx.post(f"{base}/v1/chat/completions", json={"model": "x", "messages": [{"role": "user", "content": "x"}]}, timeout=10)
        assert r.status_code == 429
    finally:
        httpx.put(f"{base}/api/pilotage/reglages", json={"quotas": {"defaut": None}}, timeout=10)


def test_conseiller_et_tableau_par_l_api(stack):
    base = stack["base"]
    c = httpx.get(f"{base}/api/conseiller", timeout=60).json()
    assert c["elements"] and c["raison"] == "premier" and "carte" in c
    assert httpx.post(f"{base}/api/conseiller/vu", json={}, timeout=10).json()["ok"]
    assert httpx.get(f"{base}/api/conseiller", timeout=60).json()["raison"] is None
    g = httpx.get(f"{base}/api/gouvernance", timeout=10).json()
    assert g["labels"] == ["public", "interne", "confidentiel", "secret"] and g["retentionActive"] is False
    m = httpx.get(f"{base}/api/gouvernance/moi", timeout=10).json()
    assert m["defaut"] == "interne" and m["regles"]["secret"] == "local"
    bad = httpx.put(f"{base}/api/gouvernance", json={"regles": {"secret": {"sortie": "externe"}}}, timeout=10)
    assert bad.status_code == 400 and bad.json()["code"] == "gouv.incoherent"
