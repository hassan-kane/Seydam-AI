"""Provisionnement SCIM 2.0 (RFC 7643 / 7644) : l'annuaire de l'entreprise (Entra ID, Okta, Keycloak avec une extension,
OneLogin…) crée, met à jour, désactive et supprime les comptes et les équipes de Seydam.

Points d'entrée (base : https://<seydam>/scim/v2) :
    /Users, /Users/{id}     GET (liste filtrée, paginée), POST, PUT, PATCH, DELETE
    /Groups, /Groups/{id}   idem (un groupe SCIM = une équipe Seydam)
    /ServiceProviderConfig, /ResourceTypes, /Schemas

Authentification : jeton porteur dédié (« Authorization: Bearer scim-… »), créé et révoqué par un administrateur
(Réglages → Organisation → Provisionnement), stocké haché (SHA-256), jamais réaffiché.

Particularités prises en charge :
- Entra ID : « op » avec majuscule (Add, Replace, Remove), booléens en chaîne ("True" / "False"), chemins avec filtre
  (emails[type eq "work"].value, members[value eq "…"]), filtre `userName eq "…"`, `externalId eq "…"`, groupes
  interrogés avec `excludedAttributes=members` et `filter=id eq "…" and members[value eq "…"]` ;
- Okta : PATCH sans chemin ({"op": "replace", "value": {"active": false}}), remplacement de la liste des membres,
  pagination startIndex/count.
Désactiver un compte (active=false) ou le supprimer coupe immédiatement ses sessions, ses clés d'API et ses tâches.
Une suppression désactive le compte et retire son lien SCIM (ses conversations restent, pour l'audit) ; le dernier
propriétaire ne peut être ni désactivé ni supprimé par SCIM.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import auth, iam

U_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
G_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Group"
ENT_SCHEMA = "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"
LIST = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
ERR = "urn:ietf:params:scim:api:messages:2.0:Error"
CT = "application/scim+json"
MAX_COUNT = 200

router = APIRouter(prefix="/scim/v2")


class ScimError(Exception):
    def __init__(self, status: int, detail: str, scim_type: str | None = None):
        super().__init__(detail)
        self.status, self.detail, self.scim_type = status, detail, scim_type


def _resp(body, status: int = 200, headers: dict | None = None) -> Response:
    return Response(json.dumps(body, ensure_ascii=False), status_code=status, media_type=CT, headers=headers or {})


def _error(e: ScimError) -> Response:
    b = {"schemas": [ERR], "status": str(e.status), "detail": e.detail}
    if e.scim_type:
        b["scimType"] = e.scim_type
    return _resp(b, e.status)


# ── Jetons ────────────────────────────────────────────────────────────────────
def _h(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def create_token(name: str, by: str | None) -> str:
    tok = "scim-" + secrets.token_urlsafe(32)
    with auth._LOCK:
        d = auth.load()
        d["scim"]["tokens"][_h(tok)] = {"id": _h(tok)[:12], "name": (name or "Annuaire")[:60], "created": time.time(), "lastUsed": None, "by": by}
        auth.save(d)
    auth.audit("scim_jeton_cree", by, None, name=name)
    return tok


def revoke_token(tid: str, by: str | None) -> bool:
    with auth._LOCK:
        d = auth.load()
        h = next((h for h, t in d["scim"]["tokens"].items() if t["id"] == tid), None)
        if not h:
            return False
        d["scim"]["tokens"].pop(h)
        auth.save(d)
    auth.audit("scim_jeton_revoque", by, None, token=tid)
    return True


def public_tokens(d: dict | None = None) -> list[dict]:
    d = d or auth.load()
    return sorted([{k: t.get(k) for k in ("id", "name", "created", "lastUsed")} for t in d["scim"]["tokens"].values()],
                  key=lambda t: -t["created"])


def _authorized(req: Request) -> bool:
    h = req.headers.get("authorization", "")
    if not h.lower().startswith("bearer "):
        return False
    tok = h[7:].strip()
    if not tok.startswith("scim-"):
        return False
    with auth._LOCK:
        d = auth.load()
        t = d["scim"]["tokens"].get(_h(tok))
        if not t:
            return False
        if not t.get("lastUsed") or time.time() - t["lastUsed"] > 300:
            t["lastUsed"] = time.time()
            auth.save(d)
    return True


# ── Représentation ────────────────────────────────────────────────────────────
def _base(req: Request) -> str:
    return f"{req.url.scheme}://{req.headers.get('host', '')}/scim/v2"


def _iso(t: float | None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t or 0))


def user_resource(d: dict, u: dict, base: str) -> dict:
    s = u.get("scim") or {}
    email = u.get("email")
    r = {"schemas": [U_SCHEMA], "id": u["id"], "userName": s.get("userName") or u["name"], "active": not u.get("disabled"),
         "displayName": u.get("display") or u["name"],
         "name": s.get("name") or {"formatted": u.get("display") or u["name"]},
         "emails": [{"value": email, "type": "work", "primary": True}] if email else [],
         "groups": [{"value": t, "display": d["teams"][t]["name"], "$ref": f"{base}/Groups/{t}"} for t in iam.user_teams(d, u["id"], inherited=False)],
         "meta": {"resourceType": "User", "created": _iso(u.get("created")), "lastModified": _iso(s.get("modified") or u.get("created")),
                  "location": f"{base}/Users/{u['id']}"}}
    if s.get("externalId"):
        r["externalId"] = s["externalId"]
    for k in ("title", "preferredLanguage", "locale", "timezone", "nickName", "userType"):
        if s.get(k) is not None:
            r[k] = s[k]
    if s.get("enterprise"):
        r["schemas"] = [U_SCHEMA, ENT_SCHEMA]
        r[ENT_SCHEMA] = s["enterprise"]
    return r


def group_resource(d: dict, t: dict, base: str, members: bool = True) -> dict:
    r = {"schemas": [G_SCHEMA], "id": t["id"], "displayName": t["name"],
         "meta": {"resourceType": "Group", "created": _iso(t.get("created")), "lastModified": _iso(t.get("modified") or t.get("created")),
                  "location": f"{base}/Groups/{t['id']}"}}
    if t.get("externalId"):
        r["externalId"] = t["externalId"]
    if members:
        r["members"] = [{"value": m, "display": (d["users"].get(m) or {}).get("display"), "$ref": f"{base}/Users/{m}"}
                        for m in t.get("members") or [] if m in d["users"]]
    return r


def _visible_users(d: dict) -> list[dict]:
    """Comptes vus par SCIM : tous sauf ceux supprimés par SCIM (désactivés, lien retiré)."""
    return sorted([u for u in d["users"].values() if not u.get("scimDeleted")], key=lambda u: u.get("created", 0))


# ── Filtres ───────────────────────────────────────────────────────────────────
COND = re.compile(r'^\s*([\w.:$\-]+)(?:\[\s*(\w+)\s+(eq)\s+"((?:[^"\\]|\\.)*)"\s*\])?(?:\.(\w+))?\s+(eq|ne|co|sw|ew|pr)\s*(?:"((?:[^"\\]|\\.)*)"|(true|false|null|-?\d+(?:\.\d+)?))?\s*$', re.I)
MEMBER_COND = re.compile(r'^\s*members\s*\[\s*value\s+eq\s+"((?:[^"\\]|\\.)*)"\s*\]\s*$', re.I)


def _split_and(f: str) -> list[str]:
    parts, buf, q, depth = [], "", False, 0
    i = 0
    while i < len(f):
        ch = f[i]
        if ch == '"' and (i == 0 or f[i - 1] != "\\"):
            q = not q
        elif not q and ch == "[":
            depth += 1
        elif not q and ch == "]":
            depth -= 1
        if not q and depth == 0 and f[i:i + 5].lower() == " and ":
            parts.append(buf); buf = ""; i += 5; continue
        if not q and depth == 0 and f[i:i + 4].lower() == " or ":
            raise ScimError(400, "Filtre « or » non pris en charge.", "invalidFilter")
        buf += ch
        i += 1
    parts.append(buf)
    return [p for p in (x.strip() for x in parts) if p]


def _values(res: dict, path: str) -> list:
    """Valeurs d'un attribut (insensible à la casse ; « emails.value » parcourt une liste)."""
    cur: list = [res]
    for seg in path.split("."):
        nxt = []
        for c in cur:
            if isinstance(c, dict):
                k = next((k for k in c if k.lower() == seg.lower()), None)
                if k is not None:
                    v = c[k]
                    nxt += v if isinstance(v, list) else [v]
        cur = nxt
    return cur


def _match(res: dict, filt: str | None) -> bool:
    if not filt:
        return True
    for cond in _split_and(filt):
        m = MEMBER_COND.match(cond)
        if m:
            if m.group(1) not in [x.get("value") for x in res.get("members") or []]:
                return False
            continue
        m = COND.match(cond)
        if not m:
            raise ScimError(400, f"Filtre non pris en charge : {cond[:80]}", "invalidFilter")
        attr, sub_attr, _, sub_val, after, op, sval, lit = m.groups()
        op = op.lower()
        val = sval.replace('\\"', '"') if sval is not None else (None if lit in (None, "null") else lit)
        if attr.lower().startswith(U_SCHEMA.lower() + ":"):
            attr = attr[len(U_SCHEMA) + 1:]
        if sub_attr:  # emails[type eq "work"].value eq "x"
            items = [x for x in _values(res, attr) if isinstance(x, dict) and str(x.get(sub_attr, "")).lower() == sub_val.lower()]
            vals = [x.get(after or "value") for x in items]
        else:
            vals = _values(res, attr + (f".{after}" if after else ""))
        if op == "pr":
            if not [v for v in vals if v not in (None, "", [])]:
                return False
            continue
        sv = [str(v).lower() if not isinstance(v, bool) else str(v).lower() for v in vals]
        target = str(val).lower() if val is not None else None
        ok = {"eq": lambda: target in sv, "ne": lambda: target not in sv, "co": lambda: any(target in v for v in sv),
              "sw": lambda: any(v.startswith(target) for v in sv), "ew": lambda: any(v.endswith(target) for v in sv)}[op]()
        if not ok:
            return False
    return True


def _page(req: Request, items: list[dict]) -> dict:
    try:
        start = max(1, int(req.query_params.get("startIndex") or 1))
        count = int(req.query_params.get("count") if req.query_params.get("count") is not None else MAX_COUNT)
    except ValueError as e:
        raise ScimError(400, "startIndex ou count invalide.", "invalidValue") from e
    count = max(0, min(MAX_COUNT, count))
    page = items[start - 1:start - 1 + count]
    return {"schemas": [LIST], "totalResults": len(items), "startIndex": start, "itemsPerPage": len(page), "Resources": page}


def _excluded(req: Request) -> set[str]:
    return {x.strip().lower() for x in (req.query_params.get("excludedAttributes") or "").split(",") if x.strip()}


# ── Comptes ───────────────────────────────────────────────────────────────────
def _bool(v) -> bool:
    """Booléen SCIM ; Entra ID envoie parfois "True" / "False" en chaîne."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    raise ScimError(400, "Valeur booléenne attendue.", "invalidValue")


def _primary_email(emails) -> str | None:
    if not isinstance(emails, list):
        return None
    pick = next((e for e in emails if isinstance(e, dict) and _bool_soft(e.get("primary"))), None) or \
        next((e for e in emails if isinstance(e, dict) and e.get("value")), None)
    return (pick or {}).get("value")


def _bool_soft(v) -> bool:
    try:
        return _bool(v)
    except ScimError:
        return False


def _display(body: dict, fallback: str) -> str:
    n = body.get("name") if isinstance(body.get("name"), dict) else {}
    return (body.get("displayName") or n.get("formatted") or " ".join(x for x in (n.get("givenName"), n.get("familyName")) if x)
            or fallback)[:60]


def _apply_user(d: dict, u: dict, body: dict, replace: bool) -> bool | None:
    """Applique les attributs SCIM à un compte. Renvoie la nouvelle valeur de « active » si elle change, sinon None."""
    s = u.setdefault("scim", {})
    if "userName" in body or replace:
        un = str(body.get("userName") or "").strip()
        if not un:
            raise ScimError(400, "userName est obligatoire.", "invalidValue")
        other = next((x for x in d["users"].values() if x["id"] != u["id"] and not x.get("scimDeleted")
                      and ((x.get("scim") or {}).get("userName") or x["name"]).lower() == un.lower()), None)
        if other:
            raise ScimError(409, "userName déjà utilisé.", "uniqueness")
        s["userName"] = un[:200]
    if "externalId" in body or replace:
        s["externalId"] = (str(body["externalId"])[:200] if body.get("externalId") else None)
    if "name" in body or replace:
        s["name"] = body.get("name") if isinstance(body.get("name"), dict) else None
    if "displayName" in body or "name" in body or replace:
        u["display"] = _display(body, s.get("userName") or u["name"]).strip() or u["name"]
    if "emails" in body or replace:
        u["email"] = _primary_email(body.get("emails"))
    for k in ("title", "preferredLanguage", "locale", "timezone", "nickName", "userType"):
        if k in body or replace:
            s[k] = body.get(k)
    if ENT_SCHEMA in body or replace:
        s["enterprise"] = body.get(ENT_SCHEMA) if isinstance(body.get(ENT_SCHEMA), dict) else None
    s["modified"] = time.time()
    if "active" in body:
        act = _bool(body["active"])
        if act == u.get("disabled", False):  # changement d'état
            return act
    return None


def _set_active(uid: str, active: bool, ip: str | None) -> None:
    """Active ou désactive (et coupe tout) ; protège le dernier propriétaire."""
    try:
        auth.update_user(uid, None, ip, disabled=not active)
    except auth.AuthError as e:
        raise ScimError(400, str(e), "mutability") from e
    auth.audit("scim_compte_" + ("active" if active else "desactive"), None, ip, target=uid)


def _new_user(body: dict, ip: str | None) -> dict:
    un = str(body.get("userName") or "").strip()
    if not un:
        raise ScimError(400, "userName est obligatoire.", "invalidValue")
    from .oidc import _free_name
    with auth._LOCK:
        d = auth.load()
        if any(((x.get("scim") or {}).get("userName") or x["name"]).lower() == un.lower() and not x.get("scimDeleted")
               for x in d["users"].values()):
            raise ScimError(409, "userName déjà utilisé.", "uniqueness")
        role = iam.norm_role((d.get("scim") or {}).get("defaultRole") or iam.MEMBER)
        if not iam.role_exists(d, role) or role == iam.OWNER:
            role = iam.MEMBER
        name = _free_name(d, un)
    try:
        u = auth.create_user(name, None, role, _display(body, un), ip=ip, source="scim", email=_primary_email(body.get("emails")))
    except auth.AuthError as e:
        raise ScimError(400, str(e), "invalidValue") from e
    with auth._LOCK:
        d = auth.load()
        u = d["users"][u["id"]]
        active = _apply_user(d, u, body, replace=True)
        if active is False or ("active" in body and not _bool(body["active"])):
            u["disabled"] = True
        auth.save(d)
    auth.audit("scim_compte_cree", None, ip, target=u["id"], userName=un[:80])
    return u


# ── PATCH (RFC 7644 §3.5.2) ───────────────────────────────────────────────────
PATH_FILTER = re.compile(r'^(\w+)\[\s*(\w+)\s+eq\s+"((?:[^"\\]|\\.)*)"\s*\](?:\.(\w+))?$', re.I)


def _norm_ops(body: dict) -> list[dict]:
    if not isinstance(body, dict) or not isinstance(body.get("Operations"), list):
        raise ScimError(400, "Corps PATCH invalide (Operations attendu).", "invalidSyntax")
    out = []
    for op in body["Operations"]:
        if not isinstance(op, dict) or str(op.get("op", "")).lower() not in ("add", "replace", "remove"):
            raise ScimError(400, "Opération PATCH inconnue.", "invalidSyntax")
        out.append({"op": str(op["op"]).lower(), "path": op.get("path"), "value": op.get("value")})
    return out


def _strip_schema(path: str) -> str:
    for sch in (U_SCHEMA, G_SCHEMA):
        if path.lower().startswith(sch.lower() + ":"):
            return path[len(sch) + 1:]
    return path


def _patch_user_body(cur: dict, ops: list[dict]) -> dict:
    """Applique les opérations sur la représentation SCIM courante et renvoie la nouvelle (puis _apply_user)."""
    res = json.loads(json.dumps(cur))
    for op in ops:
        path, val = op["path"], op["value"]
        if not path:  # Okta : {"op": "replace", "value": {"active": false, "name": {...}}}
            if op["op"] == "remove" or not isinstance(val, dict):
                raise ScimError(400, "Chemin requis.", "noTarget")
            for k, v in val.items():
                _set_path(res, _strip_schema(k), v, op["op"])
            continue
        path = _strip_schema(str(path))
        if op["op"] == "remove":
            _remove_path(res, path)
        else:
            _set_path(res, path, val, op["op"])
    return res


def _key(d: dict, k: str) -> str:
    return next((x for x in d if x.lower() == k.lower()), k)


def _set_path(res: dict, path: str, val, op: str) -> None:
    if path.startswith(ENT_SCHEMA + ":"):  # extension entreprise : urn…:User:manager
        ext = res.setdefault(ENT_SCHEMA, {})
        ext[path[len(ENT_SCHEMA) + 1:]] = val
        return
    if path == ENT_SCHEMA:
        res[ENT_SCHEMA] = {**res.get(ENT_SCHEMA, {}), **(val or {})}
        return
    m = PATH_FILTER.match(path)
    if m:  # emails[type eq "work"].value
        attr, fk, fv, sub = m.groups()
        lst = res.setdefault(_key(res, attr), [])
        item = next((x for x in lst if isinstance(x, dict) and str(x.get(fk, "")).lower() == fv.lower()), None)
        if item is None:
            item = {fk: fv}
            if attr.lower() == "emails" and not lst:
                item["primary"] = True
            lst.append(item)
        if sub:
            item[sub] = val
        elif isinstance(val, dict):
            item.update(val)
        return
    if "." in path:
        a, b = path.split(".", 1)
        box = res.setdefault(_key(res, a), {})
        if not isinstance(box, dict):
            raise ScimError(400, f"Chemin invalide : {path}", "invalidPath")
        box[b] = val
        return
    k = _key(res, path)
    if op == "add" and isinstance(res.get(k), list) and isinstance(val, list):
        res[k] = res[k] + [v for v in val if v not in res[k]]
    elif k.lower() == "name" and isinstance(val, dict) and op == "add":
        res[k] = {**(res.get(k) or {}), **val}
    else:
        res[k] = val


def _remove_path(res: dict, path: str) -> None:
    m = PATH_FILTER.match(path)
    if m:
        attr, fk, fv, sub = m.groups()
        k = _key(res, attr)
        lst = res.get(k) or []
        if sub:
            for x in lst:
                if isinstance(x, dict) and str(x.get(fk, "")).lower() == fv.lower():
                    x.pop(sub, None)
        else:
            res[k] = [x for x in lst if not (isinstance(x, dict) and str(x.get(fk, "")).lower() == fv.lower())]
        return
    if path.startswith(ENT_SCHEMA + ":"):
        (res.get(ENT_SCHEMA) or {}).pop(path[len(ENT_SCHEMA) + 1:], None)
        return
    if "." in path:
        a, b = path.split(".", 1)
        box = res.get(_key(res, a))
        if isinstance(box, dict):
            box.pop(_key(box, b), None)
        return
    res.pop(_key(res, path), None)


# ── Groupes ───────────────────────────────────────────────────────────────────
def _member_ids(d: dict, val) -> list[str]:
    if val is None:
        return []
    items = val if isinstance(val, list) else [val]
    out = []
    for x in items:
        mid = x.get("value") if isinstance(x, dict) else x
        if mid not in d["users"]:
            raise ScimError(400, f"Membre inconnu : {str(mid)[:40]}", "invalidValue")
        out.append(mid)
    return out


def _patch_group(d: dict, t: dict, ops: list[dict]) -> None:
    for op in ops:
        path = _strip_schema(str(op["path"])) if op["path"] else None
        val = op["value"]
        if not path:
            if not isinstance(val, dict):
                raise ScimError(400, "Chemin requis.", "noTarget")
            for k, v in val.items():
                _patch_group(d, t, [{"op": op["op"], "path": k, "value": v}])
            continue
        m = MEMBER_COND.match(path)
        if path.lower() == "members":
            ids = _member_ids(d, val)
            if op["op"] == "add":
                iam.set_members(d, t["id"], add=ids)
            elif op["op"] == "replace":
                t["members"] = []
                iam.set_members(d, t["id"], add=ids)
            else:  # remove : avec valeur (Okta) les membres donnés, sans valeur tous
                if val:
                    iam.set_members(d, t["id"], remove=ids)
                else:
                    t["members"] = []
        elif m and op["op"] == "remove":
            iam.set_members(d, t["id"], remove=[m.group(1)])
        elif path.lower() == "displayname":
            if op["op"] == "remove" or not str(val or "").strip():
                raise ScimError(400, "displayName est obligatoire.", "mutability")
            t["name"] = str(val).strip()[:80]
        elif path.lower() == "externalid":
            t["externalId"] = None if op["op"] == "remove" else (str(val)[:200] if val else None)
        elif path.lower() in ("id", "meta", "schemas"):
            continue  # Okta renvoie parfois l'id dans la valeur : ignoré
        else:
            raise ScimError(400, f"Attribut non pris en charge : {path[:60]}", "invalidPath")
    t["modified"] = time.time()


# ── Routes ────────────────────────────────────────────────────────────────────
def _guarded(fn):
    import functools
    import inspect

    @functools.wraps(fn)
    async def w(req: Request, *a, **k):
        if not _authorized(req):
            auth.audit("scim_refuse", None, req.client.host if req.client else None, path=req.url.path)
            return _error(ScimError(401, "Jeton SCIM invalide ou absent."))
        try:
            return await fn(req, *a, **k)
        except ScimError as e:
            return _error(e)
        except iam.IamError as e:
            return _error(ScimError(e.status, str(e)))
    w.__signature__ = inspect.signature(fn, eval_str=True)  # FastAPI lit les paramètres de la route d'origine
    return w


async def _json(req: Request) -> dict:
    try:
        b = json.loads(await req.body() or b"{}")
    except ValueError as e:
        raise ScimError(400, "JSON invalide.", "invalidSyntax") from e
    if not isinstance(b, dict):
        raise ScimError(400, "Objet JSON attendu.", "invalidSyntax")
    return b


def _ip(req: Request) -> str | None:
    return req.client.host if req.client else None


def _user_or_404(d: dict, uid: str) -> dict:
    u = d["users"].get(uid)
    if not u or u.get("scimDeleted"):
        raise ScimError(404, "Compte introuvable.")
    return u


@router.get("/Users")
@_guarded
async def users_list(req: Request):
    d, base = auth.load(), _base(req)
    res = [user_resource(d, u, base) for u in _visible_users(d)]
    res = [r for r in res if _match(r, req.query_params.get("filter"))]
    page = _page(req, res)
    ex = _excluded(req)
    if ex:
        page["Resources"] = [{k: v for k, v in r.items() if k.lower() not in ex} for r in page["Resources"]]
    return _resp(page)


@router.get("/Users/{uid}")
@_guarded
async def user_get(req: Request, uid: str):
    d = auth.load()
    return _resp(user_resource(d, _user_or_404(d, uid), _base(req)))


@router.post("/Users")
@_guarded
async def user_create(req: Request):
    body = await _json(req)
    u = _new_user(body, _ip(req))
    d = auth.load()
    r = user_resource(d, d["users"][u["id"]], _base(req))
    return _resp(r, 201, {"Location": r["meta"]["location"]})


async def _write_user(req: Request, uid: str, patch: bool) -> Response:
    body = await _json(req)
    with auth._LOCK:
        d = auth.load()
        u = _user_or_404(d, uid)
        if patch:
            body = _patch_user_body(user_resource(d, u, _base(req)), _norm_ops(body))
        active = _apply_user(d, u, body, replace=not patch)
        auth.save(d)
    if active is not None:
        _set_active(uid, active, _ip(req))
    auth.audit("scim_compte_modifie", None, _ip(req), target=uid)
    d = auth.load()
    return _resp(user_resource(d, d["users"][uid], _base(req)))


@router.put("/Users/{uid}")
@_guarded
async def user_put(req: Request, uid: str):
    return await _write_user(req, uid, patch=False)


@router.patch("/Users/{uid}")
@_guarded
async def user_patch(req: Request, uid: str):
    return await _write_user(req, uid, patch=True)


@router.delete("/Users/{uid}")
@_guarded
async def user_delete(req: Request, uid: str):
    d = auth.load()
    u = _user_or_404(d, uid)
    if not u.get("disabled"):
        _set_active(uid, False, _ip(req))
    else:
        auth.cut_access(uid)
    with auth._LOCK:
        d = auth.load()
        d["users"][uid]["scimDeleted"] = time.time()
        d["users"][uid].pop("scim", None)
        for t in d["teams"].values():
            t["members"] = [m for m in t.get("members") or [] if m != uid]
        auth.save(d)
    auth.audit("scim_compte_supprime", None, _ip(req), target=uid)
    return Response(status_code=204)


@router.get("/Groups")
@_guarded
async def groups_list(req: Request):
    d, base = auth.load(), _base(req)
    ex = _excluded(req)
    filt = req.query_params.get("filter")
    res = [group_resource(d, t, base) for t in sorted(d["teams"].values(), key=lambda t: t.get("created", 0))]
    res = [r for r in res if _match(r, filt)]
    if "members" in ex:
        res = [{k: v for k, v in r.items() if k != "members"} for r in res]
    return _resp(_page(req, res))


@router.get("/Groups/{gid}")
@_guarded
async def group_get(req: Request, gid: str):
    d = auth.load()
    t = d["teams"].get(gid)
    if not t:
        raise ScimError(404, "Groupe introuvable.")
    r = group_resource(d, t, _base(req))
    if not _match(r, req.query_params.get("filter")):
        raise ScimError(404, "Groupe introuvable.")
    if "members" in _excluded(req):
        r.pop("members", None)
    return _resp(r)


@router.post("/Groups")
@_guarded
async def group_create(req: Request):
    body = await _json(req)
    name = str(body.get("displayName") or "").strip()
    if not name:
        raise ScimError(400, "displayName est obligatoire.", "invalidValue")
    with auth._LOCK:
        d = auth.load()
        if any(t["name"].lower() == name.lower() for t in d["teams"].values()):
            raise ScimError(409, "Un groupe porte déjà ce nom.", "uniqueness")
        t = iam.save_team(d, None, name, source="scim", external_id=str(body.get("externalId") or "") or None)
        iam.set_members(d, t["id"], add=_member_ids(d, body.get("members")))
        t["modified"] = time.time()
        auth.save(d)
        r = group_resource(d, t, _base(req))
    auth.audit("scim_groupe_cree", None, _ip(req), target=t["id"], name=name[:80])
    return _resp(r, 201, {"Location": r["meta"]["location"]})


@router.put("/Groups/{gid}")
@_guarded
async def group_put(req: Request, gid: str):
    body = await _json(req)
    with auth._LOCK:
        d = auth.load()
        t = d["teams"].get(gid)
        if not t:
            raise ScimError(404, "Groupe introuvable.")
        name = str(body.get("displayName") or "").strip()
        if not name:
            raise ScimError(400, "displayName est obligatoire.", "invalidValue")
        t["name"], t["externalId"] = name[:80], (str(body.get("externalId"))[:200] if body.get("externalId") else None)
        t["members"] = []
        iam.set_members(d, gid, add=_member_ids(d, body.get("members")))
        t["modified"] = time.time()
        auth.save(d)
        r = group_resource(d, t, _base(req))
    auth.audit("scim_groupe_modifie", None, _ip(req), target=gid)
    return _resp(r)


@router.patch("/Groups/{gid}")
@_guarded
async def group_patch(req: Request, gid: str):
    body = await _json(req)
    with auth._LOCK:
        d = auth.load()
        t = d["teams"].get(gid)
        if not t:
            raise ScimError(404, "Groupe introuvable.")
        _patch_group(d, t, _norm_ops(body))
        auth.save(d)
        r = group_resource(d, t, _base(req))
    auth.audit("scim_groupe_modifie", None, _ip(req), target=gid)
    if (req.query_params.get("excludedAttributes") or "").lower() == "members":
        r.pop("members", None)
    return _resp(r)


@router.delete("/Groups/{gid}")
@_guarded
async def group_delete(req: Request, gid: str):
    with auth._LOCK:
        d = auth.load()
        if gid not in d["teams"]:
            raise ScimError(404, "Groupe introuvable.")
        iam.delete_team(d, gid)
        auth.save(d)
    auth.audit("scim_groupe_supprime", None, _ip(req), target=gid)
    return Response(status_code=204)


# ── Découverte ────────────────────────────────────────────────────────────────
@router.get("/ServiceProviderConfig")
@_guarded
async def spc(req: Request):
    return _resp({"schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
                  "documentationUri": "https://github.com/hassan-kane/Seydam-AI/blob/main/docs/iam.md",
                  "patch": {"supported": True}, "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
                  "filter": {"supported": True, "maxResults": MAX_COUNT}, "changePassword": {"supported": False},
                  "sort": {"supported": False}, "etag": {"supported": False},
                  "authenticationSchemes": [{"type": "oauthbearertoken", "name": "Jeton porteur",
                                             "description": "Jeton créé dans Réglages → Organisation → Provisionnement", "primary": True}],
                  "meta": {"resourceType": "ServiceProviderConfig", "location": f"{_base(req)}/ServiceProviderConfig"}})


@router.get("/ResourceTypes")
@_guarded
async def resource_types(req: Request):
    base = _base(req)
    rts = [{"schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"], "id": "User", "name": "User", "endpoint": "/Users",
            "schema": U_SCHEMA, "schemaExtensions": [{"schema": ENT_SCHEMA, "required": False}],
            "meta": {"resourceType": "ResourceType", "location": f"{base}/ResourceTypes/User"}},
           {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"], "id": "Group", "name": "Group", "endpoint": "/Groups",
            "schema": G_SCHEMA, "meta": {"resourceType": "ResourceType", "location": f"{base}/ResourceTypes/Group"}}]
    return _resp({"schemas": [LIST], "totalResults": len(rts), "startIndex": 1, "itemsPerPage": len(rts), "Resources": rts})


def _attr(name, typ="string", multi=False, required=False, sub=None, uniq="none", mut="readWrite"):
    a = {"name": name, "type": typ, "multiValued": multi, "required": required, "caseExact": False, "mutability": mut,
         "returned": "default", "uniqueness": uniq}
    if sub:
        a["subAttributes"] = sub
    return a


SCHEMAS = [
    {"id": U_SCHEMA, "name": "User", "description": "Compte Seydam",
     "attributes": [_attr("userName", required=True, uniq="server"), _attr("displayName"), _attr("externalId"),
                    _attr("name", "complex", sub=[_attr("formatted"), _attr("givenName"), _attr("familyName")]),
                    _attr("emails", "complex", True, sub=[_attr("value"), _attr("type"), _attr("primary", "boolean")]),
                    _attr("active", "boolean"), _attr("title"), _attr("preferredLanguage"), _attr("locale"),
                    _attr("groups", "complex", True, sub=[_attr("value", mut="readOnly"), _attr("display", mut="readOnly")], mut="readOnly")]},
    {"id": G_SCHEMA, "name": "Group", "description": "Équipe Seydam",
     "attributes": [_attr("displayName", required=True), _attr("externalId"),
                    _attr("members", "complex", True, sub=[_attr("value"), _attr("display", mut="readOnly")])]},
    {"id": ENT_SCHEMA, "name": "EnterpriseUser", "description": "Extension entreprise (conservée telle quelle)",
     "attributes": [_attr("employeeNumber"), _attr("department"), _attr("organization"),
                    _attr("manager", "complex", sub=[_attr("value"), _attr("displayName", mut="readOnly")])]},
]


@router.get("/Schemas")
@_guarded
async def schemas(req: Request):
    res = [{**s, "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"],
            "meta": {"resourceType": "Schema", "location": f"{_base(req)}/Schemas/{s['id']}"}} for s in SCHEMAS]
    return _resp({"schemas": [LIST], "totalResults": len(res), "startIndex": 1, "itemsPerPage": len(res), "Resources": res})


@router.get("/Schemas/{sid}")
@_guarded
async def schema_one(req: Request, sid: str):
    s = next((x for x in SCHEMAS if x["id"] == sid), None)
    if not s:
        raise ScimError(404, "Schéma inconnu.")
    return _resp({**s, "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"]})


def install(app) -> None:
    from fastapi import HTTPException

    from . import auth_web
    app.include_router(router)

    @app.post("/api/iam/scim/tokens")
    async def scim_token_create(req: Request):
        b = await req.json()
        return {"token": create_token(b.get("name") or "Annuaire", (auth_web.current() or {}).get("id")), "tokens": public_tokens()}

    @app.delete("/api/iam/scim/tokens/{tid}")
    def scim_token_revoke(tid: str):
        if not revoke_token(tid, (auth_web.current() or {}).get("id")):
            raise HTTPException(404)
        return {"tokens": public_tokens()}

    @app.put("/api/iam/scim")
    async def scim_settings(req: Request):
        b = await req.json()
        role = iam.norm_role(b.get("defaultRole") or iam.MEMBER)
        with auth._LOCK:
            d = auth.load()
            if not iam.role_exists(d, role) or role == iam.OWNER:
                raise HTTPException(400, "Rôle par défaut inconnu ou non permis.")
            d["scim"]["defaultRole"] = role
            auth.save(d)
        return {"defaultRole": role}

    @app.exception_handler(ScimError)
    async def _scim_err(req, e: ScimError):  # noqa: ARG001
        return _error(e)
