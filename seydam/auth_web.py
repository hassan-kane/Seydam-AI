"""Couche web de l'authentification : garde ASGI (session, CSRF, rôles, en-têtes de sécurité), routes /api/auth,
page de connexion, certificat HTTPS pour l'accès réseau, et aides utilisées par le serveur (droits, partage, moteur occupé).
"""
from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import ipaddress
import json
import re
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import android, auth, config, errors, fonctions, iam, navigateur
from .auth import AuthError
from .config import P

UI = Path(__file__).parent / "ui"
COOKIE = "seydam_session"
MAX_BODY = 64 * 1024 * 1024
CURRENT: contextvars.ContextVar[dict | None] = contextvars.ContextVar("seydam_user", default=None)
SESSION: contextvars.ContextVar[dict | None] = contextvars.ContextVar("seydam_session", default=None)
PATH: contextvars.ContextVar[str] = contextvars.ContextVar("seydam_path", default="")
CLIENT: contextvars.ContextVar[str | None] = contextvars.ContextVar("seydam_ip", default=None)

PUBLIC = {"/login", "/favicon.ico", "/api/auth/state", "/api/auth/setup", "/api/auth/login", "/api/auth/login/2fa", "/api/auth/logout",
          "/api/auth/passkey/login/options", "/api/auth/passkey/login/verify", "/api/auth/register",
          "/api/auth/oidc/start", "/api/auth/oidc/callback", "/api/auth/ldap/login",
          "/api/auth/saml/metadata", "/api/auth/saml/start", "/api/auth/saml/acs", "/api/auth/saml/fin", "/api/connecteurs/retour",
          "/api/auth/oubli", "/api/auth/oubli/code", "/api/auth/oubli/mot-de-passe",  # code affiché sur l'ordinateur (recuperation.py)
          "/api/auth/telephone/info", "/api/auth/telephone/connexion",  # jeton du QR code à usage unique (voir telephone.py)
          "/manifest.webmanifest", "/sw.js"}
# /pret/ : machine reliée (machines.py), authentifiée par le code de liaison puis par son propre jeton, jamais par cookie
# /scim/v2/ : provisionnement, authentifié par son propre jeton porteur (voir scim.py), jamais par cookie
PUBLIC_PREFIX = ("/api/auth/invite/", "/ui/brand/", "/ui/fonts/", "/ui/locales/", "/scim/v2/", "/pret/")  # polices et traductions : page de connexion
PUBLIC_UI = {"/ui/login.js", "/ui/reseau.js", "/ui/webauthn.js", "/ui/style.css", "/ui/i18n.js"}
# Règles d'accès par chemin : (chemin, exact ?, méthodes, permissions — l'une suffit). La première règle qui correspond
# décide (les plus précises d'abord). Méthodes : None = toutes, WRITE = celles qui modifient. Tout le reste : compte connecté.
WRITE = "write"
RULES: list[tuple[str, bool, object, tuple[str, ...]]] = [
    ("/api/models/", False, None, ("modeles.admin",)),
    ("/api/hub/", False, None, ("modeles.admin",)),
    ("/api/conseiller", False, None, ("modeles.admin",)),
    # gouvernance : étiquettes visibles par tous ; celles des collections et projets, vérifiées par les routes (propriétaire
    # ou gouvernance.admin) ; journal des envois avec le journal d'audit ; politique réservée à gouvernance.admin
    ("/api/gouvernance/moi", True, None, ()),
    ("/api/gouvernance/espace", False, None, ()),
    ("/api/gouvernance/collections/", False, None, ()),
    ("/api/gouvernance/journal", False, None, ("audit.read",)),
    ("/api/gouvernance", False, None, ("gouvernance.admin",)),
    # pilotage : chacun voit l'état de ses quotas ; prix et quotas réservés à pilotage.admin
    ("/api/pilotage/moi", True, None, ()),
    ("/api/pilotage/reglages", True, WRITE, ("pilotage.admin",)),
    ("/api/pilotage", False, None, ("pilotage.read", "pilotage.admin")),
    # Sentinelle : lit des informations du système (réseau, comptes, services…) → propriétaires et administrateurs
    ("/api/sentinelle", False, None, ("sentinelle.use",)),
    ("/api/engine/", False, None, ("modeles.admin",)),
    ("/api/tune", False, None, ("modeles.admin",)),
    ("/api/choice", True, WRITE, ("modeles.admin",)),          # modèle par défaut de l'instance (le choix personnel : /api/me/models)
    ("/api/model", True, WRITE, ("modeles.choose",)),          # choix personnel du modèle (ne touche plus les autres comptes)
    ("/api/me/models", True, WRITE, ("modeles.choose",)),
    ("/api/docs/folders", False, None, ("savoirs.admin",)),
    ("/api/docs/reindex", False, None, ("savoirs.admin",)),
    ("/api/embedder/", False, None, ("savoirs.admin",)),
    ("/api/docs/upload", False, None, ("savoirs.write",)),
    ("/api/voice/install", False, None, ("reglages.admin",)),
    ("/api/learn/export", False, None, ("reglages.admin",)),
    ("/api/auth/admin/audit", False, None, ("audit.read",)),
    ("/api/auth/admin/network", False, None, ("reglages.admin",)),
    ("/api/auth/admin/", False, None, ("iam.admin",)),
    ("/api/iam/audit", False, None, ("audit.read",)),
    ("/api/iam/", False, None, ("iam.admin",)),
    ("/api/iam", True, None, ("iam.admin",)),
    ("/api/providers", False, None, ("fournisseurs.admin",)),
    ("/api/machines", False, None, ("fournisseurs.admin",)),
    ("/api/dehors", False, None, ("reglages.admin",)),         # tunnel ou VPN de la box : ouvre une porte sur la maison
    ("/api/kits", True, WRITE, ("reglages.admin",)),
    ("/api/capabilities", True, WRITE, ("reglages.admin",)),
    ("/api/settings", True, WRITE, ("reglages.admin",)),
    ("/api/recherche/", False, None, ("reglages.admin",)),     # moteur, clé et sources directes de la recherche web
    ("/api/charte", False, WRITE, ("reglages.admin",)),        # charte graphique : lue par tous, changée par un administrateur
    # outils connectés (MCP, OpenAPI) : lecture pour l'usage, toute modification (ajout, import, retrait, activation,
    # secrets, accords, test qui lance la commande d'un serveur MCP) réservée à outils.admin
    ("/api/mcp", False, WRITE, ("outils.admin",)),
    ("/api/mcp", False, None, ("outils.use", "outils.admin")),
    ("/api/terminal/", False, None, ("atelier.use",)),
    ("/api/navigateur/", False, None, ("atelier.use", "studio.use")),
    ("/api/android/installer", True, None, ("reglages.admin",)),
    ("/api/android", False, None, ("studio.use",)),
    ("/api/images/installer", True, None, ("reglages.admin",)),   # plusieurs Go sur la machine hôte
    ("/api/images", False, None, ("chat.use",)),
    ("/api/cours", False, None, ("chat.use",)),
    ("/api/labo/installer", True, None, ("reglages.admin",)),
    ("/api/labo/installer/", False, None, ("reglages.admin",)),
    ("/api/labo", False, None, ("chat.use",)),
    ("/api/video/installer", True, None, ("reglages.admin",)),
    ("/api/video", False, None, ("chat.use",)),
    ("/api/assistant", False, None, ("chat.use",)),
    ("/api/connecteurs", False, None, ("outils.use", "outils.admin")),
    ("/api/veille", False, None, ("reglages.admin",)),
    ("/api/maj", False, None, ("reglages.admin",)),
    ("/api/editeur", False, None, ("reglages.admin",)),
    ("/api/comparer", False, None, ("modeles.choose",)),
    ("/api/progres", False, None, ("savoirs.read",)),
    ("/api/workspace/", False, None, ("atelier.use", "studio.use")),
    ("/api/ide/", False, None, ("atelier.use", "studio.use")),   # éditeur : lit et écrit sur la machine hôte
    ("/api/approve", False, None, ("chat.use", "atelier.use", "studio.use")),  # seule la personne qui a demandé accorde (agent.resolve_approval)
    *((p, True, None, ("studio.use",)) for p in ("/api/studio/create", "/api/studio/validate", "/api/studio/back", "/api/studio/meta",
                                                 "/api/studio/checkpoint", "/api/studio/restore", "/api/studio/run", "/api/studio/stop")),
    ("/api/collections", False, None, ("savoirs.read",)),     # écritures : savoirs.write, vérifié par les routes
    ("/api/skills", False, None, ("savoirs.read",)),
    ("/api/knowledge", False, None, ("savoirs.read",)),
    ("/api/kit-packages", False, None, ("savoirs.read",)),
    ("/api/chat", True, WRITE, ("chat.use",)),
    ("/v1/", False, WRITE, ("chat.use",)),
]
STUDIO_WRITE = {"/api/studio/create", "/api/studio/validate", "/api/studio/back", "/api/studio/meta", "/api/studio/checkpoint",
                "/api/studio/restore", "/api/studio/run", "/api/studio/stop"}
SAFE = {"GET", "HEAD", "OPTIONS"}


# ── Aides pour le serveur ─────────────────────────────────────────────────────
def current() -> dict:
    """Utilisateur de la requête en cours (toujours défini derrière la garde)."""
    return CURRENT.get() or dict(auth.LOCAL)


def denial(perms: tuple[str, ...] | str) -> str:
    """Message de refus pour une permission manquante (codes stables dans errors.py)."""
    perms = (perms,) if isinstance(perms, str) else perms
    if all(p in iam.HOST_PERMS for p in perms):
        return "Ton compte n'a pas accès à la machine hôte (terminal, Atelier, Studio). Demande-le à un administrateur."
    if any(p in iam.ADMIN_PERMS for p in perms):
        return "Réservé aux administrateurs."
    return f"Ton compte n'a pas la permission « {perms[0]} ». Demande-la à un administrateur."


def can(perm: str) -> bool:
    """L'utilisateur de la requête en cours a-t-il cette permission ? (voir auth.can)"""
    return auth.can(current(), perm)


def require(*perms: str) -> dict:
    """Exige l'une des permissions données (403 sinon)."""
    u = current()
    if not any(auth.can(u, p) for p in perms):
        raise HTTPException(403, denial(perms))
    return u


def require_admin() -> dict:
    """Ancien contrôle « administrateur » : administration des utilisateurs et des accès (iam.admin)."""
    return require("iam.admin")


def require_host() -> dict:
    return require(*iam.HOST_PERMS)


def check_project(root, write: bool | None = None) -> str:
    """Droit sur un projet du Studio ; une action qui modifie ou exécute exige l'accès hôte et le droit d'édition."""
    u = current()
    write = PATH.get() in STUDIO_WRITE if write is None else write
    lvl = auth.project_access(str(root), u)
    if not lvl:
        raise HTTPException(403, "Ce projet n'est pas partagé avec toi.")
    if write and (lvl == "read" or not auth.can(u, "studio.use")):
        raise HTTPException(403, "Lecture seule : ce projet est partagé avec toi en lecture, ou ton compte n'a pas accès à la machine hôte.")
    if not auth.project_entry(str(root)) and not u.get("implicit"):
        auth.set_project(str(root), owner=u["id"])  # premier à l'ouvrir : propriétaire
    return lvl


def conv_access(c: dict | None, need: str = "read") -> dict:
    """Conversation visible (read) ou modifiable (edit) par l'utilisateur, sinon 404 (on ne révèle pas son existence)."""
    if not c:
        raise HTTPException(404)
    lvl = auth.access(c, current())
    if not lvl or (need == "edit" and lvl == "read") or (need == "owner" and lvl != "owner"):
        raise HTTPException(404 if not lvl else 403, "Conversation en lecture seule." if lvl else None)
    return c


def client_local() -> bool:
    """La personne est-elle devant l'ordinateur qui fait tourner Seydam ? (sinon : téléphone, autre poste, serveur)"""
    if auth.LISTEN.get("proxy"):
        return False
    ip = CLIENT.get()
    return not ip or auth.is_loopback(ip) or _adresse_d_ici(ip)  # sans adresse : appel interne, hors réseau


def _adresse_d_ici(ip: str) -> bool:
    """Adresse de cet ordinateur ? Le système n'accepte d'ouvrir un port que sur les siennes. Immédiat, rien n'est envoyé
    (chercher le nom de la machine peut bloquer plus de 30 s sur certains Mac)."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_DGRAM) as x:
            x.bind((ip, 0))
        return True
    except (OSError, ValueError):
        return False


def require_local(msg: str) -> None:
    """Action qui ouvre une fenêtre sur l'ordinateur de Seydam : sans intérêt, et gênante, depuis un autre appareil."""
    if not client_local():
        raise HTTPException(400, msg)


def owner_id() -> str | None:
    u = current()
    return None if u.get("implicit") else u["id"]


# Moteur partagé : qui génère en ce moment ?
_BUSY: dict[str, dict] = {}
_BUSY_LOCK = threading.Lock()


def busy_enter() -> str:
    u = current()
    k = f"{u['id']}:{time.time_ns()}"
    with _BUSY_LOCK:
        _BUSY[k] = {"uid": u["id"], "name": u.get("display") or u["name"], "since": time.time()}
    return k


def busy_exit(k: str) -> None:
    with _BUSY_LOCK:
        _BUSY.pop(k, None)


def status_extra() -> dict:
    u = current()
    with _BUSY_LOCK:
        others = sorted({b["name"] for b in _BUSY.values() if b["uid"] != u["id"]})
    return {"user": auth.public(u) | {"hostAccess": auth.host_access(u), "prefs": auth.get_prefs(u["id"])}, "busyBy": others, "clientLocal": client_local(),
            "org": {"name": (auth.load().get("org") or {}).get("name")},
            "auth": {"needsSetup": auth.needs_setup()}}


# ── Garde ASGI ────────────────────────────────────────────────────────────────
def _hdr(scope, name: bytes) -> str:
    for k, v in scope.get("headers") or []:
        if k == name:
            return v.decode("latin-1")
    return ""


def _cookies(scope) -> dict:
    out = {}
    for part in _hdr(scope, b"cookie").split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            out[k] = v
    return out


def _hostname(host: str) -> str:
    return urlsplit("//" + host).hostname or ""


def _allowed_host(host: str, par_tunnel: str | None = None) -> bool:
    """Contre le « DNS rebinding » : en local, seules les adresses de la boucle locale sont acceptées dans l'en-tête Host.
    Par le tunnel (tunnel.py), seule l'adresse de Seydam dans ce tunnel l'est."""
    if par_tunnel:
        return _hostname(host) == par_tunnel
    if auth.exposed():
        return True
    return auth.is_loopback(_hostname(host)) or _hostname(host) == "localhost"


def _same_origin(scope) -> bool:
    """CSRF : une requête qui modifie et qui porte un cookie doit venir de la même origine (Origin, sinon Referer)."""
    host = _hdr(scope, b"host")
    src = _hdr(scope, b"origin") or _hdr(scope, b"referer")
    if not src:
        return True  # pas d'en-tête : pas un navigateur (curl, script local) ; un navigateur envoie toujours Origin en cross-site
    if src == "null":
        return False
    return urlsplit(src).netloc == host


_CSP_CACHE: dict = {}


def _inline_hashes() -> str:
    """Empreintes des scripts en ligne de nos pages (thème appliqué avant l'affichage) : seuls eux sont autorisés."""
    out = []
    for f in (UI / "index.html", UI / "login.html"):
        try:
            m = f.stat().st_mtime
        except OSError:
            continue
        if _CSP_CACHE.get(f) and _CSP_CACHE[f][0] == m:
            out += _CSP_CACHE[f][1]
            continue
        hs = [f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'"
              for s in re.findall(r"<script>(.*?)</script>", f.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"), re.S)]  # le navigateur normalise les fins de ligne avant de hacher
        _CSP_CACHE[f] = (m, hs)
        out += hs
    return " ".join(out)


def _security_headers(scope, ctype: str) -> list[tuple[bytes, bytes]]:
    host = _hdr(scope, b"host")
    h = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"same-origin"), (b"x-frame-options", b"SAMEORIGIN"),
         (b"cross-origin-opener-policy", b"same-origin"),
         (b"permissions-policy", b"camera=(), geolocation=(), payment=(), usb=(), microphone=(self)")]
    if scope.get("scheme") == "https":
        h.append((b"strict-transport-security", b"max-age=31536000"))
    if scope.get("path", "").startswith("/api/plugins/app/"):      # page venue d'un plugin : cadre isolé, sans réseau ni accès à Seydam
        from . import plugins
        h.append((b"content-security-policy", plugins.CADRE.encode()))
    elif ctype.startswith("text/html"):
        csp = (f"default-src 'self'; script-src 'self' {_inline_hashes()}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
               f"media-src 'self' blob: data:; font-src 'self' data:; connect-src 'self' ws://{host} wss://{host}; "
               "frame-src 'self' blob: http://127.0.0.1:* http://localhost:*; worker-src 'self' blob:; object-src 'none'; "
               "base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
        h.append((b"content-security-policy", csp.encode()))
    if scope.get("path") == "/ui/virtuelles-moteur.js":        # fil d'une machine virtuelle : lui seul peut compiler du WebAssembly (blob : son horloge)
        h.append((b"content-security-policy", b"default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src blob:"))
    if scope.get("path", "").startswith("/api/auth"):
        h.append((b"cache-control", b"no-store"))
    return h


def resolve(scope) -> tuple[dict | None, dict | None, str]:
    """(utilisateur, session, moyen) : cookie de session, clé d'API personnelle, ou connexion automatique (mode solo)."""
    tok = _cookies(scope).get(COOKIE)
    if tok:
        u, s = auth.session_user(tok)
        if u:
            return u, s, "cookie"
    bearer = _hdr(scope, b"authorization")
    if bearer.lower().startswith("bearer "):
        u = auth.api_key_user(bearer[7:].strip())
        if u:
            return u, None, "apikey"
    ip = (scope.get("client") or (None,))[0]
    u = auth.solo_user(ip)
    return (u, None, "solo") if u else (None, None, "")


def rule_for(path: str, method: str) -> tuple[str, ...] | None:
    """Permissions exigées par un chemin (l'une suffit), ou None si un compte connecté suffit."""
    for p, exact, methods, perms in RULES:
        if (path == p) if exact else path.startswith(p):
            if methods is None or (methods == WRITE and method not in SAFE):
                return perms
    return None


def _deny(path: str, scope) -> tuple[int, str]:
    """Règles d'accès par chemin, pour un utilisateur connecté. Renvoie (0, '') si c'est permis."""
    u = CURRENT.get()
    if fonctions.refusee(path):
        return 403, fonctions.ARRET
    perms = rule_for(path, scope.get("method", "GET"))
    if perms:
        d = auth.load()
        if not any(auth.can(u, p, d) for p in perms):
            return 403, denial(perms)
    return 0, ""


def _hdr_brut(scope, nom: bytes) -> bytes:
    return next((v for k, v in scope.get("headers") or [] if k.lower() == nom), b"")


class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        ip = (scope.get("client") or (None,))[0]
        if not _allowed_host(_hdr(scope, b"host"), scope.get("seydam_tunnel")):
            if scope["type"] == "websocket":
                await receive(); return await send({"type": "websocket.close", "code": 1008})
            return await JSONResponse(errors.body("Hôte non autorisé."), 421)(scope, receive, send)
        if navigateur.MARQUE.encode() in _hdr_brut(scope, b"user-agent"):  # jamais Seydam dans son propre navigateur (voir navigateur.py)
            if scope["type"] == "websocket":
                await receive(); return await send({"type": "websocket.close", "code": 1008})
            return await JSONResponse(errors.body("Seydam ne s'ouvre pas dans son propre navigateur."), 403)(scope, receive, send)
        if android.allume() and ip and _adresse_d_ici(ip) and await asyncio.to_thread(android.appel_du_telephone, *scope["client"][:2]):
            # une application essayée dans le téléphone virtuel passerait pour la personne assise devant l'ordinateur
            if scope["type"] == "websocket":
                await receive(); return await send({"type": "websocket.close", "code": 1008})
            return await JSONResponse(errors.body("Les applications du téléphone Android n'ont pas accès à Seydam."), 403)(scope, receive, send)
        if path == "/login":
            from . import telephone
            telephone.arrive(ip)
        u, s, how = resolve(scope)
        tokens = [CURRENT.set(u), SESSION.set(s), PATH.set(path), CLIENT.set(ip)]
        try:
            if scope["type"] == "websocket":
                # terminal : session valide, accès hôte, et même origine (une page web tierce ne doit jamais s'y connecter)
                if not u or fonctions.refusee(path) or not any(auth.can(u, p) for p in rule_for(path, "GET") or ("atelier.use",)) or not _same_origin(scope) or (s and auth.needs_2fa_enrollment(u)):
                    await receive()
                    return await send({"type": "websocket.close", "code": 1008})
                return await self.app(scope, receive, send)
            m = scope.get("method", "GET")
            cl = _hdr(scope, b"content-length")
            if cl.isdigit() and int(cl) > MAX_BODY and path != "/api/android/apk":     # cette route compte elle-même
                return await JSONResponse(errors.body("Requête trop volumineuse (64 Mo max)."), 413)(scope, receive, send)
            public = path in PUBLIC or path in PUBLIC_UI or path.startswith(PUBLIC_PREFIX)
            # réponse SAML : postée par le site de l'annuaire, vérifiée par sa signature, et n'ouvre aucune session à elle seule (saml.py)
            if how != "apikey" and m not in SAFE and path != "/api/auth/saml/acs" and not _same_origin(scope):
                auth.audit("csrf_refuse", u["id"] if u else None, ip, path=path)
                return await JSONResponse(errors.body("Origine refusée."), 403)(scope, receive, send)
            if not public:
                if not u:
                    if m == "GET" and (path == "/" or "text/html" in _hdr(scope, b"accept")):
                        return await _redirect("/login")(scope, receive, send)
                    return await JSONResponse(errors.body("Connexion requise.", code="login"), 401)(scope, receive, send)
                if how == "cookie" and auth.needs_2fa_enrollment(u) and not (path in ("/", "/api/status") or path.startswith(("/ui/", "/api/auth/"))):
                    return await JSONResponse(errors.body("La politique impose la double authentification : active-la dans Réglages → Compte.",
                                                          code="2fa_required"), 403)(scope, receive, send)
                code, msg = _deny(path, scope)
                if code:
                    return await JSONResponse(errors.body(msg), code)(scope, receive, send)

            async def send2(msg):
                if msg["type"] == "http.response.start":
                    hs = list(msg.get("headers") or [])
                    ctype = next((v.decode("latin-1") for k, v in hs if k.lower() == b"content-type"), "")
                    names = {k.lower() for k, _ in hs}
                    hs += [(k, v) for k, v in _security_headers(scope, ctype) if k not in names]
                    msg = {**msg, "headers": hs}
                await send(msg)
            return await self.app(scope, receive, send2)
        finally:
            for t, var in zip(tokens, (CURRENT, SESSION, PATH, CLIENT)):
                var.reset(t)


def _redirect(to: str):
    from fastapi.responses import RedirectResponse
    return RedirectResponse(to, 303)


# ── Routes ────────────────────────────────────────────────────────────────────
router = APIRouter(prefix="/api/auth")


def _ip(req: Request) -> str | None:
    return req.client.host if req.client else None


def _origin(req: Request) -> str:
    return f"{req.url.scheme}://{req.headers.get('host', '')}"


def _rp_id(req: Request) -> str:
    h = req.url.hostname or ""
    try:
        ipaddress.ip_address(h)
        port = req.url.port or (443 if req.url.scheme == "https" else 80)
        raise AuthError(f"Les clés d'accès ne fonctionnent pas avec une adresse IP. Ouvre Seydam avec un nom : "
                        f"{req.url.scheme}://localhost:{port} sur cet ordinateur, ou le nom de la machine sur le réseau.")
    except ValueError:
        return h


def _body_errors(fn):
    """Transforme les AuthError en réponses HTTP lisibles."""
    import functools

    @functools.wraps(fn)
    async def w(*a, **k):
        try:
            return await fn(*a, **k)
        except AuthError as e:
            raise HTTPException(e.status, str(e)) from e
    return w


def _start_session(req: Request, u: dict, method: str) -> JSONResponse:
    tok = auth.create_session(u["id"], _ip(req), req.headers.get("user-agent", ""), method)
    r = JSONResponse({"ok": True, "user": auth.public(u), "twofaRequired": auth.needs_2fa_enrollment(u)})
    r.set_cookie(COOKIE, tok, httponly=True, samesite="strict", secure=req.url.scheme == "https", path="/",
                 max_age=int(auth.policy()["sessionMaxDays"] * 86400))
    return r


def _me() -> dict:
    u = current()
    if u.get("implicit"):
        raise HTTPException(400, "Crée d'abord ton compte administrateur (Réglages → Compte).")
    return auth.get_user(u["id"])


@router.get("/state")
def state(req: Request):
    u = CURRENT.get()
    st = config.load()
    return {"needsSetup": auth.needs_setup(), "user": auth.public(u) if u else None, "signup": auth.policy()["signup"],
            "secure": req.url.scheme == "https" or auth.is_loopback(req.url.hostname) or req.url.hostname == "localhost",
            "ipHost": bool(re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", req.url.hostname or "")),
            "localUrl": f"http://localhost:{st['server']['port']}", "lan": auth.exposed(),
            # visiteur non connecté : seulement « les données restent-elles ici ? », jamais le nom ni l'adresse des serveurs
            "dataLocal": __import__("seydam.providers", fromlist=["x"]).egress(st)["local"],
            "oubliIci": client_local(),  # « Mot de passe oublié ? » : possible d'ici, ou à faire devant l'ordinateur
            "nomUrl": _nom_url(req),  # adresse où les clés d'accès fonctionnent depuis un téléphone
            "sso": _sso_state()}


def _nom_url(req: Request) -> str | None:
    from . import nomlocal
    if auth.is_loopback(req.url.hostname) or not nomlocal.possible() or not (n := nomlocal.actif()):
        return None
    return f"https://{n}:{req.url.port or 443}"


def _sso_state() -> dict:
    from . import ldap, oidc, saml
    c, s = oidc.config(), saml.config()
    return {"enabled": bool(c["enabled"]), "label": c["buttonLabel"] or None, "enforce": bool(c["enabled"] and c["enforce"]),
            "saml": {"enabled": bool(s["enabled"]), "label": s["buttonLabel"] or None, "enforce": bool(s["enabled"] and s["enforce"])},
            "ldap": bool(ldap.config()["enabled"])}


@router.post("/setup")
@_body_errors
async def setup(req: Request):
    b = await req.json()
    if not auth.needs_setup():
        raise HTTPException(409, "Le compte administrateur existe déjà.")
    if not auth.is_loopback(_ip(req)):
        raise HTTPException(403, "Le premier compte se crée depuis l'ordinateur qui fait tourner Seydam.")
    u = auth.create_user(b.get("name", ""), b.get("password", ""), "admin", b.get("display", ""), ip=_ip(req))
    return _start_session(req, u, "mot de passe")


@router.post("/login")
@_body_errors
async def login(req: Request):
    b = await req.json()
    r = auth.login_password(b.get("name", ""), b.get("password", ""), _ip(req))
    if "pending" in r:
        return {"pending": r["pending"], "methods": r["methods"]}
    return _start_session(req, r["user"], "mot de passe")


@router.post("/login/2fa")
@_body_errors
async def login_2fa(req: Request):
    b = await req.json()
    r = auth.login_second_factor(b.get("pending", ""), b.get("code", ""), _ip(req))
    return _start_session(req, r["user"], "mot de passe + code")


@router.post("/passkey/login/options")
@_body_errors
async def passkey_login_options(req: Request):
    return auth.passkey_login_options(_rp_id(req))


@router.post("/passkey/login/verify")
@_body_errors
async def passkey_login_verify(req: Request):
    b = await req.json()
    u = auth.passkey_login_verify(b.get("ceremony", ""), b.get("credential") or {}, _origin(req), _ip(req))
    return _start_session(req, u, "clé d'accès")


@router.get("/invite/{token}")
def invite_info(token: str):
    i = auth.invite_info(token)
    if not i:
        raise HTTPException(404, "Lien d'invitation invalide ou expiré.")
    return i


@router.post("/register")
@_body_errors
async def register(req: Request):
    b = await req.json()
    if b.get("invite"):
        u = auth.use_invite(b["invite"], b.get("name", ""), b.get("password", ""), b.get("display", ""), _ip(req))
    elif auth.policy()["signup"] == "open" and not auth.needs_setup():
        u = auth.create_user(b.get("name", ""), b.get("password", ""), "invite", b.get("display", ""), ip=_ip(req))
    else:
        raise HTTPException(403, "Inscription sur invitation uniquement.")
    return _start_session(req, u, "inscription")


@router.post("/logout")
async def logout(req: Request):
    tok = req.cookies.get(COOKIE)
    if tok:
        auth.revoke_session(tok)
        auth.audit("deconnexion", (CURRENT.get() or {}).get("id"), _ip(req))
    r = JSONResponse({"ok": True})
    r.delete_cookie(COOKIE, path="/")
    return r


@router.get("/me")
def me():
    u = current()
    if u.get("implicit"):
        return {"user": auth.public(u), "needsSetup": True}
    full = auth.get_user(u["id"])
    s = SESSION.get()
    return {"user": auth.public(full) | {"hostAccess": auth.host_access(full)}, "sessions": auth.list_sessions(u["id"], s and s["key"]),
            "apikeys": auth.list_api_keys(u["id"]), "twofaRequired": auth.needs_2fa_enrollment(full),
            "policy2fa": auth.needs_2fa_policy(full, auth.load())}


@router.get("/prefs")
def get_prefs():
    return {"prefs": auth.get_prefs(current()["id"])}


@router.put("/prefs")
@_body_errors
async def put_prefs(req: Request):
    """Préférences d'interface du compte (langue, guides déjà vus, fonctions masquées) : suivent l'utilisateur d'un appareil à l'autre."""
    b = await req.json()
    return {"prefs": auth.set_prefs(current()["id"], lang=b.get("lang"), guides=b.get("guides"), masquees=b.get("masquees"), entourage=b.get("entourage"))}


async def _confirm_password(u: dict, password: str, ip: str | None) -> None:
    """Mot de passe redemandé avant une action sensible : local, sinon celui de l'annuaire."""
    if u.get("ldap") and not u.get("pw"):
        from . import ldap
        await ldap.en_fil(ldap.confirmer, u, password, ip)
    elif not auth.check_password(password, u["pw"]):
        raise AuthError("Mot de passe incorrect.", 403)


@router.post("/password")
@_body_errors
async def change_password(req: Request):
    b = await req.json()
    u = _me()
    if u.get("ldap") and not u.get("pw"):
        raise AuthError("Ton mot de passe se change dans l'annuaire de l'entreprise.")
    s = SESSION.get()
    auth.set_password(u["id"], b.get("new", ""), old=b.get("old", ""), by=u["id"], ip=_ip(req), keep_session=s and s["key"])
    return {"ok": True}


@router.post("/totp/begin")
def totp_begin():
    return auth.totp_begin(_me()["id"])


@router.post("/totp/enable")
@_body_errors
async def totp_enable(req: Request):
    return {"recovery": auth.totp_enable(_me()["id"], (await req.json()).get("code", ""), _ip(req))}


@router.post("/totp/disable")
@_body_errors
async def totp_disable(req: Request):
    u, pw = _me(), (await req.json()).get("password", "")
    await _confirm_password(u, pw, _ip(req))
    auth.totp_disable(u["id"], pw, _ip(req), verified=True)
    return {"ok": True}


@router.post("/recovery/new")
@_body_errors
async def recovery_new(req: Request):
    u = _me()
    await _confirm_password(u, (await req.json()).get("password", ""), _ip(req))
    return {"recovery": auth.new_recovery_codes(u["id"])}


@router.post("/passkey/register/options")
@_body_errors
async def passkey_register_options(req: Request):
    from . import ldap
    if not ldap.local_login_allowed(_me()):
        raise AuthError("Ce compte se connecte avec l'annuaire de l'entreprise.", 403)
    return auth.passkey_register_options(_me()["id"], _rp_id(req))


@router.post("/passkey/register/verify")
@_body_errors
async def passkey_register_verify(req: Request):
    b = await req.json()
    return auth.passkey_register_verify(_me()["id"], b.get("credential") or {}, _origin(req), b.get("name", ""), _ip(req))


@router.patch("/passkey/{kid}")
@_body_errors
async def passkey_rename(kid: str, req: Request):
    auth.passkey_rename(_me()["id"], kid, (await req.json()).get("name", ""))
    return {"ok": True}


@router.delete("/passkey/{kid}")
@_body_errors
async def passkey_delete(kid: str, req: Request):
    auth.passkey_delete(_me()["id"], kid, _ip(req))
    return {"ok": True}


@router.post("/apikeys")
async def apikey_create(req: Request):
    return {"key": auth.create_api_key(_me()["id"], (await req.json()).get("name", ""))}


@router.delete("/apikeys/{kid}")
def apikey_revoke(kid: str):
    if not auth.revoke_api_key(_me()["id"], kid):
        raise HTTPException(404)
    return {"ok": True}


@router.delete("/sessions/{sid}")
def session_revoke(sid: str):
    u = _me()
    k = next((s["key"] for s in auth.list_sessions(u["id"]) if s["id"] == sid), None)
    if not k or not auth.revoke_session(k, u["id"]):
        raise HTTPException(404)
    return {"ok": True}


@router.post("/sessions/revoke-others")
def sessions_revoke_others():
    u, s = _me(), SESSION.get()
    auth.revoke_user_sessions(u["id"], keep=s and s["key"])
    return {"ok": True}


# Travail de groupe
@router.get("/people")
def people():
    me_ = current()
    return [{"id": u["id"], "name": u["name"], "display": u.get("display") or u["name"], "role": u["role"]}
            for u in auth.active_users() if u["id"] != me_["id"]]


@router.post("/share")
@_body_errors
async def share(req: Request):
    """Partage une conversation ou un projet du Studio avec un membre : read, edit, ou none pour retirer."""
    from . import store, workspace
    b = await req.json()
    me_ = current()
    target, level = b.get("user", ""), b.get("level", "read")
    if level not in ("read", "edit", "none"):
        raise AuthError("Niveau de partage inconnu.")
    tu = auth.get_user(target)
    if not tu or tu.get("implicit") or tu.get("disabled") or target == me_["id"]:
        raise AuthError("Destinataire introuvable.", 404)
    if b.get("kind") == "conversation":
        c = conv_access(store.get(b.get("id") or ""), "owner")
        sh = dict(c.get("shares") or {})
        sh.pop(target, None) if level == "none" else sh.__setitem__(target, level)
        c["shares"] = sh
        c.setdefault("owner", auth.owner_of(c))
        store.save(c)
    elif b.get("kind") == "project":
        try:
            root = workspace.validate_root(b.get("path") or "")
        except workspace.WorkspaceError as e:
            raise AuthError(str(e)) from e
        if auth.project_access(str(root), me_) != "owner":
            raise AuthError("Seul le propriétaire du projet peut le partager.", 403)
        e = auth.project_entry(str(root)) or auth.set_project(str(root), owner=owner_id() or auth.legacy_owner())
        sh = dict(e.get("shares") or {})
        sh.pop(target, None) if level == "none" else sh.__setitem__(target, level)
        auth.set_project(str(root), owner=e.get("owner") or owner_id() or auth.legacy_owner(), shares=sh)
    else:
        raise AuthError("Type de partage inconnu.")
    auth.audit("partage", me_["id"], _ip(req), kind=b.get("kind"), target=target, level=level)
    return {"ok": True}


@router.get("/shared")
def shared():
    """Ce qui est partagé avec moi, et ce que j'ai partagé."""
    from . import store
    me_ = current()
    convs = [c for c in store.listing() if me_["id"] in (c.get("shares") or {})]
    projects = [{"path": e["path"], "level": e["shares"][me_["id"]], "owner": (auth.get_user(e.get("owner") or "") or {}).get("display")}
                for e in auth.load()["projects"].values() if me_["id"] in (e.get("shares") or {})]
    return {"conversations": [{"id": c["id"], "title": c["title"], "level": c["shares"][me_["id"]], "updated": c["updated"]} for c in convs],
            "projects": projects}


# Administration
@router.get("/admin/users")
def admin_users():
    d = auth.load()
    return {"users": [auth.public(u, d) for u in auth.users(d)], "invites": auth.list_invites(), "policy": auth.policy()}


def _owner_guard(role: str | None) -> None:
    """Seul un propriétaire nomme un propriétaire (compte, invitation)."""
    if iam.norm_role(role) == iam.OWNER and not iam.is_owner(current()):
        raise AuthError("Seul un propriétaire peut nommer un propriétaire.", 403)


@router.post("/admin/users")
@_body_errors
async def admin_create(req: Request):
    b = await req.json()
    _owner_guard(b.get("role"))
    u = auth.create_user(b.get("name", ""), b.get("password", ""), b.get("role", "membre"), b.get("display", ""), by=current()["id"], ip=_ip(req))
    return auth.public(u)


@router.patch("/admin/users/{uid}")
@_body_errors
async def admin_update(uid: str, req: Request):
    b = await req.json()
    u = auth.update_user(uid, current(), _ip(req), role=b.get("role"), disabled=b.get("disabled"), display=b.get("display"),
                         perms=b.get("perms"), email=b.get("email"))
    return auth.public(u)


@router.post("/admin/users/{uid}/reset")
@_body_errors
async def admin_reset(uid: str, req: Request):
    if not auth.get_user(uid):
        raise AuthError("Compte introuvable.", 404)
    i = auth.create_invite(current()["id"], auth.get_user(uid)["role"], 24, reset_uid=uid)
    return {"link": f"{_origin(req)}/login#invite={i['token']}", "expires": i["expires"]}


@router.post("/admin/users/{uid}/2fa-reset")
@_body_errors
async def admin_2fa_reset(uid: str, req: Request):
    """Compte bloqué (téléphone perdu) : l'administrateur retire la double authentification ; l'utilisateur devra la réactiver."""
    with auth._LOCK:
        d = auth.load()
        if uid not in d["users"]:
            raise AuthError("Compte introuvable.", 404)
        d["users"][uid]["totp"], d["users"][uid]["recovery"] = None, []
        auth.save(d)
    auth.revoke_user_sessions(uid)
    auth.audit("double_auth_reinitialisee", current()["id"], _ip(req), target=uid)
    return {"ok": True}


@router.delete("/admin/users/{uid}/sessions")
def admin_revoke(uid: str, req: Request):
    auth.revoke_user_sessions(uid)
    auth.audit("sessions_fermees", current()["id"], _ip(req), target=uid)
    return {"ok": True}


@router.post("/admin/invites")
@_body_errors
async def admin_invite(req: Request):
    b = await req.json()
    _owner_guard(b.get("role"))
    i = auth.create_invite(current()["id"], b.get("role", "membre"), int(b.get("hours") or 0) or None, teams=b.get("teams") or [])
    return {"link": f"{_origin(req)}/login#invite={i['token']}", "expires": i["expires"], "id": i["id"]}


@router.delete("/admin/invites/{iid}")
def admin_invite_revoke(iid: str):
    if not auth.revoke_invite(iid):
        raise HTTPException(404)
    return {"ok": True}


@router.put("/admin/policy")
@_body_errors
async def admin_policy(req: Request):
    return auth.set_policy(await req.json(), current()["id"], _ip(req))


@router.get("/admin/audit")
def admin_audit(n: int = 200):
    names = {u["id"]: u["name"] for u in auth.users()}
    return [{**e, "userName": names.get(e.get("user"))} for e in auth.audit_tail(min(max(n, 1), 1000))]


@router.get("/admin/audit/search")
def admin_audit_search(event: str = "", user: str = "", since: float = 0, until: float = 0, q: str = "", limit: int = 500,
                       format: str = "json"):  # noqa: A002 - nom du paramètre d'URL
    """Journal d'audit filtrable et exportable (format=json ou csv)."""
    names = {u["id"]: u["name"] for u in auth.users()}
    rows = [{**e, "userName": names.get(e.get("user")), "targetName": names.get(e.get("target"))}
            for e in auth.audit_search(event, user, since or None, until or None, q, min(max(limit, 1), 100000))]
    if format == "csv":
        import csv
        import io
        from fastapi.responses import Response
        buf = io.StringIO()
        cols = ["t", "date", "event", "user", "userName", "ip", "target", "targetName", "details"]
        w = csv.writer(buf)
        w.writerow(cols)
        for e in rows:
            details = {k: v for k, v in e.items() if k not in cols}
            cells = [e.get("t"), time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("t") or 0)), e.get("event"), e.get("user"),
                     e.get("userName"), e.get("ip"), e.get("target"), e.get("targetName"), json.dumps(details, ensure_ascii=False)]
            # pas d'injection de formule dans un tableur : une cellule qui commence par = + - @ est préfixée d'une apostrophe
            w.writerow(["'" + c if isinstance(c, str) and c[:1] in ("=", "+", "-", "@", "\t", "\r") else c for c in cells])
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="seydam-audit.csv"'})
    if format == "download":
        return JSONResponse(rows, headers={"Content-Disposition": 'attachment; filename="seydam-audit.json"'})
    return rows


@router.get("/admin/network")
def admin_network():
    st = config.load()
    host = st["server"].get("host", "127.0.0.1")
    return {"lan": not auth.is_loopback(host), "host": host, "port": st["server"]["port"], "running": auth.LISTEN["host"],
            "addresses": local_addresses(), "hostname": socket.gethostname(), "cert": (P.home / "tls" / "cert.pem").exists()}


@router.put("/admin/network")
@_body_errors
async def admin_network_set(req: Request):
    b = await req.json()
    if b.get("lan") and auth.needs_setup():
        raise AuthError("Crée d'abord le compte administrateur.")
    st = config.load()
    st["server"]["host"] = "0.0.0.0" if b.get("lan") else "127.0.0.1"
    config.save(st)
    auth.audit("reseau_modifie", current()["id"], _ip(req), lan=bool(b.get("lan")))
    return {"ok": True, "restart": True}


# ── Réseau : HTTPS obligatoire hors de la boucle locale ───────────────────────
DELAI_NOM = 1.5                            # secondes laissées au système pour traduire le nom de la machine en adresses
_NOMS: dict = {"fil": None, "adresses": []}
_NOMS_VERROU = threading.Lock()


def adresse_principale() -> str | None:
    """Adresse de la carte qui mène au réseau. Aucun paquet n'est envoyé : « connect » en UDP choisit seulement la route."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # adresse réservée à la documentation
            ip = s.getsockname()[0]
        return None if ip.startswith(("127.", "0.")) else ip
    except OSError:
        return None


def _adresses_du_nom() -> list[str]:
    """Adresses liées au nom de la machine. Sur certains Mac, cette question bloque plus de 30 s : elle se pose à part, et sans
    réponse à temps on garde la dernière connue."""
    def demander():
        try:
            _NOMS["adresses"] = [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            _NOMS["adresses"] = []
    with _NOMS_VERROU:
        fil = _NOMS["fil"]
        if not (fil and fil.is_alive()):      # une seule question à la fois
            fil = _NOMS["fil"] = threading.Thread(target=demander, daemon=True)
            fil.start()
    fil.join(DELAI_NOM)
    return list(_NOMS["adresses"])


def local_addresses() -> list[str]:
    return sorted({a for a in [adresse_principale(), *_adresses_du_nom()] if a and not a.startswith("127.")})


def cert_is_self_signed() -> bool:
    """Le certificat utilisé est-il celui, auto-signé, que Seydam crée lui-même ?"""
    try:
        from cryptography import x509
        c = x509.load_pem_x509_certificate((P.home / "tls" / "cert.pem").read_bytes())
        return c.issuer == c.subject
    except Exception:  # noqa: BLE001 - illisible : on le considère comme auto-signé (avertissement seulement)
        return True


def ensure_cert() -> tuple[str, str]:
    """Certificat auto-signé local (10 ans), valable pour localhost, le nom de la machine et ses adresses.
    Un certificat fourni (tls/cert.pem + tls/key.pem déposés à la main) est utilisé tel quel."""
    d = P.home / "tls"
    cert, key = d / "cert.pem", d / "key.pem"
    if cert.exists() and key.exists():
        return str(cert), str(key)
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    d.mkdir(parents=True, exist_ok=True)
    k = ec.generate_private_key(ec.SECP256R1())
    host = socket.gethostname()
    sur = [x509.DNSName(n) for n in (host, f"{host}.local") if host and n.isascii()]  # un certificat n'accepte que l'ASCII ici
    names = [x509.DNSName("localhost"), *sur, x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    names += [x509.IPAddress(ipaddress.ip_address(a)) for a in local_addresses()]
    subj = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Seydam AI ({host.encode('ascii', 'replace').decode()[:50]})")])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(subj).issuer_name(subj).public_key(k.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=3650))
         .add_extension(x509.SubjectAlternativeName(names), critical=False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    try:
        import os
        os.chmod(key, 0o600)
    except OSError:
        pass
    return str(cert), str(key)


def install(app) -> None:
    """Branche la garde, les routes /api/auth et la page de connexion sur l'application."""
    app.add_middleware(Guard)
    app.include_router(router)
    from . import iam_web
    from . import recuperation, telephone
    app.include_router(telephone.router)  # QR code « Connecter un téléphone », application installable
    app.include_router(recuperation.router)  # « Mot de passe oublié ? »
    iam_web.install(app)  # organisation, équipes, rôles (/api/iam), connexion unique OIDC, annuaire LDAP, provisionnement SCIM (/scim/v2)
    errors.install(app)  # erreurs HTTP connues : code stable en plus du message, traduit par l'interface

    @app.get("/login")
    def login_page():
        return FileResponse(UI / "login.html", headers={"Cache-Control": "no-store"})
