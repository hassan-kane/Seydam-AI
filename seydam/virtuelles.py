"""Machines virtuelles du laboratoire : de petits ordinateurs Linux complets, simulés dans la page (v86), sans rien installer sur l'ordinateur.

Installation : Seydam assemble deux systèmes à partir des paquets officiels d'Alpine Linux, dont il vérifie les signatures, les démarre
une fois dans le bac à sable (Deno, sans réseau) et garde leur mémoire figée : ils repartent ensuite en quelques secondes. Le second est
un vrai domaine compatible Active Directory (Samba). La page relie les machines entre elles (ui/virtuelles.js) ; aucune n'a accès à
Internet, au réseau de la maison ni aux fichiers de l'ordinateur.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import labo
from .config import P
from .util import NO_WINDOW, download

ALPINE = "https://dl-cdn.alpinelinux.org/alpine/v3.25/"
RACINE = ("releases/x86/alpine-minirootfs-3.25.1-x86.tar.gz", "791a9ba30055c227a16aa05a0a21fc8c5c25c148861b0ce238c6082ca892d17e")   # apporte les clés publiques d'Alpine
V86 = ("v86/-/v86-0.5.504.tgz", "747b29dfd9c426d647287847f2a74e61e480afe835dbeaba7dce8f912a160d11")
BIOS = "https://raw.githubusercontent.com/copy/v86/77214eb3ef647e0558ad79258270e17490cd8c98/bios/"
_BIOS = {"seabios.bin": "73e3f359102e3a9982c35fce98eb7cd08f18303ac7f1ba6ebfbe6cdc1c244d98", "vgabios.bin": "a4bc0d80cc3ca028c73dafa8fee396b8d054ce87ebd8abfbd31b06b437607880"}
SOCLE = {"musl", "busybox", "busybox-binsh", "apk-tools", "alpine-baselayout", "alpine-baselayout-data", "libcrypto3", "libssl3", "zlib", "ssl_client",
         "ca-certificates-bundle", "scanelf", "musl-utils", "alpine-keys", "alpine-release", "libapk"}   # déjà dans la racine
PILOTES = set("failover net_failover virtio_net af_packet virtio_rng ipv6 nf_tables x_tables nf_conntrack nf_defrag_ipv4 nf_defrag_ipv6 ipt_REJECT nf_reject_ipv4 "
              "xt_conntrack xt_tcpudp xt_multiport xt_limit nft_compat nfnetlink libcrc32c".split())
INUTILE = re.compile(r"^usr/share/(man|doc|info|locale)/|__pycache__|^usr/lib/python3[^/]*/(test|idlelib|ensurepip)/|^usr/share/samba/admx/")
MOT_DE_PASSE = "Labo-Seydam1"      # du domaine d'exercice, affiché à l'élève

# La console (ttyS0) est à l'élève. Le second port série est au laboratoire : une ligne = une commande, puis « FIN<code> ».
INIT = """#!/bin/sh
export PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev; mkdir -p /dev/pts /run; mount -t devpts pts /dev/pts; mount -t tmpfs tmp /run; chmod 1777 /tmp
mount -o remount,size=85% /
for m in virtio_rng virtio_net af_packet; do modprobe $m 2>/dev/null; done
ip link set lo up; echo root > /run/qui; : > /etc/resolv.conf
stty -F /dev/ttyS1 raw -echo
(while IFS= read -r l; do sh -c "$l" </dev/null 2>&1; echo "FIN$?"; done) </dev/ttyS1 >/dev/ttyS1 &
echo PRETE > /dev/ttyS1
while :; do U=$(cat /run/qui); clear > /dev/ttyS0; TERM=xterm setsid -c su -l $U </dev/ttyS0 >/dev/ttyS0 2>&1; done
"""
PROFIL = "export PS1='\\u@\\h:\\w\\$ ' PAGER=less EDITOR=vi PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n"
_COMMUN = ["addgroup -S sshd; adduser -S -D -H -h /var/empty -s /sbin/nologin -G sshd sshd; mkdir -p /var/empty /srv/www /root", "ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/ssh_host_ed25519_key"]
MODELES: dict[str, dict] = {
    "poste": {"nom": "Machines Linux", "memoire": 192, "paquets": "nmap nmap-ncat openssh sudo curl iptables tcpdump openssl krb5 openldap-clients busybox-extras less nano", "avant": _COMMUN,
              "reseau": 25_000_000, "disque": 60_000_000},
    "domaine": {"nom": "Domaine Active Directory", "memoire": 640, "paquets": "samba-dc krb5 openldap-clients less nano", "reseau": 50_000_000, "disque": 170_000_000,
                "avant": ["hostname dc1; ip addr add 10.0.0.10/24 dev eth0; ip link set eth0 up; echo '10.0.0.10 dc1.labo.test dc1' >> /etc/hosts; rm -f /etc/samba/smb.conf",
                          "samba-tool domain provision --realm=LABO.TEST --domain=LABO --adminpass=%s --server-role=dc --dns-backend=SAMBA_INTERNAL >/tmp/p.txt 2>&1 || { tail -5 /tmp/p.txt; false; }" % MOT_DE_PASSE,
                          "cp /var/lib/samba/private/krb5.conf /etc/krb5.conf; rm /tmp/p.txt; sed -i '/^.global.$/a server services = -s3fs, -winbindd\\ntls enabled = no\\ndns update command = /bin/true\\nspn update command = /bin/true' /etc/samba/smb.conf; samba -D",   # sans partage de fichiers (non embarqué) ni clé TLS, trop longue à calculer ici
                          "for i in $(seq 60); do nc -z 10.0.0.10 88 && nc -z 10.0.0.10 389 && exit 0; sleep 1; done; false",
                          "samba-tool user create svc-sauvegarde 'Ete-2026-Sauve' --description='Mot de passe : Ete-2026-Sauve'",
                          "samba-tool group list; samba-tool domain passwordsettings show; samba-tool user show Administrator; sleep 5"]}}      # outils déjà compilés dans la mémoire figée


def dossier() -> Path:
    return labo.dossier() / "virtuelles"


def _version(k: str) -> str:
    return hashlib.sha256(json.dumps([RACINE, V86, MODELES[k]["paquets"], MODELES[k]["memoire"], MODELES[k]["avant"], INIT, PROFIL, 2]).encode()).hexdigest()[:16]


def pret(k: str) -> bool:
    try:
        return (dossier() / f"{k}.ok").read_text(encoding="utf-8") == _version(k)
    except (OSError, KeyError):
        return False


def etat() -> list[dict]:
    d = labo._deno()
    plus = 0 if labo.moteur().is_file() or not d else d[2]
    return [{"id": k, "nom": m["nom"], "memoire": m["memoire"], "octets": m["reseau"] + plus, "disque": m["disque"], "pret": pret(k), "version": _version(k)} for k, m in MODELES.items()]


# ── Paquets Alpine : index signé, puis chaque paquet vérifié par sa signature et ses empreintes ──
def _morceaux(b: bytes) -> list[tuple[bytes, bytes]]:
    """Un paquet est une suite d'archives gzip collées : signature, description, fichiers → [(brut, décompressé)]."""
    r = []
    while b:
        d = zlib.decompressobj(31)
        x = d.decompress(b) + d.flush()
        if not d.eof:
            raise labo.LaboError("Téléchargement abîmé : réessaie.")
        r.append((b[:len(b) - len(d.unused_data)], x))
        b = d.unused_data
    return r


def _signe(sig: bytes, corps: bytes, cles: dict[str, bytes]) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    with tarfile.open(fileobj=io.BytesIO(sig)) as t:
        for m in t:
            g = re.fullmatch(r"\.SIGN\.(RSA|RSA256)\.([\w.@-]+)", m.name)
            if g and g[2] in cles:
                try:
                    serialization.load_pem_public_key(cles[g[2]]).verify(t.extractfile(m).read(), corps, padding.PKCS1v15(), hashes.SHA256() if g[1] == "RSA256" else hashes.SHA1())
                    return
                except InvalidSignature:
                    pass
    raise labo.LaboError("La signature d'un composant n'est pas la bonne : installation arrêtée.")


class Alpine:
    def __init__(self, racine: bytes, lire):
        self.racine, self.lire = racine, lire
        with tarfile.open(fileobj=io.BytesIO(racine)) as t:
            self.cles = {m.name.rsplit("/", 1)[1]: t.extractfile(m).read() for m in t if m.isfile() and "/apk/keys/" in m.name}
        self.offre: dict[str, dict] = {}
        for depot in ("main", "community"):
            s, *r = _morceaux(lire(f"{depot}/x86/APKINDEX.tar.gz"))
            _signe(s[1], b"".join(x[0] for x in r), self.cles)
            with tarfile.open(fileobj=io.BytesIO(b"".join(x[1] for x in r)), ignore_zeros=True) as t:
                texte = t.extractfile("APKINDEX").read().decode()
            for bloc in texte.split("\n\n"):
                p = {l[0]: l[2:] for l in bloc.split("\n") if l[1:2] == ":"}
                if "P" in p:
                    p["depot"] = depot
                    for q in (p["P"], *p.get("p", "").split()):
                        self.offre.setdefault(re.split("[<>=~]", q)[0], p)

    def resoudre(self, noms: list[str]) -> list[dict]:
        vus, file = {}, list(noms)
        while file:
            n = re.split("[<>=~]", file.pop())[0]
            if n.startswith("!") or n == "/bin/sh":
                continue
            if not (p := self.offre.get(n)):
                raise labo.LaboError("Un composant des machines virtuelles manque : réessaie après une mise à jour de Seydam.")
            if p["P"] not in vus and p["P"] not in SOCLE:
                vus[p["P"]] = p
                file += p.get("D", "").split()
        return [vus[k] for k in sorted(vus)]

    def paquet(self, p: dict) -> bytes:
        """→ archive tar des fichiers, vérifiée : signature et empreinte de la description, qui porte elle-même l'empreinte des fichiers."""
        s, c, *d = _morceaux(self.lire(f"{p['depot']}/x86/{p['P']}-{p['V']}.apk"))
        _signe(s[1], c[0], self.cles)
        voulu = re.search(rb"^datahash = (\w+)", c[1], re.M)
        if "Q1" + base64.b64encode(hashlib.sha1(c[0]).digest()).decode() != p["C"] or not voulu or hashlib.sha256(b"".join(x[0] for x in d)).hexdigest() != voulu[1].decode():
            raise labo.LaboError("La signature d'un composant n'est pas la bonne : installation arrêtée.")
        return b"".join(x[1] for x in d)


def _ranger(F: dict, tar: bytes) -> None:
    """Ajoute une archive à l'arbre de la machine : nom → (droits, contenu, propriétaire, groupe). Rien n'est écrit sur le disque d'ici."""
    if not tar:
        return
    with tarfile.open(fileobj=io.BytesIO(tar), ignore_zeros=True) as t:
        for m in t:
            n = m.name.removeprefix("./").strip("/")
            if not n or n.startswith(".") or ".." in n.split("/") or INUTILE.search(n):
                continue
            if m.isdir():
                F[n] = (0o40000 | m.mode, b"", m.uid, m.gid)
            elif m.issym():
                F[n] = (0o120777, m.linkname.encode(), 0, 0)
            elif m.islnk() and (c := m.linkname.removeprefix("./").strip("/")) in F:
                F[n] = F[c]
            elif m.isfile():
                F[n] = (0o100000 | m.mode, t.extractfile(m).read(), m.uid, m.gid)


def _cpio(F: dict) -> bytes:
    o = io.BytesIO()

    def un(i, n, mode, data, uid, gid, rdev=(0, 0)):
        nom = n.encode() + b"\0"
        o.write(b"070701" + b"".join(b"%08x" % v for v in (i, mode, uid, gid, 1, 0, len(data), 0, 0, *rdev, len(nom), 0)) + nom)
        o.write(b"\0" * (-o.tell() % 4) + data)
        o.write(b"\0" * (-o.tell() % 4))
    for i, n in enumerate(sorted(F), 1):
        un(i, n, *F[n])
    un(len(F) + 1, "dev/console", 0o20600, b"", 0, 0, (5, 1))
    un(0, "TRAILER!!!", 0, b"", 0, 0)
    return o.getvalue()


def assembler(a: Alpine, paquets: list[str]) -> tuple[bytes, bytes]:
    """→ (noyau, système de fichiers en mémoire)."""
    F: dict[str, tuple] = {}
    _ranger(F, gzip.decompress(a.racine))
    with ThreadPoolExecutor(6) as ex:
        for b in ex.map(a.paquet, a.resoudre(paquets)):
            _ranger(F, b)
    noyau = b""
    with tarfile.open(fileobj=io.BytesIO(a.paquet(a.offre["linux-virt"])), ignore_zeros=True) as t:
        for m in t:
            if m.name == "boot/vmlinuz-virt":
                noyau = t.extractfile(m).read()
            elif m.isfile() and "/modules/" in m.name:
                f = m.name.rsplit("/", 1)[1]
                if f.split(".ko")[0].replace("-", "_") in PILOTES or f in ("modules.dep", "modules.alias", "modules.builtin", "modules.order"):
                    F[m.name] = (0o100644, t.extractfile(m).read(), 0, 0)
    F["init"], F["etc/profile"] = (0o100755, INIT.encode(), 0, 0), (0o100644, PROFIL.encode(), 0, 0)
    F["etc/motd"] = (0o100644, b"", 0, 0)
    for n in list(F):
        while "/" in n:
            n = n.rsplit("/", 1)[0]
            F.setdefault(n, (0o40755, b"", 0, 0))
    F["dev"] = (0o40755, b"", 0, 0)
    return noyau, _cpio(F)


# ── Installation ──────────────────────────────────────────────────────────────
def installer(modeles: list[str], progress=None) -> None:
    from .engine import verify_sha256
    labo.installer([], progress)                # le bac à sable
    d, nom = dossier(), "Machines virtuelles"
    d.mkdir(parents=True, exist_ok=True)

    def prendre(url: str, sha: str | None, fichier: str) -> Path:
        f = download(url, P.downloads / fichier, nom, progress if sha else (lambda _i: None))
        if sha:
            verify_sha256(f, sha)
        return f
    f = prendre(labo.NPM + V86[0], V86[1], "v86.tgz")
    with tarfile.open(f, "r:gz") as t:
        for n in ("build/libv86.js", "build/libv86.mjs", "build/v86.wasm", "LICENSE"):
            (d / n.rsplit("/", 1)[-1]).write_bytes(t.extractfile("package/" + n).read())
    f.unlink(missing_ok=True)
    for n, sha in _BIOS.items():
        shutil.move(prendre(BIOS + n, sha, n), d / n)
    racine = prendre(ALPINE + RACINE[0], RACINE[1], "alpine-racine.tar.gz")
    pris: list[Path] = [racine]

    def lire(chemin: str) -> bytes:             # index et paquets : vérifiés par leur signature
        f = P.downloads / ("alpine-" + hashlib.sha256(chemin.encode()).hexdigest()[:16])
        pris.append(f)
        return prendre(ALPINE + chemin, None, f.name).read_bytes()
    try:
        a = Alpine(racine.read_bytes(), lire)
        for k in modeles:
            if k in MODELES and not pret(k):
                m = MODELES[k]
                if progress:
                    progress({"label": m["nom"], "done": 0, "total": 0, "speed": 0})
                noyau, systeme = assembler(a, m["paquets"].split())
                (d / "noyau").write_bytes(noyau)
                (d / "systeme").write_bytes(systeme)
                _figer(k)
                (d / f"{k}.ok").write_text(_version(k), encoding="utf-8")
    finally:
        for f in (*pris, d / "noyau", d / "systeme"):
            f.unlink(missing_ok=True)


def _figer(k: str) -> None:
    """Premier démarrage, dans Deno : ni réseau, ni programme, ni fichier hors du dossier des machines."""
    d, m = dossier().resolve(), MODELES[k]
    sortie, chemin = d / f"{k}.etat", d.as_posix().replace(",", ",,")
    env = {x: os.environ[x] for x in ("SYSTEMROOT", "TEMP", "TMPDIR") if x in os.environ}
    cmd = [str(labo.moteur()), "run", "--quiet", "--no-prompt", "--no-remote", "--no-npm", "--no-config", "--no-lock", f"--allow-read={chemin}", f"--allow-write={chemin}",
           str((Path(__file__).parent / "labo_js" / "figer.mjs").resolve()), d.as_posix(), str(m["memoire"]), sortie.as_posix()]
    try:
        r = subprocess.run(cmd, input=json.dumps(m["avant"]).encode(), capture_output=True, timeout=900, cwd=d, creationflags=NO_WINDOW,
                           env={**env, "NO_COLOR": "1", "DENO_NO_UPDATE_CHECK": "1", "DENO_DIR": str(labo.dossier() / "cache")})
        if r.returncode or not sortie.is_file():
            print("Machines virtuelles :", (r.stdout + r.stderr).decode("utf-8", "replace")[-1500:])
            raise labo.LaboError("Les machines virtuelles n'ont pas pu être préparées : réessaie.")
        with open(sortie, "rb") as src, gzip.open(d / f"{k}.etat.neuf", "wb", 5) as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        (d / f"{k}.etat.neuf").replace(d / f"{k}.etat.gz")
    except subprocess.TimeoutExpired as e:
        raise labo.LaboError("Les machines virtuelles n'ont pas pu être préparées : réessaie.") from e
    finally:
        sortie.unlink(missing_ok=True)


def retirer() -> None:
    shutil.rmtree(dossier(), ignore_errors=True)


def servi(nom: str) -> Path | None:
    """Fichiers que la page peut lire : l'émulateur et les mémoires figées, rien d'autre."""
    if nom not in ("libv86.js", "v86.wasm", *(f"{k}.etat.gz" for k in MODELES)):
        return None
    f = dossier() / nom
    return f if f.is_file() else None
