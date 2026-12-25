"""Ce que Seydam sait de lui-même, de l'endroit où il tourne et de la personne : constaté dans le code, jamais supposé.

Trois regards, montrés tels quels dans Réglages → Ce que Seydam sait :
- lui : chaque capacité est prête, à installer, désactivée ou refusée à ce compte (vérifié sur la machine) ; ses limites sont écrites ici ;
- autour : la machine, le réseau local, les autres appareils de la personne ;
- la personne et son entourage : uniquement la mémoire (kits/memory.py), visible et effaçable. Les proches ne sont retenus
  de l'initiative de Seydam qu'avec l'accord de la personne (préférence « entourage ») ; sur demande explicite, toujours.
Un résumé court est dans les consignes de chaque réponse ; le détail passe par l'outil about_seydam."""
from __future__ import annotations

import shutil
import time

from . import auth, auth_web, config, fonctions

PRET, INSTALLER, DESACTIVE, DROIT = "pret", "installer", "desactive", "droit"
SUJETS = ("moi", "proche", "lieu", "projet")
_cache: dict = {}


def _paquets() -> bool:
    from . import knowledge
    return bool(knowledge.enabled_packages())


def _images() -> bool:
    from . import images
    return images.installee()


def _video() -> bool:
    from . import video
    return video.installe()


def _film() -> bool:
    from . import images
    return images.installee(images.VIDEO)


def _labo() -> bool:
    from . import labo
    return bool(labo.langues_pretes())


def _nav() -> bool:
    from . import navigateur
    return navigateur.disponible()


def _android() -> bool:
    from . import android
    return android.installe()


def _virtuelles() -> bool:
    from . import virtuelles
    return virtuelles.pret("poste")


def _dehors() -> bool:
    from . import dehors, tunnel
    return bool(tunnel._charger().get("actif") or dehors._charger().get("jeton"))


def _voix() -> bool:
    return bool(config.load()["voice"].get("installed"))


# id, nom pour le modèle, où la trouver, fonction (fonctions.py), capacité (kits), permission, vérification
CAPACITES = [
    ("web", "chercher sur Internet", "bouton + → Capacités", None, "web", None, None),
    ("documents", "chercher dans les documents de la personne", "bouton + → Capacités ; dossiers dans Réglages → Documents", None, "docs", None, None),
    ("python", "exécuter du Python et analyser des données", "bouton + → Capacités", None, "code", None, None),
    ("memoire", "retenir des souvenirs", "bouton + → Capacités ; liste dans Réglages → Ce que Seydam sait", None, "memory", None, None),
    ("fichiers", "créer et modifier des documents Word, Excel, PowerPoint, PDF et Markdown", "dans la discussion", None, None, None, None),
    ("encyclopedie", "consulter une encyclopédie hors ligne", "Connaissances", None, None, None, _paquets),
    ("cours", "donner des cours suivis avec exercices corrigés et examen, et une épreuve orale pour les langues", "Discussion → Apprendre", "cours", None, None, None),
    ("paillasses", "faire des expériences sans écrire de code : chimie, physique, maths, statistiques, biologie, IA, informatique, et tenir un cahier de laboratoire", "Studio → Laboratoire → Expériences", "labo", None, None, None),
    ("virtuelles", "s'entraîner sur de petits ordinateurs Linux virtuels et isolés : terminal, réseau, test d'intrusion, enquête après une attaque, domaine compatible Active Directory", "Studio → Laboratoire → Expériences → Systèmes et réseaux", "labo", None, None, _virtuelles),
    ("labo", "exécuter d'autres langages et des calculs scientifiques", "Studio → Laboratoire → Code", "labo", None, None, _labo),
    ("voix", "dicter, écouter et converser à voix haute", "Réglages → Voix", "voix", None, None, _voix),
    ("assistant", "assistant vocal qui agit dans Seydam", "Ctrl+Maj+Espace, ou « Dis Seydam » si la personne l'a activé dans Réglages → Voix", "assistant", None, None, _voix),
    ("images", "créer et retoucher des images", "Studio → Image et vidéo", "images", None, None, _images),
    ("film", "créer de courtes vidéos", "Studio → Image et vidéo", "video", None, "studio.use", _film),
    ("video", "monter des vidéos", "Studio → Image et vidéo", "video", None, "studio.use", _video),
    ("atelier", "travailler dans un dossier de l'ordinateur : lire, écrire, lancer des commandes, avec accord", "Atelier", "atelier", None, "atelier.use", None),
    ("studio", "construire des applications", "Studio", "studio", None, "studio.use", None),
    ("design", "dessiner affiches, logos et maquettes, y compris plusieurs écrans reliés à essayer comme une application", "Studio → Design", "design", None, "studio.use", None),
    ("navigateur", "ouvrir et vérifier une page dans un navigateur", "Atelier et Studio", "navigateur", None, "atelier.use", _nav),
    ("android", "essayer une application Android dans un téléphone virtuel", "Studio → Téléphone, à activer dans Réglages → Fonctions", "android", None, "studio.use", _android),
    ("dehors", "servir sur le téléphone de la personne hors de chez elle, par un tunnel chiffré ou le VPN de sa box", "Réglages → Accès hors de chez moi", None, None, "reglages.admin", _dehors),
    ("connecteurs", "utiliser des services reliés par la personne", "Réglages → Outils connectés", "connecteurs", None, "outils.use", None),
    ("veille", "signaler les nouveaux modèles et l'actualité de l'IA, comparer deux modèles, tirer d'un article une compétence à essayer", "Veille ; nouveautés et avis dans la cloche", None, None, None, None),
    ("maj", "installer une nouvelle version de Seydam quand la personne le demande, et revenir à la précédente ; jamais modifier son propre code", "Veille → Mise à jour de Seydam", None, None, "reglages.admin", None),
    ("taches", "lancer des demandes à heure fixe", "Tâches programmées", "taches", None, None, None),
    ("sentinelle", "analyser la sécurité de l'ordinateur", "Sentinelle", "sentinelle", None, "sentinelle.use", None),
]
LIMITES = (
    "Tu n'agis que dans Seydam et par tes outils : pas d'achat, pas d'appel, pas de message envoyé sans l'accord de la personne.",
    "Tu ne vois que cette conversation, les documents joints ou ouverts, le dossier choisi et ta mémoire ; ni l'écran, ni la caméra, ni les autres conversations.",
    "Ton modèle a des connaissances arrêtées à la fin de son entraînement : un fait récent se vérifie par une recherche, sinon dis qu'il n'est pas vérifié.",
    "Tu ne travailles pas entre deux messages, sauf tâche programmée ou travail lancé par la personne.",
    "Tu te connais par des faits constatés dans le logiciel ; tu n'as ni vécu ni émotions, et tu le dis simplement si on te le demande.",
)


def capacites(st: dict | None = None, user: dict | None = None) -> list[dict]:
    st = st or config.load()
    user = user or auth_web.current()
    d, f, k = auth.load(), fonctions.etat(st), st.get("kits") or {}
    out = []
    for cid, nom, ou, fonction, kit, droit, verifier in CAPACITES:
        if fonction and not f.get(fonction, True) or kit and not k.get(kit):
            etat = DESACTIVE
        elif droit and not auth.can(user, droit, d):
            etat = DROIT
        else:
            try:
                etat = PRET if verifier is None or verifier() else INSTALLER
            except Exception:  # noqa: BLE001 - vérification impossible : ne pas promettre
                etat = INSTALLER
        out.append({"id": cid, "nom": nom, "ou": ou, "etat": etat})
    return out


def _garde(user: dict) -> list[dict]:
    """Même chose, gardée 30 s : appelé à chaque réponse."""
    st = config.load()
    cle = (str(config.P.home), user.get("id"), user.get("role"), str(st.get("fonctions")), str(st.get("kits")))   # un réglage changé compte tout de suite
    v = _cache.get(cle)
    if not v or time.time() - v[0] > 30:
        if len(_cache) > 200:
            _cache.clear()
        v = _cache[cle] = (time.time(), capacites(st, user))
    return v[1]


def oublier() -> None:
    _cache.clear()


def resume(distant: bool = False) -> str:
    """Court, et stable tant que rien n'est installé ni désactivé : le moteur local garde ses calculs."""
    par: dict = {}
    for c in _garde(auth_web.current()):
        ici = c["ou"].startswith(("bouton", "dans la"))
        par.setdefault(c["etat"] if c["etat"] != PRET or ici else "ailleurs", []).append(c["nom"] + ("" if ici else f" ({c['ou']})"))
    t = "\n\nÉtat réel de cette installation, constaté à l'instant.\nPrêt dans cette discussion, si tu en as l'outil : " + " ; ".join(par.get(PRET, [])) + "."
    if par.get("ailleurs"):
        t += "\nPrêt dans un autre espace de Seydam : " + " ; ".join(par["ailleurs"]) + ". Pour ces demandes, ne dis pas que c'est impossible : dis à la personne quel espace ouvrir."
    for e, dit in ((INSTALLER, "Pas encore installé"), (DESACTIVE, "Désactivé"), (DROIT, "Non autorisé pour ce compte")):
        if par.get(e):
            t += f"\n{dit} : " + " ; ".join(par[e]) + "."
    return (t + "\nNe promets rien d'autre (tu ne publies rien sur les réseaux sociaux, par exemple).\n"
            + ("" if distant else _machine()))


def _machine() -> str:
    a = autour()
    if not a["os"]:
        return ""
    gpu = next((g for g in a["gpus"] if g["memoire"]), None)   # la première est celle qui calcule
    return f"Ta machine : {a['os']}, {a['cpu']}, {_go(a['ram'])} de mémoire" + (f", carte graphique {gpu['nom']} ({_go(gpu['memoire'])})" if gpu else "") + ". "


def _go(n) -> str:
    return f"{n / 2**30:.0f} Go" if n else "inconnue"


def autour(st: dict | None = None) -> dict:
    st = st or config.load()
    hw = st.get("hardware") or {}
    try:
        libre = shutil.disk_usage(config.P.home if config.P.home.exists() else ".").free
    except OSError:
        libre = None
    return {"os": (hw.get("os") or {}).get("name"), "cpu": (hw.get("cpu") or {}).get("name"), "ram": (hw.get("ram") or {}).get("total"),
            "gpus": [{"nom": g["name"], "memoire": g.get("vram")} for g in hw.get("gpus") or []], "disque": libre, "reseau": auth.exposed(),
            "internet": bool((st.get("kits") or {}).get("web"))}


def entourage(user: dict | None = None) -> bool:
    """La personne accepte-t-elle que Seydam retienne de lui-même ce qui concerne ses proches ?"""
    return bool(auth.get_prefs((user or auth_web.current())["id"]).get("entourage"))


OUTIL = {"type": "function", "function": {"name": "about_seydam", "description":
    "Ce que tu sais de toi-même : capacités prêtes ou non et où les activer, limites, machine et réseau, ce que tu as retenu de la personne. "
    "À appeler avant de répondre à « que sais-tu faire ? », « peux-tu… ? », « sur quoi tournes-tu ? », « que sais-tu de moi ? ».",
    "parameters": {"type": "object", "properties": {}}}}
_ETATS = {PRET: "prêt", INSTALLER: "pas installé", DESACTIVE: "désactivé", DROIT: "non autorisé pour ce compte"}


def tout(owner: str | None, distant: bool = False) -> str:
    return ("[Capacités]\n" + dire("capabilities", owner, distant) + "\n\n[Machine et réseau]\n" + dire("surroundings", owner, distant) + "\n\n[La personne]\n" + dire("person", owner, distant)
            + "\n\nRéponds à la question posée avec ces faits précis (noms, quantités), sans tout réciter.")


def dire(sujet: str, owner: str | None, distant: bool = False) -> str:
    from .kits import memory
    if sujet == "person":
        moi = auth_web.current()
        s = memory.all_items(owner)[:60]
        nom = "" if distant or moi.get("implicit") else f"Compte : {moi.get('display') or moi.get('name')}.\n"
        return (nom + ("Souvenirs :\n" + "\n".join(f"- [{m.get('sujet') or 'moi'}] {m['text']}" for m in s) if s else "Aucun souvenir.")
                + "\nLa personne les voit et les efface dans Réglages → Ce que Seydam sait. Souvenirs sur ses proches, de ta propre initiative : "
                + ("acceptés." if entourage(moi) else "refusés, sauf si elle dit « retiens que… »."))
    if sujet == "surroundings":
        a = autour()
        t = "Accès à Internet pour tes recherches : " + ("oui" if a["internet"] else "non") + ".\n"
        if distant:   # le modèle tourne ailleurs : la description de la machine n'a pas à y partir
            return t + "Le détail de la machine et du réseau n'est pas transmis à un modèle externe ; la personne le voit dans Réglages → Ce que Seydam sait."
        return (t + f"Machine : {a['os'] or 'inconnue'} ; processeur {a['cpu'] or 'inconnu'} ; mémoire {_go(a['ram'])} ; carte graphique "
                + (", ".join(f"{g['nom']} ({_go(g['memoire'])})" for g in a["gpus"]) or "aucune") + f" ; {_go(a['disque'])} libres sur le disque.\n"
                + ("Seydam est ouvert aux autres appareils du réseau local." if a["reseau"] else "Seydam ne répond qu'à cette machine."))
    return "\n".join(f"- {c['nom']} : {_ETATS[c['etat']]} ({c['ou']})" for c in _garde(auth_web.current())) + "\nLimites :\n" + "\n".join("- " + l for l in LIMITES)
