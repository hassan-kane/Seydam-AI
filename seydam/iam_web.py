"""Routes d'administration de l'organisation (Réglages → Organisation) : /api/iam/…

Toutes exigent la permission iam.admin (voir auth_web.RULES) ; le journal d'audit : audit.read
(/api/auth/admin/audit/search). Chaque modification est inscrite au journal d'audit.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from . import auth, auth_web, config, iam, providers

router = APIRouter(prefix="/api/iam")


def _ip() -> str | None:
    return auth_web.CLIENT.get()


def _by() -> str | None:
    u = auth_web.current()
    return None if u.get("implicit") else u["id"]


def _edit(fn, event: str | None = None, **details):
    """Applique fn(d) sous verrou et enregistre ; erreurs IAM → HTTP."""
    try:
        with auth._LOCK:
            d = auth.load()
            out = fn(d)
            auth.save(d)
    except (iam.IamError, auth.AuthError) as e:
        raise HTTPException(e.status, str(e)) from e
    if event:
        auth.audit(event, _by(), _ip(), **details)
    return out


@router.get("")
def overview():
    """Tout l'écran Organisation en une fois : organisation, comptes, équipes, rôles, permissions, invitations,
    politique, connexion unique (sans secret) et jetons de provisionnement (sans valeur)."""
    from . import oidc, scim
    d = auth.load()
    st = config.load()
    return {"org": d["org"], "users": [{**auth.public(u, d), "models": u.get("models") or {}}
                                       for u in auth.users(d)],
            "teams": [iam.team_public(d, t) for t in sorted(d["teams"].values(), key=lambda t: t["name"].lower())],
            "roles": iam.roles_list(d), "permissions": iam.catalog(), "invites": auth.list_invites(), "policy": d["policy"],
            "models": [{"id": m["id"], "name": m["name"], "remote": bool(m.get("remote")), "kind": m.get("kind") or "local"}
                       for m in providers.all_models(st)],
            "oidc": oidc.public_config(d), "scim": scim.public_tokens(d),
            "scimDefaultRole": iam.norm_role((d.get("scim") or {}).get("defaultRole") or iam.MEMBER), "me": {"owner": iam.is_owner(auth_web.current())}}


@router.put("/org")
async def org_update(req: Request):
    b = await req.json()
    name = str(b.get("name") or "").strip()[:80]
    if not name:
        raise HTTPException(400, "Donne un nom à l'organisation.")

    def f(d):
        d["org"]["name"] = name
        return d["org"]
    return _edit(f, "organisation_modifiee", name=name)


# ── Équipes ───────────────────────────────────────────────────────────────────
def _team_args(b: dict) -> dict:
    return {"name": b.get("name", ""), "parent": b.get("parent") or None, "perms": b.get("perms"), "roles": b.get("roles"),
            "allowed_models": b.get("allowedModels"), "models": b.get("models")}


@router.post("/teams")
async def team_create(req: Request):
    b = await req.json()

    def f(d):
        t = iam.save_team(d, None, **_team_args(b))
        if b.get("members"):
            iam.set_members(d, t["id"], add=b["members"])
        return iam.team_public(d, t)
    return _edit(f, "equipe_creee", name=b.get("name"))


@router.put("/teams/{tid}")
async def team_update(tid: str, req: Request):
    b = await req.json()

    def f(d):
        cur = d["teams"].get(tid) or {}
        args = _team_args({**{"name": cur.get("name"), "parent": cur.get("parent")}, **b})
        return iam.team_public(d, iam.save_team(d, tid, **args))
    return _edit(f, "equipe_modifiee", target=tid, **{k: b[k] for k in ("perms", "roles", "allowedModels") if k in b})


@router.delete("/teams/{tid}")
def team_delete(tid: str):
    _edit(lambda d: iam.delete_team(d, tid), "equipe_supprimee", target=tid)
    return {"ok": True}


@router.post("/teams/{tid}/members")
async def team_members(tid: str, req: Request):
    b = await req.json()
    return _edit(lambda d: iam.team_public(d, iam.set_members(d, tid, b.get("add") or [], b.get("remove") or [])),
                 "equipe_membres", target=tid, add=b.get("add") or [], remove=b.get("remove") or [])


@router.put("/users/{uid}/teams")
async def user_teams(uid: str, req: Request):
    """Équipes directes d'un compte (remplace la liste)."""
    b = await req.json()
    want = set(b.get("teams") or [])

    def f(d):
        if uid not in d["users"]:
            raise iam.IamError("Compte introuvable.", 404)
        bad = [t for t in want if t not in d["teams"]]
        if bad:
            raise iam.IamError("Équipe introuvable.", 404)
        for t in d["teams"].values():
            iam.set_members(d, t["id"], add=[uid] if t["id"] in want else [], remove=[] if t["id"] in want else [uid])
        return iam.user_teams(d, uid, inherited=False)
    return {"teams": _edit(f, "equipes_du_compte", target=uid, teams=sorted(want))}


@router.put("/users/{uid}/models")
async def user_models(uid: str, req: Request):
    """Modèle par défaut et par rôle d'un compte, réglé par un administrateur ({"default": id|null, "code": id|null…})."""
    b = await req.json()

    def f(d):
        u = d["users"].get(uid)
        if not u:
            raise iam.IamError("Compte introuvable.", 404)
        u["models"] = iam.clean_model_choice({k: v for k, v in (b or {}).items() if v})
        return u["models"]
    return _edit(f, "modeles_du_compte", target=uid)


# ── Rôles personnalisés ───────────────────────────────────────────────────────
@router.post("/roles")
async def role_create(req: Request):
    b = await req.json()
    return _edit(lambda d: iam.save_role(d, None, b.get("name", ""), b.get("perms") or [], b.get("description", ""), b.get("allowedModels")),
                 "role_cree", name=b.get("name"), perms=b.get("perms") or [])


@router.put("/roles/{rid}")
async def role_update(rid: str, req: Request):
    b = await req.json()

    def f(d):
        cur = (d.get("roles") or {}).get(rid) or {}
        return iam.save_role(d, rid, b.get("name", cur.get("name", "")), b.get("perms", cur.get("perms") or []),
                             b.get("description", cur.get("description", "")), b.get("allowedModels", cur.get("allowedModels")))
    return _edit(f, "role_modifie", target=rid, perms=b.get("perms"))


@router.delete("/roles/{rid}")
def role_delete(rid: str):
    _edit(lambda d: iam.delete_role(d, rid), "role_supprime", target=rid)
    return {"ok": True}


def install(app) -> None:
    from . import ldap, oidc, saml, scim
    app.include_router(router)
    oidc.install(app)
    saml.install(app)
    ldap.install(app)
    scim.install(app)
