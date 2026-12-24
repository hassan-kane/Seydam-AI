"""Recherche plein texte dans les paquets .zim, sans dépendance sous GPL : index SQLite FTS5 (domaine public).

L'index d'un paquet se construit une fois, en tâche de fond et à basse priorité, dans un processus à part :
`python -m seydam.zimindex <paquet.zim> <index.db>`. Il ne garde que les mots (racines sans accents), pas le texte : les
articles sont relus dans le paquet. En attendant qu'il soit prêt, la recherche se fait sur les titres.
"""
from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

VERSION = 1   # à augmenter si le contenu de l'index change : les paquets sont alors réindexés
CORPS_MAX = 24000        # caractères indexés par article : le début porte l'essentiel
ARTICLES_MAX = 700_000   # au-delà (Stack Overflow, Wikipédia anglais entier), l'index coûterait des heures
MOTS_MAX = 12            # mots de la question réellement cherchés
_LOTS = 4000             # entrées lues par lot
_EN_COURS: dict[str, dict] = {}
_VERROU = threading.Lock()


def _mots(s: str) -> str:
    from .kits.retrieval import tokenize
    return " ".join(w[:-2] + "c" if w.endswith("qu") else w for w in tokenize(s))   # répliqué = réplication


def _lot(paquet: str, debut: int, fin: int) -> list[tuple[str, str, str]]:
    """(chemin, titre, corps) des articles d'un lot d'entrées, déjà réduits à leurs mots."""
    from . import zim
    z, out = _ouvert(paquet), []
    lignes = []
    for i in range(debut, fin):
        d = z._dirent(i)
        if d["ns"] == z.ns and d["mime"] < len(z.mimes) and d["mimetype"].startswith("text/html") and not d["url"].startswith("content/page_content_"):
            j = z._find(d["ns"], c) if (c := zim.page_cours(d["url"])) else None
            lignes.append((d, j or d, bool(j)))
    for d, source, cours in sorted(lignes, key=lambda x: (x[1]["cluster"], x[1]["blob"])):   # par bloc compressé : chacun n'est ouvert qu'une fois
        try:
            brut = z._blob(source)
            brut = zim.html_cours(d["title"], brut) if cours else brut
        except (zim.ZimError, OSError, ValueError, IndexError):
            continue
        texte = zim.html_to_text(brut[:400_000])[:CORPS_MAX]
        if len(texte) > 60:
            out.append((d["url"], _mots(d["title"]), _mots(texte)))
    return out


_Z: dict[str, object] = {}


def _ouvert(paquet: str):
    from . import zim
    if paquet not in _Z:
        _Z[paquet] = zim.PureZim(paquet)
    return _Z[paquet]


def construire(paquet: str, dest: str, ouvriers: int = 0, suivi=None) -> int:
    """Écrit l'index complet à côté, puis le met en place d'un coup. Renvoie le nombre d'articles."""
    z = _ouvert(paquet)
    ouvriers = ouvriers or max(1, min(6, (os.cpu_count() or 2) // 3))
    tmp = Path(dest).with_suffix(".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript("""PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-65536;
        CREATE TABLE info(cle TEXT PRIMARY KEY, valeur TEXT); CREATE TABLE art(id INTEGER PRIMARY KEY, chemin TEXT);
        CREATE VIRTUAL TABLE mots USING fts5(titre, corps, content='', tokenize='ascii');""")
    n = 0
    bornes = [(a, min(a + _LOTS, z.entry_count)) for a in range(0, z.entry_count, _LOTS)]

    def ranger(lignes):
        nonlocal n
        for chemin, titre, corps in lignes:
            n += 1
            db.execute("INSERT INTO art VALUES(?,?)", (n, chemin))
            db.execute("INSERT INTO mots(rowid,titre,corps) VALUES(?,?,?)", (n, titre, corps))
    if len(bornes) < 3 or ouvriers == 1:
        for i, (a, b) in enumerate(bornes, 1):
            ranger(_lot(paquet, a, b))
            if suivi:
                suivi(i, len(bornes))
    else:
        with ProcessPoolExecutor(ouvriers) as ex:
            for i, lignes in enumerate(ex.map(_lot, [paquet] * len(bornes), *zip(*bornes)), 1):
                ranger(lignes)
                if suivi:
                    suivi(i, len(bornes))
    db.execute("INSERT INTO mots(mots) VALUES('optimize')")
    db.executemany("INSERT INTO info VALUES(?,?)", [("version", str(VERSION)), ("uuid", z.uuid), ("articles", str(n))])
    db.commit()
    db.close()
    os.replace(tmp, dest)
    return n


def pret(dest: Path, uuid: str) -> bool:
    try:
        db = sqlite3.connect(f"file:{dest.as_posix()}?mode=ro", uri=True)
        try:
            info = dict(db.execute("SELECT cle, valeur FROM info"))
        finally:
            db.close()
        return info.get("version") == str(VERSION) and info.get("uuid") == uuid
    except sqlite3.Error:
        return False


def chercher(dest: Path, question: str, k: int = 5) -> list[str]:
    """Chemins des articles, du plus au moins pertinent (BM25 : les mots rares comptent plus, ceux du titre encore plus)."""
    mots = list(dict.fromkeys(re.findall(r"[a-z0-9]+", _mots(question))))[:MOTS_MAX]
    if not mots:
        return []
    db = sqlite3.connect(f"file:{dest.as_posix()}?mode=ro", uri=True)
    try:
        q = " OR ".join(f'"{m}"' for m in mots)
        return [c for (c,) in db.execute(
            "SELECT art.chemin FROM mots JOIN art ON art.id=mots.rowid WHERE mots MATCH ? ORDER BY bm25(mots, 5.0, 1.0) LIMIT ?", (q, k))]
    finally:
        db.close()


# ── En tâche de fond ──────────────────────────────────────────────────────────
def etat(pid: str) -> dict | None:
    return _EN_COURS.get(pid)


def lancer(pid: str, paquet: Path, dest: Path, fini=None) -> bool:
    """Construit l'index dans un processus à part, à basse priorité. Un seul à la fois ; les autres attendent leur tour."""
    with _VERROU:
        if pid in _EN_COURS:
            return False
        _EN_COURS[pid] = {"fait": 0, "total": 0}

    def travail():
        try:
            with _FILE:
                drap = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                cmd = [sys.executable, "-X", "utf8", "-m", "seydam.zimindex", str(paquet), str(dest)]
                if os.name != "nt":
                    cmd = ["nice", "-n", "10", *cmd]
                env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[1]), os.environ.get("PYTHONPATH", "")])}
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=drap, env=env)
                _PROC[pid] = p
                try:
                    for ligne in p.stdout:
                        if m := re.match(r"(\d+)/(\d+)", ligne):
                            _EN_COURS[pid].update(fait=int(m[1]), total=int(m[2]))
                    p.wait()
                finally:
                    _PROC.pop(pid, None)
                if fini:
                    fini(p.returncode == 0)
        finally:
            _EN_COURS.pop(pid, None)
    threading.Thread(target=travail, daemon=True, name=f"index-{pid}").start()
    return True


_FILE = threading.Lock()
_PROC: dict[str, subprocess.Popen] = {}


def arreter(pid: str) -> None:
    """Paquet retiré : son index en construction s'arrête et libère le fichier."""
    p = _PROC.get(pid)
    if p and p.poll() is None:
        p.terminate()
        p.wait(10)


if __name__ == "__main__":
    t0 = time.time()
    total = construire(sys.argv[1], sys.argv[2], suivi=lambda i, n: print(f"{i}/{n}", flush=True))
    print(f"fini : {total} articles en {time.time() - t0:.0f} s", flush=True)
