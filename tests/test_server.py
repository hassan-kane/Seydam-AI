"""Tests d'intégration : un vrai serveur Seydam AI (sous-processus, dossier isolé) piloté par un faux moteur llama.cpp.

Couvre l'API utilisée par l'interface : statut, conversation en flux, outils (code + graphique), mémoire, documents,
kits, apprentissage, historique, arrêt en cours de réponse, proxy OpenAI et absence de processus orphelin.
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
sys.path.insert(0, str(Path(__file__).parent))
import pytest

ROOT = Path(__file__).resolve().parents[1]
MOCK = Path(__file__).with_name("mock_llama.py")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


SETUP = r'''
import sys
from seydam import config
from seydam.optimizer import make_plan
G = 1024 ** 3
hw = {"os": {"platform": "win32", "arch": "amd64", "name": "test"},
      "cpu": {"name": "CPU test", "physicalCores": 8, "logicalCores": 16, "features": {}, "hybrid": False},
      "ram": {"total": 32 * G, "free": 16 * G, "bandwidthGBs": 90, "channels": 2},
      "gpus": [{"vendor": "nvidia", "name": "GPU test", "vram": 12 * G, "freeVram": 11 * G, "bandwidthGBs": 672, "integrated": False, "cudaVersion": "13.0"}],
      "disk": {"free": 500 * G}}
mock, model, port, eport, notes = sys.argv[1:6]
st = config.load()
st["hardware"] = hw
st["engine"] = {"server": sys.executable, "prefixArgs": [mock], "binDir": str(config.HOME), "flags": ["--jinja"], "backend": "cuda", "build": "test"}
st["models"] = [{"id": "qwen3-8b", "name": "Qwen3 8B", "quant": "Q4_K_M", "path": model, "mmproj": None, "vision": False, "fileBytes": 5 * G, "catalog": True}]
st["plans"] = {"qwen3-8b": make_plan(hw, model_id="qwen3-8b", quant="Q4_K_M")}
st["active"] = "qwen3-8b"
st["server"] = {"port": int(port), "enginePort": int(eport)}
st["docs"]["folders"] = [notes]
config.save(st)
'''


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    notes = tmp_path_factory.mktemp("notes")
    (notes / "immeuble.md").write_text("# Immeuble\n\n## Local vélo\nLe code d'accès du local vélo est 4721.\n", encoding="utf-8")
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
    for _ in range(60):  # indexation des notes (mots-clés seulement : pas de modèle d'embeddings ici)
        if httpx.get(f"{base}/api/docs").json()["chunks"]:
            break
        time.sleep(0.5)
    yield {"base": base, "proc": proc, "eport": eport, "home": home}
    if proc.poll() is None:
        proc.kill()


def chat(base, content, conv=None, attachments=None, stop_after=None):
    ev = []
    body = {"conversationId": conv, "content": content, "attachments": attachments or [], "settings": {"temperature": 0, "maxTokens": 256}}
    with httpx.stream("POST", f"{base}/api/chat", json=body, timeout=60) as r:
        assert r.status_code == 200
        n = 0
        for line in r.iter_lines():
            if line.startswith("data: "):
                e = json.loads(line[6:]); ev.append(e)
                n += e["type"] == "delta"
                if stop_after and n >= stop_after:
                    break
    return ev


def of(ev, t):
    return [e for e in ev if e["type"] == t]


def test_status_lists_model_with_speed(srv):
    s = httpx.get(f"{srv['base']}/api/status").json()
    assert s["status"] == "ready" and s["model"]["id"] == "qwen3-8b"
    card = s["models"][0]
    assert card["tps"] and card["ctx"] and card["thinking"] is True


def test_chat_streams_and_saves(srv):
    ev = chat(srv["base"], "Bonjour")
    assert of(ev, "conversation") and of(ev, "delta") and of(ev, "done")
    cid = of(ev, "conversation")[0]["id"]
    conv = httpx.get(f"{srv['base']}/api/conversations/{cid}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"] and "test" in conv["messages"][1]["content"]


def test_code_tool_runs_in_sandbox_and_chart_is_saved(srv):
    ev = chat(srv["base"], "Fais un graphique")
    end = of(ev, "tool_end")[0]
    assert end["name"] == "run_python" and "total 3" in end["stdout"] and end["charts"][0]["type"] == "bar"
    conv = httpx.get(f"{srv['base']}/api/conversations/{of(ev, 'conversation')[0]['id']}").json()
    assert conv["messages"][-1]["charts"] and conv["messages"][-1]["tools"][0]["name"] == "run_python"


def test_code_outputs_excel_and_figure_are_downloadable(srv):
    ev = chat(srv["base"], "Fais un fichier Excel des ventes")
    end = of(ev, "tool_end")[0]
    assert "30" in end["stdout"], end
    names = {o["name"]: o for o in end["outputs"]}
    assert set(names) == {"ventes.xlsx", "figure_1.png"} and names["figure_1.png"]["kind"] == "image"
    x = names["ventes.xlsx"]
    r = httpx.get(f"{srv['base']}/api/uploads/{x['id']}/{x['name']}")
    assert r.status_code == 200 and r.content[:2] == b"PK" and "attachment" in r.headers.get("content-disposition", "")
    conv = httpx.get(f"{srv['base']}/api/conversations/{of(ev, 'conversation')[0]['id']}").json()
    assert len(conv["messages"][-1]["outputs"]) == 2


def test_explicit_memory_is_saved_once(srv):
    for _ in range(2):
        ev = chat(srv["base"], "Retiens que je préfère le thé au café.")
        assert of(ev, "tool_end")[0]["name"] == "remember"
    mem = httpx.get(f"{srv['base']}/api/memory").json()
    assert [m["text"] for m in mem].count("L'utilisateur : préfère le thé au café") == 1


def test_documents_injected_only_when_relevant(srv):
    ev = chat(srv["base"], "Quel est le code du local vélo ?")
    assert any("immeuble" in s["title"] for s in of(ev, "sources")[0]["sources"]) and "0x07" in "".join(e["text"] for e in of(ev, "delta"))
    ev = chat(srv["base"], "Raconte-moi une blague")
    assert not of(ev, "sources") and "bibliothèque" not in of(ev, "kits")[0]["kits"]


def test_kit_presets(srv):
    b = srv["base"]
    s = httpx.put(f"{b}/api/kits", json={"preset": "minimal"}).json()
    assert not any(s["kits"].values())
    ev = chat(b, "Fais un graphique")
    assert not of(ev, "tool_start")
    s = httpx.put(f"{b}/api/kits", json={"kits": {**s["kits"], "code": True}}).json()
    assert s["kitPreset"] == "personnalise"
    assert all(httpx.put(f"{b}/api/kits", json={"preset": "complet"}).json()["kits"].values())


def test_feedback_stats_and_export(srv):
    b = srv["base"]
    cid = of(chat(b, "Bonjour"), "conversation")[0]["id"]
    before = httpx.get(f"{b}/api/status").json()["learn"]
    s = httpx.post(f"{b}/api/feedback", json={"conversationId": cid, "index": 1, "rating": "down", "correction": "Meilleure réponse."}).json()
    assert s["corrections"] == before["corrections"] + 1
    assert "Meilleure réponse." in httpx.get(f"{b}/api/learn/export", params={"kind": "dpo"}).text


def test_supprimer_plusieurs_conversations(srv):
    b, ids = srv["base"], []
    for i in range(3):
        with httpx.stream("POST", f"{b}/api/chat", json={"content": f"Bonjour {i}", "settings": {}}, timeout=60) as r:
            evs = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
        ids.append(of(evs, "conversation")[0]["id"])
    r = httpx.post(f"{b}/api/conversations/supprimer", json={"ids": [ids[0], ids[1], ids[0], "inconnue"]}).json()
    assert r == {"supprimees": ids[:2], "gardees": 1}
    reste = {c["id"] for c in httpx.get(f"{b}/api/conversations").json()}
    assert ids[2] in reste and not reste & set(ids[:2])
    for mauvais in ({}, {"ids": []}, {"ids": [1]}, {"ids": "tout"}):
        assert httpx.post(f"{b}/api/conversations/supprimer", json=mauvais).status_code == 400
    httpx.delete(f"{b}/api/conversations/{ids[2]}")


def test_history_rename_search_delete(srv):
    b = srv["base"]
    cid = of(chat(b, "Bonjour"), "conversation")[0]["id"]
    httpx.patch(f"{b}/api/conversations/{cid}", json={"title": "Ornithorynque"})
    assert [c["id"] for c in httpx.get(f"{b}/api/conversations", params={"q": "ornithorynque"}).json()] == [cid]
    httpx.delete(f"{b}/api/conversations/{cid}")
    assert httpx.get(f"{b}/api/conversations/{cid}").status_code == 404


def test_stop_keeps_partial_answer_and_engine_recovers(srv):
    b = srv["base"]
    ev = chat(b, "Bonjour", stop_after=2)
    time.sleep(1)
    conv = httpx.get(f"{b}/api/conversations/{of(ev, 'conversation')[0]['id']}").json()
    assert conv["messages"][-1]["role"] == "assistant" and conv["messages"][-1]["content"]
    assert of(chat(b, "Bonjour"), "done")


def test_openai_proxy(srv):
    r = httpx.post(f"{srv['base']}/v1/chat/completions", json={"messages": [{"role": "user", "content": "Bonjour"}]}, timeout=30)
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"]


def test_agent_mode_asks_before_writing_and_can_undo(srv, tmp_path):
    root = tmp_path / "projet-agent"; root.mkdir()
    b = srv["base"]
    assert httpx.post(f"{b}/api/workspace/check", json={"path": str(root)}).json()["name"] == "projet-agent"
    assert httpx.post(f"{b}/api/workspace/check", json={"path": str(Path.home())}).status_code == 400

    def run(answer):
        evs = []
        with httpx.stream("POST", f"{b}/api/chat", json={"content": "Crée le fichier de notes",
                                                          "settings": {"workspace": {"path": str(root), "policy": "ask"}}}, timeout=60) as r:
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                ev = json.loads(line[6:]); evs.append(ev)
                if ev["type"] == "approval":
                    assert ev["name"] == "write_file" and "+Bonjour Seydam" in ev["preview"]["diff"]
                    assert not (root / "notes" / "hello.txt").exists()  # rien n'est écrit avant l'accord
                    httpx.post(f"{b}/api/approve", json={"id": ev["id"], "ok": answer})
        return evs

    evs = run(False)
    assert of(evs, "tool_end")[0]["refused"] and not (root / "notes").exists()
    evs = run(True)
    assert (root / "notes" / "hello.txt").read_text(encoding="utf-8") == "Bonjour Seydam\n"
    cid = of(evs, "conversation")[0]["id"]
    conv = httpx.get(f"{b}/api/conversations/{cid}").json()
    change = conv["messages"][-1]["changes"][0]
    assert conv["workspace"]["path"] == str(root) and change["kind"] == "create"
    assert httpx.post(f"{b}/api/workspace/undo", json={"conversationId": cid, "changeId": change["id"]}).json()["ok"]
    assert not (root / "notes" / "hello.txt").exists()



def _ws_chat(b, content, root, conv=None, mode=None, policy="all"):
    w = {"path": str(root), "policy": policy, **({"mode": mode} if mode else {})}
    evs = []
    with httpx.stream("POST", f"{b}/api/chat", json={"conversationId": conv, "content": content, "settings": {"workspace": w}}, timeout=60) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: "):
                evs.append(json.loads(line[6:]))
    return evs


def test_atelier_mode_is_remembered_per_folder(srv, tmp_path):
    b = srv["base"]
    a, z = tmp_path / "dossier-a", tmp_path / "dossier-b"; a.mkdir(); z.mkdir()
    assert httpx.post(f"{b}/api/atelier/mode", json={"path": str(a)}).json()["mode"] == "guide"
    assert httpx.post(f"{b}/api/atelier/mode", json={"path": str(a), "mode": "libre"}).json()["mode"] == "libre"
    assert httpx.post(f"{b}/api/atelier/mode", json={"path": str(a) + "/"}).json()["mode"] == "libre"  # même dossier
    assert httpx.post(f"{b}/api/atelier/mode", json={"path": str(z)}).json()["mode"] == "guide"
    assert httpx.post(f"{b}/api/atelier/mode", json={"path": str(a), "mode": "n'importe"}).status_code == 400
    assert httpx.post(f"{b}/api/atelier/mode", json={"path": str(Path.home())}).status_code == 400
    assert "libre" in (srv["home"] / "atelier-modes.json").read_text(encoding="utf-8")
    cmds = [c["cmd"] for c in httpx.get(f"{b}/api/atelier/commands").json()["commands"]]
    assert {"/plan", "/diff", "/annuler", "/tests", "/effacer"} <= set(cmds)


def test_atelier_free_mode_plans_writes_checks_and_summarizes(srv, tmp_path):
    b = srv["base"]
    root = tmp_path / "libre"; root.mkdir()
    httpx.post(f"{b}/api/atelier/mode", json={"path": str(root), "mode": "libre"})
    evs = _ws_chat(b, "[libre] ajoute une fonction add", root)  # mode lu côté serveur (mémorisé pour le dossier)
    assert of(evs, "workspace")[0]["mode"] == "libre" and not of(evs, "approval")
    ends = of(evs, "tool_end")
    assert [e["name"] for e in ends] == ["plan_taches", "write_file", "run_command", "plan_taches"]
    assert ends[0]["plan"][0] == {"title": "Écrire calc.py", "status": "doing"} and all(t["status"] == "done" for t in ends[-1]["plan"])
    assert "return a + b" in ends[2]["stdout"] and ends[2]["exitCode"] == 0
    assert (root / "calc.py").exists()
    cid = of(evs, "conversation")[0]["id"]
    last = httpx.get(f"{b}/api/conversations/{cid}").json()["messages"][-1]
    assert "calc.py créé et vérifié" in last["content"] and last["plan"][-1]["status"] == "done"
    # /diff puis /annuler : la dernière modification de la conversation est défaite
    d = httpx.post(f"{b}/api/atelier/diff", json={"conversationId": cid}).json()
    assert d["active"] == 1 and "+def add(a, b):" in d["changes"][0]["diff"]
    u = httpx.post(f"{b}/api/atelier/undo-last", json={"conversationId": cid}).json()
    assert u["ok"] and u["change"]["path"] == "calc.py" and not (root / "calc.py").exists()
    assert httpx.post(f"{b}/api/atelier/undo-last", json={"conversationId": cid}).status_code == 404
    # le mode guidé (forcé par l'interface) n'a pas l'outil de plan : le faux moteur répond simplement
    evs = _ws_chat(b, "[libre] encore", root, mode="guide")
    assert of(evs, "workspace")[0]["mode"] == "guide" and not of(evs, "tool_end")


def test_atelier_bang_command_and_at_file(srv, tmp_path):
    b = srv["base"]
    root = tmp_path / "bang"; root.mkdir()
    (root / "lisez-moi.txt").write_text("contenu secret 42\n", encoding="utf-8")
    evs = _ws_chat(b, "!echo bonjour-atelier", root, policy="ask")  # tapée par l'utilisateur : pas d'accord demandé, pas de modèle
    assert not of(evs, "approval") and of(evs, "tool_end")[0]["exitCode"] == 0
    assert "bonjour-atelier" in "".join(e["text"] for e in of(evs, "delta"))
    files = httpx.post(f"{b}/api/atelier/files", json={"path": str(root), "q": "lis"}).json()["files"]
    assert files == ["lisez-moi.txt"]
    # « @fichier » : le contenu est joint au message envoyé au modèle (le faux moteur renvoie ce qu'il a lu)
    evs = _ws_chat(b, "Lis @lisez-moi.txt [Document joint", root)
    assert "contenu secret 42" in "".join(e["text"] for e in of(evs, "delta"))


def _upload(base, name, data):
    return httpx.post(f"{base}/api/upload", files={"file": (name, data)}, timeout=30)


def test_pdf_attachment_reaches_the_model(srv):
    import office_samples as S
    up = _upload(srv["base"], "facture-essai.pdf", S.pdf(["Facture d'essai n° 777 — total 31,99 €"])).json()
    assert up["kind"] == "doc"
    ev = chat(srv["base"], "Explique ce doc", attachments=[up])
    txt = "".join(e["text"] for e in of(ev, "delta"))
    assert "777" in txt and "31,99" in txt and not of(ev, "error"), txt


def test_scanned_pdf_is_explained_not_silent(srv):
    import office_samples as S
    up = _upload(srv["base"], "scan.pdf", S.pdf([""])).json()
    ev = chat(srv["base"], "Explique ce doc", attachments=[up])
    assert "aucun texte lisible" in "".join(e["text"] for e in of(ev, "delta"))


def test_office_attachments_word_excel_powerpoint(srv):
    import office_samples as S
    for name, data, needle in (("r.docx", S.docx(), "Rapport annuel"), ("s.pptx", S.pptx(), "Stratégie 2027"), ("v.xlsx", S.xlsx(), "Ventes")):
        up = _upload(srv["base"], name, data).json()
        assert up["kind"] == ("data" if name.endswith("xlsx") else "doc"), up
        ev = chat(srv["base"], "Explique ce doc", attachments=[up])
        assert needle in "".join(e["text"] for e in of(ev, "delta")), name
    assert _upload(srv["base"], "abime.docx", b"pas un docx").status_code == 415
    assert _upload(srv["base"], "abime.xlsx", b"pas un xlsx").status_code == 415


def test_create_document_tool_gives_download(srv):
    ev = chat(srv["base"], "Fais-moi un document Word")
    end = next(e for e in of(ev, "tool_end") if e["name"] == "create_document")
    o = end["outputs"][0]
    assert o["name"] == "note.docx"
    r = httpx.get(f"{srv['base']}/api/uploads/{o['id']}/{o['name']}")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_document_ouvert_a_cote_de_la_conversation(srv):
    """Création, modification par Seydam puis à la main, versions, conversion, suppression avec la conversation."""
    ev = chat(srv["base"], "Fais-moi un document Word")
    cid = of(ev, "meta")[0]["conversationId"] if of(ev, "meta") and "conversationId" in of(ev, "meta")[0] else httpx.get(f"{srv['base']}/api/conversations").json()[0]["id"]
    doc = next(e for e in of(ev, "tool_end") if e["name"] == "create_document")["document"]
    u = f"{srv['base']}/api/documents/{cid}"
    assert [d["id"] for d in httpx.get(u).json()] == [doc["id"]]
    assert [b["text"] for b in httpx.get(f"{u}/{doc['id']}").json()["blocs"]] == ["Note", "Contenu de test."]

    with httpx.stream("POST", f"{srv['base']}/api/chat", timeout=60, json={"conversationId": cid, "content": "Modifie le document", "attachments": [],
                                                                            "settings": {"document": doc["id"]}}) as r:
        evs = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
    end = next(e for e in evs if e["type"] == "tool_end" and e["name"] == "edit_document")
    assert end["document"] == {"id": doc["id"], "name": "note.docx", "n": 2}, end
    d = httpx.get(f"{u}/{doc['id']}?compare=true").json()
    assert [(b["text"], b.get("etat")) for b in d["blocs"]] == [("Titre revu", "modifie"), ("Ajout de **Seydam**.", "ajoute"), ("Contenu de test.", None)]

    assert httpx.post(f"{u}/{doc['id']}/ops", json={"rev": 1, "ops": [{"op": "delete", "id": 1}]}).status_code == 409
    assert httpx.post(f"{u}/{doc['id']}/ops", json={"ops": [{"op": "replace", "id": 99, "text": "x"}]}).status_code == 422
    d = httpx.post(f"{u}/{doc['id']}/ops", json={"rev": d["rev"], "ops": [{"op": "replace", "id": 3, "text": "Retouche"}]}).json()
    assert d["cur"] == 3 and d["blocs"][2]["text"] == "Retouche"
    r = httpx.get(f"{u}/{doc['id']}/file?vers=.md")
    assert r.text == "# Titre revu\n\nAjout de **Seydam**.\n\nRetouche\n" and "note.md" in r.headers["content-disposition"]
    assert httpx.post(f"{u}/{doc['id']}/restore", json={"n": 1}).json()["blocs"][0]["text"] == "Note"
    assert httpx.post(f"{u}/{doc['id']}/rename", json={"name": "../Compte rendu.docx"}).json()["name"] == "_Compte rendu.docx"

    # un fichier d'une autre conversation ne s'ouvre pas ici ; un document est propre à sa conversation
    up = httpx.post(f"{srv['base']}/api/upload", files={"file": ("a.md", b"# Secret")}).json()
    assert httpx.post(f"{u}/open", json={"file": up["id"]}).status_code == 404
    assert httpx.get(f"{srv['base']}/api/documents/inconnue/{doc['id']}").status_code == 404
    httpx.delete(f"{srv['base']}/api/conversations/{cid}")
    assert httpx.get(u).status_code == 404


def test_word_joint_puis_ouvert(srv):
    """Le Word joint s'ouvre de lui-même : le modèle en reçoit le texte numéroté, une seule fois."""
    up = httpx.post(f"{srv['base']}/api/upload", files={"file": ("plan.md", "# Plan\n\nÉtape une.\n".encode())}).json()
    ev = chat(srv["base"], "Explique", attachments=[up])
    t = "".join(e["text"] for e in of(ev, "delta"))
    assert "[1] (titre 1) Plan" in t and t.count("Étape une.") == 1, t



def test_no_orphan_engine_after_hard_kill(srv):
    """Le moteur ne doit pas survivre à Seydam (sinon il bloque la VRAM jusqu'au redémarrage du PC)."""
    httpx.get(f"http://127.0.0.1:{srv['eport']}/health", timeout=2)  # le moteur tourne
    srv["proc"].kill()
    srv["proc"].wait(10)
    for _ in range(20):
        try:
            httpx.get(f"http://127.0.0.1:{srv['eport']}/health", timeout=0.5)
            time.sleep(0.25)
        except httpx.HTTPError:
            return
    pytest.fail("le moteur répond encore après l'arrêt brutal de Seydam")


def test_brand_files_served():
    from fastapi.testclient import TestClient
    from seydam.server import app
    c = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))  # protection DNS, accès local
    assert c.get("/ui/brand/favicon.svg").status_code == 200
    assert c.get("/favicon.ico").status_code == 200
    assert c.get("/ui/brand/..%2Fapp.js").status_code == 404
    # polices locales (aucun appel réseau) et dossiers non listés refusés
    r = c.get("/ui/fonts/Caveat.woff2")
    assert r.status_code == 200 and r.content[:4] == b"wOF2"
    assert c.get("/ui/fonts/..%2Fapp.js").status_code == 404
    assert c.get("/ui/archives/README.md").status_code == 404


def test_status_reports_version_and_group_brand():
    from fastapi.testclient import TestClient
    from seydam import __version__
    from seydam.server import app
    c = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))  # protection DNS, accès local
    assert c.get("/api/status").json()["version"] == __version__
    assert c.get("/ui/brand/systeme-marques.svg").status_code == 200
    assert c.get("/ui/brand/groupe-horizontal-clair.svg").status_code == 200
