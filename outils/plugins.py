"""Pour l'équipe de Seydam : relire, valider et retirer les plugins de la communauté (plugins/LISEZMOI.md).

    python outils/plugins.py deplier FICHIER.seydamkit   range un kit dans plugins/sources/, lisible fichier par fichier
    python outils/plugins.py verifier [DOSSIER ...]      contrôles automatiques (aussi lancés par GitHub sur chaque proposition)
    python outils/plugins.py catalogue --cle DOSSIER     demande un oui pour chaque nouveau plugin, puis signe le catalogue

Le contrôle automatique ne remplace pas la relecture : lui montre où regarder, une personne décide. Rien n'est envoyé."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import io
import json
import re
import sys
import time
import unicodedata
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from seydam import kitpkg, plugins  # noqa: E402

DOSSIER = RACINE / "plugins"
# à relire de près dans une application : le cadre isolé les bloque déjà, mais leur présence demande une explication
SUSPECT = {"adresse Internet": r"https?://(?!www\.w3\.org/)", "appel réseau": r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|RTCPeerConnection|importScripts)\b",
           "code fabriqué à la volée": r"\b(eval|Function|atob|WebAssembly)\s*[(.]", "sort de son cadre": r"\b(window\.(top|parent|opener)|parent\.postMessage|location\s*[.=])",
           "ligne illisible": r"[^\n]{4000,}"}


def emballer(src: Path) -> bytes:
    """Toujours les mêmes octets pour les mêmes fichiers : l'empreinte signée est celle de ce qui a été relu."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for f in sorted((f for f in src.rglob("*") if f.is_file()), key=lambda f: f.relative_to(src).as_posix()):
            if f.is_symlink():
                raise kitpkg.KitError(f"Lien interdit : {f.name}")
            i = zipfile.ZipInfo(f.relative_to(src).as_posix(), (1980, 1, 1, 0, 0, 0))
            i.external_attr, i.create_system = 0o644 << 16, 3
            z.writestr(i, f.read_bytes())
    return b.getvalue()


def _invisibles(t: str) -> bool:
    """Caractères qu'un relecteur ne voit pas : ils peuvent cacher une consigne (les liants des écritures arabe et indiennes sont permis)."""
    return any((unicodedata.category(c) in ("Cf", "Co", "Cn") and c not in "\u200c\u200d\ufeff\u200e\u200f\u00ad") or "\U000e0000" <= c <= "\U000e0fff" for c in t)


def controler(src: Path) -> tuple[dict | None, list[str], list[str]]:
    """(kit lu, ce qui interdit de le publier, ce qu'il faut relire de près)"""
    try:
        data = emballer(src)
        k = kitpkg.read(data)
    except (kitpkg.KitError, OSError) as e:
        return None, [str(e)], []
    non, voir = plugins.interdits(k), []
    if len(data) > plugins.MAX_PLUGIN:
        non.append("Il est trop lourd.")
    if src.name != k["manifest"]["id"]:
        non.append(f"Son dossier doit s'appeler {k['manifest']['id']}.")
    for f in sorted(src.rglob("*")):
        if f.is_file():
            nom = f.relative_to(src).as_posix()
            try:
                t = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                voir.append(f"{nom} : fichier binaire, à ouvrir")
                continue
            if f.suffix == ".json":         # « \\u200b » écrit en toutes lettres redevient un caractère invisible une fois lu
                t = json.dumps(json.loads(t), ensure_ascii=False, indent=0)
            if _invisibles(t):
                non.append(f"{nom} contient des caractères invisibles.")
            if nom.startswith("apps/"):
                voir += [f"{nom} : {quoi}" for quoi, motif in SUSPECT.items() if re.search(motif, t)]
    voir += [f"compétence « {s['name']} » : se sert de {', '.join(s['tools'])}" for s in k["skills"] if s["tools"]]
    return k, non, voir


def deplier(f: Path) -> Path:
    data = f.read_bytes()
    k = kitpkg.read(data)
    d = DOSSIER / "sources" / k["manifest"]["id"]
    if d.exists():
        sys.exit(f"{d} existe déjà : retire-le d'abord si tu veux le remplacer.")
    for n in k["zip"].namelist():           # chemins déjà vérifiés par kitpkg.read
        if not n.endswith("/"):
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_bytes(k["zip"].read(n))
    return d


def _dossiers() -> list[Path]:
    d = DOSSIER / "sources"
    return sorted(p for p in d.iterdir() if p.is_dir()) if d.is_dir() else []


def verifier(dossiers: list[Path]) -> bool:
    bon = True
    for d in dossiers:
        k, non, voir = controler(d)
        bon &= not non
        print(f"\n{d.name} {k['manifest']['version'] if k else ''} : {'REFUSÉ' if non else 'contrôles réussis'}")
        for x in non:
            print("  ✗", x)
        for x in voir:
            print("  à relire :", x)
    return bon


def catalogue(accepter, signer) -> dict | None:
    """Écrit plugins/catalogue/. `accepter(kit, à relire)` rend la décision de la personne pour chaque nouvelle version."""
    sortie = DOSSIER / "catalogue"
    try:
        avant = json.loads((sortie / "catalogue.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        avant = {"numero": 0, "plugins": []}
    fr = DOSSIER / "retires.json"
    retires = json.loads(fr.read_text(encoding="utf-8")) if fr.exists() else []
    liste = {(p["id"], p["version"]): p for p in avant["plugins"]}
    for d in _dossiers():
        k, non, voir = controler(d)
        if non:
            print(f"{d.name} : écarté ({' '.join(non)})")
            continue
        m, data = k["manifest"], emballer(d)
        cle, h = (m["id"], m["version"]), hashlib.sha256(data).hexdigest()
        if cle in liste:
            if liste[cle]["sha256"] != h:
                sys.exit(f"{m['id']} {m['version']} est déjà publié avec un autre contenu : il faut un nouveau numéro de version.")
            continue
        if not accepter(k, voir):
            continue
        (sortie / "paquets").mkdir(parents=True, exist_ok=True)
        (sortie / "paquets" / f"{m['id']}-{m['version']}{kitpkg.EXT}").write_bytes(data)
        liste[cle] = {"id": m["id"], "version": m["version"], "name": m["name"], "description": m["description"], "author": m["author"], "license": m["license"],
                      "sha256": h, "octets": len(data), "contenu": {x: len(k[x]) for x in ("skills", "collections", "apps", "zim")}}
    neuf = {"type": plugins.TYPE, "numero": avant["numero"] + 1, "date": time.strftime("%Y-%m-%d"), "plugins": list(liste.values()), "retires": retires}
    if (neuf["plugins"], neuf["retires"]) == (avant["plugins"], avant.get("retires", [])):
        return None
    brut = json.dumps(neuf, ensure_ascii=False, indent=1).encode("utf-8")
    sig = signer(brut)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "catalogue.json").write_bytes(brut)
    (sortie / "catalogue.sig").write_bytes(sig)
    return neuf


def _demander(k: dict, voir: list[str]) -> bool:
    m = k["manifest"]
    print(f"\n{m['name']} ({m['id']} {m['version']}), de {m['author']}, licence {m['license']}\n  {m['description']}")
    for x in voir:
        print("  à relire :", x)
    return input("  L'as-tu relu en entier, et l'acceptes-tu ? Écris « oui » : ").strip().lower() == "oui"


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("geste", choices=["deplier", "verifier", "catalogue"])
    a.add_argument("chemins", nargs="*", type=Path)
    a.add_argument("--cle", type=Path)
    o = a.parse_args()
    if o.geste == "deplier":
        for f in o.chemins:
            print("Rangé dans", deplier(f))
    elif o.geste == "verifier":
        sys.exit(0 if verifier(o.chemins or _dossiers()) else 1)
    else:
        if not o.cle:
            sys.exit("Donne le dossier de la clé : --cle DOSSIER")
        from publier import signer
        n = catalogue(_demander, lambda brut: signer(brut, o.cle, getpass.getpass("\nPhrase secrète : ")))
        print("Rien de nouveau : le catalogue ne change pas." if n is None else f"\nCatalogue n° {n['numero']} signé, {len(n['plugins'])} plugin(s). Il reste à l'envoyer sur GitHub.")


if __name__ == "__main__":
    main()
