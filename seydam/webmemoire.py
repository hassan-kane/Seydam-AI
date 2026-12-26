"""Mémoire des lectures sur Internet : ce qui vient d'être lu n'est pas redemandé.

Seul du contenu public y entre. Les mots cherchés ne sont pas écrits (seulement leur empreinte), et tout s'efface après 60 jours."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time

from .config import P

MAX = 3000


def _base() -> sqlite3.Connection:
    d = P.home / "cache"
    d.mkdir(parents=True, exist_ok=True)
    b = sqlite3.connect(d / "web.db", timeout=3)
    b.execute("CREATE TABLE IF NOT EXISTS e(k TEXT PRIMARY KEY, t REAL, v TEXT)")
    return b


def _cle(genre: str, quoi: str) -> str:
    return hashlib.sha256(f"{genre}\0{quoi.strip().lower()}".encode()).hexdigest()


def lire(genre: str, quoi: str, duree: float):
    """(valeur, lue_le) ou None si jamais lu ou trop ancien."""
    try:
        b = _base()
        try:
            r = b.execute("SELECT t, v FROM e WHERE k=?", (_cle(genre, quoi),)).fetchone()
        finally:
            b.close()
        return (json.loads(r[1]), r[0]) if r and 0 <= time.time() - r[0] < duree else None
    except (sqlite3.Error, OSError, ValueError):
        return None   # une mémoire abîmée ne doit jamais empêcher de chercher


def garder(genre: str, quoi: str, valeur) -> None:
    try:
        b = _base()
        try:
            with b:
                b.execute("INSERT OR REPLACE INTO e VALUES(?,?,?)", (_cle(genre, quoi), time.time(), json.dumps(valeur, ensure_ascii=False)))
                b.execute("DELETE FROM e WHERE t < ?", (time.time() - 60 * 86400,))
                b.execute("DELETE FROM e WHERE k IN (SELECT k FROM e ORDER BY t DESC LIMIT -1 OFFSET ?)", (MAX,))
        finally:
            b.close()
    except (sqlite3.Error, OSError, ValueError, TypeError):
        pass


def vider() -> None:
    b = _base()
    try:
        with b:
            b.execute("DELETE FROM e")
        b.execute("VACUUM")
    finally:
        b.close()


# ── Clés des moteurs de recherche ─────────────────────────────────────────────
def _fichier():
    return P.home / "web-secrets.json"


def cle(moteur: str) -> str | None:
    try:
        return json.loads(_fichier().read_text(encoding="utf-8")).get(moteur) or None
    except (OSError, ValueError, AttributeError):
        return None


def garder_cle(moteur: str, valeur: str | None) -> None:
    from .mcp import _write_json   # même écriture privée que les autres secrets
    try:
        tout = json.loads(_fichier().read_text(encoding="utf-8"))
        tout = tout if isinstance(tout, dict) else {}
    except (OSError, ValueError):
        tout = {}
    tout.pop(moteur, None)
    _write_json(_fichier(), {**tout, moteur: valeur} if valeur else tout, private=True)
