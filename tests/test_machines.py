"""Machines reliées : prêter son moteur à un autre Seydam, en deux vrais serveurs HTTPS (faux moteur)."""
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_providers import chat  # noqa: E402
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402

from seydam import config, machines, providers, taches  # noqa: E402

SIMPLE = "from seydam.server import serve; serve(port={port}, open_browser=False)"
PRETEUR = """
import re, uvicorn
from seydam import auth_web, machines
cert, key = auth_web.ensure_cert()
machines._mon_certificat = lambda: open(cert, encoding='ascii').read()
o = uvicorn.Config.__init__
def init(self, *a, **k):
    k.update(ssl_certfile=cert, ssl_keyfile=key); o(self, *a, **k)
uvicorn.Config.__init__ = init
""" + SIMPLE


def demarrer(home: Path, script: str, https: bool, parallel: int = 1):
    home.mkdir()
    port, eport = free_port(), free_port()
    model = home / "m.gguf"; model.write_bytes(b"GGUF")
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(home / "notes")], cwd=ROOT, env=env, check=True)
    f = home / "state.json"
    if f.exists():
        st = json.loads(f.read_text("utf-8")); st["parallel"] = parallel; f.write_text(json.dumps(st), "utf-8")
    p = subprocess.Popen([sys.executable, "-c", script.format(port=port)], cwd=ROOT, env=env, stdout=open(home / "log.txt", "w"), stderr=subprocess.STDOUT)
    return p, f"{'https' if https else 'http'}://127.0.0.1:{port}", port


def attendre(base):
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/status", timeout=2, verify=False).json()["status"] == "ready":
                return
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.3)
    pytest.fail("serveur non prêt")


@pytest.fixture(scope="module")
def deux(tmp_path_factory):
    t = tmp_path_factory.mktemp("machines")
    a, ba, _ = demarrer(t / "a", SIMPLE, False)
    b, bb, pb = demarrer(t / "b", PRETEUR, True)
    try:
        attendre(ba); attendre(bb)
        yield {"a": ba, "b": bb, "port": pb, "pb": b, "home_a": t / "a", "home_b": t / "b"}
    finally:
        a.kill(); b.kill()


def _b(d, methode, chemin, **k):
    return httpx.request(methode, d["b"] + chemin, verify=False, timeout=30, **k)


def _relie(d):
    v = httpx.get(d["a"] + "/api/machines").json()["liens"]
    if v:
        return v[0]
    _b(d, "PUT", "/api/machines", json={"preter": True, "nom": "PC du bureau"})
    code = _b(d, "POST", "/api/machines/code").json()["code"]
    r = httpx.post(d["a"] + "/api/machines/lier", json={"adresse": f"127.0.0.1:{d['port']}", "code": code}, timeout=60)
    assert r.status_code == 200, r.text
    for _ in range(60):       # la mesure de vitesse qui suit la liaison prend la seule place un instant
        time.sleep(0.3)
        s = json.loads((d["home_a"] / "state.json").read_text("utf-8"))["providers"]["servers"][0]
        if s.get("measured") and httpx.post(d["a"] + "/api/machines/verifier", timeout=30).json()["liens"][0]["libre"]:
            break
    return httpx.get(d["a"] + "/api/machines").json()["liens"][0]


def test_pas_de_code_sans_accord(deux):
    r = _b(deux, "POST", "/api/machines/code")
    assert r.status_code == 400 and "prêt" in r.text
    assert _b(deux, "GET", "/pret/etat").status_code == 401


def test_code_faux_puis_epuise(deux):
    _b(deux, "PUT", "/api/machines", json={"preter": True, "nom": "PC du bureau"})
    bon = _b(deux, "POST", "/api/machines/code").json()["code"]
    for _ in range(machines.ESSAIS):
        r = httpx.post(deux["a"] + "/api/machines/lier", json={"adresse": f"127.0.0.1:{deux['port']}", "code": "AAAA-AAAA"}, timeout=30)
        assert r.status_code == 400 and "Code refusé" in r.text
    r = httpx.post(deux["a"] + "/api/machines/lier", json={"adresse": f"127.0.0.1:{deux['port']}", "code": bon}, timeout=30)
    assert r.status_code == 400 and "Code refusé" in r.text      # le bon code ne vaut plus rien après cinq essais


def test_relier_et_repondre_avec_l_autre(deux):
    lien = _relie(deux)
    assert lien["nom"] == "PC du bureau" and lien["joignable"] and lien["libre"] == 1 and lien["modele"]
    assert len(_b(deux, "GET", "/api/machines").json()["clients"]) == 1
    assert "BEGIN CERT" not in httpx.get(deux["a"] + "/api/providers").text and "sm-" not in httpx.get(deux["a"] + "/api/machines").text
    mid = providers.rid(lien["id"], lien["modele"])
    r = httpx.post(deux["a"] + "/v1/chat/completions", json={"model": mid, "messages": [{"role": "user", "content": "bonjour"}]}, timeout=60)
    assert r.status_code == 200 and r.json()["choices"]
    assert _b(deux, "GET", "/api/machines").json()["clients"][0]["demandes"] >= 1


def test_le_jeton_n_ouvre_rien_d_autre(deux):
    _relie(deux)
    tok = next(m[0] for p in deux["home_a"].rglob("*.json") if (m := re.search(r"\bsm-[\w-]{20,}", p.read_text("utf-8", "replace"))))
    h = {"Authorization": f"Bearer {tok}"}
    assert _b(deux, "GET", "/pret/etat", headers=h).status_code == 200
    from seydam import auth
    assert auth.api_key_user(tok) is None                         # jamais un compte
    assert tok not in (deux["home_b"] / "machines.json").read_text("utf-8")      # le prêteur n'en garde que l'empreinte


def test_occupee_ici_la_demande_part_la_bas(deux):
    _relie(deux)
    httpx.post(deux["a"] + "/api/machines/verifier", timeout=30)
    with concurrent.futures.ThreadPoolExecutor(2) as x:
        un = x.submit(chat, deux["a"], "Donne une réponse longue")
        time.sleep(1.2)
        ev = chat(deux["a"], "bonjour")
        assert not un.done()
        un.result()
    s = next(e for e in ev if e["type"] == "tool_end" and e["name"] == "switch_model")
    assert "PC du bureau" in s["summary"] and "occupée" in s["summary"]
    assert any(e["type"] == "done" for e in ev) and not any(e["type"] == "error" for e in ev)


def test_un_autre_certificat_est_refuse(deux, tmp_path, monkeypatch):
    lien = _relie(deux)
    monkeypatch.setattr(config.P, "home", tmp_path)
    from seydam import auth_web
    faux = Path(auth_web.ensure_cert()[0]).read_text("ascii")
    with pytest.raises(httpx.ConnectError):
        machines._appel("GET", "127.0.0.1", deux["port"], "/pret/etat", faux, "x")
    vrai = Path(deux["home_b"] / "tls" / "cert.pem").read_text("ascii")
    assert machines._appel("GET", "127.0.0.1", deux["port"], "/pret/etat", vrai, "x").status_code == 401 and lien


def test_zz_machine_eteinte_en_pleine_reponse(deux):
    """Elle répondait ; on la débranche : la réponse est reprise ici, sans erreur."""
    lien = _relie(deux)
    mid = providers.rid(lien["id"], lien["modele"])
    assert httpx.post(deux["a"] + "/api/model", json={"id": mid}, timeout=60).json()["ok"]
    ev, body = [], {"content": "Donne une réponse longue", "attachments": [], "settings": {"temperature": 0, "autoModel": False}}
    with httpx.stream("POST", deux["a"] + "/api/chat", json=body, timeout=120) as r:
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev.append(json.loads(line[6:]))
                if sum(e["type"] == "delta" for e in ev) == 5 and deux["pb"].poll() is None:
                    deux["pb"].kill()
    assert deux["pb"].poll() is not None, [e["type"] for e in ev]
    assert any(e["type"] == "replace" and e["text"] == "" for e in ev), [e for e in ev if e["type"] in ("error", "tool_end", "model", "done")]
    assert any(e["type"] == "done" for e in ev) and not any(e["type"] == "error" for e in ev)


# ── Sans serveur ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("t,r", [("192.168.1.20", ("192.168.1.20", 8090)), ("https://pc-bureau.local:9000/x", ("pc-bureau.local", 9000)), ("pc:8091", ("pc", 8091))])
def test_adresse(t, r):
    assert machines.lire_adresse(t) == r


@pytest.mark.parametrize("t", ["", "http://", "a b", "u@pc", "pc:99999999"])
def test_adresse_illisible(t):
    with pytest.raises(machines.MachineError):
        machines.lire_adresse(t)


def test_adresse_d_internet_refusee():
    with pytest.raises(machines.MachineError, match="Internet"):
        machines._privee("8.8.8.8")


def test_preuve_liee_au_certificat():
    """Quelqu'un placé entre les deux montre un autre certificat : sa preuve recopiée ne vaut rien."""
    k = machines._cle("ABCD-2345", "0" * 32)
    assert k == machines._cle("abcd2345", "0" * 32) and k != machines._cle("ABCD-2346", "0" * 32)
    assert machines._preuve(k, "emprunteur", "0" * 32, "vrai") != machines._preuve(k, "emprunteur", "0" * 32, "faux")
    assert machines._preuve(k, "emprunteur", "0" * 32, "vrai") != machines._preuve(k, "preteur", "0" * 32, "vrai")


def test_la_personne_devant_la_machine_passe_avant():
    m = taches.Moteur(lambda: 2)
    assert m.preter(1) and not m.preter(1) and m.used == 1
    m.rendre(); m.file.append(object())
    assert not m.preter(1)


def test_repartir(monkeypatch):
    st = {"models": [{"id": "ici", "name": "ici", "roles": ["general"], "meta": {"quality": 70}}], "plans": {}, "providers": {"allowExternal": False, "servers": [
        {"id": n, "name": n, "kind": "server", "url": "https://192.168.1.2:1/pret/v1", "enabled": True, "autoPick": auto, "machine": {"cert": "x"}, "measured": {"m": {"tps": v}},
         "models": [{"id": "m", "roles": ["general"], "enabled": True, "quality": ql, "vision": vis}]} for n, v, ql, vis, auto in
        (("lente", 10, 70, True, True), ("vive", 50, 70, False, True), ("faible", 99, 30, True, True), ("manuelle", 99, 90, True, False))]}}
    mot = taches.Moteur(lambda: 1); monkeypatch.setattr(taches.TACHES, "moteur", mot)
    neuf = lambda: monkeypatch.setattr(machines, "ETAT", {n: {"libre": 1, "t": time.time()} for n in ("lente", "vive", "faible", "manuelle")})  # noqa: E731
    P = {"@lente/m", "@vive/m", "@faible/m", "@manuelle/m", "ici"}
    neuf()
    assert machines.repartir(st, "ici", "ici", P, None) is None                    # moteur libre : on reste ici
    mot.used = 1
    assert machines.repartir(st, "ici", "ici", P, None) == "@vive/m"               # la plus rapide, assez capable et permise
    assert machines.repartir(st, "ici", "ici", P, None) == "@lente/m"              # la première place est déjà promise
    assert machines.repartir(st, "ici", "ici", P, None) is None                    # ni la trop faible, ni celle réservée au choix manuel
    neuf()
    assert machines.repartir(st, "ici", "ici", P, None, image=True) == "@lente/m"  # une image demande un modèle qui voit
    neuf()
    assert machines.repartir(st, "ici", "ici", P, "secret") is None                # la gouvernance décide toujours
    machines.ETAT["vive"]["libre"] = 0
    assert machines.repartir(st, "@vive/m", "ici", P, None) == "@lente/m"


def test_equipe_repartie_sur_l_autre_machine(monkeypatch, tmp_path):
    """Moteur local à une place : le deuxième agent travaille là-bas ; s'il y perd la machine, il finit ici, sans attendre."""
    import asyncio

    from seydam import agent, equipe, server, workspace
    vus = []

    async def faux(conv, state, rt, reg):
        vus.append((conv["title"], rt["id"]))
        await asyncio.sleep(0.05)
        if rt["id"] == "@la-bas/m":
            yield {"type": "error", "error": "injoignable", "unreachable": True}
            return
        yield {"type": "delta", "text": "fini"}
    monkeypatch.setattr(agent, "run", faux)
    monkeypatch.setattr(taches.TACHES, "moteur", taches.Moteur(lambda: 1))
    taches.TACHES.moteur.used = 1       # la place de l'agent principal
    monkeypatch.setattr(machines, "libres", lambda *a, **k: [{"id": "@la-bas/m", "libre": 1, "tps": 9}])
    monkeypatch.setattr(server.RT, "ctx_for", lambda mid: {"id": mid, "remote": "la-bas", "upstream": "m"})
    monkeypatch.setattr(server, "allowed_models", lambda st, me=None: [])
    root = tmp_path / "d"; root.mkdir()
    args = {"agents": [{"titre": "A", "mission": "a"}, {"titre": "B", "mission": "b"}]}
    monkeypatch.setattr(equipe, "lire_parties", lambda a: [{"titre": "A", "consigne": "a", "fichiers": []}, {"titre": "B", "consigne": "b", "fichiers": []}])
    monkeypatch.setattr(equipe, "_message", lambda p, c: p["titre"])

    async def tout():
        return [e async for e in equipe.lancer(args, workspace.Workspace(str(root), "c"), {}, {"models": []}, {"id": "ici", "port": 1}, {}, "all", {})]
    t0 = time.time()
    ev = asyncio.run(tout())
    assert sorted(m for _t, m in vus) == ["@la-bas/m", "ici", "ici"] and time.time() - t0 < 5
    assert [f["etat"] for f in ev[-1][1]["equipe"]] == ["fini", "fini"] if isinstance(ev[-1], tuple) else ev


def test_machine_debranchee_reperee_pendant_la_reponse(tmp_path, monkeypatch):
    """Débranchée, une machine ne ferme pas la connexion : le système doit la sonder. Les autres serveurs gardent les réglages de httpx."""
    import asyncio
    import socket

    from seydam import auth_web
    monkeypatch.setattr(config.P, "home", tmp_path)
    pem = Path(auth_web.ensure_cert()[0]).read_text("ascii")
    assert providers.reseau({"port": 1}) == {"verify": True}
    k = providers.reseau({"url": "https://192.168.1.2:1/pret/v1", "machine": {"cert": pem}})

    async def essai():
        vu = []

        async def servir(r, w):
            await r.readuntil(b"\r\n\r\n")
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n"); await w.drain(); w.close()
        s = await asyncio.start_server(servir, "127.0.0.1", 0)
        async with s, httpx.AsyncClient(**k) as c:
            async with c.stream("GET", f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}/") as r:
                vu.append(r.extensions["network_stream"].get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE))
        return vu
    assert asyncio.run(essai())[0]
