"""Connexion avec le compte d'annuaire de l'entreprise (LDAP : Active Directory, OpenLDAP, 389 Directory Server…).

La personne choisit « Compte de l'entreprise » sur la page de connexion. Seydam cherche sa fiche (avec le compte de lecture,
ou sous la forme de nom réglée par l'administrateur), puis demande à l'annuaire de vérifier son mot de passe sur cette fiche.

Garanties :
- jamais de mot de passe en clair sur le réseau : ldaps://, ou ldap:// avec StartTLS obligatoire (sauf adresse de la machine
  elle-même) ; certificat et nom vérifiés, avec l'autorité de l'entreprise si elle est fournie ; aucun renvoi vers un autre
  serveur n'est suivi ;
- mot de passe vide refusé (l'annuaire répondrait « oui » sans rien vérifier), y compris un mot de passe fait seulement de
  caractères invisibles ; identifiant échappé dans les filtres et les noms ;
- le mot de passe de la personne n'est ni enregistré ni journalisé ; celui du compte de lecture est dans ldap-secrets.json
  (droits 0600), jamais renvoyé, et oublié si l'adresse ou le compte change (sinon il pourrait être envoyé ailleurs) ;
- un compte Seydam est lié par l'identifiant stable de l'annuaire (objectGUID, entryUUID…), jamais par le nom ou l'e-mail ;
- limites de tentatives : celles de auth.py (par adresse, puis attente progressive par identifiant et par personne) ;
- un groupe ne donne jamais le rôle propriétaire (règles communes avec oidc.py).

La bibliothèque ldap3 (LGPL v3, installée à part par pip, non modifiée) n'est chargée qu'au premier usage. Les échanges se
font dans des fils séparés, avec des délais courts : un annuaire muet ne bloque ni Seydam ni les comptes locaux.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import ssl
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from . import auth, errors, iam, oidc
from .config import P

DEFAULTS = {"enabled": False, "url": "", "startTls": True, "caPem": "", "baseDn": "", "userFilter": "(&(objectCategory=person)(objectClass=user)(sAMAccountName={login}))",
            "bindDn": "", "userTemplate": "", "idAttribute": "objectGUID", "nameAttribute": "displayName", "mailAttribute": "mail",
            "groupsAttribute": "memberOf", "groupFilter": "", "groupBase": "", "jit": True, "defaultRole": "membre", "groupMap": []}
BOOLS = ("enabled", "startTls", "jit")
ATTRS = ("idAttribute", "nameAttribute", "mailAttribute", "groupsAttribute")
# attributs qui changent ou qui peuvent resservir à une autre personne : jamais comme identifiant stable
INSTABLES = {"dn", "distinguishedname", "cn", "uid", "name", "mail", "displayname", "samaccountname", "userprincipalname", "sn", "givenname"}
CONNEXION_S, REPONSE_S, TOTAL_S = 4, 5, 20   # ouverture, chaque réponse, connexion entière
FILS, ATTENTE = 8, 40                        # échanges en même temps, demandes acceptées au total
GENERIQUE = "Identifiant ou mot de passe incorrect."

_ESSAIS: dict[str, dict] = {}   # « nom:… » ou « id:… » → {"n": échecs, "jusqu": fin de l'attente, "vu": date}
_POOL: ThreadPoolExecutor | None = None
_EN_COURS = 0


class LdapError(auth.AuthError):
    """Réglage ou annuaire en cause (jamais la personne qui se connecte)."""


# ── Configuration ─────────────────────────────────────────────────────────────
def _secrets_path():
    return P.home / "ldap-secrets.json"


def _reader_password() -> str:
    try:
        return json.loads(_secrets_path().read_text(encoding="utf-8")).get("bindPassword") or ""
    except (OSError, ValueError):
        return ""


def _set_secret(v: str) -> None:
    from .mcp import _write_json
    _write_json(_secrets_path(), {"bindPassword": v} if v else {}, private=True)


def config(d: dict | None = None) -> dict:
    return {**DEFAULTS, **((d or auth.load()).get("ldap") or {})}


def public_config(d: dict | None = None) -> dict:
    return {**config(d), "hasSecret": bool(_reader_password()), "available": _disponible()}


def _disponible() -> bool:
    return importlib.util.find_spec("ldap3") is not None


def _ldap3():
    try:
        import ldap3
    except ImportError as e:
        raise LdapError("La bibliothèque « ldap3 » manque : relance l'installation de Seydam.", 503) from e
    return ldap3


def _adresse(url: str) -> tuple[str, str, int]:
    """(schéma, hôte, port) d'une adresse valide."""
    try:
        u = urlsplit((url or "").strip())
        port = u.port
    except ValueError:
        u, port = None, None
    if not u or u.scheme not in ("ldap", "ldaps") or not u.hostname or u.username is not None or u.path.strip("/") or u.query or u.fragment or port == 0:
        raise LdapError("Adresse de l'annuaire invalide (exemple : ldaps://annuaire.entreprise.fr).")
    return u.scheme, u.hostname, port or (636 if u.scheme == "ldaps" else 389)


def _cible(c: dict) -> tuple:
    """Ce vers quoi le mot de passe du compte de lecture est envoyé."""
    try:
        return (*_adresse(c["url"]), c["bindDn"])
    except LdapError:
        return (c["url"], c["bindDn"])


def _filtre_valide(f: str, repere: str) -> None:
    ok = f.startswith("(") and f.endswith(")") and repere in f
    if ok and _disponible():
        from ldap3.core.exceptions import LDAPExceptionError
        from ldap3.operation.search import parse_filter
        try:
            parse_filter(re.sub(r"\{\w+\}", "x", f), None, True, False, None, False)
        except (LDAPExceptionError, IndexError, ValueError):
            ok = False
    if not ok:
        raise LdapError("Filtre de recherche invalide : garde les parenthèses et le repère entre accolades.")


def _ca(pem: str) -> str:
    if not pem.strip():
        return ""
    from cryptography import x509
    # seuls les certificats sont gardés : une clé privée collée par erreur n'est jamais enregistrée
    blocs = re.findall(r"-----BEGIN CERTIFICATE-----[^-]+-----END CERTIFICATE-----", pem)
    try:
        if not blocs or not x509.load_pem_x509_certificates("\n".join(blocs).encode()):
            raise ValueError
    except ValueError as e:
        raise LdapError("Certificat de l'autorité illisible : colle son contenu au format PEM.") from e
    return "\n".join(blocs) + "\n"


def _fusion(d: dict, changes: dict) -> tuple[dict, str]:
    """(configuration vérifiée, mot de passe du compte de lecture) après ces changements ; n'enregistre rien."""
    avant = config(d)
    c = dict(avant)
    for k, v in changes.items():
        if k not in DEFAULTS:
            continue
        if k in BOOLS:
            c[k] = bool(v)
        elif k == "defaultRole":
            c[k] = iam.norm_role(v)
            if not iam.role_exists(d, c[k]) or c[k] == iam.OWNER:
                raise iam.IamError("Rôle par défaut inconnu ou non permis.")
        elif k == "groupMap":
            c[k] = oidc._clean_map(d, v)
        elif k == "caPem":
            c[k] = _ca(str(v or "")[:200_000])
        else:
            c[k] = str(v or "").strip()[:1000]
    if c["url"]:
        schema, hote, _ = _adresse(c["url"])
        if schema == "ldap" and not c["startTls"] and not auth.is_loopback(hote):
            raise LdapError("Connexion non chiffrée refusée : utilise ldaps:// ou coche StartTLS.")
    for k in ATTRS:
        c[k] = c[k] or DEFAULTS[k]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.;-]{0,80}", c[k]):
            raise LdapError(f"Nom d'attribut invalide : {c[k]}")
    if c["idAttribute"].lower() in INSTABLES:
        raise LdapError(f"« {c['idAttribute']} » peut changer ou resservir à quelqu'un d'autre : choisis un identifiant stable (objectGUID, entryUUID…).")
    _filtre_valide(c["userFilter"], "{login}")
    if c["groupFilter"]:
        _filtre_valide(c["groupFilter"], "{")
    if c["userTemplate"] and "{login}" not in c["userTemplate"]:
        raise LdapError("La forme du nom de connexion doit contenir le repère entre accolades.")
    secret = str(changes.get("bindPassword") or "")
    if not secret and c["bindDn"] and _cible(c) == _cible(avant):
        secret = _reader_password()
    return c, secret if c["bindDn"] else ""


def _complet(c: dict, secret: str) -> None:
    if not c["url"] or not c["baseDn"]:
        raise LdapError("Renseigne l'adresse de l'annuaire et la base de recherche.")
    if c["bindDn"] and not secret:
        raise LdapError("Saisis le mot de passe du compte de lecture.")
    _ldap3()


def set_config(changes: dict, by: str | None, ip: str | None = None) -> dict:
    with auth._LOCK:
        d = auth.load()
        c, secret = _fusion(d, changes or {})
        if c["enabled"]:
            _complet(c, secret)
            if not iam.owners(d):
                raise LdapError("Crée d'abord ton compte administrateur (Réglages → Compte).")
        d["ldap"] = c
        auth.save(d)
        _set_secret(secret)
    auth.audit("ldap_configure", by, ip, enabled=c["enabled"], url=c["url"], secret=bool((changes or {}).get("bindPassword")))
    return public_config()


# ── Échanges avec l'annuaire ──────────────────────────────────────────────────
def _tls(c: dict, hote: str):
    """Vérification complète du certificat et du nom, avec la seule autorité fournie s'il y en a une."""
    ldap3 = _ldap3()
    ctx = ssl.create_default_context(cadata=c["caPem"] or None)
    # Python 3.13 refuse par défaut des autorités d'entreprise anciennes mais valides (extensions absentes) : règles usuelles
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    if c["caPem"]:
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN  # autorité intermédiaire fournie seule

    class Tls(ldap3.Tls):
        souci: Exception | None = None

        def wrap_socket(self, connection, do_handshake=False):  # celle de ldap3 n'annonce pas le nom demandé (SNI)
            try:
                connection.socket = ctx.wrap_socket(connection.socket, server_hostname=hote)
            except (OSError, ValueError) as e:
                self.souci = e
                raise
    return Tls(validate=ssl.CERT_REQUIRED)


def _souci_tls(e: Exception, hote: str) -> LdapError:
    if isinstance(e, ssl.SSLCertVerificationError):
        if e.verify_code in (62, 64):  # nom ou adresse IP absents du certificat
            return LdapError(f"Le certificat de l'annuaire n'est pas au nom de {hote}.", 502)
        if e.verify_code == 10:
            return LdapError("Le certificat de l'annuaire a expiré.", 502)
        return LdapError("Certificat de l'annuaire non reconnu : ajoute celui de l'autorité de ton entreprise.", 502)
    if isinstance(e, TimeoutError):
        return LdapError("L'annuaire ne répond pas : vérifie l'adresse, le port et le pare-feu.", 502)
    return LdapError("Connexion chiffrée impossible avec l'annuaire : vérifie le port et ldaps:// ou StartTLS.", 502)


def _ouvrir(c: dict):
    """Connexion ouverte et chiffrée, pas encore identifiée."""
    import socket
    ldap3 = _ldap3()
    from ldap3.core.exceptions import LDAPExceptionError
    schema, hote, port = _adresse(c["url"])
    if schema == "ldap" and not c["startTls"] and not auth.is_loopback(hote):  # vérifié aussi ici : fichier modifié à la main
        raise LdapError("Connexion non chiffrée refusée : utilise ldaps:// ou coche StartTLS.")
    try:
        socket.getaddrinfo(hote, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise LdapError(f"Adresse de l'annuaire introuvable : {hote}", 502) from e
    tls = _tls(c, hote)
    serveur = ldap3.Server(hote, port=port, use_ssl=schema == "ldaps", tls=tls, get_info=ldap3.NONE, connect_timeout=CONNEXION_S)
    conn = ldap3.Connection(serveur, auto_bind=False, auto_referrals=False, receive_timeout=REPONSE_S, check_names=False)
    try:
        conn.open(read_server_info=False)
        if schema == "ldap" and c["startTls"] and not conn.start_tls(read_server_info=False):
            raise LdapError("L'annuaire refuse StartTLS : essaie une adresse ldaps://.", 502)
    except (LDAPExceptionError, OSError) as e:
        _fermer(conn)
        if tls.souci:
            raise _souci_tls(tls.souci, hote) from e
        if conn.result and conn.result.get("result"):
            raise LdapError("L'annuaire refuse StartTLS : essaie une adresse ldaps://.", 502) from e
        raise LdapError("L'annuaire ne répond pas : vérifie l'adresse, le port et le pare-feu.", 502) from e
    except LdapError:
        _fermer(conn)
        raise
    return conn


def _fermer(conn) -> None:
    try:
        conn.unbind()
    except Exception:  # noqa: BLE001 - la connexion est peut-être déjà coupée
        pass


def _echange(fn):
    """Coupure ou délai dépassé pendant un échange : erreur présentable."""
    from ldap3.core.exceptions import LDAPExceptionError
    try:
        return fn()
    except (LDAPExceptionError, OSError) as e:
        raise LdapError("L'annuaire ne répond pas : vérifie l'adresse, le port et le pare-feu.", 502) from e


def _mot_de_passe(pw: str) -> bytes | None:
    """Mot de passe préparé pour l'annuaire ; None s'il est vide, ou le devient (caractères invisibles)."""
    from ldap3.core.exceptions import LDAPExceptionError
    from ldap3.protocol.sasl.sasl import validate_simple_password
    if not isinstance(pw, str) or not pw or len(pw) > 1024:
        return None
    try:
        return validate_simple_password(pw).strip(b"\0") or None
    except (LDAPExceptionError, UnicodeError):
        return None


def _bind(conn, qui: str, pw: bytes) -> dict:
    """Demande à l'annuaire de vérifier un mot de passe ; renvoie sa réponse (« result » vaut 0 si c'est le bon)."""
    if not qui or not pw:
        raise LdapError("Saisis le mot de passe du compte de lecture.")
    conn.user, conn.password, conn.authentication = qui, pw, _ldap3().SIMPLE
    try:
        _echange(conn.bind)
    finally:
        conn.password = None
    r = dict(conn.result or {"result": -1})
    if r["result"] in (51, 52):  # occupé, indisponible
        raise LdapError("L'annuaire ne répond pas : vérifie l'adresse, le port et le pare-feu.", 502)
    if not conn.bound:
        r["result"] = r["result"] or -1
    return r


def _chercher(conn, base: str, filtre: str, attributs: list[str], limite: int, sous: bool = True) -> list[dict]:
    """Fiches trouvées : [{"dn", "attrs": {nom en minuscules: [octets]}}]. Les renvois vers d'autres serveurs sont ignorés."""
    ldap3 = _ldap3()
    _echange(lambda: conn.search(base, filtre, ldap3.SUBTREE if sous else ldap3.BASE, attributes=attributs or [ldap3.NO_ATTRIBUTES],
                                 size_limit=limite, time_limit=REPONSE_S))
    code = (conn.result or {}).get("result")
    if code in (32, 34):
        raise LdapError(f"Base de recherche introuvable dans l'annuaire : {base}", 502)
    if code in (1, 8, 48, 50, 53):
        raise LdapError("L'annuaire refuse la recherche : renseigne un compte de lecture autorisé.", 502)
    if code not in (0, 4):  # 4 : plus de réponses que la limite demandée
        raise LdapError(f"L'annuaire a refusé la recherche (code {code}).", 502)
    out = []
    for r in conn.response or []:
        if r.get("type") == "searchResEntry":
            at = {k.lower(): [v if isinstance(v, bytes) else str(v).encode() for v in (vs if isinstance(vs, (list, tuple)) else [vs])]
                  for k, vs in (r.get("raw_attributes") or {}).items()}
            out.append({"dn": r["dn"], "attrs": at})
    return out


def _texte(v: bytes) -> str:
    return v.decode("utf-8", "replace").strip()


def _identifiant_stable(nom: str, v: bytes) -> str:
    if nom.lower() == "objectguid" and len(v) == 16:
        return str(uuid.UUID(bytes_le=v))
    try:
        s = v.decode("utf-8").strip()
        return s.lower() if s.isprintable() else v.hex()
    except UnicodeDecodeError:
        return v.hex()


def _login(nom: str) -> str:
    """Identifiant saisi, sans le domaine de « DOMAINE\\nom » ; vide s'il ne peut pas en être un."""
    nom = nom.strip() if isinstance(nom, str) else ""
    nom = nom.rsplit("\\", 1)[-1].strip()
    return nom if len(nom) <= 200 and nom.isprintable() else ""


def _sur_place(modele: str, login: str) -> str:
    """Nom de connexion d'après la forme réglée : échappé si c'est un nom complet (uid={login},ou=…)."""
    from ldap3.utils.dn import escape_rdn
    return modele.replace("{login}", escape_rdn(login) if "=" in modele else login)


def _personne(conn, c: dict, login: str) -> dict | None:
    """Fiche unique correspondant à cet identifiant, ou None."""
    from ldap3.utils.conv import escape_filter_chars
    attributs = [c[k] for k in ATTRS] + ["userAccountControl", "nsAccountLock"]
    trouve = _chercher(conn, c["baseDn"], c["userFilter"].replace("{login}", escape_filter_chars(login)), list(dict.fromkeys(attributs)), 2)
    if not trouve:
        return None
    if len(trouve) > 1:
        raise LdapError("Plusieurs personnes correspondent à cet identifiant : précise le filtre.", 502)
    dn, at = trouve[0]["dn"], trouve[0]["attrs"]
    ids = [v for v in at.get(c["idAttribute"].lower(), []) if v]
    if len(ids) != 1 or not dn:
        raise LdapError(f"Attribut « {c['idAttribute']} » absent de la fiche : l'identifiant stable n'est pas lisible.", 502)
    if c["groupFilter"]:
        f = c["groupFilter"].replace("{login}", escape_filter_chars(login)).replace("{dn}", escape_filter_chars(dn))
        groupes = [g["dn"] for g in _chercher(conn, c["groupBase"] or c["baseDn"], f, [], 1000)]
    else:
        groupes = [_texte(v) for v in at.get(c["groupsAttribute"].lower(), [])]
    premier = lambda k: next((_texte(v) for v in at.get(c[k].lower(), []) if v), "")  # noqa: E731
    try:
        coupe = bool(int((at.get("useraccountcontrol") or [b"0"])[0]) & 2)
    except ValueError:
        coupe = False
    coupe = coupe or (at.get("nsaccountlock") or [b""])[0].lower() == b"true"
    return {"dn": dn, "attr": c["idAttribute"].lower(), "id": _identifiant_stable(c["idAttribute"], ids[0]), "login": login, "name": premier("nameAttribute"),
            "email": premier("mailAttribute"), "groups": [g for g in groupes if g], "disabled": coupe}


# ── Groupes ───────────────────────────────────────────────────────────────────
def _dn(s: str) -> tuple | None:
    """Nom complet découpé et comparable (casse, espaces et échappements normalisés) ; None si ce n'en est pas un."""
    parts, cur, i = [], bytearray(), 0
    attr = None
    while i < len(s):
        ch = s[i]
        if ch == "\\" and re.match(r"[0-9a-fA-F]{2}", s[i + 1:i + 3]):
            cur += bytes([int(s[i + 1:i + 3], 16)]); i += 3
            continue
        if ch == "\\" and i + 1 < len(s):
            cur += s[i + 1].encode(); i += 2
            continue
        if ch == "=" and attr is None:
            attr, cur = cur.decode("utf-8", "replace").strip().lower(), bytearray()
        elif ch in ",;+":
            if attr is None:
                return None
            parts.append((attr, cur.decode("utf-8", "replace").strip().lower()))
            attr, cur = None, bytearray()
        else:
            cur += ch.encode("utf-8", "replace")
        i += 1
    if attr is None:
        return None
    return (*parts, (attr, cur.decode("utf-8", "replace").strip().lower()))


def _regles(groupes: list[str], c: dict) -> list[str]:
    """Groupes nommés par les règles et auxquels la personne appartient : nom complet, ou nom court (premier élément)."""
    noms, complets = set(), set()
    for g in groupes:
        noms.add(g.lower())
        if dn := _dn(g):
            complets.add(dn)
            noms.add(dn[0][1])
    return [r["group"] for r in c["groupMap"] if (_dn(r["group"]) in complets if _dn(r["group"]) else r["group"].lower() in noms)]


# ── Limite de tentatives (mêmes délais que auth.py) ───────────────────────────
def _reserver(cle: str) -> dict | None:
    """Compte l'essai d'avance (des demandes simultanées ne passent pas toutes avant le premier échec) ; renvoie l'état d'avant."""
    now = time.time()
    with auth._LOCK:
        if len(_ESSAIS) > 5000:
            for k in [k for k, e in _ESSAIS.items() if e["vu"] < now - 3600]:
                _ESSAIS.pop(k)
        e = _ESSAIS.get(cle)
        if e and e["jusqu"] > now:
            raise auth.AuthError(auth._wait_msg(e["jusqu"]), 429)
        n = (e["n"] if e else 0) + 1
        _ESSAIS[cle] = {"n": n, "jusqu": now + auth._lock_delay(n) if auth._lock_delay(n) else 0, "vu": now}
        return e


def _rendre(cle: str, avant: dict | None) -> None:
    """L'annuaire n'a pas pu répondre : cet essai ne compte pas."""
    with auth._LOCK:
        if avant:
            _ESSAIS[cle] = avant
        else:
            _ESSAIS.pop(cle, None)


# ── Connexion ─────────────────────────────────────────────────────────────────
def _lien(d: dict, attr: str, ident: str) -> dict | None:
    return next((u for u in d["users"].values() if (u.get("ldap") or {}).get("id") == ident and u["ldap"].get("attr") == attr), None)


def _verifier(login: str, password: str, ip: str | None, attendu: dict | None = None) -> dict:
    """Vérifie un identifiant et un mot de passe d'annuaire ; renvoie la fiche. attendu : lien du compte déjà connecté."""
    if auth.ip_blocked(ip):
        auth.audit("connexion_bloquee_ip", None, ip)
        raise auth.AuthError("Trop de tentatives depuis cette adresse. Réessaie dans quelques minutes.", 429)
    c = config()
    if not c["enabled"]:
        raise auth.AuthError("La connexion par l'annuaire n'est pas activée.", 403)
    login = _login(login)
    pris: list[tuple[str, dict | None]] = []

    def refus(raison: str, msg: str = GENERIQUE, status: int = 401) -> auth.AuthError:
        auth._ip_fail(ip)
        auth.audit("connexion_echec", None, ip, name=login[:40], reason=raison, via="annuaire")
        return auth.AuthError(msg, status)

    conn = None
    try:
        _ldap3()
        pw = _mot_de_passe(password)
        if not login or not pw:
            raise refus("mot_de_passe")
        cle = "nom:" + login.lower()
        pris.append((cle, _reserver(cle)))
        conn = _ouvrir(c)
        if c["bindDn"]:
            lecteur = _mot_de_passe(_reader_password())
            if not lecteur or _bind(conn, c["bindDn"], lecteur)["result"] != 0:
                raise LdapError("Compte de lecture refusé par l'annuaire : vérifie son nom et son mot de passe.", 502)
        elif c["userTemplate"]:
            r = _bind(conn, _sur_place(c["userTemplate"], login), pw)
            if r["result"] != 0:
                raise _refus_annuaire(r, refus)
        p = _personne(conn, c, login)
        if not p or (attendu and (p["attr"], p["id"]) != (attendu.get("attr"), attendu.get("id"))):
            raise refus("inconnu")
        cle = f"id:{p['attr']}:{p['id']}"   # la même personne sous un autre identifiant : même compteur
        pris.append((cle, _reserver(cle)))
        r = _bind(conn, p["dn"], pw)        # toujours : c'est cette fiche, et aucune autre, qui est prouvée
        if p["disabled"] and (u := _lien(auth.load(), p["attr"], p["id"])) and not iam.is_owner(u):
            auth.cut_access(u["id"])        # désactivé dans l'annuaire : sessions et clés d'API coupées aussi
        if r["result"] != 0:
            raise _refus_annuaire(r, refus)
        if p["disabled"]:
            raise refus("desactive_annuaire", "Ce compte est désactivé.", 403)
        with auth._LOCK:
            for cle, _ in pris:
                _ESSAIS.pop(cle, None)
        return p
    except LdapError as e:
        for cle, avant in pris:
            _rendre(cle, avant)
        auth.audit("sso_echec", None, ip, reason=str(e)[:160], via="ldap")
        raise auth.AuthError("L'annuaire de l'entreprise ne répond pas ou est mal réglé. Préviens un administrateur ; les comptes Seydam fonctionnent toujours.", 503) from e
    finally:
        if conn is not None:
            _fermer(conn)


def _refus_annuaire(r: dict, refus) -> auth.AuthError:
    """Active Directory précise la raison, seulement quand le mot de passe était bon (sauf verrouillage)."""
    m = re.search(r"\bdata (\w+)", str(r.get("message") or ""))
    code = m.group(1).lower() if m and r["result"] == 49 else ""
    if code in ("532", "773"):
        return refus("mot_de_passe_expire", "Ton mot de passe d'annuaire a expiré : change-le, puis réessaie.", 403)
    if code in ("533", "701"):
        return refus("desactive_annuaire", "Ce compte est désactivé.", 403)
    return refus("verrouille_annuaire" if code == "775" else "mot_de_passe")


def connecter(login: str, password: str, ip: str | None = None) -> dict:
    """Connexion complète : même réponse que auth.login_password ({"user"} ou {"pending", "methods"})."""
    p = _verifier(login, password, ip)
    return auth.second_factor_or_user(link_account(p, config(), ip), ip)


def confirmer(u: dict, password: str, ip: str | None = None) -> None:
    """Mot de passe d'annuaire redemandé avant une action sensible d'un compte déjà connecté."""
    _verifier(u["ldap"].get("login") or "", password, ip, attendu=u["ldap"])


def link_account(p: dict, c: dict, ip: str | None = None) -> dict:
    """Trouve ou crée le compte Seydam de cette fiche, puis applique les règles de groupes."""
    regles = _regles(p["groups"], c)
    with auth._LOCK:   # tout d'un bloc : deux premières connexions simultanées ne créent pas deux comptes
        d = auth.load()
        role_regle = next((r["role"] for r in c["groupMap"] if r["group"] in regles and r.get("role")), None)
        if role_regle and (not iam.role_exists(d, role_regle) or iam.norm_role(role_regle) == iam.OWNER):
            role_regle = None
        defaut = c["defaultRole"] if iam.role_exists(d, c["defaultRole"]) and iam.norm_role(c["defaultRole"]) != iam.OWNER else iam.MEMBER
        u, how = _lien(d, p["attr"], p["id"]), "lien"
        if not u:   # compte provisionné (SCIM) portant le même identifiant stable ; jamais par le nom ni l'e-mail
            u = next((x for x in d["users"].values() if x.get("source") == "scim" and not x.get("ldap") and not x.get("scimDeleted")
                      and str((x.get("scim") or {}).get("externalId") or "").lower() == p["id"]), None)
            how = "scim"
        if u and u.get("disabled"):
            auth.audit("sso_refuse", u["id"], ip, reason="desactive", via="ldap")
            raise auth.AuthError("Ce compte est désactivé.", 403)
        if not u:
            if not c["jit"]:
                auth.audit("sso_refuse", None, ip, reason="aucun_compte", login=p["login"][:80], via="ldap")
                raise auth.AuthError("Aucun compte Seydam n'est associé à cette identité : demande à un administrateur de t'inviter.", 403)
            role = role_regle or defaut
            if not iam.owners(d, active_only=False):   # create_user ferait du premier administrateur un propriétaire
                role = iam.MEMBER
            u, how = auth.create_user(oidc._free_name(d, p["login"]), None, role, p["name"] or p["login"], ip=ip, source="ldap", email=p["email"]), "creation"
            d = auth.load()
        u = d["users"][u["id"]]
        avant = (u.get("ldap") or {}).get("role")
        oidc._apply_groups(d, u, regles, c)
        if not role_regle and avant and u["role"] == avant and u["role"] != defaut and not iam.is_owner(u):
            # sorti du groupe qui lui donnait ce rôle : retour au rôle par défaut
            auth.audit("role_change", None, ip, target=u["id"], old=u["role"], new=defaut, via="annuaire")
            u["role"] = defaut
        u["ldap"] = {"attr": p["attr"], "id": p["id"], "login": p["login"], "dn": p["dn"][:500], "last": time.time(),
                     "role": role_regle if u["role"] == role_regle else None}
        if u.get("source") == "ldap":
            u["display"], u["email"] = (p["name"] or u["display"])[:60], p["email"][:200] or u.get("email")
        auth.save(d)
    auth.audit("sso_connexion", u["id"], ip, how=how, groups=len(p["groups"]), via="ldap")
    return u


def local_login_allowed(u: dict) -> bool:
    """Un compte d'annuaire passe par l'annuaire, sinon une clé d'accès survivrait au départ de la personne. Exceptions : un
    propriétaire (accès de secours), ou un mot de passe local donné par un administrateur quand l'annuaire est arrêté."""
    return not u.get("ldap") or iam.is_owner(u) or (bool(u.get("pw")) and not config()["enabled"])


def tester(changes: dict, personne: str = "") -> dict:
    """Essai des réglages affichés, sans les enregistrer ; cherche aussi une personne si son identifiant est donné."""
    try:
        c, secret = _fusion(auth.load(), changes or {})
        _complet(c, secret)
        conn = _ouvrir(c)
        try:
            lecteur = _mot_de_passe(secret)
            if c["bindDn"] and (not lecteur or _bind(conn, c["bindDn"], lecteur)["result"] != 0):
                raise LdapError("Compte de lecture refusé par l'annuaire : vérifie son nom et son mot de passe.")
            if not c["bindDn"] and c["userTemplate"]:
                return {"ok": True, "limited": True}   # la recherche demanderait le mot de passe d'une personne
            _chercher(conn, c["baseDn"], "(objectClass=*)", [], 1, sous=False)
            login = _login(personne)
            if not login:
                return {"ok": True}
            p = _personne(conn, c, login)
            if not p:
                raise LdapError("Personne introuvable dans l'annuaire avec cet identifiant.")
            return {"ok": True, "person": {"name": p["name"] or login, "email": p["email"], "groups": p["groups"][:100],
                                           "rules": _regles(p["groups"], c), "disabled": p["disabled"]}}
        finally:
            _fermer(conn)
    except (auth.AuthError, iam.IamError) as e:
        return {"ok": False, **errors.body(str(e))}


# ── Fils et routes ────────────────────────────────────────────────────────────
async def en_fil(fn, *args):
    """Exécute un échange hors de la boucle du serveur, avec un nombre de demandes et une durée limités."""
    global _POOL, _EN_COURS
    with auth._LOCK:
        if _EN_COURS >= ATTENTE:
            raise auth.AuthError("Trop de connexions en cours : réessaie dans quelques minutes.", 503)
        _EN_COURS += 1
        _POOL = _POOL or ThreadPoolExecutor(FILS, thread_name_prefix="annuaire")
    fut = _POOL.submit(fn, *args)
    boucle = asyncio.get_running_loop()

    def fini(_):
        global _EN_COURS
        with auth._LOCK:
            _EN_COURS -= 1
    fut.add_done_callback(fini)
    try:
        return await asyncio.wait_for(asyncio.wrap_future(fut, loop=boucle), TOTAL_S)
    except asyncio.TimeoutError as e:
        raise LdapError("L'annuaire ne répond pas : vérifie l'adresse, le port et le pare-feu.", 503) from e


def install(app) -> None:
    from . import auth_web

    def qui() -> str | None:
        u = auth_web.current()
        return None if u.get("implicit") else u["id"]

    @app.post("/api/auth/ldap/login")
    @auth_web._body_errors
    async def ldap_login(req: Request):
        b = await req.json()
        r = await en_fil(connecter, b.get("name", ""), b.get("password", ""), auth_web._ip(req))
        if "pending" in r:
            return {"pending": r["pending"], "methods": r["methods"]}
        return auth_web._start_session(req, r["user"], "annuaire")

    @app.get("/api/iam/ldap")
    def ldap_get():
        return public_config()

    @app.put("/api/iam/ldap")
    async def ldap_put(req: Request):
        try:
            return set_config(await req.json(), qui(), auth_web.CLIENT.get())
        except (auth.AuthError, iam.IamError) as e:
            raise HTTPException(e.status, str(e)) from e

    @app.post("/api/iam/ldap/test")
    @auth_web._body_errors
    async def ldap_test(req: Request):
        b = await req.json()
        r = await en_fil(tester, b.get("config") or {}, b.get("login") or "")
        auth.audit("ldap_test", qui(), auth_web.CLIENT.get(), ok=r["ok"], login=str(b.get("login") or "")[:80])
        return r
