"""Connexion par un vrai annuaire : OpenLDAP, puis un vrai domaine Active Directory (Samba), chacun dans un conteneur.

    python tests/reel/annuaire_reel.py openldap|samba DOSSIER_JETABLE

Demande Docker, et annuaire.essai.test → 127.0.0.1 dans /etc/hosts (le nom du certificat est vérifié pour de vrai)."""
import datetime
import ipaddress
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from commun import ICI, MDP, Seydam, dire, verifier  # noqa: E402

GENRE, T = sys.argv[1], Path(sys.argv[2]).resolve()
IMAGE = "debian:trixie-20261218-slim"
NOM, HOTE, MOT = f"seydam-{GENRE}", "annuaire.essai.test", "Motdepasse d'annuaire 1"
TLS, CLAIR = 1636, 1389


def certificats(d: Path) -> str:
    """Autorité d'essai et certificat de l'annuaire ; renvoie l'autorité, au format PEM."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization as s
    from cryptography.hazmat.primitives.asymmetric import rsa
    d.mkdir(parents=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    nom = lambda t: x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, t)])  # noqa: E731
    k_ca, k = (rsa.generate_private_key(65537, 2048) for _ in range(2))

    def faire(sujet, cle, *ext):
        b = x509.CertificateBuilder().subject_name(nom(sujet)).issuer_name(nom("Autorité d'essai")).public_key(cle.public_key())
        b = b.serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(hours=1)).not_valid_after(now + datetime.timedelta(days=2))
        for e, critique in ext:
            b = b.add_extension(e, critique)
        return b.sign(k_ca, hashes.SHA256()).public_bytes(s.Encoding.PEM)
    ca = faire("Autorité d'essai", k_ca, (x509.BasicConstraints(ca=True, path_length=None), True))
    (d / "ca.pem").write_bytes(ca)
    (d / "cert.pem").write_bytes(faire(HOTE, k, (x509.SubjectAlternativeName([x509.DNSName(HOTE), x509.IPAddress(ipaddress.ip_address("192.0.2.7"))]), False)))
    (d / "cle.pem").write_bytes(k.private_bytes(s.Encoding.PEM, s.PrivateFormat.TraditionalOpenSSL, s.NoEncryption()))
    return ca.decode()


def docker(*a, entree: str | None = None) -> str:
    r = subprocess.run(["docker", *a], capture_output=True, text=True, encoding="utf-8", input=entree)
    if r.returncode:
        raise RuntimeError(f"docker {a[0]} : {r.stderr[-1500:]}{r.stdout[-1500:]}")
    return r.stdout


def samba(*a) -> None:
    docker("exec", NOM, "samba-tool", *a)


def modifier(ldif: str, outil: str = "ldapmodify") -> None:
    docker("exec", "-i", NOM, outil, "-x", "-H", "ldapi:///", "-D", "cn=racine,dc=essai,dc=test", "-w", "racine-jetable", entree=ldif)


def demarrer_annuaire() -> None:
    subprocess.run(["docker", "rm", "-f", NOM], capture_output=True)
    plus = ["--privileged", "--hostname", "annuaire"] if GENRE == "samba" else []
    docker("run", "-d", "--name", NOM, *plus, "-p", f"127.0.0.1:{TLS}:636", "-p", f"127.0.0.1:{CLAIR}:389", "-v", f"{T / 'essai'}:/essai:ro",
           "-e", "LANG=C.UTF-8", IMAGE, "sh", f"/essai/{GENRE}.sh")
    t = time.time()
    while "ANNUAIRE PRET" not in (j := subprocess.run(["docker", "logs", NOM], capture_output=True, text=True).stdout):
        if time.time() - t > 300 or docker("inspect", "-f", "{{.State.Running}}", NOM).strip() != "true":
            r = subprocess.run(["docker", "logs", NOM], capture_output=True, text=True)
            raise RuntimeError("annuaire non démarré :\n" + j[-3000:] + r.stderr[-3000:])
        time.sleep(1)
    dire(f"{GENRE} démarré", f"{time.time() - t:.0f} s")


ca = certificats(T / "essai/tls")
for f in ("openldap.sh", "samba.sh", "annuaire.ldif"):
    (T / "essai" / f).write_bytes((ICI / f).read_bytes())
demarrer_annuaire()

AD = GENRE == "samba"
BASE = "dc=essai,dc=test"
LECTEUR = "lecteur@essai.test" if AD else f"cn=lecteur,{BASE}"
GROUPE = "CN=Ingénieurs,CN=Users,DC=essai,DC=test" if AD else f"cn=Ingénieurs,ou=groupes,{BASE}"
CONF = {"enabled": True, "url": f"ldaps://{HOTE}:{TLS}", "baseDn": BASE, "bindDn": LECTEUR, "bindPassword": "Lecteur-jetable-1", "caPem": ca}
if not AD:
    CONF |= {"userFilter": "(&(objectClass=person)(|(uid={login})(mail={login})))", "idAttribute": "entryUUID"}

with Seydam(T / "données") as S:
    chef = S.administrateur()

    def essai(login: str = "", **k) -> dict:
        r = chef.post("/api/iam/ldap/test", json={"config": {**CONF, **k}, "login": login})
        assert r.status_code == 200, r.text
        return r.json()

    def regler(**k) -> None:
        r = chef.put("/api/iam/ldap", json={**CONF, **k})
        assert r.status_code == 200, r.text

    def entrer(login: str, mot: str = MOT):
        c = S.client()
        return c, c.post("/api/auth/ldap/login", json={"name": login, "password": mot})

    def refuse(login: str, mot: str, code: int, quoi: str, contient: str = "") -> None:
        r = entrer(login, mot)[1]
        verifier(r.status_code == code and contient in r.text, quoi, f"{r.status_code} {r.text[:200]}")

    # ── Chiffrement ──
    r = essai(caPem="")
    verifier(not r["ok"] and "non reconnu" in str(r), "certificat d'une autorité inconnue refusé", r)
    r = essai(url=f"ldaps://localhost:{TLS}")
    verifier(not r["ok"] and "au nom de" in str(r), "certificat d'un autre nom refusé", r)
    r = essai(url=f"ldap://{HOTE}:{CLAIR}", startTls=False)
    verifier(not r["ok"] and "non chiffrée" in str(r), "liaison en clair refusée", r)
    r = essai(url=f"ldaps://{HOTE}:{CLAIR}")
    verifier(not r["ok"], "ldaps:// sur le port en clair : erreur lisible", r)
    r = essai(bindPassword="faux")
    verifier(not r["ok"] and "Compte de lecture refusé" in str(r), "mauvais compte de lecture signalé", r)
    r = essai(baseDn="dc=ailleurs,dc=test")
    verifier(not r["ok"], "mauvaise base de recherche : erreur lisible", r)
    for url in (f"ldaps://{HOTE}:{TLS}", f"ldap://{HOTE}:{CLAIR}"):
        r = essai("zoe", url=url)
        verifier(r["ok"] and r["person"]["name"] == "Zoé Lefèvre" and r["person"]["email"] == "zoe@essai.test" and GROUPE.lower() in [g.lower() for g in r["person"]["groups"]],
                 "personne et groupes lus par " + ("ldaps://" if url.startswith("ldaps") else "StartTLS"), r)
    verifier(not essai("personne-inconnue")["ok"], "personne inconnue signalée")

    # ── Connexion ──
    tid = chef.post("/api/iam/teams", json={"name": "Équipe technique"}).json()["id"]
    role = "administrateur"
    regler(groupMap=[{"group": GROUPE, "role": role, "teams": [tid]}])
    c, r = entrer("zoe")
    verifier(r.status_code == 200, "connexion", r.text[:300])
    u = r.json()["user"]
    verifier(u["role"] == role and u["display"] == "Zoé Lefèvre" and c.get("/api/conversations").status_code == 200, "compte créé, rôle donné par le groupe, session ouverte", u["role"])
    membres = next(t for t in chef.get("/api/iam").json()["teams"] if t["id"] == tid)
    verifier(u["id"] in str(membres), "équipe donnée par le groupe")
    refuse("zoe", "un mauvais mot de passe", 401, "mauvais mot de passe refusé")
    refuse("zoe", "", 401, "mot de passe vide refusé")
    refuse("*", MOT, 401, "caractère générique refusé")
    refuse("zoe)(uid=*", MOT, 401, "filtre détourné refusé")
    if AD:
        verifier(entrer("ESSAI\\zoe")[1].json()["user"]["id"] == u["id"], "DOMAINE\\nom : même compte")
        # groupes imbriqués, par la règle d'appartenance d'Active Directory
        r = essai("zoe", groupFilter="(member:1.2.840.113556.1.4.1941:={dn})")
        verifier(r["ok"] and any("technique" in g.lower() for g in r["person"]["groups"]), "groupes imbriqués lus", r)
        samba("user", "rename", "zoe", "--samaccountname=zoe.martin", "--surname=Martin", "--force-new-cn=Zoé Martin (Paris)")
        nouveau = "zoe.martin"
    else:
        verifier(entrer("zoe@essai.test")[1].json()["user"]["id"] == u["id"], "connexion par l'adresse : même compte")
        r = essai("zoe", groupFilter="(member={dn})", groupBase=f"ou=groupes,{BASE}")
        verifier(r["ok"] and len(r["person"]["groups"]) == 1, "groupes cherchés par filtre, nom avec virgule et parenthèses", r)
        modifier("dn: cn=Lefèvre\\, Zoé (Paris),ou=gens,dc=essai,dc=test\nchangetype: modify\nreplace: uid\nuid: zoe.martin\n\n"
                 "dn: cn=Lefèvre\\, Zoé (Paris),ou=gens,dc=essai,dc=test\nchangetype: modrdn\nnewrdn: cn=Zoé Martin\ndeleteoldrdn: 1\n")
        modifier(f"dn: {GROUPE}\nchangetype: modify\nreplace: member\nmember: cn=Zoé Martin,ou=gens,dc=essai,dc=test\n")
        nouveau = "zoe.martin"
    r = entrer(nouveau)[1]
    verifier(r.status_code == 200 and r.json()["user"]["id"] == u["id"] and r.json()["user"]["role"] == role, "personne renommée dans l'annuaire : même compte, même rôle", r.text[:200])

    # ── Retrait du groupe ──
    if AD:
        samba("group", "removemembers", "Ingénieurs", nouveau)
    else:
        modifier(f"dn: {GROUPE}\nchangetype: modify\nreplace: member\nmember: uid=yves,ou=gens,{BASE}\n")
    r = entrer(nouveau)[1]
    verifier(r.status_code == 200 and r.json()["user"]["role"] == "membre", "sortie du groupe : rôle par défaut", r.text[:200])
    verifier(u["id"] not in str(next(t for t in chef.get("/api/iam").json()["teams"] if t["id"] == tid)), "sortie du groupe : équipe retirée")

    # ── Compte désactivé ──
    c2, r = entrer("yves")
    verifier(r.status_code == 200 and c2.get("/api/conversations").status_code == 200, "deuxième personne connectée")
    if AD:
        samba("user", "disable", "yves")
        refuse("yves", MOT, 403, "compte désactivé refusé", "désactivé")
        verifier(c2.get("/api/conversations").status_code == 401, "compte désactivé : sa session ouverte est coupée")
        refuse("nina", MOT, 403, "mot de passe à changer : message clair", "expiré")
        for _ in range(3):
            refuse("omar", "un mauvais mot de passe", 401, "mauvais mot de passe")
        refuse("omar", MOT, 401, "compte verrouillé par le domaine refusé")
        verifier("verrouille_annuaire" in chef.get("/api/auth/admin/audit").text, "verrouillage noté dans le journal")
        modele, qui = "ESSAI\\{login}", nouveau
    else:
        modifier(f"dn: uid=yves,ou=gens,{BASE}\nchangetype: modify\nreplace: pwdAccountLockedTime\npwdAccountLockedTime: 000001010000Z\n")
        refuse("yves", MOT, 401, "compte verrouillé refusé")
        modifier(f"dn: uid=yves,ou=gens,{BASE}\nchangetype: modify\ndelete: pwdAccountLockedTime\n")
        modele, qui = f"uid={{login}},ou=gens,{BASE}", "yves"

    # ── Sans compte de lecture ──
    regler(bindDn="", bindPassword="", userTemplate=modele)
    r = entrer(qui)[1]
    verifier(r.status_code == 200, "connexion sans compte de lecture", r.text[:200])

    # ── Annuaire arrêté ──
    regler()
    docker("stop", "-t", "2", NOM)
    t = time.time()
    refuse("zoe", MOT, 503, "annuaire arrêté : message clair")
    r = S.client().post("/api/auth/login", json={"name": "chef", "password": MDP})
    verifier(r.status_code == 200, "compte local utilisable, annuaire arrêté", f"{time.time() - t:.1f} s")
    verifier(not any(MOT in f.read_text("utf-8", "replace") for f in S.home.rglob("*") if f.is_file() and f.suffix in (".json", ".jsonl", ".log")), "aucun mot de passe d'annuaire enregistré")
if not os.environ.get("GARDER"):
    subprocess.run(["docker", "rm", "-f", NOM], capture_output=True)
print(f"{GENRE} : tout est vérifié.")
