"""Sentinelle — vérifications déterministes : la base fiable du rapport.

Chaque vérification lit les données normalisées des collecteurs et produit des constats qui citent leurs preuves
(« catégorie : champ = valeur »). Aucune n'invente une donnée absente : une catégorie non lue ne produit qu'un constat
« information non disponible ». Les commandes proposées sont à copier par l'utilisateur ; Seydam ne les exécute jamais.
"""
from __future__ import annotations

import re

from .base import MACOS, REGLE_PORT, WINDOWS, Contexte, constat, verification
from .ipinfo import portee

# ── Seuils ────────────────────────────────────────────────────────────────────
MAJ_ATTENTION_JOURS = 45
MAJ_CRITIQUE_JOURS = 90
SIGNATURES_JOURS = 7
DEMARRAGE_NOMBREUX = 15
ADMINS_NOMBREUX = 3

# ports sensibles quand ils écoutent au-delà de cette machine : port → (service, niveau)
PORTS_SENSIBLES: dict[int, tuple[str, str]] = {
    21: ("FTP", "critique"), 23: ("Telnet", "critique"), 2375: ("Docker", "critique"), 5900: ("VNC", "critique"),
    3389: ("Bureau à distance", "attention"), 445: ("SMB", "attention"), 139: ("NetBIOS", "attention"),
    3306: ("MySQL", "attention"), 5432: ("PostgreSQL", "attention"), 27017: ("MongoDB", "attention"), 6379: ("Redis", "attention"),
    9200: ("Elasticsearch", "attention"), 11211: ("Memcached", "attention"), 1433: ("SQL Server", "attention"), 22: ("SSH", "info"),
}
PORTS_CLAIRS = {80: "HTTP", 21: "FTP", 23: "Telnet", 110: "POP3", 143: "IMAP"}
DOSSIERS_SUSPECTS = re.compile(r"[\\/](temp|tmp|downloads|téléchargements|appdata[\\/]local[\\/]temp)[\\/]|^/tmp/|^/var/tmp/|[\\/]users[\\/]public[\\/]", re.I)
ACCES_DISTANT = re.compile(r"teamviewer|anydesk|rustdesk|tightvnc|realvnc|ultravnc|winvnc|vncserver|splashtop|screenconnect|logmein|remoting_host|chrome remote", re.I)


def _ok(d: dict | None) -> bool:
    return bool(d) and d.get("etat") in ("ok", "partiel")


def _noms(xs, n: int = 8) -> str:
    xs = list(dict.fromkeys(x for x in xs if x))
    return ", ".join(xs[:n]) + (f" (+{len(xs) - n})" if len(xs) > n else "")


# ── Pare-feu ──────────────────────────────────────────────────────────────────
@verification("parefeu", "parefeu")
def v_parefeu(d: dict, ctx: Contexte) -> list[dict]:
    p = d.get("parefeu")
    if not _ok(p):
        return []
    sysm = ctx.systeme
    cmd_on = {WINDOWS: ["Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True"],
              MACOS: ["sudo /usr/libexec/ApplicationFirewall/socketfilterfw --setglobalstate on"]}.get(sysm, ["sudo ufw enable"])
    if p.get("aucunOutil"):
        return [constat("parefeu.aucun_outil", "attention", "parefeu", preuves=["parefeu : aucun pare-feu actif (ufw, firewalld, nftables)"],
                        commandes=["sudo ufw enable"])]
    if not p.get("actif"):
        return [constat("parefeu.inactif", "critique", "parefeu", {"outil": p.get("outil") or ""}, [f"parefeu : actif = non ({p.get('outil')})"], cmd_on)]
    out = []
    if p.get("profilsInactifs") and not p.get("tiers"):
        out.append(constat("parefeu.profils_inactifs", "critique" if "Public" in p["profilsInactifs"] else "attention", "parefeu",
                           {"profils": ", ".join(p["profilsInactifs"])}, [f"parefeu : profils désactivés = {', '.join(p['profilsInactifs'])}"],
                           [f"Set-NetFirewallProfile -Profile {','.join(p['profilsInactifs'])} -Enabled True"]))
    if p.get("entrantAutorise"):
        out.append(constat("parefeu.entrant_autorise", "attention", "parefeu", {"profils": ", ".join(p["entrantAutorise"])},
                           [f"parefeu : entrant autorisé par défaut = {', '.join(p['entrantAutorise'])}"],
                           [f"Set-NetFirewallProfile -Profile {','.join(p['entrantAutorise'])} -DefaultInboundAction Block"]))
    if sysm == MACOS and p.get("furtif") is False:
        out.append(constat("parefeu.furtif", "info", "parefeu", preuves=["parefeu : mode furtif = non"],
                           commandes=["sudo /usr/libexec/ApplicationFirewall/socketfilterfw --setstealthmode on"]))
    if not any(c["niveau"] in ("critique", "attention") for c in out):
        out.append(constat("parefeu.ok", "ok", "parefeu", {"outil": p.get("outil") or ""}, [f"parefeu : actif = oui ({p.get('outil')})"]))
    return out


# ── Antivirus ─────────────────────────────────────────────────────────────────
@verification("antivirus", "antivirus")
def v_antivirus(d: dict, ctx: Contexte) -> list[dict]:
    a = d.get("antivirus")
    if not _ok(a):
        return []
    out = []
    prods = a.get("produits") or []
    if ctx.systeme == MACOS:
        if a.get("gatekeeper") is False:
            out.append(constat("antivirus.gatekeeper", "critique", "antivirus", preuves=["antivirus : Gatekeeper = désactivé"], commandes=["sudo spctl --master-enable"]))
        if a.get("sip") is False:
            out.append(constat("antivirus.sip", "critique", "antivirus", preuves=["antivirus : protection de l'intégrité du système = désactivée"]))
    elif a.get("facultatif"):
        if not a.get("actif"):
            out.append(constat("antivirus.linux", "info", "antivirus", preuves=["antivirus : aucun antivirus actif"]))
    else:
        if not a.get("actif"):
            out.append(constat("antivirus.aucun", "critique", "antivirus", preuves=["antivirus : aucun produit actif"],
                               commandes=["Set-MpPreference -DisableRealtimeMonitoring $false"] if ctx.systeme == WINDOWS else []))
        elif a.get("tempsReel") is False:
            out.append(constat("antivirus.temps_reel", "critique", "antivirus", preuves=["antivirus : temps réel = désactivé"],
                               commandes=["Set-MpPreference -DisableRealtimeMonitoring $false"]))
        if a.get("signaturesJours") is not None and a["signaturesJours"] > SIGNATURES_JOURS:
            out.append(constat("antivirus.signatures", "attention", "antivirus", {"jours": a["signaturesJours"]},
                               [f"antivirus : âge des signatures = {a['signaturesJours']} jours"], ["Update-MpSignature"]))
        for p in prods:
            if p.get("actif") and p.get("aJour") is False and "defender" not in p["nom"].lower():
                out.append(constat("antivirus.perime", "attention", "antivirus", {"nom": p["nom"]}, [f"antivirus : {p['nom']} à jour = non"]))
    if not any(c["niveau"] in ("critique", "attention") for c in out) and a.get("actif"):
        noms = _noms(p["nom"] + (f" {p['version']}" if p.get("version") else "") for p in prods if p.get("actif"))
        out.append(constat("antivirus.ok", "ok", "antivirus", {"produits": noms}, [f"antivirus : actifs = {noms}"]))
    return out


# ── Mises à jour ──────────────────────────────────────────────────────────────
@verification("mises_a_jour", "mises_a_jour")
def v_maj(d: dict, ctx: Contexte) -> list[dict]:
    m = d.get("mises_a_jour")
    if not _ok(m):
        return []
    out = []
    cmd = {WINDOWS: ["start ms-settings:windowsupdate"], MACOS: ["softwareupdate --list", "sudo softwareupdate --install --all"]}.get(
        ctx.systeme, ["sudo apt update && sudo apt upgrade"] if m.get("gestionnaire") == "apt" else [])
    j = m.get("joursDepuis")
    if j is not None and j > MAJ_ATTENTION_JOURS:
        out.append(constat("maj.anciennes", "critique" if j > MAJ_CRITIQUE_JOURS else "attention", "mises_a_jour", {"jours": j, "date": m.get("derniere") or ""},
                           [f"mises_a_jour : dernière = {m.get('derniere')} ({j} jours)"], cmd))
    if m.get("securite"):
        out.append(constat("maj.securite", "critique", "mises_a_jour", {"n": m["securite"]}, [f"mises_a_jour : sécurité en attente = {m['securite']}"], cmd))
    elif m.get("enAttente"):
        out.append(constat("maj.en_attente", "attention", "mises_a_jour", {"n": m["enAttente"]}, [f"mises_a_jour : en attente = {m['enAttente']}"], cmd))
    if m.get("redemarrage"):
        out.append(constat("maj.redemarrage", "attention", "mises_a_jour", preuves=["mises_a_jour : redémarrage requis = oui"]))
    if m.get("auto") is False:
        out.append(constat("maj.auto", "attention", "mises_a_jour", preuves=["mises_a_jour : automatiques = non"],
                           commandes=["sudo defaults write /Library/Preferences/com.apple.SoftwareUpdate AutomaticCheckEnabled -bool true"]
                           if ctx.systeme == MACOS else ["sudo systemctl enable --now unattended-upgrades"] if m.get("gestionnaire") == "apt" else []))
    if not out and (j is not None or m.get("enAttente") == 0):
        out.append(constat("maj.ok", "ok", "mises_a_jour", preuves=[f"mises_a_jour : dernière = {m.get('derniere') or '?'} ; en attente = {m.get('enAttente') if m.get('enAttente') is not None else '?'}"]))
    return out


# ── Chiffrement ───────────────────────────────────────────────────────────────
@verification("chiffrement", "chiffrement")
def v_chiffrement(d: dict, ctx: Contexte) -> list[dict]:
    c = d.get("chiffrement")
    if not c:
        return []
    outil = c.get("outil") or ""
    if c.get("etat") == "indisponible":
        return [constat("chiffrement.inconnu", "info", "chiffrement", {"outil": outil}, ["chiffrement : droits administrateur nécessaires"])] \
            if c.get("raison") == "droits" else []
    if c.get("suspendu"):
        return [constat("chiffrement.suspendu", "attention", "chiffrement", {"outil": outil}, [f"chiffrement : {outil} suspendu"],
                        ["Resume-BitLocker -MountPoint $env:SystemDrive"] if ctx.systeme == WINDOWS else [])]
    if c.get("systeme") is False:
        return [constat("chiffrement.non", "attention", "chiffrement", {"outil": outil}, [f"chiffrement : disque système chiffré = non ({outil})"],
                        {WINDOWS: ["start ms-settings:deviceencryption"], MACOS: ["sudo fdesetup enable"]}.get(ctx.systeme, []))]
    if c.get("systeme"):
        return [constat("chiffrement.ok", "ok", "chiffrement", {"outil": outil}, [f"chiffrement : disque système chiffré = oui ({outil})"])]
    return []


# ── Démarrage ─────────────────────────────────────────────────────────────────
@verification("demarrage", "demarrage")
def v_demarrage(d: dict, ctx: Contexte) -> list[dict]:
    s = d.get("demarrage")
    if not _ok(s):
        return []
    el = s.get("elements") or []
    out = []
    sus = [e for e in el if DOSSIERS_SUSPECTS.search(e.get("commande") or "") or DOSSIERS_SUSPECTS.search(e.get("emplacement") or "")]
    if sus:
        out.append(constat("demarrage.suspect", "attention", "demarrage", {"noms": _noms(e["nom"] for e in sus)},
                           [f"demarrage : {e['nom']} → {e.get('commande') or e.get('emplacement')}" for e in sus[:10]], elements=[e["nom"] for e in sus]))
    if len(el) > DEMARRAGE_NOMBREUX:
        out.append(constat("demarrage.nombreux", "info", "demarrage", {"n": len(el)}, [f"demarrage : {len(el)} éléments"]))
    elif not sus:
        out.append(constat("demarrage.ok", "ok", "demarrage", {"n": len(el)}, [f"demarrage : {len(el)} éléments"]))
    return out


# ── Services ──────────────────────────────────────────────────────────────────
@verification("services", "services")
def v_services(d: dict, ctx: Contexte) -> list[dict]:
    s = d.get("services")
    if not _ok(s):
        return []
    el = s.get("elements") or []
    actifs = [e for e in el if e.get("etat") == "actif"]
    out = []
    sus = [e for e in el if e.get("chemin") and DOSSIERS_SUSPECTS.search(e["chemin"]) and e.get("demarrage") != "desactive"]
    if sus:
        out.append(constat("services.suspect", "attention", "services", {"noms": _noms(e["affichage"] or e["nom"] for e in sus)},
                           [f"services : {e['nom']} → {e['chemin']}" for e in sus[:10]], elements=[e["nom"] for e in sus]))
    dist = [e for e in actifs if ACCES_DISTANT.search(e["nom"] + " " + (e.get("affichage") or "") + " " + (e.get("chemin") or ""))]
    if dist:
        out.append(constat("services.acces_distant", "info", "services", {"noms": _noms(e["affichage"] or e["nom"] for e in dist)},
                           [f"services : {e['nom']} en cours d'exécution" for e in dist], elements=[e["nom"] for e in dist]))
    if not sus:
        out.append(constat("services.ok", "ok", "services", {"n": len(actifs)}, [f"services : {len(actifs)} en cours d'exécution sur {len(el)}"]))
    return out


# ── Comptes ───────────────────────────────────────────────────────────────────
@verification("comptes", "comptes")
def v_comptes(d: dict, ctx: Contexte) -> list[dict]:
    c = d.get("comptes")
    if not _ok(c):
        return []
    out = []
    users = [a for a in c.get("admins") or [] if a.get("type") == "utilisateur"]
    noms = _noms(a["nom"] for a in c.get("admins") or [])
    if c.get("invite"):
        out.append(constat("comptes.invite", "attention", "comptes", preuves=["comptes : invité activé = oui"],
                           commandes={WINDOWS: ["net user Guest /active:no"], MACOS: ["sudo defaults write /Library/Preferences/com.apple.loginwindow GuestEnabled -bool false"]}
                           .get(ctx.systeme, [])))
    if c.get("adminIntegre"):
        out.append(constat("comptes.admin_integre", "attention", "comptes", preuves=["comptes : Administrateur intégré activé = oui"],
                           commandes=["net user Administrator /active:no"]))
    if len(users) > ADMINS_NOMBREUX:
        out.append(constat("comptes.nombreux", "attention", "comptes", {"n": len(users), "noms": noms}, [f"comptes : administrateurs = {noms}"]))
    else:
        out.append(constat("comptes.ok", "ok", "comptes", {"n": len(c.get("admins") or []), "noms": noms}, [f"comptes : administrateurs = {noms}"]))
    return out


# ── Partages et accès à distance ──────────────────────────────────────────────
@verification("partages", "partages")
def v_partages(d: dict, ctx: Contexte) -> list[dict]:
    p = d.get("partages")
    if not _ok(p):
        return []
    out = []
    vis = [s for s in p.get("partages") or [] if not s.get("special") and s.get("type") in ("disque", "imprimante")]
    if vis:
        out.append(constat("partages.dossiers", "attention", "partages", {"noms": _noms(s["nom"] for s in vis)},
                           [f"partages : {s['nom']} → {s.get('chemin') or '?'}" for s in vis[:10]],
                           [f"Remove-SmbShare -Name \"{s['nom']}\"" for s in vis[:5]] if ctx.systeme == WINDOWS else [], elements=[s["nom"] for s in vis]))
    if p.get("smb1"):
        out.append(constat("partages.smb1", "critique", "partages", preuves=["partages : SMB 1 = activé"],
                           commandes=["Set-SmbServerConfiguration -EnableSMB1Protocol $false"]))
    if p.get("bureauDistant"):
        out.append(constat("partages.bureau_distant", "attention", "partages", preuves=["partages : bureau à distance = autorisé"]))
    if p.get("partageEcran"):
        out.append(constat("partages.ecran", "attention", "partages", preuves=["partages : partage d'écran = activé"]))
    if p.get("ssh"):
        out.append(constat("partages.ssh", "info", "partages", preuves=["partages : SSH = actif"],
                           commandes=["sudo systemsetup -setremotelogin off"] if ctx.systeme == MACOS else ["sudo systemctl disable --now ssh"]))
    if not out:
        out.append(constat("partages.ok", "ok", "partages", preuves=["partages : aucun partage visible, aucun accès à distance actif"]))
    return out


# ── Réseau ────────────────────────────────────────────────────────────────────
def expose(adresse: str | None) -> bool:
    """Un port qui écoute sur toutes les interfaces (0.0.0.0, ::) ou sur une adresse du réseau est joignable par
    d'autres appareils ; sur 127.0.0.1 / ::1, seulement par cette machine."""
    a = adresse or ""
    return a in ("0.0.0.0", "::") or portee(a) not in ("machine", "inconnue")


@verification("reseau", "reseau")
def v_reseau(d: dict, ctx: Contexte) -> list[dict]:
    r = d.get("reseau")
    if not _ok(r):
        return []
    out = []
    ouverts = [e for e in r.get("ecoute") or [] if e.get("port") and expose(e.get("adresse"))]
    par_port: dict[int, list[dict]] = {}
    for e in ouverts:
        if e["port"] in PORTS_SENSIBLES and (e["proto"] == "tcp" or e["port"] in (139,)):
            par_port.setdefault(e["port"], []).append(e)
    # une règle de blocage ne protège que si le pare-feu de Windows est actif partout, et s'il n'est pas remplacé par un autre
    pf = d.get("parefeu") or {}
    bloques = set(pf.get("portsBloques") or []) if pf.get("actif") and not pf.get("profilsInactifs") and not pf.get("tiers") else set()
    for port, es in sorted(par_port.items()):
        service, niveau = PORTS_SENSIBLES[port]
        if port in (139, 445) and ctx.systeme == WINDOWS:
            niveau = "info"   # partage de fichiers Windows : ouvert par défaut, protégé par le pare-feu
        progs = _noms(e.get("programme") or "?" for e in es)
        adrs = _noms(f"{e['adresse']}:{port}" for e in es)
        if port in bloques:
            out.append(constat("reseau.port_bloque", "ok", "reseau", {"port": port, "service": service}, [f"parefeu : règle {REGLE_PORT}{port} = bloquer"]))
            continue
        out.append(constat("reseau.port", niveau, "reseau", {"port": port, "service": service, "programmes": progs, "adresses": adrs},
                           [f"reseau : écoute {e['proto']} {e['adresse']}:{port} ({e.get('programme') or '?'})" for e in es[:6]]))
    autres = sorted({e.get("programme") or "?" for e in ouverts if e["proto"] == "tcp"})
    if autres:
        out.append(constat("reseau.ecoute", "info", "reseau", {"noms": _noms(autres, 12)}, [f"reseau : {len(autres)} programme(s) à l'écoute au-delà de cette machine"],
                           elements=autres))
    pub = [c for c in r.get("connexions") or [] if c.get("etat") == "etablie" and portee(c.get("distant") or "") == "publique"]
    clairs = [c for c in pub if c.get("dport") in PORTS_CLAIRS]
    if clairs:
        out.append(constat("reseau.clair", "info", "reseau", {"noms": _noms(c.get("programme") or "?" for c in clairs),
                                                                "ports": ", ".join(str(p) for p in sorted({c["dport"] for c in clairs}))},
                           [f"reseau : {c.get('programme') or '?'} → {c['distant']}:{c['dport']}" for c in clairs[:6]]))
    if r.get("sansProgramme"):
        out.append(constat("reseau.sans_programme", "info", "reseau", {"n": r["sansProgramme"]}, [f"reseau : {r['sansProgramme']} sans programme visible"]))
    progs = sorted({c.get("programme") or "?" for c in pub})
    out.append(constat("reseau.ok", "ok", "reseau", {"n": len(progs)}, [f"reseau : {len(pub)} connexion(s) vers Internet, {len(progs)} programme(s)"]))
    return out
