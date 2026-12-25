"""Gestion des identités et des accès (IAM) de Seydam AI : organisation, équipes, rôles, permissions fines.

Tout est stocké dans ~/.seydam-ai/auth.json, à côté des comptes (voir auth.py) :

    "version": 2,
    "org":   {"id", "name", "created"}                       une organisation par instance (structure prête pour plusieurs)
    "teams": {id: {"id", "name", "parent", "members", "roles", "perms", "models", "allowedModels", "externalId", "source"}}
    "roles": {id: {"id", "name", "description", "perms", "allowedModels"}}   rôles personnalisés (les rôles intégrés sont ici, en code)
    users[id]: "role" (identifiant d'un rôle), "perms" (permissions en plus), "models" (choix de modèle personnel)

Permissions effectives d'un compte = celles de son rôle + celles données directement au compte + celles de ses équipes
(et des équipes parentes : être membre d'une sous-équipe, c'est être membre de l'équipe qui la contient), avec les
rôles attribués à ces équipes. Une seule fonction décide : `can(utilisateur, permission)`. Les routes et l'interface
s'en servent (l'interface reçoit la liste des permissions et masque ce qui n'est pas permis ; le serveur refuse quand même).

Migration (version 1 → 2), transparente et sans perte : admin → administrateur, membre → membre, invite → lecteur ;
le premier administrateur (le plus ancien compte administrateur actif) devient propriétaire. Une copie de l'ancien
fichier est gardée (auth.json.avant-iam.bak).
"""
from __future__ import annotations

import re
import time
import uuid

# ── Permissions ───────────────────────────────────────────────────────────────
# (identifiant, libellé). Le libellé est la phrase source de l'interface (traduite par tr()).
PERMISSIONS: list[tuple[str, str]] = [
    ("chat.use", "Discussions avec les modèles"),
    ("atelier.use", "Atelier et terminal sur la machine hôte"),
    ("studio.use", "Studio : projets sur la machine hôte"),
    ("savoirs.read", "Savoirs : consulter les collections et compétences"),
    ("savoirs.write", "Savoirs : ajouter des documents, collections et compétences"),
    ("savoirs.admin", "Savoirs : dossiers indexés, paquets, administration"),
    ("outils.use", "Outils connectés : utiliser"),
    ("outils.admin", "Outils connectés : ajouter et configurer"),
    ("modeles.choose", "Choisir son propre modèle"),
    ("modeles.admin", "Modèles : installer, optimiser, modèle par défaut de l'instance"),
    ("fournisseurs.admin", "Serveurs de modèles distants et API externes : configurer"),
    ("api_externes.use", "Utiliser les modèles des API externes"),
    ("reglages.admin", "Réglages de l'instance (capacités, voix, réseau)"),
    ("iam.admin", "Utilisateurs, équipes, rôles, connexion unique et provisionnement"),
    ("audit.read", "Journal d'audit : consulter et exporter"),
    ("gouvernance.admin", "Gouvernance de la donnée : étiquettes, règles de sortie, masquage, rétention"),
    ("pilotage.read", "Pilotage : consommation, coûts et latences"),
    ("pilotage.admin", "Pilotage : prix, énergie et quotas"),
    ("sentinelle.use", "Sentinelle : analyser la machine qui fait tourner Seydam (lit des informations du système)"),
    ("sentinelle.corriger", "Sentinelle : corriger la machine (pare-feu, partages…), avec confirmation à chaque fois"),
]
ALL = frozenset(p for p, _ in PERMISSIONS)
# permissions « d'administration » : un refus renvoie le message historique « Réservé aux administrateurs. »
ADMIN_PERMS = frozenset({"savoirs.admin", "outils.admin", "modeles.admin", "fournisseurs.admin", "reglages.admin", "iam.admin", "audit.read",
                         "gouvernance.admin", "pilotage.read", "pilotage.admin", "sentinelle.use", "sentinelle.corriger"})
HOST_PERMS = ("atelier.use", "studio.use")  # agissent sur la machine hôte

OWNER, ADMIN, MEMBER, READER = "proprietaire", "administrateur", "membre", "lecteur"
BUILTIN: dict[str, dict] = {
    OWNER: {"name": "Propriétaire", "description": "Tous les droits, dont la gestion des propriétaires. Au moins un compte l'a toujours.",
            "perms": sorted(ALL)},
    ADMIN: {"name": "Administrateur", "description": "Tous les droits sauf la gestion des propriétaires.", "perms": sorted(ALL)},
    MEMBER: {"name": "Membre", "description": "Discussions, savoirs, outils connectés, choix de son modèle.",
             "perms": ["chat.use", "savoirs.read", "savoirs.write", "outils.use", "modeles.choose", "api_externes.use"]},
    READER: {"name": "Lecteur", "description": "Discussions et consultation, sans rien ajouter ni agir sur la machine hôte.",
             "perms": ["chat.use", "savoirs.read"]},
}
LEGACY = {"admin": ADMIN, "membre": MEMBER, "invite": READER}  # anciens rôles (auth.json version 1)
ADMIN_LIKE = (OWNER, ADMIN)
ROLE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")
MODEL_SLOTS = ("default", "general", "code", "reasoning", "vision")
VERSION = 2


class IamError(Exception):
    """Erreur présentable telle quelle (même forme qu'auth.AuthError)."""

    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ── Migration ─────────────────────────────────────────────────────────────────
def defaults(d: dict) -> None:
    """Complète un auth.json (quelle que soit sa version) avec les structures de l'IAM."""
    d.setdefault("org", None)
    if not d["org"]:
        d["org"] = {"id": "org-" + uuid.uuid4().hex[:10], "name": "Mon organisation", "created": time.time()}
    d.setdefault("teams", {})
    d.setdefault("roles", {})
    d.setdefault("oidc", {})
    d.setdefault("saml", {})
    d.setdefault("scim", {"tokens": {}})
    d["scim"].setdefault("tokens", {})


def migrate(d: dict) -> bool:
    """Passe un auth.json en version 2. Renvoie True si quelque chose a changé (à enregistrer). Idempotent."""
    changed = False
    if d.get("version", 1) < VERSION:
        users = sorted(d.get("users", {}).values(), key=lambda u: u.get("created", 0))
        admins = [u for u in users if u.get("role") == "admin"]
        owner = next((u for u in admins if not u.get("disabled")), admins[0] if admins else None)
        for u in users:
            u["role"] = LEGACY.get(u.get("role"), u.get("role") if u.get("role") in BUILTIN else READER)
        if owner:
            owner["role"] = OWNER
        if admins:
            d["legacyOwner"] = admins[0]["id"]  # propriétaire des données d'avant les comptes : le même qu'avant (1er administrateur)
        d["version"] = VERSION
        changed = True
    before = {k: d.get(k) for k in ("org", "teams", "roles", "oidc", "scim")}
    defaults(d)
    for u in d.get("users", {}).values():  # comptes créés par un ancien code entre-temps
        if u.get("role") in LEGACY:
            u["role"] = LEGACY[u["role"]]
            changed = True
    return changed or any(before[k] is None for k in before)


# ── Rôles ─────────────────────────────────────────────────────────────────────
def norm_role(role: str | None) -> str | None:
    """Accepte les anciens noms (admin, membre, invite) et renvoie l'identifiant actuel."""
    return LEGACY.get(role, role) if role else role


def role_def(d: dict, rid: str | None) -> dict | None:
    rid = norm_role(rid)
    if rid in BUILTIN:
        return {"id": rid, "builtin": True, "allowedModels": [], **BUILTIN[rid]}
    r = (d.get("roles") or {}).get(rid or "")
    return {**r, "builtin": False} if r else None


def roles_list(d: dict) -> list[dict]:
    out = [role_def(d, r) for r in BUILTIN]
    out += [role_def(d, r) for r in sorted(d.get("roles") or {}, key=lambda k: d["roles"][k]["name"].lower())]
    return out


def role_exists(d: dict, rid: str | None) -> bool:
    return role_def(d, rid) is not None


def _clean_perms(perms) -> list[str]:
    if not isinstance(perms, (list, tuple, set)):
        raise IamError("Liste de permissions invalide.")
    bad = [p for p in perms if p not in ALL]
    if bad:
        raise IamError(f"Permission inconnue : {bad[0]}")
    return sorted(set(perms))


def _clean_models(ids) -> list[str]:
    if ids is None:
        return []
    if not isinstance(ids, (list, tuple)) or not all(isinstance(x, str) and 0 < len(x) < 300 for x in ids):
        raise IamError("Liste de modèles invalide.")
    return sorted(set(ids))


def save_role(d: dict, rid: str | None, name: str, perms, description: str = "", allowed_models=None) -> dict:
    """Crée (rid=None) ou modifie un rôle personnalisé. Les rôles intégrés ne se modifient pas."""
    name = (name or "").strip()[:60]
    if not name:
        raise IamError("Donne un nom au rôle.")
    if rid in BUILTIN:
        raise IamError("Les rôles intégrés ne se modifient pas : crée un rôle personnalisé.")
    roles = d.setdefault("roles", {})
    if rid is None:
        rid = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")[:30] or "role"
        if not ROLE_ID_RE.match(rid) or rid in BUILTIN or rid in LEGACY:
            rid = "role-" + rid
        base, i = rid, 2
        while rid in roles or rid in BUILTIN:
            rid, i = f"{base}-{i}", i + 1
    elif rid not in roles:
        raise IamError("Rôle introuvable.", 404)
    if any(r["name"].lower() == name.lower() and r["id"] != rid for r in roles.values()) or name.lower() in {b["name"].lower() for b in BUILTIN.values()}:
        raise IamError("Un rôle porte déjà ce nom.")
    roles[rid] = {"id": rid, "name": name, "description": (description or "").strip()[:200], "perms": _clean_perms(perms),
                  "allowedModels": _clean_models(allowed_models), "created": (roles.get(rid) or {}).get("created", time.time())}
    return roles[rid]


def delete_role(d: dict, rid: str) -> None:
    if rid in BUILTIN:
        raise IamError("Les rôles intégrés ne se suppriment pas.")
    if rid not in (d.get("roles") or {}):
        raise IamError("Rôle introuvable.", 404)
    if any(u.get("role") == rid for u in d["users"].values()):
        raise IamError("Ce rôle est encore attribué à des comptes : change d'abord leur rôle.")
    d["roles"].pop(rid)
    for t in d.get("teams", {}).values():
        t["roles"] = [r for r in t.get("roles") or [] if r != rid]


# ── Équipes ───────────────────────────────────────────────────────────────────
def _ancestors(d: dict, tid: str) -> list[str]:
    """L'équipe et ses parentes (protégé contre les cycles)."""
    out, seen = [], set()
    teams = d.get("teams") or {}
    while tid and tid in teams and tid not in seen:
        seen.add(tid); out.append(tid)
        tid = teams[tid].get("parent")
    return out


def user_teams(d: dict, uid: str, inherited: bool = True) -> list[str]:
    """Équipes d'un compte (directes, puis parentes si inherited)."""
    direct = [t["id"] for t in (d.get("teams") or {}).values() if uid in (t.get("members") or [])]
    if not inherited:
        return direct
    out: list[str] = []
    for t in direct:
        for a in _ancestors(d, t):
            if a not in out:
                out.append(a)
    return out


def save_team(d: dict, tid: str | None, name: str, parent: str | None = None, perms=None, roles=None, allowed_models=None,
              models: dict | None = None, external_id: str | None = None, source: str | None = None) -> dict:
    name = (name or "").strip()[:80]
    if not name:
        raise IamError("Donne un nom à l'équipe.")
    teams = d.setdefault("teams", {})
    if tid is None:
        tid = "t-" + uuid.uuid4().hex[:10]
        teams[tid] = {"id": tid, "members": [], "created": time.time(), "source": source or "local"}
    elif tid not in teams:
        raise IamError("Équipe introuvable.", 404)
    t = teams[tid]
    if parent:
        if parent not in teams:
            raise IamError("Équipe parente introuvable.", 404)
        if tid in _ancestors(d, parent):
            raise IamError("Une équipe ne peut pas être contenue dans elle-même.")
    t["name"], t["parent"] = name, parent or None
    if perms is not None:
        t["perms"] = _clean_perms(perms)
    if roles is not None:
        bad = [r for r in roles if not role_exists(d, r) or norm_role(r) == OWNER]
        if bad:
            raise IamError(f"Rôle inconnu ou non attribuable à une équipe : {bad[0]}")
        t["roles"] = sorted({norm_role(r) for r in roles})
    if allowed_models is not None:
        t["allowedModels"] = _clean_models(allowed_models)
    if models is not None:
        t["models"] = clean_model_choice(models)
    if external_id is not None:
        t["externalId"] = external_id or None
    t.setdefault("perms", []); t.setdefault("roles", []); t.setdefault("allowedModels", []); t.setdefault("models", {})
    return t


def delete_team(d: dict, tid: str) -> None:
    teams = d.get("teams") or {}
    if tid not in teams:
        raise IamError("Équipe introuvable.", 404)
    parent = teams[tid].get("parent")
    teams.pop(tid)
    for t in teams.values():  # les sous-équipes remontent d'un cran
        if t.get("parent") == tid:
            t["parent"] = parent


def set_members(d: dict, tid: str, add=(), remove=()) -> dict:
    t = (d.get("teams") or {}).get(tid)
    if not t:
        raise IamError("Équipe introuvable.", 404)
    m = list(t.get("members") or [])
    for uid in add:
        if uid not in d["users"]:
            raise IamError("Compte introuvable.", 404)
        if uid not in m:
            m.append(uid)
    t["members"] = [u for u in m if u not in set(remove)]
    return t


# ── Permissions effectives ────────────────────────────────────────────────────
def permissions(u: dict | None, d: dict) -> set[str]:
    """Ensemble des permissions d'un compte. Compte désactivé ou inconnu : aucune."""
    if not u:
        return set()
    if u.get("implicit"):
        return set(ALL)  # « Cet ordinateur », sans aucun compte : la machine elle-même, comme avant
    if u.get("disabled"):
        return set()
    rid = norm_role(u.get("role"))
    out = set((role_def(d, rid) or {}).get("perms") or [])
    out |= set(u.get("perms") or [])
    for tid in user_teams(d, u["id"]):
        t = d["teams"][tid]
        out |= set(t.get("perms") or [])
        for r in t.get("roles") or []:
            out |= set((role_def(d, r) or {}).get("perms") or [])
    if rid == MEMBER and (d.get("policy") or {}).get("memberHostAccess"):
        out |= set(HOST_PERMS)  # ancienne politique « les membres peuvent utiliser la machine hôte » : toujours respectée
    return out & ALL


def is_owner(u: dict | None) -> bool:
    return bool(u) and (u.get("implicit") or norm_role(u.get("role")) == OWNER)


def owners(d: dict, active_only: bool = True) -> list[dict]:
    return [u for u in d["users"].values() if norm_role(u.get("role")) == OWNER and not (active_only and u.get("disabled"))]


# ── Modèles par utilisateur et par équipe ─────────────────────────────────────
def clean_model_choice(m: dict | None) -> dict:
    """{"default": id, "general": id, ...} → {"default": {"id", "manual": True}, "roles": {...}} ; valeur vide : retirée."""
    if not isinstance(m, dict):
        raise IamError("Choix de modèle invalide.")
    if "roles" in m or isinstance(m.get("default"), dict):  # déjà au format enregistré
        src = {"default": (m.get("default") or {}).get("id") if isinstance(m.get("default"), dict) else m.get("default"),
               **{r: (c or {}).get("id") for r, c in (m.get("roles") or {}).items()}}
    else:
        src = m
    out: dict = {"roles": {}}
    for slot, mid in src.items():
        if slot not in MODEL_SLOTS:
            raise IamError(f"Rôle de modèle inconnu : {slot}")
        if mid:
            if not isinstance(mid, str) or len(mid) > 300:
                raise IamError("Modèle invalide.")
            c = {"id": mid, "manual": True}
            if slot == "default":
                out["default"] = c
            else:
                out["roles"][slot] = c
    return out


def model_restrictions(u: dict | None, d: dict) -> set[str] | None:
    """Modèles autorisés par le rôle et les équipes du compte : None = pas de restriction ; sinon l'union des listes."""
    if not u or u.get("implicit"):
        return None
    lists = []
    r = role_def(d, u.get("role"))
    if r and r.get("allowedModels"):
        lists.append(r["allowedModels"])
    for tid in user_teams(d, u["id"]):
        t = d["teams"][tid]
        if t.get("allowedModels"):
            lists.append(t["allowedModels"])
        for rr in t.get("roles") or []:
            rd = role_def(d, rr)
            if rd and rd.get("allowedModels"):
                lists.append(rd["allowedModels"])
    if not lists:
        return None
    return {m for lst in lists for m in lst}


def model_allowed(u: dict | None, d: dict, model: dict) -> bool:
    """Un modèle (installé ou distant, tel que dans providers.all_models) est-il permis à ce compte ?"""
    perms = permissions(u, d)
    if model.get("remote") and model.get("kind") == "external" and "api_externes.use" not in perms:
        return False
    allow = model_restrictions(u, d)
    if allow is None:
        return True
    mid = model.get("id") or ""
    # une entrée « @serveur/* » autorise tous les modèles d'un serveur distant
    return mid in allow or any(a.endswith("/*") and mid.startswith(a[:-1]) for a in allow)


def model_choice(u: dict | None, d: dict) -> dict:
    """Choix de modèle applicable au compte : le sien, sinon celui de sa première équipe qui en a un (équipe directe
    d'abord, puis parentes). Renvoie {"default": {...} | None, "roles": {...}, "from": {"default": "user"|"team:<id>"|None}}."""
    out = {"default": None, "roles": {}, "from": {}}
    if not u:
        return out
    srcs = [("user", u.get("models") or {})]
    if not u.get("implicit"):
        srcs += [(f"team:{tid}", d["teams"][tid].get("models") or {}) for tid in user_teams(d, u["id"])]
    for origin, m in srcs:
        if m.get("default") and not out["default"]:
            out["default"], out["from"]["default"] = m["default"], origin
        for r, c in (m.get("roles") or {}).items():
            if c and r not in out["roles"]:
                out["roles"][r], out["from"][r] = c, origin
    return out


# ── Vue publique ──────────────────────────────────────────────────────────────
def team_public(d: dict, t: dict) -> dict:
    names = {u["id"]: u.get("display") or u["name"] for u in d["users"].values()}
    return {"id": t["id"], "name": t["name"], "parent": t.get("parent"), "members": [m for m in t.get("members") or [] if m in names],
            "memberNames": [names[m] for m in t.get("members") or [] if m in names], "perms": t.get("perms") or [],
            "roles": t.get("roles") or [], "allowedModels": t.get("allowedModels") or [], "models": t.get("models") or {},
            "externalId": t.get("externalId"), "source": t.get("source") or "local", "created": t.get("created")}


def catalog() -> list[dict]:
    return [{"id": p, "label": label, "admin": p in ADMIN_PERMS} for p, label in PERMISSIONS]
