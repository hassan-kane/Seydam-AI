"""Machines virtuelles : paquets vérifiés avant usage, assemblage, fichiers servis, droits, exercices bien formés.
Avec SEYDAM_VM_ESSAI=1 : vraie installation des machines Linux depuis Alpine (25 Mo) et premier démarrage."""
import base64
import gzip
import hashlib
import io
import json
import os
import tarfile

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from seydam import config, labo, paillasses, virtuelles
from test_auth import PW, PW2, app, client, home, login  # noqa: F401
from test_paillasses import _node


def _tar(fichiers) -> bytes:
    o = io.BytesIO()
    with tarfile.open(fileobj=o, mode="w") as t:
        for n, c in fichiers.items():
            m = tarfile.TarInfo(n)
            if isinstance(c, str):
                m.type, m.linkname = tarfile.SYMTYPE, c
                t.addfile(m)
            else:
                m.size, m.mode = len(c), 0o4755 if n.endswith("sudo") else 0o644
                t.addfile(m, io.BytesIO(c))
    return o.getvalue()


@pytest.fixture(scope="module")
def cle():
    return rsa.generate_private_key(65537, 2048)


def _depot(cle, gate=None):
    """Petit dépôt Alpine : deux paquets, un index, une racine qui porte la clé publique. gate(chemin, contenu) l'abîme au passage."""
    pub = cle.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = lambda b: gzip.compress(_tar({".SIGN.RSA.labo.rsa.pub": cle.sign(b, padding.PKCS1v15(), hashes.SHA1())}))
    f, index = {}, ""
    for nom, dep, contenu in (("sudo", "so:libx.so.1 /bin/sh !faux", {"usr/bin/sudo": b"elf", "usr/share/man/sudo.1": b"x", "../evade": b"x", "etc/lien": "/bin/sh"}),
                              ("libx", "", {"lib/libx.so.1": b"lib"}), ("linux-virt", "", {"boot/vmlinuz-virt": b"NOYAU", "lib/modules/7/kernel/virtio_net.ko.gz": b"m", "lib/modules/7/kernel/inutile.ko.gz": b"m"})):
        d = gzip.compress(_tar(contenu)); c = gzip.compress(_tar({".PKGINFO": b"pkgname = x\ndatahash = " + hashlib.sha256(d).hexdigest().encode() + b"\n"}))
        f[f"main/x86/{nom}-1-r0.apk"] = signer(c) + c + d
        index += f"C:Q1{base64.b64encode(hashlib.sha1(c).digest()).decode()}\nP:{nom}\nV:1-r0\nD:{dep}\np:{'so:libx.so.1=1' if nom == 'libx' else ''}\n\n"
    for depot in ("main", "community"):
        i = gzip.compress(_tar({"APKINDEX": (index if depot == "main" else "").encode()})); f[f"{depot}/x86/APKINDEX.tar.gz"] = signer(i) + i
    lire = lambda n: gate(n, f[n]) if gate else f[n]
    return virtuelles.Alpine(gzip.compress(_tar({"./etc/apk/keys/labo.rsa.pub": pub, "./bin/busybox": b"bb"})), lire)


def _lire_cpio(b):
    r, i = {}, 0
    while True:
        assert b[i:i + 6] == b"070701"
        h = [int(b[i + 6 + 8 * k:i + 14 + 8 * k], 16) for k in range(13)]
        nom = b[i + 110:i + 110 + h[11] - 1].decode(); i += 110 + h[11]; i += -i % 4
        if nom == "TRAILER!!!":
            return r
        r[nom] = (h[1], b[i:i + h[6]]); i += h[6]; i += -i % 4


def test_assembler(cle):
    a = _depot(cle)
    assert [p["P"] for p in a.resoudre(["sudo"])] == ["libx", "sudo"]
    noyau, c = virtuelles.assembler(a, ["sudo"])
    F = _lire_cpio(c)
    assert noyau == b"NOYAU" and F["bin/busybox"][1] == b"bb" and F["lib/libx.so.1"][1] == b"lib"
    assert F["usr/bin/sudo"] == (0o104755, b"elf") and F["etc/lien"] == (0o120777, b"/bin/sh") and F["usr"][0] == 0o40755
    assert F["init"][0] == 0o100755 and b"ttyS1" in F["init"][1] and "dev/console" in F
    assert "lib/modules/7/kernel/virtio_net.ko.gz" in F and "lib/modules/7/kernel/inutile.ko.gz" not in F
    assert not any("man" in n or "evade" in n for n in F)


def test_rien_de_non_signe(cle):
    autre = rsa.generate_private_key(65537, 2048)
    faux = _depot(autre)                                     # même dépôt, signé par quelqu'un d'autre
    for chemin in ("main/x86/APKINDEX.tar.gz", "main/x86/sudo-1-r0.apk"):
        with pytest.raises(labo.LaboError, match="signature"):
            virtuelles.assembler(_depot(cle, lambda n, b: faux.lire(n) if n == chemin else b), ["sudo"])
    echange = gzip.compress(_tar({"usr/bin/sudo": b"piege"}))    # signature et description d'origine, fichiers remplacés

    def remplacer(n, b):
        return b"".join(x[0] for x in virtuelles._morceaux(b)[:2]) + echange if n.endswith("sudo-1-r0.apk") else b
    with pytest.raises(labo.LaboError, match="signature"):
        virtuelles.assembler(_depot(cle, remplacer), ["sudo"])
    with pytest.raises(labo.LaboError, match="abîmé"):
        virtuelles.assembler(_depot(cle, lambda n, b: b[:-9] if n.endswith("libx-1-r0.apk") else b), ["sudo"])
    # un vieux paquet authentique ne remplace pas celui de l'index
    with pytest.raises(labo.LaboError):
        virtuelles.assembler(_depot(cle, lambda n, b: _depot(cle).lire("main/x86/libx-1-r0.apk") if n.endswith("sudo-1-r0.apk") else b), ["sudo"])
    with pytest.raises(labo.LaboError, match="manque"):
        _depot(cle).resoudre(["absent"])


def test_routes(app, home, monkeypatch):  # noqa: F811
    from seydam import auth
    auth.create_user("awa", PW, "admin"); auth.create_user("moussa", PW2, "membre")
    a, m, d = client(app), client(app), virtuelles.dossier()
    login(a, "awa", PW); login(m, "moussa", PW2)
    d.mkdir(parents=True); (d / "libv86.js").write_text("//"); (d / "poste.etat.gz").write_bytes(b"e"); (d / "poste.ok").write_text(virtuelles._version("poste"))
    r = m.get("/api/labo/virtuelles").json()
    assert [x["pret"] for x in r["modeles"]] == [True, False] and not r["peutInstaller"] and a.get("/api/labo/virtuelles").json()["peutInstaller"]
    assert m.get("/api/labo/virtuelles/fichier/libv86.js").headers["content-type"].startswith("text/javascript")
    assert m.get("/api/labo/virtuelles/fichier/poste.etat.gz").content == b"e" and "content-encoding" not in m.get("/api/labo/virtuelles/fichier/poste.etat.gz").headers
    for n in ("poste.ok", "seabios.bin", "domaine.etat.gz", "..%2Fpython.ok"):
        assert m.get("/api/labo/virtuelles/fichier/" + n).status_code == 404, n
    assert client(app).get("/api/labo/virtuelles").status_code == 401
    monkeypatch.setattr(virtuelles, "installer", lambda *_a: None)
    assert m.post("/api/labo/installer/virtuelles", json={"modeles": ["poste"]}).status_code == 403 and m.delete("/api/labo/installer/virtuelles").status_code == 403 and d.is_dir()
    # seul le fil des machines peut compiler du WebAssembly ; la page, non
    assert "wasm-unsafe-eval" in m.get("/ui/virtuelles-moteur.js").headers["content-security-policy"] and "wasm-unsafe-eval" not in m.get("/").headers["content-security-policy"]
    assert a.delete("/api/labo/installer/virtuelles").json() == {"ok": True} and not d.exists()


def test_exercices(tmp_path):
    r = _node(tmp_path, "dire(Object.fromEntries(Object.entries(Virtuelles.EX).map(([k, e]) => [k, { m: e.machines, p: e.prepare(), b: e.buts }])));")
    assert set(r) == {"linux", "reseau", "intrusion", "enquete", "annuaire"} <= set(paillasses.CATALOGUE)
    for k, e in r.items():
        noms = [m["nom"] for m in e["m"]]
        assert len(set(noms)) == len(noms) == len({m["ip"] for m in e["m"]}) and all(m["modele"] in virtuelles.MODELES for m in e["m"]), k
        assert set(e["p"]) <= set(noms) and len(e["b"]) >= 4
        assert all("\n" not in c for l in e["p"].values() for c in l), k                    # une ligne = une commande
        for texte, indice, verifs in e["b"]:
            assert texte and indice and verifs and all(n in noms and "\n" not in c for n, c in verifs), (k, texte)
    for texte, attendu in {"Apprends-moi le pentest": "intrusion", "un cours sur Active Directory": "annuaire", "débuter avec le terminal Linux": "linux", "configurer un pare-feu et des ports TCP": "reseau"}.items():
        assert paillasses.choisir(texte)[0][0] == attendu, texte


@pytest.mark.skipif(not os.environ.get("SEYDAM_VM_ESSAI"), reason="télécharge 70 Mo : SEYDAM_VM_ESSAI=1")
def test_vraies_machines(tmp_path, monkeypatch):
    monkeypatch.setattr(config.P, "home", tmp_path); monkeypatch.setattr(config.P, "downloads", tmp_path / "dl"); (tmp_path / "dl").mkdir()
    virtuelles.installer(["poste"])
    f = virtuelles.servi("poste.etat.gz")
    assert virtuelles.pret("poste") and f.stat().st_size > 10_000_000 and not list((tmp_path / "dl").iterdir())
    assert not {"noyau", "systeme", "poste.etat"} & {x.name for x in virtuelles.dossier().iterdir()}
    assert json.dumps(virtuelles.etat())
