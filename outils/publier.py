"""Pour l'éditeur de Seydam : préparer une version à publier, et la signer.

    python outils/publier.py cle  DOSSIER      crée la clé de l'éditeur (une seule fois ; garde DOSSIER hors ligne, avec une copie)
    python outils/publier.py paquet            prépare dist/ depuis le dernier commit (signé si --cle DOSSIER est donné)
           [--cle DOSSIER] [--notes fichier.md]

Les trois fichiers de dist/ se joignent ensuite à la version sur GitHub. Rien n'est envoyé par ce programme."""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import io
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from seydam.relais import GERES  # noqa: E402


def _git(*a: str) -> bytes:
    # fins de ligne du dépôt, pas celles du poste de l'éditeur : préparé sous Windows, install.sh ne marcherait plus sur Mac ni Linux
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "-C", str(RACINE), *a], check=True, capture_output=True).stdout


def creer_cle(dossier: Path, phrase: str) -> str:
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    f = dossier / "seydam-editeur.pem"
    if f.exists():
        sys.exit(f"Une clé existe déjà : {f}. Elle n'est pas remplacée.")
    if len(phrase) < 12:
        sys.exit("Phrase secrète trop courte : au moins 12 caractères.")
    k = Ed25519PrivateKey.generate()
    dossier.mkdir(parents=True, exist_ok=True)
    f.write_bytes(k.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.BestAvailableEncryption(phrase.encode())))
    f.chmod(0o600)
    return base64.b64encode(k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)).decode()


def signer(brut: bytes, dossier: Path, phrase: str) -> bytes:
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    k = load_pem_private_key((dossier / "seydam-editeur.pem").read_bytes(), phrase.encode())
    return base64.b64encode(k.sign(brut))


def paquet(sortie: Path, notes: str = "", commit: str = "HEAD") -> bytes:
    """Archive des fichiers suivis par Git (jamais un fichier local oublié), et son manifeste."""
    def constante(fichier: str, nom: str) -> str:
        return re.search(rf'^{nom} = "?([\w.]+)"?', _git("show", f"{commit}:{fichier}").decode("utf-8"), re.M)[1]
    version, fmt = constante("seydam/__init__.py", "__version__"), int(constante("seydam/maj.py", "FORMAT"))
    sortie.mkdir(parents=True, exist_ok=True)
    nom = f"seydam-ai-{version}.zip"
    base = {"version": version, "format": fmt, "python": "3.11", "date": time.strftime("%Y-%m-%d")}
    source = zipfile.ZipFile(io.BytesIO(_git("archive", "--format=zip", commit)))
    with zipfile.ZipFile(sortie / nom, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for i in source.infolist():
            if not i.is_dir() and i.filename.split("/")[0] in GERES:
                z.writestr(i.filename, source.read(i))
        z.writestr("manifeste.json", json.dumps(base))
    b = (sortie / nom).read_bytes()
    brut = json.dumps({**base, "archive": nom, "octets": len(b), "sha256": hashlib.sha256(b).hexdigest(), "notes": notes}, ensure_ascii=False, indent=1).encode("utf-8")
    (sortie / "manifeste.json").write_bytes(brut)
    (sortie / "manifeste.sig").unlink(missing_ok=True)
    return brut


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("geste", choices=["cle", "paquet"])
    a.add_argument("dossier", nargs="?", type=Path)
    a.add_argument("--cle", type=Path)
    a.add_argument("--notes", type=Path)
    o = a.parse_args()
    if o.geste == "cle":
        if not o.dossier:
            sys.exit("Donne le dossier où ranger la clé.")
        p = getpass.getpass("Phrase secrète (au moins 12 caractères) : ")
        if p != getpass.getpass("Encore une fois : "):
            sys.exit("Les deux phrases sont différentes.")
        print(f"\nClé privée rangée dans {o.dossier}. Garde-la hors ligne, avec une copie ailleurs.\nClé publique, à mettre dans CLE_EDITEUR (seydam/maj.py) :\n\n  {creer_cle(o.dossier, p)}\n")
        return
    sortie = RACINE / "dist"
    brut = paquet(sortie, o.notes.read_text(encoding="utf-8") if o.notes else "")
    if o.cle:
        (sortie / "manifeste.sig").write_bytes(signer(brut, o.cle, getpass.getpass("Phrase secrète : ")))
    print(f"Prêt dans {sortie} : " + ", ".join(sorted(p.name for p in sortie.iterdir())) + ("" if o.cle else "  (non signé)"))


if __name__ == "__main__":
    main()
