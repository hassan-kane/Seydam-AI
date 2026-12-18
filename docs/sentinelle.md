# Sentinelle : centre de sécurité de la machine

Sentinelle est le quatrième espace de Seydam AI, à côté de Discussion, Atelier et Studio. Elle examine la machine qui
fait tourner Seydam :
- ce qui sort sur le réseau et ce qui y entre ;
- ce qui est utile ou non ;
- l'état de sa sécurité.

Elle explique ensuite le résultat avec le modèle local.

**L'analyse ne modifie jamais rien.** Une correction est une action séparée, que tu confirmes à chaque fois. Sentinelle
complète ton antivirus ; elle ne le remplace pas.

## Le centre de sécurité

L'accueil montre :
- **l'état d'ensemble** : « En danger » (au moins un point critique), « À corriger », « Rien à corriger » ou « Protégé ».
  « Protégé » s'affiche seulement si tous les domaines ont été vérifiés depuis moins de 7 jours ;
- **six domaines** : réseau et accès, antivirus, mises à jour, disque, comptes, démarrage et services ;
- **les points à traiter**, du plus urgent au moins urgent ;
- **le journal** des corrections, annulations et risques acceptés.

Pour chaque point, tu peux :
- **Corriger**, quand Sentinelle sait le faire ;
- **ouvrir le bon réglage du système**, quand c'est à toi de choisir (mises à jour, chiffrement, programmes inconnus) ;
- **accepter le risque** : il ne compte plus dans l'état, mais reste visible. Si la situation change (un partage de plus, par
  exemple), le point revient.

### Déroulé d'une correction

1. Sentinelle montre ce qui change, ce que tu peux remarquer et la commande exacte.
2. Tu confirmes. Le système demande alors lui-même l'autorisation. Seydam ne voit jamais ton mot de passe.
3. Sentinelle relit la catégorie concernée et dit si le point a vraiment disparu.
4. Si la correction s'annule, le journal propose « Annuler », avec la même confirmation.

| Correction | Windows | macOS | Linux |
|---|---|---|---|
| Activer le pare-feu | oui | oui | non : `ufw enable` peut couper un accès SSH |
| Bloquer l'entrant par défaut | oui | | |
| Réactiver l'antivirus en temps réel, mettre à jour ses signatures | oui, sans annulation | | |
| Fermer un port sensible | oui | | |
| Reprendre BitLocker | oui, sans annulation | | |
| Désactiver le compte Invité | oui | oui | |
| Désactiver SMB 1, refuser le Bureau à distance | oui | | |
| Activer les mises à jour automatiques | | oui | oui (apt) |

Fermer un port (Windows) : Sentinelle ajoute au pare-feu une règle nommée `Seydam-Sentinelle-Port-<port>`, que « Annuler »
retire. Le programme n'est pas arrêté. Le bouton n'apparaît que si le pare-feu de Windows est actif sur tous les réseaux et
n'est pas remplacé par un autre ; sinon la règle ne protégerait de rien.

### Surveillance facultative

Désactivée par défaut. Une fois activée, Sentinelle relit les mêmes catégories que ta dernière analyse, toutes les 6 heures,
une fois par jour ou une fois par semaine, **seulement pendant que Seydam est ouvert**. Elle ne corrige jamais rien seule.

Une pastille sur l'onglet signale du nouveau : un point à corriger, ou un port, un compte administrateur, un programme au
démarrage ou un partage jamais vu. Un port déjà connu qui se ferme et se rouvre ne prévient pas. Les ports 49152 et plus sont
ignorés, car le système les change à chaque démarrage. Les 30 derniers rapports automatiques sont gardés.

### Garanties (`seydam/sentinelle/remediation.py`)

- La liste des corrections est fermée et écrite dans le code. Le navigateur, le modèle et les fichiers de rapport ne
  fournissent jamais de commande.
- Si la commande a changé depuis l'affichage, elle n'est pas lancée.
- Il faut la permission `sentinelle.corriger` et être devant l'ordinateur. Une clé d'API ne peut rien corriger.
- Chaque demande est inscrite au journal d'audit avant d'être lancée.

## Ce qui est lu

| Catégorie | Windows | macOS | Linux |
|---|---|---|---|
| Réseau : connexions et ports en écoute | `Get-NetTCPConnection`, `Get-NetUDPEndpoint`, `Get-Process` | `lsof -nP -iTCP -iUDP` | `ss -tunap` |
| Pare-feu | `Get-NetFirewallProfile`, Centre de sécurité | `socketfilterfw --getglobalstate / --getstealthmode` | ufw (`/etc/ufw/ufw.conf`), `systemctl is-active`, firewalld |
| Antivirus et protections intégrées | `Get-MpComputerStatus`, Centre de sécurité | `spctl --status`, `csrutil status`, version de XProtect | ClamAV (facultatif) |
| Mises à jour du système | `Get-HotFix`, redémarrage en attente | `sw_vers`, préférences de mise à jour automatique (sans interroger Apple) | `apt-get -s upgrade` (simulation, cache local), `reboot-required`, unattended-upgrades |
| Chiffrement du disque | BitLocker (`Get-BitLockerVolume`, sinon l'état affiché par l'Explorateur) | `fdesetup status` | `lsblk -J` (LUKS) |
| Programmes au démarrage | `Win32_StartupCommand` | dossiers LaunchAgents / LaunchDaemons | `systemctl list-unit-files --state=enabled`, autostart |
| Services | `Win32_Service` | `launchctl list` | `systemctl list-units --state=running` |
| Comptes administrateurs | `Get-LocalGroupMember -SID S-1-5-32-544`, `Get-LocalUser` | `dscl . -read /Groups/admin`, compte invité | `getent group sudo wheel admin` |
| Partages et accès à distance | `Win32_Share`, bureau à distance, SMB 1 | `sharing -l`, SSH, partage d'écran | `/etc/exports`, `smb.conf`, service SSH |

Avant le lancement, l'écran montre pour chaque catégorie :
- ce qui sera lu ;
- les commandes exactes.

Règles d'exécution :
- Les commandes sont lancées sans shell, avec un délai maximal et en lecture seule.
- Sous Windows, les scripts PowerShell sont passés en `-EncodedCommand`, sans changer la politique d'exécution.
- Une information qui demande des droits administrateur, ou un outil absent, donne « information non disponible ». Elle
  ne produit jamais de faux constat.

## Accord et confidentialité

- **Rien n'est lu avant que tu cliques sur « Lancer l'analyse ».** Tu choisis les catégories et tu coches la case qui
  confirme la liste de ce qui sera lu. Sans cet accord, le serveur refuse l'analyse.
- **Aucun service en ligne par défaut.**
  - Le pays et l'organisation des adresses viennent d'une base locale facultative, au format libre ip2asn (TSV : début,
    fin, numéro d'AS, pays, organisation).
  - Pour l'utiliser, dépose `ip2asn-v4.tsv` (ou `.tsv.gz`), et éventuellement `ip2asn-v6.tsv`, dans
    `<dossier Seydam>/sentinelle/`.
  - La résolution inverse (nom d'hôte) est une option désactivée par défaut. Elle interroge ton serveur DNS, et
    seulement pour les adresses publiques.
- Les rapports restent sur la machine, dans `<dossier Seydam>/sentinelle/rapports/`.
  - Tu peux supprimer un rapport ou tout l'historique. La conversation d'analyse liée est supprimée avec le rapport.
  - Le journal d'audit note qu'une analyse a eu lieu, mais pas son contenu.
- Les rapports portent l'étiquette de gouvernance **« secret »**.
  - La règle par défaut garde la conversation d'analyse sur le modèle local, même si un modèle externe est choisi.
  - Le web, les outils connectés, la mémoire et les documents sont coupés dans cette conversation.

## Analyse

1. **Règles fixes, la base fiable.** Chaque vérification produit des constats « critique », « à surveiller »,
   « information » ou « OK ». Chaque constat est accompagné de ses preuves (les données lues) et, si utile, d'une commande
   à copier. Quelques exemples :
   - pare-feu inactif ;
   - port sensible ouvert au réseau ;
   - mises à jour anciennes ;
   - disque non chiffré ;
   - programme au démarrage lancé depuis un dossier temporaire ;
   - compte invité activé ;
   - SMB 1.
2. **Note sur 100**, calculée par ces règles. Chaque point critique la multiplie par 0,75 et chaque point à surveiller
   par 0,92 :
   - bon état à partir de 80 ;
   - à améliorer à partir de 55 ;
   - fragile en dessous.
3. **Programmes qui communiquent.** Les connexions sont regroupées par programme, avec :
   - les destinations : Internet ou réseau local, pays et organisation si la base est présente ;
   - les ports en écoute.

   Pour les programmes connus, une fiche dit ce qu'ils font, à quoi ils servent et ce qu'on perd en les bloquant.
4. **Explication par l'IA (modèle local).** « Analyser avec l'IA » ouvre une conversation à côté du rapport.
   - Le modèle reçoit un résumé structuré : note, constats, preuves, programmes. Il ne reçoit pas les données brutes.
   - Il explique, priorise et cite les données, sans rien inventer.
   - Il peut proposer des commandes à copier, jamais les exécuter.
   - Tu peux ensuite poser tes questions sur le rapport.
5. **Comparaison avec l'analyse précédente** de la même machine. Elle signale :
   - les nouveaux programmes qui communiquent (constat « à surveiller ») ;
   - les programmes qui ne communiquent plus ;
   - les nouveaux ports ouverts ;
   - les nouveaux programmes au démarrage, services, comptes administrateurs et partages ;
   - l'écart de note.

## Droits et mode serveur

- Permission `sentinelle.corriger` pour corriger, annuler ou accepter un risque, réservée par défaut aux mêmes rôles.
- Permission `sentinelle.use`, réservée par défaut aux propriétaires et administrateurs. Un rôle personnalisé peut la
  recevoir.
- Quand Seydam est utilisé à distance (mode serveur), Sentinelle analyse **le serveur**, pas l'ordinateur de la personne
  connectée. L'écran le dit clairement.
- Sans droits administrateur, certaines informations sont incomplètes : programmes de certaines connexions, BitLocker
  détaillé. Le rapport le signale.

## Ajouter un diagnostic

L'architecture accepte de nouveaux collecteurs et de nouvelles vérifications (lenteur, disque, batterie, pilotes…),
sans toucher au reste. Il faut trois déclarations dans un module de `seydam/sentinelle/`, importé dans `__init__.py` :

```python
from .base import categorie, collecteur, verification, constat, indisponible, SYSTEMES

categorie("disque", "Espace disque", "Espace libre sur les volumes.", defaut=False)

@collecteur("disque", "disque", lit={s: ["Espace libre des volumes"] for s in SYSTEMES},
            commandes={s: ["df -k"] for s in SYSTEMES})
def collecter_disque(ctx):
    r = ctx.ex.cmd("disque.df", ["df", "-k"])        # toujours via l'exécuteur : rejouable par des données synthétiques
    return {"etat": "ok", ...} if r.ok else indisponible("absent")

@verification("disque", "disque")
def v_disque(d, ctx):
    return [constat("disque.plein", "attention", "disque", {...}, preuves=[...])]
```

Il faut aussi ajouter les textes du constat dans `textes.py` et des sorties synthétiques dans `demo.py` pour les tests.

## Mode démonstration et tests

`SEYDAM_SENTINELLE_DEMO=windows|macos|linux` remplace l'exécuteur réel par des sorties de commandes synthétiques. Rien
n'est alors lu ni modifié sur la machine (les corrections sont simulées), et l'écran l'indique. Ce mode sert aux tests (`tests/test_sentinelle.py`) et aux
démonstrations.
