"""Connexion SAML : faux annuaire qui signe vraiment ses réponses, et attaques connues contre SAML."""
import base64
import copy
import datetime as dt
import re
import time
import zlib
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from seydam import auth, iam, saml, server
from test_cours import lieu  # noqa: F401

signxml = pytest.importorskip("signxml")
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from lxml import etree  # noqa: E402

IDP, SSO, ICI = "https://annuaire.test/saml", "https://annuaire.test/sso", "http://localhost"
ACS, SPID = ICI + "/api/auth/saml/acs", ICI + "/api/auth/saml/metadata"


def _paire(bits=2048, fin=365):
    k = rsa.generate_private_key(65537, bits)
    n = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "annuaire")])
    t = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(7)
         .not_valid_before(t - dt.timedelta(days=700)).not_valid_after(t + dt.timedelta(days=fin)).sign(k, hashes.SHA256()))
    return k, c.public_bytes(serialization.Encoding.PEM).decode()


CLE, CERT = _paire()
CLE2, CERT2 = _paire()


def iso(d):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + d))


def assertion(rid, ident="_a1", nameid="awa@ecole.test", fmt="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress", emetteur=IDP, aud=SPID,
              dest=ACS, debut=-60, fin=300, groupes=("ingenieurs",), conditions="", inresp=None, statut=True):
    g = "".join(f"<saml:AttributeValue>{x}</saml:AttributeValue>" for x in groupes)
    return (f'<saml:Assertion xmlns:saml="{saml.A[1:-1]}" ID="{ident}" Version="2.0" IssueInstant="{iso(0)}"><saml:Issuer>{emetteur}</saml:Issuer>'
            f'<saml:Subject><saml:NameID Format="{fmt}">{nameid}</saml:NameID><saml:SubjectConfirmation Method="{saml.BEARER}">'
            f'<saml:SubjectConfirmationData InResponseTo="{inresp or rid}" Recipient="{dest}" NotOnOrAfter="{iso(fin)}"/></saml:SubjectConfirmation></saml:Subject>'
            f'<saml:Conditions NotBefore="{iso(debut)}" NotOnOrAfter="{iso(fin)}">'
            + (f"<saml:AudienceRestriction><saml:Audience>{aud}</saml:Audience></saml:AudienceRestriction>" if aud else "") + conditions + "</saml:Conditions>"
            + (f'<saml:AuthnStatement AuthnInstant="{iso(0)}"/>' if statut else "")
            + f'<saml:AttributeStatement><saml:Attribute Name="displayName"><saml:AttributeValue>Awa Diarra</saml:AttributeValue></saml:Attribute>'
            f'<saml:Attribute Name="groups">{g}</saml:Attribute></saml:AttributeStatement></saml:Assertion>')


def signer(e, cle=CLE, cert=CERT, algo="rsa-sha256", dig="sha256"):
    s = signxml.XMLSigner(method=signxml.methods.enveloped, signature_algorithm=algo, digest_algorithm=dig, c14n_algorithm="http://www.w3.org/2001/10/xml-exc-c14n#")
    return s.sign(e, key=cle, cert=cert, reference_uri="#" + e.get("ID"), id_attribute="ID")


def signer_sha1(e, digest, signature):
    """Signature valide mais avec SHA-1 (la bibliothèque refuse d'en fabriquer) : `digest` et/ou `signature` en SHA-1."""
    import hashlib
    from cryptography.hazmat.primitives.asymmetric import padding
    c14 = lambda x: etree.tostring(x, method="c14n", exclusive=True)  # noqa: E731
    brut, s = c14(e), signer(e)
    si = s.find(f"{saml.DS}Signature/{saml.DS}SignedInfo")
    if digest:
        si.find(f".//{saml.DS}DigestMethod").set("Algorithm", "http://www.w3.org/2000/09/xmldsig#sha1")
        si.find(f".//{saml.DS}DigestValue").text = base64.b64encode(hashlib.sha1(brut).digest()).decode()
    if signature:
        si.find(f"{saml.DS}SignatureMethod").set("Algorithm", "http://www.w3.org/2000/09/xmldsig#rsa-sha1")
    v = CLE.sign(c14(si), padding.PKCS1v15(), hashes.SHA1() if signature else hashes.SHA256())
    s.find(f"{saml.DS}Signature/{saml.DS}SignatureValue").text = base64.b64encode(v).decode()
    return s


def reponse(rid, corps, statut="Success", inresp=True, dest=ACS):
    r = etree.fromstring(f'<samlp:Response xmlns:samlp="{saml.SP[1:-1]}" ID="_r1" Version="2.0" IssueInstant="{iso(0)}" Destination="{dest}"'
                         + (f' InResponseTo="{rid}"' if inresp else "") + f'><samlp:Status><samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:{statut}"/></samlp:Status></samlp:Response>')
    for c in corps:
        r.append(c)
    return r


def xml(s):
    return etree.fromstring(s)


@pytest.fixture
def cadre(lieu):
    auth.create_user("proprio", "une phrase assez longue 42", "admin")
    d = auth.load()
    d["policy"]["autoLogin"] = True
    d["teams"]["t1"] = {"id": "t1", "name": "Ingénierie", "members": [], "created": 0}
    auth.save(d)
    saml.set_config({"enabled": True, "entityId": IDP, "ssoUrl": SSO, "certs": [CERT],
                     "groupMap": [{"group": "ingenieurs", "role": "lecteur", "teams": ["t1"]}]}, None)
    saml._DEMANDES.clear(); saml._FINS.clear()
    return TestClient(server.app, base_url=ICI, client=("127.0.0.1", 5555), follow_redirects=False)


def partir(c, nxt="/"):
    r = c.get("/api/auth/saml/start", params={"next": nxt})
    q = parse_qs(urlsplit(r.headers["location"]).query)
    demande = xml(zlib.decompress(base64.b64decode(q["SAMLRequest"][0]), -15))
    assert r.headers["location"].startswith(SSO + "?") and demande.get("AssertionConsumerServiceURL") == ACS
    assert q["RelayState"][0] == demande.get("ID")
    return demande.get("ID")


def poster(c, r, relais=""):
    b = r if isinstance(r, bytes) else etree.tostring(r)
    return c.post("/api/auth/saml/acs", data={"SAMLResponse": base64.b64encode(b).decode(), "RelayState": relais},
                  headers={"Origin": "https://annuaire.test"}).headers["location"]


def refus(c, r, relais=""):
    x = poster(c, r, relais)
    assert "sso_error=" in x and not saml._FINS, x
    return x.split("sso_error=")[1]


@pytest.mark.parametrize("ou", ["assertion", "reponse", "les deux"])
def test_connexion_complete(cadre, ou):
    rid = partir(cadre, "/#/c/1")
    a = xml(assertion(rid))
    r = reponse(rid, [signer(a) if ou != "reponse" else a])
    x = poster(cadre, signer(r) if ou != "assertion" else r)
    assert x.startswith("/api/auth/saml/fin?cle=")
    f = cadre.get(x)
    assert f.status_code == 200 and 'url=/#/c/1"' in f.text and "seydam_session=" in f.headers["set-cookie"]
    u = next(u for u in auth.users() if u.get("source") == "saml")
    assert u["email"] == "awa@ecole.test" and u["display"] == "Awa Diarra" and u["role"] == "lecteur" and not u.get("pw")
    assert u["id"] in str(auth.load()["teams"]["t1"])
    assert cadre.get(x).headers["location"].endswith("sso_error=state")   # clé à usage unique
    assert refus(cadre, r) == "state"                                     # réponse rejouée
    rid = partir(cadre)
    cadre.get(poster(cadre, reponse(rid, [signer(xml(assertion(rid)))])))
    assert sum(u.get("source") == "saml" for u in auth.users()) == 1      # même personne, même compte


def test_autre_navigateur_refuse(cadre):
    rid = partir(cadre)
    x = poster(cadre, reponse(rid, [signer(xml(assertion(rid)))]))
    cadre.cookies.clear()
    r = cadre.get(x)
    assert r.headers["location"].endswith("sso_error=state") and "seydam_session" not in str(r.headers)
    assert not any(u.get("source") == "saml" for u in auth.users())


def test_signatures_refusees(cadre):
    rid = partir(cadre)
    a = lambda **k: xml(assertion(rid, **k))  # noqa: E731
    assert refus(cadre, reponse(rid, [a()])) == "signature"                                     # pas signée
    assert refus(cadre, reponse(rid, [signer(a(), CLE2, CERT2)])) == "signature"                # autre certificat, joint au message
    assert refus(cadre, reponse(rid, [signer_sha1(a(), False, True)])) == "signature"
    assert refus(cadre, reponse(rid, [signer_sha1(a(), True, False)])) == "signature"
    b = signer(a())
    b.find(".//" + saml.A + "NameID").text = "chef@ecole.test"
    assert refus(cadre, reponse(rid, [b])) == "signature"                                       # modifiée après signature
    k = signxml.XMLSigner(method=signxml.methods.enveloped, signature_algorithm="hmac-sha256", c14n_algorithm="http://www.w3.org/2001/10/xml-exc-c14n#")
    h = k.sign(a(), key=CERT.encode(), reference_uri="#_a1", id_attribute="ID")
    assert refus(cadre, reponse(rid, [h])) == "signature"                                       # certificat public pris pour un secret
    x = poster(cadre, reponse(rid, [signer_sha1(a(), False, False)]))                           # même fabrication en SHA-256 : acceptée
    assert "fin?cle=" in x


def test_enveloppement_de_signature(cadre):
    """Une vraie assertion signée est cachée dans le message, une fausse est mise en avant."""
    rid = partir(cadre)
    vraie = signer(xml(assertion(rid)))
    fausse = lambda i="_faux": xml(assertion(rid, ident=i, nameid="chef@ecole.test"))  # noqa: E731
    sig = vraie.find(saml.DS + "Signature")
    cas = [reponse(rid, [fausse(), copy.deepcopy(vraie)]), reponse(rid, [copy.deepcopy(vraie), fausse()])]
    f = fausse(); f.append(copy.deepcopy(vraie)); cas.append(reponse(rid, [f]))                       # vraie dans la fausse
    f = fausse(); s = copy.deepcopy(sig); f.insert(1, s); cas.append(reponse(rid, [f]))               # signature déplacée
    f = fausse("_a1"); s = copy.deepcopy(sig); f.insert(1, s); cas.append(reponse(rid, [f]))          # même identifiant
    f = fausse("_a1"); s = copy.deepcopy(sig); o = etree.SubElement(s, saml.DS + "Object"); o.append(copy.deepcopy(vraie))
    f.insert(1, s); cas.append(reponse(rid, [f]))                                                     # vraie dans la signature
    r = reponse(rid, [fausse()]); e = etree.SubElement(r, saml.SP + "Extensions"); e.append(copy.deepcopy(vraie)); cas.append(r)
    r = reponse(rid, [fausse()]); r.insert(0, copy.deepcopy(sig)); cas.append(r)                      # signature remontée d'un cran
    r = signer(reponse(rid, [xml(assertion(rid))])); r.append(fausse()); cas.append(r)
    for i, r in enumerate(cas):
        assert refus(cadre, r) == "signature", i


def test_commentaire_et_entites(cadre):
    rid = partir(cadre)
    a = xml(assertion(rid, nameid="chef@ecole.test.pirate.test"))
    b = etree.tostring(reponse(rid, [signer(a)])).replace(b"chef@ecole.test.pirate.test", b"chef@ecole.test<!-- x -->.pirate.test")
    cadre.get(poster(cadre, b))
    assert next(u for u in auth.users() if u.get("source") == "saml")["email"] == "chef@ecole.test.pirate.test"  # jamais tronqué
    rid = partir(cadre)
    b = etree.tostring(reponse(rid, [signer(xml(assertion(rid)))]))
    assert refus(cadre, b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///c:/windows/win.ini">]>' + b) == "saml"
    assert refus(cadre, b"<?x y?>" .join([b[:-len(b"</samlp:Response>")], b"</samlp:Response>"])) == "saml"
    assert refus(cadre, b"pas du xml") == "saml"


@pytest.mark.parametrize("k,code", [
    ({"emetteur": "https://autre.test"}, "issuer"), ({"aud": "https://autre.test"}, "audience"), ({"aud": None}, "audience"),
    ({"dest": "https://autre.test/acs"}, "expired"), ({"fin": -600}, "expired"), ({"debut": 600}, "clock"), ({"inresp": "_autre"}, "state"),
    ({"conditions": "<saml:Condition/>"}, "saml"), ({"statut": False}, "expired"), ({"fmt": saml.TRANSIENT}, "identifiant"), ({"nameid": ""}, "identifiant")])
def test_conditions(cadre, k, code):
    rid = partir(cadre)
    assert refus(cadre, reponse(rid, [signer(xml(assertion(rid, **k)))])) == code


def test_etat_de_la_reponse(cadre):
    rid = partir(cadre)
    a = signer(xml(assertion(rid)))
    assert refus(cadre, reponse(rid, [a], statut="Requester")) == "denied"
    assert refus(cadre, reponse("_inconnue", [a])) == "state"
    chiffre = etree.Element(saml.A + "EncryptedAssertion")
    assert refus(cadre, reponse(rid, [chiffre])) == "chiffre"
    assert refus(cadre, reponse(rid, [a], dest="https://autre.test")) == "audience"


def test_reponse_non_demandee(cadre):
    """Ouverte depuis le portail de l'annuaire : repart d'une connexion normale, sans rien croire ni tourner en rond."""
    a = signer(xml(assertion("_x")))
    assert poster(cadre, reponse("", [a], inresp=False)) == "/api/auth/saml/start" and not saml._FINS
    rid = partir(cadre)
    assert refus(cadre, reponse("", [a], inresp=False), relais=rid) == "state"


def test_autres_origines_toujours_refusees(cadre):
    h = {"Origin": "https://annuaire.test"}
    assert cadre.put("/api/iam/saml", json={}, headers=h).status_code == 403
    assert cadre.post("/api/auth/login", json={}, headers=h).status_code == 403
    assert cadre.post("/api/auth/saml/acs", data={"SAMLResponse": "A" * 1_100_000}, headers=h).status_code == 413


def test_metadonnees_et_reglages(cadre):
    b64 = saml._cert_b64(CERT2)
    md = lambda corps: f'<md:EntityDescriptor xmlns:md="{saml.MD[1:-1]}" xmlns:ds="{saml.DS[1:-1]}" entityID="https://autre.test/idp"><md:IDPSSODescriptor>{corps}</md:IDPSSODescriptor></md:EntityDescriptor>'  # noqa: E731
    cle = f'<md:KeyDescriptor use="signing"><ds:KeyInfo><ds:X509Data><ds:X509Certificate>{b64}</ds:X509Certificate></ds:X509Data></ds:KeyInfo></md:KeyDescriptor>'
    lien = lambda b: f'<md:SingleSignOnService Binding="{b}" Location="https://autre.test/sso"/>'  # noqa: E731
    r = cadre.put("/api/iam/saml", json={"metadataXml": md(cle + lien(saml.REDIRECT))}, headers={"Origin": ICI})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["entityId"] == "https://autre.test/idp" and c["ssoUrl"] == "https://autre.test/sso" and c["acs"] == ACS
    assert c["certs"][0]["fin"] > time.time() and c["certs"][0]["cert"] == b64
    for mauvais in (md(cle + lien(saml.POST)), md(lien(saml.REDIRECT)), "<a/>", "rien", '<!DOCTYPE a><a/>'):
        assert cadre.put("/api/iam/saml", json={"metadataXml": mauvais}, headers={"Origin": ICI}).status_code == 400
    for m in ({"certs": ["abc"]}, {"certs": [_paire(1024)[1]]}, {"ssoUrl": "http://annuaire.test/sso"}, {"ssoUrl": "javascript:alert(1)"},
              {"defaultRole": iam.OWNER}, {"certs": []}):
        with pytest.raises(iam.IamError):
            saml.set_config(m, None)
    nous = xml(cadre.get("/api/auth/saml/metadata").content)
    assert nous.get("entityID") == SPID and nous.find(f".//{saml.MD}AssertionConsumerService").get("Location") == ACS
    s = cadre.get("/api/auth/state").json()["sso"]["saml"]
    assert s == {"enabled": True, "label": None, "enforce": False}


def test_certificat_expire_accepte_et_signale(cadre):
    cle, cert = _paire(fin=-1)
    saml.set_config({"certs": [CERT, cert]}, None)   # deux certificats : changement en cours chez l'annuaire
    rid = partir(cadre)
    assert "fin?cle=" in poster(cadre, reponse(rid, [signer(xml(assertion(rid)), cle, cert)]))
    assert saml._cert_infos(saml.config()["certs"][1])["fin"] < time.time()


def test_obligatoire_et_retour_sur(cadre):
    from seydam import oidc
    saml.set_config({"enforce": True}, None)
    assert not oidc.password_login_allowed({"role": "membre"}) and oidc.password_login_allowed({"role": iam.OWNER})
    for n in ("//pirate.test", "https://pirate.test", "/\\pirate.test", "/\n//pirate.test"):
        assert saml._DEMANDES[partir(cadre, n)]["next"] == "/"
    saml.set_config({"enabled": False}, None)
    assert cadre.get("/api/auth/saml/start").headers["location"].endswith("sso_error=disabled")


def test_jamais_avant_l_administrateur(cadre):
    """Sans administrateur, la première personne de l'annuaire deviendrait seule maîtresse de l'instance."""
    d = auth.load(); d["users"] = {}; auth.save(d)
    saml.set_config({"groupMap": [{"group": "ingenieurs", "role": "administrateur"}]}, None)
    rid = partir(cadre)
    x = cadre.get(poster(cadre, reponse(rid, [signer(xml(assertion(rid)))])))
    assert x.headers["location"].endswith("sso_error=sans_admin") and auth.needs_setup()
    for s in ("ldap", "scim", "oidc", "saml"):
        with pytest.raises(auth.AuthError):
            auth.create_user("venu", None, "membre", source=s)


def test_domaine_et_creation(cadre):
    saml.set_config({"allowedDomains": ["autre.test"]}, None)
    rid = partir(cadre)
    x = cadre.get(poster(cadre, reponse(rid, [signer(xml(assertion(rid)))])))
    assert x.headers["location"].endswith("sso_error=domain")
    saml.set_config({"allowedDomains": [], "jit": False}, None)
    rid = partir(cadre)
    x = cadre.get(poster(cadre, reponse(rid, [signer(xml(assertion(rid)))])))
    assert x.headers["location"].endswith("sso_error=no_account") and re.search("saml", str(saml.config()["entityId"]))
