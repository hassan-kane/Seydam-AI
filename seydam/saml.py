"""Connexion unique par SAML 2.0, pour les annuaires sans OpenID Connect (Seydam = fournisseur de services).

Compatible avec AD FS, Microsoft Entra ID, Okta, Keycloak, Shibboleth, Google Workspace… Comptes, groupes et compte de secours :
mêmes règles qu'OpenID Connect (oidc.link_account).

Déroulé : demande envoyée par redirection, réponse reçue par formulaire (HTTP-POST). Ce formulaire vient d'un autre site, donc sans
nos cookies : la réponse y est vérifiée, puis une seconde étape, chez nous, contrôle le cookie du navigateur qui a commencé la
connexion avant d'ouvrir la session (contre la fixation de session), sans affaiblir aucun cookie.

Garde-fous :
- signature vérifiée par la bibliothèque signxml avec le certificat enregistré par l'administrateur, jamais celui du message ;
  SHA-1 et HMAC refusés ; la signature doit être l'enfant direct de l'élément qu'elle couvre ;
- une seule assertion dans la réponse, et l'identité lue uniquement dans les octets signés (contre l'enveloppement de signature) ;
- commentaires retirés avant lecture (contre les identifiants tronqués), DOCTYPE et entités refusés ;
- émetteur, destinataire, audience, dates et demande d'origine vérifiés ; chaque demande ne sert qu'une fois ;
- une réponse que Seydam n'a pas demandée n'ouvre jamais de session : elle relance une connexion normale.
Le certificat est une clé choisie par l'administrateur : sa date de fin est signalée dans les réglages, pas bloquante.
Non pris en charge : assertions chiffrées, déconnexion unique (SLO), demandes signées.
"""
from __future__ import annotations

import base64
import binascii
import html
import re
import secrets
import time
import zlib
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import auth, iam, oidc

A, SP, MD, DS = ("{urn:oasis:names:tc:SAML:2.0:assertion}", "{urn:oasis:names:tc:SAML:2.0:protocol}",
                 "{urn:oasis:names:tc:SAML:2.0:metadata}", "{http://www.w3.org/2000/09/xmldsig#}")
BEARER = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
TRANSIENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
PERSISTENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
C14N = {"http://www.w3.org/2001/10/xml-exc-c14n#"}
TRANSFORMS = C14N | {"http://www.w3.org/2000/09/xmldsig#enveloped-signature"}
ADRESSE = "Adresse refusée : il faut une adresse complète en https://."
CHEMIN, COOKIE = "/api/auth/saml/", "seydam_saml"
MAX_REPONSE, MAX_META = 1_000_000, 10_000_000
FIN_TTL = 120             # secondes entre la réponse vérifiée et l'ouverture de la session
DEFAULTS = {"enabled": False, "entityId": "", "ssoUrl": "", "certs": [], "metadataUrl": "", "buttonLabel": "", "baseUrl": "",
            "idAttribute": "", "usernameAttribute": "", "emailAttribute": "", "nameAttribute": "", "groupsAttribute": "",
            "jit": True, "defaultRole": "membre", "groupMap": [], "enforce": False, "clockSkew": 120, "allowedDomains": []}
_CLAIMS = "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/"
# noms d'attributs courants, essayés quand l'administrateur n'en a pas choisi
COURANTS = {
    "usernameAttribute": ("uid", "username", "preferred_username", _CLAIMS + "upn", "urn:oid:0.9.2342.19200300.100.1.1", _CLAIMS + "name"),
    "emailAttribute": ("email", "mail", _CLAIMS + "emailaddress", "urn:oid:0.9.2342.19200300.100.1.3"),
    "nameAttribute": ("displayName", "http://schemas.microsoft.com/identity/claims/displayname", "urn:oid:2.16.840.1.113730.3.1.241",
                      "cn", "urn:oid:2.5.4.3"),
    "groupsAttribute": ("groups", "memberOf", "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups",
                        "http://schemas.xmlsoap.org/claims/Group", "urn:oid:1.3.6.1.4.1.5923.1.5.1.1"),
}
_DEMANDES: dict[str, dict] = {}    # identifiant de la demande → {exp, next, acs, sp}
_FINS: dict[str, dict] = {}        # clé à usage unique → {exp, demande, claims, next}


class SamlError(oidc.OidcError):
    """Échec de connexion SAML (même traitement que la connexion unique OpenID Connect)."""


# ── Lecture XML ───────────────────────────────────────────────────────────────
def _xml(b: bytes):
    from lxml import etree
    p = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, remove_comments=True)
    try:
        r = etree.fromstring(b, p)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise SamlError("Message SAML illisible.", "saml") from e
    if r.getroottree().docinfo.doctype or any(not isinstance(x.tag, str) for x in r.iter()):
        raise SamlError("Message SAML refusé : contenu XML non permis.", "saml")
    return r


def _txt(e) -> str:
    return "".join(e.itertext()).strip() if e is not None else ""


def _date(s: str | None) -> float:
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|\+00:00)", (s or "").strip())
    if not m:
        raise SamlError("Date SAML illisible.", "saml")
    try:
        return datetime.fromisoformat(m[1]).replace(tzinfo=timezone.utc).timestamp()
    except ValueError as e:
        raise SamlError("Date SAML illisible.", "saml") from e


# ── Certificats et métadonnées de l'annuaire ──────────────────────────────────
def _cert(texte: str):
    """Certificat PEM ou base64 seul → objet vérifié (clé RSA d'au moins 2048 bits, ou courbe elliptique)."""
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    b = re.sub(r"-----[A-Z ]+-----|\s", "", str(texte or ""))
    try:
        c = x509.load_der_x509_certificate(base64.b64decode(b, validate=True))
        k = c.public_key()
    except Exception as e:  # noqa: BLE001 - tout certificat illisible
        raise iam.IamError("Certificat de l'annuaire illisible.") from e
    if not (isinstance(k, rsa.RSAPublicKey) and k.key_size >= 2048 or isinstance(k, ec.EllipticCurvePublicKey)):
        raise iam.IamError("Certificat refusé : il faut une clé RSA d'au moins 2048 bits ou une clé à courbe elliptique.")
    return c


def _cert_b64(texte: str) -> str:
    from cryptography.hazmat.primitives.serialization import Encoding
    return base64.b64encode(_cert(texte).public_bytes(Encoding.DER)).decode()


def _cert_infos(b64: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    c = _cert(b64)
    return {"fin": c.not_valid_after_utc.timestamp(), "empreinte": c.fingerprint(hashes.SHA256()).hex(":").upper()}


def _adresse(url: str) -> str:
    u = urlsplit((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname or u.username:
        raise iam.IamError(ADRESSE)
    if u.scheme != "https" and not auth.is_loopback(u.hostname) and u.hostname != "localhost":
        raise iam.IamError(ADRESSE)
    return url.strip()


def lire_metadonnees(b: bytes) -> dict:
    """Fichier de métadonnées de l'annuaire → {entityId, ssoUrl, certs}."""
    try:
        r = _xml(b)
    except SamlError as e:
        raise iam.IamError("Ce fichier n'est pas un fichier de métadonnées SAML.") from e
    es = [e for e in ([r] if r.tag == MD + "EntityDescriptor" else r.iter(MD + "EntityDescriptor")) if e.find(MD + "IDPSSODescriptor") is not None]
    if len(es) != 1:
        raise iam.IamError("Le fichier de métadonnées doit décrire un seul annuaire." if es else "Ce fichier n'est pas un fichier de métadonnées SAML.")
    idp = es[0].find(MD + "IDPSSODescriptor")
    url = next((s.get("Location") for s in idp.findall(MD + "SingleSignOnService") if s.get("Binding") == REDIRECT), None)
    if not url:
        raise iam.IamError("Cet annuaire ne propose pas la connexion par redirection (HTTP-Redirect).")
    certs = [_cert_b64(_txt(c)) for k in idp.findall(MD + "KeyDescriptor") if k.get("use") in (None, "signing") for c in k.iter(DS + "X509Certificate")]
    if not certs or not es[0].get("entityID"):
        raise iam.IamError("Métadonnées incomplètes : identifiant ou certificat de signature manquant.")
    return {"entityId": es[0].get("entityID"), "ssoUrl": _adresse(url), "certs": list(dict.fromkeys(certs))}


def _telecharger(url: str) -> bytes:
    b = b""
    try:
        with httpx.stream("GET", _adresse(url), timeout=oidc.HTTP_TIMEOUT, follow_redirects=False) as r:
            r.raise_for_status()
            for m in r.iter_bytes():
                b += m
                if len(b) > MAX_META:
                    raise iam.IamError("Fichier de métadonnées trop volumineux.")
    except httpx.HTTPError as e:
        raise iam.IamError("Métadonnées de l'annuaire injoignables à cette adresse.") from e
    return b


# ── Configuration ─────────────────────────────────────────────────────────────
def config(d: dict | None = None) -> dict:
    return {**DEFAULTS, **((d or auth.load()).get("saml") or {})}


def set_config(changes: dict, by: str | None, ip: str | None = None) -> dict:
    """Enregistre la configuration. `metadataXml` (texte) ou `relire` (adresse) remplissent identifiant, adresse et certificats."""
    ch = dict(changes or {})
    xml, relire = ch.pop("metadataXml", None), ch.pop("relire", False)
    if xml:
        ch.update(lire_metadonnees(str(xml).encode("utf-8")))
    elif relire:
        ch.update(lire_metadonnees(_telecharger(ch.get("metadataUrl") or config()["metadataUrl"])))
    with auth._LOCK:
        d = auth.load()
        c = config(d)
        for k, v in ch.items():
            if k not in DEFAULTS:
                continue
            if k in ("enabled", "jit", "enforce"):
                v = bool(v)
            elif k == "clockSkew":
                v = max(0, min(600, int(v)))
            elif k == "defaultRole":
                v = iam.norm_role(v)
                if not iam.role_exists(d, v) or v == iam.OWNER:
                    raise iam.IamError("Rôle par défaut inconnu ou non permis.")
            elif k == "groupMap":
                v = oidc._clean_map(d, v)
            elif k == "certs":
                v = list(dict.fromkeys(_cert_b64(x) for x in v or [] if str(x).strip()))[:10]
            elif k == "allowedDomains":
                v = sorted({str(x).strip().lower().lstrip("@") for x in (v or []) if str(x).strip()})
            elif k in ("ssoUrl", "metadataUrl", "baseUrl"):
                v = _adresse(v) if (v or "").strip() else ""
                if k == "baseUrl":
                    v = v.rstrip("/")
            else:
                v = str(v or "").strip()[:500]
            c[k] = v
        if c["enabled"] and not (c["entityId"] and c["ssoUrl"] and c["certs"]):
            raise iam.IamError("Donne d'abord les métadonnées de l'annuaire (identifiant, adresse et certificat).")
        d["saml"] = c
        auth.save(d)
    auth.audit("sso_configuree", by, ip, enabled=c["enabled"], issuer=c["entityId"], via="saml")
    return c


def public_config(req: Request) -> dict:
    c, b = config(), _base(req)
    return {**c, "certs": [{"cert": x, **_cert_infos(x)} for x in c["certs"]], "spEntityId": b + CHEMIN + "metadata", "acs": b + CHEMIN + "acs"}


def _base(req: Request) -> str:
    return config()["baseUrl"] or f"{req.url.scheme}://{req.headers.get('host', '')}"


def metadonnees(base: str) -> str:
    """Nos métadonnées, à donner à l'annuaire."""
    b = html.escape(base, quote=True)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<md:EntityDescriptor xmlns:md="{MD[1:-1]}" entityID="{b}{CHEMIN}metadata">'
            f'<md:SPSSODescriptor AuthnRequestsSigned="false" WantAssertionsSigned="true" protocolSupportEnumeration="{SP[1:-1]}">'
            f'<md:AssertionConsumerService Binding="{POST}" Location="{b}{CHEMIN}acs" index="0" isDefault="true"/>'
            "</md:SPSSODescriptor></md:EntityDescriptor>\n")


# ── Demande ───────────────────────────────────────────────────────────────────
def _purge() -> None:
    now = time.time()
    for t in (_DEMANDES, _FINS):
        for k in [k for k, f in list(t.items()) if f["exp"] < now]:
            t.pop(k, None)


def begin(base: str, next_url: str = "/") -> tuple[str, str]:
    """Prépare une connexion : (adresse de l'annuaire, identifiant de la demande, à mettre en cookie)."""
    c = config()
    if not c["enabled"]:
        raise SamlError("La connexion unique n'est pas activée.", "disabled")
    _purge()
    if len(_DEMANDES) > 5000:
        raise SamlError("Trop de connexions en cours : réessaie dans quelques minutes.", "busy")
    rid, acs, sp = "_" + secrets.token_hex(20), base + CHEMIN + "acs", base + CHEMIN + "metadata"
    ok = isinstance(next_url, str) and next_url.startswith("/") and not next_url.startswith("//") and not re.search(r"[\\\x00-\x1f]", next_url)
    _DEMANDES[rid] = {"exp": time.time() + oidc.FLOW_TTL, "next": next_url if ok else "/", "acs": acs, "sp": sp}
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    x = (f'<samlp:AuthnRequest xmlns:samlp="{SP[1:-1]}" xmlns:saml="{A[1:-1]}" ID="{rid}" Version="2.0" '
         f'IssueInstant="{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}" Destination="{e(c["ssoUrl"])}" ProtocolBinding="{POST}" '
         f'AssertionConsumerServiceURL="{e(acs)}"><saml:Issuer>{e(sp)}</saml:Issuer><samlp:NameIDPolicy AllowCreate="true"/></samlp:AuthnRequest>')
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    q = urlencode({"SAMLRequest": base64.b64encode(z.compress(x.encode()) + z.flush()).decode(), "RelayState": rid})
    return c["ssoUrl"] + ("&" if "?" in c["ssoUrl"] else "?") + q, rid


# ── Réponse ───────────────────────────────────────────────────────────────────
def _verifier_signature(element, certs: list[str]):
    """Élément dont l'enfant direct est sa signature → le même, relu depuis les octets signés. SamlError au moindre doute."""
    from lxml import etree
    from signxml import DigestAlgorithm, SignatureConfiguration, SignatureMethod, XMLVerifier
    from signxml.exceptions import SignXMLException
    sigs = element.findall(DS + "Signature")
    refs = [r for s in sigs for r in s.iter(DS + "Reference")]
    ident = element.get("ID")
    algos = [t.get("Algorithm") for r in refs for t in r.iter(DS + "Transform")]
    can = [m.get("Algorithm") for s in sigs for m in s.iter(DS + "CanonicalizationMethod")]
    if (len(sigs) != 1 or len(refs) != 1 or not ident or refs[0].get("URI") != "#" + ident or not set(algos) <= TRANSFORMS
            or not set(can) <= C14N or sigs[0].find(DS + "Object") is not None):
        raise SamlError("Signature SAML de forme inattendue.", "signature")
    surs = {"SHA256", "SHA384", "SHA512"}
    meth = frozenset(m for m in SignatureMethod if m.name in {f"{x}_{h}" for x in ("RSA", "ECDSA") for h in surs} | {h + "_RSA_MGF1" for h in surs})
    dig = frozenset(x for x in DigestAlgorithm if x.name in surs)
    brut = etree.tostring(element, with_tail=False)
    for b64 in certs:
        cert = _cert(b64)
        conf = SignatureConfiguration(location="./", expect_references=1, signature_methods=meth, digest_algorithms=dig,
                                      ignore_ambiguous_key_info=True, verification_time=cert.not_valid_before_utc)
        try:
            signe = XMLVerifier().verify(brut, x509_cert=cert, id_attribute="ID", expect_config=conf).signed_data
        except (SignXMLException, ValueError, KeyError, etree.LxmlError):
            continue
        r = _xml(signe)
        if r.tag == element.tag and r.get("ID") == ident:
            return r
    raise SamlError("Signature de la réponse SAML invalide.", "signature")


def verifier_reponse(b: bytes, c: dict, now: float | None = None) -> tuple[dict, dict, str]:
    """Vérifie une réponse SAML → (claims, demande d'origine, son identifiant). La demande est consommée."""
    now, marge = time.time() if now is None else now, int(c["clockSkew"])
    r = _xml(b)
    if r.tag != SP + "Response" or r.get("Version") != "2.0":
        raise SamlError("Ce message n'est pas une réponse SAML 2.0.", "saml")
    if (r.get("InResponseTo") or "") not in _DEMANDES:  # avant tout calcul de signature
        raise SamlError("Connexion expirée ou déjà utilisée : recommence.", "state")
    if r.find(SP + "Status") is None or r.find(SP + "Status/" + SP + "StatusCode") is None \
            or r.find(SP + "Status/" + SP + "StatusCode").get("Value") != "urn:oasis:names:tc:SAML:2.0:status:Success":
        raise SamlError("L'annuaire a refusé la connexion.", "denied")
    if next(r.iter(A + "EncryptedAssertion"), None) is not None:
        raise SamlError("L'annuaire chiffre ses réponses : désactive le chiffrement des assertions pour Seydam.", "chiffre")
    ids = [e.get("ID") for e in r.iter() if e.get("ID") is not None]
    toutes, directes = list(r.iter(A + "Assertion")), r.findall(A + "Assertion")
    if len(ids) != len(set(ids)) or len(toutes) != 1 or len(directes) != 1:
        raise SamlError("La réponse SAML doit contenir une seule identité.", "signature")
    a = directes[0]
    if any(s.getparent() is not r and s.getparent() is not a for s in r.iter(DS + "Signature")):
        raise SamlError("Signature SAML de forme inattendue.", "signature")
    # l'identité n'est plus lue que dans ce qui est signé
    if a.find(DS + "Signature") is not None:
        a = _verifier_signature(a, c["certs"])
    elif r.find(DS + "Signature") is not None:
        lu = _verifier_signature(r, c["certs"]).findall(A + "Assertion")
        if len(lu) != 1:
            raise SamlError("La réponse SAML doit contenir une seule identité.", "signature")
        a = lu[0]
    else:
        raise SamlError("La réponse SAML n'est pas signée.", "signature")

    if a.get("Version") != "2.0" or _txt(a.find(A + "Issuer")) != c["entityId"]:
        raise SamlError("Émetteur de la réponse SAML inattendu.", "issuer")
    sujet, cond = a.find(A + "Subject"), a.find(A + "Conditions")
    donnees = [x.find(A + "SubjectConfirmationData") for x in (sujet.findall(A + "SubjectConfirmation") if sujet is not None else []) if x.get("Method") == BEARER]
    donnees = [x for x in donnees if x is not None and x.get("InResponseTo") == r.get("InResponseTo")]
    if not donnees:
        raise SamlError("Cette réponse ne correspond pas à la demande de Seydam.", "state")
    rid = r.get("InResponseTo")
    dem = _DEMANDES.pop(rid, None)
    if not dem or dem["exp"] < now:
        raise SamlError("Connexion expirée ou déjà utilisée : recommence.", "state")
    if not any(x.get("Recipient") == dem["acs"] and not x.get("NotBefore") and _date(x.get("NotOnOrAfter")) > now - marge for x in donnees):
        raise SamlError("Réponse SAML expirée ou destinée à une autre adresse.", "expired")
    if r.get("Destination") and r.get("Destination") != dem["acs"]:
        raise SamlError("Réponse SAML destinée à une autre adresse.", "audience")
    if cond is None or any(x.tag not in (A + "AudienceRestriction", A + "OneTimeUse", A + "ProxyRestriction") for x in cond):
        raise SamlError("Conditions de la réponse SAML manquantes ou inconnues.", "saml")
    if cond.get("NotBefore") and _date(cond.get("NotBefore")) > now + marge:
        raise SamlError("Réponse SAML émise dans le futur (vérifie l'horloge de cet ordinateur).", "clock")
    if cond.get("NotOnOrAfter") and _date(cond.get("NotOnOrAfter")) <= now - marge:
        raise SamlError("Réponse SAML expirée (vérifie l'horloge de cet ordinateur).", "expired")
    aud = cond.findall(A + "AudienceRestriction")
    if not aud or any(dem["sp"] not in [_txt(x) for x in y.findall(A + "Audience")] for y in aud):
        raise SamlError("Cette réponse n'est pas destinée à Seydam (audience).", "audience")
    st = a.findall(A + "AuthnStatement")
    if not st or any(x.get("SessionNotOnOrAfter") and _date(x.get("SessionNotOnOrAfter")) <= now - marge for x in st):
        raise SamlError("La réponse SAML ne prouve pas une connexion en cours.", "expired")
    return _claims(a, sujet.find(A + "NameID"), c), dem, rid


def _claims(a, nameid, c: dict) -> dict:
    """Attributs SAML → mêmes champs qu'un jeton OpenID Connect."""
    attrs: dict[str, list[str]] = {}
    for x in a.iterfind(f"{A}AttributeStatement/{A}Attribute"):
        vals = [v for v in map(_txt, x.findall(A + "AttributeValue")) if v]
        for n in {(x.get("Name") or "").lower(), (x.get("FriendlyName") or "").lower()} - {""}:
            attrs.setdefault(n, []).extend(vals)

    def lire(k: str) -> list[str]:
        return next((attrs[n.lower()] for n in ((c[k],) if c[k] else COURANTS[k]) if attrs.get(n.lower())), [])
    nid, fmt = _txt(nameid), nameid.get("Format") if nameid is not None else None
    if c["idAttribute"]:
        sub = (attrs.get(c["idAttribute"].lower()) or [""])[0]
    else:
        if fmt == TRANSIENT:
            raise SamlError("L'annuaire envoie un identifiant qui change à chaque connexion : choisis un attribut fixe dans les réglages.", "identifiant")
        sub = nid
    if not sub:
        raise SamlError("L'annuaire n'envoie pas l'identifiant de la personne.", "identifiant")
    email = next((x for x in lire("emailAttribute") + ([nid] if fmt != TRANSIENT else []) if re.fullmatch(r"[^@\s]+@[^@\s]+", x)), None)
    login = (lire("usernameAttribute") or [""])[0] or (nid if fmt not in (TRANSIENT, PERSISTENT) else "") or email or sub
    # « saml: » : le même annuaire peut aussi servir en OpenID Connect sous la même adresse, avec d'autres identifiants
    return {"iss": "saml:" + c["entityId"], "sub": sub[:500], "preferred_username": login, "email": email,
            "name": (lire("nameAttribute") or [login])[0], "groups": lire("groupsAttribute")}


def recevoir(brut: str, relais: str) -> str | None:
    """Réponse de l'annuaire → clé à usage unique pour ouvrir la session, ou None si Seydam n'avait rien demandé."""
    c = config()
    if not c["enabled"]:
        raise SamlError("La connexion unique n'est pas activée.", "disabled")
    try:
        b = base64.b64decode(re.sub(r"\s", "", brut), validate=True)
    except (binascii.Error, ValueError) as e:
        raise SamlError("Message SAML illisible.", "saml") from e
    # ouverte depuis le portail de l'annuaire : une connexion normale repart d'ici, rien de cette réponse n'est cru.
    # Si elle répond à une demande (relais connu) sans le dire, c'est une erreur : relancer tournerait en rond.
    if not _xml(b).get("InResponseTo") and relais not in _DEMANDES:
        return None
    claims, dem, rid = verifier_reponse(b, c)
    cle = secrets.token_urlsafe(32)
    _FINS[cle] = {"exp": time.time() + FIN_TTL, "demande": rid, "claims": claims, "next": dem["next"]}
    return cle


def finir(cle: str, cookie: str | None, ip: str | None = None) -> tuple[dict, str]:
    """Seconde étape, dans le navigateur qui a commencé : trouve ou crée le compte."""
    f = _FINS.pop(cle or "", None)
    if not f or f["exp"] < time.time():
        raise SamlError("Connexion expirée ou déjà utilisée : recommence.", "state")
    if not cookie or not secrets.compare_digest(cookie.encode(), f["demande"].encode()):
        raise SamlError("Cette connexion n'a pas été commencée dans ce navigateur : recommence.", "state")
    c = config()
    if not c["enabled"]:
        raise SamlError("La connexion unique n'est pas activée.", "disabled")
    regles = {**oidc.DEFAULTS, **{k: c[k] for k in ("jit", "defaultRole", "groupMap", "allowedDomains")}, "source": "saml"}
    return oidc.link_account(f["claims"], regles, ip), f["next"]


# ── Routes ────────────────────────────────────────────────────────────────────
def install(app) -> None:
    from . import auth_web

    def echec(req: Request, e: oidc.OidcError):
        auth.audit("sso_echec", None, req.client.host if req.client else None, code=e.code, reason=str(e)[:160], via="saml")
        return RedirectResponse("/login#sso_error=" + e.code, 303)

    @app.get(CHEMIN + "metadata")
    def saml_metadata(req: Request):
        return Response(metadonnees(_base(req)), media_type="application/samlmetadata+xml",
                        headers={"Content-Disposition": 'attachment; filename="seydam-saml.xml"'})

    @app.get(CHEMIN + "start")
    def saml_start(req: Request, next: str = "/"):  # noqa: A002 - paramètre d'URL
        try:
            url, rid = begin(_base(req), next)
        except oidc.OidcError as e:
            return RedirectResponse("/login#sso_error=" + e.code, 303)
        r = RedirectResponse(url, 303)
        r.set_cookie(COOKIE, rid, httponly=True, samesite="lax", secure=req.url.scheme == "https", path=CHEMIN, max_age=oidc.FLOW_TTL)
        return r

    @app.post(CHEMIN + "acs")
    async def saml_acs(req: Request):
        from urllib.parse import parse_qs
        from starlette.concurrency import run_in_threadpool
        corps = b""
        async for m in req.stream():
            corps += m
            if len(corps) > MAX_REPONSE:
                raise HTTPException(413, "Réponse SAML trop volumineuse.")
        try:
            f = parse_qs(corps.decode("ascii"), max_num_fields=10)
            cle = await run_in_threadpool(recevoir, (f.get("SAMLResponse") or [""])[0], (f.get("RelayState") or [""])[0])
        except oidc.OidcError as e:
            return echec(req, e)
        except ValueError:
            return echec(req, SamlError("Message SAML illisible.", "saml"))
        return RedirectResponse(CHEMIN + ("fin?cle=" + cle if cle else "start"), 303)

    @app.get(CHEMIN + "fin")
    def saml_fin(req: Request, cle: str = ""):
        ip = req.client.host if req.client else None
        try:
            u, nxt = finir(cle, req.cookies.get(COOKIE), ip)
        except oidc.OidcError as e:
            r = echec(req, e)
            r.delete_cookie(COOKIE, path=CHEMIN)
            return r
        tok = auth.create_session(u["id"], ip, req.headers.get("user-agent", ""), "annuaire")
        # page intermédiaire : une redirection garderait l'annuaire pour origine, et le cookie de session (strict) ne partirait pas
        r = HTMLResponse(f'<!doctype html><meta charset="utf-8"><title>Seydam AI</title><meta http-equiv="refresh" content="0;url={html.escape(nxt, quote=True)}">',
                         headers={"Cache-Control": "no-store"})
        r.set_cookie(auth_web.COOKIE, tok, httponly=True, samesite="strict", secure=req.url.scheme == "https", path="/",
                     max_age=int(auth.policy()["sessionMaxDays"] * 86400))
        r.delete_cookie(COOKIE, path=CHEMIN)
        return r

    @app.get("/api/iam/saml")
    def saml_get(req: Request):
        return public_config(req)

    @app.put("/api/iam/saml")
    async def saml_put(req: Request):
        from starlette.concurrency import run_in_threadpool
        try:
            await run_in_threadpool(set_config, await req.json(), (auth_web.current() or {}).get("id"), auth_web.CLIENT.get())
        except iam.IamError as e:
            raise HTTPException(e.status, str(e)) from e
        return public_config(req)
