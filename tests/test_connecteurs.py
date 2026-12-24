"""Connecteurs : connexion par compte (PKCE, usage unique, même navigateur), jetons séparés, renouvellement, retrait."""
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from seydam import auth, config, connecteurs as co, mcp

RETOUR = "https://localhost:8090/api/connecteurs/retour"


class Service:
    """Faux service : découverte, inscription, jetons, retrait."""
    def __init__(self):
        self.codes, self.renouv, self.inscrits, self.retires, self.n = {}, {}, [], [], 0
        self.meta = {"issuer": "https://auth.essai", "authorization_endpoint": "https://auth.essai/oui", "token_endpoint": "https://auth.essai/jeton", "registration_endpoint": "https://auth.essai/inscrire",
                     "revocation_endpoint": "https://auth.essai/retirer", "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"]}

    def __call__(self, r):
        p = r.url.path
        if "oauth-protected-resource" in p:
            return httpx.Response(200, json={"resource": "https://mcp.notion.com/mcp", "authorization_servers": ["https://auth.essai"], "scopes_supported": ["lire"]})
        if "oauth-authorization-server" in p:
            return httpx.Response(200, json=self.meta)
        if p == "/inscrire":
            self.inscrits.append(json.loads(r.content)); return httpx.Response(201, json={"client_id": "seydam-1"})
        q = {k: v[0] for k, v in parse_qs(r.content.decode()).items()}
        if p == "/retirer":
            self.retires.append(q["token"]); return httpx.Response(200)
        if q["grant_type"] == "authorization_code":
            defi = self.codes.pop(q["code"], None)
            ok = defi == base64.urlsafe_b64encode(hashlib.sha256(q["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        else:
            ok = self.renouv.pop(q["refresh_token"], False)
        if not ok:
            return httpx.Response(400, json={"error": "invalid_grant"})
        self.n += 1; self.renouv[f"r{self.n}"] = True
        return httpx.Response(200, json={"access_token": f"jeton-secret-{self.n}", "refresh_token": f"r{self.n}", "expires_in": 3600})


@pytest.fixture()
def svc(monkeypatch, tmp_path):
    h = tmp_path / "h"; h.mkdir()
    monkeypatch.setattr(config.P, "home", h)
    s = Service()
    monkeypatch.setattr(co, "_http", lambda: httpx.Client(transport=httpx.MockTransport(s)))
    co._DEMANDES.clear(); co._GERANTS.clear()
    return s


def relier(s, uid="awa", cid="notion", code="c1"):
    url, preuve = co.demarrer(uid, cid, RETOUR)
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    s.codes[code] = q["code_challenge"]
    return q, preuve


def test_parcours_et_separation_des_comptes(svc):
    q, preuve = relier(svc)
    assert q["redirect_uri"] == RETOUR and q["code_challenge_method"] == "S256" and q["resource"] == "https://mcp.notion.com/mcp" and q["scope"] == "lire"
    assert svc.inscrits[0]["client_name"] == "Seydam AI" and "awa" not in json.dumps(svc.inscrits)
    assert co.terminer(q["state"], "c1", preuve) == ("awa", "notion")
    assert co.jeton_valide("awa", "notion") == "jeton-secret-1" and co.comptes("chef") == {}
    with pytest.raises(co.ConnecteurError):
        co.jeton_valide("chef", "notion")
    v = {x["id"]: x for x in co.vue("awa")}
    assert v["notion"]["relie"] and not v["linear"]["relie"] and "jeton-secret" not in json.dumps(co.vue("awa"))
    with pytest.raises(co.ConnecteurError, match="expiré"):
        co.terminer(q["state"], "c1", preuve)               # une seule fois
    relier(svc, code="c2"); assert len(svc.inscrits) == 1    # Seydam ne s'inscrit qu'une fois


def test_autre_navigateur_autre_emetteur_refus(svc):
    q, _ = relier(svc)
    with pytest.raises(co.ConnecteurError, match="autre navigateur"):
        co.terminer(q["state"], "c1", "volée")
    q, preuve = relier(svc)
    with pytest.raises(co.ConnecteurError, match="attendu"):
        co.terminer(q["state"], "c1", preuve, iss="https://pirate.essai")
    q, preuve = relier(svc)
    with pytest.raises(co.ConnecteurError, match="autorisé"):
        co.terminer(q["state"], "", preuve)
    assert co.comptes("awa") == {}


def test_service_peu_sur_refuse(svc):
    svc.meta["code_challenge_methods_supported"] = ["plain"]
    with pytest.raises(co.ConnecteurError, match="assez sûre"):
        co.demarrer("awa", "notion", RETOUR)
    svc.meta.update(code_challenge_methods_supported=["S256"], token_endpoint="http://auth.essai/jeton")
    with pytest.raises(co.ConnecteurError, match="non sécurisée"):
        co.demarrer("awa", "notion", RETOUR)


def test_renouvellement_et_retrait(svc):
    q, preuve = relier(svc); co.terminer(q["state"], "c1", preuve)
    co._garder("awa", "notion", expire=time.time() - 5)
    assert co.jeton_valide("awa", "notion") == "jeton-secret-2" and co.comptes("awa")["notion"]["renouveler"] == "r2"
    assert co.jeton_valide("awa", "notion", forcer="jeton-secret-1") == "jeton-secret-2"      # déjà renouvelé entre-temps
    svc.renouv.clear(); co._garder("awa", "notion", expire=time.time() - 5)
    with pytest.raises(co.ConnecteurRefus):
        co.jeton_valide("awa", "notion")
    assert co.vue("awa")[3]["arefaire"] and co.gerant("awa").tools_for("x") == []               # jamais proposé au modèle dans cet état
    assert co.retirer("awa", "notion") and svc.retires == ["r2"] and co.comptes("awa") == {}


def test_outils_personnels(svc, monkeypatch):
    co.poser_cle("awa", "github", "github_pat_" + "x" * 30)
    vus = []

    class Client:
        server_info = {}
        def __init__(self, name, entry, secret, timeout=60): self.secret = secret; vus.append(secret["headers"]["Authorization"])
        def alive(self): return True
        def close(self): pass
        def list_tools(self): return [{"name": "lire", "annotations": {"readOnlyHint": True}}, {"name": "ecrire"}]
        def call_tool(self, t, a): return {"content": [{"type": "text", "text": "voici github_pat_" + "x" * 30}]}
    monkeypatch.setattr(mcp, "connect", Client)
    g = co.gerant("awa")
    noms = [t["function"]["name"] for t in g.tools_for("")]
    assert len(noms) == 2 and all(n.startswith("mcp__compte-github__") for n in noms) and vus == ["Bearer github_pat_" + "x" * 30]
    assert co.pour(noms[0], "awa") is g and co.pour(noms[0], "chef") is not g and co.pour("mcp__autre__x", "awa") is mcp.MANAGER
    assert co.gerant("chef").tools_for("") == [] and "inconnu" in co.pour(noms[0], "chef").call(noms[0], {})[0]
    assert all(g.needs_approval(n) for n in noms)
    co.regler("awa", "github", accord="read")
    assert [g.needs_approval(n) for n in noms] == [False, True]        # lire sans demander, écrire avec accord
    assert "github_pat" not in g.call(noms[0], {})[0]                    # la clé ne ressort jamais
    co.regler("awa", "github", outil="ecrire", outil_actif=False); assert len(g.tools_for("")) == 1
    co.regler("awa", "github", actif=False); assert g.tools_for("") == []
    with pytest.raises(mcp.MCPError):
        mcp.save_server("compte-github", {"url": "https://x.y"})


@pytest.mark.parametrize("cle", ["", "courte", "a b" * 20, "é" * 40])
def test_cle_mal_formee(svc, cle):
    with pytest.raises(co.ConnecteurError):
        co.poser_cle("awa", "github", cle)


def test_routes(svc, monkeypatch):
    from fastapi.testclient import TestClient
    from seydam import server
    monkeypatch.setattr(auth, "legacy_owner", lambda: "local")
    c = TestClient(server.app, client=("127.0.0.1", 5000), base_url="https://localhost:8090")
    r = c.post("/api/connecteurs/notion/relier")
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}
    assert "HttpOnly" in r.headers["set-cookie"] and "samesite=lax" in r.headers["set-cookie"].lower() and q["redirect_uri"] == RETOUR
    svc.codes["c1"] = q["code_challenge"]
    autre = TestClient(server.app, client=("127.0.0.1", 5001), base_url="https://localhost:8090")
    assert autre.get("/api/connecteurs/retour", params={"state": "<script>", "code": "c1"}).status_code == 400
    assert c.get("/api/connecteurs/retour", params={"state": q["state"], "code": "c1"}).status_code == 200
    assert next(x for x in c.get("/api/connecteurs").json()["connecteurs"] if x["id"] == "notion")["relie"]
    assert c.post("/api/connecteurs/rien/relier").status_code == 400
    r = c.post("/api/connecteurs/notion/retirer").json()
    assert r["annule"] and not next(x for x in r["connecteurs"] if x["id"] == "notion")["relie"]


def test_conversation_partagee():
    """Un collaborateur ne se sert pas des comptes du propriétaire, et n'accorde pas une action à sa place."""
    import asyncio
    from seydam import agent, auth_web
    conv = {"id": "x", "owner": "awa"}
    assert agent._proprietaire_outils(conv) == "awa"                 # tâche programmée d'awa
    jeton = auth_web.CURRENT.set({"id": "chef", "role": "admin"})
    try:
        assert agent._proprietaire_outils(conv) == "chef"
        agent.PENDING["a1"] = {"event": asyncio.Event(), "ok": False, "always": False, "qui": "awa"}
        assert not agent.resolve_approval("a1", True) and not agent.PENDING["a1"]["ok"]
        auth_web.CURRENT.set({"id": "awa"})
        assert agent.resolve_approval("a1", True) and agent.PENDING["a1"]["ok"]
    finally:
        auth_web.CURRENT.reset(jeton); agent.PENDING.pop("a1", None)
