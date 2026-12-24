"""Fournisseurs de modèles distants (serveurs compatibles OpenAI, API externes) et mode serveur.

Un faux serveur compatible OpenAI (clé d'API obligatoire, /v1/models, flux SSE, appels d'outils, pannes) remplace les
serveurs de l'entreprise. Couvre : adresse et politique des API externes, découverte des modèles, clé jamais renvoyée ni
journalisée, mesure légère, choix automatique et routeur, discussion en flux avec outils sur un modèle distant, relais /v1,
repli sur un autre modèle quand le serveur tombe, et mode serveur (127.0.0.1 par défaut, refus d'exposer sans administrateur).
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

from seydam import auth, autopick, config, engine, providers, router  # noqa: E402

KEY = "cle-entreprise-tres-secrete-9876"


# ── Faux serveur compatible OpenAI ────────────────────────────────────────────
class FauxServeurCompatible:
    """Serveur compatible OpenAI minimal. mode : None (normal), "500" (erreur qui recopie l'en-tête reçu), "drop" (coupe)."""

    def __init__(self, models=("grand-modele-70b", "petit-code-8b", "text-embedding-3")):
        self.mode, self.seen, self.models = None, [], list(models)
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

            def _auth(self) -> bool:
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    self._json(401, {"error": {"message": "clé invalide"}})
                    return False
                return True

            def do_GET(self):
                if not self._auth():
                    return
                if self.path.rstrip("/") == "/v1/models":
                    return self._json(200, {"object": "list", "data": [{"id": m, "object": "model", "max_model_len": 65536} for m in fake.models]})
                self._json(404, {"error": "inconnu"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self._auth():
                    return
                fake.seen.append({"path": self.path, "body": body})
                if fake.mode == "500":
                    return self._json(500, {"error": "panne interne, en-tête reçu : " + self.headers.get("Authorization", "")})
                if fake.mode == "drop":
                    self.close_connection = True
                    self.connection.shutdown(2)
                    return
                msgs = body.get("messages") or []
                last = msgs[-1] if msgs else {}
                if not body.get("stream"):
                    return self._json(200, {"choices": [{"message": {"role": "assistant", "content": "Titre distant"}}],
                                            "usage": {"completion_tokens": 2}})
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                send = lambda o: (self.wfile.write(f"data: {json.dumps(o)}\n\n".encode()), self.wfile.flush())  # noqa: E731
                tools = {t["function"]["name"] for t in body.get("tools") or []}
                text = last.get("content") if isinstance(last.get("content"), str) else ""
                if last.get("role") == "user" and "graphique" in text and "run_python" in tools:
                    code = "print('distant', 6 * 7)"
                    send({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "t1", "type": "function",
                                                                              "function": {"name": "run_python", "arguments": json.dumps({"code": code})}}]}}]})
                    send({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]})
                else:
                    reply = "Résultat distant : " + str(last.get("content"))[:40] if last.get("role") == "tool" else "Réponse du serveur distant."
                    for i in range(0, len(reply), 6):
                        send({"choices": [{"index": 0, "delta": {"content": reply[i:i + 6]}}]})
                        time.sleep(0.005)
                    send({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"completion_tokens": 9}})
                self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()

        self.port = free_port()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.port}/v1"

    def stop(self):
        self.httpd.shutdown(); self.httpd.server_close()


@pytest.fixture
def fake():
    f = FauxServeurCompatible()
    yield f
    f.stop()


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Dossier Seydam jetable pour les tests dans ce processus (état, secrets, journaux)."""
    for k, v in (("home", tmp_path), ("state", tmp_path / "state.json"), ("logs", tmp_path / "logs"), ("library", tmp_path / "library")):
        monkeypatch.setattr(config.P, k, v)
    providers._DOWN.clear()
    yield tmp_path
    providers._DOWN.clear()


def _added(fake, kind="server", key=KEY):
    st = config.load()
    srv = providers.add(st, "GPU du service", fake.url, kind, key)
    config.save(st)
    return srv


# ── Adresse, politique, secrets ───────────────────────────────────────────────
def test_adresse_normalisee_et_refus():
    assert providers.normalize_url("http://gpu:8000") == "http://gpu:8000/v1"
    assert providers.normalize_url("http://gpu:11434/v1/") == "http://gpu:11434/v1"
    assert providers.normalize_url("https://h/passerelle/v1/chat/completions") == "https://h/passerelle/v1"
    for bad in ("gpu:8000", "ftp://gpu/v1", "http://"):
        with pytest.raises(providers.ProviderError, match="Adresse invalide"):
            providers.normalize_url(bad)
    with pytest.raises(providers.ProviderError, match="identifiants"):
        providers.normalize_url("http://moi:secret@gpu:8000/v1")
    with pytest.raises(providers.ProviderError, match="HTTPS"):
        providers.normalize_url("http://api.exemple.com/v1", "external")


def test_api_externe_refusee_par_defaut(home, fake):
    st = config.load()
    assert st["providers"]["allowExternal"] is False
    with pytest.raises(providers.ProviderError, match="API externes sont désactivées"):
        providers.add(st, "externe", "https://api.exemple.com/v1", "external", "x")
    providers.set_policy(st, True)
    srv = providers.add(st, "externe", "https://api.exemple.com/v1", "external", "cle-externe-1234")
    st["providers"]["servers"][-1]["models"] = [{"id": "m", "enabled": True, "roles": ["general"]}]
    assert providers.entries(st) and providers.usable(st, srv)
    providers.set_policy(st, False)  # retirée par l'administrateur : ses modèles ne sont plus proposés
    assert not providers.entries(st) and providers.lookup(st, providers.rid(srv["id"], "m")) == (None, None)
    # une API externe ne reçoit jamais les paramètres propres à llama.cpp ; un serveur de l'entreprise les garde s'ils servent
    body = {"messages": [], "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}
    assert "chat_template_kwargs" not in providers.sanitize(body, {"kind": "external"})
    assert providers.sanitize(body, {"kind": "server"})["chat_template_kwargs"] == {"enable_thinking": False}
    assert "chat_template_kwargs" not in providers.sanitize({"chat_template_kwargs": {}}, {"kind": "server"})


def test_decouverte_des_modeles_et_cle_masquee(home, fake):
    srv = _added(fake)
    r = providers.test(srv["id"])
    assert r["ok"] and r["models"] == ["grand-modele-70b", "petit-code-8b", "text-embedding-3"]
    st = config.load()
    ids = [e["id"] for e in providers.entries(st)]
    assert ids == ["@gpu-du-service/grand-modele-70b", "@gpu-du-service/petit-code-8b"]  # modèle d'embeddings écarté par défaut
    e = providers.entries(st)[0]
    assert e["ctx"] == 65536 and e["remote"] and e["meta"]["quality"] > 80  # taille lue dans le nom
    # la clé est rangée à part, jamais dans l'état ni dans la vue de l'interface
    assert KEY not in (home / "state.json").read_text(encoding="utf-8")
    assert KEY in (home / "providers-secrets.json").read_text(encoding="utf-8")
    pub = providers.public(st)
    assert KEY not in json.dumps(pub) and pub["servers"][0]["hasKey"] and pub["servers"][0]["key"] == providers.MASK
    assert providers.redact(f"Authorization: Bearer {KEY} !") == f"Authorization: Bearer {providers.MASK} !"
    # « •••• » garde la clé ; une chaîne vide la retire
    providers.update(st, srv["id"], apiKey=providers.MASK)
    assert providers.api_key(srv["id"]) == KEY
    providers.update(st, srv["id"], apiKey="")
    assert providers.api_key(srv["id"]) is None


def test_cle_refusee_et_erreur_sans_secret(home, fake):
    srv = _added(fake, key="mauvaise-cle-123456")
    r = providers.test(srv["id"])
    assert not r["ok"] and "Clé d'API refusée par GPU du service (HTTP 401)" in r["error"]
    st = config.load()
    providers.update(st, srv["id"], apiKey=KEY); config.save(st)
    assert providers.test(srv["id"])["ok"]
    fake.mode = "500"  # le serveur recopie l'en-tête d'autorisation dans son message d'erreur
    with pytest.raises(providers.ProviderError) as ei:
        providers.measure(srv["id"], "grand-modele-70b")
    assert "HTTP 500" in str(ei.value) and KEY not in str(ei.value) and providers.MASK in str(ei.value)


def test_injoignable_message_clair(home):
    st = config.load()
    srv = providers.add(st, "Éteint", f"http://127.0.0.1:{free_port()}/v1", "server", None)
    config.save(st)
    r = providers.test(srv["id"])
    assert not r["ok"] and r["error"].startswith("Serveur de modèles injoignable : Éteint (")
    from seydam import errors
    assert errors.classify(r["error"])[0] == "provider.unreachable"
    assert providers.is_down(srv["id"])


def test_mesure_legere_et_choix_automatique(home, fake):
    srv = _added(fake)
    providers.test(srv["id"])
    m = providers.measure(srv["id"], "petit-code-8b")
    assert m["ttft"] >= 0 and m["tps"] and m["tokens"] == 9
    sent = fake.seen[-1]["body"]
    assert sent["model"] == "petit-code-8b" and sent["stream"] is True
    st = config.load()
    providers.set_model(st, srv["id"], "petit-code-8b", roles=["code"])
    providers.update(st, srv["id"], autoPick=True)  # permis au choix automatique par l'administrateur
    ch = autopick.apply(st)
    # aucun modèle local : les modèles distants servent par défaut et pour le code
    assert ch["default"]["id"].startswith("@gpu-du-service/") and ch["roles"]["code"]["id"] == "@gpu-du-service/petit-code-8b"
    assert "serveur distant" in ch["roles"]["code"]["why"]
    # routeur : un modèle distant ne coûte aucun chargement, il peut être choisi pour une question de code
    sp, ld = providers.route_extra(st)
    local = {"id": "qwen3-8b", "name": "Qwen3 8B", "catalog": True}
    to, why = router.choose("corrige ce bug python", False, [local, *providers.entries(st)], "qwen3-8b", speeds=sp,
                            load_s={"qwen3-8b": 4, **ld}, preferred=autopick.preferred(st))
    assert to == "@gpu-du-service/petit-code-8b" and why == "question de code"


def test_ordre_de_repli(home, fake):
    srv = _added(fake)
    providers.test(srv["id"])
    st = config.load()
    st["models"] = [{"id": "local-a"}, {"id": "local-b"}]
    st["choice"] = {"default": {"id": "local-b"}}
    st2 = config.load()
    other = providers.add(st2, "Autre", fake.url, "server", KEY)
    config.save(st2)
    providers.test(other["id"])
    st["providers"] = config.load()["providers"]
    # un serveur que l'administrateur n'a pas permis au choix automatique ne sert jamais de repli
    assert not any(x.startswith("@autre/") for x in providers.fallback_order(st, "@gpu-du-service/grand-modele-70b", loaded_local="local-a"))
    providers.update(st, other["id"], autoPick=True)
    order = providers.fallback_order(st, "@gpu-du-service/grand-modele-70b", loaded_local="local-a")
    # le modèle local déjà chargé (immédiat), les autres serveurs distants, le modèle local par défaut, puis les autres ;
    # jamais le serveur en panne
    assert order == ["local-a", "@autre/grand-modele-70b", "@autre/petit-code-8b", "local-b"]


def test_choix_automatique_seulement_si_l_administrateur_l_active(home, fake):
    srv = _added(fake)
    providers.test(srv["id"])
    st = config.load()
    assert providers.server(st, srv["id"])["autoPick"] is False  # désactivé par défaut
    assert providers.public(st)["servers"][0]["autoPick"] is False
    providers.set_model(st, srv["id"], "petit-code-8b", roles=["code"])
    local = {"id": "qwen3-8b", "name": "Qwen3 8B", "catalog": True}
    # aucun modèle permis : le choix automatique ne retient aucun modèle distant (ni par défaut, ni par rôle)
    ch = autopick.apply(st)
    assert ch.get("default") is None and not ch["roles"]
    # routeur : une question de code ne bascule pas vers un serveur non permis
    sp, ld = providers.route_extra(st)
    to, _ = router.choose("corrige ce bug python", False, [local, *providers.auto_models(st, "qwen3-8b")], "qwen3-8b", speeds=sp, load_s={"qwen3-8b": 4, **ld}, preferred=autopick.preferred(st))
    assert to is None
    assert [m["id"] for m in providers.auto_models(st, "qwen3-8b")] == []  # aucun modèle local dans cet état, aucun distant permis
    # toujours choisissable à la main : modèle actif, choix manuel d'un rôle
    assert [m["id"] for m in providers.auto_models(st, "@gpu-du-service/grand-modele-70b")] == ["@gpu-du-service/grand-modele-70b"]
    autopick.set_manual(st, "code", "@gpu-du-service/petit-code-8b")
    assert st["choice"]["roles"]["code"]["id"] == "@gpu-du-service/petit-code-8b"
    assert "@gpu-du-service/petit-code-8b" in [m["id"] for m in providers.auto_models(st)]
    autopick.set_manual(st, "code", None)
    # l'administrateur l'active : les modèles du serveur entrent dans le choix automatique
    providers.update(st, srv["id"], autoPick=True)
    ch = autopick.apply(st)
    assert ch["default"]["id"].startswith("@gpu-du-service/") and ch["roles"]["code"]["id"] == "@gpu-du-service/petit-code-8b"
    to, why = router.choose("corrige ce bug python", False, [local, *providers.auto_models(st, "qwen3-8b")], "qwen3-8b", speeds=sp,
                            load_s={"qwen3-8b": 4, **ld}, preferred=autopick.preferred(st))
    assert to == "@gpu-du-service/petit-code-8b" and why == "question de code"


def test_commande_fournisseurs_choix_auto(home, fake, capsys):
    from types import SimpleNamespace
    from seydam.__main__ import providers_cmd
    srv = _added(fake)
    providers.test(srv["id"])
    a = SimpleNamespace(externes=None, retirer=None, arg=None, choix_auto=f"{srv['id']}=oui", cle_env=None, nom=None, externe=False, yes=True)
    st = config.load()
    providers_cmd(st, a)
    assert providers.server(config.load(), srv["id"])["autoPick"] is True
    assert (config.load().get("choice") or {}).get("default", {}).get("id", "").startswith("@gpu-du-service/")
    providers_cmd(config.load(), SimpleNamespace(**{**vars(a), "choix_auto": None}))
    assert "choix auto" in capsys.readouterr().out
    providers_cmd(config.load(), SimpleNamespace(**{**vars(a), "choix_auto": f"{srv['id']}=non"}))
    assert providers.server(config.load(), srv["id"])["autoPick"] is False
    for bad in ("peut-etre", f"{srv['id']}=peut-etre", "inconnu=oui"):
        with pytest.raises(RuntimeError):
            providers_cmd(config.load(), SimpleNamespace(**{**vars(a), "choix_auto": bad}))


def test_mention_locale_honnete(home, fake):
    st = config.load()
    assert providers.egress(st) == {"local": True, "allowExternal": False, "targets": []}
    # serveur sur cette machine (127.0.0.1) : rien ne quitte l'ordinateur
    srv = _added(fake)
    providers.test(srv["id"])
    st = config.load()
    assert providers.egress(st)["local"]
    # serveur de l'entreprise hors de cette machine, avec un modèle utilisable : les données en sortent
    other = providers.add(st, "GPU du siège", "http://gpu.entreprise.test:8000/v1")
    other["models"] = [{"id": "grand-70b", "enabled": True, "roles": ["general"]}]
    eg = providers.egress(st)
    assert not eg["local"] and eg["targets"] == [{"id": other["id"], "name": "GPU du siège", "kind": "server", "auto": False, "machine": False}]
    assert "gpu.entreprise.test" not in json.dumps(eg)  # jamais l'adresse
    # modèle désactivé, puis serveur désactivé : plus rien ne sort
    other["models"][0]["enabled"] = False
    assert providers.egress(st)["local"]
    other["models"][0]["enabled"] = True
    providers.update(st, other["id"], enabled=False)
    assert providers.egress(st)["local"]
    # API externes autorisées : la mention « 100 % local » disparaît, même sans API externe configurée
    providers.set_policy(st, True)
    assert providers.egress(st) == {"local": False, "allowExternal": True, "targets": []}


def test_requete_vers_le_bon_fournisseur(home, fake):
    srv = _added(fake)
    providers.test(srv["id"])
    url, hdr, body = providers.request({"remote": srv["id"], "upstream": "grand-modele-70b"}, {"messages": [], "chat_template_kwargs": {}})
    assert url == fake.url + "/chat/completions" and hdr == {"Authorization": f"Bearer {KEY}"}
    assert body["model"] == "grand-modele-70b" and "chat_template_kwargs" not in body
    assert providers.request(8091, {"x": 1}) == ("http://127.0.0.1:8091/v1/chat/completions", {}, {"x": 1})


# ── Mode serveur ──────────────────────────────────────────────────────────────
def test_moteur_local_lie_a_127():
    eng = {"flags": ["--jinja"], "flashTakesValue": True}
    plan = {"ctx": 4096, "ngl": 99, "threads": 4, "batch": 512, "ubatch": 512, "model": {"id": "m"}}
    a = engine.server_args(eng, plan, "m.gguf", 8091)
    assert a[a.index("--host") + 1] == "127.0.0.1"


def test_serve_lie_127_par_defaut_et_proxy(home, monkeypatch):
    from seydam import ecoute
    monkeypatch.setattr(ecoute, "occupant", lambda port: None)      # un vrai Seydam peut tourner sur cette machine
    from seydam import server, voice_web
    calls = []
    monkeypatch.setattr(server, "_ecouter", lambda **kw: calls.append(kw))
    monkeypatch.setattr(server.RT, "launch", lambda mid: True)
    monkeypatch.setattr(server.RT, "shutdown", lambda: None)
    monkeypatch.setattr(voice_web, "warm_import", lambda: None)
    monkeypatch.setattr(auth, "LISTEN", {"host": "127.0.0.1", "proxy": False})
    st = config.load()
    st["engine"] = {"server": "x", "backend": "cpu"}
    st["models"] = [{"id": "m", "name": "M", "quant": "Q4", "path": "m.gguf", "fileBytes": 1}]
    config.save(st)
    server.serve(open_browser=False)
    assert calls[-1]["host"] == "127.0.0.1" and "ssl_certfile" not in calls[-1] and "proxy_headers" not in calls[-1]
    assert auth.solo_user("127.0.0.1") is not None  # cet ordinateur seulement : connexion automatique
    # exposé (réseau ou proxy inverse) sans compte administrateur : refus de démarrer
    for kw in ({"host": "0.0.0.0"}, {"proxy": True}):
        with pytest.raises(RuntimeError, match="Accès réseau refusé"):
            server.serve(open_browser=False, **kw)
    auth.create_user("admin", "Un-mot-de-passe-solide-42", "admin")
    server.serve(open_browser=False, proxy=True)
    assert calls[-1]["host"] == "127.0.0.1" and calls[-1]["proxy_headers"] is True and "ssl_certfile" not in calls[-1]
    # derrière un proxy, toutes les requêtes viennent de 127.0.0.1 : la connexion automatique est coupée
    assert auth.exposed() and auth.solo_user("127.0.0.1") is None


def test_serve_expose_refuse_sans_admin_en_ligne_de_commande(tmp_path):
    env = {**os.environ, "SEYDAM_HOME": str(tmp_path), "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}
    for extra in (["--host", "0.0.0.0"], ["--lan"], ["--proxy"]):
        p = subprocess.run([sys.executable, "-m", "seydam", "serve", "--no-browser", *extra], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert p.returncode == 1 and "Accès réseau refusé" in p.stderr, (extra, p.stderr)


# ── Parcours complet : vrai serveur Seydam, moteur local factice et serveur distant factice ─────────────────
@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    remote = FauxServeurCompatible()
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
    yield {"base": base, "home": home, "remote": remote}
    proc.kill()
    remote.stop()


def chat(base, content):
    ev = []
    body = {"content": content, "attachments": [], "settings": {"temperature": 0, "maxTokens": 256, "autoModel": False}}
    with httpx.stream("POST", f"{base}/api/chat", json=body, timeout=90) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev.append(json.loads(line[6:]))
    return ev


def of(ev, t):
    return [e for e in ev if e["type"] == t]


def test_parcours_ajout_et_discussion_distante(stack):
    base, remote = stack["base"], stack["remote"]
    # ajout par l'interface : test de connexion, modèles découverts
    r = httpx.post(f"{base}/api/providers", json={"name": "GPU", "url": remote.url, "kind": "server", "apiKey": KEY}, timeout=30).json()
    assert r["test"]["ok"] and r["servers"][0]["hasKey"] and KEY not in json.dumps(r)
    ext = httpx.post(f"{base}/api/providers", json={"name": "Ext", "url": "https://api.exemple.com/v1", "kind": "external"}, timeout=30)
    assert ext.status_code == 400 and ext.json()["code"] == "provider.external_disabled"
    s = httpx.get(f"{base}/api/status").json()
    rem = [m for m in s["models"] if m.get("remote")]
    assert {m["id"] for m in rem} == {"@gpu/grand-modele-70b", "@gpu/petit-code-8b"} and KEY not in json.dumps(s)
    # passage sur le modèle distant : rien n'est chargé sur cette machine
    r = httpx.post(f"{base}/api/model", json={"id": "@gpu/grand-modele-70b"}, timeout=30).json()
    assert r["ok"], r
    s = httpx.get(f"{base}/api/status").json()
    assert s["model"]["id"] == "@gpu/grand-modele-70b" and s["model"]["remote"] and s["status"] == "ready"
    # discussion en flux
    ev = chat(base, "Bonjour")
    text = "".join(e["text"] for e in of(ev, "delta"))
    assert text == "Réponse du serveur distant." and of(ev, "done")[0]["timings"]["predicted_n"] == 9
    sent = [x for x in remote.seen if x["body"].get("stream") and x["body"]["messages"][-1].get("content", "").startswith("Bonjour\n\n[2")][-1]["body"]
    assert sent["model"] == "grand-modele-70b" and sent["messages"][0]["role"] == "system"
    # appel d'outil (code Python exécuté ici), puis réponse finale du serveur distant
    ev = chat(base, "Fais un graphique")
    end = of(ev, "tool_end")[0]
    assert end["name"] == "run_python" and "distant 42" in end["stdout"]
    assert "Résultat distant" in "".join(e["text"] for e in of(ev, "delta"))
    # relais /v1 : « model »: "@gpu/…" part vers le serveur distant avec sa clé ; /v1/models liste les modèles distants
    j = httpx.post(f"{base}/v1/chat/completions", json={"model": "@gpu/petit-code-8b", "messages": [{"role": "user", "content": "x"}]}, timeout=30).json()
    relayed = [x for x in remote.seen if not x["body"].get("stream")][-1]["body"]
    assert j["choices"][0]["message"]["content"] == "Titre distant" and relayed["model"] == "petit-code-8b"
    ids = [m["id"] for m in httpx.get(f"{base}/v1/models", timeout=10).json()["data"]]
    assert "@gpu/grand-modele-70b" in ids
    # la clé n'est écrite dans aucun journal ni dans l'état
    for f in stack["home"].rglob("*"):
        if f.is_file() and f.name != "providers-secrets.json" and f.suffix in (".log", ".json", ".jsonl", ".txt", ""):
            assert KEY not in f.read_text(encoding="utf-8", errors="replace"), f


def test_repli_quand_le_serveur_distant_tombe(stack):
    base, remote = stack["base"], stack["remote"]
    if httpx.get(f"{base}/api/status").json()["model"]["id"] != "@gpu/grand-modele-70b":
        assert httpx.post(f"{base}/api/model", json={"id": "@gpu/grand-modele-70b"}, timeout=30).json()["ok"]
    remote.mode = "drop"  # le serveur coupe chaque connexion
    ev = chat(base, "Bonjour")
    ends = [e for e in of(ev, "tool_end") if e["name"] == "switch_model"]
    assert ends and "repli" in ends[-1]["summary"], ev
    assert of(ev, "model")[-1]["id"] == "qwen3-8b" and of(ev, "delta") and not of(ev, "error")
    s = httpx.get(f"{base}/api/status").json()
    assert s["model"]["id"] == "qwen3-8b" and s["status"] == "ready"
    # revenir sur le serveur distant pendant la panne : refus clair, le modèle local reste actif
    remote.mode = None
    remote.stop()
    r = httpx.post(f"{base}/api/model", json={"id": "@gpu/grand-modele-70b"}, timeout=60).json()
    assert not r["ok"] and r["error"].startswith("Serveur de modèles injoignable : GPU")
    assert httpx.get(f"{base}/api/status").json()["model"]["id"] == "qwen3-8b"
