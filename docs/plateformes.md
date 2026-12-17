# Seydam AI sur Windows, macOS et Linux

Seydam AI tourne nativement sur les trois systèmes. Tout ce qui dépend du système passe par `seydam/platforms.py` :
choix du moteur, nom des archives officielles, détection d'un programme refusé par Windows, dossier des données.

## Moteur llama.cpp

Le moteur vient des **publications officielles de ggml-org/llama.cpp** (GitHub Releases). Seydam choisit l'archive
selon le système, l'architecture et la carte graphique, puis compare sa **somme SHA-256** à celle que GitHub publie
(champ `digest` de chaque fichier). Une archive corrompue est supprimée et retéléchargée au prochain essai.

| Système | Carte graphique | Moteurs essayés, dans l'ordre | Archive |
|---|---|---|---|
| Windows x64 / arm64 | NVIDIA | CUDA → Vulkan → CPU | `llama-bXXXX-bin-win-cuda-<ver>-<arch>.zip` + `cudart-llama-bin-win-cuda-<ver>-<arch>.zip` |
| Windows | AMD, Intel Arc | Vulkan → CPU | `llama-bXXXX-bin-win-vulkan-<arch>.zip` |
| Windows | aucune / intégrée | CPU | `llama-bXXXX-bin-win-cpu-<arch>.zip` |
| macOS Apple Silicon | GPU intégré (mémoire unifiée) | Metal | `llama-bXXXX-bin-macos-arm64.tar.gz` |
| macOS Intel | — | CPU : `llama-server` installé par `brew install llama.cpp` (plus d'archive officielle) | — |
| Linux x64 / arm64 | NVIDIA | CUDA → Vulkan → CPU | `llama-bXXXX-bin-ubuntu-cuda-<ver>-<arch>.tar.gz` + `cudart-…` |
| Linux x64 | AMD avec ROCm installé | ROCm → Vulkan → CPU | `llama-bXXXX-bin-ubuntu-rocm-<ver>-x64.tar.gz` |
| Linux | AMD sans ROCm, Intel | Vulkan → CPU | `llama-bXXXX-bin-ubuntu-vulkan-<arch>.tar.gz` |
| Linux | aucune | CPU | `llama-bXXXX-bin-ubuntu-<arch>.tar.gz` |

- **Version CUDA** : la plus haute publiée que le pilote accepte (même version majeure ou plus ancienne). Les cartes
  Blackwell (capacité de calcul 12.x) exigent CUDA 12.8 ou plus récent.
- **ROCm** n'est proposé que si le runtime ROCm est déjà installé (`rocminfo` ou `/opt/rocm`). Sinon Vulkan, qui
  marche avec les pilotes Mesa de toutes les distributions.
- **Dernier recours** : si aucune archive ne convient, Seydam utilise un `llama-server` déjà présent dans le PATH
  (brew, paquet de la distribution). Il ne le met pas à jour lui-même.
- `seydam setup --engine-dir <dossier>` utilise un moteur compilé à la main.

## Windows : moteur natif par défaut, WSL en secours

1. Seydam installe le moteur Windows natif et le lance avec `--version`.
2. Si Windows **refuse de le lancer** — Smart App Control, App Control for Business, AppLocker ou antivirus (codes
   `ERROR_SYSTEM_INTEGRITY_*`, `STATUS_SYSTEM_INTEGRITY_POLICY_VIOLATION`, `STATUS_INVALID_IMAGE_HASH`…) —, Seydam
   n'essaie pas les autres builds natifs, refusés de la même façon. Il bascule sur le **moteur Linux officiel dans WSL**
   s'il est installé (CUDA si la carte NVIDIA est visible dans WSL, sinon CPU), et l'explique dans le terminal et dans
   **Réglages → Système**.
3. Sans WSL, le message indique comment l'installer (`wsl --install`).

Seydam **ne modifie jamais** Smart App Control ni aucun réglage de sécurité, et ne conseille pas de les désactiver.
La vraie solution est la signature du logiciel (voir plus bas).

Une fois par semaine au plus, Seydam réessaie le moteur natif déjà installé (sans téléchargement). S'il est de nouveau
autorisé, il reprend sa place et le moteur WSL reste sur le disque pour un retour arrière.

| Commande | Effet |
|---|---|
| `seydam engine` | Moteur utilisé, où il tourne et pourquoi |
| `seydam engine auto` | Mode par défaut : natif, WSL en secours |
| `seydam engine native` | Natif seulement (erreur claire s'il est refusé) |
| `seydam engine wsl` | WSL imposé (choix de l'utilisateur) |

Le même choix existe dans **Réglages → Système** (`POST /api/engine/mode`).

### Modèles

- Avec le moteur natif, les modèles sont lus là où ils sont : **aucune copie dans WSL**.
- Avec le moteur WSL, ils sont copiés une fois dans `~/seydam-models` côté Linux, car la lecture par `/mnt/c` est
  beaucoup plus lente.

### Migration des modèles rangés dans WSL

Un utilisateur existant peut avoir des modèles enregistrés sur le disque Linux (`\\wsl.localhost\<distribution>\…`).
Quand le moteur est natif, Seydam les signale et **propose** trois choix (Réglages → Système, ou `seydam migrate`) :

- `copy` : copie vers `<données>/models/wsl/` ; l'original reste dans WSL ;
- `move` : copie, vérification de la taille, puis retrait de l'original ;
- `keep` : les laisser en place. Le moteur natif sait les lire par le chemin réseau quand WSL est démarré. Le choix
  est retenu et la question n'est plus posée.

Rien n'est supprimé automatiquement. La copie vérifie d'abord l'espace libre (2 Go gardés en réserve). Elle passe par
un fichier `.part` renommé seulement quand la taille correspond. Les anciennes copies de `~/seydam-models` (doublons de
fichiers Windows) restent jusqu'à ce que l'utilisateur les retire.

## Signature du logiciel

Les builds officiels de llama.cpp et de whisper.cpp ne sont pas signés : c'est ce que Smart App Control refuse.
Pour distribuer Seydam sans repli WSL, il faut signer les exécutables livrés : les moteurs, recompilés ou repris
tels quels et signés par l'éditeur de Seydam, et un éventuel lanceur `.exe`.

| Option | Ce que c'est | Points à savoir |
|---|---|---|
| **Azure Trusted Signing** (Artifact Signing) | Service de signature de Microsoft : certificats de courte durée gérés par Azure, signature depuis la CI (`signtool` + extension, ou action GitHub officielle) | Abonnement mensuel modeste. Validation d'identité de l'organisation (ou de la personne, selon les pays). Reconnu par Smart App Control et SmartScreen. La clé ne quitte jamais Azure |
| **Certificat OV** (Organization Validation) | Certificat de signature de code acheté chez une autorité (DigiCert, Sectigo, GlobalSign…) | Clé obligatoirement sur un module matériel (jeton USB ou HSM cloud) depuis 2023. La réputation SmartScreen se construit avec le temps |
| **Certificat EV** (Extended Validation) | Comme OV, avec une validation renforcée de l'entreprise | Plus cher. Il ne donne plus de réputation SmartScreen immédiate, mais reste exigé pour les pilotes |

Dans tous les cas, il faut ajouter un horodatage (`/tr http://timestamp.… /td sha256`) pour que la signature reste
valide après l'expiration du certificat. Il faut aussi signer chaque `.exe` et `.dll` chargé (ggml-cuda.dll, etc.) :
Smart App Control vérifie aussi les DLL.

## macOS et Linux

- **Installation** : `./install.sh` vérifie Python 3.11+ (et indique la commande du système s'il manque), crée
  l'environnement virtuel et installe les dépendances. Il installe aussi la commande `seydam` dans `~/.local/bin`
  (`SEYDAM_BIN_DIR` pour un autre dossier) et l'ajoute au PATH du shell (zsh, bash, fish ou `~/.profile`) si besoin.
  Enfin, il lance `seydam setup` (`--no-setup` pour s'arrêter avant). Sur Debian/Ubuntu sans `python3-venv`, pip est
  installé avec l'amorce officielle de PyPA (`bootstrap.pypa.io`).
- **Dossier des données** : `SEYDAM_HOME` s'il est défini. Sinon `~/.seydam-ai` s'il existe déjà : les installations
  existantes ne sont jamais déplacées. Sinon :
  - macOS : `~/Library/Application Support/seydam-ai` ;
  - Linux : `$XDG_DATA_HOME/seydam-ai` (`~/.local/share/seydam-ai`) ;
  - Windows : `~/.seydam-ai`, un chemin court, car certaines DLL refusent les chemins de plus de 260 caractères.
- **Terminal intégré** : le shell de l'utilisateur (`$SHELL`) et ceux de `/etc/shells`, dans un vrai pseudo-terminal.
  Sous Windows : PowerShell 7, Windows PowerShell, cmd, Git Bash et les distributions WSL.
- **Commandes du Studio et de l'Atelier** : `bash -lc` (PATH de l'utilisateur), ou `/bin/sh` sur les systèmes sans bash.
- **« Ouvrir dans… »** : éditeurs trouvés dans le PATH, puis aux emplacements standard (`/Applications` sous macOS,
  scripts JetBrains Toolbox, snap sous Linux).
- **Arrêt des moteurs** : sous Linux, un moteur lancé par Seydam s'arrête avec lui (`PR_SET_PDEATHSIG`). Ce signal
  suit le fil qui lance le processus : les moteurs sont donc lancés depuis un fil permanent, sinon ils s'arrêteraient
  à la fin du fil de chargement. Sous Windows, un « job object » joue le même rôle. Sous macOS, l'arrêt normal de
  Seydam ferme les moteurs. Hors Windows, les moteurs tournent avec une priorité basse (`nice 10`).

## Voix

- **Dictée (whisper.cpp)** : binaire officiel quand il existe, avec sa somme SHA-256 vérifiée :
  `whisper-bin-x64.zip` et `whisper-bin-win-cpu-arm64.zip` (Windows), `whisper-bin-ubuntu-<arch>.tar.gz` (Linux).
  macOS : `whisper-server` installé par `brew install whisper-cpp`, sinon compilé depuis les sources officielles de la
  dernière publication si `cmake` et un compilateur C++ sont présents (Metal activé par le projet) :

  ```sh
  cmake -S whisper.cpp -B build -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF
  cmake --build build --config Release -j --target whisper-server
  ```

  Si Windows refuse `whisper-server.exe`, l'installation le dit, et la dictée passe par la reconnaissance vocale du
  navigateur.
- **Voix neuronales (Piper)** : onnxruntime installé par pip, sur les trois systèmes. Aucun exécutable téléchargé,
  donc rien que Smart App Control puisse bloquer.

## Tests

`tests/test_platforms.py` simule chaque plateforme (`sys.platform`, architecture, GPU) : choix du backend, nom des
archives, sommes de contrôle, refus de Windows et repli WSL, retour au natif, migration, dossier des données.
Le workflow `.github/workflows/tests.yml` lance toute la suite sur `windows-latest`, `macos-latest` et
`ubuntu-latest`, sans GPU ni réseau.
