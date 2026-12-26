"""Un vrai nom pour Seydam sur le réseau de la maison ou du bureau : « ordinateur.local ».

Un téléphone ouvre d'habitude Seydam par une adresse chiffrée (192.168.…), avec un certificat que Seydam s'est fait lui-même :
le navigateur avertit, et il refuse les clés d'accès (empreinte, visage). Il leur faut un nom et un certificat reconnu.

L'ordinateur répond déjà à « son-nom.local » (Windows, macOS, Linux avec Avahi). Ici, Seydam prépare un second certificat pour ce
seul nom, signé par une petite autorité que la personne installe elle-même sur son téléphone.

Installer une autorité est un geste sérieux, d'où deux barrières :
- sa clé est détruite aussitôt : elle ne signera plus jamais rien, même si l'ordinateur est volé ou piraté ;
- elle est limitée à ce nom (« contraintes de noms ») : un téléphone la refuserait pour tout autre site.
Les certificats des dix prochaines années sont donc signés d'avance (un téléphone n'accepte pas plus de 825 jours chacun).

Le certificat habituel ne change pas : les adresses chiffrées et les machines reliées, qui le reconnaissent, continuent comme avant."""
from __future__ import annotations

import datetime
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import threading
import time

from .config import P

NOMBRE, DUREE, PAS = 5, 800, 770     # certificats signés d'avance, durée de chacun et écart entre deux débuts, en jours
_VERROU = threading.Lock()
_CTX: dict = {}


def nom() -> str | None:
    """« ordinateur.local », ou None si le nom de la machine ne peut pas servir d'adresse."""
    h = socket.gethostname().lower().removesuffix(".local")
    return f"{h}.local" if re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", h) and h != "localhost" else None


def _dossier():
    return P.home / "tls" / "nom"


def _infos() -> dict | None:
    """Certificats prêts pour le nom actuel de la machine (renommée : il faut les refaire)."""
    try:
        d = json.loads((_dossier() / "infos.json").read_text(encoding="utf-8"))
        return d if d["nom"] == nom() and isinstance(d["debut"], (int, float)) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def actif() -> str | None:
    """Nom servi avec un certificat que le téléphone peut reconnaître."""
    i = _infos()
    return i["nom"] if i else None


def possible() -> bool:
    """Seulement quand Seydam chiffre lui-même, avec son propre certificat : sinon un vrai nom existe déjà."""
    from . import auth, auth_web
    return bool(nom()) and not auth.LISTEN.get("proxy") and (P.home / "tls" / "cert.pem").exists() and auth_web.cert_is_self_signed()


def creer() -> bool:
    """Prépare l'autorité et ses certificats. Renvoie False s'ils existaient déjà : un téléphone déjà réglé le reste."""
    with _VERROU:
        if _infos():
            return False
        n = nom()
        if not n:
            raise ValueError("nom de machine inutilisable")
        _ecrire(n)
        return True


def _ecrire(n: str) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    jour, t = datetime.timedelta(days=1), datetime.datetime.now(datetime.timezone.utc)
    debut = t - jour                                       # l'horloge d'un téléphone peut retarder un peu
    autorite, cle = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    sujet = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Seydam ({n[:50]})")])

    def usage(signe: bool):
        return x509.KeyUsage(digital_signature=not signe, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
                             key_cert_sign=signe, crl_sign=signe, encipher_only=False, decipher_only=False)
    racine = (x509.CertificateBuilder().subject_name(sujet).issuer_name(sujet).public_key(autorite.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(debut).not_valid_after(debut + jour * (PAS * NOMBRE + DUREE))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).add_extension(usage(True), critical=True)
              # un type de nom absent d'ici serait permis : les adresses IP sont donc fermées aussi (seule la boucle locale reste)
              .add_extension(x509.NameConstraints([x509.DNSName(n), x509.IPAddress(ipaddress.ip_network("127.0.0.1/32"))], None), critical=True)
              .add_extension(x509.SubjectKeyIdentifier.from_public_key(autorite.public_key()), critical=False).sign(autorite, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    fichiers = {"autorite.pem": racine.public_bytes(pem),
                "cle.pem": cle.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())}
    for i in range(NOMBRE):
        d = debut + jour * (PAS * i)
        c = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, n[:64])])).issuer_name(sujet)
             .public_key(cle.public_key()).serial_number(x509.random_serial_number()).not_valid_before(d).not_valid_after(d + jour * DUREE)
             .add_extension(x509.SubjectAlternativeName([x509.DNSName(n)]), critical=False)
             .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).add_extension(usage(False), critical=True)
             .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(cle.public_key()), critical=False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(autorite.public_key()), critical=False).sign(autorite, hashes.SHA256()))
        fichiers[f"cert-{i}.pem"] = c.public_bytes(pem)
    del autorite                                           # jamais écrite : plus personne ne peut signer en son nom
    fichiers["infos.json"] = json.dumps({"nom": n, "debut": debut.timestamp()}).encode()
    # tout est écrit à côté, puis mis en place d'un coup : une coupure ne laisse pas un certificat sans sa clé
    dest = _dossier(); tmp = dest.with_name(f"nom-{secrets.token_hex(4)}")
    tmp.mkdir(parents=True)
    try:
        for f, b in fichiers.items():
            (tmp / f).touch(mode=0o600); (tmp / f).write_bytes(b)
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(tmp, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def autorite() -> bytes | None:
    """Le certificat à installer sur le téléphone (partie publique seulement)."""
    try:
        return ssl.PEM_cert_to_DER_cert((_dossier() / "autorite.pem").read_text(encoding="ascii")) if _infos() else None
    except (OSError, ValueError):
        return None


def _contexte() -> ssl.SSLContext | None:
    i = _infos()
    if not i:
        return None
    k = (i["nom"], i["debut"], max(0, min(NOMBRE - 1, int((time.time() - i["debut"]) // 86400 // PAS))))
    if _CTX.get("k") != k:
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c.load_cert_chain(_dossier() / f"cert-{k[2]}.pem", _dossier() / "cle.pem")
        _CTX.update(k=k, c=c)
    return _CTX["c"]


def brancher(contexte: ssl.SSLContext) -> None:
    """Présente ce certificat à qui demande ce nom ; tous les autres reçoivent celui d'avant. Aucun redémarrage nécessaire."""
    def choisir(prise, demande, _ctx):
        try:
            if demande and demande.lower() == nom() and (c := _contexte()):
                prise.context = c
        except (OSError, ssl.SSLError):                     # fichiers abîmés : le certificat habituel reste servi
            pass
    contexte.sni_callback = choisir
