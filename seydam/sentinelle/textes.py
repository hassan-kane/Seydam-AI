"""Sentinelle — textes des constats et des programmes connus.

Les phrases sont en français (langue source) ; l'interface les traduit avec tr(phrase, variables) grâce aux catalogues
seydam/ui/locales/*.json (tests/i18n_tool.py les y ajoute : voir toutes()). Le modèle local reçoit la version française
rendue, et répond dans la langue de l'utilisateur.
"""
from __future__ import annotations

# code → (titre, détail, action). Variables entre accolades, remplies par la vérification.
CONSTATS: dict[str, tuple[str, str, str]] = {
    # pare-feu
    "parefeu.inactif": ("Le pare-feu est désactivé",
                        "Aucun pare-feu actif n'a été trouvé. Les programmes qui écoutent le réseau sont joignables par les autres appareils.",
                        "Active le pare-feu du système."),
    "parefeu.aucun_outil": ("Aucun pare-feu configuré", "Ni ufw, ni firewalld, ni nftables ne sont actifs sur cette machine.",
                            "Installe et active un pare-feu (par exemple ufw), en autorisant seulement ce dont tu as besoin."),
    "parefeu.profils_inactifs": ("Pare-feu désactivé sur certains profils réseau", "Profils désactivés : {profils}.",
                                 "Active le pare-feu pour tous les profils, en particulier « Public »."),
    "parefeu.entrant_autorise": ("Le pare-feu laisse entrer les connexions par défaut", "Profils qui autorisent l'entrant par défaut : {profils}.",
                                 "Rétablis l'action par défaut « Bloquer » pour les connexions entrantes."),
    "parefeu.furtif": ("Mode furtif désactivé", "La machine répond aux sondages du réseau (ping, ports fermés).",
                       "Active le mode furtif dans Réglages Système → Réseau → Coupe-feu → Options."),
    "parefeu.ok": ("Pare-feu actif", "{outil} est actif.", ""),
    # antivirus
    "antivirus.aucun": ("Aucun antivirus actif", "Aucun antivirus actif n'est déclaré sur cette machine.",
                        "Active Microsoft Defender ou l'antivirus de ton choix."),
    "antivirus.temps_reel": ("Protection en temps réel désactivée", "L'antivirus ne vérifie plus les fichiers au moment où ils sont ouverts.",
                             "Réactive la protection en temps réel dans Sécurité Windows → Protection contre les virus et menaces."),
    "antivirus.signatures": ("Signatures antivirus anciennes", "Dernière mise à jour des signatures il y a {jours} jours.",
                             "Lance une mise à jour des signatures."),
    "antivirus.perime": ("Antivirus pas à jour", "{nom} signale qu'il n'est pas à jour.", "Mets à jour l'antivirus."),
    "antivirus.gatekeeper": ("Gatekeeper est désactivé", "macOS laisse s'ouvrir des applications non vérifiées.",
                             "Réactive Gatekeeper."),
    "antivirus.sip": ("La protection de l'intégrité du système est désactivée", "Les fichiers système de macOS ne sont plus protégés contre la modification.",
                      "Réactive la protection depuis le mode de récupération (csrutil enable)."),
    "antivirus.linux": ("Pas d'antivirus détecté", "C'est courant sous Linux : les mises à jour et le pare-feu comptent davantage.",
                        "Utile surtout si cette machine reçoit des fichiers destinés à des postes Windows (ClamAV)."),
    "antivirus.ok": ("Protection antivirus active", "{produits}", ""),
    # mises à jour
    "maj.anciennes": ("Mises à jour anciennes", "Dernière mise à jour installée le {date}, il y a {jours} jours.",
                      "Lance une recherche de mises à jour et installe-les."),
    "maj.en_attente": ("Mises à jour en attente", "Paquets à mettre à jour : {n}.", "Installe les mises à jour."),
    "maj.securite": ("Mises à jour de sécurité en attente", "Correctifs de sécurité non installés : {n}.", "Installe-les dès que possible."),
    "maj.redemarrage": ("Redémarrage nécessaire", "Des mises à jour attendent un redémarrage pour s'appliquer.", "Redémarre la machine."),
    "maj.auto": ("Mises à jour automatiques désactivées", "Le système ne cherche ni n'installe les mises à jour de lui-même.",
                 "Active les mises à jour automatiques."),
    "maj.ok": ("Système à jour", "Aucun retard de mise à jour détecté.", ""),
    # chiffrement
    "chiffrement.non": ("Le disque système n'est pas chiffré", "{outil} n'est pas actif sur le disque système : en cas de vol, les fichiers sont lisibles.",
                        "Active le chiffrement du disque (garde la clé de récupération en lieu sûr)."),
    "chiffrement.suspendu": ("Le chiffrement du disque est suspendu", "{outil} est suspendu : la protection ne joue plus.", "Reprends la protection."),
    "chiffrement.inconnu": ("État du chiffrement non lisible", "Cette information demande des droits administrateur.",
                            "Relance Seydam en administrateur pour la lire, ou vérifie-la dans les réglages du système."),
    "chiffrement.ok": ("Disque système chiffré", "{outil} est actif.", ""),
    # démarrage
    "demarrage.suspect": ("Programme au démarrage lancé depuis un dossier inhabituel",
                          "Dossier temporaire ou de téléchargement : {noms}.",
                          "Vérifie ces programmes ; s'ils te sont inconnus, désactive-les dans le Gestionnaire des tâches → Démarrage."),
    "demarrage.nombreux": ("Beaucoup de programmes au démarrage", "Programmes lancés au démarrage : {n}. Chacun ralentit l'ouverture de session.",
                           "Désactive ceux dont tu n'as pas besoin."),
    "demarrage.ok": ("Programmes au démarrage", "Programmes lancés au démarrage : {n}.", ""),
    # services
    "services.suspect": ("Service exécuté depuis un dossier inhabituel", "{noms}.",
                         "Vérifie l'éditeur de ces services ; s'ils te sont inconnus, demande conseil avant de les arrêter."),
    "services.acces_distant": ("Logiciel de prise en main à distance actif", "{noms}.",
                               "Si tu ne t'en sers pas, désinstalle-le : c'est une porte d'entrée vers la machine."),
    "services.ok": ("Services", "Services en cours d'exécution : {n}.", ""),
    # comptes
    "comptes.invite": ("Le compte invité est activé", "N'importe qui peut ouvrir une session sans mot de passe.", "Désactive le compte invité."),
    "comptes.admin_integre": ("Le compte Administrateur intégré est activé", "Ce compte est une cible connue des attaques.",
                              "Désactive-le et utilise un compte administrateur nominatif."),
    "comptes.nombreux": ("Beaucoup de comptes administrateurs", "Comptes administrateurs : {n} ({noms}).",
                         "Retire les droits d'administration aux comptes qui n'en ont pas besoin."),
    "comptes.ok": ("Comptes administrateurs", "Comptes administrateurs : {n} ({noms}).", ""),
    # partages
    "partages.dossiers": ("Dossiers partagés sur le réseau", "Partages : {noms}.", "Arrête les partages dont tu ne te sers plus."),
    "partages.bureau_distant": ("Bureau à distance autorisé", "D'autres appareils peuvent ouvrir une session à distance sur cette machine.",
                                "Désactive-le si tu ne t'en sers pas (Paramètres → Système → Bureau à distance)."),
    "partages.ssh": ("Accès SSH actif", "On peut se connecter à cette machine en ligne de commande, à distance.",
                     "Si personne ne s'y connecte, arrête le service ; sinon, préfère les clés aux mots de passe."),
    "partages.ecran": ("Partage d'écran activé", "Cette machine peut être contrôlée à distance.", "Désactive-le si tu ne t'en sers pas."),
    "partages.smb1": ("Le protocole SMB 1 est activé", "Ce protocole ancien a servi à des attaques de grande ampleur.", "Désactive SMB 1."),
    "partages.ok": ("Aucun partage ni accès à distance", "Aucun dossier partagé ni accès à distance détecté.", ""),
    # réseau
    "reseau.port": ("Port {port} ({service}) ouvert au réseau", "{programmes} écoute sur {adresses}.",
                    "Si ce service n'a pas à être joint par d'autres appareils, arrête-le ou limite-le à cette machine (127.0.0.1)."),
    "reseau.port_bloque": ("Port {port} ({service}) fermé par le pare-feu", "Les autres appareils ne peuvent plus joindre ce service.", ""),
    "reseau.ecoute": ("Programmes à l'écoute du réseau", "Programmes joignables depuis d'autres appareils : {noms}.", ""),
    "reseau.clair": ("Connexions non chiffrées vers Internet", "{noms} (ports {ports}).",
                     "Les échanges non chiffrés peuvent être lus en chemin ; souvent sans gravité (vérifications de certificats, mises à jour signées)."),
    "reseau.sans_programme": ("Programme inconnu pour une partie des connexions",
                              "Connexions dont le programme n'est pas visible : {n}. Il faut des droits administrateur pour le voir.",
                              "Relance Seydam en administrateur pour une analyse complète."),
    "reseau.ok": ("Programmes qui communiquent avec Internet", "Programmes : {n}.", ""),
    "reseau.nouveau": ("Nouveaux programmes qui communiquent", "Depuis l'analyse précédente : {noms}.", "Vérifie que tu les connais."),
    # alertes de la surveillance
    "alerte.port": ("Nouveau port ouvert au réseau", "{noms}", "Vérifie quel programme l'a ouvert."),
    "alerte.admin": ("Nouveau compte administrateur", "{noms}", "Si tu ne l'as pas créé, retire-lui ses droits tout de suite."),
    "alerte.demarrage": ("Nouveau programme au démarrage", "{noms}", "Vérifie que tu le connais."),
    "alerte.partage": ("Nouveau dossier partagé", "{noms}", "Vérifie que ce partage est voulu."),
    # catégorie non lue
    "lecture.indisponible": ("Information non disponible", "{categorie} : {raison}.", ""),
}

RAISONS = {
    "absent": "outil absent de ce système",
    "droits": "droits administrateur nécessaires",
    "delai": "délai dépassé",
    "erreur": "lecture impossible",
    "plateforme": "non pris en charge sur ce système",
}

# Programmes connus : nom (minuscules, sans .exe) → profil ; profil → (rôle, utilité, peut être bloqué si…)
PROFILS: dict[str, tuple[str, str, str]] = {
    "noyau_windows": ("Noyau de Windows : partage de fichiers, découverte du réseau local.", "Indispensable au fonctionnement de Windows.",
                      "Ne pas le bloquer ; désactive plutôt le partage de fichiers si tu ne t'en sers pas."),
    "hote_services": ("Hôte des services Windows : mises à jour, résolution de noms, heure, notifications…", "Indispensable.",
                      "Ne pas le bloquer en bloc : chaque service se règle séparément."),
    "navigateur": ("Navigateur web.", "Navigation, et synchronisation du compte du navigateur.", "Seulement si tu ne l'utilises pas."),
    "synchro": ("Synchronisation de fichiers avec un stockage en ligne.", "Sauvegarde et accès à tes fichiers depuis d'autres appareils.",
                "Si tu ne veux pas que ces fichiers partent en ligne."),
    "visio": ("Messagerie et visioconférence.", "Appels, réunions et messages.", "Si tu ne t'en sers pas ; sinon plus d'appels ni de messages."),
    "musique": ("Écoute de musique en ligne.", "Lecture et téléchargement des morceaux.", "Sans risque : seule l'écoute en ligne s'arrête."),
    "jeux": ("Plateforme de jeux.", "Mises à jour des jeux, jeu en ligne.", "En dehors des parties, sans conséquence."),
    "recherche": ("Recherche de Windows (suggestions en ligne).", "Suggestions web dans la recherche du menu Démarrer.",
                  "Possible : la recherche locale continue de fonctionner."),
    "antivirus": ("Antivirus du système (mises à jour des signatures, analyse en ligne).", "Protection de la machine.", "Ne pas le bloquer."),
    "ssh": ("Serveur SSH : connexion à distance en ligne de commande.", "Administration à distance.", "Si personne ne se connecte à distance."),
    "dns": ("Résolution des noms de domaine (DNS) et découverte des appareils du réseau local.", "Indispensable pour naviguer.", "Ne pas le bloquer."),
    "apple": ("Services Apple : continuité entre appareils, notifications, iCloud.", "Fonctions entre tes appareils Apple.",
              "Possible, au prix de ces fonctions."),
    "impression": ("Service d'impression.", "Imprimer, trouver les imprimantes du réseau.", "Si tu n'imprimes pas."),
    "prise_en_main": ("Logiciel de prise en main à distance.", "Assistance à distance.",
                      "Dès que tu ne t'en sers pas : c'est une porte d'entrée vers la machine."),
    "seydam": ("Moteur de modèles local de Seydam AI.", "Fait tourner les modèles sur cette machine.", "Ne pas le bloquer ; il n'écoute que cette machine."),
}
PROGRAMMES: dict[str, str] = {
    "system": "noyau_windows", "svchost": "hote_services", "lsass": "hote_services", "services": "hote_services",
    "msedge": "navigateur", "chrome": "navigateur", "firefox": "navigateur", "safari": "navigateur", "brave": "navigateur", "opera": "navigateur",
    "msedgewebview2": "navigateur", "google chrome": "navigateur", "google chrome helper": "navigateur",
    "onedrive": "synchro", "dropbox": "synchro", "googledrivefs": "synchro", "nextcloud": "synchro", "bird": "synchro",
    "teams": "visio", "ms-teams": "visio", "zoom": "visio", "slack": "visio", "discord": "visio", "skype": "visio", "signal": "visio", "whatsapp": "visio",
    "spotify": "musique", "steam": "jeux", "steamwebhelper": "jeux",
    "searchhost": "recherche", "searchapp": "recherche",
    "msmpeng": "antivirus", "mpdefendercoreservice": "antivirus", "nissrv": "antivirus", "xprotect": "antivirus", "clamd": "antivirus", "freshclam": "antivirus",
    "sshd": "ssh", "systemd-resolved": "dns", "dnscache": "dns", "mdnsresponder": "dns", "avahi-daemon": "dns",
    "rapportd": "apple", "apsd": "apple", "identityservicesd": "apple", "cloudd": "apple", "sharingd": "apple",
    "cupsd": "impression", "spoolsv": "impression",
    "anydesk": "prise_en_main", "teamviewer": "prise_en_main", "teamviewer_service": "prise_en_main", "rustdesk": "prise_en_main",
    "winvnc": "prise_en_main", "vncserver": "prise_en_main", "remoting_host": "prise_en_main",
    "llama-server": "seydam",
}


def profil(programme: str | None) -> dict | None:
    if not programme:
        return None
    k = PROGRAMMES.get(programme.strip().lower().removesuffix(".exe"))
    if not k:
        return None
    role, utile, bloquer = PROFILS[k]
    return {"profil": k, "role": role, "utile": utile, "bloquer": bloquer}


def rendre(code: str, vars: dict | None = None) -> dict:
    """Titre, détail et action en français, variables remplies (pour le résumé envoyé au modèle local)."""
    t = CONSTATS.get(code, (code, "", ""))
    v = {k: x for k, x in (vars or {}).items()}

    def f(s):
        try:
            return s.format(**v)
        except (KeyError, IndexError, ValueError):
            return s
    return {"titre": f(t[0]), "detail": f(t[1]), "action": f(t[2])}


def toutes() -> list[str]:
    """Toutes les phrases à traduire (outil de traduction de l'interface)."""
    out = [s for t in CONSTATS.values() for s in t if s] + list(RAISONS.values())
    out += [s for t in PROFILS.values() for s in t]
    return out
