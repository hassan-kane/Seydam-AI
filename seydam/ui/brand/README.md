# Charte de marque Seydam

## Architecture : un groupe, des filiales

**Seydam** est la marque mère (le groupe). **Seydam AI** est sa filiale d'intelligence artificielle. Le système est prévu pour d'autres filiales, par exemple Seydam Cloud ou Seydam Labs.

| Marque | Symbole | Couleur | Nœud allumé | Mot-symbole |
|---|---|---|---|---|
| **Seydam** (groupe) | la Trame | graphite `#44403c` → `#1c1917` | aucun (tous les nœuds sont égaux) | `SEYDAM`, capitales espacées |
| **Seydam AI** | la Trame | sarcelle `#14b8a6` → `#0f766e` → `#115e59` | **centre** : la pensée au cœur de la machine | `Seydam` + `AI` en sarcelle |
| Seydam Cloud (exemple) | la Trame | bleu `#3b82f6` → `#1e3a8a` | **haut** : au-dessus, le nuage | `Seydam` + `Cloud` en bleu |
| Seydam Labs (exemple) | la Trame | ambre `#f59e0b` → `#92400e` | **bas** : les fondations, la recherche | `Seydam` + `Labs` en ambre |

La règle tient en une phrase : **toutes les marques partagent la Trame ; chaque filiale a sa couleur et allume son propre nœud.** On reconnaît ainsi le groupe au premier coup d'œil, et la filiale au second. Les filiales futures choisissent un nœud libre et une couleur absente du tableau.

Le schéma `systeme-marques.svg` montre le système. Il est aussi affiché dans Seydam AI, sous Réglages → À propos.

## Le symbole : la Trame

Une **grille de 3 × 3 nœuds** traversée par une **voie en S** qui passe par chacun d'eux.

- **L'IT** : la grille, le pas régulier, les nœuds en forme de pastilles de circuit. C'est la précision d'une architecture, d'un réseau ou d'une puce.
- **L'intelligence humaine** : la voie se plie en courbes souples, comme un influx nerveux qui relie les neurones. Elle ne saute aucun nœud : c'est un raisonnement continu, pas une suite de cases.
- **Seydam** : la voie dessine un **S**, l'initiale du groupe.
- **Seydam AI** : le nœud central est allumé et cerclé. C'est la pensée au cœur de la machine, et c'est là que tourne l'IA, sur l'ordinateur de l'utilisateur.

### Pistes étudiées (dossier `pistes/v2/`)

| Piste | Idée | Verdict |
|---|---|---|
| 1 · Synapse | un hexagone, avec un demi-neurone organique d'un côté et un demi-circuit de l'autre | Écartée : bien vue sur le papier, mais illisible sous 32 px, où elle ressemble à un griffonnage |
| 2 · Iris-puce | une puce électronique qui contient un iris | Écartée : c'est l'icône générique d'un processeur, et le lien avec Seydam est faible |
| **3 · Trame** | une grille de nœuds parcourue par une voie neuronale en S | **Retenue** : un S nettement lisible à 16 px, l'humain et l'IT réunis dans une seule forme, et un système de filiales naturel (un nœud par filiale) |

Le dossier `pistes/` (sans `v2`) garde la première identité, le « S-circuit », pour l'historique. Elle est remplacée.

## Fichiers

| Fichier | Usage |
|---|---|
| `symbole.svg` / `symbole-sombre.svg` | Symbole Seydam AI pour fond clair / fond sombre |
| `symbole-trait.svg` | Symbole Seydam AI monochrome (`currentColor`), sur une surface de la marque |
| `groupe-symbole.svg` / `groupe-symbole-sombre.svg` | Symbole du groupe pour fond clair / fond sombre |
| `logo-horizontal-clair.svg` / `logo-horizontal-sombre.svg` | Verrouillage horizontal Seydam AI |
| `filiale-endossee-clair.svg` / `filiale-endossee-sombre.svg` | Verrouillage endossé : Seydam AI, avec « une société du groupe Seydam » |
| `groupe-horizontal-clair.svg` / `groupe-horizontal-sombre.svg` | Verrouillage horizontal du groupe |
| `systeme-marques.svg` | Schéma du groupe et des filiales |
| `favicon.svg` | Favicon Seydam AI, qui suit le thème clair ou sombre du système |
| `favicon-32.png`, `apple-touch-icon-180.png`, `icone-512.png`, `icone-512-sombre.png` | Bitmaps Seydam AI |
| `groupe-512.png`, `groupe-512-sombre.png` | Bitmaps du groupe |
| `seydam.ico` | Icône Windows de Seydam AI (16 à 256 px), servie aussi sur `/favicon.ico` |

## Verrouillages

1. **Horizontal**, l'usage courant : le symbole, puis le nom, centrés sur la même ligne. L'écart entre les deux vaut un quart de la largeur du symbole.
2. **Endossé**, pour les documents, les pages « À propos » et les supports externes : sous le nom de la filiale, la mention « une société du groupe Seydam », en gris chaud et à environ la moitié de la taille du nom.
3. **Groupe** : `SEYDAM` en capitales, graisse 700, espacement des lettres d'environ 0,22 em, et jamais de suffixe.

Dans le produit, Seydam AI porte son propre logo. La mention du groupe reste discrète : au pied de la barre latérale, et sous Réglages → À propos.

## Couleurs

| Rôle | Valeur |
|---|---|
| Sarcelle, Seydam AI | `#0f766e` (dégradé `#14b8a6` → `#0f766e` → `#115e59`) |
| Accent de Seydam AI, thème sombre | `#2dd4bf` |
| Nœud central de Seydam AI | cœur `#5eead4`, anneau `#0b3b37` (sur fond sombre : cœur `#f0fdfa`, anneau `#0b1f1d`) |
| Graphite, groupe | `#44403c` → `#1c1917` ; sur fond sombre, tuile perle `#fafaf9` → `#d6d3d1` |
| Textes, gris chauds | `#1c1917` (clair), `#f4f2ef` (sombre), mention secondaire `#78716c` / `#a39d96` |

## Géométrie

- **Repère** : 32 × 32, tuile aux coins arrondis de rayon 8.
- **Nœuds** : placés aux colonnes et lignes 9, 16 et 23. Rayon 1,8, et 2,4 pour les deux extrémités de la voie.
- **Voie** : trait de 2,2, extrémités et jonctions arrondies, coudes de rayon 3.
- **Nœud allumé** : anneau de rayon 3,3, cœur de rayon 2,3.

## Tailles minimales

| Élément | Taille minimale |
|---|---|
| Symbole sur tuile | 16 px (16 mm à l'impression) |
| Verrouillage horizontal | 96 px de large |
| Verrouillage endossé | 160 px de large, sinon la mention du groupe devient illisible ; en dessous, utiliser le verrouillage horizontal |

## Zone de protection

Autour du symbole et des verrouillages, laisser une marge libre au moins égale à **un quart de la largeur du symbole**, soit un pas de la grille. Aucun texte, aucun bord et aucune autre image dans cette zone.

## Usages interdits

- Déformer, étirer, tourner ou incliner le symbole ; retirer ou déplacer des nœuds.
- Allumer plusieurs nœuds, ou un nœud qui n'est pas celui de la filiale.
- Donner à une filiale la couleur d'une autre, ou mettre le groupe en sarcelle.
- Ajouter une ombre, un contour ou un effet lumineux au tracé ; poser le symbole sans tuile sur une photo ou un fond chargé.
- Écrire « SeydamAI » en un mot, « Seydam Ai », ou mettre le suffixe de la filiale dans la couleur du texte.
- Utiliser l'ancienne identité « S-circuit » dans un nouveau support.
