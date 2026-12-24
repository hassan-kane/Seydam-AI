"""Studio : de l'idée au logiciel fini, par étapes validées (voir docs/studio-spec.md).

Un projet du Studio est un dossier de travail (mêmes garde-fous que l'Atelier) avec un fichier `.seydam/projet.json`.
Règle centrale : AVANT la validation du plan, Seydam ne peut écrire que les documents du projet (SPEC.md, maquettes…),
jamais de code. Chaque étape validée et chaque tâche terminée crée un point de restauration Git (si Git est présent).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from . import fichiers
from .util import NO_WINDOW, posix_shell
from .workspace import WorkspaceError, validate_root

STEPS = [  # id, nom, rôle du modèle, but en une ligne
    ("idee", "Idée", "reasoning", "Comprendre et reformuler l'idée"),
    ("cadrage", "Cadrage", "reasoning", "Poser les questions qui manquent"),
    ("specs", "Spécifications", "reasoning", "Écrire le cahier des charges"),
    ("maquettes", "Maquettes", "code", "Dessiner les écrans"),
    ("technique", "Technique", "reasoning", "Choisir la technologie"),
    ("plan", "Plan", "reasoning", "Découper en petites tâches"),
    ("construction", "Construction", "code", "Réaliser les tâches une à une"),
    ("livraison", "Livraison", "code", "Vérifier et livrer"),
]
STEP_IDS = [s[0] for s in STEPS]
TYPES = {"web": "Site ou application web", "jeu": "Jeu vidéo", "mobile": "Application mobile", "bureau": "Logiciel de bureau",
         "cli": "Outil en ligne de commande / script", "api": "API ou serveur", "donnees": "Données / analyse", "autre": "Autre"}
LEVELS = {"debutant": "Débutant", "confirme": "Confirmé"}
DOCS = ["SPEC.md", "TECHNIQUE.md", "PLAN.md", "DECISIONS.md", "README.md"]

# Fichiers que Seydam a le droit d'écrire selon l'étape (avant la construction : documents seulement)
DOC_WRITE = {
    "idee": ["SPEC.md", "DECISIONS.md"], "cadrage": ["SPEC.md", "DECISIONS.md"], "specs": ["SPEC.md", "DECISIONS.md"],
    "maquettes": ["maquettes/", "DECISIONS.md"], "technique": ["TECHNIQUE.md", "DECISIONS.md"], "plan": ["PLAN.md", "DECISIONS.md"],
}

MASTERY = {  # maîtrise par les modèles locaux actuels
    "bonne": ["Python", "JavaScript", "TypeScript", "HTML/CSS", "SQL", "Shell"],
    "correcte": ["C#", "Java", "Go", "C", "PHP", "Lua"],
    "fragile": ["Rust", "C++", "Swift", "Kotlin", "GDScript", "shaders"],
}

TASK_RE = re.compile(r"^\s*[-*]\s*\[( |x|X)\]\s*(T\d+)\s*[·:.\-–—]?\s*(.*?)\s*$")


# ── Projet ────────────────────────────────────────────────────────────────────
def meta_path(root: Path) -> Path:
    return root / ".seydam" / "projet.json"


def load(root: str | Path) -> dict | None:
    p = meta_path(Path(root))
    try:
        return fichiers.lire_json(p)
    except (OSError, ValueError):
        return None


def save(root: Path, meta: dict) -> None:
    p = meta_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    meta["updated"] = time.time()
    fichiers.ecrire(p, json.dumps(meta, ensure_ascii=False, indent=2))


def dossier_projets() -> Path:
    """Où Seydam range les projets commencés sans choisir de dossier : visible, dans le dossier personnel."""
    return Path(os.environ.get("SEYDAM_PROJETS") or Path.home() / "Seydam")


def dossier_neuf(idee: str) -> tuple[Path, str]:
    """(dossier créé, nom du projet), d'après les premiers mots de la demande."""
    ligne = next((x.strip() for x in (idee or "").splitlines() if x.strip()), "") or "Projet"
    nom = next((x.strip() for x in re.split(r"[.!?;:]", ligne) if re.search(r"\w", x)), "Projet")[:60]
    if len(nom) == 60 and " " in nom:
        nom = nom.rsplit(" ", 1)[0]
    base = "-".join(re.findall(r"\w+", nom.lower())[:6])[:48].strip("-_") or "projet"
    if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", base):       # noms réservés par Windows
        base = "projet-" + base
    racine = dossier_projets()
    for i in range(1, 1000):
        d = racine / (base if i == 1 else f"{base}-{i}")
        try:
            d.mkdir(parents=True)
            return d, nom
        except FileExistsError:
            continue
        except OSError as e:
            raise WorkspaceError(f"Impossible de créer un dossier dans {racine} : choisis-en un.") from e
    raise WorkspaceError("Choisis un dossier pour le projet.")


def create(path: str, name: str, ptype: str, level: str, idea: str = "", mode: str = "projet") -> dict:
    root = validate_root(path)
    if load(root):
        raise WorkspaceError("Ce dossier contient déjà un projet du Studio : ouvre-le.")
    existing = [x for x in root.iterdir() if not x.name.startswith(".")]
    meta = {
        "id": uuid.uuid4().hex[:10], "name": (name or root.name).strip()[:80], "type": ptype if ptype in TYPES else "autre",
        "level": level if level in LEVELS else "debutant", "idea": idea.strip()[:4000], "step": "idee", "done": [], "review": [],
        "existing": bool(existing), "stack": {}, "created": time.time(),
        "mode": mode if mode in ("projet", "libre") else "projet",  # « Projet » : étapes guidées ; « Libre » : on itère en discutant
    }
    save(root, meta)
    gi = root / ".gitignore"
    if not gi.exists():
        gi.write_text("node_modules/\n__pycache__/\n.venv/\nvenv/\ndist/\nbuild/\n.seydam/captures/\n*.pyc\n", encoding="utf-8")
    return meta


def state(root: Path, meta: dict) -> dict:
    """Tout ce dont l'interface a besoin pour afficher le projet."""
    tasks = parse_tasks(root)
    return {
        "path": str(root), "meta": meta, "steps": [{"id": i, "name": n, "goal": g, "role": r} for i, n, r, g in STEPS],
        "types": TYPES, "levels": LEVELS, "docs": {d: (root / d).exists() for d in DOCS},
        "mockups": sorted(p.relative_to(root).as_posix() for p in (root / "maquettes").glob("*.html")) if (root / "maquettes").is_dir() else [],
        "tasks": tasks, "git": git_available(), "checkpoints": checkpoints(root)[:30],
        "preview": preview_url(meta, root), "running": RUNS.get(meta["id"], {}).get("running", False),
    }


def validate_step(root: Path, meta: dict, step: str) -> dict:
    if step != meta["step"]:
        raise WorkspaceError("On ne peut valider que l'étape en cours.")
    need = {"specs": "SPEC.md", "technique": "TECHNIQUE.md", "plan": "PLAN.md"}.get(step)
    if need and not (root / need).exists():
        raise WorkspaceError(f"{need} n'existe pas encore : termine d'abord cette étape avec Seydam.")
    if step == "plan" and not parse_tasks(root):
        raise WorkspaceError("PLAN.md ne contient aucune tâche au format « - [ ] T1 · … ».")
    if step == "construction":
        left = [t for t in parse_tasks(root) if not t["done"] and t["priority"] != "plus tard"]
        if left:
            raise WorkspaceError(f"Il reste {len(left)} tâche(s) à terminer avant la livraison.")
    if step not in meta["done"]:
        meta["done"].append(step)
    meta["review"] = [s for s in meta.get("review", []) if s != step]
    i = STEP_IDS.index(step)
    meta["step"] = STEP_IDS[min(i + 1, len(STEP_IDS) - 1)]
    save(root, meta)
    checkpoint(root, f"Étape validée : {dict((s[0], s[1]) for s in STEPS)[step]}")
    return meta


def go_back(root: Path, meta: dict, step: str) -> dict:
    """Revenir à une étape : celles d'après restent validées mais passent « à revoir »."""
    if step not in STEP_IDS:
        raise WorkspaceError("Étape inconnue.")
    i = STEP_IDS.index(step)
    meta["review"] = sorted(set(meta.get("review", [])) | {s for s in meta["done"] if STEP_IDS.index(s) > i}, key=STEP_IDS.index)
    meta["done"] = [s for s in meta["done"] if STEP_IDS.index(s) < i]
    meta["step"] = step
    save(root, meta)
    return meta


def update_meta(root: Path, meta: dict, fields: dict) -> dict:
    """Champs que Seydam (outil studio_projet) ou l'interface peuvent modifier."""
    if fields.get("name"):
        meta["name"] = str(fields["name"])[:80]
    if fields.get("type") in TYPES:
        meta["type"] = fields["type"]
    if fields.get("level") in LEVELS:
        meta["level"] = fields["level"]
    if fields.get("mode") in ("projet", "libre") and fields["mode"] != meta.get("mode", "projet"):
        meta["mode"] = fields["mode"]
        if fields["mode"] == "projet" and any(not x.name.startswith(".") for x in root.iterdir()):
            meta["existing"] = True  # le mode Projet repart de ses étapes en tenant compte de ce qui a été fait librement
    st = meta.setdefault("stack", {})
    for k in ("language", "framework", "run", "entry", "install", "test", "preferred"):
        if k in fields and fields[k] is not None:
            st[k] = str(fields[k])[:300]
    if fields.get("preview") in ("web", "run", "none"):
        st["preview"] = fields["preview"]
    save(root, meta)
    return meta


# ── Plan ──────────────────────────────────────────────────────────────────────
def parse_tasks(root: Path) -> list[dict]:
    p = root / "PLAN.md"
    if not p.exists():
        return []
    out, prio = [], "indispensable"
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        low = line.lower()
        if line.startswith("#"):
            prio = "plus tard" if "plus tard" in low else "souhaitable" if "souhaitable" in low else "indispensable"
        m = TASK_RE.match(line)
        if m:
            title, _, crit = m.group(3).partition("— Critère")
            if not crit:
                title, _, crit = m.group(3).partition("Critère :")
            out.append({"id": m.group(2), "title": title.strip(" —-:"), "criterion": crit.strip(" :"), "done": m.group(1).lower() == "x", "priority": prio})
    return out


# ── Garde-fou d'écriture et consignes ─────────────────────────────────────────
def write_guard(meta: dict):
    """Renvoie une fonction (chemin relatif, outil) -> message d'erreur ou None."""
    step = meta["step"]

    def guard(rel: str, tool: str) -> str | None:
        rel = re.sub(r"^(\./)+", "", rel.replace("\\", "/")).lstrip("/")
        if rel.startswith(".seydam/") or rel == ".seydam":
            return "Le dossier .seydam est géré par le Studio."
        if meta.get("mode") == "libre":  # mode Libre : pas d'étapes, donc pas de verrou par étape
            return None
        if step in ("construction", "livraison"):
            if tool != "run_command" and (rel == "maquettes" or rel.startswith("maquettes/")):
                return ("Les maquettes validées sont figées : le produit s'écrit à la racine du projet ou dans src/ "
                        "(repars du HTML/CSS des maquettes en le copiant). Pour changer une maquette, reviens à l'étape Maquettes.")
            return None
        if tool == "run_command":
            return None if step in ("technique", "plan") else f"Pas de commande à l'étape « {step} » : on construit seulement après validation du plan."
        if (step == "technique" and rel == "TECHNIQUE.md" and not meta.get("stack", {}).get("preferred")
                and meta.get("turns", {}).get("technique", 0) < 2):
            return ("Pas encore : présente d'abord 2 ou 3 options avec ta recommandation et attends la réponse de l'utilisateur. "
                    "TECHNIQUE.md s'écrit après son choix.")
        allowed = DOC_WRITE.get(step, [])
        if any(rel == a or (a.endswith("/") and rel.startswith(a)) for a in allowed):
            return None
        return (f"Écriture refusée à l'étape « {step} » : avant la construction, seuls ces fichiers sont modifiables : {', '.join(allowed)}. "
                "Le code ne s'écrit qu'après validation du cahier des charges et du plan.")
    return guard


def _read(root: Path, name: str, limit: int = 14000) -> str:
    p = root / name
    if not p.exists():
        return ""
    t = p.read_text(encoding="utf-8", errors="replace")
    return t if len(t) <= limit else t[:limit] + "\n[… tronqué]"


COMMON = (
    "\n\n## STUDIO SEYDAM — projet « {name} » ({type}), niveau {level}\n"
    "Tu accompagnes l'utilisateur de l'idée au logiciel fini, étape par étape. Étapes : {steps}. Étape en cours : **{step_name}**.\n"
    "Règles :\n"
    "- Reste dans l'étape en cours. Si l'utilisateur demande autre chose (ex. coder pendant les specs), explique où on en est et propose de valider l'étape.\n"
    "- Quand le livrable de l'étape est prêt, résume-le en quelques lignes et invite l'utilisateur à cliquer sur « Valider l'étape ».\n"
    "- Un changement de périmètre en cours de route se note d'abord dans SPEC.md (et DECISIONS.md), jamais directement dans le code.\n"
    "- Les modèles tournent en local : vise des réponses et des fichiers compacts, des modifications ciblées (edit_file), des tâches petites.\n"
    "- Projet inspiré d'un jeu ou d'un logiciel existant : reprends le genre et les mécaniques, jamais son nom, ses personnages, ses lieux, "
    "son logo, ses images ou ses sons ; invente un univers original.\n"
    "- Un fichier n'existe que si tu appelles l'outil write_file (ou edit_file). N'écris JAMAIS le contenu d'un fichier dans ta réponse "
    "en disant l'avoir créé : appelle l'outil, puis résume en une ligne ce que contient le fichier.\n"
    "{level_rule}"
)
LEVEL_RULE = {
    "debutant": "- Niveau débutant : explique simplement chaque choix, sans jargon, propose des options avec une recommandation.\n",
    "confirme": "- Niveau confirmé : va droit au but, vocabulaire technique bienvenu.\n",
}
PROMPTS = {
    "idee": (
        "### Étape Idée\nObjectif : comprendre l'idée. Reformule-la en 5 à 8 lignes (but, public, plateforme, fonctions clés envisagées) "
        "et demande à l'utilisateur de confirmer ou corriger. Si le type de projet n'est pas le bon, mets-le à jour avec l'outil studio_projet. "
        "N'écris aucun fichier à cette étape sauf si l'utilisateur le demande."),
    "cadrage": (
        "### Étape Cadrage\nObjectif : lever les inconnues. Pose UNE question à la fois, avec 2 à 4 réponses proposées (et ta recommandation). "
        "Couvre : public et usage, plateformes, fonctions indispensables, ce qui est hors périmètre, contraintes (hors ligne, langue, données, comptes), style visuel. "
        "Arrête-toi quand plus rien de bloquant ne manque (6 à 10 questions au plus) et résume les réponses."),
    "specs": (
        "### Étape Spécifications\nObjectif : écrire SPEC.md (cahier des charges). Structure :\n"
        "# <Nom> — cahier des charges\n## Résumé\n## Public et usages\n## Fonctions\n(chaque fonction : F1, F2… avec priorité indispensable / souhaitable / plus tard "
        "et des **critères d'acceptation** vérifiables)\n## Écrans ou interface\n## Données et règles\n## Hors périmètre\n## Contraintes\n## Taille estimée\n"
        "Dans « Taille estimée », donne le nombre de fonctions indispensables et d'écrans, puis compare avec la machine (voir profil ci-dessous) : "
        "si le projet dépasse ce que la machine fait bien, propose une première version réduite.\n"
        "Écris SPEC.md avec write_file, puis résume et demande les corrections éventuelles."),
    "maquettes": (
        "### Étape Maquettes\nObjectif : dessiner les écrans définis dans SPEC.md, en fichiers HTML autonomes dans maquettes/ "
        "(un fichier par écran : maquettes/01-accueil.html…, plus maquettes/index.html qui liste et relie les écrans), "
        "et une charte maquettes/charte.css (couleurs, typographies, espacements en variables CSS) incluse par chaque écran. "
        "Les liens entre écrans rendent le prototype cliquable. Contenu réaliste, pas de lorem ipsum. Pas de dépendance en ligne. "
        "Pour un jeu : écran titre, interface en jeu (HUD), écran de fin, et un schéma de niveau. Pour une app mobile : largeur 390 px. "
        "Si l'utilisateur joint un croquis ou une capture, reproduis-le fidèlement. Crée la charte et le premier écran tout de suite avec write_file, "
        "puis les écrans suivants un par un."),
    "technique": (
        "### Étape Technique\nObjectif : choisir la technologie et écrire TECHNIQUE.md (le produit vit à la racine ou dans src/, jamais dans maquettes/ qui reste le prototype ; langage, cadre, bibliothèques, structure des dossiers, "
        "commandes d'installation/lancement/test, justification, alternatives écartées). Puis enregistre le choix avec l'outil studio_projet "
        "(language, framework, run = commande de lancement, test, install, preview = web | run | none, entry = fichier d'entrée ; preview web = le projet s'ouvre "
        "dans un navigateur à partir de entry, ex. index.html).\n"
        "Tous les langages et frameworks sont permis. Déroulé en DEUX temps :\n"
        "1. Si l'utilisateur a déjà imposé une technologie, retiens-la (signale seulement les risques : outil absent, maîtrise fragile) et passe au point 2. "
        "Sinon, PROPOSE 2 ou 3 options adaptées au projet, en tableau (option, pourquoi elle convient, ce qu'il faut installer, maîtrise par les modèles "
        "locaux, risques), avec ta recommandation, puis DEMANDE : « J'accepte la recommandation » ou le nom d'une autre technologie. "
        "N'écris rien tant que l'utilisateur n'a pas répondu.\n"
        "2. Une fois le choix fait (le sien ou ta recommandation acceptée), écris TECHNIQUE.md et appelle studio_projet.\n"
        "Critères pour recommander : le type de projet, les outils INSTALLÉS (ci-dessous ; un outil absent n'est pas exclu, mais dis comment l'installer), "
        "la maîtrise par les modèles locaux (bonne : {good} ; correcte : {ok} ; fragile : {weak} ; autre : à vérifier par un petit prototype), "
        "et le niveau de l'utilisateur. À qualité égale, préfère sans compilation ni installation et avec aperçu direct "
        "(ex. jeu 3D web Three.js, jeu 2D Phaser ou Canvas, Python standard). "
        "Les bibliothèques doivent pouvoir être téléchargées une fois puis fonctionner hors ligne.\nOutils disponibles : {tools}."),
    "plan": (
        "### Étape Plan\nObjectif : écrire PLAN.md, découpage en petites tâches ordonnées. Format OBLIGATOIRE :\n"
        "# Plan — <Nom>\n## Indispensable\n- [ ] T1 · <titre court> — Critère : <comment vérifier>\n- [ ] T2 · …\n## Souhaitable\n- [ ] T9 · …\n## Plus tard\n- [ ] …\n"
        "Chaque tâche : 1 à 3 fichiers, 50 à 300 lignes au plus, vérifiable seule (lancement, test ou aperçu). Commence par le squelette qui se lance, "
        "puis une fonction à la fois. Indique aussi l'estimation de durée donnée ci-dessous."),
    "construction": (
        "### Étape Construction\nRéalise UNE tâche à la fois : la prochaine non cochée de PLAN.md (ou celle que l'utilisateur demande). Méthode :\n"
        "1. Annonce la tâche (identifiant et titre). 2. Lis les fichiers concernés. 3. Écris ou modifie le code (edit_file pour l'existant). "
        "4. Vérifie : pour un projet web, appelle verifier_apercu ; sinon lance la commande de test ou de lancement (run_command). Corrige au plus 2 fois. "
        "5. Coche la tâche dans PLAN.md (« - [x] ») avec edit_file. 6. Résume en 3 lignes et propose la tâche suivante.\n"
        "Respecte SPEC.md, TECHNIQUE.md et les maquettes validées (repars de leur HTML/CSS, mais le produit vit hors de maquettes/). "
        "Si une tâche révèle un manque dans les specs, arrête-toi et demande."),
    "livraison": (
        "### Étape Livraison\nObjectif : vérifier chaque critère d'acceptation de SPEC.md (lance ce qui peut l'être, liste ce qui doit être vérifié "
        "à la main), corriger les écarts, puis écrire README.md (présentation, installation, lancement, utilisation, limites connues) "
        "et, si c'est pertinent, préparer une version distribuable (script de lancement, paquet). Termine par un bilan : fait / à vérifier / idées pour la suite."),
}


def prompt(root: Path, meta: dict, machine: dict) -> str:
    if meta.get("mode") == "libre":
        from .modes import studio_prompt
        return studio_prompt(root, meta, machine)
    step = meta["step"]
    names = dict((s[0], s[1]) for s in STEPS)
    tools = ", ".join(f"{t['name']} (commande : {t['cmd']})" for t in machine.get("toolchains", []) if t["available"]) or "aucun détecté"
    s = COMMON.format(name=meta["name"], type=TYPES.get(meta["type"], meta["type"]), level=LEVELS[meta["level"]],
                      steps=" → ".join(names.values()), step_name=names[step], level_rule=LEVEL_RULE[meta["level"]])
    s += "\n" + PROMPTS[step].format(good=", ".join(MASTERY["bonne"]), ok=", ".join(MASTERY["correcte"]),
                                     weak=", ".join(MASTERY["fragile"]), tools=tools)
    if meta.get("stack", {}).get("preferred"):
        s += f"\nChoix de l'utilisateur pour la technologie : {meta['stack']['preferred']}."
    s += (f"\n\n## Machine de l'utilisateur\nPalier {machine.get('tierName')} — {machine.get('tierText')} "
          + "; ".join(f"{w['label']} : {w['time']}" for w in machine.get("works", []) if w["id"] in ("page", "game", "app")) + ".")
    if meta.get("idea"):
        s += f"\n\n## Idée de départ (mots de l'utilisateur)\n{meta['idea']}"
    if meta.get("existing") and step in ("idee", "cadrage", "specs"):
        s += "\n\nCe dossier contient déjà des fichiers : explore-le d'abord (list_files, read_file) et décris l'existant avant de proposer quoi que ce soit."
    # Documents validés : préfixe stable (le cache de prompt du moteur évite de les relire à chaque échange)
    for d in ("SPEC.md", "TECHNIQUE.md", "PLAN.md"):
        t = _read(root, d)
        if t:
            s += f"\n\n## {d} (actuel)\n{t}"
    if meta.get("stack"):
        s += "\n\n## Choix techniques enregistrés\n" + json.dumps(meta["stack"], ensure_ascii=False)
    if meta.get("review"):
        s += "\n\nÉtapes à revoir après un retour en arrière : " + ", ".join(names[x] for x in meta["review"]) + "."
    return s


TOOL_CHECK = {"type": "function", "function": {
    "name": "verifier_apercu",
    "description": "Vérifie l'aperçu web du projet : fichiers référencés absents, scripts chargés par aucune page, erreurs de syntaxe, "
                   "et erreurs JavaScript relevées au chargement ou dans la fenêtre d'aperçu de l'utilisateur. "
                   "À appeler après avoir modifié un projet web et avant de cocher une tâche.",
    "parameters": {"type": "object", "properties": {}}}}


def uncheck(root: Path, ids: list[str]) -> None:
    """Remet des tâches à « - [ ] » dans PLAN.md (vérification échouée)."""
    p = root / "PLAN.md"
    lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, l in enumerate(lines):
        m = TASK_RE.match(l.rstrip("\n"))
        if m and m[2] in ids:
            lines[i] = re.sub(r"\[[xX]\]", "[ ]", l, count=1)
    p.write_text("".join(lines), encoding="utf-8")


TOOL = {"type": "function", "function": {
    "name": "studio_projet",
    "description": "Met à jour la fiche du projet du Studio : nom, type (web, jeu, mobile, bureau, cli, api, donnees, autre) et choix techniques "
                   "(language, framework, run = commande de lancement, test, install, entry = fichier d'entrée, preview = web | run | none).",
    "parameters": {"type": "object", "properties": {k: {"type": "string"} for k in
                   ("name", "type", "language", "framework", "run", "test", "install", "entry", "preview")}}}}


# ── Points de restauration (Git) ──────────────────────────────────────────────
def git_available() -> bool:
    return bool(shutil.which("git"))


def _git(root: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=root, capture_output=True, timeout=timeout,
                          creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)


def _ensure_repo(root: Path) -> bool:
    if not git_available():
        return False
    if not (root / ".git").exists():
        if _git(root, "init", "-q").returncode != 0:
            return False
    # identité locale au dépôt du projet uniquement (la configuration Git globale n'est pas touchée)
    if not _git(root, "config", "user.email").stdout.strip():
        _git(root, "config", "user.name", "Seydam Studio")
        _git(root, "config", "user.email", "studio@seydam.local")
    return True


def checkpoint(root: Path, message: str) -> str | None:
    if not _ensure_repo(root):
        return None
    _git(root, "add", "-A")
    r = _git(root, "commit", "-q", "-m", message)
    if r.returncode != 0:
        return None
    return _git(root, "rev-parse", "--short", "HEAD").stdout.decode().strip()


def checkpoints(root: Path) -> list[dict]:
    if not git_available() or not (root / ".git").exists():
        return []
    r = _git(root, "log", "-50", "--format=%h%x1f%ct%x1f%s")
    out = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        h, t, s = (line.split("\x1f") + ["", ""])[:3]
        out.append({"id": h, "ts": int(t or 0), "message": s})
    return out


def restore(root: Path, cid: str) -> str:
    """Revient à un point : annule les points suivants par de nouveaux commits (rien n'est perdu, on peut revenir en avant)."""
    if not re.fullmatch(r"[0-9a-f]{4,40}", cid or ""):
        raise WorkspaceError("Point de restauration invalide.")
    if not _ensure_repo(root):
        raise WorkspaceError("Git n'est pas disponible.")
    checkpoint(root, "Sauvegarde avant retour en arrière")
    r = _git(root, "revert", "--no-edit", "--no-commit", f"{cid}..HEAD")
    if r.returncode != 0:
        _git(root, "revert", "--abort")
        raise WorkspaceError("Retour impossible : " + r.stderr.decode("utf-8", "replace")[-300:])
    msg = next((c["message"] for c in checkpoints(root) if c["id"].startswith(cid[:7])), cid)
    _git(root, "commit", "-q", "--allow-empty", "-m", f"Retour au point : {msg}")
    return f"Projet revenu au point « {msg} »."


# ── Aperçu web (port séparé = origine isolée de Seydam) ───────────────────────
PREVIEW = {"port": None, "roots": {}, "errors": {}, "lock": threading.Lock()}
RELOAD_JS = """<script>(function(){var v=null,b='/__seydam/v/'+location.pathname.split('/')[2];
function send(t,m){m=String(m).slice(0,2000);try{parent.postMessage({seydam:t,msg:m,url:location.pathname},'*')}catch(e){}
if(t==='error')try{fetch('/__seydam/e/'+location.pathname.split('/')[2],{method:'POST',body:m+' — '+location.pathname.split('/').slice(3).join('/')})}catch(e){}}
if(location.hash==='#seydam-check')addEventListener('load',function(){setTimeout(function(){var b=[].slice.call(document.querySelectorAll('button,[onclick],a[href="#"]')).filter(function(x){return x.offsetParent})[0];
if(b)b.click();setTimeout(function(){var c=document.querySelector('canvas');if(c){c.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}));c.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}))}
['KeyW','KeyZ','Space','KeyR'].forEach(function(k){document.dispatchEvent(new KeyboardEvent('keydown',{code:k,key:k.slice(-1).toLowerCase(),bubbles:true}))})},500)},500)});
window.addEventListener('error',function(e){send('error',(e.message||'Erreur')+(e.filename?' ('+e.filename.split('/').pop()+':'+e.lineno+')':''))});
window.addEventListener('unhandledrejection',function(e){send('error','Promesse rejetée : '+(e.reason&&e.reason.message||e.reason))});
var ce=console.error;console.error=function(){send('error',[].slice.call(arguments).join(' '));ce.apply(console,arguments)};
var cl=console.log;console.log=function(){send('log',[].slice.call(arguments).join(' '));cl.apply(console,arguments)};
setInterval(function(){fetch(b,{cache:'no-store'}).then(function(r){return r.text()}).then(function(t){if(v===null)v=t;else if(t!==v)location.reload()}).catch(function(){})},800);
send('load','ok');})();</script>"""


def _version(root: Path) -> str:
    latest, n = 0.0, 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", ".seydam", "__pycache__", ".venv", "venv")]
        for f in filenames:
            n += 1
            if n > 5000:
                return f"{latest}"
            try:
                latest = max(latest, os.stat(os.path.join(dirpath, f)).st_mtime)
            except OSError:
                pass
    return f"{latest}:{n}"


def _serve_preview() -> int:
    import http.server
    import mimetypes
    import socketserver
    import urllib.parse

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            parts = urllib.parse.unquote(urllib.parse.urlparse(self.path).path).split("/")
            if len(parts) >= 4 and parts[1] == "__seydam" and parts[2] == "v":
                root = PREVIEW["roots"].get(parts[3])
                return self._send(200, (_version(root) if root else "0").encode(), "text/plain")
            if len(parts) < 3 or parts[1] != "p" or parts[2] not in PREVIEW["roots"]:
                return self._send(404, b"Projet inconnu", "text/plain")
            root = PREVIEW["roots"][parts[2]]
            rel = "/".join(parts[3:]) or "index.html"
            f = (root / rel).resolve()
            if f != root and root not in f.parents:
                return self._send(403, b"Interdit", "text/plain")
            if f.is_dir():
                f = f / "index.html"
            if not f.exists() or ".git" in f.relative_to(root).parts or ".seydam" in f.relative_to(root).parts:
                if rel != "favicon.ico":
                    _record(parts[2], f"Fichier introuvable : {rel} (demandé par la page)")
                return self._send(404, f"Introuvable : {rel}".encode(), "text/plain; charset=utf-8")
            data = f.read_bytes()
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if f.suffix.lower() in (".html", ".htm"):
                txt = data.decode("utf-8", "replace")
                # en tête de page : le script doit écouter les erreurs AVANT que le code du projet s'exécute
                m = re.search(r"<head[^>]*>", txt, re.I) or re.search(r"<html[^>]*>", txt, re.I) or re.search(r"<!doctype[^>]*>", txt, re.I)
                i = m.end() if m else 0
                data = (txt[:i] + RELOAD_JS + txt[i:]).encode()
                ctype = "text/html; charset=utf-8"
            elif ctype.startswith("text/") or f.suffix.lower() in (".js", ".mjs", ".json", ".css", ".svg"):
                ctype = (mimetypes.guess_type(f.name)[0] or "text/plain") + "; charset=utf-8"
                if f.suffix.lower() in (".js", ".mjs"):
                    ctype = "text/javascript; charset=utf-8"
            self._send(200, data, ctype)

        def do_POST(self):  # erreurs remontées par le script injecté dans l'aperçu
            parts = urllib.parse.urlparse(self.path).path.split("/")
            n = min(int(self.headers.get("Content-Length") or 0), 4000)
            msg = self.rfile.read(n).decode("utf-8", "replace")
            if len(parts) >= 4 and parts[1] == "__seydam" and parts[2] == "e" and parts[3] in PREVIEW["roots"]:
                _record(parts[3], msg)
            self._send(204, b"", "text/plain")

        def _send(self, code, data, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True

        def server_bind(self):
            # sans HTTPServer.server_bind : il cherche le nom complet de la machine, ce qui peut bloquer 35 s sur un Mac
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address[:2]

    srv = S(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


def _record(pid: str, msg: str) -> None:
    with PREVIEW["lock"]:
        errs = PREVIEW["errors"].setdefault(pid, [])
        if msg not in errs:
            errs.append(msg)
        del errs[:-30]


def _headless_browser() -> str | None:
    """Navigateur sans fenêtre pour vérifier l'aperçu : PATH, puis emplacements d'installation standard (aucune exploration du disque)."""
    import shutil
    for n in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        if p := shutil.which(n):
            return p
    for p in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/snap/bin/chromium", "/usr/bin/microsoft-edge"):
        p = os.path.expandvars(p)
        if os.path.exists(p):
            return p
    return None


SKIP_DIRS = {".git", ".seydam", "node_modules", "maquettes", "test", "tests", "vendor", "lib", "dist", "build", "__pycache__"}


def lint_web(root: Path, entry: str) -> list[str]:
    """Contrôle statique d'un projet web : ressources locales référencées absentes, scripts du projet chargés par
    aucune page ni importés, erreurs de syntaxe JavaScript (node --check si Node est installé)."""
    probs, html_files = [], [root / entry] + [p for p in root.glob("*.html") if p.name != Path(entry).name]
    loaded, text_all = set(), ""
    for h in html_files:
        if not h.exists():
            probs.append(f"Page d'entrée introuvable : {h.relative_to(root)}")
            continue
        t = h.read_text(encoding="utf-8", errors="replace"); text_all += t
        for ref in re.findall(r"""<(?:script|link|img|audio|source)[^>]+(?:src|href)\s*=\s*["']([^"'#?]+)""", t, re.I):
            if re.match(r"^(https?:|data:|//|mailto:)", ref):
                continue
            f = (h.parent / ref).resolve()
            loaded.add(f)
            if not f.exists():
                probs.append(f"{h.name} référence un fichier absent : {ref}")
    js = [p for p in root.rglob("*.js") if not SKIP_DIRS & set(p.relative_to(root).parts[:-1]) and not p.name.endswith(".min.js")]
    imported = " ".join(p.read_text(encoding="utf-8", errors="replace") for p in js if p.resolve() in loaded or "import" in p.name)
    for p in js:
        rel = p.relative_to(root).as_posix()
        if p.resolve() not in loaded and p.name not in imported and rel not in text_all:
            probs.append(f"{rel} n'est chargé par aucune page (ajoute <script src=\"{rel}\"> dans {entry}, ou importe-le)")
    node = shutil.which("node")
    for p in js if node else []:
        r = subprocess.run([node, "--check", str(p)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, creationflags=NO_WINDOW)
        if r.returncode:
            probs.append(f"Erreur de syntaxe dans {p.relative_to(root).as_posix()} : " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
    return probs


def run_tests(meta: dict, root: Path) -> tuple[bool | None, str]:
    """Lance les tests du projet : la commande « test » de la fiche, sinon les fichiers test/*.test.js avec Node.
    Renvoie (réussite ou None s'il n'y a pas de tests, résumé pour le modèle)."""
    cmd = ((meta.get("stack") or {}).get("test") or "").strip()
    if cmd and cmd.lower() not in ("none", "aucun", "-"):
        from . import profile
        if re.match(r"^(python3?|py)\b", cmd):
            cmd = profile.python_cmd() + cmd[re.match(r"^(python3?|py)\b", cmd).end():]
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd] if sys.platform == "win32" else posix_shell(cmd),
                               cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            return False, f"Tests ({cmd}) : délai de 3 min dépassé."
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-12:])
        return r.returncode == 0, f"Tests ({cmd}) : " + ("réussis" if r.returncode == 0 else f"ÉCHEC (code {r.returncode})\n{tail}")
    node = shutil.which("node")
    files = sorted({*root.glob("test/*.test.js"), *root.glob("tests/*.test.js"), *root.glob("test/*.test.mjs")})
    if not node or not files:
        return None, ""
    fails = []
    for f in files:
        try:
            r = subprocess.run([node, str(f)], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=NO_WINDOW)
            if r.returncode:
                fails.append(f"{f.relative_to(root).as_posix()} : " + " | ".join((r.stdout + r.stderr).strip().splitlines()[-6:])[:600])
        except subprocess.TimeoutExpired:
            fails.append(f"{f.relative_to(root).as_posix()} : délai dépassé")
    if fails:
        return False, f"Tests Node : {len(fails)} fichier(s) en échec sur {len(files)}\n" + "\n".join(f"- {x}" for x in fails)
    return True, f"Tests Node : {len(files)} fichier(s), tous réussis"


def check_preview(meta: dict, root: Path) -> str:
    """Vérifie un projet web : contrôle statique, puis si possible chargement sans fenêtre (clic sur le premier bouton,
    quelques touches) ; ajoute les erreurs déjà relevées dans la fenêtre d'aperçu de l'utilisateur. Texte destiné au modèle."""
    url = preview_url(meta, root)
    if not url:
        return "Pas d'aperçu web pour ce projet : vérifie en le lançant avec run_command."
    entry = url.split(f"/p/{meta['id']}/", 1)[1]
    probs = lint_web(root, entry)
    with PREVIEW["lock"]:
        seen = list(PREVIEW["errors"].get(meta["id"], []))  # erreurs vues par l'utilisateur dans l'aperçu
        PREVIEW["errors"][meta["id"]] = []
    how = "contrôle statique"
    exe = _headless_browser()
    if exe and not probs:
        from .config import P
        prof = P.home / "cache" / "headless"
        prof.mkdir(parents=True, exist_ok=True)
        try:
            r = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--mute-audio",
                                f"--user-data-dir={prof}", "--virtual-time-budget=5000", "--dump-dom", url + "#seydam-check"],
                               capture_output=True, timeout=60, creationflags=NO_WINDOW)
            if r.stdout.strip():  # le navigateur a vraiment chargé la page
                how += ", chargement sans fenêtre avec clic et touches"
                time.sleep(0.3)
                with PREVIEW["lock"]:
                    probs += [e for e in PREVIEW["errors"].get(meta["id"], []) if e not in probs]
        except (OSError, subprocess.SubprocessError):
            pass
    probs += [f"(vu dans l'aperçu) {e}" for e in seen if e not in probs and "pointer lock" not in e.lower()]
    ok, tests = run_tests(meta, root)
    if ok is False:
        probs.append(tests)
    if not probs:
        return f"Aperçu vérifié ({how}) : aucun problème trouvé." + (f" {tests}." if tests else "")
    return f"Problèmes dans l'aperçu ({how}) — à corriger avant de cocher la tâche :\n" + "\n".join(f"- {e}" for e in probs[:15])


def preview_url(meta: dict, root: Path) -> str | None:
    st = meta.get("stack") or {}
    if st.get("preview") == "run":
        return None
    entry = st.get("entry") or ("index.html" if (root / "index.html").exists() else None)
    if meta["step"] in ("maquettes",) or (not entry and (root / "maquettes" / "index.html").exists() and meta["step"] in ("technique", "plan")):
        entry = "maquettes/index.html" if (root / "maquettes" / "index.html").exists() else None
    if not entry or not entry.lower().endswith((".html", ".htm")):
        return None
    with PREVIEW["lock"]:
        if not PREVIEW["port"]:
            PREVIEW["port"] = _serve_preview()
        PREVIEW["roots"][meta["id"]] = root
    return f"http://127.0.0.1:{PREVIEW['port']}/p/{meta['id']}/{entry.lstrip('/')}"


def mockup_url(meta: dict, root: Path, rel: str) -> str:
    with PREVIEW["lock"]:
        if not PREVIEW["port"]:
            PREVIEW["port"] = _serve_preview()
        PREVIEW["roots"][meta["id"]] = root
    return f"http://127.0.0.1:{PREVIEW['port']}/p/{meta['id']}/{rel.lstrip('/')}"


# ── Exécution du projet (bouton « Lancer ») ───────────────────────────────────
RUNS: dict[str, dict] = {}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
URL_LOCALE = re.compile(r"(https?)://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\]):(\d{2,5})(/[^\s'\"<>)]*)?")


def run(root: Path, meta: dict, command: str | None = None) -> dict:
    cmd = (command or (meta.get("stack") or {}).get("run") or "").strip()
    if not cmd:
        raise WorkspaceError("Aucune commande de lancement : elle est choisie à l'étape Technique.")
    stop(meta["id"])
    # « python … » alors que seul « py » fonctionne (raccourci du Store sous Windows) : on corrige la commande
    m = re.match(r"^(python3?|py)(?=\s|$)", cmd)
    if m:
        from .profile import python_cmd
        good = python_cmd()
        if good and good != m.group(1):
            cmd = good + cmd[m.end():]
    if sys.platform == "win32":
        argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd + "\nexit $LASTEXITCODE"]
    else:
        argv = posix_shell(cmd)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "FORCE_COLOR": "0"}
    proc = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env,
                            creationflags=NO_WINDOW if sys.platform == "win32" else 0)
    r = {"proc": proc, "lines": deque(maxlen=400), "seq": 0, "running": True, "command": cmd, "url": None, "code": None, "started": time.time()}
    RUNS[meta["id"]] = r

    def pump():
        for raw in iter(proc.stdout.readline, b""):
            ligne = ANSI.sub("", raw.decode("utf-8", "replace").rstrip("\r\n"))
            r["lines"].append(ligne)
            if not r["url"] and (m := URL_LOCALE.search(ligne)):     # serveur du projet : ouvert dans le navigateur intégré
                r["url"] = f"{m[1]}://localhost:{m[2]}{m[3] or '/'}"
            r["seq"] += 1
        r["code"] = proc.wait()
        r["running"] = False
        r["seq"] += 1
    threading.Thread(target=pump, daemon=True).start()
    return {"command": cmd}


def stop(pid: str) -> bool:
    r = RUNS.get(pid)
    if not r or not r["running"]:
        return False
    p = r["proc"]
    if sys.platform == "win32":  # arrête aussi les processus lancés par la commande (fenêtre de jeu, serveur…)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        p.terminate()
    return True


def stop_all() -> None:
    for k in list(RUNS):
        stop(k)


def run_output(pid: str) -> dict:
    r = RUNS.get(pid)
    if not r:
        return {"running": False, "lines": [], "seq": 0}
    return {"running": r["running"], "lines": list(r["lines"]), "seq": r["seq"], "code": r["code"], "command": r["command"], "url": r["url"] if r["running"] else None}


# ── Arborescence et fichiers (éditeur) ────────────────────────────────────────
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".seydam", "dist", "build", ".mypy_cache", ".pytest_cache"}


def tree(root: Path, limit: int = 2000) -> list[dict]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP)
        rel = Path(dirpath).relative_to(root).as_posix()
        for d in dirnames:
            out.append({"path": (f"{rel}/{d}" if rel != "." else d), "dir": True})
        for f in sorted(filenames):
            try:
                size = os.stat(os.path.join(dirpath, f)).st_size
            except OSError:
                size = 0
            out.append({"path": (f"{rel}/{f}" if rel != "." else f), "dir": False, "size": size})
            if len(out) >= limit:
                return out
    return out
