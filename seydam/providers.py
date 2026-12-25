"""Fournisseurs de modèles : moteur local (llama.cpp), serveurs de l'entreprise compatibles OpenAI, API externes.

Seydam parle à tous ses modèles avec la même API compatible OpenAI (/v1/chat/completions, flux SSE, appels d'outils) :
seuls l'adresse de base, l'en-tête d'autorisation et le champ « model » changent. Trois sortes de fournisseurs :

- « local » : le moteur llama.cpp de cette machine (server.Runtime), lié à 127.0.0.1 ; rien ne change pour lui ;
- « server » : n'importe quel serveur de l'entreprise qui expose l'API compatible OpenAI (llama.cpp server, vLLM, SGLang,
  TGI, LM Studio, Ollama via /v1…) : adresse de base, clé d'API facultative, modèles découverts via GET /v1/models ;
- « external » : une API commerciale compatible OpenAI, hors de l'entreprise. Désactivée par défaut : un administrateur
  doit l'autoriser explicitement (Réglages → Fournisseurs de modèles), car les conversations quittent alors l'entreprise.

Les modèles distants s'ajoutent aux modèles installés (rôles, menu des modèles) avec un identifiant
« @<fournisseur>/<modèle> ». Le choix automatique (modèle par défaut, rôles, routeur, repli) ne retient un modèle distant
que si l'administrateur l'a permis pour son serveur (« autoPick », désactivé par défaut) : sinon les conversations ne
partent vers ce serveur que sur un choix explicite. Un modèle distant reste toujours choisissable à la main. Un modèle distant ne déclenche jamais de chargement local ni de mesure du GPU : sa vitesse
est mesurée par une courte requête (délai avant le premier mot, tokens par seconde).

Secrets : la clé d'API est rangée à part (providers-secrets.json, lecture réservée au compte), jamais renvoyée à
l'interface (« •••• ») et retirée des messages d'erreur et des journaux.

Configuration : state["providers"] = {"allowExternal": bool, "servers": [...]}, voir config.DEFAULT.
Chaque serveur : {"id", "name", "kind", "url", "enabled", "autoPick", "timeout", "models", "measured", "status", "added"}.
"""
from __future__ import annotations

import json
import math
import re
import socket
import threading
import time
import unicodedata
from urllib.parse import urlsplit, urlunsplit

import httpx

from . import config

MASK = "••••"
KINDS = ("server", "external")
PREFIX = "@"                 # identifiant d'un modèle distant : @<fournisseur>/<modèle>
DEFAULT_CTX = 32768          # contexte supposé quand le serveur ne l'annonce pas
CTX_EXTERNE = 128000         # idem pour une API externe : ces modèles lisent de longs textes
DEFAULT_TPS = 25.0           # vitesse supposée tant qu'aucune mesure n'existe (le choix automatique la marque « estimée »)
DEFAULT_QUALITY = 60.0       # qualité supposée d'un modèle distant dont la taille n'apparaît pas dans le nom
# API externe : la taille n'est pas annoncée, mais la gamme se lit dans le nom (mots entiers) → (qualité, tokens/s supposés)
GAMMES = ((re.compile(r"(?:^|[-_. ])(lite|mini|nano|small|instant)(?:$|[-_. ])", re.I), 74.0, 120.0),
          (re.compile(r"(?:^|[-_. ])(flash|turbo|fast|medium)(?:$|[-_. ])", re.I), 82.0, 80.0),
          (re.compile(r"(?:^|[-_. ])(pro|large|max|ultra|plus)(?:$|[-_. ])", re.I), 88.0, 40.0))
# réflexion coupée sur une API externe : valeurs de « reasoning_effort » essayées dans l'ordre, selon ce que le modèle accepte
EFFORTS = ("none", "low", None)
_EFFORT: dict[tuple[str, str], int] = {}
CONNECT_S = 5.0              # délai de connexion : un serveur arrêté est détecté vite
LIST_TIMEOUT_S = 10.0        # lecture de /v1/models et test de connexion
DOWN_TTL_S = 20.0            # un serveur qui vient d'échouer est évité pendant ce délai (repli immédiat)
NOT_CHAT = re.compile(r"embed|rerank|whisper|tts|speech|transcri|moderation|dall|image|clip\b|lyria|robotics|computer-use|deep-research|native-audio|-live\b|\baqa$", re.I)
# champs propres à llama.cpp / vLLM, refusés par certaines API commerciales (« paramètre inconnu ») : retirés pour elles
NON_STANDARD = ("chat_template_kwargs", "cache_prompt", "n_probs", "timings_per_token", "id_slot", "samplers")


class ProviderError(Exception):
    """Erreur montrée à l'utilisateur (message en français, reconnu par errors.MESSAGES pour la traduction)."""


# ── Secrets ───────────────────────────────────────────────────────────────────
def _secrets_path():
    return config.P.home / "providers-secrets.json"


def _secrets() -> dict:
    try:
        return json.loads(_secrets_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_secrets(s: dict) -> None:
    from .mcp import _write_json  # même écriture privée (fichier temporaire, droits 0600) que les secrets des outils connectés
    _write_json(_secrets_path(), s, private=True)


def api_key(pid: str) -> str | None:
    return (_secrets().get(pid) or {}).get("apiKey") or None


def _set_key(pid: str, key: str | None) -> None:
    s = _secrets()
    if key:
        s[pid] = {"apiKey": key}
    else:
        s.pop(pid, None)
    _save_secrets(s)


def redact(text, extra: list[str] | None = None) -> str:
    """Retire toutes les clés connues (et `extra`) d'un texte destiné à l'interface ou à un journal."""
    text = str(text or "")
    keys = [v.get("apiKey") for v in _secrets().values() if isinstance(v, dict)] + list(extra or [])
    for k in sorted({k for k in keys if k and len(k) >= 4}, key=len, reverse=True):
        text = text.replace(k, MASK)
    return re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1" + MASK, text)


# ── Configuration ─────────────────────────────────────────────────────────────
def conf(state: dict) -> dict:
    p = state.setdefault("providers", {})
    p.setdefault("allowExternal", False)
    p.setdefault("servers", [])
    return p


def servers(state: dict) -> list[dict]:
    return conf(state)["servers"]


def server(state: dict, pid: str) -> dict | None:
    return next((s for s in servers(state) if s["id"] == pid), None)


def usable(state: dict, srv: dict | None) -> bool:
    """Serveur activé ; une API externe ne sert que si l'administrateur les autorise."""
    return bool(srv and srv.get("enabled", True) and (srv.get("kind") != "external" or conf(state)["allowExternal"]))


def auto_ok(srv: dict | None) -> bool:
    """Le choix automatique peut-il retenir les modèles de ce serveur ? Seulement si l'administrateur l'a activé."""
    return bool(srv and srv.get("autoPick", False))


LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "0:0:0:0:0:0:0:1")


def on_this_machine(srv: dict) -> bool:
    """Le serveur tourne-t-il sur cette machine (adresse de bouclage) ? Ses conversations ne quittent alors pas l'ordinateur."""
    h = (urlsplit(srv.get("url") or "").hostname or "").lower()
    return h in LOCAL_HOSTS or h.startswith("127.") or h.endswith(".localhost")


def egress(state: dict) -> dict:
    """Où partent réellement les données ? {"local": bool, "allowExternal": bool, "targets": [{"id", "name", "kind"}]}.
    « local » n'est vrai que si aucune API externe n'est autorisée ET qu'aucun modèle distant hors de cette machine
    n'est utilisable (serveur activé, autorisé, avec au moins un modèle activé)."""
    p = conf(state)
    targets = [{"id": s["id"], "name": s["name"], "kind": s["kind"], "auto": auto_ok(s), "machine": bool(s.get("machine"))} for s in servers(state)
               if usable(state, s) and not on_this_machine(s) and any(m.get("enabled", True) for m in s.get("models") or [])]
    return {"local": not p["allowExternal"] and not targets, "allowExternal": bool(p["allowExternal"]), "targets": targets}


def normalize_url(url: str, kind: str = "server") -> str:
    """Adresse de base de l'API (…/v1). « http://hote:8000 » devient « http://hote:8000/v1 » ; un chemin donné est gardé."""
    u = urlsplit((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ProviderError("Adresse invalide : http(s)://hôte[:port][/v1] attendu.")
    if u.username or u.password:
        raise ProviderError("Ne mets pas d'identifiants dans l'adresse : utilise le champ « clé d'API ».")
    if kind == "external" and u.scheme != "https":
        raise ProviderError("Une API externe doit être jointe en HTTPS.")
    path = u.path.rstrip("/")
    for tail in ("/chat/completions", "/models"):  # adresse complète d'un point d'accès collée par erreur
        if path.endswith(tail):
            path = path[: -len(tail)]
    return urlunsplit((u.scheme, u.netloc, path or "/v1", "", ""))


def _slug(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9-]+", "-", unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()).strip("-")[:24] or "serveur"
    pid, i = base, 2
    while pid in taken:
        pid, i = f"{base}-{i}", i + 1
    return pid


def add(state: dict, name: str, url: str, kind: str = "server", key: str | None = None) -> dict:
    """Ajoute un fournisseur (sans le contacter). Une API externe exige l'autorisation de l'administrateur."""
    if kind not in KINDS:
        raise ProviderError("Sorte de fournisseur inconnue.")
    if kind == "external" and not conf(state)["allowExternal"]:
        raise ProviderError("Les API externes sont désactivées. Un administrateur peut les autoriser (Réglages → Fournisseurs de modèles).")
    base = normalize_url(url, kind)
    name = (name or "").strip()[:60] or (urlsplit(base).hostname or "serveur")
    srv = {"id": _slug(name, {s["id"] for s in servers(state)}), "name": name, "kind": kind, "url": base, "enabled": True,
           "autoPick": False, "timeout": 300, "models": [], "measured": {}, "status": {"state": "untested"}, "added": time.time()}
    servers(state).append(srv)
    _set_key(srv["id"], (key or "").strip() or None)
    return srv


def update(state: dict, pid: str, **ch) -> dict:
    """Change nom, adresse, activation, choix automatique, délai ou clé (« •••• » ou absente : clé gardée ; chaîne vide : clé retirée)."""
    srv = server(state, pid)
    if not srv:
        raise ProviderError("Fournisseur introuvable.")
    if "name" in ch and str(ch["name"] or "").strip():
        srv["name"] = str(ch["name"]).strip()[:60]
    if "url" in ch and ch["url"]:
        srv["url"] = normalize_url(ch["url"], srv["kind"])
        srv["status"] = {"state": "untested"}
    if "enabled" in ch:
        srv["enabled"] = bool(ch["enabled"])
    if "autoPick" in ch:
        srv["autoPick"] = bool(ch["autoPick"])
    if "timeout" in ch:
        srv["timeout"] = int(max(10, min(3600, float(ch["timeout"] or 300))))
    if "apiKey" in ch and ch["apiKey"] != MASK and ch["apiKey"] is not None:
        _set_key(pid, str(ch["apiKey"]).strip() or None)
    return srv


def set_model(state: dict, pid: str, model: str, **ch) -> dict:
    """Réglages d'un modèle distant : activé, rôles, vision, contexte."""
    from .router import ROLES
    srv = server(state, pid)
    m = next((x for x in (srv or {}).get("models") or [] if x["id"] == model), None)
    if not m:
        raise ProviderError("Fournisseur introuvable.")
    if "enabled" in ch:
        m["enabled"] = bool(ch["enabled"])
    if "roles" in ch:
        roles = [r for r in ch["roles"] or [] if r in ROLES]
        if not roles:
            raise ProviderError("au moins un rôle : general, code, reasoning ou vision")
        m["roles"] = roles
        m["vision"] = "vision" in roles
    if "ctx" in ch and ch["ctx"]:
        m["ctx"], m["ctxManual"] = int(max(1024, min(4_000_000, int(ch["ctx"])))), True
    return m


def remove(state: dict, pid: str) -> None:
    conf(state)["servers"] = [s for s in servers(state) if s["id"] != pid]
    _set_key(pid, None)
    _DOWN.pop(pid, None)


def set_policy(state: dict, allow_external: bool) -> dict:
    conf(state)["allowExternal"] = bool(allow_external)
    return conf(state)


# ── Modèles distants ──────────────────────────────────────────────────────────
def is_remote(mid) -> bool:
    return isinstance(mid, str) and mid.startswith(PREFIX)


def rid(pid: str, model: str) -> str:
    return f"{PREFIX}{pid}/{model}"


def split(mid: str) -> tuple[str, str]:
    pid, _, model = mid[len(PREFIX):].partition("/")
    return pid, model


def hint(model: str) -> str:
    """Nom court en minuscules (« Qwen/Qwen3-32B » → « qwen3-32b ») : sert à reconnaître la manière de raisonner du modèle."""
    return model.rsplit("/", 1)[-1].lower()


def guess_quality(model: str) -> float:
    """Qualité supposée d'après la taille lue dans le nom (« 32B », « 8x7b ») ; même échelle que le catalogue."""
    m = re.search(r"(?:(\d+)x)?(\d+(?:\.\d+)?)\s*b(?![a-z])", hint(model))
    if not m:
        return DEFAULT_QUALITY
    params = float(m.group(2)) * (int(m.group(1)) if m.group(1) else 1)
    return round(max(30.0, min(95.0, 30 + 11 * math.log2(max(params, 1) / 2))), 1)


def gamme(model: str) -> tuple[float, float] | None:
    """(qualité, tokens/s) supposés d'un modèle d'API externe d'après sa gamme ; None si le nom n'en dit rien."""
    return next(((q, v) for rx, q, v in GAMMES if rx.search(hint(model))), None)


def vitesse_supposee(srv: dict | None, model: str) -> float:
    g = gamme(model) if (srv or {}).get("kind") == "external" else None
    return g[1] if g else DEFAULT_TPS


def entry(srv: dict, m: dict) -> dict:
    """Modèle distant présenté comme un modèle installé (mêmes champs que ce que lisent routeur et choix automatique)."""
    roles = list(m.get("roles") or ["general"])
    if m.get("vision") and "vision" not in roles:
        roles.append("vision")
    qualite = guess_quality(m["id"])
    if srv.get("kind") == "external" and qualite == DEFAULT_QUALITY:
        qualite = (gamme(m["id"]) or (qualite,))[0]
    return {"id": rid(srv["id"], m["id"]), "name": f"{m['id'].removeprefix('models/')} · {srv['name']}", "remote": True, "provider": srv["id"],
            "providerName": srv["name"], "kind": srv["kind"], "upstream": m["id"], "roles": roles, "vision": bool(m.get("vision")),
            "ctx": int(m.get("ctx") or (CTX_EXTERNE if srv.get("kind") == "external" else DEFAULT_CTX)), "quant": srv["name"], "fileBytes": 0, "mmproj": None,
            "meta": {"quality": m.get("quality") or qualite}}


def entries(state: dict, auto: bool = False) -> list[dict]:
    """Modèles distants utilisables : serveur activé (et autorisé), modèle activé.
    auto=True : seulement ceux que le choix automatique peut retenir (serveur dont l'administrateur a activé « autoPick »)."""
    return [entry(s, m) for s in servers(state) if usable(state, s) and (not auto or auto_ok(s))
            for m in s.get("models") or [] if m.get("enabled", True) and not (s.get("kind") == "external" and NOT_CHAT.search(m["id"]))]


def all_models(state: dict) -> list[dict]:
    """Modèles installés sur cette machine, puis modèles distants."""
    return list(state.get("models") or []) + entries(state)


def auto_models(state: dict, keep: str | None = None) -> list[dict]:
    """Modèles parmi lesquels le choix automatique et le routeur peuvent choisir : modèles installés, modèles distants
    des serveurs permis au choix automatique, plus les modèles distants choisis à la main (modèle actif `keep`,
    choix manuels du modèle par défaut ou d'un rôle) : un choix explicite est toujours respecté.
    Une API externe n'est jamais prise d'office quand un modèle de cette machine existe : voir d_office()."""
    ch = state.get("choice") or {}
    manual = {c.get("id") for c in [ch.get("default"), *(ch.get("roles") or {}).values()] if c and c.get("manual")}
    manual.add(keep)
    return list(state.get("models") or []) + [e for e in entries(state) if e["id"] in manual or (auto_ok(server(state, e["provider"])) and d_office(state, e, keep) and not evite(state, e))]


def d_office(state: dict, e: dict, actuel: str | None = None) -> bool:
    """Ce modèle distant peut-il servir sans que la personne l'ait choisi ? Serveur du réseau : oui. API externe : seulement sans
    aucun modèle sur cette machine, ou si la personne utilise déjà ce même service."""
    return e.get("kind") != "external" or not state.get("models") or (is_remote(actuel) and split(actuel)[0] == e["provider"])


def lookup(state: dict, mid: str) -> tuple[dict | None, dict | None]:
    """(serveur, modèle) d'un identifiant distant utilisable, sinon (None, None)."""
    if not is_remote(mid):
        return None, None
    pid, model = split(mid)
    srv = server(state, pid)
    if not usable(state, srv):
        return None, None
    m = next((x for x in srv.get("models") or [] if x["id"] == model and x.get("enabled", True)), None)
    return (srv, m) if m else (None, None)


def measured(state: dict, mid: str) -> dict:
    pid, model = split(mid)
    return ((server(state, pid) or {}).get("measured") or {}).get(model) or {}


def metrics(state: dict, e: dict) -> dict:
    """Mesures d'un modèle distant pour le choix automatique : jamais de chargement, ni de débordement mémoire."""
    ms = measured(state, e["id"])
    return {"tps": float(ms.get("tps") or vitesse_supposee(server(state, e["provider"]), e["upstream"])), "measured": bool(ms.get("tps")), "loadS": None, "spill": False,
            "ttft": ms.get("ttft"), "remote": True}


def route_extra(state: dict) -> tuple[dict, dict]:
    """(vitesses, secondes de chargement) des modèles distants pour le routeur : aucun chargement (0,1 s)."""
    sp, ld = {}, {}
    for e in entries(state):
        sp[e["id"]] = measured(state, e["id"]).get("tps") or vitesse_supposee(server(state, e["provider"]), e["upstream"])
        ld[e["id"]] = 0.1
    return sp, ld


def card(state: dict, e: dict) -> dict:
    """Résumé d'un modèle distant pour le sélecteur de l'interface (mêmes champs que server._model_card)."""
    from .router import reasoning_kwargs
    ms = measured(state, e["id"])
    return {"id": e["id"], "name": e["name"], "quant": e["providerName"], "fileBytes": 0, "vision": e["vision"], "tuned": False,
            "tps": round(ms["tps"], 1) if ms.get("tps") else None, "ttft": ms.get("ttft"), "ctx": e["ctx"], "measured": bool(ms.get("tps")),
            "tags": [], "thinking": e["kind"] == "external" or bool(reasoning_kwargs(hint(e["upstream"]), True)), "roles": sorted(e["roles"]),
            "source": "remote", "remote": True, "provider": e["provider"], "kind": e["kind"], "external": True}


# ── Requêtes ──────────────────────────────────────────────────────────────────
def headers(srv: dict) -> dict:
    key = api_key(srv["id"])
    return {"Authorization": f"Bearer {key}"} if key else {}


_TLS: dict[str, object] = {}


def contexte_tls(pem: str):
    """Contexte TLS qui n'accepte que ce certificat, quels que soient le nom ou l'adresse utilisés (machine reliée)."""
    import ssl
    if pem not in _TLS:
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        c.minimum_version, c.check_hostname = ssl.TLSVersion.TLSv1_2, False
        c.verify_flags = ssl.VERIFY_X509_PARTIAL_CHAIN
        c.load_verify_locations(cadata=pem)
        _TLS[pem] = c
    return _TLS[pem]


def tls(x):
    """Paramètre `verify` de httpx pour un fournisseur ou un contexte d'exécution : certificat épinglé d'une machine reliée, sinon vérification ordinaire."""
    if isinstance(x, dict) and x.get("remote") and "url" not in x:
        x = server(config.load(), x["remote"])
    pem = ((x or {}).get("machine") or {}).get("cert") if isinstance(x, dict) else None
    return contexte_tls(pem) if pem else True


def reseau(x) -> dict:
    """Paramètres de httpx.AsyncClient pour joindre un modèle. Machine reliée : une machine débranchée ou en veille ne ferme pas la
    connexion ; le système la sonde donc pendant la réponse et signale la coupure en une vingtaine de secondes, sans presser un modèle lent."""
    v = tls(x)
    if v is True:
        return {"verify": True}
    opts = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    for noms, valeur in ((("TCP_KEEPIDLE", "TCP_KEEPALIVE"), 8), (("TCP_KEEPINTVL",), 4), (("TCP_KEEPCNT",), 3)):       # TCP_KEEPALIVE : nom sur Mac
        if n := next((n for n in noms if hasattr(socket, n)), None):
            opts.append((socket.IPPROTO_TCP, getattr(socket, n), valeur))
    return {"transport": httpx.AsyncHTTPTransport(verify=v, socket_options=opts)}


def sanitize(body: dict, srv: dict) -> dict:
    """Corps de requête accepté par le fournisseur : champs propres à llama.cpp retirés pour une API externe,
    paramètres de gabarit vides retirés partout."""
    b = dict(body)
    for k in NON_STANDARD:
        if k in b and (srv.get("kind") == "external" or not b[k]):
            b.pop(k)
    return b


def effort_refuse(target, sent: dict, status: int) -> bool:
    """L'API a refusé (400) la valeur de « reasoning_effort » : la suivante sera essayée, et retenue pour ce modèle."""
    if status != 400 or "reasoning_effort" not in sent or not isinstance(target, dict):
        return False
    k = (target.get("remote"), target.get("upstream"))
    i = EFFORTS.index(sent["reasoning_effort"]) if sent["reasoning_effort"] in EFFORTS else 0
    _EFFORT[k] = max(_EFFORT.get(k, 0), i + 1)
    return True


def request(target, body: dict, path: str = "chat/completions", state: dict | None = None, reflexion: bool | None = None) -> tuple[str, dict, dict]:
    """(url, en-têtes, corps) pour joindre le modèle de `target` : numéro de port du moteur local, ou contexte d'exécution
    (server.Runtime.ctx()) d'un modèle local ou distant. reflexion=False : une API externe est priée de répondre sans
    réfléchir d'abord (sinon elle le fait en silence, et la réponse attend)."""
    if isinstance(target, dict) and target.get("remote"):
        state = state or config.load()
        srv = server(state, target["remote"])
        if not srv:
            raise ProviderError("Fournisseur introuvable.")
        b = sanitize({**body, "model": target["upstream"]}, srv)
        if reflexion is False and srv.get("kind") == "external" and path == "chat/completions":
            effort = EFFORTS[min(_EFFORT.get((srv["id"], target["upstream"]), 0), len(EFFORTS) - 1)]
            if effort:
                b.setdefault("reasoning_effort", effort)
        # gouvernance : règle de sortie (refus clair sinon), masquage éventuel, envoi journalisé sans contenu.
        # Point de passage unique de tous les envois vers un modèle distant (voir gouvernance.py).
        from . import gouvernance
        b = gouvernance.sortie(state, srv, target, b)
        return f"{srv['url']}/{path.lstrip('/')}", headers(srv), b
    port = target["port"] if isinstance(target, dict) else int(target)
    return f"http://127.0.0.1:{port}/v1/{path.lstrip('/')}", {}, body


SILENCE_S = (45.0, 120.0)       # API externe muette : sans réflexion, avec réflexion


def timeout_for(target, reflexion: bool = True) -> httpx.Timeout:
    if isinstance(target, dict) and target.get("remote"):
        srv = server(config.load(), target["remote"]) or {}
        attente = float(srv.get("timeout") or 300)
        if srv.get("kind") == "external":
            attente = min(attente, SILENCE_S[bool(reflexion)])
        return httpx.Timeout(attente, connect=CONNECT_S)
    return httpx.Timeout(600, connect=10)


def error_text(srv: dict, status: int | None = None, detail: str = "") -> str:
    """Message d'erreur clair (reconnu par errors.MESSAGES pour la traduction), sans secret."""
    detail = redact(detail)[:300].strip() or "?"
    if status in (401, 403):
        return f"Clé d'API refusée par {srv['name']} (HTTP {status})."
    if status == 429 and re.search(r"quota|billing", detail, re.I):
        return f"Quota dépassé chez {srv['name']} pour ce modèle : choisis-en un autre ou réessaie plus tard."
    if status == 404:
        return f"Ce modèle n'est plus proposé par {srv['name']}."
    if status in (429, 503) and re.search(r"high demand|overload|unavailable|rate", detail, re.I):
        return f"Ce modèle est saturé chez {srv['name']} en ce moment."
    if status:
        return f"Le serveur de modèles {srv['name']} a répondu HTTP {status} : {detail}"
    return f"Serveur de modèles injoignable : {srv['name']} ({detail})"


def _describe(e: Exception) -> str:
    if isinstance(e, httpx.TimeoutException):
        return "délai dépassé"
    if isinstance(e, httpx.ConnectError):
        return "connexion refusée ou hôte introuvable"
    return type(e).__name__ + (f" : {e}" if str(e) else "")


RETRY_STATUS = (429, 502, 503, 504)


def _get(srv: dict, path: str, tries: int = 2) -> httpx.Response:
    """GET avec délais courts et une nouvelle tentative (coupure réseau, serveur surchargé)."""
    last: Exception | None = None
    for i in range(tries):
        try:
            r = httpx.get(f"{srv['url']}/{path}", headers=headers(srv), timeout=httpx.Timeout(LIST_TIMEOUT_S, connect=CONNECT_S),
                          follow_redirects=False, verify=tls(srv))
            if r.status_code in RETRY_STATUS and i + 1 < tries:
                time.sleep(0.5 * (i + 1)); continue
            return r
        except httpx.HTTPError as e:
            last = e
            if i + 1 < tries:
                time.sleep(0.5 * (i + 1))
    raise ProviderError(error_text(srv, None, _describe(last)))


def _ctx_of(item: dict) -> int | None:
    for v in (item.get("max_model_len"), item.get("context_length"), item.get("context_window"), item.get("max_context_length"),
              (item.get("meta") or {}).get("n_ctx"), (item.get("meta") or {}).get("n_ctx_train")):  # contexte réel avant celui d'entraînement
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
    return None


def fetch_models(srv: dict) -> list[dict]:
    """Modèles annoncés par GET /v1/models : [{"id", "ctx"}]."""
    r = _get(srv, "models")
    if r.status_code != 200:
        raise ProviderError(error_text(srv, r.status_code, r.text))
    try:
        data = r.json()
    except ValueError:
        raise ProviderError(error_text(srv, r.status_code, "réponse illisible (ce n'est pas une API compatible OpenAI ?)")) from None
    items = data.get("data") if isinstance(data, dict) else data
    if not isinstance(items, list):
        items = (data or {}).get("models") or [] if isinstance(data, dict) else []
    out = []
    for it in items:
        mid = (it.get("id") or it.get("model") or it.get("name")) if isinstance(it, dict) else None
        if isinstance(mid, str) and mid.strip():
            out.append({"id": mid.strip(), "ctx": _ctx_of(it)})
    return out


# ── État de joignabilité (repli rapide) ───────────────────────────────────────
_DOWN: dict[str, tuple[float, str, float]] = {}   # serveur ou modèle → (jusqu'à quand, raison, durée)
_LOCK = threading.Lock()


def mark_down(pid: str, why: str, duree: float = DOWN_TTL_S) -> None:
    with _LOCK:
        _DOWN[pid] = (time.time() + duree, why, duree)


def ecarter(mid: str, status: int, detail: str, why: str) -> None:
    """Ce modèle distant ne répond pas alors que son serveur, lui, répond. Saturé : évité une minute. Hors quota, retiré ou
    réservé à une autre offre : évité une heure (puis quatre, puis un jour s'il refuse encore), même après un redémarrage, et le
    choix automatique en prend un autre."""
    long = status == 404 or (status == 429 and re.search(r"quota|billing", detail, re.I))
    if not long:
        return mark_down(mid, why, 60.0)
    st, now = config.load(), time.time()
    ecartes = conf(st).setdefault("ecartes", {})
    avant = ecartes.get(mid) or {}
    n = int(avant.get("n") or 0) + 1 if now < float(avant.get("jusqua") or 0) + 86400 else 1
    duree = (3600.0, 14400.0, 86400.0)[min(n, 3) - 1]
    ecartes[mid] = {"jusqua": now + duree, "pourquoi": why, "n": n}
    mark_down(mid, why, duree)
    _apply_choice(st)
    config.save(st)


def restaurer(state: dict) -> None:
    """Au démarrage : les modèles encore hors quota le restent, sans perdre le premier message à le redécouvrir."""
    for mid, e in (conf(state).get("ecartes") or {}).items():
        reste = float((e or {}).get("jusqua") or 0) - time.time()
        if reste > 0:
            mark_down(mid, str(e.get("pourquoi") or ""), min(reste, 86400.0))


def mark_up(pid: str) -> None:
    with _LOCK:
        _DOWN.pop(pid, None)


def is_down(pid: str) -> str | None:
    """Raison de l'échec tant que le serveur (ou le modèle) est évité, sinon None."""
    with _LOCK:
        d = _DOWN.get(pid)
    return d[1] if d and time.time() < d[0] else None


def evite(state: dict, e: dict) -> bool:
    """Le choix automatique laisse ce modèle de côté : il ne répond pas, ou un modèle de la même gamme du même serveur est
    hors quota (les quotas vont par gamme ; essayer ses voisins un à un ferait attendre l'utilisateur à chaque fois)."""
    if is_down(e["id"]):
        return True
    g = gamme(e["upstream"]) if e.get("kind") == "external" else None
    return bool(g) and any(split(mid)[0] == e["provider"] and gamme(split(mid)[1]) == g and float((x or {}).get("jusqua") or 0) > time.time()
                           for mid, x in (conf(state).get("ecartes") or {}).items())


def reachable(state: dict, pid: str) -> tuple[bool, str | None]:
    """Contacte le serveur (GET /v1/models) : (joignable, message d'erreur)."""
    srv = server(state, pid)
    if not srv:
        return False, "Fournisseur introuvable."
    try:
        r = _get(srv, "models")
    except ProviderError as e:
        mark_down(pid, str(e))
        return False, str(e)
    if r.status_code != 200:
        msg = error_text(srv, r.status_code, r.text)
        if r.status_code >= 500 or r.status_code in (401, 403):
            mark_down(pid, msg)
            return False, msg
    mark_up(pid)
    return True, None


# ── Test et mesure (lisent puis réécrivent l'état : les appels réseau se font hors de toute écriture) ─────────
def test(pid: str) -> dict:
    """Teste la connexion et met à jour la liste des modèles (réglages des modèles déjà connus conservés)."""
    st = config.load()
    srv = server(st, pid)
    if not srv:
        raise ProviderError("Fournisseur introuvable.")
    t0 = time.time()
    try:
        found = fetch_models(srv)
        err = None if found else f"Aucun modèle annoncé par {srv['name']} (/v1/models)."
    except ProviderError as e:
        found, err = None, str(e)
    st = config.load()
    srv = server(st, pid)
    if not srv:
        raise ProviderError("Fournisseur introuvable.")
    if found is not None:
        old = {m["id"]: m for m in srv.get("models") or []}
        srv["models"] = [{**{"roles": ["general"], "enabled": not NOT_CHAT.search(f["id"]), "vision": False}, **old.get(f["id"], {}),
                          "id": f["id"], **({"ctx": f["ctx"]} if f["ctx"] and not old.get(f["id"], {}).get("ctxManual") else {})}
                         for f in found]
    srv["status"] = {"state": "error" if err else "ok", "error": err, "date": time.time(), "ms": int((time.time() - t0) * 1000)}
    if err:
        mark_down(pid, err)
    else:
        mark_up(pid)
    _apply_choice(st)
    config.save(st)
    return {"ok": not err, "error": err, "models": [m["id"] for m in srv["models"]]}


MEASURE_PROMPT = "Décris en trois phrases simples le cycle de l'eau."


def measure(pid: str, model: str, max_tokens: int = 96) -> dict:
    """Courte mesure côté client : délai avant le premier mot (ttft) et tokens par seconde ensuite. Aucun GPU local utilisé."""
    st = config.load()
    srv = server(st, pid)
    if not srv or not any(m["id"] == model for m in srv.get("models") or []):
        raise ProviderError("Fournisseur introuvable.")
    # texte de mesure fixe, sans aucune donnée de l'utilisateur : étiquette « public » (journalisé comme une mesure)
    url, hdr, body = request({"remote": pid, "upstream": model, "gouv": {"label": "public", "source": "mesure", "uid": None}}, {
        "messages": [{"role": "user", "content": MEASURE_PROMPT}], "max_tokens": max_tokens, "temperature": 0.2, "stream": True,
        "chat_template_kwargs": {"enable_thinking": False}}, state=st, reflexion=False)
    t0, first, last, n, usage = time.time(), None, None, 0, None
    try:
        with httpx.stream("POST", url, headers=hdr, json=body, timeout=httpx.Timeout(120, connect=CONNECT_S), verify=tls(srv)) as r:
            if effort_refuse({"remote": pid, "upstream": model}, body, r.status_code):
                return measure(pid, model, max_tokens)
            if r.status_code != 200:
                raise ProviderError(error_text(srv, r.status_code, r.read().decode("utf-8", "replace")))
            for line in r.iter_lines():
                if not line.startswith("data: ") or line.strip() == "data: [DONE]":
                    continue
                try:
                    j = json.loads(line[6:])
                except ValueError:
                    continue
                usage = j.get("usage") or usage
                d = ((j.get("choices") or [{}])[0] or {}).get("delta") or {}
                if d.get("content") or d.get("reasoning_content") or d.get("reasoning"):
                    now = time.time()
                    first = first or now
                    last, n = now, n + 1
    except httpx.HTTPError as e:
        raise ProviderError(error_text(srv, None, _describe(e))) from None
    if not first:
        raise ProviderError(error_text(srv, 200, "réponse vide"))
    tokens = int((usage or {}).get("completion_tokens") or n)
    gen_s = max(last - first, 1e-3)
    res = {"ttft": round(first - t0, 2), "tps": round(max(tokens - 1, 1) / gen_s, 1) if tokens > 1 else None, "tokens": tokens, "date": time.time()}
    st = config.load()
    srv = server(st, pid)
    if srv:
        srv.setdefault("measured", {})[model] = res
        _apply_choice(st)
        config.save(st)
    return res


def _apply_choice(st: dict) -> None:
    try:
        from . import autopick
        autopick.apply(st)
    except Exception:  # noqa: BLE001 - le choix automatique ne doit jamais empêcher d'enregistrer un fournisseur
        pass


def measure_some(pid: str, limit: int = 3) -> None:
    """Après l'ajout d'un serveur de l'entreprise : mesure ses premiers modèles en arrière-plan (jamais une API externe,
    dont chaque requête peut être facturée)."""
    st = config.load()
    srv = server(st, pid)
    if not srv or srv["kind"] == "external":
        return
    for m in [m for m in srv.get("models") or [] if m.get("enabled", True)][:limit]:
        try:
            measure(pid, m["id"])
        except Exception:  # noqa: BLE001
            pass


# ── Repli ─────────────────────────────────────────────────────────────────────
def fallback_order(state: dict, failed: str, loaded_local: str | None = None) -> list[str]:
    """Modèles à essayer quand le serveur distant de `failed` ne répond plus : le modèle local déjà chargé (immédiat),
    les modèles des autres serveurs distants permis au choix automatique, puis les modèles locaux, du plus rapide à charger au plus
    lent (mesuré). Un serveur que l'administrateur n'a pas permis au choix automatique ne sert jamais de repli."""
    bad = split(failed)[0] if is_remote(failed) else None
    choice = ((state.get("choice") or {}).get("default") or {}).get("id")
    plans = state.get("plans") or {}  # aucun modèle local chargé : d'abord celui qui se charge le plus vite, la personne attend
    local = sorted((m["id"] for m in state.get("models") or []), key=lambda i: (plans.get(i) or {}).get("loadS") or 1e9)
    sature = bool(is_down(failed)) and not is_down(bad or "")   # ce modèle seul est saturé : le serveur, lui, répond
    libres = [e for e in entries(state, auto=True) if (e["provider"] != bad or sature) and not is_down(e["provider"]) and not is_down(e["id"])]
    voisins = sorted((e for e in libres if e["provider"] == bad), key=lambda e: -metrics(state, e)["tps"])
    remote = [e["id"] for e in libres if e["provider"] != bad]
    order = [e["id"] for e in voisins[:2]] + ([loaded_local] if loaded_local in local else []) + remote + ([choice] if choice in local and not any((plans.get(i) or {}).get("loadS") for i in local) else []) + local
    return [x for x in dict.fromkeys(order) if x and x != failed]


# ── Vue pour l'interface (aucun secret) ───────────────────────────────────────
def public(state: dict) -> dict:
    sec = _secrets()
    out = []
    for s in servers(state):
        st = s.get("status") or {}
        out.append({**{k: s.get(k) for k in ("id", "name", "kind", "url", "enabled", "timeout")}, "autoPick": auto_ok(s),
                    "hasKey": bool((sec.get(s["id"]) or {}).get("apiKey")), "key": MASK if (sec.get(s["id"]) or {}).get("apiKey") else "",
                    "usable": usable(state, s), "status": {**st, "error": redact(st.get("error")) if st.get("error") else None},
                    "down": is_down(s["id"]) is not None,
                    "models": [{"id": m["id"], "rid": rid(s["id"], m["id"]), "enabled": m.get("enabled", True), "roles": m.get("roles") or ["general"],
                                "vision": bool(m.get("vision")), "ctx": m.get("ctx"), **{k: (s.get("measured") or {}).get(m["id"], {}).get(k) for k in ("tps", "ttft", "date")}}
                               for m in s.get("models") or []]})
    return {"allowExternal": conf(state)["allowExternal"], "servers": out, "localModels": len(state.get("models") or []), "egress": egress(state)}
