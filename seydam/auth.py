"""Comptes, sessions, double authentification (TOTP, codes de secours), clés d'accès (WebAuthn / passkeys)
et politique des utilisateurs de Seydam AI.

Tout reste sur la machine : ~/.seydam-ai/auth.json (droits restreints au compte système) et un journal d'audit
~/.seydam-ai/logs/audit.log. Aucun secret n'est stocké en clair : mots de passe hachés avec scrypt (sel par compte),
jetons de session, clés d'API, invitations et codes de secours stockés sous forme d'empreinte SHA-256.

Rôles et permissions : voir iam.py (organisation, équipes, rôles intégrés propriétaire / administrateur / membre /
lecteur, rôles personnalisés, permissions fines). Toute décision d'accès passe par `can(utilisateur, permission)`.
Anciens rôles (auth.json version 1) migrés automatiquement : admin → administrateur (le premier devient propriétaire),
membre → membre, invite → lecteur.

Mode solo : tant qu'il n'y a qu'un compte et que le serveur n'écoute que sur la boucle locale, l'ordinateur lui-même
est « connecté automatiquement » (désactivable). Dès que l'écoute s'ouvre au réseau, il faut se connecter.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import struct
import threading
import time
import uuid

from . import fichiers
from . import iam
from .config import P

ROLES = tuple(iam.BUILTIN)  # rôles intégrés ; les rôles personnalisés sont dans auth.json (voir iam.py)
DEFAULT_POLICY = {
    "sessionIdleHours": 12,        # déconnexion après 12 h sans activité
    "sessionMaxDays": 7,           # durée maximale d'une session, même active
    "require2fa": "none",          # none | admins | all
    "signup": "invite",            # invite | open | closed
    "autoLogin": True,             # mode solo : connexion automatique sur cet ordinateur
    "memberHostAccess": False,     # les membres peuvent-ils utiliser terminal, Atelier et Studio sur la machine hôte ?
    "inviteHours": 48,
}
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
LOCAL = {"id": "local", "name": "local", "display": "Cet ordinateur", "role": iam.OWNER, "implicit": True}
DISABLE_HOOKS: list = []  # appelés avec l'identifiant d'un compte désactivé (le serveur y arrête ses tâches en cours)
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
COMMON = set("""
123456789012 1234567890123 12345678910 azertyuiopqs azertyuiop12 qwertyuiop12 motdepasse123 motdepasse1234 password1234
password12345 passwordpassword 000000000000 111111111111 abcdefghijkl abc123abc123 iloveyou1234 jetaime12345 soleil123456
bonjour12345 administrateur admin1234567 adminadmin12 changeme1234 welcome12345 letmein12345 football1234 qwerty123456
azerty123456 1q2w3e4r5t6y 1qaz2wsx3edc motdepasse!! password123! seydamai1234 seydam123456 correcthorsebatterystaple
""".split())

_LOCK = threading.RLock()
_FILE = lambda: P.home / "auth.json"  # noqa: E731
LISTEN = {"host": "127.0.0.1", "proxy": False}  # renseigné par serve() : boucle locale, réseau, ou derrière un proxy inverse
_IP_FAILS: dict[str, list[float]] = {}   # adresse → horodatages des échecs récents
_PENDING: dict[str, dict] = {}           # connexions en attente du 2e facteur
_CHALLENGES: dict[str, dict] = {}        # défis WebAuthn en cours


class AuthError(Exception):
    """Erreur présentable telle quelle à l'utilisateur."""

    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ── Stockage ──────────────────────────────────────────────────────────────────
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _empty() -> dict:
    d = {"version": iam.VERSION, "users": {}, "sessions": {}, "invites": {}, "apikeys": {}, "projects": {}, "policy": dict(DEFAULT_POLICY)}
    iam.defaults(d)
    return d


def _apres_reprise(d: dict) -> None:
    """Version précédente reprise après un fichier abîmé : une session fermée entre-temps ne doit pas revivre."""
    d["sessions"] = {}


def load() -> dict:
    with _LOCK:
        # Seul un fichier ABSENT veut dire « aucun compte ». Abîmé ou illisible : on s'arrête avec une erreur, sinon Seydam
        # se croirait neuf, donc ouvert sans mot de passe.
        try:
            d = fichiers.lire_json(_FILE(), _apres_reprise)
        except FileNotFoundError:
            return _empty()
        d.setdefault("version", 1)
        for k, v in _empty().items():
            if k not in ("version", "org"):
                d.setdefault(k, v)
        d["policy"] = {**DEFAULT_POLICY, **d.get("policy", {})}
        old = d["version"]
        if iam.migrate(d):
            # migration transparente vers l'IAM : copie de l'ancien fichier gardée une fois, puis enregistrement
            if old < iam.VERSION:
                bak = _FILE().with_name("auth.json.avant-iam.bak")
                if not bak.exists():
                    try:
                        bak.write_bytes(_FILE().read_bytes())  # pas encore réenregistré : copie exacte
                        os.chmod(bak, 0o600)
                    except OSError:
                        pass
                audit("migration_iam", None, None, version=iam.VERSION, owner=d.get("legacyOwner"))
            save(d)
        return d


def save(d: dict) -> None:
    with _LOCK:
        P.home.mkdir(parents=True, exist_ok=True)
        fichiers.ecrire(_FILE(), json.dumps(d, ensure_ascii=False, indent=1), prive=True)


def audit(event: str, uid: str | None = None, ip: str | None = None, **details) -> None:
    """Journal d'audit (une ligne JSON par évènement, jamais de secret)."""
    try:
        P.logs.mkdir(parents=True, exist_ok=True)
        with open(P.logs / "audit.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time()), "event": event, "user": uid, "ip": ip, **details}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def audit_tail(n: int = 200) -> list[dict]:
    try:
        lines = (P.logs / "audit.log").read_text(encoding="utf-8").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for l in reversed(lines):
        try:
            out.append(json.loads(l))
        except ValueError:
            pass
    return out


def audit_search(event: str = "", user: str = "", since: float | None = None, until: float | None = None, q: str = "",
                 limit: int = 1000) -> list[dict]:
    """Journal filtré (le plus récent d'abord) : type d'évènement (préfixe), compte (identifiant), période, texte libre."""
    try:
        lines = (P.logs / "audit.log").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out, q = [], (q or "").lower()
    for l in reversed(lines):
        try:
            e = json.loads(l)
        except ValueError:
            continue
        if event and not str(e.get("event", "")).startswith(event):
            continue
        if user and e.get("user") != user and e.get("target") != user:
            continue
        if since and e.get("t", 0) < since or until and e.get("t", 0) > until:
            continue
        if q and q not in l.lower():
            continue
        out.append(e)
        if len(out) >= limit:
            break
    return out


# ── Mots de passe ─────────────────────────────────────────────────────────────
def hash_password(pw: str) -> dict:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, maxmem=128 * 1024 * 1024, dklen=32, **SCRYPT)
    return {"alg": "scrypt", "salt": _b64(salt), "hash": _b64(h), **SCRYPT}


def check_password(pw: str, rec: dict | None) -> bool:
    rec = rec or {"salt": _b64(b"0" * 16), "hash": _b64(b"0" * 32), **SCRYPT}  # calcul factice : même durée si le compte n'existe pas
    h = hashlib.scrypt(pw.encode(), salt=_unb64(rec["salt"]), n=rec["n"], r=rec["r"], p=rec["p"], maxmem=128 * 1024 * 1024, dklen=32)
    return hmac.compare_digest(h, _unb64(rec["hash"])) and "alg" in rec


def password_problem(pw: str, name: str = "") -> str | None:
    """Politique : longueur avant tout (12 caractères minimum), refus des mots de passe connus ou évidents.
    Pas de règles de complexité arbitraires : une phrase de passe longue est la meilleure option."""
    if len(pw) < 12:
        return "Le mot de passe doit faire au moins 12 caractères (une phrase de passe est idéale)."
    if len(pw) > 256:
        return "Mot de passe trop long (256 caractères maximum)."
    low = pw.lower()
    if low in COMMON or len(set(low)) <= 3:
        return "Ce mot de passe est trop courant ou trop simple."
    if name and len(name) >= 3 and name.lower() in low:
        return "Le mot de passe ne doit pas contenir ton identifiant."
    if "seydam" in low and len(low) < 16:
        return "Évite le nom de l'application dans un mot de passe court."
    seq = "abcdefghijklmnopqrstuvwxyz0123456789azertyuiopqsdfghjklmwxcvbnqwertyuiopasdfghjklzxcvbnm"
    if any(low[i:i + 8] in seq for i in range(0, max(1, len(low) - 7))) and len(set(low)) < 10:
        return "Évite les suites de touches ou de chiffres."
    return None


# ── Utilisateurs ──────────────────────────────────────────────────────────────
def role_label(rid: str | None, d: dict | None = None) -> str:
    r = iam.role_def(d or load(), rid)
    return r["name"] if r else str(rid or "")


def permissions(u: dict | None, d: dict | None = None) -> set[str]:
    """Permissions effectives d'un compte (voir iam.permissions)."""
    if u and u.get("implicit"):
        return set(iam.ALL)
    return iam.permissions(u, d or load())


def can(u: dict | None, perm: str, d: dict | None = None) -> bool:
    """LA vérification d'accès : utilisée par la garde des routes, les routes elles-mêmes et l'interface (liste des permissions)."""
    return perm in permissions(u, d)


def public(u: dict, d: dict | None = None) -> dict:
    """Vue sans secret d'un utilisateur (pour l'interface et l'administration)."""
    if u.get("implicit"):
        return {k: u[k] for k in ("id", "name", "display", "role")} | {"implicit": True, "twofa": False, "passkeys": [],
                                                                         "perms": sorted(iam.ALL), "owner": True}
    d = d or load()
    return {"id": u["id"], "name": u["name"], "display": u.get("display") or u["name"], "role": u["role"],
            "roleLabel": role_label(u["role"], d), "disabled": bool(u.get("disabled")), "created": u["created"],
            "lastLogin": u.get("lastLogin"), "twofa": bool((u.get("totp") or {}).get("enabled")),
            "recoveryLeft": len(u.get("recovery") or []), "owner": iam.is_owner(u),
            "perms": sorted(iam.permissions(u, d)), "extraPerms": sorted(u.get("perms") or []),
            "teams": iam.user_teams(d, u["id"], inherited=False), "source": u.get("source") or "local", "email": u.get("email"),
            "sso": bool(u.get("oidc") or u.get("ldap")), "ldap": bool(u.get("ldap")), "localLogin": bool(u.get("pw")),
            "passkeys": [{"id": k["id"], "name": k["name"], "created": k["created"], "lastUsed": k.get("lastUsed")} for k in u.get("passkeys", [])]}


# ── préférences d'interface, par compte (langue…) ; « Cet ordinateur » sans compte : localPrefs ──
UI_LANGS = ("auto", "fr", "en", "es", "de", "it", "pt", "ar", "nl", "tr", "pl", "ru", "zh", "ja")


def get_prefs(uid: str, d: dict | None = None) -> dict:
    d = d or load()
    if uid == LOCAL["id"]:
        return dict(d.get("localPrefs") or {})
    return dict((d["users"].get(uid) or {}).get("prefs") or {})


GUIDES = ("chat", "atelier", "studio", "sentinelle", "veille", "competences", "connaissances", "progres", "reglages")  # espaces dont le guide a été vu (voir ui/guides.js)


def set_prefs(uid: str, lang: str | None = None, guides: list | None = None, masquees: list | None = None, entourage: bool | None = None) -> dict:
    """Enregistre les préférences connues (les autres clés sont ignorées) et renvoie l'ensemble."""
    if lang is not None and lang not in UI_LANGS:
        raise AuthError("Langue inconnue.")
    with _LOCK:
        d = load()
        if uid == LOCAL["id"]:
            p = d.setdefault("localPrefs", {})
        else:
            u = d["users"].get(uid)
            if not u:
                raise AuthError("Compte introuvable.", 404)
            p = u.setdefault("prefs", {})
        if lang is not None:
            p["lang"] = lang
        if isinstance(guides, list):  # ajoutés à ceux déjà vus, sur n'importe quel appareil
            p["guides"] = [g for g in GUIDES if g in guides or g in (p.get("guides") or [])]
        if isinstance(masquees, list):  # fonctions que ce compte ne veut pas voir (voir fonctions.py)
            from .fonctions import CHEMINS
            p["masquees"] = [f for f in CHEMINS if f in masquees]
        if isinstance(entourage, bool):  # Seydam peut retenir de lui-même ce qui concerne les proches (voir conscience.py)
            p["entourage"] = entourage
        save(d)
        return dict(p)


def users(d: dict | None = None) -> list[dict]:
    d = d or load()
    return sorted(d["users"].values(), key=lambda u: u["created"])


def active_users(d: dict | None = None) -> list[dict]:
    return [u for u in users(d) if not u.get("disabled")]


def first_admin(d: dict | None = None) -> dict | None:
    """Premier propriétaire (à défaut, premier administrateur)."""
    us = users(d)
    return next((u for u in us if u["role"] == iam.OWNER), None) or next((u for u in us if u["role"] in iam.ADMIN_LIKE), None)


def legacy_owner() -> str:
    """Propriétaire des données d'avant les comptes (conversations, mémoires) : le premier administrateur, retenu
    au moment de la migration vers l'IAM (il ne change pas si la propriété de l'instance change ensuite)."""
    d = load()
    if d.get("legacyOwner") in d["users"]:
        return d["legacyOwner"]
    a = first_admin(d)
    return a["id"] if a else LOCAL["id"]


def get_user(uid: str, d: dict | None = None) -> dict | None:
    if uid == LOCAL["id"]:
        return dict(LOCAL) if not (d or load())["users"] else None
    return (d or load())["users"].get(uid)


def by_name(name: str, d: dict | None = None) -> dict | None:
    name = (name or "").strip().lower()
    return next((u for u in (d or load())["users"].values() if u["name"] == name), None)


SANS_ADMIN = "Crée d'abord le compte administrateur de Seydam (Réglages → Compte), puis connecte l'annuaire."


def create_user(name: str, password: str | None, role: str = "membre", display: str = "", by: str | None = None, ip: str | None = None,
                source: str = "local", email: str | None = None, extra: dict | None = None) -> dict:
    """Crée un compte. password=None : compte sans mot de passe local (connexion unique ou provisionnement SCIM).
    Le premier compte administrateur de l'instance devient propriétaire."""
    name = (name or "").strip().lower()
    if not NAME_RE.match(name):
        raise AuthError("Identifiant : 2 à 32 caractères, lettres minuscules, chiffres, point, tiret ou souligné.")
    role = iam.norm_role(role)
    if password is not None and (pb := password_problem(password, name)):
        raise AuthError(pb)
    with _LOCK:
        d = load()
        if not iam.role_exists(d, role):
            raise AuthError("Rôle inconnu.")
        if source != "local" and not iam.owners(d, active_only=False):
            # sinon la première personne venue de l'annuaire prendrait la place de celle qui a installé Seydam
            raise AuthError(SANS_ADMIN, 409)
        if role in iam.ADMIN_LIKE and not iam.owners(d, active_only=False):
            role = iam.OWNER
        if by_name(name, d):
            raise AuthError("Cet identifiant est déjà pris.")
        u = {"id": uuid.uuid4().hex[:16], "name": name, "display": (display or name).strip()[:60], "role": role,
             "pw": hash_password(password) if password is not None else None, "created": time.time(), "handle": _b64(os.urandom(16)),
             "failed": 0, "lockedUntil": 0, "passkeys": [], "recovery": [], "totp": None, "disabled": False,
             "perms": [], "models": {}, "source": source, "email": (email or None) and str(email)[:200], **(extra or {})}
        d["users"][u["id"]] = u
        save(d)
    audit("compte_cree", by or u["id"], ip, target=u["id"], name=name, role=role, source=source)
    return u


def needs_setup() -> bool:
    return not load()["users"]


def set_password(uid: str, new: str, old: str | None = None, by: str | None = None, ip: str | None = None, keep_session: str | None = None) -> None:
    """Change le mot de passe et ferme les autres sessions du compte (sauf la session en cours si elle est donnée)."""
    with _LOCK:
        d = load()
        u = d["users"].get(uid)
        if not u:
            raise AuthError("Compte introuvable.", 404)
        if old is not None and not check_password(old, u["pw"]):
            raise AuthError("Mot de passe actuel incorrect.", 403)
        if pb := password_problem(new, u["name"]):
            raise AuthError(pb)
        u["pw"] = hash_password(new)
        u["failed"], u["lockedUntil"] = 0, 0
        save(d)
    revoke_user_sessions(uid, keep=keep_session)
    audit("mot_de_passe_change", by or uid, ip, target=uid)


def update_user(uid: str, by: dict | None, ip: str | None = None, role: str | None = None, disabled: bool | None = None,
                display: str | None = None, perms: list | None = None, email: str | None = None) -> dict:
    """Modifie un compte. Protections : seul un propriétaire touche au rôle d'un propriétaire ou nomme un propriétaire ;
    il reste toujours au moins un propriétaire actif ; on ne se désactive pas soi-même. by=None : système (SCIM, console)."""
    role = iam.norm_role(role)
    by_id = (by or {}).get("id")
    with _LOCK:
        d = load()
        u = d["users"].get(uid)
        if not u:
            raise AuthError("Compte introuvable.", 404)
        by_owner = by is None or iam.is_owner(d["users"].get(by_id) or by)
        is_own = u["role"] == iam.OWNER
        last_owner = is_own and not u.get("disabled") and len(iam.owners(d)) == 1
        changed_role = role is not None and role != u["role"]
        if (changed_role or (perms is not None and is_own)) and is_own and not by_owner:
            raise AuthError("Seul un propriétaire peut modifier le rôle d'un propriétaire.", 403)
        if disabled and is_own and not by_owner:
            raise AuthError("Seul un propriétaire peut désactiver un propriétaire.", 403)
        if changed_role:
            if not iam.role_exists(d, role):
                raise AuthError("Rôle inconnu.")
            if role == iam.OWNER and not by_owner:
                raise AuthError("Seul un propriétaire peut nommer un propriétaire.", 403)
            if last_owner:
                raise AuthError("Impossible : c'est le dernier propriétaire. Nomme d'abord un autre propriétaire.")
            audit("role_change", by_id, ip, target=uid, old=u["role"], new=role)
            u["role"] = role
        if perms is not None:
            try:
                new = iam._clean_perms(perms)
            except iam.IamError as e:
                raise AuthError(str(e)) from e
            if new != sorted(u.get("perms") or []):
                audit("permissions_modifiees", by_id, ip, target=uid, perms=new)
                u["perms"] = new
        if disabled is not None and bool(disabled) != bool(u.get("disabled")):
            if disabled and (last_owner or uid == by_id):
                raise AuthError("Impossible de désactiver ce compte (dernier propriétaire ou ton propre compte).")
            u["disabled"] = bool(disabled)
            audit("compte_desactive" if disabled else "compte_reactive", by_id, ip, target=uid)
        if display is not None:
            u["display"] = display.strip()[:60] or u["name"]
        if email is not None:
            u["email"] = str(email)[:200] or None
        save(d)
    if changed_role or disabled:
        revoke_user_sessions(uid)
    if disabled:
        cut_access(uid)
    return u


def cut_access(uid: str) -> None:
    """Compte désactivé : sessions, clés d'API et tâches en cours coupées immédiatement."""
    revoke_user_sessions(uid)
    with _LOCK:
        d = load()
        n = len(d["apikeys"])
        d["apikeys"] = {h: k for h, k in d["apikeys"].items() if k["uid"] != uid}
        if len(d["apikeys"]) != n:
            save(d)
    for hook in list(DISABLE_HOOKS):
        try:
            hook(uid)
        except Exception:  # noqa: BLE001 - une coupure ne doit jamais échouer à moitié
            pass


# ── Verrouillage progressif ───────────────────────────────────────────────────
IP_WINDOW, IP_MAX = 900, 20  # 20 échecs en 15 min depuis une adresse : blocage


def ip_blocked(ip: str | None) -> bool:
    if not ip:
        return False
    now = time.time()
    fails = [t for t in _IP_FAILS.get(ip, []) if now - t < IP_WINDOW]
    _IP_FAILS[ip] = fails
    return len(fails) >= IP_MAX


def _ip_fail(ip: str | None) -> None:
    if ip:
        _IP_FAILS.setdefault(ip, []).append(time.time())


def _lock_delay(failed: int) -> int:
    """Après 5 échecs : 30 s, puis le double à chaque échec, plafonné à 1 h."""
    return 0 if failed < 5 else min(3600, 30 * 2 ** (failed - 5))


def _wait_msg(until: float) -> str:
    s = max(1, int(until - time.time()))
    return f"Trop de tentatives. Réessaie dans {s} s." if s < 90 else f"Trop de tentatives. Réessaie dans {round(s / 60)} min."


# ── Connexion ─────────────────────────────────────────────────────────────────
def login_password(name: str, password: str, ip: str | None = None) -> dict:
    """Vérifie identifiant + mot de passe. Renvoie {"user"} si c'est fini, {"pending", "methods"} si un 2e facteur est requis."""
    if ip_blocked(ip):
        audit("connexion_bloquee_ip", None, ip)
        raise AuthError("Trop de tentatives depuis cette adresse. Réessaie dans quelques minutes.", 429)
    with _LOCK:
        d = load()
        u = by_name(name, d)
        if u and u.get("lockedUntil", 0) > time.time():
            check_password(password, None)
            raise AuthError(_wait_msg(u["lockedUntil"]), 429)
        ok = check_password(password, u["pw"] if u else None)
        if not ok or not u or u.get("disabled"):
            _ip_fail(ip)
            if u and not ok:
                u["failed"] = u.get("failed", 0) + 1
                u["lockedUntil"] = time.time() + _lock_delay(u["failed"]) if _lock_delay(u["failed"]) else 0
                save(d)
            audit("connexion_echec", u["id"] if u else None, ip, name=(name or "")[:40], reason="desactive" if u and ok else "mot_de_passe")
            raise AuthError("Identifiant ou mot de passe incorrect." if not (u and ok) else "Ce compte est désactivé.", 401 if not (u and ok) else 403)
        u["failed"], u["lockedUntil"] = 0, 0
        save(d)
    _sso_guard(u, ip)
    return second_factor_or_user(u, ip)


def second_factor_or_user(u: dict, ip: str | None = None) -> dict:
    """Mot de passe vérifié (ici ou par l'annuaire LDAP) : compte prêt, ou deuxième facteur à demander."""
    if (u.get("totp") or {}).get("enabled"):
        tok = secrets.token_urlsafe(24)
        _PENDING[_h(tok)] = {"uid": u["id"], "exp": time.time() + 300, "tries": 0, "ip": ip}
        return {"pending": tok, "methods": ["totp", "recovery"]}
    return {"user": u}


def _sso_guard(u: dict, ip: str | None) -> None:
    """Connexion unique obligatoire, ou compte d'annuaire LDAP : mot de passe et clé d'accès locaux refusés (voir ldap.local_login_allowed)."""
    from . import ldap, oidc
    if not ldap.local_login_allowed(u):
        audit("connexion_echec", u["id"], ip, reason="compte_annuaire")
        raise AuthError("Ce compte se connecte avec l'annuaire de l'entreprise.", 403)
    if not oidc.password_login_allowed(u):
        audit("connexion_echec", u["id"], ip, reason="sso_obligatoire")
        raise AuthError("Connexion par l'annuaire de l'entreprise obligatoire pour ce compte.", 403)


def login_second_factor(pending: str, code: str, ip: str | None = None) -> dict:
    p = _PENDING.get(_h(pending or ""))
    if not p or p["exp"] < time.time():
        _PENDING.pop(_h(pending or ""), None)
        raise AuthError("Session de connexion expirée : recommence.", 401)
    p["tries"] += 1
    if p["tries"] > 5:
        _PENDING.pop(_h(pending), None)
        raise AuthError("Trop d'essais : recommence la connexion.", 429)
    u = get_user(p["uid"])
    code = re.sub(r"\s", "", code or "")
    if u and (totp_check(u["id"], code) or use_recovery(u["id"], code)):
        _PENDING.pop(_h(pending), None)
        return {"user": get_user(u["id"])}
    _ip_fail(ip)
    audit("double_auth_echec", p["uid"], ip)
    raise AuthError("Code incorrect.", 401)


# ── Sessions ──────────────────────────────────────────────────────────────────
def create_session(uid: str, ip: str | None, ua: str, method: str) -> str:
    tok = secrets.token_urlsafe(32)
    with _LOCK:
        d = load()
        d["sessions"][_h(tok)] = {"uid": uid, "created": time.time(), "last": time.time(), "ip": ip, "ua": (ua or "")[:160], "method": method}
        if uid in d["users"]:
            d["users"][uid]["lastLogin"] = time.time()
        _purge(d)
        save(d)
    audit("connexion", uid, ip, method=method)
    return tok


def _purge(d: dict) -> None:
    pol, now = d["policy"], time.time()
    for k, s in list(d["sessions"].items()):
        if now - s["last"] > pol["sessionIdleHours"] * 3600 or now - s["created"] > pol["sessionMaxDays"] * 86400:
            d["sessions"].pop(k)
    for k, i in list(d["invites"].items()):
        if i["expires"] < now or i.get("used"):
            if now - i["expires"] > 30 * 86400:
                d["invites"].pop(k)


def session_user(tok: str | None) -> tuple[dict | None, dict | None]:
    """(utilisateur, session) pour un jeton de cookie valide, sinon (None, None). Expiration glissante et absolue."""
    if not tok:
        return None, None
    k = _h(tok)
    with _LOCK:
        d = load()
        s = d["sessions"].get(k)
        if not s:
            return None, None
        pol, now = d["policy"], time.time()
        if now - s["last"] > pol["sessionIdleHours"] * 3600 or now - s["created"] > pol["sessionMaxDays"] * 86400:
            d["sessions"].pop(k); save(d)
            return None, None
        u = d["users"].get(s["uid"])
        if not u or u.get("disabled"):
            d["sessions"].pop(k); save(d)
            return None, None
        if now - s["last"] > 60:  # on n'écrit pas à chaque requête
            s["last"] = now; save(d)
        return u, {**s, "key": k}


def revoke_session(tok_or_key: str, uid: str | None = None) -> bool:
    with _LOCK:
        d = load()
        k = tok_or_key if tok_or_key in d["sessions"] else _h(tok_or_key)
        s = d["sessions"].get(k)
        if not s or (uid and s["uid"] != uid):
            return False
        d["sessions"].pop(k); save(d)
    return True


def revoke_user_sessions(uid: str, keep: str | None = None) -> None:
    with _LOCK:
        d = load()
        d["sessions"] = {k: s for k, s in d["sessions"].items() if s["uid"] != uid or (keep and k == keep)}
        save(d)


def list_sessions(uid: str, current_key: str | None = None) -> list[dict]:
    d = load()
    return sorted([{"id": k[:16], "key": k, "created": s["created"], "last": s["last"], "ip": s["ip"], "ua": s["ua"], "method": s["method"],
                    "current": k == current_key} for k, s in d["sessions"].items() if s["uid"] == uid], key=lambda x: -x["last"])


def needs_2fa_enrollment(u: dict, d: dict | None = None) -> bool:
    if u.get("implicit") or (u.get("totp") or {}).get("enabled") or u.get("passkeys"):
        return False
    if u.get("oidc") and not u.get("ldap") and not u.get("pw"):
        return False  # compte de l'annuaire sans mot de passe local : la double authentification est celle de l'annuaire
    req = (d or load())["policy"]["require2fa"]
    return req == "all" or (req == "admins" and u.get("role") in iam.ADMIN_LIKE)


# ── Clés d'API personnelles (API compatible OpenAI, scripts) ──────────────────
def create_api_key(uid: str, name: str) -> str:
    tok = "sk-seydam-" + secrets.token_urlsafe(30)
    with _LOCK:
        d = load()
        d["apikeys"][_h(tok)] = {"uid": uid, "name": (name or "Clé")[:40], "created": time.time(), "lastUsed": None, "prefix": tok[:14]}
        save(d)
    audit("cle_api_creee", uid, None, name=name)
    return tok


def api_key_user(tok: str | None) -> dict | None:
    if not tok or not tok.startswith("sk-seydam-"):
        return None
    with _LOCK:
        d = load()
        k = d["apikeys"].get(_h(tok))
        if not k:
            return None
        u = d["users"].get(k["uid"])
        if not u or u.get("disabled"):
            return None
        if not k["lastUsed"] or time.time() - k["lastUsed"] > 300:
            k["lastUsed"] = time.time(); save(d)
        return u


def list_api_keys(uid: str) -> list[dict]:
    return [{"id": h[:16], "name": k["name"], "created": k["created"], "lastUsed": k["lastUsed"], "prefix": k["prefix"]}
            for h, k in load()["apikeys"].items() if k["uid"] == uid]


def revoke_api_key(uid: str, kid: str) -> bool:
    with _LOCK:
        d = load()
        h = next((h for h, k in d["apikeys"].items() if h[:16] == kid and k["uid"] == uid), None)
        if not h:
            return False
        d["apikeys"].pop(h); save(d)
    audit("cle_api_revoquee", uid, None)
    return True


# ── TOTP (application d'authentification) et codes de secours ─────────────────
def totp_code(secret: str, counter: int, digits: int = 6) -> str:
    h = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 15
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def totp_begin(uid: str) -> dict:
    """Prépare l'activation : secret (pas encore actif), lien otpauth et QR code en SVG généré localement."""
    secret = base64.b32encode(os.urandom(20)).decode()
    with _LOCK:
        d = load()
        u = d["users"][uid]
        u["totp"] = {"secret": secret, "enabled": False, "last": 0}
        save(d)
    uri = f"otpauth://totp/Seydam%20AI:{u['name']}?secret={secret}&issuer=Seydam%20AI&digits=6&period=30"
    svg = None
    try:
        import io
        import segno
        buf = io.BytesIO()
        segno.make(uri, error="m").save(buf, kind="svg", scale=5, border=2, dark="#0f766e", xmldecl=False, svgns=True, omitsize=True)  # la page donne la taille : sans viewBox, le code serait rogné
        svg = buf.getvalue().decode()
    except ImportError:
        pass
    return {"secret": secret, "uri": uri, "svg": svg}


def totp_check(uid: str, code: str) -> bool:
    """Code TOTP valide (fenêtre ±30 s), jamais deux fois le même (anti-rejeu)."""
    if not re.fullmatch(r"\d{6}", code or ""):
        return False
    with _LOCK:
        d = load()
        u = d["users"].get(uid)
        t = (u or {}).get("totp") or {}
        if not t.get("secret"):
            return False
        now = int(time.time() // 30)
        for c in (now - 1, now, now + 1):
            if c > t.get("last", 0) and hmac.compare_digest(totp_code(t["secret"], c), code):
                t["last"] = c
                save(d)
                return True
    return False


def totp_enable(uid: str, code: str, ip: str | None = None) -> list[str]:
    u = get_user(uid)
    if not u or not (u.get("totp") or {}).get("secret"):
        raise AuthError("Commence par scanner le QR code.")
    if not totp_check(uid, code):
        raise AuthError("Code incorrect : vérifie l'heure de ton téléphone et réessaie.")
    with _LOCK:
        d = load()
        d["users"][uid]["totp"]["enabled"] = True
        save(d)
    audit("double_auth_activee", uid, ip)
    return new_recovery_codes(uid)


def totp_disable(uid: str, password: str, ip: str | None = None, verified: bool = False) -> None:
    """verified : mot de passe déjà vérifié (par l'annuaire, pour un compte sans mot de passe local)."""
    with _LOCK:
        d = load()
        u = d["users"][uid]
        if not verified and not check_password(password, u["pw"]):
            raise AuthError("Mot de passe incorrect.", 403)
        if needs_2fa_policy(u, d) and not u.get("passkeys"):
            raise AuthError("La politique impose la double authentification pour ton compte.")
        u["totp"] = None
        u["recovery"] = []
        save(d)
    audit("double_auth_desactivee", uid, ip)


def needs_2fa_policy(u: dict, d: dict) -> bool:
    req = d["policy"]["require2fa"]
    return req == "all" or (req == "admins" and u.get("role") in iam.ADMIN_LIKE)


def new_recovery_codes(uid: str) -> list[str]:
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(10)]
    with _LOCK:
        d = load()
        d["users"][uid]["recovery"] = [_h(c) for c in codes]
        save(d)
    audit("codes_secours_generes", uid, None)
    return codes


def use_recovery(uid: str, code: str) -> bool:
    code = (code or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}", code):
        return False
    with _LOCK:
        d = load()
        u = d["users"].get(uid)
        if not u or _h(code) not in u.get("recovery", []):
            return False
        u["recovery"].remove(_h(code))
        save(d)
    audit("code_secours_utilise", uid, None, restants=len(u["recovery"]))
    return True


# ── Clés d'accès WebAuthn (passkeys : Windows Hello, clé de sécurité, téléphone) ──
# WebAuthn n'existe que dans un « contexte sécurisé » : http://localhost (ou 127.0.0.1) ou HTTPS.
# L'identifiant de la partie de confiance (rp_id) est le nom d'hôte affiché dans le navigateur : une clé enrôlée
# sur « localhost » ne sert pas sur « 192.168.1.10 » (et inversement).
def _challenge(key: str, data: dict) -> None:
    now = time.time()
    for k in [k for k, v in _CHALLENGES.items() if v["exp"] < now]:
        _CHALLENGES.pop(k, None)
    _CHALLENGES[key] = {**data, "exp": now + 300}


def passkey_register_options(uid: str, rp_id: str) -> dict:
    import webauthn
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                          UserVerificationRequirement)
    u = get_user(uid)
    opts = webauthn.generate_registration_options(
        rp_id=rp_id, rp_name="Seydam AI", user_name=u["name"], user_id=_unb64(u["handle"]), user_display_name=u.get("display") or u["name"],
        authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.REQUIRED,
                                                               user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=_unb64(k["id"])) for k in u.get("passkeys", [])])
    _challenge("reg:" + uid, {"challenge": opts.challenge, "rp_id": rp_id})
    return json.loads(webauthn.options_to_json(opts))


def passkey_register_verify(uid: str, credential: dict, origin: str, name: str, ip: str | None = None) -> dict:
    import webauthn
    c = _CHALLENGES.pop("reg:" + uid, None)
    if not c or c["exp"] < time.time():
        raise AuthError("Délai dépassé : recommence l'enrôlement.")
    try:
        v = webauthn.verify_registration_response(credential=credential, expected_challenge=c["challenge"], expected_rp_id=c["rp_id"],
                                                  expected_origin=origin, require_user_verification=True)
    except Exception as e:  # noqa: BLE001 - la bibliothèque lève plusieurs types d'erreurs
        audit("cle_acces_refusee", uid, ip, reason=str(e)[:120])
        raise AuthError(f"Enrôlement refusé : {e}") from e
    k = {"id": _b64(v.credential_id), "pub": _b64(v.credential_public_key), "count": v.sign_count, "rp": c["rp_id"],
         "name": (name or "Clé d'accès").strip()[:40], "created": time.time(), "lastUsed": None,
         "transports": credential.get("response", {}).get("transports") or []}
    with _LOCK:
        d = load()
        d["users"][uid].setdefault("passkeys", []).append(k)
        save(d)
    audit("cle_acces_ajoutee", uid, ip, name=k["name"], rp=k["rp"])
    return {"id": k["id"], "name": k["name"], "created": k["created"]}


def passkey_login_options(rp_id: str) -> dict:
    import webauthn
    from webauthn.helpers.structs import UserVerificationRequirement
    opts = webauthn.generate_authentication_options(rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    cid = secrets.token_urlsafe(16)
    _challenge("auth:" + cid, {"challenge": opts.challenge, "rp_id": rp_id})
    return {"ceremony": cid, "options": json.loads(webauthn.options_to_json(opts))}


def passkey_login_verify(ceremony: str, credential: dict, origin: str, ip: str | None = None) -> dict:
    import webauthn
    if ip_blocked(ip):
        raise AuthError("Trop de tentatives depuis cette adresse. Réessaie dans quelques minutes.", 429)
    c = _CHALLENGES.pop("auth:" + (ceremony or ""), None)
    if not c or c["exp"] < time.time():
        raise AuthError("Délai dépassé : recommence.", 401)
    cred_id = credential.get("rawId") or credential.get("id") or ""
    with _LOCK:
        d = load()
        owner, key = next(((u, k) for u in d["users"].values() for k in u.get("passkeys", []) if k["id"] == cred_id.rstrip("=")), (None, None))
        if not owner or owner.get("disabled"):
            _ip_fail(ip)
            audit("cle_acces_inconnue", None, ip)
            raise AuthError("Clé d'accès inconnue ou compte désactivé.", 401)
        try:
            v = webauthn.verify_authentication_response(credential=credential, expected_challenge=c["challenge"], expected_rp_id=c["rp_id"],
                                                        expected_origin=origin, credential_public_key=_unb64(key["pub"]),
                                                        credential_current_sign_count=key["count"], require_user_verification=True)
        except Exception as e:  # noqa: BLE001
            _ip_fail(ip)
            audit("cle_acces_echec", owner["id"], ip, reason=str(e)[:120])
            raise AuthError("Clé d'accès refusée.", 401) from e
        _sso_guard(owner, ip)
        key["count"], key["lastUsed"] = v.new_sign_count, time.time()
        owner["failed"], owner["lockedUntil"] = 0, 0
        save(d)
    return owner


def passkey_rename(uid: str, kid: str, name: str) -> None:
    with _LOCK:
        d = load()
        k = next((k for k in d["users"][uid].get("passkeys", []) if k["id"] == kid), None)
        if not k:
            raise AuthError("Clé d'accès introuvable.", 404)
        k["name"] = (name or k["name"]).strip()[:40]
        save(d)


def passkey_delete(uid: str, kid: str, ip: str | None = None) -> None:
    with _LOCK:
        d = load()
        u = d["users"][uid]
        before = len(u.get("passkeys", []))
        u["passkeys"] = [k for k in u.get("passkeys", []) if k["id"] != kid]
        if len(u["passkeys"]) == before:
            raise AuthError("Clé d'accès introuvable.", 404)
        save(d)
    audit("cle_acces_supprimee", uid, ip)


# ── Invitations et réinitialisations ──────────────────────────────────────────
def create_invite(by: str, role: str = "membre", hours: int | None = None, reset_uid: str | None = None, teams: list | None = None) -> dict:
    role = iam.norm_role(role)
    d0 = load()
    if not iam.role_exists(d0, role):
        raise AuthError("Rôle inconnu.")
    teams = [t for t in (teams or []) if t in d0["teams"]]
    tok = secrets.token_urlsafe(24)
    with _LOCK:
        d = load()
        hours = hours or d["policy"]["inviteHours"]
        i = {"by": by, "role": role, "created": time.time(), "expires": time.time() + hours * 3600, "used": None, "reset": reset_uid, "id": _h(tok)[:12], "teams": teams}
        d["invites"][_h(tok)] = i
        save(d)
    audit("reinitialisation_creee" if reset_uid else "invitation_creee", by, None, role=role, target=reset_uid)
    return {"token": tok, **i}


def invite_info(tok: str) -> dict | None:
    i = load()["invites"].get(_h(tok or ""))
    if not i or i["used"] or i["expires"] < time.time():
        return None
    u = get_user(i["reset"]) if i.get("reset") else None
    return {"role": iam.norm_role(i["role"]), "roleLabel": role_label(i["role"]), "expires": i["expires"], "reset": bool(i.get("reset")), "name": u["name"] if u else None}


def use_invite(tok: str, name: str, password: str, display: str = "", ip: str | None = None) -> dict:
    with _LOCK:
        d = load()
        i = d["invites"].get(_h(tok or ""))
        if not i or i["used"] or i["expires"] < time.time():
            raise AuthError("Lien d'invitation invalide ou expiré.", 403)
        if i.get("reset"):
            set_password(i["reset"], password, by=i["by"], ip=ip)
            u = get_user(i["reset"])
        else:
            u = create_user(name, password, i["role"], display, by=i["by"], ip=ip)
        d = load()
        for tid in i.get("teams") or []:  # équipes choisies dans l'invitation
            if tid in d["teams"] and u["id"] not in d["teams"][tid].setdefault("members", []):
                d["teams"][tid]["members"].append(u["id"])
        d["invites"][_h(tok)]["used"] = u["id"]
        save(d)
    return u


def list_invites() -> list[dict]:
    now = time.time()
    return sorted([{"id": i["id"], "role": iam.norm_role(i["role"]), "expires": i["expires"], "reset": bool(i.get("reset")), "created": i["created"],
                    "teams": i.get("teams") or []}
                   for i in load()["invites"].values() if not i["used"] and i["expires"] > now], key=lambda x: -x["created"])


def revoke_invite(iid: str) -> bool:
    with _LOCK:
        d = load()
        h = next((h for h, i in d["invites"].items() if i["id"] == iid), None)
        if not h:
            return False
        d["invites"].pop(h); save(d)
    return True


# ── Politique ─────────────────────────────────────────────────────────────────
def policy() -> dict:
    return load()["policy"]


def set_policy(changes: dict, by: str, ip: str | None = None) -> dict:
    p = dict(policy())
    rules = {"sessionIdleHours": (int, 1, 24 * 30), "sessionMaxDays": (int, 1, 90), "inviteHours": (int, 1, 24 * 30)}
    for k, v in changes.items():
        if k in rules:
            t, lo, hi = rules[k]
            p[k] = max(lo, min(hi, t(v)))
        elif k == "require2fa" and v in ("none", "admins", "all"):
            p[k] = v
        elif k == "signup" and v in ("invite", "open", "closed"):
            p[k] = v
        elif k in ("autoLogin", "memberHostAccess"):
            p[k] = bool(v)
    with _LOCK:
        d = load()
        d["policy"] = p
        save(d)
    audit("politique_modifiee", by, ip, **{k: p[k] for k in changes if k in p})
    return p


# ── Mode solo ─────────────────────────────────────────────────────────────────
def is_loopback(host: str | None) -> bool:
    try:
        return ipaddress.ip_address((host or "").strip("[]")).is_loopback
    except ValueError:
        return (host or "") == "localhost"


def exposed() -> bool:
    """Seydam est joignable depuis le réseau : adresse d'écoute hors boucle locale, ou derrière un proxy inverse (qui se
    connecte depuis 127.0.0.1 pour le compte de n'importe qui : la connexion automatique doit alors être coupée)."""
    return bool(LISTEN.get("proxy")) or not is_loopback(LISTEN["host"])


def solo_user(client_ip: str | None) -> dict | None:
    """Connexion automatique : serveur limité à cet ordinateur, requête locale, et au plus un compte actif."""
    if exposed() or not is_loopback(client_ip):
        return None
    d = load()
    if not d["users"]:
        return dict(LOCAL)  # aucun compte encore : l'ordinateur reste utilisable, l'administrateur peut être créé à tout moment
    act = active_users(d)
    if d["policy"]["autoLogin"] and len(act) == 1 and not needs_2fa_enrollment(act[0], d):
        return act[0]
    return None


# ── Droits et partage ─────────────────────────────────────────────────────────
def host_access(u: dict | None) -> bool:
    """Terminal, Atelier et Studio agissent sur la machine hôte : permission atelier.use ou studio.use (voir iam.py ;
    l'ancienne politique « memberHostAccess » donne ces deux permissions au rôle membre)."""
    if not u:
        return False
    return any(can(u, p) for p in iam.HOST_PERMS)


def owner_of(item: dict) -> str:
    return item.get("owner") or legacy_owner()


def access(item: dict, u: dict) -> str | None:
    """Droit d'un utilisateur sur une conversation ou un projet : owner, edit, read ou None."""
    if owner_of(item) == u["id"] or (u.get("implicit") and not item.get("owner")):
        return "owner"
    lvl = (item.get("shares") or {}).get(u["id"])
    return lvl if lvl in ("read", "edit") else None


def project_entry(path: str) -> dict:
    return load()["projects"].get(os.path.normcase(path)) or {}


def set_project(path: str, owner: str | None = None, shares: dict | None = None) -> dict:
    with _LOCK:
        d = load()
        e = d["projects"].setdefault(os.path.normcase(path), {"path": path})
        if owner and not e.get("owner"):
            e["owner"] = owner
        if shares is not None:
            e["shares"] = shares
        save(d)
        return e


def project_access(path: str, u: dict) -> str | None:
    """Projet du Studio : propriétaire ou partage ; un administrateur a accès à tout (il a déjà la main sur la machine) ;
    un projet jamais enregistré est accessible à qui a l'accès à la machine hôte (il sera enregistré à son nom)."""
    e = project_entry(path)
    if e:
        lvl = access(e, u)
        # accès à tous les projets : Studio + administration de l'instance (comme l'ancien rôle administrateur)
        return lvl or ("owner" if can(u, "studio.use") and can(u, "reglages.admin") else None)
    return "owner" if can(u, "studio.use") else None
