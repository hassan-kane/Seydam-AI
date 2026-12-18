"""Sentinelle : collecteurs (jeux de données synthétiques Windows, macOS, Linux), vérifications déterministes, note,
programmes qui communiquent, comparaison, stockage, lecture seule, permissions, accord, gouvernance « secret ».

Aucun test ne lit la vraie machine : tous les collecteurs reçoivent un ExecuteurFixtures (sorties de commandes
imitées). Un test vérifie au contraire que l'exécuteur réel n'est jamais appelé en mode démonstration.
"""
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from seydam import sentinelle  # noqa: E402
from seydam.sentinelle import base, collecteurs_protection as cp, collecteurs_reseau as cr, collecteurs_systeme as cs, demo, ipinfo, rapport, textes, verifications  # noqa: E402
from seydam.sentinelle.base import Contexte, ExecuteurFixtures  # noqa: E402

NOW = time.mktime((2026, 12, 18, 12, 0, 0, 0, 0, -1))
TOUTES = list(sentinelle.CATEGORIES)


def jeu(systeme, **surcharges):
    d = demo.jeu(systeme, NOW)
    d.update(surcharges)   # chaque surcharge remplace la clé entière (dictionnaire complet attendu)
    return d


def ex_de(systeme, **s):
    return ExecuteurFixtures(jeu(systeme, **s))


def ctx_de(systeme, **s):
    return Contexte(ex_de(systeme, **s), {"maintenant": NOW})


def analyser(systeme, cats=None, **s):
    return rapport.analyser(ex_de(systeme, **s), cats or TOUTES, maintenant=NOW)


def codes(rap, niveau=None):
    return {c["code"] for c in rap["constats"] if niveau is None or c["niveau"] == niveau}


def un(rap, code):
    return next(c for c in rap["constats"] if c["code"] == code)


@pytest.fixture
def home(tmp_path, monkeypatch):
    from seydam.config import P
    assert ".seydam-ai" not in str(tmp_path)
    monkeypatch.setattr(P, "home", tmp_path)
    monkeypatch.setattr(P, "conversations", tmp_path / "conversations")
    monkeypatch.setattr(P, "logs", tmp_path / "logs")
    return tmp_path


# ── Registre et architecture ──────────────────────────────────────────────────
def test_registre_complet_et_multiplateforme():
    attendu = {"reseau", "parefeu", "antivirus", "mises_a_jour", "chiffrement", "demarrage", "services", "comptes", "partages"}
    assert attendu <= set(sentinelle.CATEGORIES)
    assert TOUTES[0] == "reseau"   # ordre d'affichage : le réseau d'abord
    for cat in attendu:
        cols = [c for c in sentinelle.COLLECTEURS.values() if c.categorie == cat]
        assert cols, cat
        for col in cols:
            assert set(col.systemes) == {"windows", "macos", "linux"}, col.id
            for s in col.systemes:   # ce qui sera lu, et les commandes, sont annoncés pour chaque système
                assert col.lit.get(s) and col.commandes.get(s), (col.id, s)
    assert {v.categories[0] for v in sentinelle.VERIFICATIONS.values()} >= attendu


def test_extension_nouveau_collecteur_et_verification(monkeypatch):
    """Un nouveau diagnostic s'ajoute sans toucher au reste : une catégorie, un collecteur, une vérification."""
    monkeypatch.setattr(base, "CATEGORIES", dict(base.CATEGORIES))
    monkeypatch.setattr(base, "COLLECTEURS", dict(base.COLLECTEURS))
    monkeypatch.setattr(base, "VERIFICATIONS", dict(base.VERIFICATIONS))
    monkeypatch.setattr(rapport, "CATEGORIES", base.CATEGORIES)
    monkeypatch.setattr(rapport, "COLLECTEURS", base.COLLECTEURS)
    monkeypatch.setattr(rapport, "VERIFICATIONS", base.VERIFICATIONS)
    base.categorie("disque", "Disque", "Espace libre.", defaut=False)

    @base.collecteur("disque", "disque", lit={s: ["Espace libre"] for s in base.SYSTEMES}, commandes={s: ["df"] for s in base.SYSTEMES})
    def _c(ctx):
        r = ctx.ex.cmd("disque.df", ["df"])
        return {"etat": "ok", "libre": int(r.out)} if r.ok else base.indisponible("absent")

    @base.verification("disque", "disque")
    def _v(d, ctx):
        return [base.constat("maj.ok", "attention" if d["disque"]["libre"] < 10 else "ok", "disque")]

    ex = ex_de("linux", commandes={**jeu("linux")["commandes"], "disque.df": "5"})
    r = rapport.analyser(ex, ["disque"], maintenant=NOW)
    assert r["donnees"]["disque"]["libre"] == 5 and un(r, "maj.ok")["niveau"] == "attention"
    assert "disque" in {c["id"] for c in rapport.plan(ex)["categories"]}


# ── Réseau ────────────────────────────────────────────────────────────────────
def test_reseau_windows():
    d = cr.collecter_reseau(ctx_de("windows"))
    assert d["etat"] == "partiel"   # sans droits administrateur, un programme n'est pas visible
    ports = {(e["proto"], e["port"]): e for e in d["ecoute"]}
    assert ports[("tcp", 445)]["programme"] == "System" and ports[("tcp", 3389)]["programme"] == "svchost"
    assert ("udp", 5353) in ports
    assert not any(c["lport"] == 50180 for c in d["connexions"])   # état « Bound » ignoré
    chrome = [c for c in d["connexions"] if c["programme"] == "chrome" and c["etat"] == "etablie"]
    assert len(chrome) == 4 and chrome[0]["chemin"].endswith("chrome.exe")
    assert any(c["etat"] == "autre" for c in d["connexions"])   # TimeWait
    assert d["sansProgramme"] == 2


def test_reseau_windows_objet_unique_et_admin():
    """PowerShell rend un objet seul (pas une liste) quand il n'y a qu'un élément ; avec droits admin : « ok »."""
    out = json.dumps({"tcp": {"a": "0.0.0.0", "b": 22, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 10},
                      "udp": None, "proc": {"i": 10, "n": "sshd.exe", "c": "C:\\x\\sshd.exe"}})
    d = cr.analyser_windows(out, admin=True)
    assert d["etat"] == "ok" and d["ecoute"][0]["programme"] == "sshd" and d["connexions"] == []


def test_reseau_macos_lsof():
    d = cr.collecter_reseau(ctx_de("macos"))
    assert d["etat"] == "ok"
    ec = {(e["programme"], e["port"]) for e in d["ecoute"]}
    assert ("postgres", 5432) in ec and ("llama-server", 8090) in ec and ("mDNSResponder", 5353) in ec
    apsd = next(c for c in d["connexions"] if c["programme"] == "apsd")
    assert apsd["distant"] == "2620:149:a44::2" and apsd["dport"] == 5223 and apsd["etat"] == "etablie"
    assert {c["programme"] for c in d["connexions"]} == {"Safari", "Dropbox", "Slack", "apsd"}


def test_reseau_linux_ss():
    d = cr.collecter_reseau(ctx_de("linux"))
    ec = {e["port"]: e for e in d["ecoute"]}
    assert ec[53]["adresse"] == "127.0.0.53" and ec[53]["programme"] == "systemd-resolve"
    assert ec[22]["programme"] == "sshd" and ec[6379]["programme"] is None and ec[21]["adresse"] == "0.0.0.0"
    ff = [c for c in d["connexions"] if c["programme"] == "firefox"]
    assert len(ff) == 2 and ff[0]["dport"] == 443
    assert any(c["etat"] == "autre" for c in d["connexions"])   # TIME-WAIT
    assert d["etat"] == "partiel"


@pytest.mark.parametrize("systeme,cle", [("windows", "windows.reseau"), ("macos", "macos.lsof"), ("linux", "linux.ss")])
def test_reseau_degradation(systeme, cle):
    cmds = jeu(systeme)["commandes"]
    assert cr.collecter_reseau(ctx_de(systeme, commandes={k: v for k, v in cmds.items() if k != cle})) == {"etat": "indisponible", "raison": "absent"}
    assert cr.collecter_reseau(ctx_de(systeme, commandes={**cmds, cle: {"delai": True}}))["raison"] == "delai"
    if systeme == "windows":
        assert cr.collecter_reseau(ctx_de(systeme, commandes={**cmds, cle: "pas du json"}))["raison"] == "erreur"


# ── Pare-feu, antivirus, mises à jour, chiffrement ────────────────────────────
def test_parefeu_windows_profils_et_tiers():
    d = cp.collecter_parefeu(ctx_de("windows"))
    assert d["actif"] and d["profilsInactifs"] == ["Public"] and not d["tiers"]
    tous_off = json.dumps({"p": [{"n": x, "e": "False", "i": "Block"} for x in ("Domain", "Private", "Public")], "x": []})
    assert cp.parefeu_windows(tous_off)["actif"] is False
    tiers = json.dumps({"p": [{"n": "Public", "e": "False", "i": "Block"}], "x": [{"n": "Pare-feu Tiers", "s": 266240}]})
    assert cp.parefeu_windows(tiers)["actif"] and cp.parefeu_windows(tiers)["tiers"]
    entrant = json.dumps({"p": [{"n": "Private", "e": "True", "i": "Allow"}], "x": []})
    assert cp.parefeu_windows(entrant)["entrantAutorise"] == ["Private"]


def test_etat_securitycenter():
    assert cp.etat_securitycenter(397568) == (True, True)     # 0x061100 : actif, à jour
    assert cp.etat_securitycenter(393472) == (False, True)    # 0x060100 : inactif
    assert cp.etat_securitycenter(397584) == (True, False)    # 0x061110 : actif, pas à jour


def test_parefeu_macos_et_linux():
    m = cp.collecter_parefeu(ctx_de("macos"))
    assert m["actif"] is False and m["furtif"] is False
    m2 = cp.collecter_parefeu(ctx_de("macos", commandes={**jeu("macos")["commandes"], "macos.parefeu.etat": "Firewall is enabled. (State = 1)\n"}))
    assert m2["actif"] is True
    li = cp.collecter_parefeu(ctx_de("linux"))
    assert li["outil"] == "ufw" and li["actif"] is False   # ufw.conf ENABLED=no (lu sans droits)
    on = cp.collecter_parefeu(ctx_de("linux", fichiers={**jeu("linux")["fichiers"], "/etc/ufw/ufw.conf": "ENABLED=yes\n"}))
    assert on["actif"] is True
    fw = jeu("linux")
    fw["fichiers"].pop("/etc/ufw/ufw.conf")
    fw["commandes"]["linux.systemctl.parefeu"] = {"rc": 3, "out": "inactive\nactive\ninactive\n"}
    assert cp.collecter_parefeu(Contexte(ExecuteurFixtures(fw)))["outil"] == "firewalld"
    rien = jeu("linux")
    rien["fichiers"].pop("/etc/ufw/ufw.conf")
    rien["commandes"]["linux.systemctl.parefeu"] = {"rc": 3, "out": "inactive\ninactive\ninactive\n"}
    assert cp.collecter_parefeu(Contexte(ExecuteurFixtures(rien)))["aucunOutil"]


def test_antivirus_trois_systemes():
    w = cp.collecter_antivirus(ctx_de("windows"))
    assert w["actif"] and w["tempsReel"] is True and w["signaturesJours"] == 2 and w["produits"][0]["nom"] == "Windows Defender"
    off = json.dumps({"d": {"svc": True, "av": True, "rt": False, "age": 12}, "x": []})
    o = cp.antivirus_windows(off)
    assert o["tempsReel"] is False and o["signaturesJours"] == 12 and o["produits"][0]["nom"] == "Microsoft Defender Antivirus"
    tiers = json.dumps({"d": {"svc": True, "av": False, "rt": False, "age": 40}, "x": [{"n": "Antivirus Tiers", "s": 266240}]})
    t = cp.antivirus_windows(tiers)   # Defender passif derrière un autre antivirus : ni « temps réel off », ni signatures
    assert t["actif"] and t["tempsReel"] is True and t["signaturesJours"] is None
    assert cp.antivirus_windows(json.dumps({"x": []}))["actif"] is False
    m = cp.collecter_antivirus(ctx_de("macos"))
    assert m["gatekeeper"] is True and m["sip"] is True and m["produits"][0]["version"] == "5287"
    li = cp.collecter_antivirus(ctx_de("linux"))
    assert li["actif"] is False and li["facultatif"]


def test_mises_a_jour_trois_systemes():
    w = cp.collecter_maj(ctx_de("windows"))
    assert w["joursDepuis"] == 62 and w["redemarrage"] and "Windows 11" in w["version"] and w["correctifs"] == 2
    m = cp.collecter_maj(ctx_de("macos"))
    assert m["joursDepuis"] == 20 and m["enAttente"] == 2 and m["auto"] is True and m["version"] == "macOS 15.2"
    li = cp.collecter_maj(ctx_de("linux"))
    assert li["enAttente"] == 3 and li["securite"] == 2 and li["redemarrage"] and li["auto"] is True and li["joursDepuis"] == 3
    assert li["version"] == "Ubuntu 24.04.1 LTS"
    sans_apt = jeu("linux"); sans_apt["commandes"].pop("linux.apt")
    p = cp.collecter_maj(Contexte(ExecuteurFixtures(sans_apt), {"maintenant": NOW}))
    assert p["etat"] == "partiel" and p["enAttente"] is None   # dnf & co : compter interrogerait le réseau → non fait


def test_chiffrement_trois_systemes():
    w = cp.collecter_chiffrement(ctx_de("windows"))
    assert w["etat"] == "partiel" and w["systeme"] is False   # lu sans droits par l'Explorateur
    sans = json.dumps({"sd": "C:", "err": "droits"})
    assert cp.chiffrement_windows(sans) == {"etat": "indisponible", "raison": "droits", "outil": "BitLocker"}
    admin = json.dumps({"sd": "C:", "v": [{"m": "C:", "p": "On", "s": "FullyEncrypted", "t": "OperatingSystem", "e": "XtsAes128"},
                                          {"m": "D:", "p": "Off", "s": "FullyDecrypted", "t": "Data", "e": "None"}]})
    a = cp.chiffrement_windows(admin)
    assert a["systeme"] is True and a["volumes"][1]["chiffre"] is False and a["volumes"][1]["methode"] is None
    susp = json.dumps({"sd": "C:", "v": {"m": "C:", "p": "Off", "s": "FullyEncrypted", "t": "OperatingSystem", "e": "XtsAes256"}})
    assert cp.chiffrement_windows(susp)["suspendu"] is True
    assert cp.collecter_chiffrement(ctx_de("macos"))["systeme"] is True
    assert cp.collecter_chiffrement(ctx_de("linux"))["systeme"] is False
    luks = json.dumps({"blockdevices": [{"name": "sda", "type": "disk", "children": [{"name": "sda2", "type": "part", "fstype": "crypto_LUKS", "children": [
        {"name": "luks-1", "type": "crypt", "fstype": "ext4", "mountpoint": "/"}]}]}]})
    assert cp.chiffrement_lsblk(luks)["systeme"] is True   # ancien lsblk : « mountpoint » au singulier


# ── Démarrage, services, comptes, partages ────────────────────────────────────
def test_demarrage_services_comptes_partages_windows():
    c = ctx_de("windows")
    assert [e["nom"] for e in cs.collecter_demarrage(c)["elements"]] == ["OneDrive", "Spotify", "SecurityHealth", "syncdrv"]
    sv = cs.collecter_services(c)["elements"]
    assert {e["etat"] for e in sv} == {"actif", "arrete"} and next(e for e in sv if e["nom"] == "wuauserv")["demarrage"] == "manuel"
    co = cs.collecter_comptes(c)
    assert [a["nom"] for a in co["admins"]] == ["DEMO\\demo", "DEMO\\Administrateur"] and co["invite"] is False and co["adminIntegre"] is True
    pa = cs.collecter_partages(c)
    assert {s["nom"]: s["special"] for s in pa["partages"]} == {"ADMIN$": True, "C$": True, "IPC$": True, "Photos": False}
    assert pa["bureauDistant"] is True and pa["smb1"] is False


def test_demarrage_services_comptes_partages_macos():
    c = ctx_de("macos")
    noms = {e["nom"] for e in cs.collecter_demarrage(c)["elements"]}
    assert noms == {"com.getdropbox.dropbox", "com.example.vpnhelper", "homebrew.mxcl.postgresql", "com.demo.updater"}
    sv = cs.collecter_services(c)["elements"]
    assert next(e for e in sv if e["nom"] == "com.apple.screensharing")["etat"] == "arrete"
    assert [a["nom"] for a in cs.collecter_comptes(c)["admins"]] == ["demo"]   # root écarté
    pa = cs.collecter_partages(c)
    assert pa["partages"] == [{"nom": "Public", "chemin": "/Users/demo/Public", "description": "", "type": "disque", "special": False}]
    assert pa["ssh"] is True and pa["partageEcran"] is False


def test_demarrage_services_comptes_partages_linux():
    c = ctx_de("linux")
    noms = [e["nom"] for e in cs.collecter_demarrage(c)["elements"]]
    assert "vsftpd" in noms and "gnome-keyring-ssh" in noms
    assert {e["nom"] for e in cs.collecter_services(c)["elements"]} == {"cron", "ssh", "redis-server"}
    assert [a["nom"] for a in cs.collecter_comptes(c)["admins"]] == ["demo", "backup"]
    pa = cs.collecter_partages(c)
    assert [(s["nom"], s["chemin"]) for s in pa["partages"]] == [("/srv/partage", "/srv/partage"), ("musique", "/srv/musique")]
    assert pa["ssh"] is True


def test_collecteur_qui_plante_ne_casse_pas_l_analyse(monkeypatch):
    col = sentinelle.COLLECTEURS["services"]
    monkeypatch.setattr(col, "fn", lambda ctx: 1 / 0)
    r = analyser("linux")
    assert r["lectures"]["services"]["etat"] == "indisponible" and r["donnees"]["services"]["raison"] == "erreur"
    assert any(c["code"] == "lecture.indisponible" and c["categorie"] == "services" for c in r["constats"])
    assert r["lectures"]["reseau"]["etat"] in ("ok", "partiel")


# ── Vérifications déterministes et note ───────────────────────────────────────
def test_verifications_windows():
    r = analyser("windows")
    assert un(r, "parefeu.profils_inactifs")["niveau"] == "critique" and "Public" in un(r, "parefeu.profils_inactifs")["vars"]["profils"]
    assert "Set-NetFirewallProfile -Profile Public -Enabled True" in un(r, "parefeu.profils_inactifs")["commandes"]
    ports = {c["vars"]["port"]: c["niveau"] for c in r["constats"] if c["code"] == "reseau.port"}
    assert ports == {445: "info", 3389: "attention", 5900: "critique"}   # 135 n'est pas un port signalé ; 8090 n'écoute que cette machine
    assert un(r, "maj.anciennes")["niveau"] == "attention" and un(r, "maj.anciennes")["vars"]["jours"] == 62
    assert {"maj.redemarrage", "chiffrement.non", "demarrage.suspect", "services.suspect", "comptes.admin_integre",
            "partages.dossiers", "partages.bureau_distant", "antivirus.ok", "reseau.clair", "reseau.sans_programme"} <= codes(r)
    assert un(r, "demarrage.suspect")["elements"] == ["syncdrv"] and un(r, "services.suspect")["elements"] == ["SyncDrvSvc"]
    assert un(r, "partages.dossiers")["elements"] == ["Photos"]   # partages administratifs ($) ignorés
    assert "AnyDesk" in un(r, "services.acces_distant")["vars"]["noms"]
    # chaque constat cite ses preuves et renvoie à des textes existants
    for c in r["constats"]:
        assert c["code"] in textes.CONSTATS and c["preuves"], c["code"]
    # ordre : critiques d'abord
    niv = [c["niveau"] for c in r["constats"]]
    assert niv == sorted(niv, key=["critique", "attention", "info", "ok"].index)


def test_verifications_macos_et_linux():
    m = analyser("macos")
    assert un(m, "parefeu.inactif")["niveau"] == "critique" and "parefeu.furtif" not in codes(m)   # furtif : seulement si le pare-feu est actif
    assert {c["vars"]["port"] for c in m["constats"] if c["code"] == "reseau.port"} == {5432}
    assert {"maj.en_attente", "partages.dossiers", "partages.ssh", "chiffrement.ok", "antivirus.ok"} <= codes(m)
    li = analyser("linux")
    assert {c["vars"]["port"]: c["niveau"] for c in li["constats"] if c["code"] == "reseau.port"} == {21: "critique", 22: "info", 6379: "attention"}
    assert un(li, "maj.securite")["niveau"] == "critique" and un(li, "maj.securite")["vars"]["n"] == 2
    assert un(li, "antivirus.linux")["niveau"] == "info"   # pas d'antivirus sous Linux : information, pas critique
    assert "sudo ufw enable" in un(li, "parefeu.inactif")["commandes"]


def test_seuils_et_cas_limites():
    c = Contexte(ExecuteurFixtures({"systeme": "windows"}))
    d = {"mises_a_jour": {"etat": "ok", "joursDepuis": 100, "derniere": "2026-09-09"}}
    assert verifications.v_maj(d, c)[0]["niveau"] == "critique"
    d = {"mises_a_jour": {"etat": "ok", "joursDepuis": 10, "derniere": "2026-12-08", "enAttente": None}}
    assert verifications.v_maj(d, c)[0]["code"] == "maj.ok"
    d = {"antivirus": {"etat": "ok", "actif": True, "tempsReel": False, "signaturesJours": 9, "produits": [{"nom": "Microsoft Defender Antivirus", "actif": True}]}}
    assert [x["code"] for x in verifications.v_antivirus(d, c)] == ["antivirus.temps_reel", "antivirus.signatures"]
    d = {"comptes": {"etat": "ok", "admins": [{"nom": f"u{i}", "type": "utilisateur"} for i in range(5)], "invite": True}}
    assert {x["code"] for x in verifications.v_comptes(d, c)} == {"comptes.invite", "comptes.nombreux"}
    d = {"chiffrement": {"etat": "indisponible", "raison": "droits", "outil": "BitLocker"}}
    assert verifications.v_chiffrement(d, c)[0]["code"] == "chiffrement.inconnu"
    d = {"partages": {"etat": "ok", "partages": [], "smb1": True}}
    assert verifications.v_partages(d, c)[0]["niveau"] == "critique"
    # une catégorie illisible ne produit aucun faux constat
    for v in sentinelle.VERIFICATIONS.values():
        assert all(x["code"] == "chiffrement.inconnu" for x in v.fn({k: {"etat": "indisponible", "raison": "droits"} for k in v.categories}, c))
    assert verifications.expose("0.0.0.0") and verifications.expose("::") and verifications.expose("192.168.1.2")
    assert not verifications.expose("127.0.0.1") and not verifications.expose("::1")


def test_note():
    assert rapport.note([]) == (100, "bon")
    assert rapport.note([{"niveau": "critique"}]) == (75, "moyen")
    assert rapport.note([{"niveau": "attention"}] * 2 + [{"niveau": "info"}, {"niveau": "ok"}]) == (85, "bon")
    assert rapport.note([{"niveau": "critique"}] * 3)[1] == "faible"
    n, _ = rapport.note([{"niveau": "critique"}] * 40)
    assert 0 <= n < 1
    assert analyser("macos")["note"] > analyser("windows")["note"]


# ── Adresses : portée, base locale, résolution inverse en option ──────────────
def test_portee():
    assert ipinfo.portee("127.0.0.1") == "machine" and ipinfo.portee("::1") == "machine" and ipinfo.portee("0.0.0.0") == "machine"
    assert ipinfo.portee("192.168.1.3") == "locale" and ipinfo.portee("10.0.0.1") == "locale" and ipinfo.portee("fe80::1%eth0") == "locale"
    assert ipinfo.portee("100.64.1.1") == "locale"   # CGNAT
    assert ipinfo.portee("224.0.0.251") == "multidiffusion"
    assert ipinfo.portee("142.250.74.110") == "publique" and ipinfo.portee("::ffff:142.250.74.110") == "publique"
    assert ipinfo.portee("pas une ip") == "inconnue"


def test_base_locale_et_programmes(home):
    d = home / "sentinelle"
    d.mkdir()
    (d / "ip2asn-v4.tsv").write_text("142.250.0.0\t142.251.255.255\t15169\tUS\tEXEMPLE-MOTEUR\n13.104.0.0\t13.107.255.255\t8075\tUS\tEXEMPLE-LOGICIEL\n"
                                     "1.0.0.0\t1.0.0.255\t0\tNone\tNot routed\n", encoding="utf-8")
    assert ipinfo.base(d).chercher("142.250.74.110") == ("US", "EXEMPLE-MOTEUR") and ipinfo.base(d).chercher("8.8.8.8") is None
    r = analyser("windows")
    chrome = next(p for p in r["programmes"] if p["nom"] == "chrome")
    dst = {x["ip"]: x for x in chrome["destinations"]}
    assert dst["142.250.74.110"]["n"] == 2 and dst["142.250.74.110"]["org"] == "EXEMPLE-MOTEUR" and dst["142.250.74.110"]["pays"] == "US"
    assert "pays" not in dst["151.101.1.140"]
    assert chrome["profil"]["profil"] == "navigateur" and chrome["publiques"] == 3
    svchost = next(p for p in r["programmes"] if p["nom"] == "svchost")
    assert [e["port"] for e in svchost["ecoute"]] == [135, 3389]
    system = next(p for p in r["programmes"] if p["nom"] == "System")
    assert system["locales"] == 1 and system["publiques"] == 0
    assert not any(p["nom"] == "llama-server" for p in r["programmes"])   # n'écoute que cette machine
    assert r["donnees"]["reseau"]["enrichi"] == {"baseLocale": True, "dnsInverse": False}
    assert rapport.plan(ExecuteurFixtures(jeu("windows")))["baseLocale"] is True


def test_resolution_inverse_seulement_si_demandee():
    appels = []

    def dns(ip):
        appels.append(ip)
        return "serveur.exemple" if ip.startswith("142.") else None
    r = rapport.analyser(ex_de("windows"), ["reseau"], maintenant=NOW, dns=dns)
    assert appels == [] and r["options"]["dnsInverse"] is False   # désactivée par défaut : aucune requête
    r = rapport.analyser(ex_de("windows"), ["reseau"], {"dnsInverse": True}, maintenant=NOW, dns=dns)
    assert appels and all(ipinfo.portee(ip) == "publique" for ip in appels)   # jamais d'adresse locale envoyée au DNS
    chrome = next(p for p in r["programmes"] if p["nom"] == "chrome")
    assert next(d for d in chrome["destinations"] if d["ip"] == "142.250.74.110")["nom"] == "serveur.exemple"
    lent = ipinfo.noms_inverses(["142.250.74.110"], delai=0.2, resoudre=lambda ip: time.sleep(2) or "trop tard")
    assert lent == {}   # délai global respecté


# ── Lecture seule ─────────────────────────────────────────────────────────────
INTERDITS = ("Set-", "Remove-", "Disable-", "Enable-", "Stop-", "Start-", "Restart-", "Add-", "Install-", "Uninstall-", "Update-",
             "Invoke-WebRequest", "Invoke-RestMethod", "--set", "reg add", "netsh", "Out-File", "> ")


def test_collecteurs_en_lecture_seule():
    """Les scripts et commandes des collecteurs ne contiennent aucun verbe qui modifie le système ou sort sur le réseau."""
    for mod in (cr, cp, cs):
        for nom, val in vars(mod).items():
            if nom.startswith("PS_") or isinstance(val, list) and val and all(isinstance(x, str) for x in val):
                txt = val if isinstance(val, str) else " ".join(val)
                assert not any(x in txt for x in INTERDITS), (mod.__name__, nom)
    for col in sentinelle.COLLECTEURS.values():
        for cmds in col.commandes.values():
            assert not any(x in c for c in cmds for x in INTERDITS), col.id
            assert not any(c.split()[0] in ("sudo", "su", "doas", "pkexec") for c in cmds), col.id   # jamais d'élévation de droits
    # les ordres de lancement des commandes des collecteurs : rien d'autre que des lectures connues
    src = "".join(Path(m.__file__).read_text(encoding="utf-8") for m in (cr, cp, cs))
    assert "subprocess" not in src and "open(" not in src.replace("ouvrir(", "") and "write" not in src


def test_executeur_reel_sans_shell(monkeypatch):
    vu = {}

    def faux_run(argv, **kw):
        vu.update(argv=argv, **kw)
        return subprocess.CompletedProcess(argv, 0, b"ok", b"")
    monkeypatch.setattr(subprocess, "run", faux_run)
    ex = base.ExecuteurReel()
    r = ex.cmd("x", ["outil", "--lire"], 5)
    assert r.ok and r.out == "ok" and vu["argv"] == ["outil", "--lire"] and not vu.get("shell") and vu["timeout"] == 5
    assert vu["stdin"] == subprocess.DEVNULL
    ex.powershell("y", "Get-Date")
    assert vu["argv"][:4] == ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand"]
    script = base64.b64decode(vu["argv"][4]).decode("utf-16-le")
    assert script.endswith("Get-Date") and "OutputEncoding" in script and "ExecutionPolicy" not in " ".join(vu["argv"])

    def absent(argv, **kw):
        raise FileNotFoundError
    monkeypatch.setattr(subprocess, "run", absent)
    assert ex.cmd("x", ["inexistant"]).absente

    def lent(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)
    monkeypatch.setattr(subprocess, "run", lent)
    assert ex.cmd("x", ["lent"]).delai


def test_mode_demo_ne_lit_jamais_la_machine(monkeypatch):
    monkeypatch.setenv("SEYDAM_SENTINELLE_DEMO", "macos")

    def interdit(*a, **kw):
        raise AssertionError("aucune commande ne doit être lancée en mode démonstration")
    monkeypatch.setattr(subprocess, "run", interdit)
    monkeypatch.setattr(base.ExecuteurReel, "__init__", interdit)
    ex = sentinelle.executeur()
    assert isinstance(ex, ExecuteurFixtures) and ex.demo and ex.systeme == "macos"
    r = rapport.analyser(ex, TOUTES)
    assert r["demo"] and r["machine"]["nom"] == "demonstration-macos"
    assert set(ex.appels) <= set(demo.jeu("macos")["commandes"]) | {"fichier:" + f for f in ()} | {"dossier:" + d for d in demo.jeu("macos")["dossiers"]}
    monkeypatch.setenv("SEYDAM_SENTINELLE_DEMO", "amiga")
    assert sentinelle.mode_demo() is None


# ── Comparaison, stockage, résumé pour le modèle ──────────────────────────────
def test_comparaison_nouveau_programme(home):
    machine = {"nom": "poste", "systeme": "linux"}
    a = rapport.analyser(ex_de("linux"), TOUTES, machine=machine, maintenant=NOW)
    rapport.ajouter_comparaison(a, rapport.precedent(machine, a["t"]))
    assert a["comparaison"] is None
    rapport.enregistrer(a)
    d = jeu("linux")
    d["commandes"]["linux.ss"] += 'tcp   ESTAB  0      0       192.168.1.40:43300 185.199.110.10:8443 users:(("collecteur-x",pid=5100,fd=9))\n'
    d["commandes"]["linux.ss"] += 'tcp   LISTEN 0      128          0.0.0.0:8080     0.0.0.0:*     users:(("collecteur-x",pid=5100,fd=3))\n'
    d["commandes"]["linux.admins"] = "sudo:x:27:demo,backup,invite2\n"
    time.sleep(0.01)
    b = rapport.analyser(ExecuteurFixtures(d), TOUTES, machine=machine, maintenant=NOW)
    note_avant = b["note"]
    rapport.ajouter_comparaison(b, rapport.precedent(machine, b["t"]))
    c = b["comparaison"]
    assert c["precedent"] == a["id"] and c["nouveauxProgrammes"] == ["collecteur-x"] and c["nouveauxPorts"] == ["tcp/8080"]
    assert c["nouveauxAdmins"] == ["invite2"] and c["programmesDisparus"] == [] and c["nouveauxDemarrage"] == []
    nv = un(b, "reseau.nouveau")
    assert nv["niveau"] == "attention" and nv["elements"] == ["collecteur-x"] and b["note"] < note_avant
    assert c["ecartNote"] == b["note"] - a["note"]
    # une autre machine n'est jamais comparée
    assert rapport.precedent({"nom": "autre", "systeme": "linux"}, time.time() + 10) is None


def test_comparaison_ignore_les_categories_non_lues_les_deux_fois():
    a = analyser("windows", ["parefeu"])
    b = analyser("windows")
    c = rapport.comparer(a, b)
    assert "nouveauxProgrammes" not in c and "nouveauxServices" not in c
    assert c["memesCategories"] is False and c["ecartNote"] is None   # notes non comparables
    assert c["constatsResolus"] == 0   # les points des catégories non relues ne sont pas « résolus »
    assert c["constatsNouveaux"] == 0  # même pare-feu les deux fois
    assert "notes non comparables" in rapport.resume_ia({**b, "comparaison": c})


def test_stockage_liste_suppression(home):
    r1 = analyser("windows"); rapport.enregistrer(r1)
    r2 = analyser("macos"); r2["t"] += 5; rapport.enregistrer(r2)
    l = rapport.liste()
    assert [x["id"] for x in l] == [r2["id"], r1["id"]] and l[1]["constats"]["critique"] >= 2 and l[1]["programmes"] >= 5
    assert rapport.lire(r1["id"])["note"] == r1["note"] and rapport.lire("ffffffffffff") is None
    assert rapport.lire("../../etc/passwd") is None   # identifiant refusé : jamais de chemin hors du dossier des rapports
    with pytest.raises(ValueError):
        rapport._chemin("../../etc/passwd")
    assert rapport.supprimer(r1["id"]) and not rapport.supprimer(r1["id"])
    assert rapport.tout_supprimer() == 1 and rapport.liste() == []
    assert (home / "sentinelle" / "rapports").is_dir() and not list((home / "sentinelle" / "rapports").iterdir())


def test_resume_pour_le_modele_local():
    r = analyser("windows")
    t = rapport.resume_ia(r)
    assert f"Note globale calculée par les règles : {r['note']}/100" in t
    assert "[CRITIQUE] (reseau) Port 5900 (VNC) ouvert au réseau" in t and "syncdrv" in t
    assert "chrome : 3 connexion(s) Internet" in t and "Navigateur web." in t
    assert "Set-NetFirewallProfile" in t   # commandes proposées, à copier
    assert "WinDefend" not in t and "pid" not in t.lower()   # pas de données brutes inutiles (liste des services, PID)
    assert len(rapport.resume_ia(r, maxi=500)) < 600
    cons = rapport.consigne(r)
    assert cons.startswith(rapport.CONSIGNE) and "N'invente aucun fait" in cons and "# Rapport Sentinelle" in cons


def test_textes_complets_et_traduits():
    from seydam.sentinelle.base import NIVEAUX
    import re as _re
    fr = json.loads((Path(__file__).resolve().parents[1] / "seydam" / "ui" / "locales" / "fr.json").read_text(encoding="utf-8"))
    for s in sentinelle.phrases():
        assert s in fr, s
    for code, (titre, detail, action) in textes.CONSTATS.items():
        assert titre, code
    assert set(NIVEAUX) == {"critique", "attention", "info", "ok"}
    # aucun nom de produit d'IA dans les textes ni l'interface de Sentinelle
    ui = (Path(__file__).resolve().parents[1] / "seydam" / "ui" / "sentinelle.js").read_text(encoding="utf-8")
    tout = " ".join(sentinelle.phrases()) + ui + rapport.CONSIGNE
    assert not _re.search(r"\b(claude|chatgpt|openai|gemini|copilot|anthropic|mistral|llama ?3)\b", tout, _re.I)


# ── HTTP : permission, accord, mode serveur, conversation « secret » ──────────
from test_auth import PW, PW2, app, client, login  # noqa: E402,F401  (fixtures réutilisées)
from test_auth import home as home_auth  # noqa: E402,F401


@pytest.fixture
def web(home_auth, monkeypatch):
    monkeypatch.setenv("SEYDAM_SENTINELLE_DEMO", "windows")
    from seydam import server
    return server.app


def test_permission_reservee_aux_administrateurs(web):
    from seydam import auth, auth_web, iam
    assert "sentinelle.use" in iam.ALL and "sentinelle.use" in iam.ADMIN_PERMS
    assert "sentinelle.use" in iam.BUILTIN["proprietaire"]["perms"] and "sentinelle.use" in iam.BUILTIN["administrateur"]["perms"]
    assert "sentinelle.use" not in iam.BUILTIN["membre"]["perms"] and "sentinelle.use" not in iam.BUILTIN["lecteur"]["perms"]
    assert auth_web.rule_for("/api/sentinelle/plan", "GET") == ("sentinelle.use",)
    assert auth_web.rule_for("/api/sentinelle/analyses", "POST") == ("sentinelle.use",)
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    a, b = client(web), client(web)
    login(a, "alice", PW); login(b, "bob", PW2)
    for m, path in (("get", "/api/sentinelle/plan"), ("get", "/api/sentinelle/rapports"), ("post", "/api/sentinelle/analyses"),
                    ("delete", "/api/sentinelle/rapports")):
        r = getattr(b, m)(path, **({"json": {"consentement": True, "categories": ["parefeu"]}} if m == "post" else {}))
        assert r.status_code == 403 and r.json()["code"] == "auth.admin_only", path
    assert a.get("/api/sentinelle/plan").status_code == 200
    assert "sentinelle.use" in a.get("/api/status").json()["user"]["perms"]
    assert "sentinelle.use" not in b.get("/api/status").json()["user"]["perms"]


def test_accord_obligatoire_puis_rapport(web):
    from seydam import auth
    local = client(web, "127.0.0.1")
    p = local.get("/api/sentinelle/plan").json()
    assert p["demo"] and p["systeme"] == "windows" and p["etiquette"] == "secret" and p["options"] == {"dnsInverse": False}
    reseau = next(c for c in p["categories"] if c["id"] == "reseau")
    assert reseau["lit"] and "Get-NetTCPConnection" in reseau["commandes"] and reseau["defaut"]
    assert p["machine"]["serveur"] is False and p["textes"]["parefeu.inactif"][0] == "Le pare-feu est désactivé"
    r = local.post("/api/sentinelle/analyses", json={"categories": ["parefeu"]})
    assert r.status_code == 400 and r.json()["code"] == "sentinelle.consent"
    r = local.post("/api/sentinelle/analyses", json={"categories": ["parefeu"], "consentement": "oui"})
    assert r.status_code == 400
    r = local.post("/api/sentinelle/analyses", json={"categories": ["inconnue"], "consentement": True})
    assert r.status_code == 400 and r.json()["code"] == "sentinelle.no_category"
    assert local.get("/api/sentinelle/rapports").json()["rapports"] == []   # rien n'a été lu ni enregistré
    r = local.post("/api/sentinelle/analyses", json={"categories": ["parefeu", "reseau"], "consentement": True})
    assert r.status_code == 200, r.text
    rap = r.json()
    assert rap["categories"] == ["parefeu", "reseau"] and set(rap["donnees"]) == {"parefeu", "reseau"}   # seulement les catégories choisies
    assert rap["etiquette"] == "secret" and rap["comparaison"] is None and rap["demo"]
    l = local.get("/api/sentinelle/rapports").json()["rapports"]
    assert [x["id"] for x in l] == [rap["id"]]
    assert local.get(f"/api/sentinelle/rapports/{rap['id']}").json()["analyseIA"] is None
    assert local.get("/api/sentinelle/rapports/ffffffffffff").status_code == 404
    assert local.get("/api/sentinelle/rapports/..%2F..%2Fx").status_code in (404, 422)
    # deuxième analyse : comparée à la première
    r2 = local.post("/api/sentinelle/analyses", json={"categories": ["parefeu", "reseau"], "consentement": True}).json()
    assert r2["comparaison"]["precedent"] == rap["id"] and r2["comparaison"]["nouveauxProgrammes"] == []
    # journal d'audit : l'analyse est tracée, sans son contenu
    ev = [e for e in auth.audit_tail(50) if e.get("event") == "sentinelle_analyse"]
    assert len(ev) == 2 and "chrome" not in json.dumps(ev)


def test_conversation_secret_et_suppression(web):
    from seydam import store
    local = client(web, "127.0.0.1")
    rap = local.post("/api/sentinelle/analyses", json={"categories": ["parefeu"], "consentement": True}).json()
    c1 = local.post(f"/api/sentinelle/rapports/{rap['id']}/conversation").json()
    assert c1["existante"] is False
    conv = store.get(c1["conversationId"])
    assert conv["label"] == "secret" and conv["sentinelle"] == rap["id"] and conv["messages"] == []
    assert local.post(f"/api/sentinelle/rapports/{rap['id']}/conversation").json() == {"conversationId": c1["conversationId"], "existante": True}
    lst = {c["id"]: c for c in local.get("/api/conversations").json()}
    assert lst[c1["conversationId"]]["sentinelle"] == rap["id"]
    # supprimer le rapport supprime sa conversation (elle contient des informations du rapport)
    assert local.delete(f"/api/sentinelle/rapports/{rap['id']}").json()["ok"]
    assert store.get(c1["conversationId"]) is None and local.get("/api/sentinelle/rapports").json()["rapports"] == []
    for _ in range(2):
        local.post("/api/sentinelle/analyses", json={"categories": ["comptes"], "consentement": True})
    assert local.delete("/api/sentinelle/rapports").json()["supprimes"] == 2


def test_mode_serveur_indique(web, monkeypatch):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    a = client(web)   # depuis une autre adresse : c'est le serveur qui est analysé
    login(a, "alice", PW)
    assert a.get("/api/sentinelle/plan").json()["machine"]["serveur"] is True
    monkeypatch.setitem(auth.LISTEN, "host", "0.0.0.0")
    assert client(web, "127.0.0.1").get("/api/sentinelle/plan").status_code in (200, 401)


def test_une_seule_analyse_a_la_fois(web):
    from seydam import sentinelle_web
    local = client(web, "127.0.0.1")
    assert sentinelle_web._EN_COURS.acquire(blocking=False)
    try:
        r = local.post("/api/sentinelle/analyses", json={"categories": ["parefeu"], "consentement": True})
        assert r.status_code == 409 and r.json()["code"] == "sentinelle.busy"
    finally:
        sentinelle_web._EN_COURS.release()


# ── Parcours réel : serveur lancé, modèle externe actif, conversation « secret » ──
@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    from test_gouvernance import KEY, PROV, Echo  # noqa: E402
    from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402
    echo = Echo()
    home_dir = tmp_path_factory.mktemp("home")
    assert ".seydam-ai" not in str(home_dir)
    notes = tmp_path_factory.mktemp("notes")
    model = home_dir / "m.gguf"
    model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home_dir), "PYTHONIOENCODING": "utf-8", "SEYDAM_SENTINELLE_DEMO": "linux"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "-c", PROV, echo.url, KEY], cwd=ROOT, env=env, check=True, capture_output=True)
    log = open(home_dir / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base_url}/api/status", timeout=2).json()["status"] == "ready":
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("serveur non prêt : " + (home_dir / "serve.log").read_text(encoding="utf-8", errors="replace")[-2000:])
    yield {"base": base_url, "home": home_dir, "echo": echo}
    proc.kill()
    echo.stop()


def test_analyse_ia_jamais_vers_un_modele_distant(stack):
    from test_gouvernance import _use_external, chat, of
    base_url, echo = stack["base"], stack["echo"]
    ext = _use_external(base_url)   # le compte a choisi le modèle de l'API externe
    rap = httpx.post(f"{base_url}/api/sentinelle/analyses", json={"categories": TOUTES, "consentement": True}, timeout=60).json()
    assert rap["demo"] and rap["machine"]["systeme"] == "linux"
    cid = httpx.post(f"{base_url}/api/sentinelle/rapports/{rap['id']}/conversation").json()["conversationId"]
    n0 = len(echo.seen)
    ev = chat(base_url, "Analyse ce rapport Sentinelle.", cid=cid)
    assert len(echo.seen) == n0, "rien ne doit partir vers l'API externe"
    assert of(ev, "model")[-1]["id"] == "qwen3-8b" and not of(ev, "error"), ev
    sw = [e for e in of(ev, "tool_end") if e["name"] == "switch_model"]
    assert sw and "secret" in sw[-1]["summary"]
    texte = "".join(e["text"] for e in of(ev, "delta"))
    # le modèle local a reçu le rapport (note des règles) et aucun outil qui sortirait des données
    assert texte.startswith(f"SENTINELLE note={rap['note']}"), texte
    assert texte.endswith("outils=aucun"), texte   # aucun outil proposé au modèle
    conv = httpx.get(f"{base_url}/api/conversations/{cid}").json()
    assert conv["label"] == "secret" and conv["title"].startswith("Sentinelle")   # titre daté conservé
    full = httpx.get(f"{base_url}/api/sentinelle/rapports/{rap['id']}").json()
    assert full["analyseIA"]["conversation"] == cid and full["analyseIA"]["texte"].startswith("SENTINELLE")
    # question de suivi : même règle
    ev2 = chat(base_url, "Et le port 21 ?", cid=cid)
    assert len(echo.seen) == n0 and of(ev2, "model")[-1]["id"] == "qwen3-8b"
    assert ext
