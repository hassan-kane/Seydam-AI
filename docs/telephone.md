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
