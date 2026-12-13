# Seydam AI face à ChatGPT et Claude

Objectif : savoir ce qui manque à Seydam AI pour que tu n'aies plus besoin d'ouvrir ChatGPT ou Claude.

**Méthode**
- **Seydam AI** : relevé dans son code (serveur, agent, kits, interface), pas dans la documentation.
- **ChatGPT et Claude** : leurs offres grand public (web, bureau, mobile) telles qu'elles existent fin 2026.

**Légende** : ✅ disponible · ⚠️ partiel · ❌ absent.

---

## 1. Tableau comparatif

### Conversation

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| Discussion en Markdown, code coloré, formules | ✅ | ✅ | ✅ |
| Réflexion visible (raisonnement) | ✅ | ✅ | ✅ (modèles qui réfléchissent) |
| Historique, recherche dans les conversations | ✅ | ✅ | ✅ |
| Régénérer une réponse | ✅ | ✅ | ✅ (dernière réponse seulement) |
| Modifier un message déjà envoyé et repartir de là (branches) | ✅ | ✅ | ❌ |
| Instructions personnalisées (style, profil) | ✅ | ✅ | ✅ (message système dans les réglages) |
| Mémoire durable entre conversations | ✅ | ✅ | ✅ (« retiens que… », modifiable) |
| Projets : dossier de conversations avec fichiers et consignes communs | ✅ | ✅ | ❌ (le Studio fait des projets logiciels, pas des projets de discussion) |
| Partage d'une conversation par lien | ✅ | ✅ | ❌ |
| Export d'une conversation (PDF, Markdown) | ⚠️ | ⚠️ | ❌ (export d'apprentissage DPO/SFT seulement) |
| Choix et changement de modèle | ✅ | ✅ | ✅ (choix automatique selon la tâche) |

### Fichiers et documents

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| PDF joint (texte) | ✅ | ✅ | ✅ (via pypdf) |
| PDF scanné ou image de facture (OCR) | ✅ | ✅ | ⚠️ (le modèle vision lit une image, mais pas un PDF scanné, qui reste vide) |
| Word (.docx) joint | ✅ | ✅ | ✅ (lecture du texte) |
| Excel (.xlsx) joint | ✅ | ✅ | ❌ (pièces jointes de données : CSV/TSV seulement) |
| PowerPoint (.pptx) joint | ✅ | ✅ | ❌ |
| Créer des fichiers Word, Excel, PowerPoint, PDF | ✅ | ✅ | ⚠️ (Excel/CSV/PNG via l'interpréteur Python ; pas de Word/PowerPoint/PDF mis en forme) |
| Analyse de données avec exécution de code | ✅ | ✅ | ✅ (bac à sable Python : pandas, matplotlib, openpyxl) |
| Graphiques dans la conversation | ✅ | ✅ | ✅ |
| Base de documents personnelle (RAG) | ⚠️ (projets, connecteurs) | ⚠️ (projets, connecteurs) | ✅ (dossiers, coffre Obsidian, recherche hybride) |

### Création

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| Canvas / artefacts : document ou page éditée à côté de la conversation | ✅ | ✅ | ⚠️ (Studio pour le code, rien pour un texte libre) |
| Aperçu en direct d'une page web ou d'un jeu | ✅ | ✅ | ✅ (Studio, avec remontée des erreurs) |
| Génération d'images | ✅ | ❌ | ❌ |
| Retouche d'images | ✅ | ❌ | ❌ |
| Compréhension d'images (vision) | ✅ | ✅ | ✅ (Qwen3-VL, Qwen4) |
| Vidéo, musique | ⚠️ | ❌ | ❌ |

### Recherche et web

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| Recherche web avec sources citées | ✅ | ✅ | ✅ (SearXNG, DuckDuckGo, Wikipédia) |
| Recherche approfondie (rapport sourcé) | ✅ | ✅ | ✅ (4 à 6 recherches, relance, rapport) |
| Agent qui navigue sur des sites et remplit des formulaires | ✅ | ✅ | ❌ |
| Lire une page dont on donne l'adresse | ✅ | ✅ | ⚠️ (pages lues pendant la recherche, pas d'outil dédié « ouvre cette URL ») |

### Voix

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| Dictée | ✅ | ✅ | ✅ (whisper.cpp local) |
| Conversation vocale mains libres | ✅ | ✅ | ✅ (mode conversation) |
| Voix naturelle expressive, interruption en temps réel | ✅ | ⚠️ | ⚠️ (voix du système, plus robotiques ; pas de voix neuronale locale) |

### Code et agents

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| Agent qui modifie un dossier de code | ✅ (Codex) | ✅ (Claude Code) | ✅ (Atelier, avec validation et annulation) |
| Terminal intégré | ⚠️ | ✅ (Claude Code) | ✅ (PowerShell, cmd, Git Bash, WSL) |
| Projet guidé de l'idée au logiciel fini | ❌ | ❌ | ✅ (Studio en 8 étapes, points de restauration Git) |
| Connecteurs (Gmail, Google Drive, Notion, GitHub, agenda…) / MCP | ✅ | ✅ | ❌ |
| Tâches planifiées (« chaque matin, résume… ») | ✅ | ⚠️ | ❌ |
| Pilotage de l'ordinateur (clics, applications) | ✅ | ✅ | ❌ |

### Plateformes et compte

| Fonctionnalité | ChatGPT | Claude | Seydam AI |
|---|---|---|---|
| Web | ✅ | ✅ | ✅ (navigateur local, http://127.0.0.1:8090) |
| Application de bureau | ✅ | ✅ | ⚠️ (serveur lancé en ligne de commande, ouvert dans le navigateur) |
| Application mobile | ✅ | ✅ | ❌ (pas d'accès depuis le téléphone, pas de PWA) |
| Synchronisation entre appareils | ✅ | ✅ | ❌ |
| API pour d'autres programmes | ✅ (payante) | ✅ (payante) | ✅ (compatible OpenAI, `/v1`, gratuite et locale) |
| Hors ligne | ❌ | ❌ | ✅ |

---

## 2. Ce qui manque, par priorité

Machine de référence : RTX 5070 Ti 12 Go, 31 Go de RAM.

### P1 — indispensable pour ne plus aller ailleurs

| # | Manque | Ce que c'est | Faisable en local ? | Effort |
|---|---|---|---|---|
| 1 | **Fichiers Office en pièce jointe** | Joindre un Excel (toutes les feuilles), un PowerPoint, un Word avec ses tableaux, et en parler. | Oui, facile : openpyxl, python-pptx, python-docx. | ½ jour |
| 2 | **OCR des PDF scannés et des photos de documents** | Factures, courriers scannés : aujourd'hui le texte extrait est vide. | Oui : envoyer les pages en image au modèle vision, ou utiliser un petit OCR local (Tesseract, PaddleOCR). | 1 jour |
| 3 | **Créer des documents Word, PowerPoint, PDF** | « Fais-moi un rapport Word », « une présentation de 10 diapositives ». | Oui : python-docx, python-pptx, export PDF, dans le bac à sable avec des modèles de mise en page. | 1–2 jours |
| 4 | **Modifier un message envoyé (branches)** | Corriger sa question et relancer depuis ce point, garder les deux versions. | Oui, c'est de l'interface et du stockage. | 1 jour |
| 5 | **Chargement de modèle invisible** | Ne jamais attendre 15 à 100 s quand le modèle change. | En partie : lecture directe du disque, un modèle principal toujours chargé, chargement anticipé. Deux gros modèles ne tiennent pas ensemble en mémoire. | en cours |
| 6 | **Projets de discussion** | Un espace avec ses fichiers, ses consignes et ses conversations (« Impôts 2026 », « Mémoire de master »). | Oui, en réutilisant l'index de documents existant. | 2 jours |

### P2 — important

| # | Manque | Ce que c'est | Faisable en local ? | Effort |
|---|---|---|---|---|
| 7 | **Canvas / document éditable** | Un texte long (lettre, CV, article) édité à côté de la conversation, modifiable par toi et par le modèle, section par section. | Oui (l'éditeur CodeMirror existe déjà). | 2 jours |
| 8 | **Génération d'images** | Créer et retoucher des images. | Oui, avec FLUX.1-schnell ou SDXL en quantifié (~8–12 Go de VRAM). Il faut décharger le modèle de texte ou passer par le CPU, ce qui est lent. | 2–3 jours |
| 9 | **Accès depuis le téléphone** | Utiliser Seydam depuis ton mobile, sur le Wi-Fi de la maison. | Oui : interface adaptée au mobile, PWA, accès réseau local avec mot de passe. Attention à la sécurité : l'accès local est aujourd'hui volontairement limité à 127.0.0.1. | 2 jours |
| 10 | **Connecteurs (MCP)** | Gmail, agenda, Google Drive, Notion, GitHub… | Oui techniquement (client MCP). Les services eux-mêmes sont en ligne : leurs données sortent de la machine vers ces services. | 3 jours |
| 11 | **Voix naturelle** | Lecture avec une voix neuronale fluide en français. | Oui : Piper ou Kokoro, légers, tournent sur le CPU. | 1 jour |
| 12 | **Ouvrir une URL donnée** | « Résume cette page : https://… » | Oui, facile (le lecteur de pages existe déjà). | ½ jour |
| 13 | **Application de bureau** | Une icône, une fenêtre, le lancement au démarrage, sans console. | Oui (fenêtre WebView ou icône dans la barre des tâches). | 1–2 jours |

### P3 — confort

| # | Manque | Ce que c'est | Faisable en local ? | Effort |
|---|---|---|---|---|
| 14 | Export d'une conversation (PDF, Markdown, Word) | Garder ou envoyer une discussion. | Oui. | ½ jour |
| 15 | Partage par lien | Envoyer une conversation à quelqu'un. | Seulement en exportant un fichier : il n'y a pas de serveur public, et c'est voulu. | ½ jour |
| 16 | Tâches planifiées | « Chaque lundi, fais le point sur… » | Oui, si le PC est allumé. | 1–2 jours |
| 17 | Agent navigateur | Remplir des formulaires, naviguer sur des sites. | Possible (Playwright), mais peu fiable avec des modèles locaux. | 1 semaine |
| 18 | Synchronisation entre appareils | Retrouver ses conversations partout. | Seulement entre tes propres appareils, par synchronisation de dossier. | 2 jours |

---

## 3. Là où Seydam AI fait mieux

- **100 % local et privé** : tes conversations, documents et factures ne quittent pas ta machine. Seule exception : la recherche web, quand tu l'actives.
- **Gratuit et sans quota** : pas d'abonnement, pas de limite de messages, une API compatible OpenAI offerte.
- **Fonctionne hors ligne.**
- **Studio** : de l'idée au logiciel fini, en étapes validées, avec maquettes, plan, aperçu en direct, vérification automatique et points de restauration Git. Ni ChatGPT ni Claude ne proposent ce parcours guidé.
- **Terminal intégré** avec les vrais shells de ta machine, PowerShell et Ubuntu (WSL) compris.
- **Base de documents personnelle** : ton coffre Obsidian et tes dossiers sont indexés localement, sans rien envoyer.
- **Machine optimisée** : réglages mesurés sur ton matériel et décodage spéculatif. Jusqu'à 240–330 tok/s quand le modèle modifie des fichiers, plus vite que le cloud sur ce type de tâche.
- **Apprentissage de tes corrections** (👍 / 👎 / ✏️), réutilisées et exportables pour l'entraînement.
- **Transparence** : tu vois et tu choisis le modèle, ses réglages et sa vitesse.

---

## 4. Limites honnêtes qu'on ne comblera pas en local

- **Intelligence brute** : les modèles qui tiennent dans 12 Go de VRAM et 31 Go de RAM n'activent qu'environ 3 milliards de paramètres par mot. Les modèles cloud de pointe sont beaucoup plus gros. Résultat : plus d'erreurs de raisonnement sur les tâches longues ou subtiles, et moins de culture générale précise. Les garde-fous (vérifications, tests, relances) réduisent les dégâts sans combler l'écart.
- **Contexte très long** : 32 000 jetons de contexte en pratique sur ta machine, là où le cloud lit des centaines de milliers à un million de jetons. Les très gros dossiers ou livres entiers passent par la recherche dans les documents, pas par une lecture complète.
- **Un seul gros modèle à la fois** : changer de modèle coûte un rechargement. Le cloud n'a pas cette contrainte.
- **Images, vidéo, voix de très haute qualité** : faisables en local, mais en dessous du cloud et en concurrence avec le modèle de texte pour la carte graphique.
- **Entraîner un modèle à hauteur du cloud** : impossible sur un PC. On peut affiner un petit modèle sur tes données (LoRA), pas atteindre le niveau d'un modèle de pointe.
- **Connecteurs vers des services en ligne** : dès qu'on branche Gmail ou Drive, ces données passent par ces services, par définition.

---

## Les 10 manques les plus importants, dans l'ordre

1. Fichiers Office en pièce jointe : Excel, PowerPoint, Word avec ses tableaux.
2. OCR des PDF scannés et des photos de documents.
3. Création de documents Word, PowerPoint et PDF mis en forme.
4. Chargement de modèle imperceptible : modèle principal toujours prêt, lecture directe du disque.
5. Modifier un message envoyé, avec des branches.
6. Projets de discussion : fichiers, consignes et conversations regroupés.
7. Canvas : document long édité à côté de la conversation.
8. Accès depuis le téléphone (PWA sur le réseau local, protégée par mot de passe).
9. Génération d'images en local (FLUX.1-schnell ou SDXL).
10. Voix naturelle locale (Piper ou Kokoro), puis connecteurs MCP.
