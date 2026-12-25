"""Connexion unique par OpenID Connect : « Se connecter avec l'annuaire de l'entreprise » (Seydam = fournisseur de services).

Compatible avec tout fournisseur OpenID Connect standard : Microsoft Entra ID, Okta, Keycloak, Google Workspace, Authentik…

Flux « authorization code » avec PKCE (S256), découverte (/.well-known/openid-configuration), vérification du jeton
d'identité :
- signature vérifiée avec les clés publiques du fournisseur (JWKS), algorithmes asymétriques uniquement (RS256/384/512,
  PS256/384/512, ES256/384/512) — jamais « none » ni HMAC ; les clés sont relues si un identifiant de clé inconnu apparaît ;
- émetteur (iss) identique à celui configuré, audience (aud) = l'identifiant client (et azp si plusieurs audiences),
  expiration, date d'émission et « pas avant » avec une tolérance d'horloge réglable ;
- nonce et state à usage unique, liés au navigateur par un cookie (contre la fixation de session), valables 10 minutes.

La vérification cryptographique s'appuie sur la bibliothèque `cryptography` (déjà requise par Seydam) : aucune dépendance
de plus à installer. Le secret client est rangé avec les autres secrets (~/.seydam-ai/oidc-secrets.json, droits 0600) et
n'est jamais renvoyé à l'interface.

Comptes : une identité de l'annuaire est liée à un compte Seydam par le couple (émetteur, sub). Première connexion :
compte provisionné par SCIM portant le même identifiant (userName / adresse) → lié ; sinon création « juste à temps »
si elle est permise ; sinon refus. Les groupes de l'annuaire (claim « groups » par défaut) donnent équipes et rôle selon
les règles de mappage. Un propriétaire garde toujours sa connexion locale de secours (mot de passe), même si la
connexion unique est rendue obligatoire pour les autres comptes.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from . import auth, iam
from .config import P

ALGS = {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"}
FLOW_TTL = 600            # secondes pour revenir de l'annuaire
JWKS_MIN_REFRESH = 60     # pas plus d'une relecture des clés par minute (clé inconnue)
HTTP_TIMEOUT = 10.0
COOKIE = "seydam_oidc"
DEFAULTS = {"enabled": False, "issuer": "", "clientId": "", "scopes": "openid email profile", "buttonLabel": "",
            "usernameClaim": "preferred_username", "groupsClaim": "groups", "jit": True, "defaultRole": "membre",
            "groupMap": [], "enforce": False, "clockSkew": 120, "redirectUri": "", "linkLocalByEmail": False,
            "allowedDomains": []}
_FLOWS: dict[str, dict] = {}       # state → {nonce, verifier, exp, next, redirect, browser}
_CACHE: dict[str, dict] = {}       # "disc:<issuer>" / "jwks:<uri>" → {"at", "data"}


class OidcError(Exception):
    """Échec de connexion unique : `code` court (repris dans l'URL de la page de connexion), message en français."""

    def __init__(self, msg: str, code: str = "oidc"):
        super().__init__(msg)
        self.code = code


# ── Configuration ─────────────────────────────────────────────────────────────
def _secrets_path():
    return P.home / "oidc-secrets.json"


def client_secret() -> str | None:
    try:
        return json.loads(_secrets_path().read_text(encoding="utf-8")).get("clientSecret") or None
    except (OSError, ValueError):
        return None


def _set_secret(v: str | None) -> None:
    from .mcp import _write_json
    _write_json(_secrets_path(), {"clientSecret": v} if v else {}, private=True)


def config(d: dict | None = None) -> dict:
    d = d or auth.load()
    return {**DEFAULTS, **(d.get("oidc") or {})}


def public_config(d: dict | None = None) -> dict:
    """Configuration pour l'interface d'administration : jamais le secret, seulement s'il est enregistré."""
    return {**config(d), "hasSecret": bool(client_secret())}


def _check_issuer(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    u = urlsplit(url)
    if not u.scheme or not u.hostname:
        raise iam.IamError("Adresse de l'émetteur invalide (ex. https://login.microsoftonline.com/<locataire>/v2.0).")
    if u.scheme != "https" and not auth.is_loopback(u.hostname) and u.hostname != "localhost":
        raise iam.IamError("L'émetteur doit être en HTTPS (seule une adresse locale de test peut être en HTTP).")
    return url


def set_config(changes: dict, by: str | None, ip: str | None = None) -> dict:
    """Enregistre la configuration (clés connues seulement). `clientSecret` : remplacé si fourni, effacé si "" ."""
    changes = dict(changes or {})
    secret = changes.pop("clientSecret", None)
    with auth._LOCK:
        d = auth.load()
        c = config(d)
        for k, v in changes.items():
            if k not in DEFAULTS:
                continue
            if k == "issuer":
                v = _check_issuer(v) if v else ""
            elif k in ("enabled", "jit", "enforce", "linkLocalByEmail"):
                v = bool(v)
            elif k == "clockSkew":
                v = max(0, min(600, int(v)))
            elif k == "defaultRole":
                v = iam.norm_role(v)
                if not iam.role_exists(d, v) or v == iam.OWNER:
                    raise iam.IamError("Rôle par défaut inconnu ou non permis.")
            elif k == "groupMap":
                v = _clean_map(d, v)
            elif k == "allowedDomains":
                v = sorted({str(x).strip().lower().lstrip("@") for x in (v or []) if str(x).strip()})
            elif k == "redirectUri" and v:
                if urlsplit(v).scheme not in ("http", "https"):
                    raise iam.IamError("Adresse de retour invalide.")
            else:
                v = str(v or "").strip()[:500]
            c[k] = v
        if c["enabled"] and not (c["issuer"] and c["clientId"]):
            raise iam.IamError("Renseigne l'émetteur et l'identifiant client avant d'activer la connexion unique.")
        d["oidc"] = c
        auth.save(d)
    if secret is not None:
        _set_secret(secret or None)
    _CACHE.clear()
    auth.audit("sso_configuree", by, ip, enabled=c["enabled"], issuer=c["issuer"], secret=secret is not None)
    return public_config()


def _clean_map(d: dict, rules) -> list[dict]:
    out = []
    for r in rules or []:
        g = str((r or {}).get("group") or "").strip()
        if not g:
            continue
        role = iam.norm_role((r or {}).get("role") or None)
        if role and (not iam.role_exists(d, role) or role == iam.OWNER):
            raise iam.IamError("Rôle inconnu ou non permis dans une règle de groupe.")
        teams = [t for t in (r or {}).get("teams") or [] if t in d["teams"]]
        out.append({"group": g[:300], "role": role, "teams": teams})
    return out


# ── Découverte et clés ────────────────────────────────────────────────────────
def _get_json(url: str) -> dict:
    try:
        r = httpx.get(url, timeout=HTTP_TIMEOUT, follow_redirects=False, headers={"Accept": "application/json"})
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise OidcError(f"Annuaire injoignable ou réponse invalide ({urlsplit(url).netloc}).", "unreachable") from e


def discovery(issuer: str) -> dict:
    k = "disc:" + issuer
    c = _CACHE.get(k)
    if c and time.time() - c["at"] < 3600:
        return c["data"]
    doc = _get_json(issuer + "/.well-known/openid-configuration")
    if (doc.get("issuer") or "").rstrip("/") != issuer.rstrip("/"):
        raise OidcError("L'émetteur annoncé par l'annuaire ne correspond pas à celui configuré.", "issuer")
    for f in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not doc.get(f):
            raise OidcError(f"Découverte incomplète : {f} manquant.", "discovery")
    _CACHE[k] = {"at": time.time(), "data": doc}
    return doc


def _jwks(uri: str, force: bool = False) -> list[dict]:
    k = "jwks:" + uri
    c = _CACHE.get(k)
    if c and not force and time.time() - c["at"] < 3600:
        return c["data"]
    if c and force and time.time() - c["at"] < JWKS_MIN_REFRESH:
        return c["data"]
    keys = _get_json(uri).get("keys") or []
    _CACHE[k] = {"at": time.time(), "data": keys}
    return keys


# ── Jetons JWT (JWS compact) ──────────────────────────────────────────────────
def _b64d(s: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*", s or ""):
        raise OidcError("Jeton mal formé.", "token")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _int(b64: str) -> int:
    return int.from_bytes(_b64d(b64), "big")


def _public_key(jwk: dict, alg: str):
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    kty = jwk.get("kty")
    if alg[:2] in ("RS", "PS"):
        if kty != "RSA":
            raise OidcError("Type de clé incompatible avec l'algorithme.", "signature")
        pub = rsa.RSAPublicNumbers(_int(jwk["e"]), _int(jwk["n"])).public_key()
        if pub.key_size < 2048:
            raise OidcError("Clé RSA trop courte.", "signature")
        return pub
    curve = {"ES256": ("P-256", ec.SECP256R1()), "ES384": ("P-384", ec.SECP384R1()), "ES512": ("P-521", ec.SECP521R1())}[alg]
    if kty != "EC" or jwk.get("crv") != curve[0]:
        raise OidcError("Type de clé incompatible avec l'algorithme.", "signature")
    return ec.EllipticCurvePublicNumbers(_int(jwk["x"]), _int(jwk["y"]), curve[1]).public_key()


def _verify_sig(alg: str, key, signing_input: bytes, sig: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    h = {"256": hashes.SHA256(), "384": hashes.SHA384(), "512": hashes.SHA512()}[alg[2:]]
    try:
        if alg.startswith("RS"):
            key.verify(sig, signing_input, padding.PKCS1v15(), h)
        elif alg.startswith("PS"):
            key.verify(sig, signing_input, padding.PSS(mgf=padding.MGF1(h), salt_length=h.digest_size), h)
        else:
            n = (key.curve.key_size + 7) // 8
            if len(sig) != 2 * n:
                return False
            key.verify(encode_dss_signature(int.from_bytes(sig[:n], "big"), int.from_bytes(sig[n:], "big")), signing_input, ec.ECDSA(h))
        return True
    except InvalidSignature:
        return False


def verify_id_token(token: str, issuer: str, client_id: str, jwks_uri: str, nonce: str | None, skew: int = 120,
                    now: float | None = None) -> dict:
    """Vérifie un jeton d'identité et renvoie ses claims. Lève OidcError au moindre doute."""
    parts = (token or "").split(".")
    if len(parts) != 3:
        raise OidcError("Jeton d'identité mal formé.", "token")
    try:
        header, claims = json.loads(_b64d(parts[0])), json.loads(_b64d(parts[1]))
    except ValueError as e:
        raise OidcError("Jeton d'identité illisible.", "token") from e
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise OidcError("Jeton d'identité illisible.", "token")
    alg = header.get("alg")
    if alg not in ALGS:
        raise OidcError(f"Algorithme de signature refusé : {alg}.", "signature")
    if header.get("crit"):
        raise OidcError("Extension de jeton non prise en charge.", "token")
    signing_input, sig = f"{parts[0]}.{parts[1]}".encode(), _b64d(parts[2])
    kid = header.get("kid")

    def candidates(keys):
        ks = [k for k in keys if (not k.get("use") or k.get("use") == "sig") and (not k.get("alg") or k.get("alg") == alg)]
        return [k for k in ks if k.get("kid") == kid] if kid else ks

    keys = candidates(_jwks(jwks_uri))
    if not keys and kid:  # rotation des clés chez le fournisseur : relecture (limitée)
        keys = candidates(_jwks(jwks_uri, force=True))
    if not keys:
        raise OidcError("Clé de signature inconnue.", "signature")
    ok = False
    for k in keys:
        try:
            ok = _verify_sig(alg, _public_key(k, alg), signing_input, sig)
        except (KeyError, ValueError, OidcError):
            ok = False
        if ok:
            break
    if not ok:
        raise OidcError("Signature du jeton d'identité invalide.", "signature")
    now = time.time() if now is None else now
    if (claims.get("iss") or "").rstrip("/") != issuer.rstrip("/"):
        raise OidcError("Émetteur du jeton inattendu.", "issuer")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if client_id not in auds:
        raise OidcError("Ce jeton n'est pas destiné à Seydam (audience).", "audience")
    if len(auds) > 1 and claims.get("azp") not in (None, client_id):
        raise OidcError("Partie autorisée (azp) inattendue.", "audience")
    for f in ("exp", "iat"):
        if not isinstance(claims.get(f), (int, float)):
            raise OidcError(f"Claim {f} manquant.", "token")
    if claims["exp"] < now - skew:
        raise OidcError("Jeton d'identité expiré (vérifie l'horloge de cet ordinateur).", "expired")
    if claims["iat"] > now + skew or (isinstance(claims.get("nbf"), (int, float)) and claims["nbf"] > now + skew):
        raise OidcError("Jeton d'identité émis dans le futur (vérifie l'horloge de cet ordinateur).", "clock")
    if nonce is not None and not secrets.compare_digest(str(claims.get("nonce") or "").encode(), nonce.encode()):
        raise OidcError("Nonce invalide : recommence la connexion.", "nonce")
    if not claims.get("sub"):
        raise OidcError("Identifiant (sub) manquant.", "token")
    return claims


# ── Flux de connexion ─────────────────────────────────────────────────────────
def _purge() -> None:
    now = time.time()
    for k in [k for k, f in _FLOWS.items() if f["exp"] < now]:
        _FLOWS.pop(k, None)


def begin(redirect_uri: str, next_url: str = "/") -> tuple[str, str]:
    """Prépare une connexion : renvoie (adresse de l'annuaire où rediriger, state à mettre en cookie)."""
    c = config()
    if not c["enabled"]:
        raise OidcError("La connexion unique n'est pas activée.", "disabled")
    doc = discovery(c["issuer"])
    _purge()
    if len(_FLOWS) > 5000:
        raise OidcError("Trop de connexions en cours : réessaie dans quelques minutes.", "busy")
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    nxt = next_url if isinstance(next_url, str) and next_url.startswith("/") and not next_url.startswith("//") and "\\" not in next_url else "/"
    _FLOWS[state] = {"nonce": nonce, "verifier": verifier, "exp": time.time() + FLOW_TTL, "next": nxt, "redirect": redirect_uri}
    q = {"response_type": "code", "client_id": c["clientId"], "redirect_uri": redirect_uri, "scope": c["scopes"] or "openid",
         "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"}
    sep = "&" if "?" in doc["authorization_endpoint"] else "?"
    return doc["authorization_endpoint"] + sep + urlencode(q), state


def finish(state: str, code: str, browser_state: str | None, ip: str | None = None) -> tuple[dict, str]:
    """Retour de l'annuaire : vérifie state (et le cookie du navigateur), échange le code, vérifie le jeton d'identité,
    puis trouve ou crée le compte. Renvoie (compte, adresse où revenir)."""
    f = _FLOWS.pop(state or "", None)
    if not f or f["exp"] < time.time():
        raise OidcError("Connexion expirée ou déjà utilisée : recommence.", "state")
    if not browser_state or not secrets.compare_digest(browser_state.encode(), state.encode()):
        raise OidcError("Cette connexion n'a pas été commencée dans ce navigateur : recommence.", "state")
    c = config()
    doc = discovery(c["issuer"])
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": f["redirect"], "code_verifier": f["verifier"],
            "client_id": c["clientId"]}
    sec, auth_hdr = client_secret(), None
    methods = doc.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    if sec:
        if "client_secret_basic" in methods or "client_secret_post" not in methods:
            from urllib.parse import quote
            auth_hdr = "Basic " + base64.b64encode(f"{quote(c['clientId'], safe='')}:{quote(sec, safe='')}".encode()).decode()
        else:
            data["client_secret"] = sec
    try:
        r = httpx.post(doc["token_endpoint"], data=data, timeout=HTTP_TIMEOUT, follow_redirects=False,
                       headers={"Accept": "application/json", **({"Authorization": auth_hdr} if auth_hdr else {})})
        tok = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise OidcError("Échange du code refusé par l'annuaire.", "token_exchange") from e
    if r.status_code != 200 or not tok.get("id_token"):
        raise OidcError(f"Échange du code refusé par l'annuaire ({tok.get('error') or r.status_code}).", "token_exchange")
    claims = verify_id_token(tok["id_token"], c["issuer"], c["clientId"], doc["jwks_uri"], f["nonce"], int(c["clockSkew"]))
    if doc.get("userinfo_endpoint") and tok.get("access_token"):
        try:  # informations complémentaires (adresse, groupes) ; le « sub » doit être le même
            ui = httpx.get(doc["userinfo_endpoint"], timeout=HTTP_TIMEOUT, headers={"Authorization": "Bearer " + tok["access_token"]}).json()
            if isinstance(ui, dict) and ui.get("sub") == claims["sub"]:
                claims = {**ui, **claims}
        except (httpx.HTTPError, ValueError):
            pass
    u = link_account(claims, c, ip)
    return u, f["next"]


# ── Comptes ───────────────────────────────────────────────────────────────────
def _groups(claims: dict, c: dict) -> list[str]:
    g = claims.get(c["groupsClaim"] or "groups")
    if isinstance(g, str):
        g = [g]
    return [str(x) for x in g or [] if isinstance(x, (str, int))]


def _login_name(claims: dict, c: dict) -> str:
    for k in (c["usernameClaim"], "preferred_username", "upn", "email"):
        v = claims.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return str(claims["sub"])


def _free_name(d: dict, raw: str) -> str:
    base = re.sub(r"[^a-z0-9._-]+", "-", raw.split("@")[0].lower()).strip("-._")[:28] or "compte"
    if not base[0].isalnum():
        base = "u" + base
    if len(base) < 2:
        base += "0"
    name, i = base, 2
    while auth.by_name(name, d):
        name, i = f"{base[:26]}{i}", i + 1
    return name


def link_account(claims: dict, c: dict | None = None, ip: str | None = None) -> dict:
    """Trouve (ou crée) le compte Seydam de cette identité, applique le mappage des groupes. Lève OidcError si refusé."""
    c = c or config()
    iss, sub = (claims.get("iss") or "").rstrip("/"), str(claims["sub"])
    login = _login_name(claims, c)
    email = claims.get("email") if isinstance(claims.get("email"), str) else None
    if c["allowedDomains"]:
        dom = (email or login).rsplit("@", 1)[-1].lower() if "@" in (email or login) else ""
        if dom not in c["allowedDomains"]:
            auth.audit("sso_refuse", None, ip, reason="domaine", login=login[:80])
            raise OidcError("Ce domaine n'est pas autorisé à se connecter.", "domain")
    groups = _groups(claims, c)
    with auth._LOCK:
        d = auth.load()
        u = next((x for x in d["users"].values() if (x.get("oidc") or {}).get("iss") == iss and (x.get("oidc") or {}).get("sub") == sub), None)
        how = "lien"
        if not u:  # compte provisionné par SCIM (même annuaire) portant cet identifiant : on le lie
            low = {login.lower(), (email or "").lower()} - {""}
            u = next((x for x in d["users"].values() if x.get("source") == "scim" and not x.get("oidc")
                      and ((x.get("scim") or {}).get("userName", "").lower() in low or (x.get("email") or "").lower() in low)), None)
            how = "scim"
        if not u and c["linkLocalByEmail"] and email and claims.get("email_verified") is True:
            u = next((x for x in d["users"].values() if not x.get("oidc") and (x.get("email") or "").lower() == email.lower()), None)
            how = "adresse"
        if u and u.get("disabled"):
            auth.audit("sso_refuse", u["id"], ip, reason="desactive")
            raise OidcError("Ce compte est désactivé.", "disabled_account")
        created = False
        if not u:
            if not c["jit"]:
                auth.audit("sso_refuse", None, ip, reason="aucun_compte", login=login[:80])
                raise OidcError("Aucun compte Seydam n'est associé à cette identité : demande à un administrateur de t'inviter.", "no_account")
            role = next((r["role"] for r in c["groupMap"] if r["group"] in groups and r.get("role")), None) or c["defaultRole"]
            if not iam.role_exists(d, role) or iam.norm_role(role) == iam.OWNER:
                role = iam.MEMBER
            name = _free_name(d, login)
            created = True
        else:
            name = u["name"]
    if created:
        if not iam.owners(d, active_only=False):
            raise OidcError(auth.SANS_ADMIN, "sans_admin")
        u = auth.create_user(name, None, role, str(claims.get("name") or login)[:60], ip=ip, source=c.get("source", "oidc"), email=email,
                             extra={"oidc": {"iss": iss, "sub": sub}})
        how = "creation"
    with auth._LOCK:
        d = auth.load()
        u = d["users"][u["id"]]
        u["oidc"] = {"iss": iss, "sub": sub, "login": login[:200], "last": time.time()}
        if email and not u.get("email"):
            u["email"] = email[:200]
        _apply_groups(d, u, groups, c)
        auth.save(d)
    auth.audit("sso_connexion", u["id"], ip, how=how, groups=len(groups))
    return u


def _apply_groups(d: dict, u: dict, groups: list[str], c: dict) -> None:
    """Équipes et rôle selon les règles : équipes gérées par une règle synchronisées à chaque connexion ; rôle de la
    première règle qui correspond (jamais pour un propriétaire, jamais propriétaire)."""
    managed = {t for r in c["groupMap"] for t in r.get("teams") or []}
    want = {t for r in c["groupMap"] if r["group"] in groups for t in r.get("teams") or []}
    for tid in managed:
        if tid in d["teams"]:
            iam.set_members(d, tid, add=[u["id"]] if tid in want else [], remove=[] if tid in want else [u["id"]])
    role = next((r["role"] for r in c["groupMap"] if r["group"] in groups and r.get("role")), None)
    if role and u["role"] != iam.OWNER and iam.role_exists(d, role) and iam.norm_role(role) != iam.OWNER and u["role"] != role:
        auth.audit("role_change", None, None, target=u["id"], old=u["role"], new=role, via="annuaire")
        u["role"] = role


def password_login_allowed(u: dict) -> bool:
    """Connexion unique obligatoire : seuls les propriétaires gardent le mot de passe local (compte de secours)."""
    from . import saml
    return not any(c["enabled"] and c["enforce"] for c in (config(), saml.config())) or iam.is_owner(u)


# ── Routes ────────────────────────────────────────────────────────────────────
def install(app) -> None:
    from . import auth_web

    def redirect_uri(req: Request) -> str:
        return config()["redirectUri"] or f"{req.url.scheme}://{req.headers.get('host', '')}/api/auth/oidc/callback"

    @app.get("/api/auth/oidc/start")
    def oidc_start(req: Request, next: str = "/"):  # noqa: A002 - paramètre d'URL
        try:
            url, state = begin(redirect_uri(req), next)
        except OidcError as e:
            return RedirectResponse("/login#sso_error=" + e.code, 303)
        r = RedirectResponse(url, 303)
        # SameSite=Lax : le retour de l'annuaire est une navigation venue d'un autre site, le cookie doit l'accompagner
        r.set_cookie(COOKIE, state, httponly=True, samesite="lax", secure=req.url.scheme == "https", path="/api/auth/oidc/",
                     max_age=FLOW_TTL)
        return r

    @app.get("/api/auth/oidc/callback")
    def oidc_callback(req: Request, state: str = "", code: str = "", error: str = ""):
        ip = req.client.host if req.client else None
        try:
            if error:
                raise OidcError("L'annuaire a refusé la connexion.", "denied")
            if not code:
                raise OidcError("Réponse de l'annuaire incomplète.", "state")
            u, nxt = finish(state, code, req.cookies.get(COOKIE), ip)
        except OidcError as e:
            auth.audit("sso_echec", None, ip, code=e.code, reason=str(e)[:160])
            r = RedirectResponse("/login#sso_error=" + e.code, 303)
            r.delete_cookie(COOKIE, path="/api/auth/oidc/")
            return r
        tok = auth.create_session(u["id"], ip, req.headers.get("user-agent", ""), "annuaire")
        r = RedirectResponse(nxt, 303)
        r.set_cookie(auth_web.COOKIE, tok, httponly=True, samesite="strict", secure=req.url.scheme == "https", path="/",
                     max_age=int(auth.policy()["sessionMaxDays"] * 86400))
        r.delete_cookie(COOKIE, path="/api/auth/oidc/")
        return r

    @app.get("/api/iam/oidc")
    def oidc_get(req: Request):
        return {**public_config(), "redirectUriDefault": f"{req.url.scheme}://{req.headers.get('host', '')}/api/auth/oidc/callback"}

    @app.put("/api/iam/oidc")
    async def oidc_put(req: Request):
        try:
            return set_config(await req.json(), (auth_web.current() or {}).get("id"), auth_web.CLIENT.get())
        except iam.IamError as e:
            raise HTTPException(e.status, str(e)) from e

    @app.post("/api/iam/oidc/test")
    def oidc_test():
        """Vérifie la découverte et les clés de l'annuaire configuré (sans se connecter)."""
        c = config()
        try:
            doc = discovery(_check_issuer(c["issuer"]))
            keys = _jwks(doc["jwks_uri"], force=True)
        except (OidcError, iam.IamError) as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "keys": len(keys), "pkce": "S256" in (doc.get("code_challenge_methods_supported") or ["S256"]),
                "authorization": doc["authorization_endpoint"], "userinfo": bool(doc.get("userinfo_endpoint"))}
