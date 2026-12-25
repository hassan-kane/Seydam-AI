"""Fonctions de Seydam qu'on peut activer ou désactiver (Réglages → Fonctions).

Désactivée pour l'instance (reglages.admin) : l'onglet disparaît pour tout le monde, le serveur refuse ses routes et rien ne
tourne en arrière-plan pour elle. Rien n'est effacé : tout revient tel quel quand on la réactive. Chaque compte peut aussi
masquer pour lui-même une fonction restée active (préférence d'affichage, sans effet sur les autres)."""
from __future__ import annotations

from . import config

ARRET = "Cette fonction est désactivée (Réglages → Fonctions)."
# fonction → chemins refusés quand elle est désactivée (l'Atelier est aussi vérifié à l'envoi d'un message)
CHEMINS: dict[str, tuple[str, ...]] = {
    "atelier": ("/api/atelier/",),
    "studio": ("/api/studio/", "/api/projets"),
    "design": ("/api/design/",),
    "images": ("/api/images",),
    "video": ("/api/video",),
    "labo": ("/api/labo",),
    "cours": ("/api/cours",),
    "assistant": ("/api/assistant",),
    "connecteurs": ("/api/connecteurs",),
    "progres": ("/api/progres",),
    "sentinelle": ("/api/sentinelle",),
    "voix": ("/api/voice/",),
    "taches": ("/api/schedule",),
    "terminal": ("/api/terminal/",),
    "navigateur": ("/api/navigateur/",),
    "android": ("/api/android",),
    "plugins": ("/api/plugins",),
    "editeur": ("/api/editeur",),
    "equipe": (),       # plusieurs agents en parallèle : vérifié à l'envoi (agent.py)
}

# lourde et réservée à un métier : désactivée tant qu'un administrateur ne l'a pas choisie
EN_OPTION = {"android", "editeur"}


def etat(st: dict | None = None) -> dict[str, bool]:
    f = (st or config.load()).get("fonctions") or {}
    return {k: f.get(k) is True if k in EN_OPTION else f.get(k) is not False for k in CHEMINS if k != "editeur" or _sources()}


def _sources() -> bool:
    """Le mode éditeur n'existe que là où Seydam tourne depuis ses sources : ailleurs, il n'est même pas proposé."""
    from . import editeur
    return editeur.possible()


def active(nom: str, st: dict | None = None) -> bool:
    return etat(st).get(nom, nom not in EN_OPTION)


def refusee(path: str) -> bool:
    """Ce chemin appartient-il à une fonction désactivée ? (la configuration n'est lue que pour les chemins concernés)"""
    nom = next((k for k, ch in CHEMINS.items() if path.startswith(ch)), None)
    if nom == "taches" and path.startswith("/api/schedule/feed"):       # porte aussi les avis de la veille des modèles
        return False
    return bool(nom) and not active(nom)


def modifier(changements: dict) -> dict[str, bool]:
    """Active ou désactive pour toute l'instance ; ce qui tournait pour une fonction désactivée est arrêté."""
    st = config.load()
    avant = etat(st)
    st["fonctions"] = {**avant, **{k: bool(v) for k, v in changements.items() if k in avant}}
    config.save(st)
    apres = etat(st)
    for nom in CHEMINS:
        if avant.get(nom) and not apres.get(nom):
            _arreter(nom)
    return apres


def _arreter(nom: str) -> None:
    try:
        if nom == "voix":
            from .kits import voice, voix_gpu
            voice.stop()
            voix_gpu.arreter()
        elif nom == "terminal":
            from . import terminal
            terminal.close_all()
        elif nom == "navigateur":
            from . import navigateur
            navigateur.fermer_tout()
        elif nom == "editeur":
            from . import editeur
            editeur.arreter()
        elif nom == "android":
            from . import android
            android.arreter()
        elif nom == "images":
            from . import images
            images.arreter()
        elif nom == "video":
            from . import video
            video.arreter_tout()
        elif nom == "studio":
            from . import studio
            studio.stop_all()
    except Exception:  # noqa: BLE001 - déjà arrêté : le réglage est enregistré, la fonction ne servira plus
        pass
