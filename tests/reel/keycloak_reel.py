"""Connexion unique par un vrai Keycloak : OpenID Connect et SAML, dans de vrais navigateurs.

    python tests/reel/keycloak_reel.py DOSSIER_JETABLE

Demande Docker et Playwright (chromium, webkit). Keycloak est servi par un petit relais local qui peut altérer ses réponses.
Keycloak est à 127.0.0.1 et Seydam à localhost : deux sites différents pour le navigateur, comme en entreprise."""
import base64
import http.server
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from playwright.sync_api import Error as PlaywrightError, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from commun import Seydam, attendre, dire, port_libre, verifier  # noqa: E402

T = Path(sys.argv[1]).resolve()
IMAGE, NOM, PORT_KC = "quay.io/keycloak/keycloak:26.8.4", "seydam-keycloak", 18080
MOT, ADMIN = "Motdepasse d'annuaire 1", "admin-jetable-1"
RELAIS = port_libre()
KC = f"http://127.0.0.1:{RELAIS}"
ALTERER: dict = {"jeton": None, "dernier": None}


# ── Relais entre Seydam (et le navigateur) et Keycloak ──
class Relais(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def servir(self):
        corps = self.rfile.read(int(self.headers.get("content-length") or 0))
        garder = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "content-length", "accept-encoding")}
        with httpx.Client(timeout=60, trust_env=False) as c:
            r = c.request(self.command, f"http://127.0.0.1:{PORT_KC}{self.path}", headers=garder, content=corps)
        b = r.content
        if self.path.endswith("/protocol/openid-connect/token") and r.status_code == 200 and "id_token" in r.json():
            d = r.json()
            ALTERER["dernier"] = d["id_token"]
            if ALTERER["jeton"]:
                d["id_token"] = ALTERER["jeton"](d["id_token"])
                b = json.dumps(d).encode()
        self.send_response(r.status_code)
        for k, v in r.headers.multi_items():
            if k.lower() not in ("content-length", "transfer-encoding", "connection", "content-encoding"):
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    do_GET = do_POST = do_PUT = servir


web = http.server.ThreadingHTTPServer(("127.0.0.1", RELAIS), Relais)
threading.Thread(target=web.serve_forever, daemon=True).start()

subprocess.run(["docker", "rm", "-f", NOM], capture_output=True)
t = time.time()
subprocess.run(["docker", "run", "-d", "--name", NOM, "-p", f"127.0.0.1:{PORT_KC}:8080", "-e", "KC_BOOTSTRAP_ADMIN_USERNAME=admin", "-e", f"KC_BOOTSTRAP_ADMIN_PASSWORD={ADMIN}",
                "-e", f"KC_HOSTNAME={KC}", IMAGE, "start-dev"], check=True, capture_output=True)
attendre(lambda: httpx.get(KC + "/realms/master", timeout=5).status_code == 200, "démarrage de Keycloak", 240, 1)
dire("Keycloak démarré", f"{time.time() - t:.0f} s")
jeton = httpx.post(KC + "/realms/master/protocol/openid-connect/token", data={"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": ADMIN}).json()["access_token"]
A = httpx.Client(base_url=KC + "/admin/realms", headers={"Authorization": f"Bearer {jeton}"}, timeout=60)


def kc(methode: str, chemin: str, **k) -> httpx.Response:
    r = A.request(methode, chemin, **k)
    assert r.status_code < 300, f"Keycloak {methode} {chemin} : {r.status_code} {r.text[:500]}"
    return r


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def debiter(s: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))


def echanger_nom(tok: str) -> str:
    e, c, s = tok.split(".")
    return f"{e}.{b64(json.dumps({**debiter(c), 'preferred_username': 'chef', 'sub': 'chef'}).encode())}.{s}"


def sans_signature(tok: str) -> str:
    e, c, _ = tok.split(".")
    return f"{b64(json.dumps({**debiter(e), 'alg': 'none'}).encode())}.{c}."


# ── Réponses SAML altérées ──
def saml_nom(x: str) -> str:
    n = re.sub(r"(<saml:NameID[^>]*>)[^<]+", r"\g<1>chef", x)
    assert n != x
    return n


def saml_sans_signature(x: str) -> str:
    n = re.sub(r"<(dsig|ds):Signature.*?</\1:Signature>", "", x, flags=re.S)
    assert n != x
    return n


def saml_enveloppe(x: str) -> str:
    """Enveloppement de signature : une fausse identité placée devant la vraie, qui reste signée."""
    vraie = re.search(r"<saml:Assertion.*?</saml:Assertion>", x, re.S)[0]
    fausse = re.sub(r'ID="[^"]+"', 'ID="_fausse"', saml_nom(saml_sans_signature(vraie)), count=1)
    return x.replace(vraie, fausse + vraie)


def saml_commentaire(x: str) -> str:
    n = re.sub(r"(<saml:NameID[^>]*>)(..)", r"\g<1>\g<2><!-- -->", x)
    assert n != x
    return n


with Seydam(T / "données") as S, sync_playwright() as jeu:
    chef = S.administrateur()
    kc("POST", "", json={"realm": "essai", "enabled": True, "sslRequired": "none"})
    for g in ("Ingénieurs", "Autres"):
        kc("POST", "/essai/groups", json={"name": g})
    kc("POST", "/essai/users", json={"username": "zoe", "email": "zoe@essai.test", "firstName": "Zoé", "lastName": "Lefèvre", "enabled": True, "emailVerified": True,
                                     "groups": ["Ingénieurs"], "credentials": [{"type": "password", "value": MOT, "temporary": False}]})
    tid = chef.post("/api/iam/teams", json={"name": "Équipe technique"}).json()["id"]
    REGLES = [{"group": "Ingénieurs", "role": "administrateur", "teams": [tid]}]

    # ── Client OpenID Connect ──
    kc("POST", "/essai/clients", json={
        "clientId": "seydam", "protocol": "openid-connect", "publicClient": False, "secret": "secret: d'essai/+%é", "standardFlowEnabled": True, "directAccessGrantsEnabled": False,
        "redirectUris": [S.base + "/api/auth/oidc/callback"], "attributes": {"pkce.code.challenge.method": "S256"},
        "protocolMappers": [{"name": "groupes", "protocol": "openid-connect", "protocolMapper": "oidc-group-membership-mapper",
                             "config": {"claim.name": "groups", "full.path": "false", "id.token.claim": "true", "userinfo.token.claim": "true"}}]})
    r = chef.put("/api/iam/oidc", json={"enabled": True, "issuer": KC + "/realms/essai", "clientId": "seydam", "clientSecret": "secret: d'essai/+%é", "groupMap": REGLES})
    verifier(r.status_code == 200, "OpenID Connect réglé", r.text[:300] if r.status_code != 200 else "")
    r = chef.post("/api/iam/oidc/test").json()
    verifier(r["ok"] and r["keys"] and r["pkce"], "découverte et clés de Keycloak lues", r)

    # ── Client SAML : créé par Keycloak depuis les métadonnées de Seydam ──
    meta = httpx.get(S.base + "/api/auth/saml/metadata").text
    client = kc("POST", "/essai/client-description-converter", content=meta.encode(), headers={"Content-Type": "application/xml"}).json()
    verifier(client["protocol"] == "saml" and client["clientId"] == S.base + "/api/auth/saml/metadata", "métadonnées de Seydam comprises par Keycloak", client["clientId"])
    client["protocolMappers"] = (client.get("protocolMappers") or []) + [
        {"name": n, "protocol": "saml", "protocolMapper": "saml-user-property-mapper", "config": {"user.attribute": p, "attribute.name": n, "attribute.nameformat": "Basic"}}
        for n, p in (("username", "username"), ("email", "email"), ("displayName", "firstName"))] + [
        {"name": "groupes", "protocol": "saml", "protocolMapper": "saml-group-membership-mapper", "config": {"attribute.name": "groups", "full.path": "false", "single": "true", "attribute.nameformat": "Basic"}}]
    # Keycloak attend des demandes signées, sauf si l'administrateur coupe « Client signature required » : Seydam ne signe pas les siennes
    client.setdefault("attributes", {})["saml.client.signature"] = "false"
    kc("POST", "/essai/clients", json=client)
    print("  réglages du client SAML :", json.dumps(client.get("attributes")), flush=True)
    r = chef.put("/api/iam/saml", json={"enabled": True, "metadataUrl": KC + "/realms/essai/protocol/saml/descriptor", "relire": True, "groupMap": REGLES})
    verifier(r.status_code == 200 and r.json()["entityId"] == KC + "/realms/essai" and r.json()["certs"], "métadonnées de Keycloak lues par Seydam", r.text[:300] if r.status_code != 200 else "")

    def connexion(moteur, bouton: str, alterer_saml=None, noter: list | None = None):
        """Une personne ouvre la page de connexion, clique, s'identifie chez Keycloak et revient. Renvoie (contexte, page)."""
        ctx = moteur.new_context(locale="fr-FR")
        page = ctx.new_page()
        if alterer_saml or noter is not None:
            def poste(route):
                f = httpx.QueryParams(route.request.post_data)
                x = base64.b64decode(f["SAMLResponse"]).decode("utf-8")
                if noter is not None:
                    noter.append((x, f.get("RelayState", "")))
                if alterer_saml:
                    x = alterer_saml(x)
                route.continue_(post_data=urlencode({**dict(f), "SAMLResponse": base64.b64encode(x.encode()).decode()}))
            page.route("**/api/auth/saml/acs", poste)
        page.goto(S.base + "/login")
        page.click(bouton)
        try:
            page.wait_for_selector("#username", timeout=15000)
        except PlaywrightError:
            j = subprocess.run(["docker", "logs", "--tail", "15", NOM], capture_output=True, text=True)
            print(f"── page affichée ──\n{page.url[:300]}\n{page.inner_text('body')[:800]}\n── Keycloak ──\n{j.stdout[-3000:]}{j.stderr[-1000:]}", flush=True)
            raise
        page.fill("#username", "zoe")
        page.fill("#password", MOT)
        page.click("#kc-login")
        page.wait_for_url(lambda u: u.startswith(S.base) and "/api/auth/" not in u, timeout=30000)
        page.wait_for_load_state()
        return ctx, page

    def moi(ctx) -> dict | None:
        return ctx.request.get(S.base + "/api/auth/state").json()["user"]

    chromium, webkit = jeu.chromium.launch(), jeu.webkit.launch()
    comptes = {}
    for bouton, voie in (("#bSso", "OpenID Connect"), ("#bSaml", "SAML")):
        for nom, moteur in (("Chromium", chromium), ("WebKit", webkit)):
            notes: list = []
            ctx, page = connexion(moteur, bouton, noter=notes if voie == "SAML" else None)
            page.wait_for_selector("#input", timeout=20000)
            u = moi(ctx)
            verifier(u and u["role"] == "administrateur" and tid in u["teams"] and u["email"] == "zoe@essai.test", f"{voie} : connexion complète dans {nom}, rôle et équipe du groupe", u and (u["name"], u["display"]))
            verifier(comptes.setdefault(voie, u["id"]) == u["id"], f"{voie} : même compte à chaque connexion")
            ctx.close()
    x, relais = notes[-1]
    print("  réponse SAML de Keycloak :", re.sub(r"[A-Za-z0-9+/=]{60,}", "…", x)[:1500], flush=True)

    def refusee(quoi: str, bouton: str, code: str, **k) -> None:
        ctx, page = connexion(chromium, bouton, **k)
        page.wait_for_selector("#err:not([hidden])", timeout=15000)
        dernier = next(e for e in chef.get("/api/auth/admin/audit?n=20").json()[::1] if e["event"] == "sso_echec")
        verifier(moi(ctx) is None and code in json.dumps(dernier), f"{quoi} : refusée", (page.inner_text("#err"), dernier.get("code") or dernier))
        ctx.close()

    for quoi, f in (("OpenID Connect, jeton au nom de quelqu'un d'autre", echanger_nom), ("OpenID Connect, jeton sans signature", sans_signature)):
        ALTERER["jeton"] = f
        refusee(quoi, "#bSso", "signature")
    ancien = ALTERER["dernier"]
    ALTERER["jeton"] = lambda _: ancien
    refusee("OpenID Connect, vrai jeton d'une autre connexion", "#bSso", "nonce")
    ALTERER["jeton"] = None

    refusee("SAML, réponse au nom de quelqu'un d'autre", "#bSaml", "signature", alterer_saml=saml_nom)
    refusee("SAML, réponse sans signature", "#bSaml", "signature", alterer_saml=saml_sans_signature)
    refusee("SAML, enveloppement de signature", "#bSaml", "signature", alterer_saml=saml_enveloppe)
    r = httpx.post(S.base + "/api/auth/saml/acs", data={"SAMLResponse": base64.b64encode(x.encode()).decode(), "RelayState": relais})
    verifier(r.status_code == 303 and "sso_error=state" in r.headers["location"], "SAML, réponse rejouée : refusée", r.headers.get("location"))
    ctx, page = connexion(chromium, "#bSaml", alterer_saml=saml_commentaire)
    u = moi(ctx)
    verifier(u is None or u["id"] == comptes["SAML"], "SAML, identifiant coupé par un commentaire : jamais un autre compte", u and u["name"])

    # ── Compte désactivé dans Keycloak ──
    uid = kc("GET", "/essai/users?username=zoe&exact=true").json()[0]["id"]
    kc("PUT", f"/essai/users/{uid}", json={"enabled": False})
    ctx = chromium.new_context(locale="fr-FR")
    page = ctx.new_page()
    page.goto(S.base + "/login")
    page.click("#bSso")
    page.fill("#username", "zoe")
    page.fill("#password", MOT)
    page.click("#kc-login")
    page.wait_for_load_state()
    verifier(page.url.startswith(KC) and moi(ctx) is None, "compte désactivé dans Keycloak : pas de connexion")
    chromium.close()
    webkit.close()
subprocess.run(["docker", "rm", "-f", NOM], capture_output=True)
print("Keycloak : tout est vérifié.")
