"""Outils connectés : client MCP (Model Context Protocol) et API HTTP décrites par OpenAPI.

Seydam AI peut piloter tout outil qui parle MCP (serveurs locaux lancés en ligne de commande, ou distants en HTTP),
et toute API décrite par une spécification OpenAPI. Les outils actifs sont proposés au modèle comme les outils intégrés,
préfixés par le nom de la source (« mcp__github__create_issue », « api__meteo__previsions »).

Sécurité
- Chaque source a un niveau d'accord : « ask » (toujours demander), « read » (lecture seule sans demander, le reste
  sur accord), « all » (tout autoriser). Par défaut : toujours demander.
- Les valeurs des variables d'environnement et des en-têtes (jetons, clés) sont rangées à part (mcp-secrets.json),
  jamais renvoyées à l'interface (masquées « •••• ») et retirées des journaux.
- Les journaux (logs/mcp/<source>.log) notent les appels (outil, durée, clés des arguments), pas les valeurs.

Configuration : ~/.seydam-ai/mcp.json, au format standard « mcpServers » (command/args/env, ou url/type/headers),
plus une section « openapi ». On peut y coller une configuration existante.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from pathlib import Path

from . import fichiers
from . import config

PROTOCOL = "2025-06-18"
MASK = "••••"
MAX_TOOLS = 12          # outils connectés envoyés au modèle par message (contexte de 32k des modèles locaux)
MAX_OUT = 12000         # caractères de résultat renvoyés au modèle
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
APPROVALS = ("ask", "read", "all")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
READ_VERBS = re.compile(r"^(get|list|read|search|find|fetch|query|describe|show|lookup|count|view|browse|inspect|stat|info|whoami|ping)", re.I)
WRITE_WORDS = re.compile(r"(create|update|delete|remove|write|set|send|post|put|patch|move|rename|exec|run|kill|drop|insert|upload|edit|add|merge|push|commit|close|open|start|stop|install)", re.I)


class MCPError(Exception):
    pass


# ── Configuration et secrets ──────────────────────────────────────────────────
def _cfg_path() -> Path:
    return config.P.home / "mcp.json"


def _secrets_path() -> Path:
    return config.P.home / "mcp-secrets.json"


def _specs_dir() -> Path:
    return config.P.home / "mcp-openapi"


def _logs_dir() -> Path:
    return config.P.home / "logs" / "mcp"


def _read_json(p: Path, default):
    try:
        return fichiers.lire_json(p)
    except (OSError, ValueError):
        return default


def _write_json(p: Path, data, private: bool = False) -> None:
    fichiers.ecrire(p, json.dumps(data, ensure_ascii=False, indent=1), sauvegarde=not private, prive=private)  # secrets : jamais de copie


def load_config() -> dict:
    c = _read_json(_cfg_path(), {})
    c.setdefault("mcpServers", {}); c.setdefault("openapi", {}); c.setdefault("maxTools", MAX_TOOLS)
    return c


def load_secrets() -> dict:
    return _read_json(_secrets_path(), {})


def safe_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_-]+", "-", unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()).strip("-_")[:32]
    if not n:
        raise MCPError("Nom de source invalide.")
    return n


def _split_secrets(entry: dict, old_secret: dict) -> tuple[dict, dict]:
    """Sépare les valeurs secrètes (env, headers) de la configuration. « •••• » garde la valeur déjà enregistrée."""
    entry, secret = dict(entry), {}
    for key in ("env", "headers"):
        vals = entry.get(key) or {}
        if not isinstance(vals, dict):
            raise MCPError(f"« {key} » doit être un objet clé → valeur.")
        kept = {}
        for k, v in vals.items():
            k = str(k)
            kept[k] = (old_secret.get(key) or {}).get(k, "") if v == MASK else str(v)
        if kept:
            secret[key] = kept
        entry[key] = {k: "" for k in kept}  # dans mcp.json : seulement les noms
        if not kept:
            entry.pop(key, None)
    return entry, secret


def _check_server(e: dict) -> dict:
    out = {}
    if e.get("url"):
        url = str(e["url"])
        if not re.match(r"^https?://", url, re.I):
            raise MCPError("L'adresse d'un serveur MCP distant doit commencer par http:// ou https://.")
        out["url"] = url
        t = str(e.get("type") or e.get("transport") or ("sse" if url.rstrip("/").endswith("/sse") else "http")).lower()
        out["type"] = "sse" if t == "sse" else "http"
    elif e.get("command"):
        out["command"] = str(e["command"])
        args = e.get("args") or []
        if not isinstance(args, list):
            raise MCPError("« args » doit être une liste.")
        out["args"] = [str(a) for a in args]
        if e.get("cwd"):
            out["cwd"] = str(e["cwd"])
    else:
        raise MCPError("Un serveur MCP a besoin d'une commande (« command ») ou d'une adresse (« url »).")
    for k in ("env", "headers"):
        if e.get(k):
            out[k] = e[k]
    out["disabled"] = bool(e.get("disabled", False))
    out["approval"] = e.get("approval") if e.get("approval") in APPROVALS else "ask"
    out["disabledTools"] = sorted({str(x) for x in e.get("disabledTools") or []})
    return out


def save_server(name: str, entry: dict, kind: str = "mcp") -> str:
    """Ajoute ou remplace une source (kind « mcp » ou « openapi »). Les secrets partent dans mcp-secrets.json."""
    name = safe_name(name)
    if name.startswith("compte-"):   # réservé aux comptes personnels (connecteurs.py)
        raise MCPError("Nom de source invalide.")
    c, s = load_config(), load_secrets()
    section = "mcpServers" if kind == "mcp" else "openapi"
    entry, secret = _split_secrets(entry, s.get(f"{kind}:{name}", {}))
    if kind == "mcp":
        entry = _check_server(entry)
    else:
        entry = _check_openapi(name, entry)
    c[section][name] = entry
    if secret:
        s[f"{kind}:{name}"] = secret
    else:
        s.pop(f"{kind}:{name}", None)
    _write_json(_secrets_path(), s, private=True)
    _write_json(_cfg_path(), c)
    MANAGER.forget(kind, name)
    return name


def remove_server(name: str, kind: str = "mcp") -> None:
    c, s = load_config(), load_secrets()
    c["mcpServers" if kind == "mcp" else "openapi"].pop(name, None)
    s.pop(f"{kind}:{name}", None)
    if kind == "openapi":
        (_specs_dir() / f"{name}.json").unlink(missing_ok=True)
    _write_json(_secrets_path(), s, private=True)
    _write_json(_cfg_path(), c)
    MANAGER.forget(kind, name)


def update_server(name: str, kind: str = "mcp", **changes) -> None:
    """Change l'activation, le niveau d'accord ou les outils désactivés d'une source, sans toucher aux secrets."""
    c = load_config()
    sec = c["mcpServers" if kind == "mcp" else "openapi"]
    if name not in sec:
        raise MCPError(f"Source inconnue : {name}")
    e = sec[name]
    if "disabled" in changes:
        e["disabled"] = bool(changes["disabled"])
    if changes.get("approval") in APPROVALS:
        e["approval"] = changes["approval"]
    if "tool" in changes:
        dis = set(e.get("disabledTools") or [])
        (dis.discard if changes.get("enabled", True) else dis.add)(str(changes["tool"]))
        e["disabledTools"] = sorted(dis)
    _write_json(_cfg_path(), c)
    MANAGER.forget(kind, name, keep_tools=True)


def import_config(text: str) -> list[str]:
    """Colle une configuration JSON : {"mcpServers": {...}} (format standard des applications d'IA et des éditeurs) ou un seul serveur nommé."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise MCPError(f"JSON invalide : {e}")
    if not isinstance(data, dict):
        raise MCPError("La configuration doit être un objet JSON.")
    servers = data.get("mcpServers") or data.get("servers") or (data if all(isinstance(v, dict) for v in data.values()) else None)
    if not servers:
        raise MCPError("Aucun serveur trouvé (clé « mcpServers » attendue).")
    added = []
    for n, e in servers.items():
        if isinstance(e, dict):
            added.append(save_server(n, e, "mcp"))
    return added


def public_view() -> dict:
    """Configuration pour l'interface : secrets masqués, état et outils connus de chaque source."""
    c = load_config()
    out = {"maxTools": c.get("maxTools", MAX_TOOLS), "sources": []}
    for kind, section in (("mcp", "mcpServers"), ("openapi", "openapi")):
        for name, e in c[section].items():
            pub = {k: v for k, v in e.items() if k not in ("env", "headers", "spec")}
            for k in ("env", "headers"):
                if e.get(k):
                    pub[k] = {x: MASK for x in e[k]}
            st = MANAGER.status.get(f"{kind}:{name}", {})
            tools = [{"name": t["name"], "description": (t.get("description") or "")[:200], "readOnly": _is_read_only(kind, t),
                      "enabled": t["name"] not in (e.get("disabledTools") or [])} for t in MANAGER.known_tools(kind, name)]
            out["sources"].append({"kind": kind, "name": name, **pub, "state": st.get("state", "inconnu"), "error": st.get("error"), "tools": tools})
    return out


# ── Journal sans secrets ──────────────────────────────────────────────────────
def _secret_values(kind: str, name: str) -> list[str]:
    s = load_secrets().get(f"{kind}:{name}", {})
    return [v for d in s.values() for v in d.values() if v and len(v) >= 4]


def _redact(text: str, secrets: list[str]) -> str:
    for v in secrets:
        text = text.replace(v, MASK)
    return text


def _log(kind: str, name: str, line: str, secrets: list[str] | None = None) -> None:
    try:
        d = _logs_dir(); d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{kind}-{name}.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + _redact(line.rstrip(), secrets or []) + "\n")
    except OSError:
        pass


# ── Transports MCP ────────────────────────────────────────────────────────────
class _Base:
    """Client JSON-RPC 2.0 MCP : initialize, puis tools/list, tools/call, resources/list, prompts/list."""

    def __init__(self, name: str, entry: dict, secret: dict, timeout: float = 60):
        self.name, self.entry, self.secret, self.timeout = name, entry, secret, timeout
        self.next_id, self.lock = 0, threading.Lock()
        self.server_info, self.capabilities = {}, {}

    def _id(self) -> int:
        with self.lock:
            self.next_id += 1
            return self.next_id

    def request(self, method: str, params: dict | None = None, timeout: float | None = None) -> dict:
        raise NotImplementedError

    def notify(self, method: str, params: dict | None = None) -> None:
        raise NotImplementedError

    def initialize(self) -> None:
        r = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "Seydam AI", "version": "1.0"}}, timeout=30)
        self.server_info, self.capabilities = r.get("serverInfo") or {}, r.get("capabilities") or {}
        self.notify("notifications/initialized")

    def list_tools(self) -> list[dict]:
        tools, cursor = [], None
        for _ in range(20):  # pagination
            r = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools += r.get("tools") or []
            cursor = r.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, tool: str, args: dict) -> dict:
        return self.request("tools/call", {"name": tool, "arguments": args or {}})

    def list_resources(self) -> list[dict]:
        return (self.request("resources/list", {}) or {}).get("resources") or [] if self.capabilities.get("resources") else []

    def list_prompts(self) -> list[dict]:
        return (self.request("prompts/list", {}) or {}).get("prompts") or [] if self.capabilities.get("prompts") else []

    def alive(self) -> bool:
        return True

    def close(self) -> None:
        pass


def _rpc_result(msg: dict) -> dict:
    if "error" in msg:
        e = msg["error"] or {}
        raise MCPError(f"{e.get('message') or 'erreur'} (code {e.get('code')})")
    return msg.get("result") or {}


class StdioClient(_Base):
    """Serveur MCP local : une commande lancée en sous-processus, messages JSON ligne par ligne sur stdin/stdout."""

    def __init__(self, name, entry, secret, timeout=60):
        super().__init__(name, entry, secret, timeout)
        cmd = entry["command"]
        exe = shutil.which(cmd) or cmd  # npx → npx.cmd sous Windows
        env = {**os.environ, **(secret.get("env") or {})}
        self.secrets = [v for v in (secret.get("env") or {}).values() if v and len(v) >= 4]
        self.waiting: dict[int, dict] = {}
        try:
            self.proc = subprocess.Popen([exe, *entry.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         cwd=entry.get("cwd") or None, env=env, creationflags=NO_WINDOW)
        except OSError as e:
            raise MCPError(f"Impossible de lancer « {cmd} » : {e}")
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()
        _log("mcp", name, f"démarré : {cmd} (pid {self.proc.pid})")

    def _read_out(self):
        for raw in self.proc.stdout:
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue  # le serveur écrit autre chose que du JSON-RPC : ignoré
            if isinstance(msg, dict) and "id" in msg and ("result" in msg or "error" in msg):
                w = self.waiting.get(msg["id"])
                if w:
                    w["msg"] = msg; w["event"].set()
            elif isinstance(msg, dict) and "id" in msg and "method" in msg:  # requête du serveur (ping, sampling…) : on répond
                res = {} if msg["method"] == "ping" else None
                reply = {"jsonrpc": "2.0", "id": msg["id"], **({"result": res} if res is not None else {"error": {"code": -32601, "message": "non pris en charge"}})}
                self._send(reply)
        for w in list(self.waiting.values()):  # processus terminé : on débloque les attentes
            w["event"].set()

    def _read_err(self):
        for raw in self.proc.stderr:
            _log("mcp", self.name, "stderr : " + raw.decode("utf-8", "replace"), self.secrets)

    def _send(self, msg: dict) -> None:
        try:
            self.proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")); self.proc.stdin.flush()
        except (OSError, ValueError) as e:
            raise MCPError(f"Le serveur « {self.name} » ne répond plus : {e}")

    def request(self, method, params=None, timeout=None):
        if not self.alive():
            raise MCPError(f"Le serveur « {self.name} » s'est arrêté (code {self.proc.returncode}).")
        rid = self._id()
        w = self.waiting[rid] = {"event": threading.Event(), "msg": None}
        try:
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, **({"params": params} if params is not None else {})})
            if not w["event"].wait(timeout or self.timeout):
                raise MCPError(f"Pas de réponse de « {self.name} » à {method} après {int(timeout or self.timeout)} s.")
            if w["msg"] is None:
                raise MCPError(f"Le serveur « {self.name} » s'est arrêté pendant {method}.")
            return _rpc_result(w["msg"])
        finally:
            self.waiting.pop(rid, None)

    def notify(self, method, params=None):
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})})

    def alive(self):
        return self.proc.poll() is None

    def close(self):
        if self.alive():
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.alive():
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
            else:
                self.proc.kill()
        _log("mcp", self.name, "arrêté")


def _sse_events(lines):
    """Découpe un flux SSE en événements (event, data)."""
    ev, data = "message", []
    for line in lines:
        if line == "":
            if data:
                yield ev, "\n".join(data)
            ev, data = "message", []
        elif line.startswith("event:"):
            ev = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    if data:
        yield ev, "\n".join(data)


class HttpClient(_Base):
    """Serveur MCP distant, transport « HTTP streamable » : chaque message est un POST ; la réponse est du JSON ou un flux SSE."""

    def __init__(self, name, entry, secret, timeout=60):
        import httpx
        super().__init__(name, entry, secret, timeout)
        self.url, self.session_id, self.version = entry["url"], None, None
        self.client = httpx.Client(timeout=httpx.Timeout(timeout, connect=10), headers=secret.get("headers") or {}, follow_redirects=False)

    def _headers(self):
        h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        if self.version:
            h["MCP-Protocol-Version"] = self.version
        return h

    def _post(self, msg: dict, timeout=None):
        import httpx
        try:
            with self.client.stream("POST", self.url, json=msg, headers=self._headers(), timeout=timeout or self.timeout) as r:
                if r.headers.get("mcp-session-id"):
                    self.session_id = r.headers["mcp-session-id"]
                if r.status_code in (202, 204):
                    return None
                if r.status_code >= 400:
                    body = r.read().decode("utf-8", "replace")[:300]
                    raise MCPError(f"« {self.name} » répond HTTP {r.status_code}" + (" : authentification requise ou refusée" if r.status_code in (401, 403) else f" : {body}"))
                ctype = r.headers.get("content-type", "")
                if "text/event-stream" in ctype:
                    for _, data in _sse_events(r.iter_lines()):
                        try:
                            m = json.loads(data)
                        except ValueError:
                            continue
                        if isinstance(m, dict) and m.get("id") == msg.get("id") and ("result" in m or "error" in m):
                            return m
                    raise MCPError(f"« {self.name} » a fermé le flux sans répondre.")
                return json.loads(r.read() or b"null")
        except httpx.HTTPError as e:
            raise MCPError(f"« {self.name} » injoignable : {e}")

    def request(self, method, params=None, timeout=None):
        m = self._post({"jsonrpc": "2.0", "id": self._id(), "method": method, **({"params": params} if params is not None else {})}, timeout)
        if not isinstance(m, dict):
            raise MCPError(f"Réponse vide de « {self.name} » à {method}.")
        res = _rpc_result(m)
        if method == "initialize":
            self.version = res.get("protocolVersion") or PROTOCOL
        return res

    def notify(self, method, params=None):
        self._post({"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})})

    def close(self):
        if self.session_id:
            try:
                self.client.delete(self.url, headers=self._headers(), timeout=5)
            except Exception:  # noqa: BLE001
                pass
        self.client.close()


class SseClient(_Base):
    """Ancien transport MCP « HTTP + SSE » : un flux GET reçoit les réponses ; les requêtes partent en POST vers l'adresse annoncée."""

    def __init__(self, name, entry, secret, timeout=60):
        import httpx
        super().__init__(name, entry, secret, timeout)
        self.client = httpx.Client(timeout=httpx.Timeout(None, connect=10), headers=secret.get("headers") or {})
        self.endpoint, self.ready, self.waiting, self.closed = None, threading.Event(), {}, False
        threading.Thread(target=self._listen, daemon=True).start()
        if not self.ready.wait(15) or not self.endpoint:
            self.close()
            raise MCPError(f"« {name} » n'a pas annoncé d'adresse de messages (transport SSE).")

    def _listen(self):
        from urllib.parse import urljoin
        try:
            with self.client.stream("GET", self.entry["url"], headers={"Accept": "text/event-stream"}) as r:
                for ev, data in _sse_events(r.iter_lines()):
                    if self.closed:
                        break
                    if ev == "endpoint":
                        self.endpoint = urljoin(self.entry["url"], data.strip()); self.ready.set()
                        continue
                    try:
                        m = json.loads(data)
                    except ValueError:
                        continue
                    w = self.waiting.get(m.get("id")) if isinstance(m, dict) else None
                    if w:
                        w["msg"] = m; w["event"].set()
        except Exception:  # noqa: BLE001 - flux coupé
            pass
        self.ready.set()
        for w in list(self.waiting.values()):
            w["event"].set()

    def request(self, method, params=None, timeout=None):
        rid = self._id()
        w = self.waiting[rid] = {"event": threading.Event(), "msg": None}
        try:
            r = self.client.post(self.endpoint, json={"jsonrpc": "2.0", "id": rid, "method": method, **({"params": params} if params is not None else {})}, timeout=30)
            if r.status_code >= 400:
                raise MCPError(f"« {self.name} » répond HTTP {r.status_code}")
            if not w["event"].wait(timeout or self.timeout) or w["msg"] is None:
                raise MCPError(f"Pas de réponse de « {self.name} » à {method}.")
            return _rpc_result(w["msg"])
        finally:
            self.waiting.pop(rid, None)

    def notify(self, method, params=None):
        self.client.post(self.endpoint, json={"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}, timeout=30)

    def alive(self):
        return not self.closed

    def close(self):
        self.closed = True
        self.client.close()


def connect(name: str, entry: dict, secret: dict, timeout: float = 60) -> _Base:
    cls = StdioClient if entry.get("command") else (SseClient if entry.get("type") == "sse" else HttpClient)
    c = cls(name, entry, secret, timeout)
    try:
        c.initialize()
    except Exception:
        c.close()
        raise
    return c


# ── OpenAPI : une API HTTP décrite → des outils appelables ─────────────────────
HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head")
KEEP_SCHEMA = ("type", "properties", "items", "required", "enum", "description", "format", "default", "minimum", "maximum",
               "anyOf", "oneOf", "allOf", "additionalProperties", "nullable", "minItems", "maxItems", "pattern")


def parse_spec(text: str) -> dict:
    text = text.strip()
    try:
        spec = json.loads(text)
    except ValueError:
        try:
            import yaml
        except ImportError:
            raise MCPError("Spécification illisible : fournis-la en JSON (ou installe PyYAML pour le YAML).")
        try:
            spec = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise MCPError(f"Spécification illisible : {e}")
    if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict):
        raise MCPError("Ce n'est pas une spécification OpenAPI (clé « paths » absente).")
    return spec


def _resolve(spec: dict, node, depth: int = 0, seen: tuple = ()):
    """Remplace les $ref locaux (#/components/...) et garde les clés utiles au modèle. Profondeur limitée (schémas récursifs)."""
    if isinstance(node, list):
        return [_resolve(spec, x, depth, seen) for x in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        ref = node["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in seen or depth > 6:
            return {"type": "object", "description": f"(voir {ref})"}
        target = spec
        for part in ref[2:].split("/"):
            target = (target or {}).get(part.replace("~1", "/").replace("~0", "~")) if isinstance(target, dict) else None
        return _resolve(spec, target or {}, depth + 1, seen + (ref,))
    out = {}
    for k, v in node.items():
        if k not in KEEP_SCHEMA:
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {pk: _resolve(spec, pv, depth + 1, seen) for pk, pv in v.items()}
        elif k in ("items", "additionalProperties") and isinstance(v, dict):
            out[k] = _resolve(spec, v, depth + 1, seen)
        elif k in ("anyOf", "oneOf", "allOf"):
            out[k] = [_resolve(spec, x, depth + 1, seen) for x in v]
        elif k == "description":
            out[k] = str(v)[:300]
        else:
            out[k] = v
    return out


def openapi_operations(spec: dict) -> list[dict]:
    """Liste des opérations sous forme d'outils MCP : {name, description, inputSchema, _method, _path, _params, _body}."""
    ops, used = [], set()
    for path, item in spec["paths"].items():
        if not isinstance(item, dict):
            continue
        common = item.get("parameters") or []
        for method in HTTP_METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            base = op.get("operationId") or f"{method}_{path}"
            name = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_")[:48] or method
            n, i = name, 2
            while n in used:
                n = f"{name}_{i}"; i += 1
            used.add(n)
            props, required, params = {}, [], []
            for p in common + (op.get("parameters") or []):
                p = _resolve(spec, p) if "$ref" in p else p
                if not isinstance(p, dict) or p.get("in") not in ("path", "query", "header") or not p.get("name"):
                    continue
                if p["in"] == "header" and p["name"].lower() in ("authorization", "cookie"):
                    continue  # l'authentification vient des en-têtes secrets de la source, jamais du modèle
                sch = _resolve(spec, p.get("schema") or {"type": "string"})
                if p.get("description"):
                    sch["description"] = str(p["description"])[:300]
                props[p["name"]] = sch
                params.append({"name": p["name"], "in": p["in"]})
                if p.get("required") or p["in"] == "path":
                    required.append(p["name"])
            body = None
            rb = op.get("requestBody")
            if isinstance(rb, dict):
                rb = _resolve(spec, rb) if "$ref" in rb else rb
                content = rb.get("content") or {}
                js = content.get("application/json") or next((v for k, v in content.items() if "json" in k), None)
                if js is not None:
                    props["body"] = _resolve(spec, js.get("schema") or {"type": "object"})
                    props["body"].setdefault("description", "Corps de la requête (JSON)")
                    body = "json"
                    if rb.get("required"):
                        required.append("body")
            desc = " — ".join(x for x in (op.get("summary"), op.get("description")) if x) or f"{method.upper()} {path}"
            ops.append({"name": n, "description": f"{method.upper()} {path} : {desc}"[:400],
                        "inputSchema": {"type": "object", "properties": props, **({"required": sorted(set(required))} if required else {})},
                        "annotations": {"readOnlyHint": method in ("get", "head")},
                        "_method": method, "_path": path, "_params": params, "_body": body})
    return ops


def _check_openapi(name: str, e: dict) -> dict:
    """Valide une source OpenAPI ; la spécification est rangée dans mcp-openapi/<nom>.json."""
    spec = e.get("spec")
    if isinstance(spec, str):
        spec = parse_spec(spec)
    if spec is not None:
        if not isinstance(spec, dict) or "paths" not in spec:
            raise MCPError("Spécification OpenAPI invalide.")
        _write_json(_specs_dir() / f"{name}.json", spec)
    elif not (_specs_dir() / f"{name}.json").exists():
        raise MCPError("Spécification OpenAPI manquante.")
    else:
        spec = _read_json(_specs_dir() / f"{name}.json", {})
    base = str(e.get("baseUrl") or next((s.get("url") for s in spec.get("servers") or [] if isinstance(s, dict)), "") or "")
    if not re.match(r"^https?://", base, re.I):
        raise MCPError("Adresse de base de l'API manquante ou invalide (http:// ou https://).")
    out = {"baseUrl": base.rstrip("/"), "title": str((spec.get("info") or {}).get("title") or name)[:80],
           "disabled": bool(e.get("disabled", False)), "approval": e.get("approval") if e.get("approval") in APPROVALS else "read",
           "disabledTools": sorted({str(x) for x in e.get("disabledTools") or []})}
    if e.get("headers"):
        out["headers"] = e["headers"]
    return out


def call_openapi(entry: dict, secret: dict, op: dict, args: dict, timeout: float = 30) -> tuple[str, bool]:
    import httpx
    from urllib.parse import quote
    args = dict(args or {})
    path, query, headers = op["_path"], {}, dict(secret.get("headers") or {})
    for p in op["_params"]:
        if p["name"] not in args:
            continue
        v = args.pop(p["name"])
        if p["in"] == "path":
            path = path.replace("{" + p["name"] + "}", quote(str(v), safe=""))
        elif p["in"] == "query":
            query[p["name"]] = v if not isinstance(v, (dict, list)) else json.dumps(v)
        else:
            headers[p["name"]] = str(v)
    if re.search(r"\{[^}]+\}", path):
        return f"Erreur : paramètre de chemin manquant dans {path}", True
    try:
        r = httpx.request(op["_method"].upper(), entry["baseUrl"] + path, params=query, headers=headers,
                          json=args.get("body") if op["_body"] == "json" and "body" in args else None, timeout=timeout, follow_redirects=False)
    except httpx.HTTPError as e:
        return f"Erreur : API injoignable ({e})", True
    text = r.text
    try:
        text = json.dumps(r.json(), ensure_ascii=False, indent=1)
    except ValueError:
        pass
    return f"HTTP {r.status_code}\n{text}", r.status_code >= 400


# ── Gestionnaire : connexions, outils proposés au modèle, appels ──────────────
def _words(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return {w[:6] for w in re.findall(r"[a-z0-9]{3,}", s.replace("_", " ").replace("-", " "))}


def _is_read_only(kind: str, tool: dict) -> bool:
    ann = tool.get("annotations") or {}
    if "readOnlyHint" in ann:
        return bool(ann["readOnlyHint"])
    name = tool.get("name") or ""
    return bool(READ_VERBS.match(name)) and not WRITE_WORDS.search(name[3:])


def _fname(kind: str, server: str, tool: str) -> str:
    n = f"{'mcp' if kind == 'mcp' else 'api'}__{server}__{re.sub(r'[^A-Za-z0-9_-]+', '_', tool)}"
    if len(n) > 64:
        n = n[:55] + "_" + hashlib.sha1(n.encode()).hexdigest()[:8]
    return n


def is_tool(name: str) -> bool:
    return name.startswith(("mcp__", "api__"))


ECHEC_S = 120.0   # une source en panne n'est pas réessayée avant ce délai (« Tester » dans les Réglages réessaie tout de suite)


class Manager:
    def __init__(self):
        self.clients: dict[str, _Base] = {}
        self.tools: dict[str, list[dict]] = {}   # "kind:nom" → outils (format MCP)
        self.status: dict[str, dict] = {}        # "kind:nom" → {state, error}
        self.index: dict[str, tuple] = {}        # nom de fonction → (kind, source, outil)
        self.lock = threading.RLock()
        self.echecs: dict[str, float] = {}       # "kind:nom" → moment du dernier échec (pas de nouvel essai à chaque message)

    # configuration et secrets : communs ici, ceux d'une personne dans connecteurs.Gerant
    def _config(self) -> dict:
        return load_config()

    def _secrets(self) -> dict:
        return load_secrets()

    def _cachees(self, kind: str, name: str) -> list[str]:
        s = self._secrets().get(f"{kind}:{name}", {})
        vals = [str(v) for sec in s.values() if isinstance(sec, dict) for v in sec.values()]
        return [x for v in vals for x in dict.fromkeys((v, v.removeprefix("Bearer "))) if len(x) >= 4]

    # connexions
    def _client(self, name: str) -> _Base:
        key = f"mcp:{name}"
        with self.lock:
            c = self.clients.get(key)
            if c and c.alive():
                return c
            entry = self._config()["mcpServers"].get(name)
            if not entry:
                raise MCPError(f"Serveur MCP inconnu : {name}")
            secret = self._secrets().get(key, {})
            try:
                c = connect(name, entry, secret)
            except MCPError as e:
                self.status[key] = {"state": "erreur", "error": str(e)}
                _log("mcp", name, f"échec de connexion : {e}", self._cachees("mcp", name))
                raise
            self.clients[key] = c
            self.status[key] = {"state": "connecté", "error": None, "server": c.server_info}
            return c

    def forget(self, kind: str, name: str, keep_tools: bool = False) -> None:
        key = f"{kind}:{name}"
        with self.lock:
            c = self.clients.pop(key, None)
            if c:
                c.close()
            if not keep_tools:
                self.tools.pop(key, None); self.status.pop(key, None); self.echecs.pop(key, None)

    def close_all(self) -> None:
        with self.lock:
            for c in self.clients.values():
                c.close()
            self.clients.clear()

    def known_tools(self, kind: str, name: str) -> list[dict]:
        return self.tools.get(f"{kind}:{name}", [])

    def refresh(self, kind: str, name: str) -> list[dict]:
        """Connecte la source et relit ses outils (bouton « Tester » de l'interface, ou premier usage)."""
        key = f"{kind}:{name}"
        if kind == "mcp":
            had = key in self.clients
            try:
                tools = self._client(name).list_tools()
            except MCPError:
                if not had:
                    raise
                # serveur arrêté entre-temps : un redémarrage, une seule fois
                self.forget("mcp", name, keep_tools=True)
                tools = self._client(name).list_tools()
        else:
            spec = _read_json(_specs_dir() / f"{name}.json", None)
            if not spec:
                self.status[key] = {"state": "erreur", "error": "spécification introuvable"}
                raise MCPError("Spécification OpenAPI introuvable.")
            tools = openapi_operations(spec)
            self.status[key] = {"state": "prêt", "error": None}
        self.tools[key] = [t for t in tools if isinstance(t, dict) and t.get("name")]
        self.echecs.pop(key, None)
        return self.tools[key]

    def _essayer(self, kind: str, name: str) -> None:
        """Premier usage d'une source. En panne : laissée de côté ECHEC_S secondes, pour ne pas ralentir chaque message."""
        key = f"{kind}:{name}"
        if time.monotonic() - self.echecs.get(key, -ECHEC_S) < ECHEC_S:
            return
        try:
            self.refresh(kind, name)
        except MCPError:   # visible dans les Réglages, le message part sans elle
            self.echecs[key] = time.monotonic()

    def prechauffer(self) -> None:
        """Connecte les sources activées en arrière-plan, au démarrage : le premier message ne les attend pas."""
        c = self._config()
        for kind, section in (("mcp", "mcpServers"), ("openapi", "openapi")):
            for name, e in c[section].items():
                if not e.get("disabled") and f"{kind}:{name}" not in self.tools:
                    threading.Thread(target=self._essayer, args=(kind, name), daemon=True, name=f"outils-{name}").start()

    # outils proposés au modèle
    def tools_for(self, text: str = "", limit: int | None = None) -> list[dict]:
        c = self._config()
        limit = int(limit or c.get("maxTools") or MAX_TOOLS)
        cands = []  # (score, ordre, spec)
        order = 0
        for kind, section in (("mcp", "mcpServers"), ("openapi", "openapi")):
            for name, e in c[section].items():
                if e.get("disabled"):
                    continue
                key = f"{kind}:{name}"
                if key not in self.tools:
                    self._essayer(kind, name)
                    if key not in self.tools:
                        continue
                dis = set(e.get("disabledTools") or [])
                for t in self.tools.get(key, []):
                    if t["name"] in dis:
                        continue
                    fname = _fname(kind, name, t["name"])
                    self.index[fname] = (kind, name, t["name"])
                    desc = f"[{name}] " + (t.get("description") or t.get("title") or t["name"])
                    params = t.get("inputSchema") or {"type": "object", "properties": {}}
                    if params.get("type") != "object":
                        params = {"type": "object", "properties": {}}
                    spec = {"type": "function", "function": {"name": fname, "description": desc[:500], "parameters": params}}
                    order += 1
                    cands.append((0, order, spec, f"{name} {t['name']} {t.get('description') or ''}", name))
        if len(cands) <= limit:
            return [x[2] for x in cands]
        words = _words(text)
        scored = []
        for _, o, spec, blob, src in cands:
            s = len(words & _words(blob)) + (3 if src.lower().removeprefix("compte-") in text.lower() else 0)
            scored.append((-s, o, spec))
        scored.sort(key=lambda x: (x[0], x[1]))
        return [x[2] for x in scored[:limit]]

    def lookup(self, fname: str) -> tuple[str, str, str]:
        if fname not in self.index:
            self.tools_for("", limit=10 ** 6)  # reconstruit l'index (redémarrage du serveur entre deux tours)
        if fname not in self.index:
            raise MCPError(f"Outil connecté inconnu : {fname}")
        return self.index[fname]

    def _tool(self, kind, name, tool) -> dict:
        return next((t for t in self.tools.get(f"{kind}:{name}", []) if t["name"] == tool), {})

    def needs_approval(self, fname: str) -> bool:
        kind, name, tool = self.lookup(fname)
        e = self._config()["mcpServers" if kind == "mcp" else "openapi"].get(name) or {}
        level = e.get("approval") or "ask"
        if level == "all":
            return False
        if level == "read":
            return not _is_read_only(kind, self._tool(kind, name, tool))
        return True

    def preview(self, fname: str, args: dict) -> dict:
        kind, name, tool = self.lookup(fname)
        t = self._tool(kind, name, tool)
        ann = t.get("annotations") or {}
        return {"source": name, "kind": kind, "tool": tool, "target": f"{name} · {tool}", "description": (t.get("description") or "")[:300],
                "args": json.dumps(args or {}, ensure_ascii=False, indent=1)[:4000], "readOnly": _is_read_only(kind, t),
                "destructive": bool(ann.get("destructiveHint")) and not _is_read_only(kind, t)}

    def call(self, fname: str, args: dict) -> tuple[str, dict]:
        """Exécute l'outil (après accord) ; renvoie (texte pour le modèle, événement pour l'interface)."""
        try:
            kind, name, tool = self.lookup(fname)
        except MCPError as e:
            return f"Erreur : {e}", {"summary": str(e)}
        e = self._config()["mcpServers" if kind == "mcp" else "openapi"].get(name) or {}
        if e.get("disabled") or tool in (e.get("disabledTools") or []):
            return "Erreur : cet outil est désactivé dans les Réglages.", {"summary": "outil désactivé", "refused": True}
        secrets = self._cachees(kind, name)
        t0 = time.time()
        try:
            if kind == "mcp":
                try:
                    res = self._client(name).call_tool(tool, args or {})
                except MCPError:
                    c = self.clients.get(f"mcp:{name}")
                    proc = getattr(c, "proc", None)
                    if proc is not None:  # le processus peut mourir juste avant d'être vu comme arrêté
                        try:
                            proc.wait(timeout=1.5)
                        except Exception:  # noqa: BLE001
                            pass
                    if c and c.alive():
                        raise
                    self.forget("mcp", name, keep_tools=True)  # serveur tombé : un redémarrage
                    res = self._client(name).call_tool(tool, args or {})
                out, err = _content_text(res), bool(res.get("isError"))
            else:
                entry = e
                op = self._tool(kind, name, tool) or {}
                if not op:
                    self.refresh(kind, name); op = self._tool(kind, name, tool)
                out, err = call_openapi(entry, self._secrets().get(f"openapi:{name}", {}), op, args or {})
        except MCPError as ex:
            _log(kind, name, f"{tool} : échec ({ex})", secrets)
            return f"Erreur de l'outil connecté : {ex}", {"summary": f"erreur : {ex}"}
        out = _redact(out, secrets)  # un serveur qui renverrait un jeton ne le transmet ni au modèle ni à l'écran
        dt = time.time() - t0
        _log(kind, name, f"{tool} ({', '.join(sorted((args or {}).keys()))}) → {'erreur' if err else 'ok'} en {dt:.1f} s", secrets)
        if len(out) > MAX_OUT:
            out = out[:MAX_OUT] + f"\n… (résultat tronqué : {len(out)} caractères)"
        summary = f"{name} · {tool}" + (" : erreur" if err else f" · {dt:.1f} s")
        return ("Erreur renvoyée par l'outil : " if err else "") + out, {"summary": summary, "stdout": out[:4000], "mcp": True}


def _content_text(res: dict) -> str:
    """Résultat MCP → texte : contenus texte, ressources intégrées, images et données structurées résumées."""
    parts = []
    for c in res.get("content") or []:
        t = c.get("type")
        if t == "text":
            parts.append(c.get("text") or "")
        elif t == "image":
            parts.append(f"[image {c.get('mimeType', '')} renvoyée par l'outil]")
        elif t == "audio":
            parts.append(f"[audio {c.get('mimeType', '')} renvoyé par l'outil]")
        elif t == "resource":
            r = c.get("resource") or {}
            parts.append(r.get("text") or f"[ressource {r.get('uri', '')}]")
        elif t == "resource_link":
            parts.append(f"[lien de ressource : {c.get('uri', '')} {c.get('name', '')}]")
    if not parts and res.get("structuredContent") is not None:
        parts.append(json.dumps(res["structuredContent"], ensure_ascii=False, indent=1))
    return "\n".join(parts) or "(aucun contenu)"


MANAGER = Manager()

# Outils reliés : leurs définitions pèsent des milliers de jetons, relus par le moteur local dès qu'elles changent. Elles ne partent
# donc que si une application est nommée ou a déjà servi dans la conversation ; sinon, un seul petit outil permet de les demander.
POIDS_LIBRE = 4000     # caractères : en dessous, tout est joint d'office
PORTE = "connected_tools"


def _source(fname: str) -> str:
    p = fname.split("__")
    return p[1].lower().removeprefix("compte-") if len(p) > 2 else ""


def trier(outils: list[dict], conv: dict) -> tuple[list[dict], dict | None]:
    """(outils à joindre maintenant, outil « connected_tools » pour demander les autres ou None)."""
    if len(json.dumps(outils, ensure_ascii=False)) <= POIDS_LIBRE:
        return outils, None
    msgs = conv.get("messages") or []
    dit = " ".join(m.get("content") or "" for m in msgs if m.get("role") == "user" and isinstance(m.get("content"), str)).lower()
    servi = {_source(str(t.get("name") or "")) for m in msgs for t in m.get("tools") or [] if isinstance(t, dict)}
    sources = list(dict.fromkeys(_source(t["function"]["name"]) for t in outils))
    voulues = {s for s in sources if s in servi or re.search(rf"(?<!\w){re.escape(s)}(?!\w)", dit)}
    reste = sorted(s for s in sources if s not in voulues)
    return [t for t in outils if _source(t["function"]["name"]) in voulues], porte(reste) if reste else None


def porte(sources: list[str]) -> dict:
    return {"type": "function", "function": {"name": PORTE, "description":
            "Donne accès aux outils des applications reliées par l'utilisateur : " + ", ".join(sources) + ". À appeler seulement si la demande porte sur l'une d'elles ; "
            "ses outils deviennent alors utilisables à l'étape suivante.",
            "parameters": {"type": "object", "properties": {"app": {"type": "string", "enum": sources},
                                                            "need": {"type": "string", "description": "ce qu'il faut y faire, en quelques mots"}}, "required": ["app"]}}}


SYSTEM_HINT = ("Outils connectés : les outils dont le nom commence par mcp__<source>__ ou api__<source>__ agissent dans des applications "
               "externes choisies par l'utilisateur. N'en appelle un que si la demande le justifie ; l'utilisateur peut devoir donner son accord. "
               "Annonce clairement ce que tu as fait avec, et ne présente jamais comme fait ce qui a été refusé ou a échoué.")
