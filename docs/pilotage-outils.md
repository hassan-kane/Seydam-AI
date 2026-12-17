# Piloter des outils depuis Seydam AI

Seydam AI peut agir dans d'autres logiciels de plusieurs façons. Cette page décrit chaque voie : ce qui marche aujourd'hui, ce qui reste à faire, et le niveau de risque.

Une règle vaut pour toutes les voies : **le modèle propose, l'utilisateur dispose**. Chaque action passe par l'accord de l'utilisateur, selon le niveau qu'il a choisi.

## 1. MCP (Model Context Protocol) : fait

Le standard ouvert pour brancher des outils sur un assistant. Des centaines de serveurs MCP existent : fichiers, Git et GitHub, bases de données, navigateurs, Slack, Notion, Google Drive, Figma, Blender, etc.

**Ce que Seydam fait :**
- **Transports** :
  - **stdio** : un programme local lancé par Seydam (`npx …`, `uvx …`, un exécutable) ;
  - **HTTP streamable** : serveur distant, réponses JSON ou en flux ;
  - **ancien HTTP + SSE**.
- **Configuration** : Réglages → **Outils connectés**. On peut :
  - ajouter un serveur à la main (commande ou adresse) ;
  - coller une configuration `mcpServers` existante (format standard utilisé par la plupart des applications d'IA et des éditeurs de code).

  Le fichier est `~/.seydam-ai/mcp.json`.
- **Outils** : chaque outil est proposé au modèle sous le nom `mcp__<source>__<outil>`. Quand il y en a beaucoup, seuls les plus pertinents pour le message sont envoyés (12 par défaut), pour ne pas saturer le contexte de 32 000 jetons des modèles locaux. Un outil se désactive individuellement.
- **Accord**, réglable par source :
  - **Toujours demander** : par défaut pour les serveurs MCP ;
  - **Lecture seule sans demander** : un outil passe sans accord si le serveur le déclare en lecture seule (`readOnlyHint`). Sans cette déclaration, Seydam se fie à son nom (`get_…`, `list_…`, `search_…`) ;
  - **Tout autoriser**.

  Lors de l'accord, la carte affiche les arguments exacts de l'appel, et signale les outils qui peuvent supprimer ou modifier (`destructiveHint`).
- **Secrets** : les jetons (variables d'environnement, en-têtes `Authorization`) sont rangés à part, dans `mcp-secrets.json`.
  - Ils ne sont jamais renvoyés à l'interface : l'interface les affiche « •••• ».
  - Ils sont retirés des journaux et des résultats d'outils.
- **Journaux** : `~/.seydam-ai/logs/mcp/`.
  - Ils notent l'outil appelé, les noms des arguments, le résultat (succès ou erreur) et la durée.
  - Ils ne notent pas les valeurs des arguments.
  - La sortie d'erreur des serveurs y est copiée, secrets masqués.
- **Robustesse** :
  - un serveur arrêté est relancé au prochain appel ;
  - un serveur en panne n'empêche pas de discuter : l'erreur s'affiche dans les Réglages.

**Ce qui reste à faire :**
- ressources et prompts MCP dans l'interface (le client sait les lister) ;
- connexion OAuth aux serveurs distants qui l'exigent (aujourd'hui : jeton dans un en-tête) ;
- « échantillonnage » (un serveur qui demande au modèle de générer) ;
- outils MCP dans le Studio (volontairement exclus pour l'instant : le Studio garde des outils ciblés).

**Risque : moyen à élevé.** Un serveur MCP local s'exécute avec les droits de l'utilisateur. N'ajouter que des serveurs de confiance. Le niveau « Toujours demander » est le bon point de départ.

## 2. API HTTP décrites par OpenAPI : fait

Beaucoup de services et d'outils internes publient une spécification OpenAPI (Swagger).

**Ce que Seydam fait :**
- **Import** : on colle la spécification (JSON ou YAML) et Seydam crée un outil par opération : `api__<source>__<operationId>`. Il gère :
  - les paramètres de chemin, de requête et d'en-tête ;
  - le corps JSON, en résolvant les `$ref`, avec une profondeur bornée.
- **Authentification** : les en-têtes secrets (par exemple `Authorization: Bearer …`) sont ajoutés par Seydam. Le modèle ne les voit jamais et ne peut pas les remplacer.
- **Accord** : par défaut, les lectures (GET) passent sans demander, et tout le reste attend l'accord.

**Ce qui reste à faire :**
- OAuth 2 ;
- formulaires multipart (envoi de fichiers) ;
- pagination automatique.

**Risque : moyen.** Il dépend de ce que l'API permet, et du jeton fourni. Donner de préférence un jeton aux droits limités.

## 3. Ligne de commande : fait

Le **terminal intégré** (Atelier et Studio) et l'outil `run_command` du mode Atelier pilotent tout logiciel scriptable :

| Domaine | Exemples |
|---|---|
| Développement | git, gh, docker, kubectl, npm, pip |
| Cloud | az, aws, gcloud |
| Médias | ffmpeg, ImageMagick |
| Documents | pandoc, LibreOffice en mode sans fenêtre |

**Risque : élevé.** Une commande peut tout faire. Elle passe donc par l'accord, sauf si l'utilisateur choisit « tout autoriser » pour le dossier.

## 4. Automatisation de navigateur (Playwright) : à faire

Remplir des formulaires, extraire des données de sites sans API, tester une application web.

**Deux façons de l'ajouter :**
- le serveur MCP officiel « Playwright » : il suffit de l'ajouter comme serveur MCP, rien à coder ;
- ou un outil natif.

**Risque : élevé.** Le modèle agit avec les sessions ouvertes. Il faut :
- un profil de navigateur dédié ;
- l'accord pour chaque envoi de formulaire ;
- aucun mot de passe tapé par le modèle.

## 5. Automatisation de l'interface Windows (UI Automation) : à faire

Piloter des logiciels de bureau sans API : clics et saisie, via l'arbre d'accessibilité de Windows (pywinauto, ou des serveurs MCP « Windows »). Plus fiable que des clics sur une capture d'écran, car on vise des éléments nommés.

**Risque : très élevé.** Le contrôle porte sur toute la session. Il faudrait :
- une liste d'applications autorisées ;
- un aperçu de chaque action ;
- un arrêt d'urgence.

## 6. Webhooks : à faire

- **Sortants** : Seydam appelle une adresse à la fin d'une tâche (Slack, Teams, n8n, Zapier, Home Assistant). C'est faisable dès maintenant avec l'import OpenAPI, ou un petit serveur MCP.
- **Entrants** : un événement externe déclenche Seydam (un e-mail reçu, un ticket créé). Il faut alors une adresse authentifiée et une file de tâches.

**Risque : moyen.** Pour les webhooks entrants, il faut une signature des requêtes, et l'écoute doit rester locale.

## 7. Scripts (PowerShell, AppleScript, Bash) : partiellement fait

- **Déjà possible** : via `run_command`.
- **À faire** : une bibliothèque de scripts préparés et relus par l'utilisateur (par exemple « Ranger le dossier Téléchargements », « Exporter les mails »), que le modèle peut lancer par leur nom avec des paramètres. C'est plus sûr que des commandes libres.

**Risque : moyen.** Le script est connu à l'avance, et seuls ses paramètres changent.

## 8. Extensions de l'application : à faire

Une extension apporterait d'un bloc des outils, des réglages et un onglet d'interface. MCP couvre déjà l'essentiel de ce besoin : l'idée est plutôt de proposer un **catalogue** de serveurs MCP connus et vérifiés, installables en un clic.

## Récapitulatif

| Voie | État | Risque | Accord |
|---|---|---|---|
| MCP (stdio, HTTP, SSE) | ✅ fait | moyen à élevé | réglable par source |
| API OpenAPI | ✅ fait | moyen | GET libre, le reste sur accord |
| Ligne de commande | ✅ fait | élevé | sur accord (ou « tout autoriser » par dossier) |
| Navigateur (Playwright) | ⏳ via un serveur MCP | élevé | par envoi |
| Interface Windows | ⏳ à faire | très élevé | par action |
| Webhooks | ⏳ sortants via OpenAPI | moyen | — |
| Scripts préparés | ⚠️ partiel | moyen | par lancement |
