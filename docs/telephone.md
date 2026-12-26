# Téléphone et autres appareils

## Connecter un téléphone

Réglages → Compte → « Connecter un téléphone » affiche un QR code. Le téléphone montre le nom du compte, demande confirmation,
puis reçoit sa propre session. Elle apparaît dans « Sessions ouvertes », où elle se ferme comme les autres.

Règles de sécurité (`seydam/telephone.py`) :
- le jeton sert une seule fois et dure 5 minutes ; un nouveau QR code annule le précédent ;
- il est placé dans l'ancre de l'adresse (`#tel=…`), que le navigateur n'envoie pas au serveur, puis retiré de l'historique ;
- seule son empreinte est gardée, en mémoire ; il tombe avec la session qui l'a créé ;
- une clé d'API ne peut pas en créer ;
- création et refus sont inscrits au journal d'audit.

Le QR code propose d'abord l'adresse de la carte réseau réellement utilisée, puis les autres (machines virtuelles, WSL).

## Empreinte ou visage (clés d'accès)

Un navigateur refuse les clés d'accès sur une adresse chiffrée (`192.168.…`) ou avec un certificat qu'il ne reconnaît pas. Depuis
le téléphone, Réglages → Mon compte → Clés d'accès guide en quatre étapes : télécharger le certificat, l'installer dans les
réglages du téléphone, ouvrir `https://nom-de-l-ordinateur.local:8090`, puis enrôler l'appareil.

Règles de sécurité (`seydam/nomlocal.py`) :
- la clé de l'autorité installée est détruite dès qu'elle a signé : elle ne peut plus rien signer, même si l'ordinateur est volé ;
- cette autorité est limitée au nom de l'ordinateur : le téléphone la refuse pour tout autre site ;
- le certificat habituel reste servi aux adresses chiffrées et aux machines reliées ; le nouveau, seulement à qui demande ce nom ;
- renommer l'ordinateur oblige à refaire les étapes.

Limites : le nom se trouve par le réseau local (mDNS), que certaines box ou certains téléphones anciens bloquent ; il ne marche pas
hors de chez soi. Derrière un proxy ou avec un vrai certificat, rien n'est proposé : l'entreprise a déjà son nom.

## Synchronisation en direct

Une conversation modifiée sur un appareil se met à jour sur les autres : liste, messages, titre, suppression. Une réponse lancée
sur l'ordinateur s'affiche au fil de l'eau sur le téléphone, et inversement, sans recharger la page.

« Continuer sur un autre appareil » (en haut à droite, visible dès qu'un autre appareil est connecté à ton compte) y affiche la
conversation ouverte et ton brouillon. Si Seydam n'y est pas ouvert, la conversation attend une heure. Si tu es en train d'écrire
sur l'autre appareil, il te demande avant de changer de conversation. Les fichiers joints à un brouillon ne suivent pas.

Règles (`seydam/direct.py`) :
- le flux ne transporte que des signaux, filtrés selon les droits sur chaque conversation ; le contenu passe par les routes habituelles ;
- un envoi ne peut viser que les sessions de ton propre compte ; il reste en mémoire et n'est jamais écrit sur le disque ;
- le flux s'arrête avec la session ; une clé d'API ne peut pas l'ouvrir ;
- page cachée : le flux se ferme après 30 secondes et rattrape les changements au retour.

Les deux appareils doivent pouvoir joindre l'ordinateur de Seydam (même réseau, ou adresse de l'entreprise).

## Hors de chez soi

Réglages → « Accès hors de chez moi » (administrateurs) part de l'endroit où se trouve l'ordinateur. « Vérifier mon réseau »
interroge la box, et elle seule, puis conseille une façon. Rien n'est interrogé avant ce clic, ni au démarrage.

| Situation | Façon conseillée |
|---|---|
| La box sait ouvrir un port (UPnP, NAT-PMP ou PCP) | Par Seydam : la box ouvre le port du tunnel |
| La box ne le fait pas elle-même | Par Seydam : port UDP redirigé à la main, ou VPN de la box |
| Adresse IPv4 partagée par le fournisseur, IPv6 disponible | Par Seydam, en IPv6 (le téléphone doit aussi avoir IPv6) |
| Adresse partagée, sans IPv6 | Par un serveur à toi |
| Entreprise, école | VPN de l'organisation, ou proxy HTTPS (`docs/fournisseurs-et-serveur.md`) |

La vérification a une limite : certains fournisseurs donnent la même adresse publique à plusieurs foyers et ne laissent à chacun qu'une
partie des ports. La box annonce alors une adresse qui semble libre. Si rien n'arrive, choisir une autre façon.

### Tunnel de Seydam

Un tunnel WireGuard tourne dans un simple programme, sans droits d'administrateur ni carte réseau. Le chiffrement vient de
[wireproxy](https://github.com/windtf/wireproxy) 1.1.3 (licence ISC), qui fait tourner wireguard-go (MIT), le WireGuard de référence.
Seydam télécharge le binaire officiel (4 Mo) à la première ouverture et refuse un fichier dont l'empreinte SHA-256 diffère.

Règles (`seydam/tunnel.py`, `seydam/portail.py`) :
- fermé par défaut ; laissé ouvert, il se rouvre au démarrage suivant de Seydam ;
- un appareil atteint le port de Seydam, et rien d'autre sur l'ordinateur ni sur le réseau ;
- un appareil = une clé. « Retirer » ou « Nouveau code » coupe l'ancienne. La clé privée de l'appareil est montrée une fois, jamais gardée ;
- la clé de Seydam est dans un fichier privé (`tunnel.json`), sans copie ;
- la connexion à Seydam reste exigée. La connexion automatique ne vaut jamais par le tunnel, et le premier compte ne peut pas y être créé ;
- la box n'ouvre qu'un port UDP, pour deux heures renouvelées tant que le tunnel est ouvert. Certaines box ne connaissent que les
  ouvertures sans fin : Seydam l'enlève alors en fermant. L'ouverture d'un autre appareil n'est jamais remplacée ;
- seules les réponses de la box sont lues. Une description UPnP qui mène à une autre adresse est refusée ;
- chaque changement est inscrit au journal d'audit, où les visites portent l'adresse du tunnel ; une clé d'API ne peut rien y faire.

À savoir :
- **Windows** demande la première fois d'autoriser `wireproxy`. Sans l'accord d'un administrateur, son pare-feu bloque ce qui entre ; la
  façon « Par un serveur à toi » marche quand même, car Seydam ne fait qu'appeler vers l'extérieur ;
- le navigateur du téléphone affiche un avertissement : le certificat est créé par Seydam (voir « Application installable ») ;
- si l'adresse Internet change, l'appareil est signalé et demande un nouveau code. Un nom qui suit l'adresse (DNS dynamique, proposé par
  beaucoup de box) l'évite avec un port ouvert à la main ;
- l'ordinateur doit rester allumé.

### VPN d'une box

« Une autre box » accepte le réglage WireGuard créé dans la box. Seydam le limite à l'adresse de cet ordinateur, le montre en code à
scanner et ne le garde pas. Seydam doit être ouvert au réseau de la maison (Réglages → Organisation) et le pare-feu de l'ordinateur doit
laisser entrer son port.

### Serveur à soi

Quand rien ne peut entrer, Seydam se connecte lui-même à un serveur WireGuard hébergé par la personne ou son organisation. Le serveur a
un accès pour Seydam et un par téléphone, et laisse passer les échanges entre eux. Coller le réglage de Seydam, puis ouvrir l'adresse
affichée. Le serveur ne voit passer que du HTTPS.

Ne jamais rediriger le port de Seydam lui-même vers Internet.

### Essai réel

`SEYDAM_ESSAI_TUNNEL=1 python -m pytest tests/test_tunnel.py` télécharge le composant et relie un client et un serveur en boucle locale.
Sous Windows, le programme écoute sur toutes les cartes et fait apparaître la question du pare-feu.

### Raccourci Freebox

« Par le VPN de ta box » → Freebox règle le serveur VPN WireGuard de la Freebox. Seydam n'est pas ouvert sur
Internet : seul le port WireGuard de la box l'est, et la box ne répond qu'aux appareils dont elle connaît la clé.

1. « Relier ma Freebox », puis accepter « Seydam AI » sur l'écran du boîtier.
2. Dans Freebox OS (Paramètres → Gestion des accès → Applications), cocher « Modification des réglages de la Freebox ». Seule la
   personne peut donner ce droit ; elle peut le retirer une fois ses appareils ajoutés.
3. « Ajouter un appareil » : le téléphone scanne le code avec l'application WireGuard, puis ouvre la même adresse qu'à la maison.

Règles (`seydam/dehors.py`) :
- la box est jointe en HTTPS, identité vérifiée avec les autorités de certification publiées par Free (`seydam/certificats/freebox.pem`) ;
- Seydam ne modifie que le serveur WireGuard, les accès qu'il a créés (nom en `seydam-`) et, sur demande, l'adresse fixe de cet
  ordinateur ; les autres accès de la box ne sont ni montrés ni touchés ;
- le réglage du téléphone est limité à l'adresse de cet ordinateur (`AllowedIPs = <adresse>/32`, sans DNS) : le reste de sa
  navigation ne passe pas par la maison. C'est une limite posée sur le téléphone, pas sur la box : qui possède la clé peut la changer
  et joindre le réseau de la maison, d'où l'importance de retirer un téléphone perdu ;
- la clé d'un appareil n'est ni gardée ni journalisée ; l'autorisation de la box est écrite dans un fichier privé (`dehors.json`) ;
- chaque changement est inscrit au journal d'audit ; une clé d'API ne peut rien y faire.

## Dossiers et éditeurs

Le sélecteur de dossier du système s'ouvre seulement si tu es devant l'ordinateur de Seydam. Depuis un autre appareil, la page
liste les dossiers : jamais les fichiers, ni les dossiers cachés, système ou internes à Seydam. Il faut la permission
`atelier.use` ou `studio.use`. « Ouvrir dans un éditeur » est refusé à distance.

## Application installable

Le manifeste (`/manifest.webmanifest`) permet d'ajouter Seydam à l'écran d'accueil. Le service worker (`/sw.js`) ne garde rien en
cache : il affiche seulement une page d'explication si l'ordinateur ne répond pas.

**Limite** : avec le certificat créé par Seydam, le navigateur du téléphone affiche un avertissement et refuse le service worker.
L'ajout à l'écran d'accueil crée alors un simple raccourci. Il faut un certificat reconnu par le téléphone (dans `tls/cert.pem` et
`tls/key.pem`, ou sur un proxy inverse) pour une installation complète.
