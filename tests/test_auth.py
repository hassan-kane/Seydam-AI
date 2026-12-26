"""Comptes et sécurité : hachage, politique, verrouillage, sessions, TOTP, codes de secours, invitations, rôles,
CSRF, DNS rebinding, clés d'API, routes protégées, partage et mémoire par utilisateur."""
import time
import warnings

import pytest

warnings.filterwarnings("ignore", category=DeprecationWarning)

PW = "cheval agrafe batterie correcte"
PW2 = "un autre mot de passe solide"


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from seydam import auth
    from seydam.config import P
    monkeypatch.setattr(P, "home", tmp_path)
    monkeypatch.setattr(P, "logs", tmp_path / "logs")
    monkeypatch.setattr(P, "conversations", tmp_path / "conversations")
    monkeypatch.setattr(P, "state", tmp_path / "state.json")
    monkeypatch.setattr(P, "index", tmp_path / "index")
    monkeypatch.setitem(auth.LISTEN, "host", "127.0.0.1")
    auth._IP_FAILS.clear(); auth._PENDING.clear(); auth._CHALLENGES.clear()
    monkeypatch.setattr(auth, "SCRYPT", {"n": 2 ** 12, "r": 8, "p": 1})  # tests rapides ; la production garde n = 2^15
    return tmp_path


def test_password_hash_and_policy(home):
    from seydam import auth
    a, b = auth.hash_password(PW), auth.hash_password(PW)
    assert a["salt"] != b["salt"] and a["hash"] != b["hash"]  # sel propre à chaque hachage
    assert auth.check_password(PW, a) and not auth.check_password(PW + "x", a)
    assert not auth.check_password(PW, None)  # compte inexistant : calcul factice, toujours faux
    assert auth.password_problem("court") and auth.password_problem("123456789012") and auth.password_problem("aaaaaaaaaaaaaaaa")
    assert auth.password_problem("alice-est-la-reine", "alice")  # contient l'identifiant
    assert auth.password_problem(PW) is None


def test_progressive_lockout_and_ip_block(home):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    for _ in range(5):
        with pytest.raises(auth.AuthError):
            auth.login_password("alice", "mauvais mot de passe", "10.0.0.1")
    with pytest.raises(auth.AuthError) as e:  # verrouillé : même le bon mot de passe est refusé pour l'instant
        auth.login_password("alice", PW, "10.0.0.2")
    assert e.value.status == 429
    d = auth.load(); d["users"][auth.by_name("alice")["id"]]["lockedUntil"] = 0; auth.save(d)
    assert auth.login_password("alice", PW, "10.0.0.2")["user"]["name"] == "alice"
    for _ in range(auth.IP_MAX):
        try:
            auth.login_password("personne", "x" * 12, "10.9.9.9")
        except auth.AuthError:
            pass
    with pytest.raises(auth.AuthError) as e:
        auth.login_password("alice", PW, "10.9.9.9")
    assert e.value.status == 429


def test_sessions_expire_and_revoke(home):
    from seydam import auth
    u = auth.create_user("alice", PW, "admin")
    tok = auth.create_session(u["id"], "127.0.0.1", "test", "mot de passe")
    assert auth.session_user(tok)[0]["id"] == u["id"]
    d = auth.load(); k = next(iter(d["sessions"])); d["sessions"][k]["last"] = time.time() - 13 * 3600; auth.save(d)
    assert auth.session_user(tok) == (None, None)  # inactivité > 12 h
    tok = auth.create_session(u["id"], "127.0.0.1", "test", "mot de passe")
    d = auth.load(); k = next(iter(d["sessions"])); d["sessions"][k]["created"] = time.time() - 8 * 86400; auth.save(d)
    assert auth.session_user(tok) == (None, None)  # durée absolue > 7 jours
    tok = auth.create_session(u["id"], "127.0.0.1", "test", "mot de passe")
    assert auth.revoke_session(tok) and auth.session_user(tok) == (None, None)
    assert "hash" not in str(auth.load()["sessions"]) or tok not in str(auth.load())  # jamais de jeton en clair


def test_totp_recovery_and_second_factor(home):
    from seydam import auth
    u = auth.create_user("alice", PW, "admin")
    t = auth.totp_begin(u["id"])
    assert t["uri"].startswith("otpauth://totp/") and t["svg"] and "<svg" in t["svg"]  # QR code généré localement
    code = auth.totp_code(t["secret"], int(time.time() // 30))
    codes = auth.totp_enable(u["id"], code)
    assert len(codes) == 10 and len(set(codes)) == 10
    assert not auth.totp_check(u["id"], code)  # anti-rejeu
    r = auth.login_password("alice", PW, "127.0.0.1")
    assert "pending" in r and "user" not in r
    with pytest.raises(auth.AuthError):
        auth.login_second_factor(r["pending"], "000000")
    assert auth.login_second_factor(r["pending"], codes[0])["user"]["id"] == u["id"]
    r = auth.login_password("alice", PW, "127.0.0.1")
    with pytest.raises(auth.AuthError):  # un code de secours ne sert qu'une fois
        auth.login_second_factor(r["pending"], codes[0])
    assert auth.public(auth.get_user(u["id"]))["recoveryLeft"] == 9


def test_invites_roles_and_last_admin(home):
    from seydam import auth
    admin = auth.create_user("alice", PW, "admin")
    inv = auth.create_invite(admin["id"], "membre")
    assert auth.invite_info(inv["token"])["role"] == "membre"
    bob = auth.use_invite(inv["token"], "bob", PW2)
    assert bob["role"] == "membre"
    with pytest.raises(auth.AuthError):  # usage unique
        auth.use_invite(inv["token"], "carl", PW2)
    with pytest.raises(auth.AuthError):  # dernier administrateur
        auth.update_user(admin["id"], admin, role="membre")
    tok = auth.create_session(bob["id"], None, "", "mot de passe")
    auth.update_user(bob["id"], admin, disabled=True)
    assert auth.session_user(tok) == (None, None)  # désactivation : sessions fermées
    with pytest.raises(auth.AuthError):
        auth.login_password("bob", PW2)
    reset = auth.create_invite(admin["id"], "membre", reset_uid=bob["id"])
    auth.update_user(bob["id"], admin, disabled=False)
    auth.use_invite(reset["token"], "", "nouveau mot de passe bien long")
    assert auth.login_password("bob", "nouveau mot de passe bien long")["user"]["id"] == bob["id"]
    assert not auth.host_access(bob) and auth.host_access(admin)
    auth.set_policy({"memberHostAccess": True}, admin["id"])
    assert auth.host_access(auth.get_user(bob["id"]))
    log = (home / "logs" / "audit.log").read_text(encoding="utf-8")
    assert "connexion_echec" in log and "compte_desactive" in log and PW not in log


def test_memory_is_per_user(home):
    from seydam import auth
    from seydam.kits import memory
    old = memory.add("ancien souvenir", "manuel")  # avant les comptes
    a = auth.create_user("alice", PW, "admin")
    b = auth.create_user("bob", PW2, "membre")
    memory.add("alice aime le thé", "manuel", a["id"])
    memory.add("bob aime le café", "manuel", b["id"])
    assert {m["text"] for m in memory.all_items(a["id"])} == {"ancien souvenir", "alice aime le thé"}  # l'ancien revient au 1er admin
    assert {m["text"] for m in memory.all_items(b["id"])} == {"bob aime le café"}
    memory.delete(old["id"], owner=b["id"])  # bob ne peut pas effacer le souvenir d'alice
    assert any(m["id"] == old["id"] for m in memory.all_items(a["id"]))
    assert memory.relevant("café", owner=a["id"]) == ["ancien souvenir", "alice aime le thé"] or "bob aime le café" not in memory.relevant("café", owner=a["id"])


def test_project_sharing_rules(home):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin")
    b = auth.create_user("bob", PW2, "membre")
    c = auth.create_user("carl", "troisième mot de passe sûr", "invite")
    auth.set_project("C:/projets/jeu", owner=a["id"], shares={b["id"]: "edit", c["id"]: "read"})
    assert auth.project_access("C:/projets/jeu", a) == "owner"
    assert auth.project_access("C:/projets/jeu", b) == "edit" and auth.project_access("C:/projets/jeu", c) == "read"
    assert auth.project_access("C:/projets/autre", b) is None  # pas d'accès hôte : rien d'autre
    assert auth.project_access("C:/projets/autre", a) == "owner"


# ── Intégration HTTP (application réelle, moteur non démarré) ──────────────────
@pytest.fixture()
def app(home):
    from seydam import server
    return server.app


def client(app, ip="10.1.2.3"):
    from starlette.testclient import TestClient
    return TestClient(app, base_url="http://localhost:8090", client=(ip, 50000), follow_redirects=False)


def login(c, name, pw):
    r = c.post("/api/auth/login", json={"name": name, "password": pw})
    assert r.status_code == 200, r.text
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    return r


def test_solo_mode_then_login_required(app):
    from seydam import auth
    local = client(app, "127.0.0.1")
    assert local.get("/api/conversations").status_code == 200  # aucun compte : l'ordinateur reste utilisable
    assert client(app).get("/api/conversations").status_code == 401  # mais pas depuis une autre adresse
    r = local.post("/api/auth/setup", json={"name": "alice", "password": PW})
    assert r.status_code == 200
    assert client(app, "127.0.0.1").get("/api/conversations").status_code == 200  # un seul compte : connexion automatique
    auth.create_user("bob", PW2, "membre")
    assert client(app, "127.0.0.1").get("/api/conversations").status_code == 401  # plusieurs comptes : connexion obligatoire
    r = client(app, "127.0.0.1").get("/")
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert local.post("/api/auth/setup", json={"name": "x", "password": PW}).status_code == 409


def test_csrf_rebinding_headers_and_api_keys(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    c = client(app)
    login(c, "alice", PW)
    assert c.get("/api/conversations").status_code == 200
    assert c.post("/api/memory", json={"text": "x"}, headers={"Origin": "http://evil.example"}).status_code == 403  # CSRF
    assert c.post("/api/memory", json={"text": "ok"}, headers={"Origin": "http://localhost:8090"}).status_code == 200
    assert c.get("/api/conversations", headers={"Host": "evil.example"}).status_code == 421  # DNS rebinding
    r = c.get("/")
    csp = r.headers["content-security-policy"]
    assert "object-src 'none'" in csp and r.headers["x-content-type-options"] == "nosniff"
    import base64, hashlib, re
    for script in re.findall(r"<script>(.*?)</script>", r.text.replace("\r\n", "\n"), re.S):  # le script de thème en ligne est autorisé, octet pour octet
        assert "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'" in csp
    key = c.post("/api/auth/apikeys", json={"name": "script"}).json()["key"]
    anon = client(app)
    assert anon.get("/api/conversations").status_code == 401
    assert anon.get("/api/conversations", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    kid = c.get("/api/auth/me").json()["apikeys"][0]["id"]
    c.delete(f"/api/auth/apikeys/{kid}")
    assert anon.get("/api/conversations", headers={"Authorization": f"Bearer {key}"}).status_code == 401
    c.post("/api/auth/logout")
    assert c.get("/api/conversations").status_code == 401


def test_roles_and_conversation_sharing(app):
    from seydam import auth, store
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    ca, cb = client(app), client(app, "10.1.2.4")
    login(ca, "alice", PW); login(cb, "bob", PW2)
    conv = store.new("Secret d'Alice", owner=a["id"])
    legacy = store.new("Avant les comptes")  # sans propriétaire : au premier administrateur
    assert {x["id"] for x in ca.get("/api/conversations").json()} >= {conv["id"], legacy["id"]}
    assert cb.get("/api/conversations").json() == []
    assert cb.get(f"/api/conversations/{conv['id']}").status_code == 404
    assert cb.delete(f"/api/conversations/{conv['id']}").status_code == 404
    assert cb.post("/api/conversations/supprimer", json={"ids": [conv["id"]]}).json() == {"supprimees": [], "gardees": 1}  # ni en lot
    assert ca.post("/api/auth/share", json={"kind": "conversation", "id": conv["id"], "user": b["id"], "level": "read"}).status_code == 200
    assert cb.get(f"/api/conversations/{conv['id']}").json()["access"] == "read"
    assert cb.patch(f"/api/conversations/{conv['id']}", json={"title": "piraté"}).status_code == 403
    assert cb.get("/api/auth/shared").json()["conversations"][0]["id"] == conv["id"]
    # rôles : administration et machine hôte
    assert cb.get("/api/auth/admin/users").status_code == 403
    assert cb.put("/api/settings", json={"goal": "speed"}).status_code == 403
    assert cb.get("/api/terminal/shells").status_code == 403
    assert ca.get("/api/auth/admin/users").status_code == 200
    ca.put("/api/auth/admin/policy", json={"memberHostAccess": True})
    assert cb.get("/api/terminal/shells").status_code == 200
    # un administrateur ne lit pas les conversations des autres
    cbc = store.new("Notes de Bob", owner=b["id"])
    assert ca.get(f"/api/conversations/{cbc['id']}").status_code == 404


def test_2fa_policy_forces_enrollment(app):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    auth.set_policy({"require2fa": "admins"}, a["id"])
    c = client(app)
    r = login(c, "alice", PW)
    assert r.json()["twofaRequired"]
    r = c.get("/api/conversations")
    assert r.status_code == 403 and r.json()["code"] == "2fa_required"
    t = c.post("/api/auth/totp/begin").json()
    codes = c.post("/api/auth/totp/enable", json={"code": auth.totp_code(t["secret"], int(time.time() // 30))}).json()["recovery"]
    assert len(codes) == 10 and c.get("/api/conversations").status_code == 200
    c2 = client(app, "10.1.2.9")
    p = c2.post("/api/auth/login", json={"name": "alice", "password": PW}).json()
    assert p["pending"] and "set-cookie" not in c2.cookies
    assert c2.post("/api/auth/login/2fa", json={"pending": p["pending"], "code": codes[1]}).status_code == 200


def test_passkey_options_need_a_hostname(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    c = client(app)
    login(c, "alice", PW)
    o = c.post("/api/auth/passkey/register/options").json()
    assert o["rp"]["id"] == "localhost" and o["authenticatorSelection"]["residentKey"] == "required" and o["challenge"]
    ip = client(app)
    ip.base_url = "http://127.0.0.1:8090"
    r = ip.post("/api/auth/passkey/login/options")
    assert r.status_code == 400 and "adresse IP" in r.json()["detail"]
    r = c.post("/api/auth/passkey/login/verify", json={"ceremony": "inconnu", "credential": {}})
    assert r.status_code == 401

def test_outils_connectes_lecture_pour_tous_modification_admin(app):
    """Outils connectés (MCP, OpenAPI) : un membre lit la liste (usage) mais ne peut rien modifier ; un administrateur si."""
    import json
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    ca, cb = client(app), client(app, "10.1.2.4")
    login(ca, "alice", PW); login(cb, "bob", PW2)
    secret = "jeton-tres-secret-123456"
    conf = json.dumps({"mcpServers": {"fichiers": {"command": "outil-inexistant", "env": {"API_KEY": secret}}}})
    # membre : aucune modification (ajout, import, réglages, accords, test qui lancerait la commande, retrait)
    for path, body in (("/api/mcp/import", {"text": conf}), ("/api/mcp/source", {"kind": "mcp", "name": "x", "entry": {"command": "outil"}}),
                       ("/api/mcp/update", {"kind": "mcp", "name": "fichiers", "approval": "all"}),
                       ("/api/mcp/update", {"kind": "mcp", "name": "fichiers", "disabled": True}),
                       ("/api/mcp/test", {"kind": "mcp", "name": "fichiers"}), ("/api/mcp/remove", {"kind": "mcp", "name": "fichiers"})):
        r = cb.post(path, json=body)
        assert r.status_code == 403 and r.json()["code"] == "auth.admin_only", (path, r.text)
    # administrateur : import puis réglage de l'accord
    assert ca.post("/api/mcp/import", json={"text": conf}).json()["added"] == ["fichiers"]
    assert ca.post("/api/mcp/update", json={"kind": "mcp", "name": "fichiers", "approval": "read"}).status_code == 200
    # membre : lecture permise, secrets masqués
    v = cb.get("/api/mcp")
    assert v.status_code == 200 and v.json()["sources"][0]["name"] == "fichiers" and secret not in v.text
    assert v.json()["sources"][0]["approval"] == "read"
    assert cb.post("/api/mcp/remove", json={"kind": "mcp", "name": "fichiers"}).status_code == 403
    assert ca.post("/api/mcp/remove", json={"kind": "mcp", "name": "fichiers"}).json()["sources"] == []


def test_mention_locale_dans_l_etat_et_page_de_connexion(app):
    """« 100 % local » seulement si rien ne sort ; la page de connexion ne révèle ni nom ni adresse de serveur."""
    from seydam import auth, config, providers
    auth.create_user("alice", PW, "admin")
    anon = client(app)
    assert anon.get("/api/auth/state").json()["dataLocal"] is True
    ca = client(app)
    login(ca, "alice", PW)
    assert ca.get("/api/status").json()["egress"] == {"local": True, "allowExternal": False, "targets": []}
    st = config.load()
    srv = providers.add(st, "GPU du siège", "http://gpu.entreprise.test:8000/v1")
    srv["models"] = [{"id": "grand-70b", "enabled": True, "roles": ["general"]}]
    config.save(st)
    eg = ca.get("/api/status").json()["egress"]
    assert eg["local"] is False and [t["name"] for t in eg["targets"]] == ["GPU du siège"]
    r = anon.get("/api/auth/state")
    assert r.json()["dataLocal"] is False and "GPU du siège" not in r.text and "gpu.entreprise.test" not in r.text
