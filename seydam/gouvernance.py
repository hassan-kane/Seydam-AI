"""Gouvernance de la donnée : étiquettes de sensibilité, règles de sortie, masquage, journal des envois, rétention.

Étiquettes (de la moins à la plus sensible) : public, interne, confidentiel, secret. Elles se posent sur les conversations,
les collections de documents (Savoirs) et les projets / dossiers de travail ; chaque équipe a une étiquette par défaut
(la plus stricte l'emporte pour un compte de plusieurs équipes), sinon celle de l'instance (« interne »). L'étiquette
effective d'une réponse est la plus stricte de : la conversation, son projet, et les documents qu'elle cite.

Règles de sortie (déclaratives, une par étiquette) : jusqu'où les données peuvent aller.
- « local »   : ne quittent pas cette machine (moteur llama.cpp, ou serveur compatible lancé sur 127.0.0.1) ;
- « serveur » : aussi les serveurs de modèles de l'entreprise ;
- « externe » : aussi les API externes (si un administrateur les autorise par ailleurs).
Par défaut : public et interne → externe, confidentiel → serveur, secret → local. La règle est appliquée AVANT tout envoi
(providers.request, point de passage unique de la discussion, de l'Atelier, du Studio, de la recherche, des tâches
programmées, des titres, de l'évaluation des compétences, du Design et du relais /v1). Le serveur choisit en amont un
modèle permis quand il le peut (voir server._reponse) ; sinon l'envoi est refusé avec un message clair et traduit.

Masquage (facultatif, par étiquette : jamais, vers les API externes, ou vers tout modèle distant) : voir masquage.py.

Journal des envois (logs/envois.jsonl) : une ligne par envoi distant — qui, quand, quel serveur, quelle étiquette,
combien de jetons (estimés à l'envoi, réels une fois la réponse finie), masquage oui/non et nombre d'éléments par type —
jamais le contenu. Consultable et exportable avec audit.read.

Rétention : durée de conservation (en jours) par étiquette, éventuellement par équipe, pour les conversations, et pour le
journal des envois et celui de la consommation. Par défaut rien n'est réglé, donc rien n'est jamais purgé ; la purge
tourne une fois par jour (tâche système du planificateur) seulement si un administrateur a fixé une durée.

Configuration : <dossier Seydam>/gouvernance.json (voir DEFAULT).
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
import uuid
from pathlib import Path

from . import fichiers
from . import masquage
from .config import P
from .providers import ProviderError

LABELS = ("public", "interne", "confidentiel", "secret")
RANK = {k: i for i, k in enumerate(LABELS)}
DESTS = ("local", "serveur", "externe")
DEST_RANK = {k: i for i, k in enumerate(DESTS)}
MASK_MODES = ("non", "externe", "distant")
SOURCES = ("discussion", "atelier", "studio", "recherche", "tache", "relais", "titre", "design", "competence", "vocal", "mesure", "autre")
DEFAULT = {
    "version": 1,
    "defaut": "interne",
    "equipes": {},          # identifiant d'équipe → étiquette par défaut
    "regles": {"public": {"sortie": "externe", "masquage": "non"}, "interne": {"sortie": "externe", "masquage": "externe"},
               "confidentiel": {"sortie": "serveur", "masquage": "externe"}, "secret": {"sortie": "local", "masquage": "externe"}},
    "typesMasques": list(masquage.TYPES),
    "collections": {},      # identifiant de collection (Savoirs) → étiquette
    "espaces": {},          # dossier de projet / de travail (chemin normalisé) → étiquette
    "bibliotheque": None,   # étiquette des documents hors collection (dossiers suivis, bibliothèque) ; None : aucune
    "retention": {"conversations": {}, "equipes": {}, "envois": None, "consommation": None},
}
_LOCK = threading.RLock()


class Refus(ProviderError):
    """Envoi refusé par la politique (message montré à l'utilisateur, reconnu par errors.MESSAGES). C'est aussi une
    ProviderError : tous les chemins qui affichent déjà les erreurs de fournisseur l'affichent."""


# ── Configuration ─────────────────────────────────────────────────────────────
def _file() -> Path:
    return P.home / "gouvernance.json"


def charger() -> dict:
    cfg = copy.deepcopy(DEFAULT)
    try:
        data = fichiers.lire_json(_file())
    except (OSError, ValueError):
        return cfg
    if not isinstance(data, dict):
        return cfg
    for k, v in data.items():
        if k in ("regles", "retention") and isinstance(v, dict):
            for kk, vv in v.items():
                cfg[k][kk] = {**cfg[k].get(kk, {}), **vv} if isinstance(cfg[k].get(kk), dict) and isinstance(vv, dict) else vv
        else:
            cfg[k] = v
    return cfg


def enregistrer(cfg: dict) -> None:
    with _LOCK:
        P.home.mkdir(parents=True, exist_ok=True)
        fichiers.ecrire(_file(), json.dumps(cfg, ensure_ascii=False, indent=1))


def _label(x, allow_none: bool = False) -> str | None:
    if x in (None, "") and allow_none:
        return None
    if x not in LABELS:
        raise ValueError("Étiquette inconnue : public, interne, confidentiel ou secret.")
    return x


def _jours(x) -> int | None:
    if x in (None, "", 0, "0"):
        return None
    try:
        n = int(x)
    except (TypeError, ValueError):
        raise ValueError("Durée de conservation invalide (nombre de jours).") from None
    if n < 1 or n > 36500:
        raise ValueError("Durée de conservation invalide (nombre de jours).")
    return n


def modifier(changes: dict, by: str | None = None) -> dict:
    """Applique des changements validés (politique, étiquettes, masquage, rétention). Toute modification est auditée."""
    from . import auth
    with _LOCK:
        cfg = charger()
        if "defaut" in changes:
            cfg["defaut"] = _label(changes["defaut"])
        if "regles" in changes:
            for lab, r in (changes["regles"] or {}).items():
                _label(lab)
                cur = cfg["regles"].setdefault(lab, {})
                if "sortie" in r:
                    if r["sortie"] not in DESTS:
                        raise ValueError("Règle de sortie inconnue : local, serveur ou externe.")
                    cur["sortie"] = r["sortie"]
                if "masquage" in r:
                    if r["masquage"] not in MASK_MODES:
                        raise ValueError("Masquage inconnu : non, externe ou distant.")
                    cur["masquage"] = r["masquage"]
            # garde-fou : une étiquette plus sensible ne peut pas sortir plus loin qu'une moins sensible
            for a, b in zip(LABELS, LABELS[1:]):
                if DEST_RANK[cfg["regles"][b]["sortie"]] > DEST_RANK[cfg["regles"][a]["sortie"]]:
                    raise ValueError(f"Incohérent : « {b} » ne peut pas sortir plus loin que « {a} ».")
        if "typesMasques" in changes:
            t = [x for x in changes["typesMasques"] or [] if x in masquage.TYPES]
            cfg["typesMasques"] = t
        if "equipes" in changes:
            for tid, lab in (changes["equipes"] or {}).items():
                if _label(lab, allow_none=True):
                    cfg["equipes"][str(tid)] = lab
                else:
                    cfg["equipes"].pop(str(tid), None)
        if "bibliotheque" in changes:
            cfg["bibliotheque"] = _label(changes["bibliotheque"], allow_none=True)
        if "retention" in changes:
            r = changes["retention"] or {}
            if "conversations" in r:
                cfg["retention"]["conversations"] = {lab: _jours(v) for lab, v in (r["conversations"] or {}).items() if _label(lab) and _jours(v)}
            if "equipes" in r:
                cfg["retention"]["equipes"] = {str(t): {lab: _jours(v) for lab, v in (x or {}).items() if _label(lab) and _jours(v)}
                                               for t, x in (r["equipes"] or {}).items()}
                cfg["retention"]["equipes"] = {t: x for t, x in cfg["retention"]["equipes"].items() if x}
            for k in ("envois", "consommation"):
                if k in r:
                    cfg["retention"][k] = _jours(r[k])
        enregistrer(cfg)
    auth.audit("gouvernance_modifiee", by, None, champs=sorted(changes.keys()))
    return cfg


# ── Étiquettes ────────────────────────────────────────────────────────────────
def plus_stricte(*labs) -> str | None:
    labs = [x for x in labs if x in RANK]
    return max(labs, key=lambda x: RANK[x]) if labs else None


def _norm_path(p: str) -> str:
    try:
        return os.path.normcase(str(Path(p).resolve()))
    except (OSError, ValueError):
        return os.path.normcase(str(p))


def defaut_utilisateur(uid: str | None, cfg: dict | None = None, d: dict | None = None) -> str:
    """Étiquette par défaut d'un compte : la plus stricte de ses équipes (équipes parentes comprises), sinon celle de l'instance."""
    cfg = cfg or charger()
    if uid and cfg["equipes"]:
        from . import auth, iam
        d = d or auth.load()
        labs = [cfg["equipes"].get(t) for t in iam.user_teams(d, uid)]
        best = plus_stricte(*labs)
        if best:
            return best
    return cfg["defaut"]


def etiquette_espace(path: str | None, cfg: dict | None = None) -> str | None:
    """Étiquette d'un projet / dossier de travail (ou du dossier étiqueté qui le contient)."""
    if not path:
        return None
    cfg = cfg or charger()
    p = _norm_path(path)
    best = None
    for root, lab in (cfg.get("espaces") or {}).items():
        if p == root or p.startswith(root.rstrip("\\/") + os.sep):
            best = plus_stricte(best, lab)
    return best


def etiquette_fichier(file: str | None, cfg: dict | None = None) -> str | None:
    """Étiquette d'un document de la bibliothèque : celle de sa collection, sinon celle de la bibliothèque (si réglée)."""
    if not file:
        return None
    cfg = cfg or charger()
    best = None
    if cfg.get("collections"):
        try:
            from . import knowledge
            cols = knowledge.load()["collections"]
            for cid, lab in cfg["collections"].items():
                c = cols.get(cid)
                if c and knowledge._in(file, c):
                    best = plus_stricte(best, lab)
        except Exception:  # noqa: BLE001 - bibliothèque illisible : pas d'élévation, la règle de la conversation s'applique
            pass
    return best or cfg.get("bibliotheque")


def etiquette_conversation(c: dict | None, cfg: dict | None = None, d: dict | None = None) -> str:
    """Étiquette effective d'une conversation : la sienne (sinon le défaut de son propriétaire), élevée par son projet."""
    cfg = cfg or charger()
    c = c or {}
    lab = c.get("label") if c.get("label") in RANK else defaut_utilisateur(c.get("owner"), cfg, d)
    w = c.get("workspace") or {}
    for p in [w.get("path"), *(w.get("autres") or [])]:      # plusieurs dossiers ouverts : le plus sensible décide
        lab = plus_stricte(lab, etiquette_espace(p, cfg))
    return lab or cfg["defaut"]


def peut_poser(uid_or_user, label: str, conv: dict | None = None, cfg: dict | None = None) -> bool:
    """Baisser une étiquette sous le défaut de son équipe (ou de l'instance) demande gouvernance.admin."""
    from . import auth
    u = uid_or_user if isinstance(uid_or_user, dict) else auth.get_user(uid_or_user) if uid_or_user else None
    if label not in RANK:
        return False
    if u and auth.can(u, "gouvernance.admin"):
        return True
    floor = defaut_utilisateur((conv or {}).get("owner") or (u or {}).get("id"), cfg)
    return RANK[label] >= RANK[floor]


# ── Destinations et règles ────────────────────────────────────────────────────
def destination(srv: dict | None) -> str:
    """Où va un envoi : « local » (cette machine), « serveur » (entreprise) ou « externe » (API externe)."""
    if not srv:
        return "local"
    from .providers import on_this_machine
    if srv.get("kind") == "external":
        return "externe"
    return "local" if on_this_machine(srv) else "serveur"


def destination_modele(state: dict, mid: str | None) -> str:
    from . import providers
    if not providers.is_remote(mid):
        return "local"
    return destination(providers.server(state, providers.split(mid)[0]))


def regle(label: str, cfg: dict | None = None) -> dict:
    cfg = cfg or charger()
    return cfg["regles"].get(label) or DEFAULT["regles"]["secret"]


def permis(label: str, dest: str, cfg: dict | None = None) -> bool:
    return DEST_RANK[dest] <= DEST_RANK[regle(label, cfg)["sortie"]]


def modele_permis(state: dict, label: str, mid: str | None, cfg: dict | None = None) -> bool:
    return permis(label, destination_modele(state, mid), cfg)


def a_masquer(label: str, dest: str, cfg: dict | None = None) -> bool:
    mode = regle(label, cfg).get("masquage", "non")
    return dest != "local" and (mode == "distant" or (mode == "externe" and dest == "externe"))


def message_refus(label: str, dest: str, nom: str) -> str:
    """Message clair (gabarits dans errors.MESSAGES, traduits par l'interface)."""
    if dest == "externe" and DEST_RANK[regle(label)["sortie"]] >= DEST_RANK["serveur"]:
        return f"Règle de gouvernance : les données « {label} » ne sortent jamais vers une API externe ({nom}). Choisis un modèle local ou un serveur de l'entreprise."
    return f"Règle de gouvernance : les données « {label} » ne quittent pas cette machine ({nom}). Choisis un modèle local."


def alternative(state: dict, label: str, refuse: str | None, permis_ids: set | None = None, charge: str | None = None,
                cfg: dict | None = None) -> str | None:
    """Modèle permis par la règle pour remplacer `refuse` : le modèle local chargé (immédiat), les serveurs permis au
    choix automatique, le modèle local par défaut, les autres modèles locaux. None si aucun."""
    from . import providers
    order = providers.fallback_order(state, refuse or "", charge)
    for mid in order:
        if (permis_ids is None or mid in permis_ids) and modele_permis(state, label, mid, cfg):
            return mid
    return None


# ── Contexte d'un envoi ───────────────────────────────────────────────────────
def attacher(rt: dict | None, label: str | None = None, uid: str | None = None, source: str = "discussion",
             conv: str | None = None) -> dict | None:
    """Joint au contexte d'exécution (server.Runtime.ctx) ce que providers.request doit savoir : qui, quelle étiquette,
    quelle origine. Le masquage y garde sa table (en mémoire) pour la ré-injection."""
    if rt is None:
        return None
    g = rt.setdefault("gouv", {})
    g.update({"uid": uid, "label": label if label in RANK else (g.get("label") or defaut_utilisateur(uid)),
              "source": source if source in SOURCES else "autre", "conv": conv})
    return rt


def contexte(target) -> dict:
    """Contexte de gouvernance d'un envoi ; à défaut : l'utilisateur de la requête en cours et son étiquette par défaut."""
    g = target.setdefault("gouv", {}) if isinstance(target, dict) else {}
    if not g.get("label"):
        uid = g.get("uid")
        if uid is None:
            try:
                from .auth_web import CURRENT
                u = CURRENT.get()
                uid = u.get("id") if u and not u.get("implicit") else None
            except Exception:  # noqa: BLE001
                uid = None
        g.update(uid=uid, label=defaut_utilisateur(uid))
        g.setdefault("source", "autre")
    return g


def elever(target, *labs) -> None:
    """Élève l'étiquette d'un envoi (documents cités, projet)."""
    if isinstance(target, dict):
        g = contexte(target)
        g["label"] = plus_stricte(g.get("label"), *labs) or g.get("label")


def elever_sources(target, sources: list[dict] | None) -> None:
    """Les documents cités élèvent l'étiquette de la réponse (une collection « confidentiel » reste confidentielle)."""
    if not sources or not isinstance(target, dict):
        return
    cfg = charger()
    if not cfg.get("collections") and not cfg.get("bibliotheque"):
        return
    elever(target, *[etiquette_fichier(s.get("file"), cfg) for s in sources if s.get("kind") == "doc" and s.get("file")])


def pour(target, source: str):
    """Même contexte (compte, étiquette, table de masquage partagée) pour une requête annexe d'une autre origine
    (titre, recherche, évaluation…). Un numéro de port (moteur local) est rendu tel quel."""
    if not isinstance(target, dict):
        return target
    g = contexte(target)
    return {**target, "gouv": {**g, "source": source if source in SOURCES else "autre"}}


def table(target) -> masquage.Table | None:
    return (target.get("gouv") or {}).get("table") if isinstance(target, dict) else None


def reinjecter(texte: str, target, json_echappe: bool = False) -> str:
    return masquage.reinjecter(texte, table(target), json_echappe)


def estimer_jetons(body: dict) -> int:
    """Estimation (≈ 4 caractères par jeton) du contenu envoyé, sans rien en garder."""
    n = 0
    for m in body.get("messages") or []:
        c = (m or {}).get("content")
        if isinstance(c, str):
            n += len(c)
        elif isinstance(c, list):
            n += sum(len(p.get("text") or "") if isinstance(p, dict) else 0 for p in c)
            n += sum(1000 for p in c if isinstance(p, dict) and p.get("type") == "image_url")
        for tc in (m or {}).get("tool_calls") or []:
            n += len(((tc or {}).get("function") or {}).get("arguments") or "")
    for k in ("prompt", "input"):
        if isinstance(body.get(k), str):
            n += len(body[k])
    n += len(json.dumps(body.get("tools") or [])) // 2
    return max(1, n // 4)


def sortie(state: dict, srv: dict, target, body: dict) -> dict:
    """Contrôle et préparation d'un envoi vers un modèle distant, juste avant qu'il parte (appelé par providers.request).
    Refus → Refus (ProviderError) avec un message clair ; sinon corps éventuellement masqué, et envoi journalisé."""
    cfg = charger()
    g = contexte(target)
    label = g.get("label") if g.get("label") in RANK else cfg["defaut"]
    dest = destination(srv)
    if not permis(label, dest, cfg):
        from . import auth
        auth.audit("envoi_refuse", g.get("uid"), None, serveur=srv.get("id"), etiquette=label, destination=dest, source=g.get("source"))
        raise Refus(message_refus(label, dest, srv.get("name") or srv.get("id")))
    if dest == "local":   # serveur compatible lancé sur cette machine : rien ne la quitte
        return body
    masque, counts = False, {}
    if a_masquer(label, dest, cfg):
        t = g.get("table")
        if not isinstance(t, masquage.Table):
            t = g["table"] = masquage.Table()
        body, c = masquage.masquer_corps(body, t, tuple(cfg.get("typesMasques") or masquage.TYPES))
        masque, counts = True, dict(c)
    g["envoi"] = journaliser({"uid": g.get("uid"), "source": g.get("source") or "autre", "conv": g.get("conv"), "serveur": srv.get("id"),
                              "serveurNom": srv.get("name"), "sorte": dest, "modele": body.get("model"), "etiquette": label,
                              "masque": masque, "masques": counts, "jetonsEntree": estimer_jetons(body), "estime": True})
    return body


# ── Journal des envois ────────────────────────────────────────────────────────
def _journal() -> Path:
    return P.logs / "envois.jsonl"


_JLOCK = threading.Lock()


def _ecrire(rec: dict) -> None:
    try:
        P.logs.mkdir(parents=True, exist_ok=True)
        with _JLOCK, open(_journal(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def journaliser(rec: dict) -> str:
    """Une ligne par envoi distant ; jamais de contenu (aucun champ n'en reçoit)."""
    eid = uuid.uuid4().hex[:12]
    keep = ("uid", "source", "conv", "serveur", "serveurNom", "sorte", "modele", "etiquette", "masque", "masques", "jetonsEntree", "estime")
    _ecrire({"id": eid, "t": round(time.time(), 3), **{k: rec.get(k) for k in keep}})
    return eid


def completer(target, usage: dict | None) -> None:
    """Jetons réels (renvoyés par le serveur distant) d'un envoi déjà journalisé."""
    g = (target or {}).get("gouv") if isinstance(target, dict) else None
    eid = (g or {}).get("envoi")
    if not eid or not usage:
        return
    ti, to = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if ti is None and to is None:
        return
    _ecrire({"id": eid, "fin": True, "jetonsEntree": ti, "jetonsSortie": to})
    g["envoi"] = None


def lire_journal(since: float | None = None, until: float | None = None, uid: str = "", serveur: str = "", etiquette: str = "",
                 limit: int = 5000) -> list[dict]:
    """Envois fusionnés avec leurs jetons réels, du plus récent au plus ancien."""
    try:
        lines = _journal().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    recs: dict[str, dict] = {}
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("fin"):
            x = recs.get(r.get("id"))
            if x:
                if r.get("jetonsEntree") is not None:
                    x["jetonsEntree"], x["estime"] = r["jetonsEntree"], False
                if r.get("jetonsSortie") is not None:
                    x["jetonsSortie"] = r["jetonsSortie"]
            continue
        recs[r.get("id")] = r
    out = []
    names = _noms()
    # à horodatage égal (même milliseconde), le dernier écrit passe devant : tri stable sur l'ordre inverse d'écriture
    for r in sorted(reversed(list(recs.values())), key=lambda x: -x.get("t", 0)):
        if since and r.get("t", 0) < since or until and r.get("t", 0) > until:
            continue
        if uid and r.get("uid") != uid or serveur and r.get("serveur") != serveur or etiquette and r.get("etiquette") != etiquette:
            continue
        out.append({**r, "nom": names.get(r.get("uid")) or ("" if r.get("uid") else "Cet ordinateur")})
        if len(out) >= limit:
            break
    return out


def _noms() -> dict:
    try:
        from . import auth
        return {u["id"]: u.get("name") for u in auth.users()}
    except Exception:  # noqa: BLE001
        return {}


EXPORT_COLS = ("t", "nom", "uid", "source", "serveur", "serveurNom", "sorte", "modele", "etiquette", "masque", "masques", "jetonsEntree", "jetonsSortie", "estime", "conv")


def exporter_csv(rows: list[dict]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(("date",) + EXPORT_COLS[1:])
    for r in rows:
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r.get("t", 0)))] +
                   [json.dumps(r.get(k), ensure_ascii=False) if isinstance(r.get(k), dict) else r.get(k, "") for k in EXPORT_COLS[1:]])
    return buf.getvalue()


# ── Rétention ─────────────────────────────────────────────────────────────────
def duree_conversation(c: dict, cfg: dict, d: dict | None = None) -> int | None:
    """Jours de conservation d'une conversation : réglage de l'une de ses équipes pour son étiquette (le plus court),
    sinon celui de l'étiquette. None : conservée indéfiniment."""
    r = cfg["retention"]
    lab = etiquette_conversation(c, cfg, d)
    days = []
    if r.get("equipes") and c.get("owner"):
        from . import auth, iam
        d = d or auth.load()
        days = [r["equipes"][t][lab] for t in iam.user_teams(d, c["owner"]) if (r["equipes"].get(t) or {}).get(lab)]
    if days:
        return min(days)
    return (r.get("conversations") or {}).get(lab)


def retention_active(cfg: dict | None = None) -> bool:
    r = (cfg or charger())["retention"]
    return bool(r.get("conversations") or r.get("equipes") or r.get("envois") or r.get("consommation"))


def _purger_jsonl(path: Path, days: int | None, now: float, simuler: bool = False) -> int:
    if not days or not path.exists():
        return 0
    limite = now - days * 86400
    with _JLOCK:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0
        keep, gone, ids = [], 0, set()
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("fin"):
                if r.get("id") in ids:
                    continue
                keep.append(line); continue
            if r.get("t", now) < limite:
                gone += 1; ids.add(r.get("id")); continue
            keep.append(line)
        if gone and not simuler:
            tmp = path.with_suffix(".tmp")
            tmp.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
            os.replace(tmp, path)
    return gone


def purger(now: float | None = None, busy=None, simuler: bool = False) -> dict:
    """Applique la rétention. Sans réglage explicite d'un administrateur : ne fait rien. `busy(cid)` : conversation dont une
    réponse est en cours (jamais supprimée). simuler=True : compte seulement ce qui serait supprimé (aperçu)."""
    now = time.time() if now is None else now
    cfg = charger()
    res = {"actif": retention_active(cfg), "simulation": simuler, "conversations": 0, "envois": 0, "consommation": 0}
    if not res["actif"]:
        return res
    r = cfg["retention"]
    if (r.get("conversations") or r.get("equipes")) and P.conversations.exists():
        from . import auth, store
        d = auth.load()
        for f in list(P.conversations.glob("*.json")):
            try:
                c = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            days = duree_conversation(c, cfg, d)
            if not days or c.get("updated", now) >= now - days * 86400 or (busy and busy(c.get("id"))):
                continue
            try:
                if not simuler:
                    store.delete(c["id"])
                res["conversations"] += 1
            except (OSError, ValueError, KeyError):
                pass
    res["envois"] = _purger_jsonl(_journal(), r.get("envois"), now, simuler)
    from . import pilotage
    res["consommation"] = _purger_jsonl(pilotage.journal(), r.get("consommation"), now, simuler)
    if simuler:
        return res
    if res["conversations"] or res["envois"] or res["consommation"]:
        from . import auth
        auth.audit("retention_purge", None, None, conversations=res["conversations"], envois=res["envois"], consommation=res["consommation"])
    _ETAT.update(derniere=now, resultat=res)
    return res


_ETAT: dict = {"derniere": 0.0, "resultat": None}


def purge_due(now: float) -> bool:
    """Tâche système : une fois par jour, et seulement si une durée est réglée."""
    return retention_active() and now - (_ETAT.get("derniere") or 0) >= 86400


# ── Vue pour l'interface ──────────────────────────────────────────────────────
def public(cfg: dict | None = None) -> dict:
    cfg = cfg or charger()
    return {**cfg, "labels": list(LABELS), "destinations": list(DESTS), "masquageModes": list(MASK_MODES), "types": list(masquage.TYPES),
            "derniereRetention": _ETAT.get("derniere") or None, "retentionActive": retention_active(cfg)}
