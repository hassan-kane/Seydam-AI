"""Connecteurs : chacun relie ses propres comptes (Atlassian, Notion, Linear…) à Seydam, sans jamais y taper de mot de passe.

La personne autorise Seydam sur le site du service (OAuth 2.1 avec PKCE, découverte RFC 9728 et 8414, inscription automatique
RFC 7591). Seydam ne garde que des jetons, dans un fichier privé, séparés par compte Seydam : personne ne se sert de la
connexion d'un autre, pas même un administrateur. Un service sans inscription automatique (GitHub) prend une clé personnelle.
Les outils passent par le client MCP habituel (mcp.py) et ses accords : tout ce qui écrit demande confirmation.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from urllib.parse import urlencode, urlsplit

from . import auth, mcp
from .config import P

PREFIXE = "compte-"      # nom des sources personnelles : jamais confondu avec une source commune
CATALOGUE = {
    "atlassian": {"nom": "Atlassian", "url": "https://mcp.atlassian.com/v1/mcp", "quoi": "Jira et Confluence"},
    "github": {"nom": "GitHub", "url": "https://api.githubcopilot.com/mcp/", "quoi": "Dépôts, tickets et demandes de fusion", "cle": "https://github.com/settings/personal-access-tokens/new"},
    "gitlab": {"nom": "GitLab", "url": "https://gitlab.com/api/v4/mcp", "quoi": "Projets, tickets et demandes de fusion"},
    "notion": {"nom": "Notion", "url": "https://mcp.notion.com/mcp", "quoi": "Pages et bases de données"},
    "linear": {"nom": "Linear", "url": "https://mcp.linear.app/mcp", "quoi": "Tickets et projets"},
    "figma": {"nom": "Figma", "url": "https://mcp.figma.com/mcp", "quoi": "Maquettes et composants"},
    "canva": {"nom": "Canva", "url": "https://mcp.canva.com/mcp", "quoi": "Créations et modèles"},
    "sentry": {"nom": "Sentry", "url": "https://mcp.sentry.dev/mcp", "quoi": "Erreurs de tes applications"},
}
_LOCK = threading.RLock()
_DEMANDES: dict[str, dict] = {}      # state → demande d'autorisation en cours (10 minutes, une seule fois)
_GERANTS: dict[str, Gerant] = {}
DUREE_DEMANDE = 600


class ConnecteurError(Exception):
    pass


# ── Rangement ─────────────────────────────────────────────────────────────────
def _fichier():
    return P.home / "connecteurs-secrets.json"


def _lire() -> dict:
    d = mcp._read_json(_fichier(), {})
    return d if isinstance(d, dict) else {}


def _changer(fn):
    with _LOCK:
        d = _lire()
        r = fn(d)
        mcp._write_json(_fichier(), d, private=True)
        return r


def _uid(owner: str | None) -> str:
    return owner or auth.legacy_owner()


def comptes(owner: str | None) -> dict:
    return (_lire().get("comptes") or {}).get(_uid(owner)) or {}


def _garder(owner: str | None, cid: str, **v) -> dict:
    return _changer(lambda d: d.setdefault("comptes", {}).setdefault(_uid(owner), {}).setdefault(cid, {"approval": "ask", "disabledTools": []}).update(v) or d["comptes"][_uid(owner)][cid])


def fiche(cid: str) -> dict:
    if cid not in CATALOGUE:
        raise ConnecteurError("Ce connecteur n'existe pas.")
    return CATALOGUE[cid]


# ── Découverte et inscription ─────────────────────────────────────────────────
def _https(u) -> str:
    if not isinstance(u, str) or urlsplit(u).scheme != "https" or not urlsplit(u).hostname:
        raise ConnecteurError("Le service a donné une adresse non sécurisée : connexion refusée.")
    return u


def _json(c, url: str) -> dict | None:
    import httpx
    try:
        r = c.get(_https(url))
        j = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    return j if isinstance(j, dict) else None


def decouvrir(c, url: str) -> dict:
    """Où la personne doit autoriser Seydam, d'après le service lui-même."""
    u = urlsplit(url)
    base = f"https://{u.netloc}"
    res = _json(c, f"{base}/.well-known/oauth-protected-resource{u.path.rstrip('/')}") or _json(c, base + "/.well-known/oauth-protected-resource") or {}
    emetteur = (res.get("authorization_servers") or [base])[0]
    a = urlsplit(_https(emetteur))
    racine, chemin = f"https://{a.netloc}", a.path.rstrip("/")
    for essai in dict.fromkeys((f"{racine}/.well-known/oauth-authorization-server{chemin}", f"{racine}{chemin}/.well-known/oauth-authorization-server", f"{racine}/.well-known/openid-configuration{chemin}")):
        m = _json(c, essai)
        if m and m.get("authorization_endpoint") and m.get("token_endpoint"):
            break
    else:
        raise ConnecteurError("Ce service ne répond pas : réessaie dans un instant.")
    if "S256" not in (m.get("code_challenge_methods_supported") or []):
        raise ConnecteurError("Ce service n'offre pas une connexion assez sûre pour Seydam.")
    portees = res.get("scopes_supported") if isinstance(res.get("scopes_supported"), list) else []
    return {"emetteur": m.get("issuer") or emetteur, "autorisation": _https(m["authorization_endpoint"]), "jeton": _https(m["token_endpoint"]),
            "inscription": m.get("registration_endpoint") and _https(m["registration_endpoint"]), "revocation": m.get("revocation_endpoint") and _https(m["revocation_endpoint"]),
            "methodes": m.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"], "iss": bool(m.get("authorization_response_iss_parameter_supported")),
            "ressource": res.get("resource") or url, "portees": " ".join(str(p) for p in portees)[:2000]}


def inscrire(c, cid: str, d: dict, retour: str) -> dict:
    """Fait connaître Seydam au service (une fois par adresse de retour). Aucune donnée de la personne n'est envoyée."""
    import httpx
    cle = f"{cid}|{retour}|{d['emetteur']}"
    deja = (_lire().get("clients") or {}).get(cle)
    if deja and not (deja.get("expire") and deja["expire"] < time.time() + 60):
        return deja
    if not d["inscription"]:
        raise ConnecteurError("Ce service n'accepte pas l'inscription automatique de Seydam.")
    methode = "none" if "none" in d["methodes"] else "client_secret_post" if "client_secret_post" in d["methodes"] else "client_secret_basic"
    try:
        r = c.post(d["inscription"], json={"client_name": "Seydam AI", "redirect_uris": [retour], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                          "token_endpoint_auth_method": methode, **({"scope": d["portees"]} if d["portees"] else {})})
        j = r.json() if r.status_code in (200, 201) else {}
    except (httpx.HTTPError, ValueError) as e:
        raise ConnecteurError("Ce service ne répond pas : réessaie dans un instant.") from e
    if not isinstance(j, dict) or not j.get("client_id"):
        raise ConnecteurError("Ce service a refusé d'enregistrer Seydam : il n'accepte peut-être que certaines applications.")
    client = {"id": j["client_id"], "secret": j.get("client_secret"), "methode": j.get("token_endpoint_auth_method") or methode, "expire": j.get("client_secret_expires_at") or 0}
    _changer(lambda x: x.setdefault("clients", {}).__setitem__(cle, client))
    return client


# ── Autorisation ──────────────────────────────────────────────────────────────
def _http():
    import httpx
    return httpx.Client(timeout=20, follow_redirects=False)


def demarrer(owner: str | None, cid: str, retour: str) -> tuple[str, str]:
    """(adresse où la personne autorise Seydam, preuve à garder dans son navigateur)."""
    f = fiche(cid)
    if f.get("cle"):
        raise ConnecteurError("Ce service se relie avec une clé personnelle.")
    with _http() as c:
        d = decouvrir(c, f["url"])
        client = inscrire(c, cid, d, retour)
    verif, state, preuve = secrets.token_urlsafe(48), secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = time.time()
    with _LOCK:
        for k in [k for k, x in _DEMANDES.items() if x["fin"] < now]:
            del _DEMANDES[k]
        _DEMANDES[state] = {"owner": owner, "cid": cid, "retour": retour, "verif": verif, "client": client, "d": d, "fin": now + DUREE_DEMANDE, "preuve": hashlib.sha256(preuve.encode()).hexdigest()}
    defi = base64.urlsafe_b64encode(hashlib.sha256(verif.encode()).digest()).rstrip(b"=").decode()
    q = {"response_type": "code", "client_id": client["id"], "redirect_uri": retour, "state": state, "code_challenge": defi, "code_challenge_method": "S256", "resource": d["ressource"],
         **({"scope": d["portees"]} if d["portees"] else {})}
    return d["autorisation"] + ("&" if "?" in d["autorisation"] else "?") + urlencode(q), preuve


def _jeton(c, d: dict, client: dict, **corps) -> dict:
    import httpx
    corps, auth_http = {**corps, "client_id": client["id"], "resource": d["ressource"]}, None
    if client.get("secret") and client["methode"] == "client_secret_basic":
        auth_http = (client["id"], client["secret"])
    elif client.get("secret"):
        corps["client_secret"] = client["secret"]
    try:
        r = c.post(d["jeton"], data=corps, headers={"Accept": "application/json"}, **({"auth": auth_http} if auth_http else {}))
        j = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise ConnecteurError("Ce service ne répond pas : réessaie dans un instant.") from e
    if r.status_code != 200 or not isinstance(j, dict) or not j.get("access_token"):
        raise ConnecteurRefus("Le service n'a pas confirmé la connexion : relie ton compte de nouveau.")
    return j


class ConnecteurRefus(ConnecteurError):
    """Le service refuse le jeton (retiré, expiré) : la personne doit autoriser de nouveau."""


def _valeurs(j: dict, ancien: str | None = None) -> dict:
    try:
        duree = float(j.get("expires_in") or 0)
    except (TypeError, ValueError):
        duree = 0
    return {"jeton": j["access_token"], "renouveler": j.get("refresh_token") or ancien, "expire": time.time() + duree if duree else 0, "arefaire": False}


def terminer(state: str, code: str, preuve: str, iss: str | None = None) -> tuple[str | None, str]:
    """Retour du service. Le navigateur doit être celui qui a commencé : sinon quelqu'un pourrait faire relier le compte
    d'un autre au sien en lui envoyant un lien."""
    with _LOCK:
        x = _DEMANDES.pop(state or "", None)
    if not x or x["fin"] < time.time():
        raise ConnecteurError("Cette demande de connexion a expiré : recommence.")
    if not secrets.compare_digest(hashlib.sha256((preuve or "").encode()).hexdigest(), x["preuve"]):
        raise ConnecteurError("Cette connexion a été commencée dans un autre navigateur : recommence ici.")
    if (iss or x["d"]["iss"]) and iss != x["d"]["emetteur"]:
        raise ConnecteurError("La réponse ne vient pas du service attendu : connexion refusée.")
    if not code:
        raise ConnecteurError("Tu n'as pas autorisé Seydam : rien n'est relié.")
    with _http() as c:
        j = _jeton(c, x["d"], x["client"], grant_type="authorization_code", code=code, redirect_uri=x["retour"], code_verifier=x["verif"])
    _garder(x["owner"], x["cid"], **_valeurs(j), d=x["d"], client=x["client"], depuis=time.time())
    gerant(x["owner"]).forget("mcp", PREFIXE + x["cid"])
    return x["owner"], x["cid"]


def poser_cle(owner: str | None, cid: str, cle: str) -> None:
    if not fiche(cid).get("cle"):
        raise ConnecteurError("Ce service se relie avec ton compte, sans clé.")
    cle = (cle or "").strip()
    if not 20 <= len(cle) <= 400 or not cle.isascii() or any(x.isspace() for x in cle):
        raise ConnecteurError("Cette clé n'a pas la bonne forme.")
    _garder(owner, cid, jeton=cle, renouveler=None, expire=0, arefaire=False, d=None, client=None, depuis=time.time())
    gerant(owner).forget("mcp", PREFIXE + cid)


_RENOUV: dict[tuple, threading.Lock] = {}


def jeton_valide(owner: str | None, cid: str, forcer: str | None = None) -> str:
    """Jeton utilisable, renouvelé si besoin. forcer : le jeton que le service vient de refuser."""
    with _LOCK:
        verrou = _RENOUV.setdefault((_uid(owner), cid), threading.Lock())
    with verrou:    # un jeton de renouvellement ne sert souvent qu'une fois : jamais deux à la fois
        x = comptes(owner).get(cid)
        if not x or x.get("arefaire"):
            raise ConnecteurRefus("Relie de nouveau ce compte dans les connecteurs.")
        bon = not x["expire"] or x["expire"] > time.time() + 60
        if bon and x["jeton"] != forcer:
            return x["jeton"]
        if not x.get("renouveler") or not x.get("d"):
            _garder(owner, cid, arefaire=True)
            raise ConnecteurRefus("Relie de nouveau ce compte dans les connecteurs.")
        try:
            with _http() as c:
                j = _jeton(c, x["d"], x["client"], grant_type="refresh_token", refresh_token=x["renouveler"])
        except ConnecteurRefus:
            _garder(owner, cid, arefaire=True)
            raise
        return _garder(owner, cid, **_valeurs(j, x["renouveler"]))["jeton"]


def retirer(owner: str | None, cid: str) -> bool:
    """Oublie la connexion ici et demande au service de l'annuler. Vrai si le service l'a confirmé."""
    import httpx
    x = _changer(lambda d: (d.get("comptes") or {}).get(_uid(owner), {}).pop(cid, None))
    gerant(owner).forget("mcp", PREFIXE + cid)
    d = (x or {}).get("d") or {}
    if not d.get("revocation"):
        return False
    cl = x["client"]
    basic = cl.get("secret") and cl["methode"] == "client_secret_basic"
    corps = {"token": x.get("renouveler") or x["jeton"], "client_id": cl["id"], **({"client_secret": cl["secret"]} if cl.get("secret") and not basic else {})}
    try:
        with _http() as c:
            return c.post(d["revocation"], data=corps, **({"auth": (cl["id"], cl["secret"])} if basic else {})).status_code == 200
    except httpx.HTTPError:
        return False


# ── Outils : un gérant par compte Seydam ──────────────────────────────────────
class Gerant(mcp.Manager):
    """Même client que les outils communs, mais la configuration et les jetons sont ceux d'une seule personne."""

    def __init__(self, owner: str | None):
        super().__init__()
        self.owner = owner

    def _config(self) -> dict:
        return {"mcpServers": {PREFIXE + cid: {"url": CATALOGUE[cid]["url"], "type": "http", "disabled": bool(x.get("disabled") or x.get("arefaire")), "approval": x.get("approval") or "ask",
                                               "disabledTools": x.get("disabledTools") or []} for cid, x in comptes(self.owner).items() if cid in CATALOGUE}, "openapi": {}, "maxTools": mcp.load_config().get("maxTools")}

    def _secrets(self) -> dict:
        return {f"mcp:{PREFIXE}{cid}": {"headers": {"Authorization": f"Bearer {x['jeton']}"}} for cid, x in comptes(self.owner).items()}

    def preview(self, fname: str, args: dict) -> dict:
        p = super().preview(fname, args)
        return {**p, "target": f"{CATALOGUE[p['source'].removeprefix(PREFIXE)]['nom']} · {p['tool']}"}

    def _client(self, name: str):
        cid = name.removeprefix(PREFIXE)
        try:
            jeton = jeton_valide(self.owner, cid)
            c = self.clients.get(f"mcp:{name}")
            if c and c.secret["headers"]["Authorization"] != f"Bearer {jeton}":
                self.forget("mcp", name, keep_tools=True)       # jeton renouvelé : nouvelle connexion
            try:
                return super()._client(name)
            except mcp.MCPError as e:
                if "HTTP 401" not in str(e):
                    raise
                jeton_valide(self.owner, cid, forcer=jeton)     # refusé avant l'heure : un renouvellement, une seule fois
                return super()._client(name)
        except ConnecteurError as e:
            raise mcp.MCPError(str(e)) from e


def gerant(owner: str | None) -> Gerant:
    with _LOCK:
        return _GERANTS.setdefault(_uid(owner), Gerant(owner))


def fermer() -> None:
    for g in list(_GERANTS.values()):
        g.close_all()


def pour(fname: str, owner: str | None) -> mcp.Manager:
    """Le gérant d'un outil connecté : personnel (compte de la conversation) ou commun."""
    return gerant(owner) if fname.startswith("mcp__" + PREFIXE) else mcp.MANAGER


def vue(owner: str | None) -> list[dict]:
    mien, g = comptes(owner), gerant(owner)
    out = []
    for cid, f in CATALOGUE.items():
        x, k = mien.get(cid), f"mcp:{PREFIXE}{cid}"
        st = g.status.get(k) or {}
        out.append({"id": cid, "nom": f["nom"], "quoi": f["quoi"], "cle": f.get("cle"), "relie": bool(x), "arefaire": bool(x and x.get("arefaire")), "actif": bool(x) and not x.get("disabled"),
                    "accord": (x or {}).get("approval") or "ask", "depuis": (x or {}).get("depuis"), "erreur": st.get("error") if x else None,
                    "outils": [{"nom": t["name"], "description": (t.get("description") or "")[:200], "lecture": mcp._is_read_only("mcp", t), "actif": t["name"] not in (x.get("disabledTools") or [])}
                               for t in g.known_tools("mcp", PREFIXE + cid)] if x else []})
    return out


def regler(owner: str | None, cid: str, actif=None, accord=None, outil=None, outil_actif=True) -> None:
    x = comptes(owner).get(cid)
    if not x:
        raise ConnecteurError("Ce compte n'est pas relié.")
    v = {}
    if isinstance(actif, bool):
        v["disabled"] = not actif
    if accord in mcp.APPROVALS:
        v["approval"] = accord
    if isinstance(outil, str):
        s = set(x.get("disabledTools") or [])
        (s.discard if outil_actif else s.add)(outil[:128])
        v["disabledTools"] = sorted(s)
    _garder(owner, cid, **v)
