"""Réponses en arrière-plan (seydam/taches.py) : une réponse survit à la déconnexion du navigateur, on s'y rattache,
seul un arrêt explicite l'annule, file d'attente du moteur local, droits d'accès, redémarrage du serveur pendant une
réponse, emplacements parallèles décidés par l'optimiseur."""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401 - fixtures des comptes
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402

LONG = "Fais une réponse longue"
FULL = " ".join(f"mot{i}" for i in range(40)) + " FIN."


# ── File d'attente et tâches (sans serveur) ───────────────────────────────────
def test_queue_respects_capacity_order_and_exclusive():
    from seydam import taches

    async def main():
        mot = taches.Moteur(lambda: 2)
        a, b, c, d = (taches.Tache(f"c{i}", "u") for i in range(4))
        await mot.prendre(a); await mot.prendre(b)  # deux emplacements : les deux passent
        assert mot.used == 2 and a.status == b.status == "running"
        tc = asyncio.create_task(mot.prendre(c))
        await asyncio.sleep(0.05)
        assert c.status == "waiting" and c.position == 1 and {"type": "queued", "position": 1} in c.events
        td = asyncio.create_task(mot.prendre(d, exclusive=True))  # changement de modèle : attend que tout soit libre
        await asyncio.sleep(0.05)
        assert d.position == 2
        mot.rendre()
        await asyncio.wait_for(tc, 2)  # c passe avant d (ordre d'arrivée)
        assert c.status == "running" and c.events[-1]["type"] == "started" and not td.done() and d.position == 1
        mot.rendre(); await asyncio.sleep(0.25)
        assert not td.done()  # encore un emplacement occupé (c)
        mot.rendre()
        await asyncio.wait_for(td, 2)
        assert mot.excl and mot.used == 0
        mot.degrader()
        assert not mot.excl and mot.used == 1
        # arrêt pendant l'attente : la place dans la file est libérée
        e = taches.Tache("c9", "u")
        te = asyncio.create_task(mot.prendre(e, exclusive=True))
        await asyncio.sleep(0.05)
        assert mot.file == [e]
        te.cancel()
        with pytest.raises(asyncio.CancelledError):
            await te
        assert mot.file == [] and e.position == 0
    asyncio.run(main())


def test_task_buffer_follow_stop_and_limits():
    from seydam import taches

    async def main():
        T = taches.Taches()
        gate = asyncio.Event()

        async def slow(t):
            yield {"type": "delta", "text": "a"}
            await gate.wait()
            yield {"type": "delta", "text": "b"}

        t = T.lancer("conv1", "u1", "chat", "x", slow)
        with pytest.raises(taches.Refus) as e:  # une seule réponse à la fois par conversation
            T.lancer("conv1", "u1", "chat", "x", slow)
        assert e.value.code == 409
        others = [T.lancer(f"conv{i}", "u1", "chat", "x", slow) for i in (2, 3)]
        with pytest.raises(taches.Refus) as e:  # limite par compte
            T.lancer("conv4", "u1", "chat", "x", slow)
        assert e.value.code == 429
        T.lancer("conv5", "u2", "chat", "x", slow)  # un autre compte n'est pas concerné
        await asyncio.sleep(0.05)
        seen = []

        async def reader(start):
            return [ev async for _i, ev in t.follow(start)]
        r0, r1 = asyncio.create_task(reader(0)), asyncio.create_task(reader(1))
        await asyncio.sleep(0.05)
        gate.set()
        seen = await asyncio.wait_for(r0, 2)
        assert [x["type"] for x in seen] == ["delta", "delta", "end"] and t.status == "done"
        assert [x["type"] for x in await r1] == ["delta", "end"]  # rattachement depuis un index
        # arrêt explicite d'une tâche qui attend
        gate2 = asyncio.Event()

        async def blocked(t):
            yield {"type": "delta", "text": "début"}
            await gate2.wait()
            yield {"type": "delta", "text": "jamais"}
        s = T.lancer("conv6", "u3", "chat", "x", blocked)
        await asyncio.sleep(0.05)
        assert T.of_conv("conv6") is s and T.arreter(s)
        await asyncio.sleep(0.05)
        assert s.status == "stopped" and s.events[-1] == {"type": "end", "status": "stopped"} and not T.of_conv("conv6")
        assert not T.arreter(s)  # déjà finie
        for o in others:
            await asyncio.wait_for(o.task, 2)
    asyncio.run(main())


def test_parallel_slots_from_free_vram_and_context():
    from seydam.catalog import by_id
    from seydam.optimizer import parallel_slots
    G = 1024 ** 3
    m = {**by_id("qwen3-8b"), "fileBytes": 5 * G}
    plan = {"mode": "gpu", "ctx": 16384, "kvType": "q8_0", "ubatch": 512, "fileBytes": 5 * G}
    big = {"vram": 24 * G, "freeVram": 23 * G}
    assert parallel_slots(m, plan, big) > 1  # grande carte : plusieurs réponses en parallèle
    assert parallel_slots(m, plan, big) <= 4
    assert parallel_slots(m, plan, big, free=7 * G) == 1  # mémoire libre mesurée faible : une seule
    assert parallel_slots(m, plan, {"vram": 6 * G, "freeVram": 6 * G}) == 1  # petite carte : une seule
    assert parallel_slots(m, {**plan, "ctx": 4096}, big) == 1  # contexte trop court pour être partagé
    assert parallel_slots(m, {**plan, "mode": "hybrid"}, big) == 1  # couches sur le processeur : une seule
    assert parallel_slots(m, plan, None) == 1


def test_engine_args_keep_full_context_per_slot():
    from seydam.engine import server_args
    plan = {"ctx": 8192, "ngl": 999, "threads": 8, "batch": 2048, "ubatch": 512, "model": {"id": "m"}, "parallel": 3}
    a = server_args({"flags": []}, plan, "m.gguf", 1234)
    assert a[a.index("--parallel") + 1] == "3" and a[a.index("--ctx-size") + 1] == str(8192 * 3)
    a = server_args({"flags": []}, {**plan, "parallel": None}, "m.gguf", 1234)
    assert a[a.index("--parallel") + 1] == "1" and a[a.index("--ctx-size") + 1] == "8192"


# ── Droits : une tâche n'est visible et arrêtable que par qui a accès à la conversation ──
def test_task_visible_and_stoppable_only_with_conversation_access(app):
    from seydam import auth, store, taches
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    ca, cb = client(app), client(app, "10.1.2.4")
    login(ca, "alice", PW); login(cb, "bob", PW2)
    conv = store.new("Projet d'Alice", owner=a["id"])

    class FakeTask:
        cancelled = False

        def cancel(self):
            self.cancelled = True

    t = taches.Tache(conv["id"], a["id"], "chat", "Projet d'Alice")
    t.events = [{"type": "conversation", "id": conv["id"]}, {"type": "delta", "text": "secret"}]
    t.status = "done"
    taches.TACHES.all[t.id] = t
    try:
        assert [x["id"] for x in ca.get("/api/tasks").json()] == [t.id]
        assert cb.get("/api/tasks").json() == []
        assert cb.get(f"/api/tasks/{t.id}/events").status_code == 404
        assert cb.post(f"/api/tasks/{t.id}/stop").status_code == 404
        r = ca.get(f"/api/tasks/{t.id}/events", params={"from": 1})
        assert r.status_code == 200 and "secret" in r.text and '"conversation"' not in r.text
        ca.post("/api/auth/share", json={"kind": "conversation", "id": conv["id"], "user": b["id"], "level": "read"})
        assert [x["id"] for x in cb.get("/api/tasks").json()] == [t.id]  # partagée en lecture : visible
        assert "secret" in cb.get(f"/api/tasks/{t.id}/events").text
        assert cb.post(f"/api/tasks/{t.id}/stop").status_code == 403  # mais pas arrêtable
        t.status, t.task = "running", FakeTask()
        assert ca.get(f"/api/conversations/{conv['id']}").json()["liveTask"]["id"] == t.id
        assert ca.post(f"/api/tasks/{t.id}/stop").json()["ok"] and t.task.cancelled
    finally:
        taches.TACHES.all.pop(t.id, None)


# ── Serveur réel (sous-processus) avec un faux moteur ─────────────────────────
def _start(home, port):
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    log = open(home / f"serve-{port}.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/status", timeout=2).json()["status"] == "ready":
                return proc, base
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    proc.kill()
    pytest.fail("serveur non prêt : " + (home / f"serve-{port}.log").read_text(encoding="utf-8", errors="replace")[-2000:])


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    home = tmp_path_factory.mktemp("home-taches")
    notes = tmp_path_factory.mktemp("notes-taches")
    model = home / "m.gguf"
    model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    setup = SETUP.replace("config.save(st)", 'st["parallel"] = 1\nst["autoModel"] = False\nconfig.save(st)')  # un seul emplacement
    subprocess.run([sys.executable, "-c", setup, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    proc, base = _start(home, port)
    s = {"base": base, "proc": proc, "home": home, "eport": eport}
    yield s
    if s["proc"].poll() is None:
        s["proc"].kill()


def _open(base, content, conv=None, settings=None):
    """Lance une réponse et lit le flux jusqu'au premier mot : renvoie (événements lus, id de conversation, id de tâche)."""
    body = {"conversationId": conv, "content": content, "settings": settings or {}}
    evs = []
    with httpx.stream("POST", f"{base}/api/chat", json=body, timeout=60) as r:
        assert r.status_code == 200, r.read()
        tid = r.headers["X-Task-Id"]
        for line in r.iter_lines():
            if line.startswith("data: "):
                evs.append(json.loads(line[6:]))
                if evs[-1]["type"] in ("delta", "queued"):
                    break  # l'onglet se ferme
    cid = next(e["id"] for e in evs if e["type"] == "conversation")
    return evs, cid, tid


def _task(base, tid):
    return next((t for t in httpx.get(f"{base}/api/tasks").json() if t["id"] == tid), None)


def _wait_done(base, tid, timeout=30):
    for _ in range(int(timeout * 10)):
        t = _task(base, tid)
        if t and t["status"] not in ("running", "waiting"):
            return t
        time.sleep(0.1)
    pytest.fail(f"tâche {tid} toujours en cours")


def test_answer_survives_disconnect_and_can_be_reattached(srv):
    b = srv["base"]
    evs, cid, tid = _open(b, LONG)
    assert {"type": "task", "id": tid} in evs
    time.sleep(0.5)
    conv = httpx.get(f"{b}/api/conversations/{cid}").json()
    assert conv["liveTask"]["id"] == tid and conv["liveTask"]["status"] == "running"
    part = conv["messages"][-1]
    assert part["role"] == "assistant" and part["partial"] == tid and part["content"].startswith("mot0")  # enregistrée au fil de l'eau
    # rattachement : tout le flux depuis le début, puis la suite en direct jusqu'à la fin
    with httpx.stream("GET", f"{b}/api/tasks/{tid}/events", params={"from": 0}, timeout=60) as r:
        again = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
    assert again[0]["type"] == "conversation" and again[-1] == {"type": "end", "status": "done"}
    assert "".join(e["text"] for e in again if e["type"] == "delta").strip() == FULL
    conv = httpx.get(f"{b}/api/conversations/{cid}").json()
    last = conv["messages"][-1]
    assert last["content"].strip() == FULL and "partial" not in last and not conv["liveTask"]
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    # reprise depuis un index : seulement la suite
    with httpx.stream("GET", f"{b}/api/tasks/{tid}/events", params={"from": len(again) - 1}, timeout=10) as r:
        assert [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")] == [{"type": "end", "status": "done"}]


def test_explicit_stop_is_the_only_way_to_cancel(srv):
    b = srv["base"]
    _evs, cid, tid = _open(b, LONG)
    time.sleep(0.6)
    assert _task(b, tid)["status"] == "running"  # la déconnexion n'a rien arrêté
    assert httpx.post(f"{b}/api/chat", json={"conversationId": cid, "content": "Et ensuite ?"}).status_code == 409  # déjà occupée
    assert httpx.post(f"{b}/api/tasks/{tid}/stop").json()["ok"]
    assert _wait_done(b, tid)["status"] == "stopped"
    last = httpx.get(f"{b}/api/conversations/{cid}").json()["messages"][-1]
    assert last["role"] == "assistant" and last["content"].startswith("mot0") and "FIN." not in last["content"] and "partial" not in last
    assert httpx.post(f"{b}/api/tasks/{tid}/stop").json()["ok"] is False
    assert httpx.post(f"{b}/api/tasks/inconnue/stop").status_code == 404


def test_queue_when_engine_is_busy(srv):
    b = srv["base"]
    _e1, c1, t1 = _open(b, LONG)
    e2, c2, t2 = _open(b, LONG + " (deuxième)")
    assert c1 != c2 and {"type": "queued", "position": 1} in e2  # un seul emplacement : la deuxième attend
    assert _task(b, t2)["status"] == "waiting" and _task(b, t2)["position"] == 1
    assert _task(b, t1)["status"] == "running"
    assert _wait_done(b, t1)["status"] == "done"
    for _ in range(50):
        if _task(b, t2)["status"] == "running":
            break
        time.sleep(0.1)
    assert _task(b, t2)["status"] == "running"
    assert _wait_done(b, t2)["status"] == "done"
    with httpx.stream("GET", f"{b}/api/tasks/{t2}/events", timeout=10) as r:
        types = [json.loads(x[6:])["type"] for x in r.iter_lines() if x.startswith("data: ")]
    assert types.index("queued") < types.index("started") < types.index("delta")
    assert httpx.get(f"{b}/api/conversations/{c2}").json()["messages"][-1]["content"].strip() == FULL


def test_reponse_a_peine_commencee_reprend_apres_un_redemarrage(srv):
    b = srv["base"]
    _evs, cid, _tid = _open(b, LONG)
    time.sleep(1.2)
    srv["proc"].kill(); srv["proc"].wait(10)
    time.sleep(1)
    srv["proc"], srv["base"] = _start(srv["home"], free_port())
    b, fin = srv["base"], time.time() + 40
    while time.time() < fin:
        conv = httpx.get(f"{b}/api/conversations/{cid}").json()
        if not conv["liveTask"] and not conv["messages"][-1].get("interrupted") and conv["messages"][-1]["role"] == "assistant":
            break
        time.sleep(0.3)
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]   # la question n'est pas répétée
    assert conv["messages"][-1]["content"].strip() == FULL and "partial" not in conv["messages"][-1]
    assert not (srv["home"] / "reprises.json").exists()


def test_restart_during_answer_keeps_partial_marked_interrupted(srv):
    b = srv["base"]
    _evs, cid, tid = _open(b, LONG)
    time.sleep(1.2)  # quelques mots écrits et enregistrés
    srv["proc"].kill(); srv["proc"].wait(10)  # arrêt brutal pendant la réponse
    for f in srv["home"].rglob("reprises.json"):
        f.unlink()   # reprise impossible (délai passé, modèle distant…) : « Continuer » reste proposé
    time.sleep(1)
    port = free_port()
    srv["proc"], srv["base"] = _start(srv["home"], port)
    b = srv["base"]
    conv = httpx.get(f"{b}/api/conversations/{cid}").json()
    last = conv["messages"][-1]
    assert last["role"] == "assistant" and last["interrupted"] is True and last["content"].startswith("mot0")
    assert not conv["liveTask"] and httpx.get(f"{b}/api/tasks").json() == []  # aucune tâche fantôme
    assert httpx.get(f"{b}/api/tasks/{tid}/events").status_code == 404
    # la conversation reste utilisable : une nouvelle réponse part normalement
    with httpx.stream("POST", f"{b}/api/chat", json={"conversationId": cid, "content": "Bonjour", "settings": {}}, timeout=60) as r:
        types = [json.loads(x[6:])["type"] for x in r.iter_lines() if x.startswith("data: ")]
    assert "done" in types and types[-1] == "end"


def test_approval_still_works_after_coming_back(srv, tmp_path):
    """Atelier guidé : l'onglet se ferme pendant une demande d'accord ; en revenant, la demande est rejouée et l'accord
    donné relance bien la réponse."""
    b = srv["base"]
    root = tmp_path / "projet"; root.mkdir()
    body = {"content": "Crée le fichier de notes", "settings": {"workspace": {"path": str(root), "policy": "ask"}}}
    with httpx.stream("POST", f"{b}/api/chat", json=body, timeout=60) as r:
        tid = r.headers["X-Task-Id"]
        for line in r.iter_lines():
            if line.startswith("data: ") and json.loads(line[6:])["type"] == "approval":
                break  # l'onglet se ferme ici
    time.sleep(0.3)
    assert _task(b, tid)["approval"] is True and _task(b, tid)["status"] == "running"
    seen = []
    with httpx.stream("GET", f"{b}/api/tasks/{tid}/events", params={"from": 0}, timeout=60) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:]); seen.append(ev)
            if ev["type"] == "approval":
                assert not (root / "notes" / "hello.txt").exists()
                assert httpx.post(f"{b}/api/approve", json={"id": ev["id"], "ok": True}).status_code == 200
    assert seen[-1] == {"type": "end", "status": "done"} and any(e["type"] == "approval_done" and e["ok"] for e in seen)
    assert (root / "notes" / "hello.txt").read_text(encoding="utf-8") == "Bonjour Seydam\n"
