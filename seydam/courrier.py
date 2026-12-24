"""Messages écrits pendant que Seydam travaille.

- Un message envoyé pendant une réponse attend dans la conversation (`attente`) : il survit à un redémarrage.
- Entre deux étapes d'une tâche avec outils (Atelier, Studio…), il est transmis au modèle, qui en tient compte sans
  s'arrêter. S'il demande une préparation (fichier joint, « @compétence », « /plan », « !commande »), ou si la réponse
  n'a pas d'autre étape, il est traité juste après, comme un message ordinaire, dans la même tâche.
- Seule la personne qui a lancé la tâche peut lui écrire : la tâche agit avec ses droits, sur ses dossiers.
- Une réponse arrêtée ou en erreur n'envoie jamais la suite toute seule : le message reste affiché, à renvoyer ou retirer.
"""
from __future__ import annotations

import re
import time
import uuid

from . import store

MAX = 10               # messages en attente par conversation
TEXTE_MAX = 200_000    # caractères par message
_A_PART = re.compile(r"^\s*[/!]|(?:^|\s)@\w")  # commandes et compétences : préparées par un tour complet

CONSIGNE = ("Message de l'utilisateur, envoyé pendant que tu travailles :\n\n{texte}\n\n"
            "(Tiens-en compte dès maintenant et dis en une phrase ce que tu changes. S'il ne demande ni d'arrêter ni de "
            "changer de direction, continue ensuite la tâche en cours jusqu'au bout.)")


class Plein(Exception):
    """Trop de messages en attente, ou message vide ou trop long."""


def ajouter(cid: str, uid: str, texte: str, pieces: list | None = None) -> list[dict]:
    texte, pieces = str(texte or "").strip(), list(pieces or [])
    c = store.get(cid)
    if not texte and not pieces:
        raise Plein("Message vide.")
    if len(texte) > TEXTE_MAX:
        raise Plein("Message trop long.")
    if len(c.get("attente") or []) >= MAX:
        raise Plein(f"Trop de messages en attente ({MAX} au plus).")
    c.setdefault("attente", []).append({"id": uuid.uuid4().hex[:12], "uid": uid, "content": texte, "attachments": pieces, "ts": time.time()})
    store.save(c, annoncer=False)
    return c["attente"]


def liste(cid: str) -> list[dict]:
    return (store.get(cid) or {}).get("attente") or []


def retirer(cid: str, mid: str) -> dict | None:
    """Retire un message en attente et le renvoie (None : déjà lu, ou retiré ailleurs)."""
    c = store.get(cid)
    m = next((x for x in (c or {}).get("attente") or [] if x["id"] == mid), None)
    if m:
        oter(c, mid)
        store.save(c, annoncer=False)
    return m


def oter(c: dict, mid: str) -> None:
    reste = [x for x in c.get("attente") or [] if x["id"] != mid]
    if reste:
        c["attente"] = reste
    else:
        c.pop("attente", None)


def premier(cid: str, uid: str) -> dict | None:
    """Le plus ancien message en attente de la personne qui a lancé la tâche, hors messages mis de côté."""
    return next((m for m in liste(cid) if m.get("uid") == uid and not m.get("garde")), None)


def mettre_de_cote(c: dict) -> None:
    """Un nouvel envoi démarre : ce qui restait d'une réponse arrêtée attend toujours une décision (`garde`)."""
    for m in c.get("attente") or []:
        m["garde"] = True


def direct(m: dict) -> bool:
    """Transmissible tel quel entre deux étapes ? Sinon il attend la fin de la réponse."""
    return not m.get("attachments") and not _A_PART.search(m["content"])


def pour_modele(m: dict) -> dict:
    return {"role": "user", "content": CONSIGNE.format(texte=m["content"])}
