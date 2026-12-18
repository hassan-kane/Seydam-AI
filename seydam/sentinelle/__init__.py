"""Sentinelle : diagnostic et analyse de la machine où tourne Seydam AI (réseau, pare-feu, antivirus, mises à jour,
chiffrement, démarrage, services, comptes administrateurs, partages).

Principes
- Lecture seule, toujours : aucune modification du système. Sentinelle propose, l'utilisateur agit (les commandes
  proposées sont affichées, à copier ; Seydam ne les exécute jamais).
- Rien n'est lu sans que l'utilisateur lance l'analyse, après avoir vu la liste de ce qui sera lu et choisi les catégories.
- Aucun service en ligne par défaut : pays et organisation d'une adresse viennent d'une base locale facultative ; la
  résolution inverse (DNS) est une option désactivée par défaut.
- Rapports stockés localement, supprimables, étiquetés « secret » (gouvernance) : l'analyse par l'IA reste sur le modèle local.
- Règles déterministes d'abord (base fiable, preuves citées) ; l'IA explique et priorise sans inventer.

Mode démonstration (tests, essais) : SEYDAM_SENTINELLE_DEMO=windows|macos|linux rejoue des sorties de commandes
synthétiques (demo.py) au lieu de lire la machine.

Modules : base (registre, exécuteurs), collecteurs_* (lectures), verifications (règles), ipinfo (adresses), textes
(phrases traduites par l'interface), rapport (analyse, note, comparaison, stockage, résumé pour le modèle), demo.
"""
from __future__ import annotations

import os

# enregistrement des catégories, collecteurs et vérifications (l'ordre d'import donne l'ordre d'affichage)
from . import collecteurs_reseau  # noqa: F401,I001
from . import collecteurs_protection, collecteurs_systeme, verifications  # noqa: F401,E402
from .base import CATEGORIES, COLLECTEURS, SYSTEMES, VERIFICATIONS, Executeur, ExecuteurFixtures, ExecuteurReel  # noqa: F401
from .rapport import ETIQUETTE, analyser, comparer, consigne, liste, lire, plan, resume_ia, supprimer  # noqa: F401

ENV_DEMO = "SEYDAM_SENTINELLE_DEMO"


def mode_demo() -> str | None:
    v = (os.environ.get(ENV_DEMO) or "").strip().lower()
    return v if v in SYSTEMES else None


def executeur() -> Executeur:
    """Exécuteur de l'analyse : jeu de démonstration si SEYDAM_SENTINELLE_DEMO est posé, sinon la vraie machine."""
    d = mode_demo()
    if d:
        from . import demo
        return ExecuteurFixtures(demo.jeu(d), demo=True)
    return ExecuteurReel()


def phrases() -> list[str]:
    """Phrases françaises envoyées à l'interface et traduites par elle (tests/i18n_tool.py)."""
    from . import textes
    out = textes.toutes()
    for c in CATEGORIES.values():
        out += [c.titre, c.description]
    for col in COLLECTEURS.values():
        out += [s for lst in col.lit.values() for s in lst]
    out += ["Pare-feu Windows Defender", "Pare-feu d'applications macOS"]
    out += [s for s, _ in verifications.PORTS_SENSIBLES.values()]   # noms de services (« Bureau à distance »)
    return list(dict.fromkeys(out))
