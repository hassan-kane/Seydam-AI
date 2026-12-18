"""Sentinelle — socle : registre des collecteurs et des vérifications, exécuteurs de commandes (réel ou jeux d'essai).

Architecture d'extensions
- Un **collecteur** lit une catégorie d'informations (réseau, pare-feu…) sur un système donné, EN LECTURE SEULE, et
  renvoie des données normalisées, identiques d'un système à l'autre. Il se déclare avec @collecteur(...) : catégorie,
  systèmes couverts, et la liste lisible de ce qu'il lit (montrée à l'utilisateur AVANT l'analyse, pour son accord).
- Une **vérification** est une règle déterministe : elle lit les données normalisées d'une ou plusieurs catégories et
  produit des constats (critique, à surveiller, OK, information) qui citent les données sur lesquelles ils s'appuient.
  Elle se déclare avec @verification(...).
Ajouter un diagnostic (lenteurs, disque, batterie, pilotes…) : un module qui déclare ses collecteurs et ses
vérifications, importé dans sentinelle/__init__.py, plus ses textes dans textes.py. Rien d'autre à toucher.

Exécuteurs : toutes les lectures passent par un exécuteur. `ExecuteurReel` lance les commandes standard du système
(jamais de shell, délai maximal, aucune écriture) ; `ExecuteurFixtures` rejoue des sorties enregistrées (tests, mode
démonstration) : aucune commande n'est alors lancée et rien n'est lu sur la machine.
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

WINDOWS, MACOS, LINUX = "windows", "macos", "linux"
SYSTEMES = (WINDOWS, MACOS, LINUX)
REGLE_PORT = "Seydam-Sentinelle-Port-"   # règles de pare-feu posées par Sentinelle (remediation.py), relues par le collecteur
NIVEAUX = ("critique", "attention", "info", "ok")   # du plus grave au plus rassurant


def systeme_courant(plateforme: str | None = None) -> str:
    p = plateforme or sys.platform
    return WINDOWS if p == "win32" else MACOS if p == "darwin" else LINUX


# ── Résultat d'une commande ───────────────────────────────────────────────────
@dataclass
class Resultat:
    rc: int | None            # code de retour ; None : commande absente ou délai dépassé
    out: str = ""
    err: str = ""
    duree: float = 0.0
    absente: bool = False     # commande introuvable sur ce système
    delai: bool = False       # délai dépassé

    @property
    def ok(self) -> bool:
        return self.rc == 0 and not self.absente and not self.delai


# ── Exécuteurs ────────────────────────────────────────────────────────────────
class Executeur:
    """Interface commune. `cle` identifie la commande (clé des jeux d'essai) ; `argv` est la commande réelle."""
    systeme: str = LINUX
    admin: bool = False       # droits administrateur (certaines lectures en dépendent)
    demo: bool = False
    accueil: str = "~"        # dossier personnel (pour les listes de démarrage propres au compte)

    def cmd(self, cle: str, argv: list[str], delai: float = 30) -> Resultat:
        raise NotImplementedError

    def lire(self, chemin: str) -> str | None:
        raise NotImplementedError

    def lister(self, dossier: str) -> list[str] | None:
        raise NotImplementedError

    def existe(self, chemin: str) -> bool:
        raise NotImplementedError

    def date(self, chemin: str) -> float | None:
        """Date de dernière modification d'un fichier (sans le lire)."""
        raise NotImplementedError

    def powershell(self, cle: str, script: str, delai: float = 45) -> Resultat:
        """Script PowerShell en lecture seule (Windows). Sortie forcée en UTF-8, sans profil, sans interaction."""
        entete = "$ErrorActionPreference='SilentlyContinue';$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        # script encodé (UTF-16LE, base64) : aucun souci de guillemets entre Python, la ligne de commande et PowerShell
        code = base64.b64encode((entete + script).encode("utf-16-le")).decode("ascii")
        return self.cmd(cle, ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", code], delai)


def _est_admin() -> bool:
    try:
        if os.name == "nt":
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:  # noqa: BLE001 - inconnu : on suppose que non
        return False


class ExecuteurReel(Executeur):
    """Commandes standard du système. Jamais de shell (arguments en liste), entrée fermée, délai maximal, environnement
    en anglais neutre (sorties analysables), aucune fenêtre sous Windows. Rien n'est écrit."""

    def __init__(self):
        self.systeme = systeme_courant()
        self.admin = _est_admin()
        self.accueil = str(Path.home())

    def cmd(self, cle: str, argv: list[str], delai: float = 30) -> Resultat:
        t0 = time.monotonic()
        env = {**os.environ, "LC_ALL": "C", "LANG": "C"} if self.systeme != WINDOWS else None
        kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if self.systeme == WINDOWS else {}
        try:
            p = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=delai, env=env, **kw)
        except FileNotFoundError:
            return Resultat(None, absente=True, duree=time.monotonic() - t0)
        except subprocess.TimeoutExpired:
            return Resultat(None, delai=True, duree=time.monotonic() - t0)
        except OSError as e:
            return Resultat(None, err=str(e), duree=time.monotonic() - t0)
        dec = lambda b: (b or b"").decode("utf-8", errors="replace")  # noqa: E731
        return Resultat(p.returncode, dec(p.stdout), dec(p.stderr), time.monotonic() - t0)

    def lire(self, chemin: str) -> str | None:
        try:
            return Path(os.path.expanduser(chemin)).read_text(encoding="utf-8", errors="replace")[:500_000]
        except OSError:
            return None

    def lister(self, dossier: str) -> list[str] | None:
        try:
            return sorted(p.name for p in Path(os.path.expanduser(dossier)).iterdir())
        except OSError:
            return None

    def existe(self, chemin: str) -> bool:
        try:
            return Path(os.path.expanduser(chemin)).exists()
        except OSError:
            return False

    def date(self, chemin: str) -> float | None:
        try:
            return Path(os.path.expanduser(chemin)).stat().st_mtime
        except OSError:
            return None


class ExecuteurFixtures(Executeur):
    """Rejoue des sorties enregistrées. `donnees` : {"systeme", "admin", "commandes": {clé: sortie | {rc, out, err}},
    "fichiers": {chemin: texte}, "dossiers": {chemin: [noms]}, "dates": {chemin: horodatage}}. Une commande absente du
    jeu d'essai est traitée comme absente du système. `appels` garde la trace des clés demandées (tests)."""

    def __init__(self, donnees: dict, demo: bool = False):
        self.d = donnees
        self.systeme = donnees.get("systeme", LINUX)
        self.admin = bool(donnees.get("admin", False))
        self.demo = demo
        self.accueil = donnees.get("accueil", "~")
        self.appels: list[str] = []

    def cmd(self, cle: str, argv: list[str], delai: float = 30) -> Resultat:
        self.appels.append(cle)
        v = (self.d.get("commandes") or {}).get(cle)
        if v is None:
            return Resultat(None, absente=True)
        if isinstance(v, str):
            return Resultat(0, v)
        if v.get("delai"):
            return Resultat(None, delai=True)
        return Resultat(v.get("rc", 0), v.get("out", ""), v.get("err", ""))

    def lire(self, chemin: str) -> str | None:
        self.appels.append("fichier:" + chemin)
        return (self.d.get("fichiers") or {}).get(chemin)

    def lister(self, dossier: str) -> list[str] | None:
        self.appels.append("dossier:" + dossier)
        v = (self.d.get("dossiers") or {}).get(dossier)
        return sorted(v) if v is not None else None

    def existe(self, chemin: str) -> bool:
        return chemin in (self.d.get("fichiers") or {}) or chemin in (self.d.get("dossiers") or {}) or chemin in (self.d.get("existe") or [])

    def date(self, chemin: str) -> float | None:
        return (self.d.get("dates") or {}).get(chemin)


# ── Registre ──────────────────────────────────────────────────────────────────
@dataclass
class Categorie:
    id: str
    titre: str                # phrase source (française) traduite par l'interface
    description: str
    defaut: bool = True       # cochée par défaut dans l'écran d'analyse


@dataclass
class Collecteur:
    id: str
    categorie: str
    systemes: tuple[str, ...]
    lit: dict[str, list[str]]      # système → ce qui est lu (phrases montrées avant l'analyse)
    commandes: dict[str, list[str]]  # système → commandes lancées (transparence)
    fn: Callable[["Contexte"], dict]


@dataclass
class Verification:
    id: str
    categories: tuple[str, ...]
    fn: Callable[[dict, "Contexte"], list[dict]]


CATEGORIES: dict[str, Categorie] = {}
COLLECTEURS: dict[str, Collecteur] = {}
VERIFICATIONS: dict[str, Verification] = {}


def categorie(id: str, titre: str, description: str, defaut: bool = True) -> Categorie:
    CATEGORIES[id] = Categorie(id, titre, description, defaut)
    return CATEGORIES[id]


def collecteur(id: str, categorie: str, systemes=SYSTEMES, lit: dict | None = None, commandes: dict | None = None):
    def deco(fn):
        COLLECTEURS[id] = Collecteur(id, categorie, tuple(systemes), lit or {}, commandes or {}, fn)
        return fn
    return deco


def verification(id: str, *categories: str):
    def deco(fn):
        VERIFICATIONS[id] = Verification(id, tuple(categories), fn)
        return fn
    return deco


# ── Contexte d'une analyse ────────────────────────────────────────────────────
@dataclass
class Contexte:
    ex: Executeur
    options: dict = field(default_factory=dict)
    donnees: dict = field(default_factory=dict)   # catégorie → données normalisées (rempli au fil de l'analyse)

    @property
    def systeme(self) -> str:
        return self.ex.systeme


def indisponible(raison: str, **extra) -> dict:
    """Données d'une catégorie qui n'a pas pu être lue. Raisons : plateforme, absent, droits, delai, erreur."""
    return {"etat": "indisponible", "raison": raison, **extra}


def constat(code: str, niveau: str, categorie: str, vars: dict | None = None, preuves: list | None = None,
            commandes: list[str] | None = None, elements: list | None = None) -> dict:
    """Constat d'une vérification. `code` renvoie aux textes (titre, détail, action) de textes.py ; `preuves` cite les
    données lues (« catégorie : champ = valeur ») ; `commandes` : commandes à copier, jamais exécutées par Seydam."""
    assert niveau in NIVEAUX, niveau
    return {"code": code, "niveau": niveau, "categorie": categorie, "vars": vars or {}, "preuves": preuves or [],
            "commandes": commandes or [], "elements": elements or []}
