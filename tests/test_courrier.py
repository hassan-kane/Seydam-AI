"""Écrire pendant que Seydam travaille (seydam/courrier.py) : message lu entre deux étapes ou juste après la réponse,
modifiable et retirable avant lecture, jamais envoyé tout seul après un arrêt, réservé à qui a lancé la tâche."""
import json
import sys
import threading
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401 - fixtures des comptes
from test_taches import FULL, LONG, _open, _wait_done, srv  # noqa: E402,F401


def _conv(b, cid):
    return httpx.get(f"{b}/api/conversations/{cid}").json()


def _dire(b, cid, texte, **plus):
    return httpx.post(f"{b}/api/conversations/{cid}/attente", json={"content": texte, **plus})


def _flux(b, tid):
    with httpx.stream("GET", f"{b}/api/tasks/{tid}/events", params={"from": 0}, timeout=60) as r:
        return [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]


def test_tri_des_messages():
    from seydam import courrier
    ok = lambda t, p=(): courrier.direct({"content": t, "attachments": list(p)})  # noqa: E731
    assert ok("Mets le titre en bleu") and ok("écris à awa@exemple.com") and ok("a/b ! c")
    assert not ok("/plan refais tout") and not ok("!git status") and not ok("@juriste relis") and not ok("avec @juriste")
    assert not ok("regarde", [{"id": "x", "name": "a.png", "kind": "image"}])


def test_messages_traites_apres_la_reponse_dans_l_ordre(srv):
    b = srv["base"]
    _e, cid, tid = _open(b, LONG)
    assert _dire(b, cid, "Premier ajout").status_code == 200
    r = _dire(b, cid, "À retirer").json()["attente"]
    assert [m["content"] for m in r] == ["Premier ajout", "À retirer"]
    _dire(b, cid, "Second ajout")
    assert _dire(b, cid, "  ").status_code == 400
    # modifier = reprendre le message : il est rendu entier et quitte la file
    d = httpx.delete(f"{b}/api/conversations/{cid}/attente/{r[1]['id']}").json()
    assert d["message"]["content"] == "À retirer" and [m["content"] for m in d["attente"]] == ["Premier ajout", "Second ajout"]
    assert httpx.delete(f"{b}/api/conversations/{cid}/attente/{r[1]['id']}").status_code == 404
    assert _conv(b, cid)["liveTask"]["depart"] == 1 and len(_conv(b, cid)["attente"]) == 2
    assert _wait_done(b, tid)["status"] == "done"  # une seule tâche pour toute la suite
    c = _conv(b, cid)
    assert [m["role"] for m in c["messages"]] == ["user", "assistant"] * 3 and "attente" not in c
    assert c["messages"][1]["content"].strip() == FULL  # la réponse en cours n'a pas été coupée
    assert [m["content"] for m in c["messages"][2::2]] == ["Premier ajout", "Second ajout"]
    assert all("partial" not in m and (m["content"] or "").strip() for m in c["messages"])
    # le rejeu donne la même conversation
    evs = _flux(b, tid)
    assert [e["content"] for e in evs if e["type"] == "message"] == ["Premier ajout", "Second ajout"]
    assert [e for e in evs if e["type"] == "attente"][-1]["liste"] == [] and evs[-1] == {"type": "end", "status": "done"}
    # plus rien ne tourne : le message part normalement
    assert _dire(b, cid, "Trop tard").status_code == 409


def test_arret_garde_le_message_sans_l_envoyer(srv):
    b = srv["base"]
    _e, cid, tid = _open(b, LONG)
    mid = _dire(b, cid, "La suite").json()["attente"][0]["id"]
    httpx.post(f"{b}/api/tasks/{tid}/stop")
    assert _wait_done(b, tid)["status"] == "stopped"
    time.sleep(0.5)
    c = _conv(b, cid)
    assert [m["role"] for m in c["messages"]] == ["user", "assistant"] and [m["content"] for m in c["attente"]] == ["La suite"]
    # un nouvel envoi ne l'emporte pas avec lui : il attend toujours une décision
    _e, _c, t2 = _open(b, LONG, conv=cid)
    _dire(b, cid, "Celui-ci part")
    assert _wait_done(b, t2)["status"] == "done"
    c = _conv(b, cid)
    assert [m["content"] for m in c["messages"] if m["role"] == "user"] == [LONG, LONG, "Celui-ci part"]
    assert [m["content"] for m in c["attente"]] == ["La suite"]
    assert httpx.delete(f"{b}/api/conversations/{cid}/attente/{mid}").json()["message"]["content"] == "La suite"
    assert "attente" not in _conv(b, cid)


def test_message_lu_entre_deux_etapes(srv, tmp_path):
    """Atelier : la tâche attend un accord, un message arrive, il est lu dès l'étape suivante."""
    b, evs, vu = srv["base"], [], threading.Event()
    corps = {"content": "Crée le fichier hello", "settings": {"workspace": {"path": str(tmp_path), "policy": "ask"}}}

    def lire():
        with httpx.stream("POST", f"{b}/api/chat", json=corps, timeout=60) as r:
            for line in r.iter_lines():
                if line.startswith("data: "):
                    evs.append(json.loads(line[6:]))
                    if evs[-1]["type"] == "approval":
                        vu.set()
    f = threading.Thread(target=lire); f.start()
    assert vu.wait(30)
    cid = next(e["id"] for e in evs if e["type"] == "conversation")
    _dire(b, cid, "Ajoute aussi la date")
    aid = next(e["id"] for e in evs if e["type"] == "approval")
    assert httpx.post(f"{b}/api/approve", json={"id": aid, "ok": True}).status_code == 200
    f.join(30)
    types = [e["type"] for e in evs]
    assert types.index("tool_end") < types.index("message") < types.index("done") and types.count("done") == 1
    c = _conv(b, cid)
    assert [m["role"] for m in c["messages"]] == ["user", "assistant", "user", "assistant"] and "attente" not in c
    assert (tmp_path / "notes" / "hello.txt").exists() and c["messages"][1]["tools"][0]["name"] == "write_file"
    assert c["messages"][2]["content"] == "Ajoute aussi la date" and c["messages"][3]["content"].startswith("Bien reçu : Ajoute aussi la date")
    assert len(c["messages"][1]["changes"]) == 1 and not c["messages"][3]["changes"]


def test_seul_l_auteur_de_la_tache_peut_lui_ecrire(app):  # noqa: F811
    from seydam import auth, store, taches
    a = auth.create_user("alice", PW, "admin"); z = auth.create_user("bob", PW2, "membre")
    ca, cb = client(app), client(app, "10.1.2.4")
    login(ca, "alice", PW); login(cb, "bob", PW2)
    conv = store.new("Projet d'Alice", owner=a["id"]); store.save(conv)
    t = taches.Tache(conv["id"], a["id"], "atelier", "x")
    taches.TACHES.all[t.id] = t
    url = f"/api/conversations/{conv['id']}/attente"
    try:
        assert cb.post(url, json={"content": "x"}).status_code == 404
        ca.post("/api/auth/share", json={"kind": "conversation", "id": conv["id"], "user": z["id"], "level": "edit"})
        assert cb.post(url, json={"content": "efface tout"}).status_code == 403  # la tâche agit avec les droits d'Alice
        mid = ca.post(url, json={"content": "ok"}).json()["attente"][0]["id"]
        assert cb.delete(f"{url}/{mid}").status_code == 404
        for _ in range(9):
            ca.post(url, json={"content": "ok"})
        assert ca.post(url, json={"content": "ok"}).status_code == 400
    finally:
        taches.TACHES.all.pop(t.id, None)
