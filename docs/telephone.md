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

## Hors de chez soi, avec une Freebox

Réglages → « Accès hors de chez moi » (administrateurs) règle le serveur VPN WireGuard de la Freebox. Seydam n'est pas ouvert sur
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

Le pare-feu de l'ordinateur doit laisser entrer le port de Seydam depuis le réseau privé. Avec une autre box, utiliser son propre VPN
ou celui de l'entreprise, puis ouvrir l'adresse de Seydam. Ne pas rediriger le port de Seydam vers Internet.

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
