"""Synchronisation en direct entre appareils et « Continuer sur un autre appareil »."""
import asyncio
import json
import threading
import time

import httpx
import pytest
from test_taches import LONG, _open, _wait_done, srv  # noqa: F401
from test_telephone import PW, _jeton, _pc, _tel, home  # noqa: F401

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Mobile/15E148 Safari/604.1"


@pytest.fixture()
def app(home, monkeypatch):  # noqa: F811
    from fastapi import FastAPI

    from seydam import auth, auth_web, direct
    from seydam.config import P
    monkeypatch.setattr(P, "conversations", home / "seydam" / "conversations")
    auth.create_user("alice", PW, "proprietaire")
    a = FastAPI(); auth_web.install(a); a.include_router(direct.router)
    direct._CANAUX.clear(); direct._ENVOIS.clear()
    return a


def _uid(nom="alice"):
    from seydam import auth
    return next(u["id"] for u in auth.load()["users"].values() if u["name"] == nom)


def _deux(app):
    """L'ordinateur et un téléphone relié par QR code, avec leurs clés de session."""
    from seydam import auth
    pc, tel = _pc(app), _tel(app)
    tel.headers["user-agent"] = IPHONE
    assert tel.post("/api/auth/telephone/connexion", json={"jeton": _jeton(pc)}).status_code == 200
    ss = auth.list_sessions(_uid())
    return pc, tel, next(s["key"] for s in ss if "iPhone" not in s["ua"]), next(s["key"] for s in ss if "iPhone" in s["ua"])


async def _lire(gen, delai=2.0):
    """Prochain signal (les battements sont ignorés), ou None si le flux est fini."""
    while True:
        try:
            x = await asyncio.wait_for(anext(gen), delai)
        except StopAsyncIteration:
            return None
        if x.startswith("data: "):
            return json.loads(x[6:])


def test_signaux_filtres_par_les_droits(app):
    from seydam import auth, direct, store
    pc, _, kpc, _ = _deux(app)
    bob = auth.create_user("bob", PW, "membre")
    auth.create_session(bob["id"], "10.0.0.9", "Firefox", "mot de passe")
    kb = auth.list_sessions(bob["id"])[0]["key"]

    async def essai():
        a = direct.flux(direct.Canal(_uid(), kpc, "127.0.0.1"))
        b = direct.flux(direct.Canal(bob["id"], kb, "10.0.0.9"))
        assert (await _lire(a)) == {"type": "pret"} and (await _lire(b)) == {"type": "pret"}
        c = store.new("Secret d'Alice", owner=_uid())
        c["title"] = "Autre titre"; store.save(c)            # deux enregistrements rapprochés : un seul signal
        ev = await _lire(a)
        assert ev == {"type": "conv", "id": c["id"]}           # ni titre, ni propriétaire
        with pytest.raises(asyncio.TimeoutError):
            await _lire(b, 0.8)
        await b.aclose()
        b = direct.flux(direct.Canal(bob["id"], kb, "10.0.0.9")); await _lire(b)
        c["shares"] = {bob["id"]: "read"}; store.save(c)
        assert (await _lire(b))["id"] == c["id"]               # partagée : prévenu
        await _lire(a)
        store.save(c, annoncer=False)                          # enregistrement intermédiaire d'une réponse
        with pytest.raises(asyncio.TimeoutError):
            await _lire(a, 0.8)
        await a.aclose()
        a = direct.flux(direct.Canal(_uid(), kpc, "127.0.0.1")); await _lire(a)
        await asyncio.to_thread(store.delete, c["id"])         # depuis un autre fil
        assert (await _lire(a)) == {"type": "suppr", "id": c["id"]}
        await a.aclose(); await b.aclose()
        assert direct._CANAUX == []
    asyncio.run(essai())


def test_flux_ferme_avec_la_session(app):
    from seydam import auth, direct, store
    _, _, _, ktel = _deux(app)

    async def essai():
        g = direct.flux(direct.Canal(_uid(), ktel, "192.168.1.40"))
        await _lire(g)
        auth.revoke_session(ktel)
        store.new("Après la fermeture", owner=_uid())
        assert await _lire(g) is None
    asyncio.run(essai())


def test_arret_du_serveur_ferme_les_flux(app):
    from seydam import direct
    _, _, kpc, _ = _deux(app)

    async def essai():
        g = direct.flux(direct.Canal(_uid(), kpc, None)); await _lire(g)
        direct.fermer_tout()
        assert await _lire(g) is None and direct._CANAUX == []
    asyncio.run(essai())


def test_pages_en_trop_fermees(app, monkeypatch):
    from seydam import direct
    _, _, kpc, _ = _deux(app)
    monkeypatch.setattr(direct, "MAX_CANAUX", 2)

    async def essai():
        gs = []
        for _ in range(3):
            gs.append(direct.flux(direct.Canal(_uid(), kpc, None))); await _lire(gs[-1])
        assert await _lire(gs[0]) is None and len(direct._CANAUX) == 2
        for g in gs:
            await g.aclose()
    asyncio.run(essai())


def test_acces_refuse_sans_session(app):
    from seydam import auth
    cle = auth.create_api_key(_uid(), "script")
    from fastapi.testclient import TestClient
    c = TestClient(app, base_url="https://192.168.1.20", client=("192.168.1.50", 3))
    assert c.get("/api/direct").status_code == 401
    h = {"authorization": f"Bearer {cle}"}
    r = c.get("/api/direct", headers=h)
    assert r.status_code == 403 and r.json()["code"] == "direct.need_session"
    assert c.get("/api/appareils", headers=h).json() == {"appareils": []}
    assert c.post("/api/appareils/abc/ouvrir", headers=h, json={"brouillon": "x"}).status_code == 404


def test_continuer_sur_le_telephone(app):
    from seydam import auth, direct, store
    pc, tel, kpc, ktel = _deux(app)
    conv = store.new("Recette", owner=_uid())
    a = pc.get("/api/appareils").json()["appareils"]
    assert [(x["nom"], x["genre"], x["ouvert"]) for x in a] == [("iPhone · Safari", "tel", False)]
    url = f"/api/appareils/{a[0]['id']}/ouvrir"
    assert pc.post(url, json={}).json()["code"] == "direct.nothing"
    assert pc.post(url, json={"brouillon": "x" * 20001}).json()["code"] == "direct.draft_too_long"
    assert pc.post(url, json={"conversationId": "0" * 16}).status_code == 404
    assert pc.post(url, json={"conversationId": conv["id"], "brouillon": "et pour 6 ?"}).json() == {"ok": True, "ouvert": False}

    async def essai():   # le téléphone revient : il reçoit l'envoi, une seule fois ; l'ordinateur ne reçoit rien
        p = direct.flux(direct.Canal(_uid(), kpc, "127.0.0.1")); await _lire(p)
        t = direct.flux(direct.Canal(_uid(), ktel, "192.168.1.40")); await _lire(t)
        ev = await _lire(t)
        assert ev["type"] == "ouvrir" and ev["id"] == conv["id"] and ev["titre"] == "Recette" and ev["brouillon"] == "et pour 6 ?" and "t" not in ev
        for g in (p, t):
            with pytest.raises(asyncio.TimeoutError):
                await _lire(g, 0.6)
    asyncio.run(essai())
    direct._CANAUX.clear()
    # oublié après une heure, et jamais vers un autre compte
    assert pc.post(url, json={"brouillon": "plus tard"}).status_code == 200
    direct._ENVOIS[ktel]["t"] -= 3601
    assert direct._prendre_envoi(ktel) is None
    auth.create_user("bob", PW, "membre")
    from fastapi.testclient import TestClient
    bob = TestClient(app, base_url="https://192.168.1.20", client=("192.168.1.60", 4))
    assert bob.post("/api/auth/login", json={"name": "bob", "password": PW}).status_code == 200
    assert bob.get("/api/appareils").json() == {"appareils": []}
    assert bob.post(url, json={"brouillon": "coucou"}).json()["code"] == "direct.gone" and not direct._ENVOIS


def test_nom_appareil():
    from seydam.direct import nom_appareil
    assert nom_appareil(IPHONE) == ("iPhone · Safari", "tel")
    assert nom_appareil("Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36") == ("Android · Chrome", "tel")
    assert nom_appareil("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36 Edg/140.0") == ("Windows · Edge", "pc")
    assert nom_appareil("") == ("", "pc")


# ── Serveur réel ──────────────────────────────────────────────────────────────
def test_reponse_lancee_ailleurs_signalee_et_titre_choisi_garde(srv):  # noqa: F811
    recus, pret, fin = [], threading.Event(), threading.Event()

    def ecouter():
        with httpx.stream("GET", f"{srv['base']}/api/direct", timeout=60) as r:
            for ligne in r.iter_lines():
                if ligne.startswith("data: "):
                    recus.append(json.loads(ligne[6:])); pret.set()
                if fin.is_set():
                    return
    f = threading.Thread(target=ecouter, daemon=True); f.start()
    assert pret.wait(10)
    _, cid, tid = _open(srv["base"], LONG)
    assert httpx.patch(f"{srv['base']}/api/conversations/{cid}", json={"title": "Mon titre"}).status_code == 200   # renommée pendant la première réponse
    _wait_done(srv["base"], tid)
    for _ in range(50):
        if [e["type"] for e in recus if e.get("id") == cid].count("tache") >= 2:
            break
        time.sleep(0.1)
    fin.set()
    types = [e["type"] for e in recus if e.get("id") == cid]
    assert types.count("tache") >= 2 and "conv" in types   # début, fin, enregistrement final
    assert len(types) < 12                                 # pas un signal par enregistrement intermédiaire
    assert httpx.get(f"{srv['base']}/api/conversations/{cid}").json()["title"] == "Mon titre"
