"""Outils connectés : client MCP (stdio, HTTP streamable), import de config, secrets, niveaux d'accord,
sélection des outils, API OpenAPI, et parcours complet dans l'agent avec le faux moteur."""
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

from seydam import config, mcp

TOKEN = "jeton-ultra-secret-1234"

FAKE_SERVER = r'''
import json, os, sys
TOOLS = [
    {"name": "echo", "description": "Répète un texte", "inputSchema": {"type": "object", "properties": {"texte": {"type": "string"}}, "required": ["texte"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "supprimer", "description": "Supprime un élément", "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}},
     "annotations": {"readOnlyHint": False, "destructiveHint": True}},
    {"name": "secret", "description": "Montre le jeton (test de masquage)", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "planter", "description": "Arrête le serveur", "inputSchema": {"type": "object", "properties": {}}},
]
sys.stderr.write("démarrage avec " + os.environ.get("TOKEN", "") + "\n"); sys.stderr.flush()
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    meth, r = m["method"], None
    if meth == "initialize":
        r = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "faux", "version": "1"}}
    elif meth == "tools/list":
        r = {"tools": TOOLS}
    elif meth == "tools/call":
        n, a = m["params"]["name"], m["params"].get("arguments") or {}
        if n == "planter":
            sys.exit(3)
        if n == "echo":
            r = {"content": [{"type": "text", "text": "écho : " + a.get("texte", "")}]}
        elif n == "secret":
            r = {"content": [{"type": "text", "text": "le jeton est " + os.environ.get("TOKEN", "")}]}
        else:
            r = {"content": [{"type": "text", "text": "introuvable"}], "isError": True}
    out = {"jsonrpc": "2.0", "id": m["id"], "result": r} if r is not None else {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "inconnu"}}
    sys.stdout.write(json.dumps(out) + "\n"); sys.stdout.flush()
'''


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config.P, "home", tmp_path)
    mgr = mcp.Manager()
    monkeypatch.setattr(mcp, "MANAGER", mgr)
    script = tmp_path / "faux_serveur.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    yield {"dir": tmp_path, "script": script, "mgr": mgr}
    mgr.close_all()


def _add_fake(h, approval="ask"):
    return mcp.save_server("faux", {"command": sys.executable, "args": [str(h["script"])], "env": {"TOKEN": TOKEN}, "approval": approval})


def test_import_separates_and_masks_secrets(home):
    added = mcp.import_config(json.dumps({"mcpServers": {"Mon serveur!": {"command": "npx", "args": ["-y", "pkg"], "env": {"API_KEY": TOKEN}},
                                                         "distant": {"url": "https://exemple.com/mcp", "headers": {"Authorization": "Bearer " + TOKEN}}}}))
    assert added == ["Mon-serveur", "distant"]
    raw = (home["dir"] / "mcp.json").read_text(encoding="utf-8")
    assert TOKEN not in raw  # aucun secret dans la configuration
    assert json.loads((home["dir"] / "mcp-secrets.json").read_text(encoding="utf-8"))["mcp:Mon-serveur"]["env"]["API_KEY"] == TOKEN
    view = json.dumps(mcp.public_view(), ensure_ascii=False)
    assert TOKEN not in view and mcp.MASK in view
    # renvoyer le masque garde la valeur enregistrée
    mcp.save_server("Mon-serveur", {"command": "npx", "env": {"API_KEY": mcp.MASK}})
    assert mcp.load_secrets()["mcp:Mon-serveur"]["env"]["API_KEY"] == TOKEN
    c = mcp.load_config()["mcpServers"]
    assert c["distant"]["type"] == "http" and c["Mon-serveur"]["approval"] == "ask"


def test_bad_configs_are_refused(home):
    for e in ({"url": "file:///etc/passwd"}, {}, {"command": "x", "args": "pas une liste"}):
        with pytest.raises(mcp.MCPError):
            mcp.save_server("x", e)
    with pytest.raises(mcp.MCPError):
        mcp.import_config("{pas du json")
    with pytest.raises(mcp.MCPError):
        mcp.save_server("", {"command": "x"})


def test_stdio_list_call_redaction_and_restart(home):
    _add_fake(home)
    specs = mcp.MANAGER.tools_for("")
    names = [s["function"]["name"] for s in specs]
    assert names == ["mcp__faux__echo", "mcp__faux__supprimer", "mcp__faux__secret", "mcp__faux__planter"]
    assert specs[0]["function"]["parameters"]["required"] == ["texte"] and specs[0]["function"]["description"].startswith("[faux]")
    out, ev = mcp.MANAGER.call("mcp__faux__echo", {"texte": "bonjour"})
    assert out == "écho : bonjour" and ev["summary"].startswith("faux · echo")
    out, _ = mcp.MANAGER.call("mcp__faux__secret", {})
    assert TOKEN not in out and mcp.MASK in out  # un jeton renvoyé par le serveur est masqué
    out, _ = mcp.MANAGER.call("mcp__faux__supprimer", {"id": "1"})
    assert out.startswith("Erreur renvoyée par l'outil")
    time.sleep(0.3)
    log = (home["dir"] / "logs" / "mcp" / "mcp-faux.log").read_text(encoding="utf-8")
    assert "echo (texte) → ok" in log and TOKEN not in log and "bonjour" not in log
    # le serveur s'arrête : il est relancé au prochain appel
    mcp.MANAGER.call("mcp__faux__planter", {})
    out, _ = mcp.MANAGER.call("mcp__faux__echo", {"texte": "encore"})
    assert out == "écho : encore"


def test_approval_levels_and_disabled_tools(home):
    _add_fake(home, "ask")
    mcp.MANAGER.tools_for("")
    assert mcp.MANAGER.needs_approval("mcp__faux__echo")
    mcp.update_server("faux", approval="read")
    assert not mcp.MANAGER.needs_approval("mcp__faux__echo")  # lecture seule déclarée par le serveur
    assert mcp.MANAGER.needs_approval("mcp__faux__supprimer")
    p = mcp.MANAGER.preview("mcp__faux__supprimer", {"id": "42"})
    assert p["destructive"] and p["target"] == "faux · supprimer" and '"42"' in p["args"]
    mcp.update_server("faux", approval="all")
    assert not mcp.MANAGER.needs_approval("mcp__faux__supprimer")
    mcp.update_server("faux", tool="supprimer", enabled=False)
    assert "mcp__faux__supprimer" not in [s["function"]["name"] for s in mcp.MANAGER.tools_for("")]
    out, ev = mcp.MANAGER.call("mcp__faux__supprimer", {"id": "1"})
    assert ev.get("refused")
    mcp.update_server("faux", disabled=True)
    assert mcp.MANAGER.tools_for("") == []


def test_relevance_keeps_context_small(home):
    mcp.save_server("bureau", {"command": "inexistant"})
    tools = [{"name": f"outil_{i}", "description": "fait quelque chose", "inputSchema": {"type": "object", "properties": {}}} for i in range(30)]
    tools.append({"name": "previsions", "description": "Météo : prévisions pour une ville", "inputSchema": {"type": "object", "properties": {}}})
    mcp.MANAGER.tools["mcp:bureau"] = tools
    got = [s["function"]["name"] for s in mcp.MANAGER.tools_for("Quelle météo demain à Paris ?", limit=5)]
    assert len(got) == 5 and got[0] == "mcp__bureau__previsions"


def test_source_en_panne_pas_reessayee_a_chaque_message(home, monkeypatch):
    mcp.save_server("casse", {"command": "commande-qui-nexiste-pas-xyz"})
    essais = []
    vrai = mcp.MANAGER.refresh
    monkeypatch.setattr(mcp.MANAGER, "refresh", lambda *a: (essais.append(a), vrai(*a))[1])
    for _ in range(3):
        assert mcp.MANAGER.tools_for("") == []
    assert len(essais) == 1
    mcp.MANAGER.echecs["mcp:casse"] -= mcp.ECHEC_S + 1      # le délai passé, un nouvel essai
    mcp.MANAGER.tools_for("")
    assert len(essais) == 2
    mcp.MANAGER.forget("mcp", "casse")                      # réglages modifiés : essai immédiat
    mcp.MANAGER.tools_for("")
    assert len(essais) == 3


def test_failing_server_is_skipped_with_error(home):
    mcp.save_server("casse", {"command": "commande-qui-nexiste-pas-xyz"})
    assert mcp.MANAGER.tools_for("") == []
    src = mcp.public_view()["sources"][0]
    assert src["state"] == "erreur" and "Impossible de lancer" in src["error"]


class _HttpMCP(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        m = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _HttpMCP.seen.append((m.get("method"), self.headers.get("Mcp-Session-Id"), self.headers.get("Authorization")))
        if "id" not in m:
            self.send_response(202); self.end_headers(); return
        if m["method"] == "initialize":
            body = {"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "http"}}}
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Mcp-Session-Id", "sess-42"); self.end_headers()
            self.wfile.write(json.dumps(body).encode()); return
        if m["method"] == "tools/list":
            body = {"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [{"name": "heure", "description": "Donne l'heure", "inputSchema": {"type": "object", "properties": {}}}]}}
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps(body).encode()); return
        # tools/call : réponse en flux SSE, précédée d'une notification
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        self.wfile.write(b'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n\n')
        res = {"jsonrpc": "2.0", "id": m["id"], "result": {"content": [{"type": "text", "text": "il est midi"}]}}
        self.wfile.write(f"event: message\ndata: {json.dumps(res)}\n\n".encode())

    def do_DELETE(self):
        self.send_response(204); self.end_headers()


def _serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_streamable_http_transport(home):
    srv = _serve(_HttpMCP)
    try:
        mcp.save_server("horloge", {"url": f"http://127.0.0.1:{srv.server_port}/mcp", "headers": {"Authorization": "Bearer " + TOKEN}})
        assert [s["function"]["name"] for s in mcp.MANAGER.tools_for("")] == ["mcp__horloge__heure"]
        out, _ = mcp.MANAGER.call("mcp__horloge__heure", {})
        assert out == "il est midi"
        methods = [m for m, *_ in _HttpMCP.seen]
        assert methods[:3] == ["initialize", "notifications/initialized", "tools/list"]
        assert all(s == "sess-42" for _, s, _ in _HttpMCP.seen[1:]) and all(a == "Bearer " + TOKEN for *_, a in _HttpMCP.seen)
    finally:
        mcp.MANAGER.close_all(); srv.shutdown()


SPEC = {
    "openapi": "3.0.0", "info": {"title": "Inventaire"},
    "paths": {
        "/articles/{id}": {"get": {"operationId": "lireArticle", "summary": "Lit un article",
                                   "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}},
                                                  {"name": "details", "in": "query", "schema": {"type": "boolean"}},
                                                  {"name": "Authorization", "in": "header", "schema": {"type": "string"}}]}},
        "/articles": {"post": {"summary": "Crée un article", "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Article"}}}}}},
    },
    "components": {"schemas": {"Article": {"type": "object", "required": ["nom"], "properties": {"nom": {"type": "string"}, "parent": {"$ref": "#/components/schemas/Article"}}}}},
}


class _Api(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def _reply(self, code, obj):
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        _Api.seen.append(("GET", self.path, self.headers.get("Authorization")))
        self._reply(200, {"id": 7, "nom": "stylo"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Api.seen.append(("POST", self.path, body))
        self._reply(201, {"ok": True})


def test_openapi_source(home):
    srv = _serve(_Api)
    try:
        name = mcp.save_server("stock", {"spec": json.dumps(SPEC), "baseUrl": f"http://127.0.0.1:{srv.server_port}/v1", "headers": {"Authorization": "Bearer " + TOKEN}}, "openapi")
        assert name == "stock" and TOKEN not in (home["dir"] / "mcp.json").read_text(encoding="utf-8")
        specs = {s["function"]["name"]: s["function"] for s in mcp.MANAGER.tools_for("")}
        assert set(specs) == {"api__stock__lireArticle", "api__stock__post_articles"}
        lire = specs["api__stock__lireArticle"]["parameters"]
        assert "Authorization" not in lire["properties"] and lire["required"] == ["id"]  # l'authentification ne vient jamais du modèle
        body = specs["api__stock__post_articles"]["parameters"]["properties"]["body"]
        assert body["required"] == ["nom"] and "parent" in body["properties"]  # $ref résolu, récursion bornée
        # niveau par défaut d'une API : lecture seule sans demander
        assert not mcp.MANAGER.needs_approval("api__stock__lireArticle") and mcp.MANAGER.needs_approval("api__stock__post_articles")
        out, _ = mcp.MANAGER.call("api__stock__lireArticle", {"id": 7, "details": True})
        assert out.startswith("HTTP 200") and "stylo" in out
        assert _Api.seen[-1] == ("GET", "/v1/articles/7?details=true", "Bearer " + TOKEN)
        out, _ = mcp.MANAGER.call("api__stock__post_articles", {"body": {"nom": "gomme"}})
        assert out.startswith("HTTP 201") and _Api.seen[-1] == ("POST", "/v1/articles", {"nom": "gomme"})
        out, _ = mcp.MANAGER.call("api__stock__lireArticle", {})
        assert "paramètre de chemin manquant" in out
    finally:
        srv.shutdown()


def test_yaml_spec_and_missing_base(home):
    with pytest.raises(mcp.MCPError):
        mcp.save_server("x", {"spec": json.dumps({"paths": {}})}, "openapi")  # ni servers ni baseUrl
    yaml_spec = "openapi: 3.0.0\nservers:\n  - url: https://api.exemple.com\npaths:\n  /ping:\n    get:\n      summary: Ping\n"
    mcp.save_server("y", {"spec": yaml_spec}, "openapi")
    assert [s["function"]["name"] for s in mcp.MANAGER.tools_for("")] == ["api__y__get_ping"]


# ── Parcours complet : le modèle appelle un outil MCP, l'utilisateur accorde ou refuse ──
def test_agent_asks_before_connected_tool(tmp_path):
    sys.path.insert(0, str(Path(__file__).parent))
    import test_server as ts
    home = tmp_path / "home"; home.mkdir()
    model = home / "m.gguf"; model.write_bytes(b"GGUF")
    notes = tmp_path / "notes"; notes.mkdir()
    port, eport = ts.free_port(), ts.free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", ts.SETUP, str(ts.MOCK), str(model), str(port), str(eport), str(notes)], cwd=ts.ROOT, env=env, check=True)
    script = tmp_path / "faux.py"; script.write_text(FAKE_SERVER, encoding="utf-8")
    subprocess.run([sys.executable, "-c", "import sys; from seydam import mcp; mcp.save_server('faux', {'command': sys.executable, 'args': [sys.argv[1]], 'env': {'TOKEN': 'abc12345'}})",
                    str(script)], cwd=ts.ROOT, env=env, check=True)
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"], cwd=ts.ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    b = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{b}/api/status", timeout=2).json()["status"] == "ready":
                    break
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.5)
        view = httpx.get(f"{b}/api/mcp").json()
        assert view["sources"][0]["env"] == {"TOKEN": mcp.MASK}
        assert httpx.post(f"{b}/api/mcp/test", json={"kind": "mcp", "name": "faux"}).json()["count"] == 4

        def run(ok):
            evs = []
            with httpx.stream("POST", f"{b}/api/chat", json={"content": "Utilise l'outil connecté", "settings": {}}, timeout=60) as r:
                for line in r.iter_lines():
                    if line.startswith("data: "):
                        ev = json.loads(line[6:]); evs.append(ev)
                        if ev["type"] == "approval":
                            assert ev["name"] == "mcp__faux__echo" and ev["preview"]["target"] == "faux · echo"
                            httpx.post(f"{b}/api/approve", json={"id": ev["id"], "ok": ok})
            return evs

        evs = run(False)
        end = [e for e in evs if e["type"] == "tool_end"][0]
        assert end["name"] == "mcp__faux__echo" and end.get("refused")
        evs = run(True)
        end = [e for e in evs if e["type"] == "tool_end"][0]
        assert end["summary"].startswith("faux · echo") and "écho : bonjour" in end["stdout"]
        assert "Voici le résultat de l'outil" in "".join(e["text"] for e in evs if e["type"] == "delta")
        # niveau « tout autoriser » : plus de demande
        httpx.post(f"{b}/api/mcp/update", json={"kind": "mcp", "name": "faux", "approval": "all"})
        evs = run(True)
        assert not [e for e in evs if e["type"] == "approval"] and [e for e in evs if e["type"] == "tool_end"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _outil(source, nom, poids=0):
    return {"type": "function", "function": {"name": f"mcp__{source}__{nom}", "description": "x" * poids, "parameters": {"type": "object", "properties": {}}}}


def test_les_outils_relies_ne_partent_que_s_ils_servent():
    def conv(*textes, tools=()):
        return {"messages": [*({"role": "user", "content": t} for t in textes[:-1]), {"role": "assistant", "content": "ok", "tools": list(tools)}, {"role": "user", "content": textes[-1]}]}
    legers = [_outil("github", "a"), _outil("canva", "b")]
    assert mcp.trier(legers, conv("salut", "ça va ?")) == (legers, None)                          # peu de texte : joints d'office
    lourds = [_outil("github", f"g{i}", 900) for i in range(6)] + [_outil("compte-canva", "affiche", 900)]
    joints, porte = mcp.trier(lourds, conv("bonjour", "Explique la photosynthèse"))
    assert joints == [] and porte["function"]["parameters"]["properties"]["app"]["enum"] == ["canva", "github"]
    assert len(json.dumps(porte)) < 1000 and porte == mcp.trier(lourds, conv("autre", "chose"))[1]   # toujours la même : rien à relire
    joints, porte = mcp.trier(lourds, conv("Regarde mes projets GitHub", "et le dernier ?"))     # nommée plus haut : elle reste
    assert len(joints) == 6 and porte["function"]["parameters"]["properties"]["app"]["enum"] == ["canva"]
    joints, _ = mcp.trier(lourds, conv("a", "b", tools=[{"name": "mcp__compte-canva__affiche"}]))   # déjà servie dans la conversation
    assert [t["function"]["name"] for t in joints] == ["mcp__compte-canva__affiche"]


def test_le_modele_peut_demander_une_application(home, monkeypatch):
    from seydam import agent
    monkeypatch.setattr(mcp.MANAGER, "tools_for", lambda *a, **k: [_outil("github", "depots", 5000), _outil("canva", "affiche", 5000)])
    neufs = agent._outils_relies({"app": "github", "need": "mes dépôts"}, None, {"fonctions": {"connecteurs": False}})
    assert [t["function"]["name"] for t in neufs] == ["mcp__github__depots"]
