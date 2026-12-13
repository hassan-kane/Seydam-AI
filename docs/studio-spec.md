# Seydam Studio — spécification (v1.0)

> Statut : **validée** (décisions déléguées par l'utilisateur, prises le 11/12/2026 — voir §12).
> Exigences transverses : optimisé, très fonctionnel, efficace et efficient ; **au plus près de la machine** : dès l'installation, l'utilisateur sait ce que son ordinateur peut faire.

---

## 1. Vision

**Studio** est le troisième mode de Seydam, à côté de **Discussion** et **Atelier**.
C'est un logiciel qui **accompagne l'utilisateur de l'idée au logiciel fini** : il pose les bonnes questions, écrit les spécifications avec lui, dessine les maquettes, choisit (ou fait choisir) la technologie, découpe le travail, construit, teste et livre. Le tout **100 % en local**, avec les modèles installés sur la machine.

Principes :

1. **Rien ne se code avant que les spécifications soient validées.** Chaque étape a une porte de sortie explicite (« Valider »).
2. **L'utilisateur garde la main** : il voit, approuve, peut revenir en arrière à tout moment (points de restauration).
3. **Honnête sur les capacités locales** : Seydam dit quand un projet dépasse ce que les modèles locaux font bien, et propose de le découper ou de le simplifier.
4. **Tout type de logiciel** : web, jeux vidéo, mobile, bureau, outils en ligne de commande, scripts, API.
5. **Guidé mais pas bridé** : un niveau « Débutant » qui explique tout, un niveau « Confirmé » qui va droit au but.

Ce que Studio n'est **pas** (en v1) : un remplaçant de VS Code ou d'Unity, un outil de déploiement en ligne, un générateur d'images.

---

## 2. Le parcours guidé

Une barre d'étapes en haut du Studio ; chaque étape produit un livrable lisible, rangé dans le projet.

| # | Étape | Ce que fait Seydam | Livrable | Porte de sortie |
|---|---|---|---|---|
| 1 | **Idée** | Écoute la description libre, reformule, identifie le type de projet | Fiche projet (1 page) | L'utilisateur confirme la reformulation |
| 2 | **Cadrage** | Pose les questions qui manquent, une à la fois, avec choix proposés (public, plateformes, fonctions indispensables, hors-périmètre, contraintes) | Réponses enregistrées | Plus aucune question bloquante |
| 3 | **Spécifications** | Rédige le cahier des charges : fonctions avec critères d'acceptation, écrans, données, règles, priorités (indispensable / souhaitable / plus tard) | `SPEC.md` | **Validation explicite** (verrou) |
| 4 | **Maquettes** | Dessine les écrans (ou l'interface de jeu) à partir des specs ; prototype cliquable | `maquettes/` | Chaque écran validé |
| 5 | **Technique** | Propose la technologie (ou applique le choix de l'utilisateur), vérifie les outils installés, prévient des limites | `TECHNIQUE.md` | Choix validé, outils prêts |
| 6 | **Plan** | Découpe en petites tâches ordonnées, chacune testable, taillées pour un modèle local | `PLAN.md` | Plan validé |
| 7 | **Construction** | Réalise les tâches une à une : code, tests, aperçu ; s'arrête sur les points de décision | Code + points de restauration | Toutes les tâches « indispensables » terminées |
| 8 | **Vérification & livraison** | Rejoue les critères d'acceptation, corrige, écrit le README, prépare l'exécutable ou le paquet | Version livrable | L'utilisateur accepte |

Règles de navigation :

- On peut revenir à une étape antérieure ; modifier les specs marque les maquettes, le plan et les tâches concernées **« à revoir »** (rien n'est effacé).
- Une demande en cours de construction qui change le périmètre (« ajoute un mode multijoueur ») déclenche : *« C'est un changement de spécification. Je l'ajoute au cahier des charges ? »* → retour à l'étape 3 pour ce point seulement.
- Un projet existant (dossier déjà rempli) peut entrer au Studio : Seydam l'analyse et **rétro-écrit** une fiche projet et des specs à valider avant toute modification.

---

## 3. Types de projets et aperçu en direct

| Type | Exemples | Aperçu dans Studio (v1) | Plus tard |
|---|---|---|---|
| **Web** | site, application web, tableau de bord | Aperçu intégré, rechargé à chaque modification ; tailles ordinateur / tablette / téléphone | Serveurs de dev (Vite, Next…) |
| **Jeu 2D** | plateforme, puzzle, arcade | **Jeux web (Phaser / Canvas)** jouables directement dans l'aperçu ; **pygame** lancé dans une fenêtre | Godot (si installé) |
| **Jeu 3D** | — | Three.js dans l'aperçu (simple) | Godot / Unity : hors v1 |
| **Mobile** | appli de liste, réservation | **Application web installable (PWA)** affichée dans un cadre de téléphone | Expo / React Native, Flutter (SDK lourds) |
| **Bureau** | outil de gestion, utilitaire | Lancement de l'application dans sa propre fenêtre (Python Tk/Qt, .NET) + journal | Empaquetage .exe |
| **Ligne de commande / script** | convertisseur, automatisation | Panneau d'exécution avec arguments et sortie | — |
| **API / serveur** | API REST, bot | Lancement + testeur de requêtes intégré | — |
| **Données / IA** | analyse, notebook | Sortie, tableaux et graphiques (bac à sable existant) | — |

Principe : **l'aperçu le plus rapide possible pour chaque type**. Quand un aperçu en direct est impossible (appli native), Seydam lance le programme et capture sa sortie et ses erreurs.

Boucle de correction : les erreurs (console de l'aperçu, sortie du programme, tests qui échouent) remontent automatiquement avec un bouton **« Corriger »**.

---

## 4. Maquettes (design)

**Format retenu : A**

- **A. Écrans HTML/CSS** rangés dans `maquettes/`, avec une charte (couleurs, typographies, espacements) dans `maquettes/charte.json`.
  + fidèles, cliquables, réutilisables directement dans le code web ; exportables en PNG.
  − pour une appli native ou un jeu, ce sont des maquettes « de référence », pas du code réutilisé.
- B. Schémas filaires en SVG (boîtes grises, sans style).
  + très rapides, abstraits ; − moins parlants pour un débutant.

Fonctions :

- Génération des écrans à partir des specs (liste des écrans issue de `SPEC.md`).
- **Croquis ou capture → maquette** : l'utilisateur dépose une image, le modèle vision la convertit.
- **Retouche ciblée** : cliquer un élément de la maquette puis dire « plus grand, en teal » ; seul cet élément est modifié.
- **Prototype cliquable** : liens entre écrans, parcours utilisateur jouable.
- **Variantes** : « propose 3 styles » → l'utilisateur choisit.
- Pour un **jeu** : écrans de menu, interface en jeu (HUD), schéma de niveau ; les sprites restent des formes simples en v1.
- **Contrôle visuel** en construction : capture de l'aperçu comparée à la maquette validée par le modèle vision (« le bouton est trop à gauche »).

---

## 5. Choix de la technologie et du langage

Deux chemins, au choix de l'utilisateur à l'étape 5 :

1. **« Je choisis »** : liste des langages et cadres pris en charge, avec pour chacun un indicateur **« maîtrise par les modèles locaux »** (bonne / correcte / fragile) et les outils à installer.
2. **« Laisse Seydam choisir »** : recommandation justifiée et une alternative, selon :
   - le type de projet et les plateformes visées (specs) ;
   - les outils **déjà installés** sur la machine (détectés : Python, Node.js, .NET, Git… — Java, Godot, Flutter non détectés aujourd'hui) ;
   - la maîtrise par les modèles locaux ;
   - le niveau de l'utilisateur.

Maîtrise estimée des modèles locaux actuels (Qwen3 Coder, gpt-oss, Qwen4 à évaluer) :

| Bonne | Correcte | Fragile |
|---|---|---|
| Python, JavaScript/TypeScript, HTML/CSS, SQL, shell | C#, Java, Go, C, PHP, Lua | Rust, C++ moderne, Swift, Kotlin, GDScript, shaders |

Seydam **n'installe jamais un outil sans accord** : s'il manque, il explique quoi installer et pourquoi, et propose de lancer l'installation après confirmation.

Des **modèles de départ** (gabarits) réduisent le travail du modèle : site statique, appli web, jeu Phaser, jeu pygame, API Python, appli de bureau Python, CLI, PWA.

---

## 6. L'éditeur de code (IDE)

**Option retenue : A**

| Option | Ce que c'est | Effort | Avantages | Inconvénients |
|---|---|---|---|---|
| **A. Éditeur léger intégré** | CodeMirror 6 embarqué (~1 Mo), arborescence, onglets, recherche, différences, panneau de sortie | Moyen | Hors ligne, rapide, coloration de ~15 langages, cohérent avec l'interface | Pas d'autocomplétion intelligente en v1 |
| B. Monaco (le cœur de VS Code) | Éditeur de VS Code dans Seydam | Moyen + | Plus riche, aspect VS Code | ~5 Mo, intégration plus lourde, look étranger |
| C. Pas d'éditeur intégré | Seydam code et montre l'aperçu ; bouton « Ouvrir dans mon éditeur » | Faible | Le plus rapide à livrer | L'utilisateur jongle entre deux logiciels |
| D. VS Code complet (code-server) | VS Code entier embarqué | Élevé | Toutes les extensions | ~200 Mo, complexe, fragile |

Recommandation : **A**, avec un bouton **« Ouvrir dans mon éditeur »** pour ceux qui ont VS Code ou autre. L'éditeur sert surtout à **voir et ajuster** ce que Seydam écrit ; le travail principal passe par la conversation et le parcours guidé.

Disposition de l'écran Studio :

```
┌────────────┬──────────────────────────┬──────────────────────────┐
│ Étapes     │  Éditeur / Specs /       │  Aperçu en direct        │
│ Fichiers   │  Maquettes (onglets)     │  (ou sortie / jeu)       │
│            ├──────────────────────────┴──────────────────────────┤
│            │  Conversation avec Seydam + barre de saisie         │
└────────────┴─────────────────────────────────────────────────────┘
```

Les panneaux se replient ; sur petit écran, un seul panneau à la fois avec des onglets.

---

## 7. Travailler avec des modèles locaux

Contraintes mesurées sur cette machine (RTX 12 Go, 32 Go RAM, sous WSL) :

| Modèle | Rôle dans Studio | Vitesse | Contexte |
|---|---|---|---|
| gpt-oss 20B | Cadrage, specs, plan (raisonnement) | 87 tok/s | 32k |
| Qwen3 Coder 30B-A3B | Construction, corrections | 45 tok/s | 32–64k |
| Qwen3-VL 30B-A3B | Croquis → maquette, contrôle visuel | 43 tok/s | 32–64k |
| Qwen4 35B-A3B | **À évaluer** : vision + code dans un seul modèle | ? | ? |

Conséquences de conception :

1. **Petites tâches** : chaque tâche du plan touche peu de fichiers et tient dans le contexte ; ordre de grandeur 50 à 300 lignes produites.
2. **Mémoire du projet sur disque, pas dans la conversation** : `SPEC.md`, `PLAN.md`, `DECISIONS.md` et un résumé de l'architecture sont relus à chaque tâche ; l'historique de discussion est condensé.
3. **Modifications ciblées plutôt que réécritures** (outil `edit_file` existant).
4. **Changements de modèle regroupés** : toutes les tâches de design d'abord, puis toutes les tâches de code, pour éviter des rechargements de 30 à 90 s. (Qwen4 pourrait supprimer ce problème.)
5. **Vérification systématique** : chaque tâche se termine par un test ou une exécution ; en cas d'échec, 2 tentatives de correction, puis Seydam demande l'avis de l'utilisateur.
6. **Jauge de faisabilité** à l'étape 3 : estimation de la taille du projet (nombre de fonctions, d'écrans, de fichiers) et avertissement si elle dépasse ce que les modèles locaux gèrent bien, avec proposition de version réduite (MVP).

Temps indicatifs : une page web complète ≈ 1 à 2 min ; un petit jeu 2D jouable ≈ 15 à 40 min de construction en plusieurs tâches ; une retouche ciblée ≈ quelques secondes.

---

## 8. Sécurité et maîtrise

Repris de l'Atelier, sans exception :

- Seydam ne travaille **que dans le dossier du projet**.
- Écritures et commandes soumises à accord selon le niveau choisi ; les **commandes qui téléchargent** (npm install, pip install…) demandent **toujours** l'accord, avec la liste des paquets.
- Sauvegarde avant chaque modification ; corbeille interne ; annulation.
- **Points de restauration** : si Git est présent (c'est le cas ici), chaque tâche validée crée un point (commit) ; l'utilisateur peut revenir à n'importe lequel depuis l'interface. **Retenu : automatique.**
- Les aperçus web tournent dans un cadre isolé (sans accès au reste de Seydam).

---

## 9. Organisation d'un projet sur disque

```
mon-projet/
├── .seydam/
│   ├── projet.json        type, technologie, étape en cours, niveau, état des tâches
│   ├── journal.md         historique condensé des échanges et décisions
│   └── captures/          captures d'aperçu (contrôle visuel)
├── SPEC.md                cahier des charges validé
├── TECHNIQUE.md           choix techniques et justification
├── PLAN.md                tâches, statut, critères de réussite
├── DECISIONS.md           décisions prises en cours de route
├── maquettes/             écrans + charte.json
├── src/ …                 le code
└── README.md              généré à la livraison
```

Tout est en texte lisible : l'utilisateur peut quitter Seydam et garder un projet compréhensible.

---

## 10. Découpage en versions

| Version | Contenu | Valeur pour l'utilisateur |
|---|---|---|
| **1 — Fondations** | Mode Studio, création de projet, étapes 1 à 3 (idée, cadrage, specs) et 5 à 7 (technique, plan, construction), éditeur, aperçu web, exécution Python/Node, points de restauration | Un projet web ou script mené de l'idée au résultat |
| **2 — Maquettes** | Étape 4 complète : écrans, charte, croquis → maquette, prototype cliquable, contrôle visuel | Le design avant le code |
| **3 — Jeux et mobile** | Gabarits Phaser et pygame, aperçu de jeu, PWA en cadre téléphone, .NET | Jeux 2D et applis mobiles web |
| **4 — Livraison** | Étape 8 : vérification des critères, README, exécutable / paquet | Un logiciel distribuable |
| Plus tard | Mobile natif (Expo, Flutter), Godot, génération d'images, autocomplétion | Selon besoins |

Chaque version est testée (tests automatiques + essais réels avec les modèles locaux) avant la suivante.

---

## 11. Au plus près de la machine

Objectif : **l'utilisateur n'est jamais perdu face aux capacités de son ordinateur**, dès la fin de l'installation.

### 11.1 Profil de capacités (calculé à l'installation, recalculable)

L'installation détecte déjà le matériel (GPU, mémoire vidéo, RAM, processeur, disque) et **mesure** la vitesse réelle des modèles. Elle en tire un **profil** exprimé en langage courant :

| Palier | Repère matériel (indicatif) | Ce que Studio propose |
|---|---|---|
| **Essentiel** | pas de GPU utile, 8–16 Go RAM | Discussion, scripts et petites pages web ; Studio en mode « projets courts » |
| **Confort** | GPU 6–8 Go ou 16–32 Go RAM | Sites et applis web, outils, jeux 2D simples |
| **Avancé** | GPU 10–16 Go + 32 Go RAM | Tout Studio : maquettes, jeux 2D, applis complètes en plusieurs tâches |
| **Expert** | GPU 24 Go et plus | Projets plus longs, contextes plus grands, modèles plus gros |

Le palier n'est pas déduit des seules caractéristiques : il repose sur les **vitesses mesurées** (tok/s) et la **taille de contexte** réellement tenue.

### 11.2 Ce que voit l'utilisateur

- **Fin d'installation** : un écran « Ta machine » — palier, modèles choisis pour chaque rôle (discussion, raisonnement, code, vision), et une liste « Ce que tu peux faire » avec des durées concrètes (« une page web : ~1 min », « un petit jeu 2D : ~30 min », « analyse d'image : oui »). Les fonctions trop lentes sont signalées, jamais cachées sans explication.
- **Accueil du Studio** : le même résumé, en une ligne, et des gabarits de projet marqués selon la machine (« recommandé », « possible mais long », « déconseillé ici »).
- **Jauge de faisabilité** (étape 3) : estimation en **temps machine** (« ~45 min de construction sur ta machine ») à partir des vitesses mesurées, et proposition d'une version réduite si nécessaire.
- **Réglages → Ta machine** : profil, mesures, bouton « Mesurer à nouveau » (après ajout de mémoire ou nouveau GPU).

### 11.3 Efficacité

- **Rôles attribués automatiquement** aux modèles installés selon le profil ; une machine modeste utilise un seul modèle polyvalent plutôt que des changements coûteux.
- **Réutilisation du cache de prompt** du moteur : le préfixe stable (consignes + `SPEC.md` + `PLAN.md`) est placé en tête et ne change pas d'une tâche à l'autre, ce qui évite de le relire à chaque requête.
- **Regroupement des tâches par modèle** pour limiter les rechargements.
- **Contexte budgété** : chaque tâche reçoit seulement les fichiers utiles (recherche dans le projet), jamais tout le dépôt.
- **Outils de développement** : Seydam vérifie uniquement s'ils sont disponibles en ligne de commande (Python, Node.js, .NET, Git, Java, Godot, Flutter) ; **aucune exploration du disque**.

---

## 12. Décisions

| # | Question | Décision |
|---|---|---|
| 1 | Nom du mode | **Studio** (alternatives : Labo, Fabrique, Établi) |
| 2 | Éditeur | **A** — CodeMirror intégré + « Ouvrir dans mon éditeur » |
| 3 | Format des maquettes | **A** — écrans HTML/CSS + charte |
| 4 | Mobile en v1 | **PWA dans un cadre téléphone** ; natif plus tard |
| 5 | Jeux en v1 | **Phaser (web) + pygame** ; 3D et moteurs plus tard |
| 6 | Points de restauration Git automatiques | **Oui** |
| 7 | Niveaux Débutant / Confirmé | **Oui**, choisi à la création du projet, modifiable |
| 8 | Ordre des versions | **1 → 2 → 3 → 4** comme ci-dessus |
| 9 | Projets existants dans Studio | **Oui**, avec rétro-écriture des specs avant toute modification |

Toutes les recommandations sont retenues.
