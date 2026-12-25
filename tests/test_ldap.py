"""Connexion avec le compte d'annuaire (LDAP) : faux annuaire en mémoire (stratégie MOCK_SYNC de ldap3) pour les comptes, les
groupes et les limites ; petit serveur sur la boucle locale pour le chiffrement, les certificats et les délais. Aucun annuaire réel."""
import datetime
import json
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, app, client, home, login  # noqa: E402,F401 - fixtures des comptes

BASE = "dc=corp,dc=test"
LECTEUR, LECTEUR_PW = f"cn=lecteur,{BASE}", "secret-du-lecteur"
MDP = "Motdepasse d'annuaire 1"
G_ING, G_CHEFS = f"cn=ingenieurs,ou=groupes,{BASE}", f"cn=chefs,ou=groupes,{BASE}"
CONF = {"enabled": True, "url": "ldaps://annuaire.corp.test", "baseDn": BASE, "userFilter": "(&(objectClass=person)(|(uid={login})(mail={login})))",
        "bindDn": LECTEUR, "bindPassword": LECTEUR_PW, "idAttribute": "entryUUID", "nameAttribute": "displayName"}


def test_sans_ldap3_rien_ne_change():
    """La bibliothèque n'est pas chargée au démarrage, et Seydam démarre sans elle."""
    code = "import sys; sys.modules['ldap3'] = None; import seydam.server, seydam.ldap as l; del sys.modules['ldap3']; import seydam.auth; print('ldap3' in sys.modules)"
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=100, cwd=Path(__file__).parents[1])
    assert r.stdout.strip().endswith("False"), r.stderr[-800:]


@pytest.fixture()
def annuaire(home, monkeypatch):
    """Faux annuaire : `entrees` est modifiable pendant le test ; `binds` garde les noms (jamais comparés aux mots de passe)."""
    ldap3 = pytest.importorskip("ldap3")
    from seydam import auth, ldap

    class A:
        entrees = {LECTEUR: {"objectClass": "account", "userPassword": LECTEUR_PW},
                   BASE: {"objectClass": "domain", "dc": "corp"}}
        panne, ouvertures, connexions = None, 0, []

        def personne(self, uid, ident=None, groupes=(), pw=MDP, **plus):
            dn = f"uid={uid},ou=gens,{BASE}"
            self.entrees[dn] = {"objectClass": ["person"], "uid": uid, "entryUUID": ident or str(uuid.uuid4()), "displayName": uid.title(),
                                "mail": f"{uid}@corp.test", "userPassword": pw, **({"memberOf": list(groupes)} if groupes else {}), **plus}
            return dn

    a = A()
    a.entrees, a.connexions = dict(A.entrees), []

    def ouvrir(c):
        a.ouvertures += 1
        if a.panne:
            raise a.panne
        conn = ldap3.Connection(ldap3.Server("faux", get_info=ldap3.NONE), client_strategy=ldap3.MOCK_SYNC, auto_referrals=False, check_names=False)
        for dn, at in a.entrees.items():
            conn.strategy.add_entry(dn, dict(at))
        conn.open()
        a.connexions.append(conn)
        return conn
    monkeypatch.setattr(ldap, "_ouvrir", ouvrir)
    ldap._ESSAIS.clear()
    auth.create_user("alice", PW, "admin")
    a.regler = lambda **k: ldap.set_config({**CONF, **k}, None)
    return a


def entrer(app, nom, pw=MDP, ip="10.1.2.3"):
    c = client(app, ip)
    return c, c.post("/api/auth/ldap/login", json={"name": nom, "password": pw})


def test_connexion_creation_puis_lien_stable(app, annuaire, home):
    from seydam import auth
    dn = annuaire.personne("bob")
    assert entrer(app, "bob")[1].status_code == 403   # désactivé par défaut
    assert annuaire.ouvertures == 0
    annuaire.regler()
    c, r = entrer(app, "CORP\\bob")
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert (u["name"], u["role"], u["source"], u["sso"], u["localLogin"], u["email"]) == ("bob", "membre", "ldap", True, False, "bob@corp.test")
    assert c.get("/api/conversations").status_code == 200
    # renommé dans l'annuaire : même personne, même compte
    e = annuaire.entrees.pop(dn)
    annuaire.personne("robert", e["entryUUID"])
    assert entrer(app, "robert")[1].json()["user"]["id"] == u["id"]
    # une autre personne reprend l'ancien identifiant : jamais le même compte
    annuaire.personne("bob")
    autre = entrer(app, "bob")[1].json()["user"]
    assert autre["id"] != u["id"] and autre["name"] == "bob2"
    # rien de secret dans les fichiers ni le journal
    for f in home.rglob("*"):
        if f.is_file():
            t = f.read_text(encoding="utf-8", errors="ignore")
            assert MDP not in t and (f.name == "ldap-secrets.json" or LECTEUR_PW not in t), f
    assert len([x for x in auth.users() if x.get("ldap")]) == 2


def test_ne_prend_jamais_un_compte_local(app, annuaire):
    from seydam import auth
    local = auth.create_user("carl", PW, "membre", email="carl@corp.test")
    annuaire.personne("carl")
    annuaire.personne("alice")
    annuaire.regler()
    for nom in ("carl", "alice"):
        u = entrer(app, nom)[1].json()["user"]
        assert u["name"] == nom + "2" and u["role"] == "membre"
    assert not auth.get_user(local["id"]).get("ldap") and auth.by_name("alice")["role"] == "proprietaire"
    login(client(app), "carl", PW)


def test_compte_provisionne_lie_par_identifiant_stable_seulement(app, annuaire):
    from seydam import auth
    annuaire.personne("dora", "0f8fad5b-d9cb-469f-a165-70867728950e")
    annuaire.personne("emma")
    annuaire.regler()
    for nom, ext in (("dora", "0F8FAD5B-D9CB-469F-A165-70867728950E"), ("emma", "autre")):
        auth.create_user(nom, None, "lecteur", source="scim", email=nom + "@corp.test", extra={"scim": {"userName": nom, "externalId": ext}})
    assert entrer(app, "dora")[1].json()["user"]["id"] == auth.by_name("dora")["id"]
    assert entrer(app, "emma")[1].json()["user"]["name"] == "emma2"


@pytest.mark.parametrize("pw", ["", "\u00ad", "\u2060\ufeff", "\0", None, 12, "faux"])
def test_mot_de_passe_vide_ou_faux(app, annuaire, pw):
    annuaire.personne("bob")
    annuaire.regler()
    r = entrer(app, "bob", pw)[1]
    assert r.status_code == 401 and r.json()["code"] == "auth.bad_credentials"
    if pw != "faux":
        assert annuaire.ouvertures == 0   # rien n'est même demandé à l'annuaire


@pytest.mark.parametrize("nom", ["*", "bo*", "bob)(uid=*", "*)(objectClass=*", "bob\0", "bob,ou=gens", "", "x" * 300])
def test_injection_dans_le_filtre(app, annuaire, nom):
    annuaire.personne("bob")
    annuaire.regler()
    assert entrer(app, nom)[1].status_code == 401


def test_echappement_dn_et_groupes(home):
    pytest.importorskip("ldap3")
    from seydam import ldap
    assert ldap._sur_place("uid={login},ou=gens", "a,ou=chefs+b=c") == "uid=a\\,ou\\=chefs\\+b\\=c,ou=gens"
    assert ldap._sur_place("{login}@corp.test", "bob") == "bob@corp.test"
    assert ldap._dn("CN=Durand\\, Zo\\C3\\A9 , OU=Paris") == ldap._dn("cn=durand\\2C zoé,ou=paris") and ldap._dn("ingenieurs") is None
    c = {"groupMap": [{"group": g} for g in ("CN=Chefs, OU=Groupes,DC=corp,DC=test", "ingenieurs", "cn=chefs,ou=autres,dc=corp,dc=test")]}
    assert ldap._regles([G_ING, G_CHEFS], c) == ["CN=Chefs, OU=Groupes,DC=corp,DC=test", "ingenieurs"]
    g = uuid.uuid4()
    assert ldap._identifiant_stable("objectGUID", g.bytes_le) == str(g)


def test_groupes_equipes_roles_et_retrait(app, annuaire):
    from seydam import auth, iam, ldap
    with auth._LOCK:
        d = auth.load(); t = iam.save_team(d, None, "Ingénierie")["id"]; auth.save(d)
    dn = annuaire.personne("bob", groupes=[G_ING, G_CHEFS])
    with pytest.raises(iam.IamError):
        annuaire.regler(groupMap=[{"group": G_CHEFS, "role": "proprietaire"}])
    with pytest.raises(iam.IamError):
        annuaire.regler(defaultRole="proprietaire")
    annuaire.regler(groupMap=[{"group": G_CHEFS, "role": "administrateur"}, {"group": "ingenieurs", "teams": [t]}], defaultRole="lecteur")
    u = entrer(app, "bob")[1].json()["user"]
    assert u["role"] == "administrateur" and u["teams"] == [t] and not u["owner"]
    # même un fichier modifié à la main ne fait pas d'un groupe un propriétaire
    with auth._LOCK:
        d = auth.load(); d["ldap"]["groupMap"][0]["role"] = "proprietaire"; auth.save(d)
    assert entrer(app, "bob")[1].json()["user"]["role"] != "proprietaire"
    annuaire.regler(groupMap=[{"group": G_CHEFS, "role": "administrateur"}, {"group": "ingenieurs", "teams": [t]}], defaultRole="lecteur")
    assert entrer(app, "bob")[1].json()["user"]["role"] == "administrateur"
    # sorti des groupes : rôle et équipe retirés
    annuaire.entrees[dn].pop("memberOf")
    u = entrer(app, "bob")[1].json()["user"]
    assert u["role"] == "lecteur" and u["teams"] == []
    # rôle donné à la main par un administrateur : respecté
    auth.update_user(u["id"], None, role="membre")
    assert entrer(app, "bob")[1].json()["user"]["role"] == "membre"


def test_groupes_par_recherche(app, annuaire):
    dn = annuaire.personne("bob")
    annuaire.entrees[G_CHEFS] = {"objectClass": "groupOfNames", "cn": "chefs", "member": [dn]}
    annuaire.regler(groupFilter="(&(objectClass=groupOfNames)(member={dn}))", groupMap=[{"group": G_CHEFS, "role": "lecteur"}])
    assert entrer(app, "bob")[1].json()["user"]["role"] == "lecteur"


def test_desactive_ou_retire_acces_refuse(app, annuaire):
    from seydam import auth
    dn = annuaire.personne("bob")
    annuaire.regler()
    c, r = entrer(app, "bob")
    uid = r.json()["user"]["id"]
    cle = auth.create_api_key(uid, "script")
    annuaire.entrees[dn]["userAccountControl"] = "514"
    r = entrer(app, "bob")[1]
    assert r.status_code == 403 and r.json()["code"] == "auth.account_disabled"
    assert c.get("/api/conversations").status_code == 401 and auth.api_key_user(cle) is None   # sessions et clés coupées aussi
    annuaire.entrees.pop(dn)
    assert entrer(app, "bob")[1].status_code == 401
    # désactivé dans Seydam seulement
    annuaire.personne("carl")
    uid = entrer(app, "carl")[1].json()["user"]["id"]
    auth.update_user(uid, None, disabled=True)
    assert entrer(app, "carl")[1].status_code == 403


def test_pas_d_acces_local_pour_un_compte_d_annuaire(app, annuaire):
    from seydam import auth, ldap
    annuaire.personne("bob")
    annuaire.regler()
    c, r = entrer(app, "bob")
    uid = r.json()["user"]["id"]
    r = c.post("/api/auth/passkey/register/options", json={}, headers={"Origin": "http://localhost:8090"})
    assert r.status_code == 403 and r.json()["code"] == "ldap.directory_only"
    assert c.post("/api/auth/password", json={"old": MDP, "new": "une autre phrase de passe"}).json()["code"] == "ldap.password_elsewhere"
    auth.set_password(uid, PW)
    assert client(app).post("/api/auth/login", json={"name": "bob", "password": PW}).status_code == 403
    ldap.set_config({"enabled": False}, None)   # annuaire arrêté : le mot de passe donné par un administrateur sert
    login(client(app), "bob", PW)


def test_double_authentification_exigee(app, annuaire):
    from seydam import auth
    annuaire.personne("bob")
    annuaire.regler()
    auth.set_policy({"require2fa": "all"}, "x")
    c, r = entrer(app, "bob")
    assert r.json()["twofaRequired"] is True and c.get("/api/conversations").status_code == 403
    uid = r.json()["user"]["id"]
    secret = auth.totp_begin(uid)["secret"]
    codes = auth.totp_enable(uid, auth.totp_code(secret, int(time.time() // 30)))
    c, r = entrer(app, "bob")
    assert r.json()["methods"] == ["totp", "recovery"] and "set-cookie" not in r.headers
    r = c.post("/api/auth/login/2fa", json={"pending": r.json()["pending"], "code": codes[0]})
    assert r.status_code == 200
    # actions sensibles : le mot de passe redemandé est celui de l'annuaire
    assert c.post("/api/auth/recovery/new", json={"password": "faux"}).status_code == 401
    assert len(c.post("/api/auth/recovery/new", json={"password": MDP}).json()["recovery"]) == 10


def test_limite_de_tentatives(app, annuaire, monkeypatch):
    from seydam import auth, ldap
    annuaire.personne("bob")
    annuaire.regler()
    # la même personne sous deux identifiants : un seul compteur
    codes = [entrer(app, n, "faux", f"10.0.0.{i}")[1].status_code for i, n in enumerate(["bob", "bob@corp.test", "bob", "bob@corp.test", "bob", "bob@corp.test"])]
    assert codes == [401] * 5 + [429]
    assert entrer(app, "bob", MDP, "10.0.9.9")[1].status_code == 429
    ldap._ESSAIS.clear()
    assert entrer(app, "bob", MDP, "10.0.9.9")[1].status_code == 200 and not ldap._ESSAIS
    # par adresse, comme pour les comptes locaux
    codes = [entrer(app, f"inconnu{i}", "faux", "10.7.7.7")[1].status_code for i in range(auth.IP_MAX + 1)]
    assert codes == [401] * auth.IP_MAX + [429]
    assert client(app, "10.7.7.7").post("/api/auth/login", json={"name": "alice", "password": PW}).status_code == 429


def test_annuaire_en_panne_comptes_locaux_intacts(app, annuaire):
    from seydam import ldap
    annuaire.regler()
    annuaire.panne = ldap.LdapError("L'annuaire ne répond pas : vérifie l'adresse, le port et le pare-feu.", 502)
    for _ in range(8):   # une panne ne compte pas comme un échec de la personne
        r = entrer(app, "bob")[1]
        assert r.status_code == 503 and r.json()["code"] == "ldap.login_unavailable"
    assert not ldap._ESSAIS
    login(client(app), "alice", PW)


def test_annuaire_lent_ne_bloque_pas_le_serveur(app, annuaire, monkeypatch):
    from seydam import ldap
    annuaire.regler()
    monkeypatch.setattr(ldap, "TOTAL_S", .3)
    monkeypatch.setattr(ldap, "_ouvrir", lambda c: time.sleep(1.2))
    t = time.time()
    assert entrer(app, "bob")[1].status_code == 503 and time.time() - t < 1.1
    time.sleep(1.2)
    assert ldap._EN_COURS == 0


def test_sans_creation_automatique(app, annuaire):
    annuaire.personne("bob")
    annuaire.regler(jit=False)
    r = entrer(app, "bob")[1]
    assert r.status_code == 403 and r.json()["code"] == "ldap.no_account"


def test_sans_compte_de_lecture(app, annuaire):
    from seydam import ldap
    annuaire.personne("bob")
    annuaire.regler(bindDn="", bindPassword="", userTemplate="uid={login},ou=gens," + BASE)
    assert entrer(app, "bob")[1].status_code == 200
    assert entrer(app, "bob", "faux")[1].status_code == 401
    assert ldap.tester({}) == {"ok": True, "limited": True}


@pytest.mark.parametrize("message,code", [("80090308: LdapErr: DSID-0C09, comment: AcceptSecurityContext error, data 532, v4563", "ldap.password_expired"),
                                          ("… data 533, v4563", "auth.account_disabled"), ("… data 52e, v4563", "auth.bad_credentials"),
                                          ("… data 775, v4563", "auth.bad_credentials")])
def test_raisons_active_directory(app, annuaire, monkeypatch, message, code):
    from seydam import ldap
    dn = annuaire.personne("bob")
    annuaire.regler()
    vrai = ldap._bind
    monkeypatch.setattr(ldap, "_bind", lambda conn, qui, pw: {"result": 49, "message": message} if qui.lower() == dn.lower() else vrai(conn, qui, pw))
    assert entrer(app, "bob")[1].json()["code"] == code


# ── Réglages ──────────────────────────────────────────────────────────────────
def test_reglages_reserves_et_secret_jamais_renvoye(app, annuaire, home):
    from seydam import auth, ldap
    auth.create_user("carl", PW, "membre")
    m = client(app); login(m, "carl", PW)
    for r in (m.get("/api/iam/ldap"), m.put("/api/iam/ldap", json=CONF), m.post("/api/iam/ldap/test", json={})):
        assert r.status_code == 403
    a = client(app); login(a, "alice", PW)
    r = a.put("/api/iam/ldap", json=CONF)
    assert r.status_code == 200 and r.json()["hasSecret"] and LECTEUR_PW not in r.text and LECTEUR_PW not in a.get("/api/iam/ldap").text
    assert LECTEUR_PW not in a.get("/api/iam").text and LECTEUR_PW not in (home / "auth.json").read_text(encoding="utf-8")
    assert client(app).get("/api/auth/state").json()["sso"]["ldap"] is True
    # gardé si rien ne change ; oublié si l'adresse change, pour ne jamais partir vers un autre serveur
    assert a.put("/api/iam/ldap", json={"jit": False}).json()["hasSecret"]
    r = a.put("/api/iam/ldap", json={"url": "ldaps://ailleurs.test"})
    assert r.status_code == 400 and r.json()["code"] == "ldap.reader_password"
    n = annuaire.ouvertures
    assert a.post("/api/iam/ldap/test", json={"config": {"url": "ldaps://ailleurs.test"}}).json()["code"] == "ldap.reader_password"
    assert annuaire.ouvertures == n and ldap.config()["url"] == CONF["url"]


@pytest.mark.parametrize("change,code", [
    ({"url": "ldap://annuaire.corp.test", "startTls": False}, "ldap.not_encrypted"), ({"url": "http://x"}, "ldap.bad_url"),
    ({"url": "ldaps://moi:mdp@x"}, "ldap.bad_url"), ({"url": "ldaps://x:99999"}, "ldap.bad_url"), ({"userFilter": "(uid=bob)"}, "ldap.bad_filter"),
    ({"userFilter": "(uid={login}"}, "ldap.bad_filter"), ({"idAttribute": "mail"}, "ldap.unstable_id"), ({"nameAttribute": "a b"}, "ldap.bad_attribute"),
    ({"caPem": "n'importe quoi"}, "ldap.bad_ca"), ({"baseDn": ""}, "ldap.incomplete"), ({"defaultRole": "proprietaire"}, "ldap.default_role")])
def test_reglages_refuses(app, annuaire, change, code):
    a = client(app); login(a, "alice", PW)
    r = a.put("/api/iam/ldap", json={**CONF, **change})
    assert r.status_code == 400 and r.json()["code"] == code


def test_adresse_locale_sans_chiffrement_permise(annuaire):
    assert annuaire.regler(url="ldap://127.0.0.1:3890", startTls=False)["enabled"]


def test_pas_avant_le_premier_compte(home):
    pytest.importorskip("ldap3")
    from seydam import auth, ldap
    with pytest.raises(auth.AuthError, match="administrateur"):
        ldap.set_config(CONF, None)


def test_essai_dit_ce_qui_ne_va_pas(app, annuaire):
    annuaire.personne("bob", groupes=[G_ING])
    a = client(app); login(a, "alice", PW)
    essai = lambda login="", **k: a.post("/api/iam/ldap/test", json={"config": {**CONF, **k}, "login": login}).json()  # noqa: E731
    r = essai("bob", groupMap=[{"group": "ingenieurs", "role": "lecteur"}])
    assert r["ok"] and r["person"] == {"name": "Bob", "email": "bob@corp.test", "groups": [G_ING], "rules": ["ingenieurs"], "disabled": False}
    assert essai("personne")["code"] == "ldap.not_found"
    assert essai(bindPassword="faux")["code"] == "ldap.reader_refused"
    assert essai("bob", idAttribute="objectGUID")["code"] == "ldap.no_id"
    annuaire.personne("bobby", mail="bob")
    assert essai("bob")["code"] == "ldap.ambiguous"
    assert client(app).get("/api/auth/state").json()["sso"]["ldap"] is False   # rien n'a été enregistré


# ── Chiffrement, certificat, délais (serveur sur la boucle locale) ────────────
def _cert(dossier, nom, signataire=None, ip=True, jours=30):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import ipaddress
    k = ec.generate_private_key(ec.SECP256R1())
    sujet = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nom)])
    now = datetime.datetime.now(datetime.timezone.utc)
    b = (x509.CertificateBuilder().subject_name(sujet).issuer_name(signataire[0].subject if signataire else sujet).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=60)).not_valid_after(now + datetime.timedelta(days=jours))
         .add_extension(x509.BasicConstraints(ca=not signataire, path_length=None), critical=True))
    if signataire:
        b = b.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))] if ip else [x509.DNSName("autre.test")]), critical=False)
    c = b.sign(signataire[1] if signataire else k, hashes.SHA256())
    pem = c.public_bytes(serialization.Encoding.PEM)
    f = dossier / f"{nom}.pem"
    f.write_bytes(pem + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return (c, k), f, pem.decode()


class Serveur:
    """Annuaire minimal : accepte StartTLS et répond « succès » aux identifications ; garde ce qui est passé en clair."""

    def __init__(self, cert=None, tls_direct=False, muet=False, starttls=True):
        self.cert, self.direct, self.muet, self.starttls, self.clair, self.recu = cert, tls_direct, muet, starttls, b"", b""
        self.s = socket.create_server(("127.0.0.1", 0))
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self._servir, daemon=True).start()

    def _tls(self, x):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.cert)
        return ctx.wrap_socket(x, server_side=True)

    def _servir(self):
        try:
            x, _ = self.s.accept()
            if self.muet:
                time.sleep(4); x.close(); return
            chiffre = self.direct
            if self.direct:
                x = self._tls(x)
            while m := x.recv(4096):
                self.recu += m
                if not chiffre:
                    self.clair += m
                ident, op = m[2:4 + m[3]], m[4 + m[3]]   # numéro du message (longueur variable), opération
                if op == 0x77:   # demande étendue : StartTLS
                    x.sendall(bytes([0x30, 9 + len(ident)]) + ident + bytes([0x78, 7, 0x0A, 1, 0 if self.starttls else 2, 4, 0, 4, 0]))
                    if self.starttls:
                        x, chiffre = self._tls(x), True
                elif op == 0x60:  # identification
                    x.sendall(bytes([0x30, 9 + len(ident)]) + ident + bytes([0x61, 7, 0x0A, 1, 0, 4, 0, 4, 0]))
        except OSError:
            pass
        finally:
            self.s.close()


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    pytest.importorskip("ldap3")
    d = tmp_path_factory.mktemp("certs")
    ca, _, ca_pem = _cert(d, "autorite")
    return {"ca": ca_pem, "bon": _cert(d, "bon", ca)[1], "nom": _cert(d, "nom", ca, ip=False)[1], "expire": _cert(d, "expire", ca, jours=-1)[1]}


def _essayer(srv, ca="", url="ldaps", **k):
    from seydam import ldap
    conn = ldap._ouvrir({**ldap.DEFAULTS, "url": f"{url}://127.0.0.1:{srv.port}", "caPem": ca, **k})
    try:
        return ldap._bind(conn, "cn=x", b"motsecret")["result"]
    finally:
        ldap._fermer(conn)


def test_ldaps_avec_l_autorite_de_l_entreprise(certs):
    assert _essayer(Serveur(certs["bon"], tls_direct=True), certs["ca"]) == 0


def test_starttls_rien_de_secret_en_clair(certs):
    s = Serveur(certs["bon"])
    assert _essayer(s, certs["ca"], "ldap") == 0
    assert b"motsecret" in s.recu and b"motsecret" not in s.clair and b"cn=x" not in s.clair


@pytest.mark.parametrize("cert,avec_ca,texte", [("bon", False, "non reconnu"), ("nom", True, "au nom de 127.0.0.1"), ("expire", True, "a expiré")])
@pytest.mark.parametrize("url", ["ldaps", "ldap"])
def test_mauvais_certificat_refuse(certs, cert, avec_ca, texte, url):
    from seydam import ldap
    s = Serveur(certs[cert], tls_direct=url == "ldaps")
    with pytest.raises(ldap.LdapError, match=texte):
        _essayer(s, certs["ca"] if avec_ca else "", url)
    assert b"motsecret" not in s.recu


def test_starttls_refuse_ou_port_en_clair(certs):
    from seydam import ldap
    s = Serveur(starttls=False)
    with pytest.raises(ldap.LdapError, match="refuse StartTLS"):
        _essayer(s, certs["ca"], "ldap")
    assert b"motsecret" not in s.recu
    with pytest.raises(ldap.LdapError):
        ldap._ouvrir({**ldap.DEFAULTS, "url": "ldap://annuaire.corp.test", "startTls": False})   # refusé avant toute connexion


@pytest.mark.parametrize("url", ["ldaps", "ldap"])
def test_annuaire_muet_delai_court(certs, monkeypatch, url):
    from seydam import ldap
    monkeypatch.setattr(ldap, "REPONSE_S", 1)
    t = time.time()
    with pytest.raises(ldap.LdapError, match="ne répond pas"):
        _essayer(Serveur(muet=True), url=url)
    assert time.time() - t < 3.5


def test_port_ferme(certs):
    from seydam import ldap
    s = Serveur(); s.s.close()
    with pytest.raises(ldap.LdapError, match="ne répond pas"):
        _essayer(s)
