"""Tâches programmées : calcul des exécutions (cron, changement d'heure), rattrapage, file d'attente,
politique « lecture seule », outil programmer_tache et routes de l'API (vrai serveur + faux moteur)."""
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from seydam import scheduler as sc  # noqa: E402

PARIS = "Europe/Paris"


def ts(s, tz=PARIS):
    return sc.to_ts(datetime.fromisoformat(s), tz)


def loc(t, tz=PARIS):
    return sc.to_local(t, tz).strftime("%Y-%m-%d %H:%M")


# ── Cron et planifications ────────────────────────────────────────────────────
def test_cron_fields_names_and_errors():
    c = sc.Cron("*/15 8-18 * jan-mar mon-fri")
    assert c.minutes == {0, 15, 30, 45} and c.hours == set(range(8, 19)) and c.months == {1, 2, 3} and c.dow == {1, 2, 3, 4, 5}
    assert sc.Cron("0 9 * * 7").dow == {0}  # 7 = dimanche
    assert sc.Cron("5/20 * * * *").minutes == {5, 25, 45}
    for bad in ("", "* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "a * * * *", "*/0 * * * *", "0 0 31 2 *", "5-1 * * * *"):
        with pytest.raises(sc.ScheduleError):
            sc.Cron(bad)


def test_cron_day_of_month_or_day_of_week():
    s = sc.normalize({"type": "cron", "expr": "0 9 1 * 1", "tz": PARIS})  # le 1er du mois OU le lundi
    runs = [loc(t) for t in sc.upcoming(s, 4, ts("2026-06-01T09:00"))]
    assert runs == ["2026-06-08 09:00", "2026-06-15 09:00", "2026-06-22 09:00", "2026-06-29 09:00"]
    s2 = sc.normalize({"type": "cron", "expr": "0 9 1 * *", "tz": PARIS})
    assert [loc(t) for t in sc.upcoming(s2, 2, ts("2026-06-01T09:00"))] == ["2026-07-01 09:00", "2026-08-01 09:00"]


def test_daily_weekly_interval_once():
    after = ts("2026-06-10T08:30")  # un mercredi
    d = sc.normalize({"type": "daily", "time": "8:00", "tz": PARIS})
    assert d["time"] == "08:00" and loc(sc.next_run(d, after)) == "2026-06-11 08:00"
    w = sc.normalize({"type": "weekly", "days": [0, 4], "time": "09:15", "tz": PARIS})  # lundi et vendredi
    assert [loc(t) for t in sc.upcoming(w, 3, after)] == ["2026-06-12 09:15", "2026-06-15 09:15", "2026-06-19 09:15"]
    i = sc.normalize({"type": "interval", "every": 2, "unit": "hours"})
    assert sc.next_run(i, after, anchor=after - 3600) == after + 3600
    assert sc.next_run(i, after, anchor=after + 60) == after + 60
    o = sc.normalize({"type": "once", "at": "2026-06-10T10:00", "tz": PARIS})
    assert loc(sc.next_run(o, after)) == "2026-06-10 10:00" and sc.next_run(o, ts("2026-06-10T10:00")) is None
    assert sc.next_run(sc.normalize({"type": "startup"}), after) is None


def test_daylight_saving_changes():
    s = sc.normalize({"type": "daily", "time": "02:30", "tz": PARIS})
    # 29/03/2026 : 02:00 → 03:00 ; 02:30 n'existe pas → exécution décalée à 03:30 (heure d'été), une seule fois
    t = sc.next_run(s, ts("2026-03-28T12:00"))
    assert loc(t) == "2026-03-29 03:30"
    assert loc(sc.next_run(s, t)) == "2026-03-30 02:30"
    # 25/10/2026 : 02:30 existe deux fois → une seule exécution
    t1 = sc.next_run(s, ts("2026-10-24T12:00"))
    t2 = sc.next_run(s, t1)
    assert loc(t1) == "2026-10-25 02:30" and loc(t2) == "2026-10-26 02:30"
    # l'heure locale est respectée de part et d'autre du changement : 08:00 reste 08:00
    m = sc.normalize({"type": "daily", "time": "08:00", "tz": PARIS})
    assert [loc(x) for x in sc.upcoming(m, 3, ts("2026-03-28T09:00"))] == ["2026-03-29 08:00", "2026-03-30 08:00", "2026-03-31 08:00"]


def test_normalize_errors_and_descriptions():
    for bad in ({"type": "interval", "every": 2, "unit": "minutes"}, {"type": "daily", "time": "25:00"}, {"type": "weekly", "days": [], "time": "08:00"},
                {"type": "weekly", "days": [7], "time": "08:00"}, {"type": "nope"}, {"type": "once", "at": "demain"}, None,
                {"type": "daily", "time": "08:00", "tz": "Nulle/Part"}):
        with pytest.raises(sc.ScheduleError):
            sc.normalize(bad)
    D = lambda x: sc.describe(sc.normalize(x))  # noqa: E731
    assert D({"type": "daily", "time": "08:00"}) == "Chaque jour à 08:00"
    assert D({"type": "weekly", "days": [0, 3], "time": "09:30"}) == "Chaque lundi et jeudi à 09:30"
    assert D({"type": "weekly", "days": [0, 1, 2, 3, 4], "time": "07:00"}) == "Du lundi au vendredi à 07:00"
    assert D({"type": "interval", "every": 1, "unit": "hours"}) == "Toutes les heures"
    assert D({"type": "interval", "every": 30, "unit": "minutes"}) == "Toutes les 30 minutes"
    assert D({"type": "once", "at": "2026-12-24T18:00"}) == "Le 24/12/2026 à 18:00"
    assert D({"type": "startup"}) == "Au démarrage de Seydam"
    assert D("0 8 * * 1-5") == "Cron « 0 8 * * 1-5 »"


# ── Rattrapage et doublons ────────────────────────────────────────────────────
def _task(tid, nr, **kw):
    return {"id": tid, "name": tid, "enabled": True, "nextRun": nr, "catchup": "once",
            "schedule": sc.normalize({"type": "daily", "time": "08:00", "tz": PARIS}), **kw}


def test_plan_tick_catchup_skip_and_duplicates():
    now = ts("2026-06-10T08:00:30")
    tasks = [_task("a", ts("2026-06-10T08:00")),                     # à l'heure
             _task("b", ts("2026-06-09T08:00")),                     # manquée hier, rattrapage une fois
             _task("c", ts("2026-06-09T08:00"), catchup="skip"),     # manquée, ignorée
             _task("d", ts("2026-06-10T08:00")),                     # encore en cours → pas de doublon
             _task("e", ts("2026-06-10T08:00"), enabled=False),      # en pause
             _task("f", ts("2026-06-11T08:00"))]                     # pas encore
    run, ch = sc.plan_tick(tasks, now, {"d"})
    assert run == [("a", "planifiée"), ("b", "rattrapage")]
    assert "manquée" in ch["c"]["skip"] and "encore en cours" in ch["d"]["skip"]
    assert set(ch) == {"a", "b", "c", "d"}
    assert all(loc(c["nextRun"]) == "2026-06-11 08:00" for c in ch.values())  # pas de rafale : une seule prochaine exécution


# ── Planificateur : stockage, exécution, file d'attente ───────────────────────
@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(sc.P, "home", tmp_path)
    return tmp_path


def test_create_update_delete_and_validation(home):
    t = sc.create({"name": "Veille", "prompt": "Résume.", "schedule": {"type": "daily", "time": "08:00"}}, owner="u1")
    assert t["owner"] == "u1" and t["policy"] == "readonly" and t["mode"] == "chat" and t["nextRun"] > time.time()
    assert sc.get(t["id"])["name"] == "Veille"
    u = sc.update(t["id"], {"enabled": False})
    assert u["enabled"] is False and u["name"] == "Veille"
    u = sc.update(t["id"], {"schedule": {"type": "interval", "every": 10, "unit": "minutes"}, "enabled": True})
    assert abs(u["nextRun"] - (time.time() + 600)) < 5
    for bad in ({"name": "", "prompt": "x", "schedule": {"type": "startup"}}, {"name": "x", "prompt": "", "schedule": {"type": "startup"}},
                {"name": "x", "prompt": "y", "schedule": {"type": "startup"}, "mode": "atelier"},
                {"name": "x", "prompt": "y", "schedule": {"type": "startup"}, "policy": "tout"},
                {"name": "x", "prompt": "y", "schedule": {"type": "once", "at": "2001-01-01T08:00"}}):
        with pytest.raises(sc.ScheduleError):
            sc.create(bad)
    assert sc.delete(t["id"]) and not sc.get(t["id"]) and not sc.delete(t["id"])


def test_execute_history_timeout_and_once(home):
    calls = []

    async def runner(task):
        calls.append(task["id"])
        if task["name"] == "lente":
            await asyncio.sleep(5)
        return {"status": sc.STATUS_OK, "convId": "c1", "excerpt": "Fait."}

    async def go():
        s = sc.Scheduler(); s.runner = runner
        once = sc.create({"name": "une fois", "prompt": "x", "schedule": {"type": "once", "at": datetime.fromtimestamp(time.time() + 120).isoformat(timespec="minutes")}})
        sc._update(once["id"], lambda x: x.update(nextRun=time.time() - 1))
        e = await s.execute(once["id"], "planifiée")
        assert e["status"] == sc.STATUS_OK and e["convId"] == "c1"
        t = sc.get(once["id"])
        assert t["nextRun"] is None and t["lastRun"]["status"] == sc.STATUS_OK and len(t["history"]) == 1 and not t["running"]
        slow = sc.create({"name": "lente", "prompt": "x", "schedule": {"type": "startup"}})
        sc._update(slow["id"], lambda x: x.update(timeoutMin=0.002))
        e = await s.execute(slow["id"])
        assert e["status"] == sc.STATUS_FAIL and "délai" in e["error"]
        assert [f["status"] for f in s.feed] == [sc.STATUS_OK, sc.STATUS_FAIL]
        for _ in range(60):
            await s.execute(once["id"])
        assert len(sc.get(once["id"])["history"]) == sc.HISTORY
    asyncio.run(go())


def test_queue_waits_for_user_and_no_duplicates(home):
    order = []
    busy = {"v": True}

    async def runner(task):
        order.append(("run", task["name"], busy["v"]))
        await asyncio.sleep(0.05)
        return {"status": sc.STATUS_OK, "excerpt": "ok"}

    async def go():
        a = sc.create({"name": "A", "prompt": "x", "schedule": {"type": "startup"}})
        sc.create({"name": "B", "prompt": "x", "schedule": {"type": "daily", "time": "08:00"}})
        s = sc.Scheduler()
        await s.start(runner, lambda: busy["v"])  # A (au démarrage) est mise en file mais l'utilisateur est actif
        assert not await s.enqueue(a["id"])       # déjà en file : pas de doublon
        await asyncio.sleep(0.3)
        assert order == []                         # rien tant que l'utilisateur utilise le moteur
        busy["v"] = False
        for _ in range(50):
            if order:
                break
            await asyncio.sleep(0.1)
        assert order == [("run", "A", False)]
        await asyncio.sleep(0.1)
        assert s.state()["running"] is None and not s.queued
        await s.stop()
    asyncio.run(go())


def test_tool_draft():
    d = sc.draft_from_tool({"nom": "Point", "consigne": "Fais le point.", "planification": {"type": "weekly", "days": [0], "time": "08:00"}, "recherche_web": True})
    assert d["web"] is True and d["schedule"]["days"] == [0] and d["policy"] == "readonly"
    with pytest.raises(sc.ScheduleError):
        sc.draft_from_tool({"nom": "x", "consigne": "y", "planification": {"type": "daily", "time": "midi"}})


# ── Bout en bout : serveur réel + faux moteur ─────────────────────────────────
@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    from test_server import MOCK, ROOT, SETUP, free_port
    home = tmp_path_factory.mktemp("home")
    notes = tmp_path_factory.mktemp("notes")
    model = home / "m.gguf"
    model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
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
    yield {"base": base, "home": home, "tmp": tmp_path_factory}
    proc.kill()


def _wait_run(base, tid, n=1, timeout=30):
    for _ in range(timeout * 4):
        h = httpx.get(f"{base}/api/schedule/{tid}/history").json()["history"]
        if len(h) >= n:
            return h
        time.sleep(0.25)
    pytest.fail("exécution non terminée")


def test_api_crud_preview_and_manual_run(srv):
    b = srv["base"]
    r = httpx.post(f"{b}/api/schedule/preview", json={"schedule": {"type": "weekly", "days": [0, 3], "time": "09:30"}}).json()
    assert r["description"] == "Chaque lundi et jeudi à 09:30" and len(r["next"]) == 5
    assert httpx.post(f"{b}/api/schedule/preview", json={"schedule": {"type": "cron", "expr": "99 * * * *"}}).status_code == 400
    assert httpx.post(f"{b}/api/schedule", json={"name": "", "prompt": "x", "schedule": {"type": "startup"}}).status_code == 400
    t = httpx.post(f"{b}/api/schedule", json={"name": "Résumé", "prompt": "Bonjour, fais un résumé.", "schedule": {"type": "daily", "time": "07:00"}}).json()
    assert t["description"] == "Chaque jour à 07:00" and t["nextRun"]
    feed0 = httpx.get(f"{b}/api/schedule/feed").json()["seq"]
    assert httpx.post(f"{b}/api/schedule/{t['id']}/run").json()["queued"] is True
    h = _wait_run(b, t["id"])[0]
    assert h["status"] == "réussie" and h["reason"] == "manuelle" and "test" in h["excerpt"]
    conv = httpx.get(f"{b}/api/conversations/{h['convId']}").json()
    assert conv["title"].startswith("[Tâche] Résumé — ") and conv["messages"][0]["content"] == "Bonjour, fais un résumé." and conv["task"] == t["id"]
    feed = httpx.get(f"{b}/api/schedule/feed", params={"after": feed0}).json()
    assert feed["items"] and feed["items"][-1]["taskId"] == t["id"] and feed["items"][-1]["convId"] == h["convId"]
    u = httpx.put(f"{b}/api/schedule/{t['id']}", json={"enabled": False}).json()
    assert u["enabled"] is False
    lst = httpx.get(f"{b}/api/schedule").json()["tasks"]
    assert any(x["id"] == t["id"] and x["lastRun"]["status"] == "réussie" for x in lst)
    assert httpx.delete(f"{b}/api/schedule/{t['id']}").json()["ok"]
    assert httpx.delete(f"{b}/api/schedule/{t['id']}").status_code == 404
    assert httpx.post(f"{b}/api/schedule/inconnue/run").status_code == 404


def test_atelier_task_is_read_only_by_default(srv):
    b = srv["base"]
    ws = srv["tmp"].mktemp("projet")
    t = httpx.post(f"{b}/api/schedule", json={"name": "Écriture", "prompt": "Crée le fichier de notes.", "schedule": {"type": "startup"},
                                              "mode": "atelier", "workspace": str(ws)}).json()
    assert t["policy"] == "readonly"
    httpx.post(f"{b}/api/schedule/{t['id']}/run")
    h = _wait_run(b, t["id"])[0]
    assert not (ws / "notes" / "hello.txt").exists()  # écriture refusée : personne n'a approuvé
    conv = httpx.get(f"{b}/api/conversations/{h['convId']}").json()
    tool = conv["messages"][-1]["tools"][0]
    assert tool["name"] == "write_file" and tool["refused"] is True
    # avec l'autorisation explicite « modifier les fichiers », la tâche écrit
    httpx.put(f"{b}/api/schedule/{t['id']}", json={"policy": "edits"})
    httpx.post(f"{b}/api/schedule/{t['id']}/run")
    _wait_run(b, t["id"], 2)
    assert (ws / "notes" / "hello.txt").read_text(encoding="utf-8") == "Bonjour Seydam\n"


def test_model_can_schedule_a_task_after_confirmation(srv):
    b = srv["base"]
    before = {x["id"] for x in httpx.get(f"{b}/api/schedule").json()["tasks"]}
    body = {"conversationId": None, "content": "Programme une tâche chaque matin pour l'actualité", "attachments": [], "settings": {"temperature": 0}}
    seen = []
    with httpx.stream("POST", f"{b}/api/chat", json=body, timeout=60) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            e = json.loads(line[6:]); seen.append(e)
            if e["type"] == "approval":
                assert e["name"] == "programmer_tache" and "Chaque jour à 08:00" in e["preview"]["target"]
                assert httpx.post(f"{b}/api/approve", json={"id": e["id"], "ok": True}).json()["ok"]
    end = [e for e in seen if e["type"] == "tool_end" and e["name"] == "programmer_tache"][0]
    assert "tâche programmée" in end["summary"]
    new = [x for x in httpx.get(f"{b}/api/schedule").json()["tasks"] if x["id"] not in before]
    assert len(new) == 1 and new[0]["name"] == "Point du matin" and new[0]["description"] == "Chaque jour à 08:00"


def test_ui_assets_served(srv):
    b = srv["base"]
    html = httpx.get(b).text
    assert "/ui/schedule.js" in html and "/ui/schedule.css" in html
    assert "programmer_tache" in httpx.get(f"{b}/ui/schedule.js").text
