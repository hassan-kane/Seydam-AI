# Seydam AI

Plateforme pour utiliser les LLM de façon **efficiente et maîtrisée** : modèles open source sur ta machine (Qwen3, Qwen3-VL, Llama, Mistral, Gemma…), sur les serveurs de calcul de l'entreprise (vLLM, llama.cpp server, Ollama…), et, si un administrateur l'autorise, sur des API externes compatibles OpenAI. Le local reste possible sans rien d'autre : rien ne quitte alors la machine.
À l'installation, Seydam AI détecte ton matériel, choisit le moteur, le modèle, la quantification, le contexte et la répartition GPU/RAM, puis **mesure** plusieurs réglages pour garder le plus rapide.

Écrit en Python (FastAPI). Le calcul est fait par [llama.cpp](https://github.com/ggml-org/llama.cpp), téléchargé automatiquement dans la bonne version : CUDA, Vulkan, Metal ou CPU.

## Installation

Windows (PowerShell) :

```powershell
.\install.ps1
```

Linux / macOS :

```sh
./install.sh            # --no-setup : s'arrêter avant « seydam setup »
```

Sous Windows, l'installeur crée un environnement Python dans `~/.seydam-ai/venv` (chemin court : certaines bibliothèques refusent les chemins de plus de 260 caractères) puis lance `seydam setup`. Sous macOS et Linux, `install.sh` vérifie Python 3.11+, crée l'environnement virtuel, installe les dépendances et la commande `seydam` dans `~/.local/bin` (ajoutée au PATH), puis lance `seydam setup`.

Données : `SEYDAM_HOME` s'il est défini, sinon `~/.seydam-ai` s'il existe déjà, sinon `~/Library/Application Support/seydam-ai` (macOS), `~/.local/share/seydam-ai` (Linux) ou `~/.seydam-ai` (Windows). Détails par système, moteur, repli WSL, migration des modèles et signature du logiciel : [docs/plateformes.md](docs/plateformes.md).

## Utilisation

```powershell
.\seydam.cmd serve
```

L'interface s'ouvre sur http://127.0.0.1:8090.

| Commande | Rôle |
|---|---|
| `seydam detect` | Affiche le matériel détecté |
| `seydam plan [--goal speed\|balanced\|quality]` | Montre le modèle et les réglages recommandés, sans rien télécharger |
| `seydam setup [--model id] [--yes]` | Installe le moteur et le modèle, puis optimise |
| `seydam` (ou double-clic sur `seydam.cmd`) | Ouvre Seydam ; s'il tourne déjà, ouvre seulement sa page |
| `seydam serve [--port N]` | Lance l'interface et l'API compatible OpenAI (`/v1`) |
| `seydam models` | Catalogue, avec ce qui tient sur ta machine |
| `seydam pull <id>` / `seydam use <id>` | Installe un modèle / impose le modèle par défaut (`auto` : choix automatique ; `--role code` : modèle d'un rôle) |
| `seydam import <fichier.gguf> [--mmproj f]` | Ajoute un GGUF déjà présent |
| `seydam tune [id]` | Relance l'optimisation par mesures (dont la mesure du disque) |
| `seydam engine [auto\|native\|wsl]` | Moteur utilisé et pourquoi ; change de mode (Windows : WSL seulement en secours ou sur demande) |
| `seydam migrate [copy\|move\|keep]` | Modèles rangés dans WSL : copier, déplacer vers le disque Windows, ou garder |
| `seydam fournisseurs [URL] [--nom N] [--cle-env VAR]` | Serveurs de modèles distants compatibles OpenAI : liste, ajout (testé et mesuré), `--retirer ID`, `--externes oui\|non`, `--choix-auto ID=oui\|non` |
| `seydam serve --host 0.0.0.0` / `--proxy` | Mode serveur pour plusieurs employés (HTTPS et comptes obligatoires ; refus sans compte administrateur) |
| `seydam compte --admin NOM` | Crée le compte administrateur depuis la console (serveur sans navigateur) |

## Fournisseurs de modèles et mode serveur

Dans **Réglages → Fournisseurs de modèles** (administrateurs), on branche n'importe quel serveur qui expose l'API compatible OpenAI : llama.cpp server, vLLM, SGLang, TGI, LM Studio, Ollama (`/v1`)… Adresse de base, clé d'API facultative, modèles découverts via `/v1/models`, test de connexion et courte mesure de vitesse (délai avant le premier mot, tok/s).
- Les modèles distants (`@serveur/modèle`) rejoignent le menu des modèles et les rôles ; le **choix automatique** ne les retient que si un administrateur l'active pour leur serveur (désactivé par défaut). Ils ne chargent rien sur la machine. Discussion, Atelier, Studio, Design, Seydam Code et appels d'outils fonctionnent à l'identique.
- **API externes** (fournisseurs commerciaux compatibles OpenAI) : refusées par défaut, à autoriser explicitement ; HTTPS obligatoire.
- La mention « 100 % local » ne s'affiche que si rien ne sort réellement ; sinon l'interface indique à quels serveurs les conversations sont envoyées.
- **Clés** rangées à part (`providers-secrets.json`), jamais renvoyées à l'interface ni écrites dans les journaux.
- **Panne** : délais courts, nouvelles tentatives limitées, message clair, et **repli** sur un autre modèle disponible (le modèle local resté chargé d'abord).
- Le relais `/v1` de Seydam transmet `"model": "@serveur/modèle"` au bon serveur : les applications de l'entreprise passent par une seule adresse et un seul jeu de comptes.

**Mode serveur** : `seydam serve --host 0.0.0.0` (HTTPS, certificat auto-signé ou fourni) ou `seydam serve --proxy` derrière un proxy inverse HTTPS ; les employés se connectent par navigateur ou par `seydam code --server https://…`. Par défaut, Seydam n'écoute que sur 127.0.0.1, et le moteur local reste toujours lié à 127.0.0.1. Installation sur un serveur d'entreprise, branchement d'un serveur vLLM ou llama.cpp, sécurité réseau : [docs/fournisseurs-et-serveur.md](docs/fournisseurs-et-serveur.md).

## Organisation, rôles et connexion unique

**Réglages → Fonctions** : l'Atelier, le Studio, le Design, le terminal, la voix, les tâches programmées et Sentinelle s'activent ou se désactivent. Une fonction désactivée disparaît de l'écran, le serveur refuse ses routes et rien ne tourne pour elle ; ses données restent. Un administrateur décide pour l'instance, chaque membre peut masquer une fonction pour lui.

**Réglages → Organisation** : comptes, équipes imbriquables, rôles intégrés (propriétaire, administrateur, membre,
lecteur) et rôles personnalisés faits de permissions fines (`chat.use`, `atelier.use`, `studio.use`, `savoirs.*`,
`outils.*`, `modeles.*`, `fournisseurs.admin`, `api_externes.use`, `iam.admin`, `audit.read`, `gouvernance.admin`,
`pilotage.read`, `pilotage.admin`…), attribuables à un compte
ou à une équipe. Il reste toujours au moins un propriétaire.
- **Modèle par personne** : chacun choisit son modèle sans changer celui des autres ; modèles autorisés et modèle par
  défaut réglables par rôle ou par équipe (API externes réservées à qui en a la permission). Le moteur local est partagé
  à tour de rôle quand deux personnes veulent deux modèles locaux différents.
- **Connexion unique OpenID Connect** (« Se connecter avec l'annuaire de l'entreprise ») : Microsoft Entra ID, Okta,
  Keycloak, Google Workspace, Authentik… ; groupes de l'annuaire → équipes et rôle, création des comptes à la première
  connexion, mot de passe local de secours pour les propriétaires.
- **Connexion SAML 2.0** pour les annuaires sans OpenID Connect (AD FS, Shibboleth…), désactivée par défaut.
- **Compte d'annuaire LDAP / Active Directory** : connexion chiffrée obligatoire, groupes → équipes et rôle, bouton de test.
- **Provisionnement SCIM 2.0** (`/scim/v2`) : l'annuaire crée, met à jour et désactive les comptes et les équipes ;
  une désactivation coupe aussitôt sessions, clés d'API et réponses en cours.
- **Journal d'audit** filtrable, exportable en CSV ou JSON.

Les comptes existants passent automatiquement aux nouveaux rôles (le premier administrateur devient propriétaire).
Pas à pas (Entra ID, Okta, Keycloak, SCIM) et sécurité : [docs/iam.md](docs/iam.md).

## Téléphone et autres appareils

- **Accès hors de chez moi** (Réglages) : Seydam regarde ce que ton réseau permet, conseille une façon d'entrer et affiche un code à scanner. Tunnel WireGuard intégré (avec n'importe quelle box, sans droits d'administrateur), VPN de la box (Freebox réglée automatiquement), ou serveur à toi si rien ne peut entrer. Seydam lui-même n'est jamais ouvert sur Internet ([détails](docs/telephone.md)).
- **Connecter un téléphone** (Réglages → Compte) : un QR code à usage unique ouvre ton compte sur le téléphone, sans retaper
  le mot de passe. Il faut que l'accès réseau soit activé et que les deux appareils soient sur le même réseau.
- **Mot de passe oublié** : sur l'ordinateur, « Mot de passe oublié ? » (page de connexion ou Réglages → Compte) affiche un code à
  recopier (après Windows Hello s'il est configuré), puis demande un nouveau mot de passe. Aucune commande ; impossible depuis un autre appareil.
- **Synchronisation en direct** : conversations et réponses en cours se mettent à jour sur tous tes appareils ; « Continuer sur un
  autre appareil » y ouvre la conversation et ton brouillon.
- **Atelier et Studio à distance** : le dossier se choisit dans la page ; aucune fenêtre ne s'ouvre sur l'ordinateur.
- **Écran d'accueil** : Seydam s'ajoute comme une application. Détails et limites : `docs/telephone.md`.

## Gouvernance de la donnée et pilotage

- **Étiquettes de sensibilité** (public, interne, confidentiel, secret) sur les conversations, les collections, la
  bibliothèque et les projets, avec une étiquette par défaut par équipe. Le bouton « + » de la saisie la montre
  et la change.
- **Règles de sortie** appliquées avant tout envoi vers un modèle hors de la machine, partout (discussion, Atelier,
  Studio, recherche, tâches programmées, API `/v1`) : par défaut, « confidentiel » ne part jamais vers une API externe et
  « secret » ne quitte pas la machine. Un modèle non permis est remplacé par un modèle permis (local ou serveur de
  l'entreprise), sinon la demande est refusée avec un message clair.
- **Masquage** des données sensibles avant l'envoi vers une API externe, actif d'office sauf pour « public » (e-mails, téléphones, IBAN, cartes vérifiées par Luhn,
  n° de sécurité sociale, IP, clés et jetons) en jetons réversibles « [EMAIL_1] », remplacés par les vraies valeurs dans
  la réponse affichée.
- **Journal des envois** (qui, quand, quel serveur, quelle étiquette, combien de jetons, masquage) sans aucun contenu,
  exportable ; **rétention** par étiquette et par équipe, jamais de purge sans réglage explicite.
- **Pilotage** : jetons, requêtes, latences par utilisateur, équipe, modèle, fournisseur et période ; coût des API
  (prix saisis par l'administrateur) et énergie du moteur local (nvidia-smi, sinon estimation) ; quotas de jetons par
  jour ou de budget par mois, avec blocage ou simple alerte.
- **Conseiller de modèles** (Modèles → Conseiller, et une carte sur l'accueil au premier lancement, après un changement
  de matériel ou quand la veille trouve mieux) : un ensemble complet adapté à la machine, calculé à partir de ses
  mesures réelles, avec taille, espace disque, gain attendu et licence ; installation sur un clic, jamais de suppression.

Détails : [docs/gouvernance.md](docs/gouvernance.md) et [docs/pilotage.md](docs/pilotage.md).

## Optimisation du matériel

- **Moteur** : build officiel de llama.cpp choisi selon le système, l'architecture et la carte (`seydam/platforms.py`) : CUDA, avec la version adaptée au pilote NVIDIA (Blackwell compris), sinon Vulkan (AMD/Intel), ROCm (Linux, si installé), Metal (Mac Apple Silicon) ou CPU. Somme SHA-256 publiée vérifiée. En cas d'échec, Seydam AI repasse automatiquement au moteur suivant. Sous Windows, le moteur natif est utilisé par défaut ; si Windows le refuse (Smart App Control, binaires non signés), Seydam bascule sur le moteur Linux de WSL et l'explique, sans toucher aux réglages de sécurité.
- **Plan** : poids + cache KV (q8_0) + tampons de calcul comparés à la VRAM et à la RAM réellement libres. Les modèles MoE gardent l'attention sur le GPU et placent seulement les experts en RAM (`--n-cpu-moe`). Les modèles denses sont répartis par couches.
- **Autotune** : lancements réels du moteur ; on mesure les tok/s, on recule en cas de manque de mémoire, puis on pousse au maximum sur le GPU et on teste plusieurs nombres de threads.

## Réglage automatique par machine

Rien n'est supposé de la machine : chaque réglage sensible est mesuré là où Seydam tourne, puis retenu dans `state.json`.

- **Mode de chargement** (`seydam/loadmode.py`) : à l'installation d'un modèle, à son premier lancement (ou s'il change de disque ou de moteur) et à chaque `seydam tune`, Seydam lit quelques centaines de Mo du fichier du modèle, sans le GPU et en lecture seule : lecture directe (O_DIRECT, ou sans cache sous Windows), projection mémoire (mmap) et lecture simple, chacune sur une zone différente du fichier et limitée à 4 s. Le moteur Linux de WSL est mesuré dans WSL, avec `dd`, sur le fichier qu'il lira. Le mode le plus rapide parmi ceux que llama.cpp propose est retenu : `dio` (`--load-mode dio`), `mmap` (le défaut du moteur) ou `none` (`--no-mmap`). mmap reste le choix sauf gain d'au moins 25 %. Sous Windows natif, `dio` n'est utilisé que si le moteur le propose. Le plan du modèle garde `loadMode` et `loadProbe` (débits en Mo/s, date). Si un lancement échoue avec ce mode (option refusée, O_DIRECT impossible, erreur d'E/S), Seydam relance aussitôt avec le réglage par défaut. Si ce second essai passe, il retient l'échec dans `loadModeRefused` pour cette version du moteur.
- **Modèle par défaut et rôles** (`seydam/autopick.py`) : après chaque installation, `seydam tune` et `seydam bench`, Seydam choisit le modèle par défaut et celui de chaque rôle (général, code, raisonnement, vision). Seuls comptent les modèles qui tiennent sur la machine, d'après le plan de l'optimiseur (VRAM, RAM, bande passante détectées). Score : qualité du catalogue, plus 10 × borne(log2(tok/s ÷ vitesse visée), −3, +1), moins 15 sous la vitesse visée, moins 3 × borne(log2(loadS ÷ seuil rapide), 0, 3), plus 60 × (réussite au banc − 0,75) × n ÷ (n + 4), moins 15 en cas de débordement en mémoire partagée, plus 5 pour un spécialiste du rôle. Les tok/s et les loadS mesurés remplacent les estimations dès qu'ils existent. `/api/status` expose le résultat dans `choice`, avec une raison lisible (« choisi pour : rapide à charger (4 s), 45 tok/s, 18/20 au banc »). Un choix manuel (`seydam use <id> [--role r]`, ou `POST /api/choice {"slot": "default"|rôle, "id": id|null}`) n'est jamais écrasé. Le modèle par défaut imposé est aussi celui chargé au démarrage. `null` ou `seydam use auto` rend le choix à l'automatique.
- **Seuil du routeur** (`router.quick_load_s`) : en discussion, Seydam ne change de modèle pour une seule réponse que si le nouveau modèle charge vite *pour cette machine* : seuil = borne(1,5 × le plus court loadS mesuré parmi les modèles installés, 5 s, 20 s), et 8 s tant que rien n'est mesuré. Un loadS est mesuré à chaque lancement.
- **Moteur WSL** : la publication llama.cpp et la version CUDA du moteur Linux sont lues dans les publications officielles, selon le pilote détecté, et non fixées dans le code.

## Modèles de Hugging Face et veille des modèles

Le catalogue n'est qu'un point de départ : **Réglages → Modèles → Explorer Hugging Face** donne accès à tous les dépôts GGUF publiés (`seydam/hub.py`).

- **Recherche** par nom (ex. « LFM2 »), triée par téléchargements, date, tendance ou mise à jour. Les dépôts des organisations fiables sont signalés, les versions modifiées (« uncensored », « abliterated ») aussi.
- **Fiche d'un dépôt** : quantifications et tailles (fichiers en plusieurs parties compris), architecture, paramètres totaux et actifs (MoE), contexte, licence, projecteur vision. L'API Hugging Face donne l'essentiel ; l'en-tête GGUF est lu par requêtes Range et s'arrête au vocabulaire, soit quelques dizaines de Ko au lieu du fichier entier. Il donne les couches, les têtes KV et les couches d'attention des modèles hybrides.
- **Verdict pour cette machine** : l'optimiseur (le même que pour le catalogue) indique pour chaque quantification si le modèle tient en VRAM, en hybride (couches ou experts MoE en RAM), seulement sur le CPU, ou pas du tout. Il donne aussi la vitesse estimée et la quantification recommandée.
- **Prise en charge par le moteur** : Seydam lit la liste des architectures connues de la version installée de llama.cpp (son code source, mis en cache), et celle de la dernière publication. Si seule une version plus récente connaît l'architecture, il le dit et propose **Mettre à jour le moteur**. La nouvelle version est installée à côté de l'actuelle et vérifiée. Si le modèle actif ne se charge plus, Seydam revient à l'ancienne. Un moteur installé à la main n'est pas mis à jour automatiquement.
- **Installation en un clic** : toutes les parties du modèle et le projecteur vision vont dans `~/.seydam-ai/models/hf/<organisation>--<dépôt>/`. Le modèle s'enregistre comme les autres, avec ses rôles déduits du nom, des étiquettes et du projecteur (code, raisonnement, vision, généraliste). Le bouton **Rôles** permet de les changer (`PUT /api/models/{id}/roles`). Après l'installation, Seydam propose une **courte mesure de vitesse réelle** (une génération d'environ 128 tokens). Elle ne se lance jamais seule, car elle occupe la carte graphique. Elle donne au choix automatique une mesure à la place d'une estimation.
- **Désinstallation** (icône corbeille, `DELETE /api/models/{id}`) : fichiers Windows (toutes les parties et le projecteur), copies Linux faites pour le moteur WSL (`~/seydam-models`), plan, banc et choix par rôle. Un fichier partagé avec un autre modèle est gardé. Un modèle ajouté depuis l'ordinateur n'est que retiré de Seydam : le fichier reste en place, seule la copie du moteur WSL est supprimée.

**Modèles déjà sur l'ordinateur** (`seydam/modeles_locaux.py`) : **Réglages → Modèles → Ajouter un modèle que j'ai déjà**. On choisit un dossier, ou l'un des emplacements habituels de LM Studio, Ollama, Hugging Face et llama.cpp s'ils existent (chemins fixes : le disque n'est pas parcouru). Seydam y trouve les fichiers GGUF, sous-dossiers compris, en plusieurs parties ou avec leur projecteur vision, lit leur en-tête et donne l'avis pour la machine. Le fichier n'est ni copié ni déplacé (sauf la copie que fait le moteur WSL). En ligne de commande : `seydam import <fichier.gguf>`. Les autres formats (safetensors) ne sont pas lus. Depuis un autre appareil (téléphone, second ordinateur), **Envoyer un modèle…** transfère le fichier par morceaux, avec reprise après une coupure ; ce fichier-là appartient à Seydam et part avec le modèle.

**Veille des modèles** (`seydam/modelwatch.py`) : une tâche du planificateur passe une fois par jour, au plus tôt 10 minutes après le lancement. On peut la désactiver dans la page Veille. Elle regarde les GGUF publiés depuis 90 jours par une liste modifiable d'organisations (ggml-org, unsloth, bartowski, lmstudio-community, LiquidAI, Qwen, mistralai, google, microsoft, nvidia, ibm-granite, allenai, deepseek-ai, meta-llama, HuggingFaceTB et quelques autres éditeurs). Elle regarde aussi les modèles en tendance, gardés seulement si leur auteur est dans la liste, ou si leur modèle de base en vient et qu'ils ont au moins 100 « j'aime ». Elle écarte les versions modifiées, l'audio et les embeddings, ne garde qu'un dépôt par modèle de base (celui de l'éditeur, sinon ggml-org, unsloth, bartowski, lmstudio-community), puis applique la règle suivante.

Un candidat doit tenir sur la machine (vitesse estimée ≥ max(2 tok/s, la moitié de la vitesse visée), assez d'espace disque). Il doit être chargeable par le moteur installé ou par une version plus récente, et ne pas être déjà installé ni écarté. Il doit enfin **apporter quelque chose**, dans cet ordre :

1. **nouveau rôle** : il couvre la vision, le code ou le raisonnement, qu'aucun modèle installé utilisable ne couvre ;
2. **plus récent** : même famille qu'un modèle installé (LFM2 → LFM3, Qwen3 → Qwen4), version plus élevée, qualité estimée au moins égale à la sienne − 6 ;
3. **plus rapide** : pour un rôle partagé, qualité estimée ≥ celle du meilleur modèle installé − 2 et vitesse ≥ 1,5 × la sienne ;
4. **contexte plus long** : pour un rôle partagé, contexte ≥ 2 × celui du meilleur modèle installé, qualité ≥ la sienne − 5.

La qualité estimée vient du catalogue, sinon de la taille : 25 + 14 × log2(milliards de paramètres), un MoE comptant pour √(total × actifs). Les propositions apparaissent dans **Modèles à découvrir**, avec la raison, la taille, le verdict machine et un bouton Installer. Une notification signale les nouveautés. **Rien n'est jamais téléchargé sans un clic.** Seules des requêtes publiques et anonymes partent vers Hugging Face et GitHub, sans aucune donnée sur l'utilisateur.

## Capacités

Les capacités s'activent dans le panneau « Capacités et moteur » (bouton « + » de la saisie, ou Ctrl+Maj+K). Elles s'appelaient « kits » : l'API `/api/kits` et les réglages `kits` / `kitPreset` restent valables (`/api/capabilities` en est le nouveau nom).

| Capacité | Ce qu'elle fait |
|---|---|
| Recherche web | Sources directes d'abord (météo, versions, failles, taux de change, pays, entreprises, articles…), puis le moteur choisi (public, SearXNG, Tavily ou Brave Search avec ta clé). Si le moteur public refuse, repli annoncé sur les flux d'actualité d'une trentaine de médias (index local, 60 jours) et sur Wikipédia. Pages et PDF lus localement ; navigateur intégré en dernier recours. Chaque source montre sa phrase et sa date, et les chiffres cités sont contrôlés un par un |
| Mémoire | Préférences durables (« retiens que… »), modifiables dans les réglages |
| Documents | Indexation de ton coffre Obsidian, de tes dossiers et des fichiers ajoutés (Markdown, PDF, Word, HTML, code) ; recherche hybride mots-clés + sens (EmbeddingGemma) |
| Code | Exécution Python en bac à sable : dossier temporaire, réseau, sous-processus et écriture hors du dossier bloqués, limite de 60 s ; pandas, matplotlib et Excel disponibles |
| Données | CSV analysés, graphiques (barres, courbes, secteurs, nuages de points) |
| Vision | Images jointes, comprises par les modèles Qwen3-VL |
| Voix | Dictée avec whisper.cpp local, lecture avec des **voix neuronales locales** (Piper, une par langue) ou, à défaut, les voix du système, et **mode conversation** mains libres (bouton ondes) — voir « Conversation vocale » |
| Encyclopédie | Paquets Kiwix .zim hors ligne (voir « Connaissances ») : recherche, lecture et citation des articles |
| Apprentissage | 👍 / 👎 / ✏️ : les réponses validées ou corrigées sont réutilisées pour les questions proches ; export au format DPO/SFT |

Rien ne quitte ta machine, sauf les requêtes de recherche web quand cette capacité est activée.

## Conversation vocale

Le bouton ondes (ou Alt+V) ouvre une vraie conversation orale, entièrement locale :

- **Écoute** : détecteur de parole adaptatif dans le navigateur (énergie sur la bande de la voix, bruit de fond suivi en continu). La parole est transcrite **pendant** qu'on parle, par morceaux d'environ une seconde coupés aux petites pauses ; le texte s'affiche en direct, et à la fin il ne reste que le dernier morceau à transcrire. Côté serveur, **Silero VAD** (MIT) écarte les tours sans voix.
- **Deux modèles whisper** : la dictée garde le modèle précis (large-v3-turbo) ; la conversation utilise un modèle rapide choisi selon la machine (small-q8_0 à partir de 12 cœurs, sinon base-q8_0), téléchargé depuis huggingface ggerganov/whisper.cpp (MIT) à la première ouverture du mode vocal, avec un message visible. Ce second whisper-server tourne sur son propre port (8095, variable `SEYDAM_WHISPER_CONV_PORT`) seulement pendant la session vocale, avec un contexte audio réduit à la durée du morceau. Les morceaux ne servent qu'à l'affichage en direct : à la fin, la phrase ENTIÈRE est retranscrite avec un contexte audio trois fois plus large (~0,25 à 0,6 s), plus fiable que des morceaux mis bout à bout.
- **Langue verrouillée** : la conversation se tient dans la langue de l'interface (ou celle choisie dans le mode vocal) ; whisper ne devine plus la langue à chaque tour, ce qui confondait les langues sur les phrases courtes. Seydam ne bascule que vers une des « langues que je parle » (Réglages → Voix ; par défaut l'interface et l'anglais), sur une phrase de plus de 2 s détectée avec plus de 85 % de certitude. En apprentissage : langue maternelle et langue cible uniquement.
- **Fiabilité** : whisper reçoit en invite les noms propres et la fin des derniers échanges ; un filtre écarte les phrases inventées sur du bruit (« Sous-titres réalisés par… », « Merci d'avoir regardé »…), les répétitions en boucle et les tours sans voix (Silero VAD). Sur 16 phrases piégeuses (voix Piper + bruit à 10 dB), le taux d'erreur de mots passe de 44 % à 11 %.
- **Correction** : la transcription finale s'affiche ; un clic permet de la corriger et de relancer la réponse (l'échange mal compris est retiré).
- **Fin de parole rapide** : silence de fin adaptatif (0,4 s après une phrase courte, ~0,5 s après une longue). Dès 0,3 s de silence, la réponse est lancée en avance sur la transcription ; elle n'est lue qu'une fois la fin confirmée. Si l'on reprend la parole, elle est annulée sans rien lire et retirée de la conversation.
- **Réponse** : consignes orales (phrases courtes, sans markdown ni listes) dans la langue parlée ; la lecture commence dès la première phrase, avec la voix de la langue de chaque phrase. On peut fixer la langue dans la conversation, et écrire pendant le mode vocal.
- **Interruption** : parle (ou touche le cercle, ou Espace) pendant que Seydam répond : la voix baisse dès le premier son et se coupe en ~0,1 s, puis Seydam écoute.
- **Aucun rechargement** : tant que le mode vocal est ouvert, le choix automatique garde le modèle chargé (seul un choix explicite dans le menu des modèles en change), whisper et les voix restent préchargés. Si le modèle charge encore, Seydam le dit (« un instant, je me prépare »). Les latences du dernier tour s'affichent (transcription, début de réponse, premier son).
- **Apprendre une langue** : langue cible et niveau (A1 à C2). Seydam converse au niveau choisi, reformule les erreurs à l'oral et les note à l'écrit à côté (corrections, mots utiles, traduction sur demande), sans casser le fil. Débit de lecture réglable. En fin de séance, un récapitulatif (erreurs, mots) est enregistré ; « Réviser » relance une séance qui réemploie ces mots.

Voix neuronales (installées d'office à la première ouverture du mode vocal pour la langue de l'interface, les autres dans Réglages → Voix) : modèles **Piper** (dépôt rhasspy/piper-voices, MIT), ~63 Mo par langue, exécutés par **onnxruntime** (MIT) dans le processus de Seydam — aucun exécutable téléchargé, donc rien que Smart App Control puisse bloquer. Prononciation : **polyg2p** (Apache-2.0), avec un dictionnaire anglais dérivé du CMUdict (BSD) ; aucun composant GPL (comparaison : `docs/voix-prononciation.md`). Bibliothèques installées dans `~/.seydam-ai/engine/tts-py`, voix dans `~/.seydam-ai/models/voices`.

| Langue | Voix | Licence du jeu de données |
|---|---|---|
| Français | fr_FR-siwis-medium | CC-BY 4.0 (mention : SIWIS) |
| Anglais | en_US-ljspeech-medium | domaine public |
| Espagnol | es_ES-davefx-medium | CC0 |
| Allemand | de_DE-thorsten-medium | CC0 |
| Italien | it_IT-paola-medium | CC0 |
| Portugais | pt_BR-faber-medium | CC0 |
| Arabe | VoxCPM2 (carte graphique) | Apache-2.0 |

L'arabe n'a pas de voix Piper à licence libre : Seydam utilise VoxCPM2 (3,4 Go à télécharger) sur le moteur llama.cpp déjà installé. Il faut une carte graphique d'au moins 8 Go, dont 7 Go libres au moment de parler ; un modèle local passe toujours avant, et la carte est libérée après trois minutes sans parole. Premier son en un quart de seconde sur une RTX 5070 Ti Laptop. Les nombres, heures et sommes sont écrits en toutes lettres avant la lecture. Niveau « Je pars de zéro » dans « Apprendre une langue » : la leçon se fait dans ta langue, les mots nouveaux sont dits avec la voix de la langue apprise.

Pourquoi Piper plutôt que Kokoro-82M (Apache-2.0, plus expressif) : Kokoro n'a pas d'allemand et son modèle unique est plus lourd sur processeur ; Piper synthétise une phrase en 40 à 100 ms, ce qui permet un premier son en moins d'une seconde et demie.

## Connaissances

- **Encyclopédie hors ligne** : paquets Kiwix `.zim` (Wikipédia, Wiktionnaire, médecine, Stack Exchange, documentation…). Le catalogue affiche les tailles ; « Actualiser » lit tailles et dates exactes sur library.kiwix.org, et une recherche couvre toute la bibliothèque Kiwix. Rien n'est téléchargé sans que tu le demandes. Le téléchargement reprend après une coupure (fichier `.part`), puis le paquet est vérifié : taille, SHA-256 publié par Kiwix, somme de contrôle interne du ZIM. Paquets rangés dans `~/.seydam-ai/knowledge/zim` ; un `.zim` déjà présent ailleurs peut être référencé (sans copie, jamais effacé). Gestion réservée aux administrateurs.
- **Sciences** : neuf disciplines (mathématiques, physique, chimie, vie et Terre, informatique, intelligence artificielle, ingénierie, santé, cours en français) à installer en une fois, au niveau « Essentiel » (environ 6 Go) ou « Complet ». Sources : Wikipédia par thème, cours universitaires LibreTexts, questions-réponses Stack Exchange, Wikilivres et Wikiversité. Ces contenus gardent leur licence (le plus souvent CC BY-SA) et sont cités dans les réponses. Seydam cherche en français et en anglais, compare les sources et ne garde que les passages pertinents.
- **Moteur de lecture** : lecteur intégré, paquets non compressés, xz ou zstd (module `zstandard`, licence BSD, installé avec Seydam). Après l'installation d'un paquet, Seydam prépare en tâche de fond un index de tout son texte (quelques secondes à quelques minutes, environ un tiers de la taille du paquet) ; en attendant, la recherche se fait sur les titres. Si `libzim` est présent, l'index fourni avec le paquet peut aussi servir.
- **Collections** : la bibliothèque de documents devient une source parmi d'autres ; une collection regroupe des fichiers déposés (et, pour un compte avec accès à la machine, des dossiers). Elle appartient à son créateur, privée ou visible de tous en lecture.
- Les articles trouvés nourrissent la réponse et sont cités [n] ; chaque source ouvre l'article en lecture (texte seul, le HTML du paquet n'est jamais exécuté).

## Compétences

Une compétence = nom, nom d'appel, description, consignes, exemples de référence, sources liées (bibliothèque, collections, paquets), outils autorisés et tests d'évaluation. Pas d'entraînement des poids : elle progresse par ses exemples, par tes corrections (✏️ sur une réponse produite par la compétence, rangée à part et proposée comme nouvel exemple) et par ses tests.

- Dans la discussion, `@nom` l'appelle, avec autocomplétion (↑↓, Entrée ou Tab). Marquée « choix automatique », Seydam la prend aussi d'office quand une question lui correspond clairement (seuil prudent et écart net avec la suivante) ; le badge de la réponse le signale.
- Elle n'utilise que les outils qu'elle autorise, et seulement s'ils sont activés dans les capacités.
- « Évaluer » lance ses tests (critères : contient, ne contient pas, expression régulière, cite une source, jugé par le modèle) et donne un score, avec l'historique des derniers scores.
- Écran : barre latérale → Compétences, ou **Alt+C**.

## Kits installables (.seydamkit)

Un kit est une archive zip avec un `manifest.json` versionné (`format`, `formatVersion`, `id`, `version`, contenu) et l'empreinte SHA-256 de chaque fichier, signée en Ed25519 par la clé d'éditeur de la machine (facultatif). Il peut contenir des compétences, des collections, des références de paquets `.zim` (jamais le paquet lui-même), un réglage des capacités et des outils connectés (sans aucun secret).

- **Import** : aperçu complet avant installation (signature, empreinte, risques, commande exacte de chaque outil connecté). Rien n'est installé sans la case d'accord ; outils connectés, paquets et capacités se cochent un par un et demandent un administrateur. Un outil venu d'un kit demande toujours l'accord avant d'agir, ne remplace jamais une source existante, et le kit ne peut fournir ni valeurs d'environnement ni dossier de travail.
- Un kit modifié ou mal signé est refusé ; les chemins hors de l'archive sont refusés.
- **Désinstallation** propre : compétences, collections, outils connectés et réglage des capacités d'avant ; paquets `.zim` seulement si demandé.
- **Export** depuis l'onglet Kits. La structure (identifiant, version, empreinte, éditeur, fiche `catalog_entry`, éditeurs de confiance) est prête pour une future boutique, qui n'existe pas encore.

## Quatre espaces

Chaque espace a son **guide** (bouton « ? » ; « Guide » dans la barre latérale sur téléphone) : à quoi il sert, des exemples à
essayer, ce qui marche sur cette machine et les limites. Il se propose une seule fois, à la première visite.

- **Discussion** : la conversation habituelle (documents, web, code, mémoire, voix, recherche approfondie).
- **Atelier** : Seydam travaille dans un dossier que tu choisis : il lit, crée et modifie des fichiers et lance des commandes, uniquement dans ce dossier. Chaque écriture ou commande attend ton accord (réglable), est sauvegardée et peut être annulée.
  - **Plusieurs dossiers à la fois** : le bouton « + » de l'en-tête ouvre d'autres dossiers (site et API, par exemple). Seydam cherche dans tous, lit et modifie leurs fichiers (`@nom/chemin`) et peut lancer une commande dans chacun. Un clic sur un dossier le montre dans l'éditeur et le terminal. La règle de confidentialité la plus stricte des dossiers ouverts s'applique.
  - **Deux façons de travailler**, au choix dans l'en-tête de l'Atelier et modifiables à tout moment (mémorisées pour chaque dossier) :
    - **Guidé** : suggestions de départ, méthode pas à pas, cartes d'accord.
    - **Libre**, en autonomie : une simple discussion sur le dossier. Seydam explore, tient une **liste de tâches** affichée et mise à jour en direct, lit, modifie, lance les commandes et les tests, et itère jusqu'au résultat ; il ne pose de question que si c'est nécessaire et termine par un résumé. Les actions s'affichent de façon compacte (outils repliables, diffs, sorties de commandes).
  - Les niveaux d'accord restent les mêmes dans les deux modes : demander avant chaque modification, modifications libres, tout autoriser.
  - Dans le champ de saisie : `/plan <demande>` (liste de tâches sans rien modifier, puis feu vert), `/tests` (lance les tests détectés et corrige), `/diff` (toutes les modifications de la conversation), `/annuler` (défait la dernière modification), `/effacer` (conversation vide, même dossier), `/aide` ; `@fichier` joint le contenu d'un fichier du dossier (complétion automatique) ; `!commande` lance toi-même une commande dans le dossier, sans passer par le modèle.
- **Machines reliées** : deux Seydam d'un même réseau partagent leur puissance (Réglages → Machines reliées). On les relie avec un code à usage unique. Quand le moteur local est occupé, la demande part vers l'autre machine si son modèle est aussi capable ; les agents en parallèle s'y répartissent aussi ; si elle s'éteint, la réponse est reprise ailleurs. Le certificat est épinglé, le jeton n'ouvre que le modèle local chargé, rien n'est gardé chez le prêteur, et le prêt est désactivé par défaut. Un modèle n'est jamais coupé en deux entre machines.
- **OpenDocument** (.odt, .ods, .odp) : un fichier reçu s'ouvre à côté de la conversation, dans une copie de travail ; tout document Word, Excel ou PowerPoint se télécharge aussi dans ce format, et Seydam peut en créer. Aucune suite bureautique n'est nécessaire. Passent le texte et sa mise en forme, les listes, tableaux, images, formules, formats de nombre et notes. Graphiques, animations, commentaires et suivi des modifications ne passent pas.
- **Git jusqu'à la demande de fusion** (éditeur de code, Atelier et Studio) : branches, commits, envoi et réception, puis demande de fusion sur GitHub, GitLab ou Bitbucket (créée avec l'outil `gh` s'il est installé et connecté, sinon préparée dans le navigateur). Seydam peut rédiger le message et la description. Il ne force jamais un envoi, ne fusionne pas des branches qui ont divergé, et signale les fichiers qui ont l'air de contenir un secret avant le commit. Rien ne part sans un clic, et l'agent n'a pas ces boutons.
- **Consignes et actions d'un projet** (éditeur de code → Projet) : le fichier `AGENTS.md` à la racine dit à Seydam comment travailler dans le dossier ; il ne donne aucun droit. Les actions automatiques sont des commandes lancées après chaque fichier modifié ou à la fin d'une tâche ; si l'une échoue, Seydam lit l'erreur et corrige, deux fois au plus. Elles sont rangées chez Seydam, jamais dans le dossier : un projet téléchargé ne peut pas en apporter.
- **Terminal intégré** (Atelier et Studio, bouton « Terminal » ou Ctrl+`) : les terminaux du système, en onglets, ouverts dans le dossier de travail : PowerShell, invite de commandes, Git Bash, chaque distribution WSL (sous Linux/macOS : les shells de /etc/shells). Accessible uniquement depuis l'interface de Seydam (connexion locale, même origine).
- **Studio, deux espaces séparés** : **Code** et **Design**. Dans Code, le mode **Libre** est une simple conversation (le dossier est facultatif : Seydam en crée un
  dans `Seydam`, dans ton dossier personnel ; variable `SEYDAM_PROJETS` pour un autre endroit) et le mode **Projet** suit les étapes.
- **Écrire pendant que Seydam travaille** : un message envoyé en cours de réponse n'interrompt rien. Seydam le lit à sa prochaine étape, ou juste après sa réponse. Tant qu'il n'est pas lu, tu peux le
  modifier ou le retirer. Après un arrêt, il n'est jamais envoyé tout seul.
- **Plusieurs agents en parallèle** (Atelier et Studio, bouton « Plusieurs agents », ou en le demandant) : Seydam découpe le travail entre 2 à 4 agents. Chacun a sa copie du dossier ; le vrai dossier ne
- **Images** (Studio → Image et vidéo, et dans les conversations) : créer une image à partir d'une description, la retoucher, partir d'une photo, demander une autre version. Tout se fait sur la machine, dans la galerie de chaque compte ; les métadonnées des photos importées sont retirées. À installer à la demande (environ 7 Go) : moteur [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) (licence MIT) et modèle FLUX.2 klein 4B (Apache 2.0), versions fixées et vérifiées par empreinte. « Préciser ma description » fait reformuler le texte par le modèle de discussion ; s'il est distant, la page le dit. Une carte graphique est conseillée ; 12 Go de mémoire au minimum. Mesuré sur une RTX 5070 Ti portable : environ 33 s pour la première image, puis 4 s (1024 × 1024), 12 s pour une retouche. Pas encore essayé avec le vrai moteur sous Linux et macOS. Un deuxième modèle peut être ajouté, Z-Image Turbo (Apache 2.0, environ 7 Go de plus, création seulement, 25 s par image) ; la page permet de choisir le modèle d'images et le modèle de langage qui aide.
- **Diagrammes** : un bloc ```` ```mermaid ```` est dessiné dans les réponses, les documents Markdown et le Studio (organigrammes, séquences, classes, états, bases de données, plannings, cartes mentales…). Clic pour agrandir, téléchargement en SVG, clair ou sombre. Tout se fait sur l'appareil ; chaque diagramme est une image isolée. Bibliothèque : Mermaid 13.0.0 (MIT, `seydam/ui/mermaid.LICENSE.txt`).
- **Connecteurs** (Réglages → Outils connectés → Mes comptes) : chacun relie ses propres comptes Atlassian, GitLab, Notion, Linear, Figma, Canva ou Sentry en autorisant Seydam sur le site du service (OAuth 2.1 avec PKCE) ; GitHub se relie avec une clé personnelle. Aucun mot de passe ne passe par Seydam. Les jetons restent dans un fichier privé, séparés par compte, et ne servent qu'à la personne qui les a donnés. Accord demandé avant chaque action (réglable), retrait en un clic.
- **Progrès** (Compétences → Progrès) : Seydam relit tes corrections et propose une habitude (une compétence, ou de meilleures consignes pour une compétence existante). Il l'essaie à part, avant et après, sur tes questions ; elle ne s'applique qu'avec ton accord, jamais si une réponse a empiré, et se retire d'un clic. Une proposition n'est que du texte : ni la sécurité, ni les droits, ni les tests, ni le code ne changent.
- **Mises à jour** (Veille, administrateurs ; `maj.py`, `relais.py`) : chercher, vérifier l'empreinte et la signature, essayer à part, sauvegarder les données, installer, redémarrer. Sans première réponse de la nouvelle version, l'ancienne revient avec les données. Rien ne s'installe sans clic. Une copie suivie par Git se met à jour avec Git ; une entreprise peut servir ses versions avec `SEYDAM_MAJ_URL`. Préparer et signer une version : `outils/publier.py`.
- **Veille** (page à part) : modèles qui conviennent à la machine, failles connues des composants de Seydam (base OSV, éteinte au départ), alertes du CERT-FR et nouveautés de l'IA. Deux modèles se comparent sur les mêmes questions (`comparaison.py`) : réponses anonymes, choix de la personne, puis retour au modèle d'avant tant qu'elle n'a rien décidé. Un article peut devenir une compétence, essayée avant et après dans Progrès. Rien ne s'installe sans accord ; les corrections de Seydam arrivent avec ses mises à jour.
- **Mode éditeur** (Veille, administrateurs ; `editeur.py`, en option) : pour qui publie Seydam, et seulement quand il tourne depuis un clone Git de ses sources. Une faille connue relève la version du composant ; une idée ou un article est confié à un agent qui écrit dans une copie sans Git, sans commande ni réseau. La personne lit les changements, lance toute la suite de tests (composants installés à part, échecs comparés à la version publiée), puis accepte l'envoi d'une branche et d'une demande de fusion. Rien n'est fusionné ni publié, et le Seydam qui tourne n'est jamais modifié.
- **Réglages** : six groupes (Général, Mon compte, Modèles, Voix et langues, Données et outils, Appareils et organisation) et une recherche qui mène à la bonne ligne. Chacun ne voit que les pages permises par ses droits.
- **Notifications** (cloche) : nouveautés, veille, tâches terminées et alertes de sécurité, selon les droits de chaque personne.
- **Assistant vocal** (Ctrl+Maj+Espace, ou la barre latérale) : une bulle qui écoute une phrase, répond à voix haute et agit dans Seydam : ouvrir un écran, lancer une demande, retrouver une conversation, créer un rappel ou une image, changer le thème ou la langue, lancer une analyse de l'ordinateur. Liste fermée d'actions : rien n'est supprimé, payé ni envoyé ; un rappel ou une analyse attend un « oui ». La voix est transcrite sur ta machine ; le texte va au modèle choisi. Sans dictée installée, on écrit dans la bulle.
- **Cours** (Discussion, bouton « Apprendre » ou « je veux apprendre… ») : un plan de chapitres et de leçons à côté de la conversation, des leçons courtes dont les exemples se modifient et s'exécutent sur place, puis des exercices corrigés (code, calcul, choix). La solution d'un exercice de code est exécutée avant de le montrer, les calculs et les choix sont relus une deuxième fois, et les réponses sont jugées par l'exécution. La progression est gardée avec la conversation et se reprend dans « Mes cours ».
- **Ce que Seydam sait** (Réglages) : Seydam connaît ses capacités réelles, constatées sur l'installation (prêtes, à installer, désactivées, non autorisées), ses limites, sa machine et la date ; il s'appuie dessus pour dire ce qu'il peut faire ou non et vers quel espace aller. Les souvenirs sur la personne sont listés et effaçables ; ceux sur ses proches demandent son accord. La description de la machine n'est jamais transmise à un modèle externe.
- **Expériences sans code** (Studio → Laboratoire → Expériences) : 38 paillasses de chimie, physique, mathématiques, statistiques, biologie, IA et informatique, à manipuler avec des curseurs : équilibrer une réaction, doser un acide, dessiner une molécule, lire un gel d'électrophorèse, monter un circuit, étudier une fonction, analyser un tableau, entraîner un réseau de neurones… Le calcul est montré étape par étape et chaque essai se note dans un cahier de laboratoire, propre à chaque compte et exportable. Dans une leçon ou une réponse, Seydam place l'expérience qui convient. Ce sont des modèles de calcul pour comprendre et préparer : ils ne remplacent pas une mesure réelle. Le calcul exact, les molécules et l'apprentissage automatique demandent les composants du laboratoire (Python, chimie).
- **Machines virtuelles** (Studio → Laboratoire → Expériences → Systèmes et réseaux, et dans les leçons) : de petits ordinateurs Linux complets, simulés dans la page par v86, sans rien installer sur l'ordinateur ni droit d'administrateur. Cinq exercices dont les objectifs sont vérifiés dans les machines : terminal, réseau et pare-feu, test d'intrusion puis réparation, enquête après une attaque, vrai domaine compatible Active Directory (Samba). Les machines d'un exercice ne voient qu'elles-mêmes : ni Internet, ni réseau de la maison, ni fichiers. À la première utilisation, Seydam télécharge les paquets officiels d'Alpine Linux (25 Mo, 75 Mo avec le domaine), vérifie leurs signatures, les prépare une fois et garde leur mémoire figée ; elles repartent ensuite en quelques secondes. Ce n'est pas Windows Server : les protocoles sont les mêmes, les outils d'administration diffèrent.
- **Laboratoire** (Studio → Laboratoire, bouton « Exécuter » des blocs de code, et dans les conversations) : un bac à sable pour expérimenter. Python scientifique (calcul formel, simulations, statistiques, apprentissage automatique, biologie, cryptographie), SQL, R, Octave (proche de MATLAB, avec tracés), C, C++ et C#, Java, Go, Rust, PHP, Perl, Ruby, Lua, Prolog, JavaScript, TypeScript, et SMILES pour dessiner molécules et réactions. Formules, tableaux et figures sont affichés ; des exemples sont proposés par discipline. Chaque essai tourne dans un processus à part, sans réseau, sans écriture sur le disque ni accès à tes fichiers, avec une limite de temps (60 s), de sortie et de mémoire. Les langages s'installent à la demande (téléchargements vérifiés) ; `SEYDAM_LABO_ESSAI=<dossier>` lance les tests avec le vrai moteur.
- **Téléphone Android, en option** (Réglages → Fonctions, puis onglet « Téléphone » d'un projet du Studio) : le vrai émulateur Android 16, affiché en direct dans Seydam, pour essayer une application (.apk construit par le projet, ou fichier ajouté), ouvrir la page web du projet, tourner l'écran et faire corriger une panne. Désactivé par défaut. À l'installation (1,2 Go, 9 Go libres), la personne accepte elle-même la licence du kit de développement Android ; les fichiers viennent directement de son éditeur, en version fixée et avec empreinte vérifiée, et rien n'est redistribué avec Seydam. Dossier, ports et clés sont à part : un autre kit Android déjà présent n'est ni lu ni modifié. Un seul téléphone par ordinateur, tenu par une personne à la fois et remis à zéro quand il change de mains ; il s'endort après 15 minutes sans spectateur. Les applications essayées n'atteignent ni Seydam ni les services locaux de l'ordinateur, sauf le port de la page qu'on ouvre exprès. Limites : construire un .apk demande les outils Android de l'ordinateur, la virtualisation du processeur est nécessaire (« Plateforme de l'hyperviseur Windows », /dev/kvm sous Linux ; Seydam le dit et ne change aucun réglage), pas de son ni d'appareil photo, pas d'iPhone (son simulateur n'existe que sur un Mac). Essayé sous Windows seulement.
- **Projets** (Studio → Projets) : la liste de ses projets, la même sur tous ses appareils : avancement, prochaine tâche, état Git, épingler, archiver, retirer (le dossier reste). Dans un projet : **entretien** sur demande (README absent, documentation vieillie, tests, notes TODO, Git, et sur accord les failles connues des dépendances via la base publique OSV) et **documentation** lisible avec ses diagrammes. Rien n'est corrigé seul : la demande est préparée dans la conversation du projet, à relire puis envoyer.
- **La voix dans tous les champs** : le champ de texte où l'on écrit montre deux boutons. « Dicter » écrit pendant qu'on parle ; « En parler avec Seydam » ouvre l'assistant vocal, qui discute, écrit le champ, puis le corrige tour après tour. Absents des mots de passe, codes, adresses, chemins de fichiers et de l'éditeur de code.
- **Montage vidéo** (Studio → Image et vidéo → Vidéo) : couper, déplacer, accélérer, enchaîner des vidéos et des photos ; titres, musique qui s'efface quand on parle, silences retirés en un clic, sous-titres écrits par la dictée déjà installée (ils suivent les coupes, se corrigent et s'exportent en .srt). Une demande en langage naturel (« raccourcis à 30 secondes ») est traduite en montage par le modèle, puis vérifiée par Seydam ; elle s'annule comme le reste. Les fichiers d'origine ne sont jamais modifiés. L'export (MP4, 1080p) utilise ffmpeg : celui de l'ordinateur, sinon une version LGPL téléchargée à la demande et vérifiée par empreinte (sous macOS : `brew install ffmpeg`). Avec un modèle distant, la demande, les noms des fichiers et le texte des paroles lui sont envoyés, jamais les images ni le son. Limites : les vidéos HDR sont exportées sans conversion de couleurs ; un seul export à la fois.
- **Création de vidéos** (Studio → Image et vidéo → Vidéo → Créer, ou « Animer » sur une image) : 2, 3 ou 5 secondes sans son, à partir d'une description ou d'une image, posées dans le montage. À installer à la demande (environ 10,5 Go) : Wan 2.2 TI2V 5B dans sa version rapide FastWan (Apache 2.0), avec le moteur des images. Mesuré sur une RTX 5070 Ti portable (12 Go) : 28 s pour 2 secondes de vidéo, 50 s pour 5 secondes, en 832 × 480. Pendant ce temps, le modèle de discussion local rend la carte graphique, puis revient. Limites : en animant une image, des détails changent (textes, visages, couleurs) ; très lent sans carte graphique.
  change qu'à la fin, avec ton accord selon le niveau choisi. Si deux agents ont modifié le même endroit, rien n'est écrasé : Seydam compare et tranche. Un moteur local qui n'a qu'une place les fait
  passer l'un après l'autre ; le gain de temps vient avec un modèle distant, ou une carte qui a plusieurs places.
- **Navigateur intégré** (Studio et Atelier) : la page du projet s'ouvre dans Seydam, y compris depuis un téléphone. Seydam voit la même page que toi : il lance le projet, lit les
  erreurs, clique et écrit pour vérifier son travail. Il utilise Edge, Chrome ou Chromium déjà installé, avec un profil à part (jamais tes onglets ni tes comptes). Ouvrir un site
  extérieur ou y agir demande ton accord ; Seydam ne peut pas s'y ouvrir lui-même et aucun fichier n'y est téléchargé.
- **Studio** : de l'idée au logiciel fini, en 8 étapes validées une à une (idée, cadrage, cahier des charges, maquettes, technique, plan, construction, livraison). Spécification complète : [docs/studio-spec.md](docs/studio-spec.md).
  - **Projet ou Libre**, au choix à la création et modifiable ensuite dans la barre du projet : **Projet** suit les étapes ci-dessous (brief, cahier des charges, étapes, livrables) ; **Libre** se passe d'étapes : tu décris, Seydam construit tout de suite une première version, l'aperçu se met à jour au fil de l'eau et vous itérez en discutant. Repasser en Projet reprend les étapes en tenant compte de ce qui existe déjà.
  - **Aucun code avant validation du plan** (mode Projet) : avant cette étape, Seydam ne peut écrire que les documents du projet (`SPEC.md`, `maquettes/`, `TECHNIQUE.md`, `PLAN.md`).
  - Éditeur de code intégré (CodeMirror, hors ligne), aperçu en direct pour le web et les jeux web, avec remontée des erreurs et bouton « Corriger » ; onglet Sortie pour lancer les autres programmes.
  - Points de restauration Git à chaque étape validée et à chaque tâche terminée, avec retour en arrière depuis l'interface.
  - Le modèle suit l'étape : modèle de réflexion pour le cadrage, les specs et le plan, modèle de code pour les maquettes et la construction.
  - **Espace Design** (onglet « Design ») : une toile vectorielle pour dessiner et coder à la fois.
    - Plans de travail aux formats courants (écran web, mobile, tablette, diapositive, affiche A4/A3, carte de visite, publications et stories, bannière, logo), formes, textes, images importées (fichier, glisser-déposer, coller), 55 icônes, groupes et calques, alignement et répartition, grille de 8 px et repères magnétiques, zoom et défilement ; annuler / rétablir, copier / coller, raccourcis habituels (V R O L T F H, Ctrl+Z, Ctrl+G, flèches…) ; couleurs et typographies partagées, composants simples dont les instances suivent les modifications.
    - Le document est un JSON validé par un schéma strict (`seydam/design.py`), enregistré dans le projet (`design/*.design.json`), avec un historique de versions (`.seydam/design/`).
    - **Design par l'IA** : tu décris (« page d'accueil pour une boulangerie », « un logo », « affiche de concert ») et le modèle produit un design structuré (JSON de toile, ou SVG / HTML convertis en éléments modifiables) ; retouches en langage naturel sur toute la toile ou sur la sélection (« plus aéré », « passe le titre en gras »). La réponse est toujours validée ; illisible, elle est redemandée une fois avec l'erreur, puis refusée proprement sans toucher à la toile. Le mode suit le choix **Projet / Libre** du Studio : Projet = brief → pistes (vignettes) → choix → itérations, chaque étape versionnée ; Libre = discussion, la toile change au fil de l'eau.
    - **Plusieurs écrans en une demande** : coche « Plusieurs écrans reliés entre eux » (ou parle d'une application) ; Seydam propose la liste des écrans, tu la corriges, puis il les dessine un par un dans le même style. Pour les formats mobile, tablette et web, le modèle décrit le contenu en blocs et Seydam fait la mise en page : pas de textes qui se chevauchent, contrastes vérifiés, même barre de navigation partout.
    - **Lancer** : la maquette devient un prototype cliquable (cadre de téléphone ou de tablette, retour, zones cliquables, plein écran ; sur un téléphone, il occupe tout l'écran). Le lien d'un élément se choisit dans Propriétés → « Au clic » ; « Transformer en code » en fait de vraies pages reliées.
    - **Design ↔ code** : « Transformer en code » écrit un HTML/CSS propre et responsive dans le projet (`maquettes/` avant la construction, `pages/` ensuite ; mise en page déduite en lignes et colonnes flex, tailles de titre fluides, passage en colonne sous 720 px, couleurs partagées en variables CSS) et l'affiche à côté de la toile ; « Importer depuis le code » transforme une page HTML du projet en toile modifiable (mesure fidèle dans le navigateur, conversion approchée côté serveur en secours).
    - **Exports** PNG (×2), SVG et PDF (une page par cadre), téléchargés et, au choix, enregistrés dans `exports/` du projet.
    - Tout est embarqué, sans dépendance externe : rendu, PDF et icônes écrits pour Seydam (même licence que Seydam) ; polices Poppins et Caveat déjà fournies (SIL Open Font License 1.1, usage commercial autorisé).
- **Sentinelle** : centre de sécurité de la machine qui fait tourner Seydam.
  - **État d'ensemble** : « Protégé », « À corriger » ou « En danger », par domaine, avec les points à traiter du plus urgent au moins urgent.
  - **Corrections** : pare-feu, antivirus, SMB 1, Bureau à distance, compte Invité… La commande exacte est montrée, tu confirmes, le système demande l'autorisation, puis Sentinelle vérifie le résultat. La plupart s'annulent depuis le journal.
  - **Ce qu'elle regarde** : ce qui sort sur le réseau et ce qui y entre (programme par programme, avec les destinations), les ports en écoute, le pare-feu, l'antivirus (Windows Defender, Gatekeeper…), les mises à jour, le chiffrement du disque (BitLocker, FileVault, LUKS), les programmes au démarrage, les services, les comptes administrateurs et les partages. Windows, macOS et Linux.
  - **Surveillance facultative** : relecture régulière tant que Seydam est ouvert, avec une alerte seulement pour du nouveau (port, compte administrateur, programme au démarrage, partage).
  - **Accord d'abord** : rien n'est lu avant ton accord, donné après avoir vu la liste de ce qui sera lu. L'analyse est en lecture seule, et rien n'est corrigé sans une confirmation à chaque fois.
  - **Aucun service en ligne par défaut** : base pays et organisation locale et facultative, résolution inverse en option.
  - **Analyse** : des règles fixes donnent la note et les constats. Le modèle local explique, priorise et répond aux questions sur le rapport, car les rapports sont étiquetés « secret ».
  - **Historique** : comparaison avec l'analyse précédente (« nouveau programme qui communique »), rapports supprimables.
  - **Droits** : permissions `sentinelle.use` (analyser) et `sentinelle.corriger` (corriger, devant l'ordinateur seulement), réservées par défaut aux propriétaires et administrateurs. En mode serveur, c'est le serveur qui est analysé.
  - Détails : [docs/sentinelle.md](docs/sentinelle.md).

## Seydam Code dans le terminal

`seydam code [dossier]` ouvre l'assistant de code en plein écran dans le terminal (Windows Terminal, PowerShell, terminaux Linux et macOS). C'est l'Atelier en mode **Libre**, sur n'importe quel projet et dans tous les langages : mêmes outils, mêmes accords, mêmes sauvegardes, et les conversations apparaissent aussi dans l'Atelier de l'application.

```powershell
seydam code                      # dossier courant
seydam code C:\projets\api --mode modifs
seydam code -c                   # reprend la dernière conversation de ce dossier
seydam code -p "lance les tests et corrige ce qui échoue" --mode tout   # non interactif (scripts)
```

- **Conversation en flux** avec le modèle local, via le serveur Seydam (API `/api/chat`, le dossier comme dossier de travail). Si Seydam n'est pas lancé, il est démarré en arrière-plan (`--sans-demarrage` pour seulement l'expliquer).
- **Outils visibles** : lectures, recherches, écritures, commandes et leurs sorties ; **diffs colorés** avant chaque accord et après chaque modification.
- **Accords** : `--mode demander` (défaut : chaque écriture ou commande attend `o` / `n` / `t` = toujours pour cette réponse), `modifs` (modifications libres, commandes sur accord), `tout`, `lecture` (lecture seule : ni écriture ni commande). Une commande qui **installe** quelque chose (pip, npm install, cargo add, apt, winget, Install-Module…) demande toujours l'accord, quel que soit le mode.
- **Commandes** : `/aide`, `/modèle [id|auto]`, `/mode`, `/annuler` (dernière modification), `/diff`, `/effacer`, `/compacter` (résume et repart du résumé), `/reprendre [n]` (conversations précédentes du dossier), `/quitter`, ainsi que `/plan` et `/tests` de l'Atelier. `@fichier` joint un fichier (complétion avec Tab), `!commande` lance une commande dans le dossier sans le modèle. **Échap** interrompt la réponse (la partie écrite est gardée) ; Alt+Entrée ou Ctrl+J pour une nouvelle ligne ; PgPréc/PgSuiv pour défiler.
- **Mode non interactif** : `-p "consigne"` (ou `-p -` pour lire l'entrée standard) écrit la réponse sur la sortie standard, les outils sur la sortie d'erreur ; `--json` pour un résultat structuré. Code de sortie : 0 si tout va bien, 1 en cas d'erreur, 2 si une action a été refusée (aucun accord possible sans personne : choisis `--mode modifs` ou `tout`).
- **Comptes** : en local, l'utilisateur implicite de l'ordinateur ; avec plusieurs comptes ou sur un serveur distant (`--serveur https://…` ou `SEYDAM_URL`), une clé d'API personnelle (Réglages → Compte → Clés d'API) passée par `--cle` ou `SEYDAM_API_KEY`. Sur un serveur distant, le dossier est un chemin **du serveur**.
- **Langue** : messages du terminal en français ; en anglais si `SEYDAM_LANG` ou `LANG` l'indiquent (la réponse du modèle suit la langue du message).
- **Tous les langages** : à chaque message, Seydam détecte les langages du dossier et les outils présents **dans le PATH**, et donne au modèle les commandes pour tester, construire, exécuter et vérifier (lint) : Python (pip, uv, poetry), JavaScript/TypeScript (npm, pnpm, yarn, bun, Deno), Go, Rust, Java/Kotlin (Maven, Gradle, Android), C/C++ (CMake, Meson, Make), C#/F# (.NET), PHP (Composer), Ruby (Bundler, Rails), Swift (SwiftPM, Xcode), Dart/Flutter, Elixir (Mix), Haskell (Stack, Cabal), Lua (LÖVE, busted, luacheck), R, Julia, scripts shell (bats, shellcheck) et PowerShell (Pester, PSScriptAnalyzer), plus `just` et `task`. Un outil absent est signalé, jamais installé sans accord (détection : `seydam/modes.py`).
- Interface plein écran : [prompt_toolkit](https://github.com/prompt-toolkit/python-prompt-toolkit) (licence BSD, maintenu, pur Python, une seule dépendance ; gère nativement la console Windows comme les terminaux VT100). Sans lui, ou hors d'un vrai terminal, une interface ligne à ligne prend le relais (`--simple` pour la forcer).

## Outils connectés (MCP et API)

Dans **Réglages → Outils connectés**, Seydam se branche sur tout outil compatible **MCP** (Model Context Protocol) : serveur local lancé en ligne de commande, ou serveur distant en HTTP. Il se branche aussi sur toute **API décrite par OpenAPI**. On peut coller une configuration `mcpServers` venant d'une autre application compatible MCP (éditeur de code, client de bureau).
- **Outils** : ils sont proposés au modèle en Discussion et en Atelier, seulement les plus pertinents à chaque message.
- **Accord** : réglable par source (toujours demander, lecture seule sans demander, tout autoriser).
- **Secrets** : rangés à part, masqués dans l'interface et dans les journaux.

Toutes les façons de piloter des outils, et leurs risques : [docs/pilotage-outils.md](docs/pilotage-outils.md).
## Tâches programmées

Seydam peut travailler seul à heure fixe : un point chaque matin, une veille sur un sujet, un rapport chaque vendredi…
Barre latérale → **Tâches programmées**, ou directement dans la discussion (« tous les jours à 8 h, fais-moi un point sur… ») :
le modèle propose la tâche avec l'outil `programmer_tache`, et rien n'est créé sans ta confirmation.

- **Quand** : une fois, toutes les N minutes ou heures, chaque jour à HH:MM, certains jours de la semaine, expression cron à 5 champs
  (avec l'aperçu des 5 prochaines exécutions), ou au démarrage de Seydam. Heure locale ; le changement d'heure est géré.
- **Où** : en Discussion, ou dans l'Atelier sur un dossier. Personne n'étant là pour approuver, une tâche de l'Atelier ne fait que
  **lire** par défaut ; modifier des fichiers ou exécuter des commandes doit être autorisé explicitement pour cette tâche.
- **Résultat** : chaque exécution crée une conversation « [Tâche] nom — date », avec statut, durée et historique (50 dernières).
  Notification dans l'interface, et du navigateur si tu l'autorises.
- **Partage du moteur** : une seule tâche à la fois ; une tâche attend que tu aies fini d'utiliser le modèle et ne déclenche pas
  de long changement de modèle pendant que tu travailles.
- **Rattrapage** : si Seydam était arrêté à l'heure prévue, la tâche s'exécute une fois au redémarrage, ou est ignorée (au choix).

**Limite** : les tâches ne tournent que lorsque Seydam est lancé. Pour qu'il démarre à l'ouverture de ta session Windows, tu peux
créer toi-même une tâche dans le Planificateur de tâches de Windows (Seydam ne le fait pas à ta place) :

```powershell
schtasks /Create /TN "Seydam AI" /SC ONLOGON /RL LIMITED /TR "\"C:\chemin\vers\seydam-ai\seydam.cmd\" serve --no-browser"
```

(remplace le chemin par celui de ton dossier Seydam ; pour la retirer : `schtasks /Delete /TN "Seydam AI" /F`).

## Ta machine

À la fin de l'installation, puis dans le Studio et dans **Réglages → Ta machine**, Seydam résume ce que ton ordinateur sait faire : un palier (Essentiel, Confort, Avancé, Expert), des durées concrètes calculées à partir des vitesses mesurées (« une page web : ~2 min », « un petit jeu 2D : ~19 min »), le modèle attribué à chaque rôle et les outils de développement disponibles. Ces outils sont seulement cherchés dans le PATH et vérifiés en leur demandant leur version : Seydam n'explore pas le disque.

## Intelligence locale

- **Interpréteur de code** : pandas, numpy, matplotlib et openpyxl dans le bac à sable. Les figures s'affichent dans la conversation et les fichiers créés (Excel, CSV, PNG…) sont téléchargeables. Ils restent disponibles pour les questions suivantes.
- **Recherche approfondie** (bouton dans la barre de saisie) : 4 à 6 recherches, une relance sur ce qui manque, un tri des passages par sens, puis un rapport structuré et sourcé. Les citations qui ne renvoient à aucune source sont retirées automatiquement.
- **Demandes dosées selon la machine** : Seydam retient la vitesse réelle de chaque modèle local (lecture et écriture) au fil des réponses. Sur une machine rapide, rien n'est réduit. Sur une machine lente, un long document est lu par passages utiles, les gros travaux avancent par petites étapes, les délais s'allongent au lieu de couper, et une lecture de plus de 12 secondes est annoncée. Le niveau retenu est affiché dans Réglages → Système.
- **Choix automatique du modèle** (menu des modèles) : quand plusieurs modèles sont installés, une image va au modèle vision, le code au modèle code et un problème difficile au modèle qui réfléchit.
- **Modèles 2025 au catalogue** : gpt-oss 20B (OpenAI), Qwen3 30B-A3B Thinking et Instruct 2507, Qwen3 Coder 30B-A3B.

## Langue de l'interface

Réglages → Général → **Langue** : *Automatique (langue du système)* par défaut, ou français, anglais, allemand, espagnol, italien, néerlandais, polonais, portugais (Brésil), turc, russe, arabe (affichage de droite à gauche), chinois simplifié, japonais. Les dix dernières sont traduites avec un modèle local puis contrôlées automatiquement (phrases, variables, vocabulaire) : une relecture par une personne dont c'est la langue reste conseillée, surtout pour l'arabe.
En automatique, la première langue du navigateur disponible est prise, sinon l'anglais. Le choix est enregistré
dans le navigateur et avec le compte (`/api/auth/prefs`), et s'applique tout de suite, sans recharger la page.
Les pages de connexion et d'invitation suivent la langue du navigateur (ou le dernier choix fait dans ce navigateur).
Le modèle répond dans la langue du message reçu ; si elle n'est pas claire, dans la langue de l'interface.

Pour les développeurs :
- `seydam/ui/i18n.js` est chargé en premier. Dans le code, `tr('Phrase française', { nom })` traduit (variables `{nom}`,
  pluriels avec `{n}` via `Intl.PluralRules`) ; `nt('…')` marque un libellé de tableau traduit plus tard avec `tr(x)` ;
  `I18N.date`, `I18N.number`, `I18N.size`, `I18N.ago` formatent selon la langue. Les textes fixes de `index.html` et
  `login.html` sont traduits d'après leur texte français (zones `data-i18n-skip` exclues). Un changement de langue
  émet l'évènement `seydam:lang`, sur lequel chaque module redessine ce qu'il affiche.
- Catalogues : `seydam/ui/locales/<langue>.json`, la phrase française sert de clé (`fr.json` est la liste de référence).
  `python tests/i18n_tool.py sync` ajoute les nouvelles phrases à `fr.json` ; `python tests/i18n_tool.py` donne la couverture.
  `tests/test_i18n.py` vérifie que chaque langue livrée a toutes les clés et les mêmes `{variables}`.
- Erreurs et statuts du serveur : `seydam/errors.py` reconnaît les messages connus et ajoute un `code` stable à la
  réponse (clé `error.<code>` des catalogues) ; un message sans code reste affiché en français.
- Ajouter une langue : copier `en.json` en `xx.json`, le traduire, ajouter `xx` à `LANGS` dans `i18n.js`.

## Tests

```powershell
$env:PYTHONPATH = "."; & "$env:USERPROFILE\.seydam-ai\venv\Scripts\python.exe" -m pytest tests
```

## Licence

Seydam est sous [licence Apache 2.0](LICENSE), Copyright 2026 Seydam Group. Les composants tiers et leurs licences sont
listés dans [licences-tiers.txt](seydam/ui/licences-tiers.txt), aussi accessible depuis Réglages → À propos. La licence ne
donne pas le droit d'utiliser le nom ni les logos Seydam pour un autre produit. Sauf mention contraire, une contribution
proposée à ce dépôt est placée sous la même licence.
