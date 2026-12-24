"""IAM : migration des comptes existants, rôles et permissions (RBAC), propriétaire protégé, équipes imbriquées,
modèle par utilisateur, journal d'audit filtrable et exportable, connexion unique OIDC (faux annuaire local qui signe de
vrais jetons RS256), provisionnement SCIM 2.0 (Entra ID, Okta)."""
import asyncio
import json
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401 - fixtures des comptes

PW3 = "troisieme phrase de passe solide"


# ── Migration (auth.json version 1 → 2) ───────────────────────────────────────
def _v1(home, users, policy=None):
    d = {"version": 1, "users": {}, "sessions": {}, "invites": {}, "apikeys": {}, "projects": {}, "policy": policy or {}}
    from seydam import auth
    for i, (name, role, extra) in enumerate(users):
        uid = f"id{i:02d}{name}"[:16]
        d["users"][uid] = {"id": uid, "name": name, "display": name.title(), "role": role, "pw": auth.hash_password(PW),
                           "created": 1000.0 + i, "handle": "h", "failed": 0, "lockedUntil": 0, "passkeys": [], "recovery": [],
                           "totp": None, "disabled": False, **extra}
    (home / "auth.json").write_text(json.dumps(d), encoding="utf-8")
    return d


def test_migration_v1_vers_iam_transparente(home):
    from seydam import auth, iam, store
    old = _v1(home, [("carl", "membre", {}), ("ancien", "admin", {"disabled": True}), ("alice", "admin", {}),
                     ("bob", "admin", {}), ("ivan", "invite", {})], {"memberHostAccess": True})
    conv = store.new("Avant les comptes")  # sans propriétaire
    raw = (home / "auth.json").read_text(encoding="utf-8")
    d = auth.load()
    roles = {u["name"]: u["role"] for u in d["users"].values()}
    # le premier administrateur ACTIF devient propriétaire ; les autres administrateurs restent administrateurs
    assert roles == {"carl": "membre", "ancien": "administrateur", "alice": "proprietaire", "bob": "administrateur", "ivan": "lecteur"}
    assert d["version"] == 2 and d["org"]["id"] and d["teams"] == {} and d["roles"] == {}
    # sauvegarde de l'ancien fichier, intacte ; le nouveau est écrit une seule fois
    assert (home / "auth.json.avant-iam.bak").read_text(encoding="utf-8") == raw
    assert json.loads((home / "auth.json").read_text(encoding="utf-8"))["version"] == 2
    # rien d'autre ne change : mots de passe, sessions, connexion
    assert auth.login_password("alice", PW)["user"]["role"] == "proprietaire"
    assert all(u["pw"] == old["users"][u["id"]]["pw"] for u in d["users"].values())
    # les données d'avant les comptes restent au même compte qu'avant (le 1er administrateur, même désactivé)
    assert auth.legacy_owner() == next(u["id"] for u in d["users"].values() if u["name"] == "ancien")
    assert auth.access(conv, auth.by_name("ancien")) == "owner"
    # permissions équivalentes aux anciens droits
    a, c, i = (auth.by_name(n) for n in ("alice", "carl", "ivan"))
    assert auth.permissions(a) == set(iam.ALL)
    assert auth.host_access(c)  # memberHostAccess : toujours respecté
    assert not auth.can(i, "savoirs.write") and auth.can(i, "chat.use") and not auth.host_access(i)
    # idempotent : un second chargement ne change rien, la sauvegarde n'est pas écrasée
    before = (home / "auth.json").read_text(encoding="utf-8")
    auth.load()
    assert (home / "auth.json").read_text(encoding="utf-8") == before
    assert "migration_iam" in (home / "logs" / "audit.log").read_text(encoding="utf-8")


def test_migration_et_modele_de_l_instance(home):
    """state.json n'a pas à changer : le propriétaire migré garde le modèle de l'instance comme modèle effectif."""
    from seydam import auth, config, server
    _v1(home, [("alice", "admin", {})])
    st = config.load()
    st["models"] = [{"id": "qwen3-8b", "name": "Qwen3 8B", "quant": "Q4", "path": "a.gguf", "fileBytes": 1},
                    {"id": "gemma-4b", "name": "Gemma 4B", "quant": "Q4", "path": "b.gguf", "fileBytes": 1}]
    st["active"] = "gemma-4b"
    config.save(st)
    raw = (home / "state.json").read_text(encoding="utf-8")
    a = auth.by_name("alice")
    assert a["role"] == "proprietaire" and server.user_model(config.load(), a) == "gemma-4b"
    assert (home / "state.json").read_text(encoding="utf-8") == raw


def test_premier_compte_admin_devient_proprietaire(home):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin")
    b = auth.create_user("bob", PW2, "admin")
    assert a["role"] == "proprietaire" and b["role"] == "administrateur"
    assert auth.create_user("carl", PW3, "invite")["role"] == "lecteur"


# ── Propriétaire protégé ──────────────────────────────────────────────────────
def test_proprietaire_protege(home):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "admin")
    with pytest.raises(auth.AuthError, match="propriétaire"):  # un administrateur ne touche pas au propriétaire
        auth.update_user(a["id"], b, role="membre")
    with pytest.raises(auth.AuthError):
        auth.update_user(a["id"], b, disabled=True)
    with pytest.raises(auth.AuthError):  # ni ne se nomme propriétaire
        auth.update_user(b["id"], b, role="proprietaire")
    with pytest.raises(auth.AuthError, match="dernier propriétaire"):  # le propriétaire lui-même ne peut pas partir seul
        auth.update_user(a["id"], a, role="membre")
    with pytest.raises(auth.AuthError):
        auth.update_user(a["id"], None, disabled=True)  # même le système (SCIM) : dernier propriétaire
    auth.update_user(b["id"], a, role="proprietaire")  # un propriétaire en nomme un autre…
    auth.update_user(a["id"], b, role="administrateur")  # …qui peut alors le remplacer
    assert auth.get_user(a["id"])["role"] == "administrateur" and auth.get_user(b["id"])["role"] == "proprietaire"


def test_routes_proprietaire_et_invitations(app):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "admin")
    cb = client(app, "10.1.2.4"); login(cb, "bob", PW2)
    r = cb.patch(f"/api/auth/admin/users/{a['id']}", json={"role": "membre"})
    assert r.status_code == 403 and r.json()["code"] == "auth.owner_only_role"
    assert cb.post("/api/auth/admin/invites", json={"role": "proprietaire"}).status_code == 403
    assert cb.post("/api/auth/admin/users", json={"name": "zed", "password": PW3, "role": "proprietaire"}).status_code == 403
    assert cb.post("/api/auth/admin/invites", json={"role": "lecteur"}).status_code == 200


# ── Permissions sur les routes sensibles ──────────────────────────────────────
SENSIBLES = [("get", "/api/auth/admin/users", None), ("put", "/api/settings", {"goal": "speed"}), ("get", "/api/providers", None),
             ("post", "/api/models/install", {"id": "x"}), ("post", "/api/choice", {"slot": "default", "id": None}),
             ("get", "/api/iam", None), ("post", "/api/iam/teams", {"name": "X"}), ("get", "/api/auth/admin/audit/search", None),
             ("post", "/api/mcp/import", {"text": "{}"}), ("get", "/api/terminal/shells", None), ("put", "/api/iam/oidc", {}),
             ("post", "/api/iam/scim/tokens", {"name": "x"}), ("post", "/api/docs/reindex", None)]


def test_membre_refuse_sur_les_routes_sensibles(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    cb = client(app, "10.1.2.4"); login(cb, "bob", PW2)
    for m, path, body in SENSIBLES:
        r = getattr(cb, m)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (path, r.status_code, r.text)
    st = cb.get("/api/status").json()["user"]
    assert "iam.admin" not in st["perms"] and "chat.use" in st["perms"] and not st["owner"]


def test_lecteur_ne_cree_rien(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("ivan", PW2, "lecteur")
    c = client(app, "10.1.2.4"); login(c, "ivan", PW2)
    assert c.post("/api/collections", json={"name": "x"}).status_code == 403
    assert c.post("/api/skills", json={"name": "x"}).status_code == 403
    assert c.get("/api/mcp").status_code == 403  # outils connectés : pas même la liste
    assert c.post("/api/model", json={"id": "x"}).status_code == 403  # modeles.choose
    assert c.get("/api/conversations").status_code == 200


def test_role_personnalise_equipes_imbriquees(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre"); auth.create_user("carl", PW3, "lecteur")
    ca = client(app); login(ca, "alice", PW)
    cb = client(app, "10.1.2.4"); login(cb, "bob", PW2)
    assert cb.get("/api/auth/admin/audit/search").status_code == 403
    # rôle personnalisé « Auditeur » : lecture du journal seulement
    r = ca.post("/api/iam/roles", json={"name": "Auditeur", "perms": ["chat.use", "audit.read"]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert ca.post("/api/iam/roles", json={"name": "X", "perms": ["inexistante"]}).status_code == 400
    # équipe parente « Direction » donnant ce rôle, sous-équipe « Sécurité » dont bob est membre : héritage
    top = ca.post("/api/iam/teams", json={"name": "Direction", "roles": [rid]}).json()
    sub = ca.post("/api/iam/teams", json={"name": "Sécurité", "parent": top["id"], "members": [b["id"]]}).json()
    assert ca.put(f"/api/iam/teams/{top['id']}", json={"parent": sub["id"]}).status_code == 400  # pas de cycle
    assert ca.post("/api/iam/teams", json={"name": "Z", "roles": ["proprietaire"]}).status_code == 400  # jamais via une équipe
    assert cb.get("/api/auth/admin/audit/search").status_code == 200
    assert cb.get("/api/auth/admin/users").status_code == 403  # rien de plus
    assert "audit.read" in cb.get("/api/status").json()["user"]["perms"]
    # permission donnée directement au compte, puis retirée
    ca.patch(f"/api/auth/admin/users/{b['id']}", json={"perms": ["fournisseurs.admin"]})
    assert cb.get("/api/providers").status_code == 200
    ca.patch(f"/api/auth/admin/users/{b['id']}", json={"perms": []})
    assert cb.get("/api/providers").status_code == 403
    # rôle encore utilisé par une équipe : supprimé proprement ; par un compte : refus
    carl = auth.by_name("carl")
    ca.patch(f"/api/auth/admin/users/{carl['id']}", json={"role": rid})
    assert ca.delete(f"/api/iam/roles/{rid}").status_code == 400
    ca.patch(f"/api/auth/admin/users/{carl['id']}", json={"role": "lecteur"})
    assert ca.delete(f"/api/iam/roles/{rid}").status_code == 200
    assert cb.get("/api/auth/admin/audit/search").status_code == 403
    # suppression d'une équipe parente : la sous-équipe remonte
    assert ca.delete(f"/api/iam/teams/{top['id']}").status_code == 200
    assert auth.load()["teams"][sub["id"]]["parent"] is None
    o = ca.get("/api/iam").json()
    assert {r["id"] for r in o["roles"]} >= {"proprietaire", "administrateur", "membre", "lecteur"} and o["permissions"]
    assert "pw" not in json.dumps(o["users"]) and "hash" not in json.dumps(o)


def test_journal_audit_filtre_et_export(app):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    ca = client(app); login(ca, "alice", PW)
    client(app, "10.9.9.9").post("/api/auth/login", json={"name": "bob", "password": "mauvais mot de passe"})
    ca.post("/api/iam/teams", json={"name": "=HYPERLINK(\"http://x\")"})
    rows = ca.get("/api/auth/admin/audit/search", params={"event": "connexion_echec"}).json()
    assert rows and all(r["event"] == "connexion_echec" for r in rows)
    mine = ca.get("/api/auth/admin/audit/search", params={"user": a["id"]}).json()
    assert mine and all(r.get("user") == a["id"] or r.get("target") == a["id"] for r in mine)
    assert ca.get("/api/auth/admin/audit/search", params={"since": time.time() + 100}).json() == []
    csv = ca.get("/api/auth/admin/audit/search", params={"format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv") and "attachment" in csv.headers["content-disposition"]
    assert "connexion_echec" in csv.text and ",=HYPERLINK" not in csv.text  # pas d'injection de formule
    js = ca.get("/api/auth/admin/audit/search", params={"format": "download"})
    assert "attachment" in js.headers["content-disposition"] and isinstance(js.json(), list)
    assert PW not in csv.text and PW2 not in csv.text


# ── Modèle par utilisateur ────────────────────────────────────────────────────
@pytest.fixture()
def models(home):
    from seydam import config
    st = config.load()
    st["models"] = [{"id": "qwen3-8b", "name": "Qwen3 8B", "quant": "Q4", "path": "a.gguf", "fileBytes": 1},
                    {"id": "gemma-4b", "name": "Gemma 4B", "quant": "Q4", "path": "b.gguf", "fileBytes": 1}]
    st["active"] = "qwen3-8b"
    st.setdefault("providers", {})["allowExternal"] = True
    st["providers"]["servers"] = [
        {"id": "gpu", "name": "GPU", "url": "http://127.0.0.1:9/v1", "kind": "server", "enabled": True, "models": [{"id": "grand-70b"}]},
        {"id": "ext", "name": "Ext", "url": "https://api.exemple.com/v1", "kind": "external", "enabled": True, "models": [{"id": "cloud-x"}]}]
    config.save(st)
    return st


def test_modele_par_utilisateur(app, models, monkeypatch):
    from seydam import auth, providers, server
    monkeypatch.setattr(providers, "reachable", lambda st, pid: (True, None))
    monkeypatch.setattr(server.RT, "launch", lambda mid, remember=True: True)
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    ca, cb = client(app), client(app, "10.1.2.4")
    login(ca, "alice", PW); login(cb, "bob", PW2)
    assert ca.get("/api/status").json()["model"]["id"] == cb.get("/api/status").json()["model"]["id"] == "qwen3-8b"
    # bob choisit un modèle distant : alice n'est pas touchée, ni le modèle de l'instance
    assert cb.post("/api/model", json={"id": "@gpu/grand-70b"}).json()["ok"]
    assert cb.get("/api/status").json()["model"]["id"] == "@gpu/grand-70b"
    assert ca.get("/api/status").json()["model"]["id"] == "qwen3-8b"
    assert server.instance_model(server.config.load()) == "qwen3-8b"
    # choix par rôle personnel
    r = cb.put("/api/me/models", json={"code": "gemma-4b"}).json()
    assert r["choice"]["roles"]["code"]["id"] == "gemma-4b" and r["effective"] == "@gpu/grand-70b"
    assert server.user_preferred(server.config.load(), auth.get_user(b["id"]))["code"] == {"id": "gemma-4b", "manual": True}
    # modèle d'équipe : hérité tant que le compte n'a pas son propre choix
    ca.post("/api/iam/teams", json={"name": "Data", "members": [a["id"]], "models": {"default": "gemma-4b"}})
    assert ca.get("/api/status").json()["model"]["id"] == "gemma-4b"
    assert cb.get("/api/me/models").json()["choice"]["from"]["default"] == "user"
    # API externes : réservées à qui a api_externes.use (retirée via un rôle personnalisé sans cette permission)
    rid = ca.post("/api/iam/roles", json={"name": "Interne", "perms": ["chat.use", "modeles.choose"]}).json()["id"]
    ca.patch(f"/api/auth/admin/users/{b['id']}", json={"role": rid})
    login(cb, "bob", PW2)
    ids = {m["id"] for m in cb.get("/api/status").json()["models"]}
    assert "@ext/cloud-x" not in ids and "@gpu/grand-70b" in ids
    assert cb.post("/api/model", json={"id": "@ext/cloud-x"}).status_code == 403
    assert "@ext/cloud-x" in {m["id"] for m in ca.get("/api/status").json()["models"]}


def test_modeles_autorises_par_equipe(app, models):
    from seydam import auth, config, server
    auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    ca, cb = client(app), client(app, "10.1.2.4")
    login(ca, "alice", PW); login(cb, "bob", PW2)
    ca.post("/api/iam/teams", json={"name": "Stagiaires", "members": [b["id"]], "allowedModels": ["gemma-4b", "@gpu/*"]})
    ids = {m["id"] for m in cb.get("/api/status").json()["models"]}
    assert ids == {"gemma-4b", "@gpu/grand-70b"}
    # le modèle de l'instance n'est pas permis : repli sur un modèle permis
    assert server.user_model(config.load(), auth.get_user(b["id"])) == "gemma-4b"
    assert cb.post("/api/model", json={"id": "qwen3-8b"}).status_code == 403


def test_temps_partage_du_moteur_local(home, monkeypatch):
    """Deux comptes, deux modèles locaux : chacun à son tour (moteur entier le temps du chargement), sans couper l'autre."""
    from seydam import auth, config, server, store, taches
    st = config.load()
    st["models"] = [{"id": "m1", "name": "M1", "quant": "Q4", "path": "a", "fileBytes": 1},
                    {"id": "m2", "name": "M2", "quant": "Q4", "path": "b", "fileBytes": 1}]
    config.save(st)
    loaded = {"id": "m1"}
    order = []
    monkeypatch.setattr(server.RT, "loaded_local", lambda: loaded["id"])

    def launch(mid, remember=True):
        order.append(("charge", mid)); loaded["id"] = mid
        return True
    monkeypatch.setattr(server.RT, "launch", launch)
    monkeypatch.setattr(server.RT, "ctx_for", lambda mid: {"model": mid} if mid == loaded["id"] else None)

    async def agent(c, st, rt, settings):
        order.append(("début", rt["model"]))
        await asyncio.sleep(0.15)
        assert loaded["id"] == rt["model"]  # personne n'a changé le modèle pendant la réponse
        order.append(("fin", rt["model"]))
        yield {"type": "delta", "text": "ok"}
    monkeypatch.setattr(server, "_agent_events", agent)
    monkeypatch.setattr(server.agent, "make_title", lambda *a: asyncio.sleep(0, result=None))

    async def main():
        mot = taches.Moteur(lambda: 2)
        monkeypatch.setattr(taches.TACHES, "moteur", mot)
        c1, c2 = store.new("a"), store.new("b")
        for c in (c1, c2):
            c["messages"].append({"role": "user", "content": "x"}); store.save(c)

        async def run(c, base):
            t = taches.Tache(c["id"], "u")
            return [e async for e in server._reponse(c, config.load(), {}, None, "", (None, None, set()), False, t, base)]
        r1, r2 = await asyncio.gather(run(c1, "m1"), run(c2, "m2"))
        assert any(e["type"] == "model" and e["id"] == "m2" for e in r2)
        assert not any(e["type"] == "error" for e in r1 + r2)
    asyncio.run(main())
    # m1 répond d'abord, m2 n'est chargé qu'une fois m1 terminé
    assert order.index(("fin", "m1")) < order.index(("charge", "m2")) < order.index(("début", "m2"))


# ── OIDC ──────────────────────────────────────────────────────────────────────
@pytest.fixture()
def idp():
    from fake_oidc import FakeOIDC
    f = FakeOIDC().start()
    yield f
    f.stop()


def _sso_setup(ca, idp, **extra):
    r = ca.put("/api/iam/oidc", json={"enabled": True, "issuer": idp.issuer, "clientId": "seydam", "clientSecret": "secret-de-test", **extra})
    assert r.status_code == 200, r.text
    assert "secret-de-test" not in r.text and r.json()["hasSecret"]
    return r.json()


def _sso_login(app, idp, ip="10.7.7.7", next_="/"):
    """Parcours navigateur : /start → annuaire → /callback. Renvoie la réponse du retour (et le client)."""
    c = client(app, ip)
    r = c.get("/api/auth/oidc/start", params={"next": next_})
    assert r.status_code == 303, r.text
    loc = r.headers["location"]
    assert loc.startswith(idp.issuer + "/authorize?")
    q = {k: v[0] for k, v in parse_qs(urlsplit(loc).query).items()}
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 43 and q["nonce"] and q["state"]
    code = idp.issue_code(q)  # l'utilisateur s'est authentifié chez l'annuaire
    r = c.get("/api/auth/oidc/callback", params={"code": code, "state": q["state"]})
    return r, c


def test_oidc_bout_en_bout_creation_et_groupes(app, idp):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    ca = client(app); login(ca, "alice", PW)
    team = ca.post("/api/iam/teams", json={"name": "Ingénierie"}).json()
    _sso_setup(ca, idp, groupMap=[{"group": "seydam-ingenieurs", "teams": [team["id"]], "role": "membre"}], defaultRole="lecteur")
    assert client(app).get("/api/auth/state").json()["sso"]["enabled"]
    r, c = _sso_login(app, idp, next_="/?x=1")
    assert r.status_code == 303 and r.headers["location"] == "/?x=1", r.headers.get("location")
    assert "seydam_session=" in r.headers.get("set-cookie", "")
    me = c.get("/api/auth/me").json()["user"]
    assert me["role"] == "membre" and me["sso"] and me["source"] == "oidc" and team["id"] in me["teams"]
    assert me["name"] == "jeanne.martin"
    tr = idp.token_requests[-1]
    assert tr["auth"].startswith("Basic ") and tr["form"]["code_verifier"]  # secret jamais dans l'URL, PKCE envoyé
    # seconde connexion : même compte (lien émetteur + sub), groupes resynchronisés (retirée du groupe → de l'équipe)
    idp.user["groups"] = []
    r, c2 = _sso_login(app, idp)
    assert r.status_code == 303
    assert c2.get("/api/auth/me").json()["user"]["id"] == me["id"] and len(auth.users()) == 2
    assert team["id"] not in c2.get("/api/auth/me").json()["user"]["teams"]
    log = Path(auth.P.logs / "audit.log").read_text(encoding="utf-8")
    assert "sso_connexion" in log and "secret-de-test" not in log


@pytest.mark.parametrize("tamper,code", [("signature", "signature"), ("expired", "expired"), ("nonce", "nonce"), ("aud", "audience"),
                                         ("none", "signature"), ("hs256", "signature"), ("iss", "issuer"), ("future", "clock")])
def test_oidc_rejette_les_mauvais_jetons(app, idp, tamper, code):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    ca = client(app); login(ca, "alice", PW)
    _sso_setup(ca, idp)
    idp.tamper = tamper
    r, c = _sso_login(app, idp)
    assert r.status_code == 303 and r.headers["location"] == f"/login#sso_error={code}"
    assert "seydam_session=" not in r.headers.get("set-cookie", "") and len(auth.users()) == 1


def test_oidc_state_et_cookie(app, idp):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    ca = client(app); login(ca, "alice", PW)
    _sso_setup(ca, idp)
    c = client(app, "10.7.7.7")
    loc = c.get("/api/auth/oidc/start").headers["location"]
    q = {k: v[0] for k, v in parse_qs(urlsplit(loc).query).items()}
    code = idp.issue_code(q)
    other = client(app, "10.8.8.8")  # autre navigateur (sans le cookie) : refus, contre la fixation de session
    r = other.get("/api/auth/oidc/callback", params={"code": code, "state": q["state"]})
    assert r.headers["location"] == "/login#sso_error=state"
    r = c.get("/api/auth/oidc/callback", params={"code": code, "state": q["state"]})  # state déjà consommé
    assert r.headers["location"] == "/login#sso_error=state"
    r = c.get("/api/auth/oidc/callback", params={"error": "access_denied", "state": "x"})
    assert r.headers["location"] == "/login#sso_error=denied"


def test_oidc_sans_creation_et_sso_obligatoire(app, idp):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    ca = client(app); login(ca, "alice", PW)
    _sso_setup(ca, idp, jit=False)
    r, _ = _sso_login(app, idp)
    assert r.headers["location"] == "/login#sso_error=no_account" and len(auth.users()) == 2
    ca.put("/api/iam/oidc", json={"enforce": True})
    r = client(app, "10.3.3.3").post("/api/auth/login", json={"name": "bob", "password": PW2})
    assert r.status_code == 403  # connexion unique obligatoire…
    assert client(app, "10.3.3.4").post("/api/auth/login", json={"name": "alice", "password": PW}).status_code == 200  # …sauf secours du propriétaire
    assert ca.put("/api/iam/oidc", json={"issuer": "http://annuaire.exemple.com"}).status_code == 400  # HTTPS obligatoire hors local


def test_verification_jeton_unitaire(idp):
    """Verificateur seul : signature, audience multiple + azp, tolérance d'horloge."""
    from fake_oidc import sign
    from seydam import oidc
    now = int(time.time())
    base = {"iss": idp.issuer, "aud": "seydam", "sub": "s", "iat": now, "exp": now + 60, "nonce": "n"}
    ok = oidc.verify_id_token(sign(base, idp.key), idp.issuer, "seydam", idp.issuer + "/jwks", "n")
    assert ok["sub"] == "s"
    with pytest.raises(oidc.OidcError):
        oidc.verify_id_token(sign({**base, "aud": ["seydam", "autre"], "azp": "autre"}, idp.key), idp.issuer, "seydam", idp.issuer + "/jwks", "n")
    # 100 s d'écart d'horloge : accepté avec la tolérance par défaut (120 s), refusé sans tolérance
    late = {**base, "exp": now - 100}
    assert oidc.verify_id_token(sign(late, idp.key), idp.issuer, "seydam", idp.issuer + "/jwks", "n", skew=120)
    with pytest.raises(oidc.OidcError):
        oidc.verify_id_token(sign(late, idp.key), idp.issuer, "seydam", idp.issuer + "/jwks", "n", skew=0)
    with pytest.raises(oidc.OidcError):  # clé inconnue
        oidc.verify_id_token(sign(base, idp.key, kid="autre"), idp.issuer, "seydam", idp.issuer + "/jwks", "n")
    with pytest.raises(oidc.OidcError):  # jeton trafiqué après signature
        t = sign(base, idp.key).split(".")
        import base64
        t[1] = base64.urlsafe_b64encode(json.dumps({**base, "sub": "admin"}).encode()).rstrip(b"=").decode()
        oidc.verify_id_token(".".join(t), idp.issuer, "seydam", idp.issuer + "/jwks", "n")


# ── SCIM 2.0 ──────────────────────────────────────────────────────────────────
@pytest.fixture()
def scim(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    ca = client(app); login(ca, "alice", PW)
    tok = ca.post("/api/iam/scim/tokens", json={"name": "Entra"}).json()["token"]
    s = client(app, "20.1.1.1")
    s.headers.update({"Authorization": f"Bearer {tok}", "Content-Type": "application/scim+json"})
    return {"s": s, "admin": ca, "token": tok}


def test_scim_jeton_invalide(scim, app):
    from seydam import auth
    bad = client(app, "20.1.1.2")
    assert bad.get("/scim/v2/Users").status_code == 401
    r = bad.get("/scim/v2/Users", headers={"Authorization": "Bearer scim-faux"})
    assert r.status_code == 401 and r.json()["schemas"] == ["urn:ietf:params:scim:api:messages:2.0:Error"]
    # une clé d'API ou un cookie de session ne suffisent pas
    key = scim["admin"].post("/api/auth/apikeys", json={"name": "k"}).json()["key"]
    assert bad.get("/scim/v2/Users", headers={"Authorization": f"Bearer {key}"}).status_code == 401
    assert scim["admin"].get("/scim/v2/Users").status_code == 401
    # le jeton est haché au repos et révocable
    assert scim["token"] not in (auth.P.home / "auth.json").read_text(encoding="utf-8")
    tid = scim["admin"].get("/api/iam").json()["scim"][0]["id"]
    scim["admin"].delete(f"/api/iam/scim/tokens/{tid}")
    assert scim["s"].get("/scim/v2/Users").status_code == 401


def test_scim_utilisateurs_crud_entra(scim):
    s = scim["s"]
    body = {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:User", "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"],
            "externalId": "0a21f0f2-8d2a", "userName": "Jeanne.Martin@contoso.com", "active": True, "displayName": "Jeanne Martin",
            "emails": [{"primary": True, "type": "work", "value": "Jeanne.Martin@contoso.com"}],
            "name": {"formatted": "Jeanne Martin", "familyName": "Martin", "givenName": "Jeanne"},
            "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User": {"department": "R&D"}}
    r = s.post("/scim/v2/Users", json=body)
    assert r.status_code == 201, r.text
    u = r.json()
    assert r.headers["content-type"].startswith("application/scim+json") and r.headers["location"].endswith(u["id"])
    assert u["userName"] == "Jeanne.Martin@contoso.com" and u["active"] is True and u["externalId"] == "0a21f0f2-8d2a"
    assert s.post("/scim/v2/Users", json=body).status_code == 409  # unicité
    # filtres usuels d'Entra
    lst = s.get("/scim/v2/Users", params={"filter": 'userName eq "jeanne.martin@contoso.com"'}).json()
    assert lst["totalResults"] == 1 and lst["Resources"][0]["id"] == u["id"]
    assert s.get("/scim/v2/Users", params={"filter": 'externalId eq "0a21f0f2-8d2a"'}).json()["totalResults"] == 1
    assert s.get("/scim/v2/Users", params={"filter": 'userName eq "personne@contoso.com"'}).json()["totalResults"] == 0
    assert s.get("/scim/v2/Users", params={"filter": 'emails[type eq "work"].value eq "Jeanne.Martin@contoso.com"'}).json()["totalResults"] == 1
    # PATCH à la manière d'Entra : « Replace » avec majuscule, chemin avec filtre, booléen en chaîne
    ops = {"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"], "Operations": [
        {"op": "Replace", "path": "displayName", "value": "Jeanne M."},
        {"op": "Add", "path": 'emails[type eq "work"].value', "value": "jeanne@contoso.com"},
        {"op": "Replace", "path": "name.givenName", "value": "Jeannette"},
        {"op": "Add", "path": "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User:manager", "value": {"value": "m1"}}]}
    v = s.patch(f"/scim/v2/Users/{u['id']}", json=ops).json()
    assert v["displayName"] == "Jeanne M." and v["emails"][0]["value"] == "jeanne@contoso.com" and v["name"]["givenName"] == "Jeannette"
    # PUT (remplacement complet)
    v = s.put(f"/scim/v2/Users/{u['id']}", json={**body, "displayName": "J. Martin"}).json()
    assert v["displayName"] == "J. Martin"
    assert s.get("/scim/v2/Users/inconnu").status_code == 404


def test_scim_desactivation_coupe_tout(scim, app):
    from seydam import auth, server, taches
    s = scim["s"]
    u = s.post("/scim/v2/Users", json={"userName": "bob@contoso.com", "active": True}).json()
    # le compte reçoit un mot de passe (réinitialisation) pour avoir une session, une clé d'API et une tâche en cours
    auth.set_password(u["id"], PW2)
    name = auth.get_user(u["id"])["name"]
    cb = client(app, "10.4.4.4"); login(cb, name, PW2)
    key = cb.post("/api/auth/apikeys", json={"name": "k"}).json()["key"]
    stopped = []
    t = taches.Tache("c", u["id"])

    class Boucle:  # boucle d'une autre tâche : l'arrêt y est confié (thread-safe)
        def call_soon_threadsafe(self, f, *a):
            f(*a)
    t.task = type("T", (), {"get_loop": lambda self: Boucle()})()
    taches.TACHES.all[t.id] = t
    orig = taches.TACHES.arreter
    try:
        taches.TACHES.arreter = lambda x: stopped.append(x.id) or True
        r = s.patch(f"/scim/v2/Users/{u['id']}", json={"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                                                       "Operations": [{"op": "Replace", "path": "active", "value": "False"}]})
    finally:
        taches.TACHES.arreter = orig
        taches.TACHES.all.pop(t.id, None)
    assert r.status_code == 200 and r.json()["active"] is False
    assert cb.get("/api/conversations").status_code == 401  # session coupée
    assert client(app, "10.4.4.5").get("/api/conversations", headers={"Authorization": f"Bearer {key}"}).status_code == 401
    assert not any(k["uid"] == u["id"] for k in auth.load()["apikeys"].values())  # clés révoquées
    assert stopped == [t.id] and server._stop_user_tasks in auth.DISABLE_HOOKS  # tâche en cours arrêtée
    # Okta : PATCH sans chemin pour réactiver
    r = s.patch(f"/scim/v2/Users/{u['id']}", json={"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                                                   "Operations": [{"op": "replace", "value": {"active": True}}]})
    assert r.json()["active"] is True
    # suppression : désactivé, invisible pour SCIM
    assert s.delete(f"/scim/v2/Users/{u['id']}").status_code == 204
    assert s.get(f"/scim/v2/Users/{u['id']}").status_code == 404 and auth.get_user(u["id"])["disabled"]


def test_scim_dernier_proprietaire_protege(scim):
    from seydam import auth
    s = scim["s"]
    a = auth.by_name("alice")
    r = s.patch(f"/scim/v2/Users/{a['id']}", json={"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                                                   "Operations": [{"op": "replace", "path": "active", "value": False}]})
    assert r.status_code == 400 and not auth.get_user(a["id"])["disabled"]
    assert s.delete(f"/scim/v2/Users/{a['id']}").status_code == 400


def test_scim_groupes_et_pagination(scim):
    from seydam import auth
    s = scim["s"]
    ids = [s.post("/scim/v2/Users", json={"userName": f"u{i}@contoso.com"}).json()["id"] for i in range(5)]
    page = s.get("/scim/v2/Users", params={"startIndex": 2, "count": 2}).json()
    assert page["totalResults"] == 6 and page["startIndex"] == 2 and page["itemsPerPage"] == 2
    g = s.post("/scim/v2/Groups", json={"displayName": "Ventes", "externalId": "g-1", "members": [{"value": ids[0]}]})
    assert g.status_code == 201
    gid = g.json()["id"]
    assert s.post("/scim/v2/Groups", json={"displayName": "Ventes"}).status_code == 409
    # Entra : ajout, retrait par filtre ; requête de vérification d'appartenance
    s.patch(f"/scim/v2/Groups/{gid}", json={"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"], "Operations": [
        {"op": "Add", "path": "members", "value": [{"value": ids[1]}, {"value": ids[2]}]},
        {"op": "Remove", "path": f'members[value eq "{ids[0]}"]'}]})
    got = s.get(f"/scim/v2/Groups/{gid}").json()
    assert {m["value"] for m in got["members"]} == {ids[1], ids[2]}
    q = s.get("/scim/v2/Groups", params={"filter": f'id eq "{gid}" and members[value eq "{ids[1]}"]', "excludedAttributes": "members"}).json()
    assert q["totalResults"] == 1 and "members" not in q["Resources"][0]
    assert s.get("/scim/v2/Groups", params={"filter": f'id eq "{gid}" and members[value eq "{ids[0]}"]'}).json()["totalResults"] == 0
    # Okta : remplacement du nom sans chemin, remplacement de la liste
    s.patch(f"/scim/v2/Groups/{gid}", json={"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"], "Operations": [
        {"op": "replace", "value": {"id": gid, "displayName": "Ventes Europe"}},
        {"op": "replace", "path": "members", "value": [{"value": ids[3]}]}]})
    got = s.get(f"/scim/v2/Groups/{gid}").json()
    assert got["displayName"] == "Ventes Europe" and [m["value"] for m in got["members"]] == [ids[3]]
    assert s.get("/scim/v2/Groups", params={"filter": 'displayName eq "Ventes Europe"'}).json()["totalResults"] == 1
    # un groupe SCIM est une équipe Seydam
    team = auth.load()["teams"][gid]
    assert team["source"] == "scim" and team["members"] == [ids[3]]
    u = s.get(f"/scim/v2/Users/{ids[3]}").json()
    assert u["groups"][0]["value"] == gid
    assert s.delete(f"/scim/v2/Groups/{gid}").status_code == 204 and gid not in auth.load()["teams"]


def test_scim_decouverte_et_erreurs(scim):
    s = scim["s"]
    spc = s.get("/scim/v2/ServiceProviderConfig").json()
    assert spc["patch"]["supported"] and spc["filter"]["supported"] and not spc["bulk"]["supported"]
    rt = s.get("/scim/v2/ResourceTypes").json()
    assert {r["id"] for r in rt["Resources"]} == {"User", "Group"}
    sc = s.get("/scim/v2/Schemas").json()
    assert any(x["id"].endswith(":User") for x in sc["Resources"])
    r = s.get("/scim/v2/Users", params={"filter": 'userName gt "a"'})
    assert r.status_code == 400 and r.json()["scimType"] == "invalidFilter"
    r = s.patch("/scim/v2/Users/x", json={"Operations": [{"op": "move"}]})
    assert r.status_code in (400, 404)
    r = s.post("/scim/v2/Users", content=b"pas du json")
    assert r.status_code == 400 and r.json()["scimType"] == "invalidSyntax"


def test_scim_puis_connexion_oidc_lie_le_compte(scim, app, idp):
    """Compte créé par SCIM (Entra) puis première connexion par l'annuaire : même compte, pas de doublon."""
    from seydam import auth
    s = scim["s"]
    u = s.post("/scim/v2/Users", json={"userName": "jeanne.martin@exemple.fr", "displayName": "Jeanne"}).json()
    _sso_setup(scim["admin"], idp, jit=False)
    r, c = _sso_login(app, idp)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert c.get("/api/auth/me").json()["user"]["id"] == u["id"] and len(auth.users()) == 2


@pytest.mark.parametrize("route,corps", [("tree", {}), ("read", {"file": "a.txt"}), ("write", {"file": "a.txt", "content": "pris"}), ("create", {"file": "n.txt"}), ("delete", {"file": "a.txt"}),
                                         ("rename", {"file": "a.txt", "to": "b.txt"}), ("search", {"query": "secret"}), ("replace", {"query": "secret", "replace": "x"}), ("git", {}), ("git/commit", {"message": "x"})])
def test_editeur_reserve_a_qui_a_la_machine_hote(app, tmp_path_factory, route, corps):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    cb = client(app, "10.1.2.4"); login(cb, "bob", PW2)
    d = tmp_path_factory.mktemp("prive"); (d / "a.txt").write_text("secret", encoding="utf-8")
    r = cb.post(f"/api/ide/{route}", json={"path": str(d), **corps})
    assert r.status_code == 403 and "secret" not in r.text and [p.name for p in d.iterdir()] == ["a.txt"] and (d / "a.txt").read_text(encoding="utf-8") == "secret"


def test_editeur_projet_d_un_autre(app, tmp_path_factory):
    """Même avec l'accès à la machine, un projet enregistré au nom d'une autre personne suit ses partages."""
    from fastapi import HTTPException

    from seydam import auth, auth_web, ide
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    d = tmp_path_factory.mktemp("projet"); (d / "a.txt").write_text("x", encoding="utf-8")
    auth.set_project(str(d), owner=a["id"])
    jeton = auth_web.CURRENT.set({**b, "perms": ["atelier.use", "chat.use"]})
    try:
        with pytest.raises(HTTPException) as e:
            ide._ws(str(d))
        assert e.value.status_code == 403
        auth.set_project(str(d), owner=a["id"], shares={b["id"]: "read"})
        assert ide._ws(str(d), ecrire=False)
        with pytest.raises(HTTPException):
            ide._ws(str(d))
    finally:
        auth_web.CURRENT.reset(jeton)


def test_taches_programmees_chacun_les_siennes(app, tmp_path_factory, monkeypatch):
    import asyncio

    from seydam import auth, scheduler, server
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    ca = client(app, "10.1.2.3"); login(ca, "alice", PW); cb = client(app, "10.1.2.4"); login(cb, "bob", PW2)
    d = str(tmp_path_factory.mktemp("prive"))
    t = {"name": "x", "prompt": "fais", "schedule": {"type": "daily", "time": "08:00"}}
    atelier = {**t, "mode": "atelier", "workspace": d, "policy": "all"}
    r = ca.post("/api/schedule", json=atelier).json(); tid = r["id"]
    assert r["owner"] == a["id"]
    assert cb.post("/api/schedule", json=atelier).status_code == 403                       # pas d'accès à la machine
    mienne = cb.post("/api/schedule", json=t).json()
    assert mienne["owner"] == b["id"] and cb.put(f"/api/schedule/{mienne['id']}", json=atelier).status_code == 403   # ni en la modifiant
    assert [x["id"] for x in cb.get("/api/schedule").json()["tasks"]] == [mienne["id"]] and [x["id"] for x in ca.get("/api/schedule").json()["tasks"]] == [tid]
    for m, u, c in (("put", "", {"prompt": "autre"}), ("get", "/history", None), ("post", "/run", {}), ("delete", "", None)):
        assert getattr(cb, m)(f"/api/schedule/{tid}{u}", **({"json": c} if c is not None else {})).status_code == 404
    assert scheduler.get(tid)["prompt"] == "fais"
    ancienne = scheduler.create(t)     # d'avant les comptes : à qui administre
    assert ancienne["id"] in {x["id"] for x in ca.get("/api/schedule").json()["tasks"]} and cb.delete(f"/api/schedule/{ancienne['id']}").status_code == 404
    # les droits comptent aussi au moment où elle s'exécute
    monkeypatch.setitem(server.RT.info, "status", "ready")
    volee = scheduler.create(atelier, b["id"])
    assert "plus accès" in asyncio.run(server._run_scheduled(volee))["error"]
    assert "n'existe plus" in asyncio.run(server._run_scheduled({**volee, "owner": "disparu"}))["error"]
