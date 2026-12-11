# Identité visuelle de Seydam AI

## Le symbole : le « S-circuit »

Un **S** tracé d'un seul trait, comme une piste de circuit imprimé, qui relie deux **nœuds**.

- Le **S** est l'initiale de Seydam.
- La **piste** et les **nœuds** évoquent le calcul : l'IA tourne sur le processeur et la carte graphique de l'utilisateur, pas dans un nuage.
- Le **trait continu** reliant deux points dit que tout reste à l'intérieur de la machine : les données entrent et ressortent chez l'utilisateur.
- La **tuile** arrondie rappelle une application installée, un objet qu'on possède.

### Pourquoi cette piste

Trois pistes ont été dessinées (dossier `pistes/`, à comparer avec `pistes/comparaison.html`) :

| Piste | Idée | Verdict |
|---|---|---|
| A · Puce pensante | une puce électronique avec un point au centre | Écartée : c'est l'icône générique d'un processeur, sans lien avec le nom, et ses broches deviennent illisibles à 16 px |
| **B · S-circuit** | le S de Seydam tracé comme une piste reliant deux nœuds | **Retenue** : liée au nom, unique, lisible à 16 px, et dessinée avec le même trait arrondi que les icônes de l'interface |
| C · Abri | une arche qui garde une lueur à l'intérieur | Écartée : l'idée de foyer privé est juste, mais à petite taille la forme se lit comme un portail ou un robot |

Le symbole évite volontairement les codes d'autres assistants (fleurs, étoiles, étincelles).

## Fichiers

| Fichier | Usage |
|---|---|
| `symbole.svg` | Symbole sur tuile, thème clair (tuile sarcelle, S blanc) |
| `symbole-sombre.svg` | Symbole sur tuile, thème sombre (tuile accent, S sombre) |
| `symbole-trait.svg` | S seul en `currentColor`, à poser sur une surface de la marque |
| `logo-horizontal-clair.svg` / `logo-horizontal-sombre.svg` | Symbole + « Seydam AI » |
| `favicon.svg` | Favicon qui suit le thème du système |
| `favicon-32.png`, `apple-touch-icon-180.png`, `icone-512.png`, `icone-512-sombre.png` | Versions bitmap |
| `seydam.ico` | Icône Windows (16 à 256 px), servie aussi sur `/favicon.ico` |

Dans l'interface, le S est intégré directement dans `index.html` (élément `.logo`), sur la tuile en dégradé `--grad`.

## Couleurs

| Rôle | Valeur |
|---|---|
| Sarcelle (marque) | `#0f766e` |
| Dégradé de la tuile, clair | `#14b8a6` → `#0f766e` → `#115e59` (135°) |
| Accent, thème sombre | `#2dd4bf` |
| Dégradé de la tuile, sombre | `#2dd4bf` → `#14b8a6` → `#0f766e` |
| S sur tuile sombre | `#0b1f1d` |
| Texte du logo, clair / sombre | `#1c1917` / `#f4f2ef` (gris chauds) |

## Géométrie

Repère 32 × 32 : tuile à coins de 8 ; S formé de deux demi-ellipses (rayons 5,6 × 4,6, centres à y = 11,4 et 20,6), trait de 2,6 aux extrémités arrondies ; nœuds de rayon 2,25 aux deux bouts.

## Règles d'usage

- **Taille minimale** : 16 px pour le symbole sur tuile ; 96 px de large pour le logo horizontal.
- **Marge** : laisser autour du symbole au moins un quart de sa largeur.
- Ne pas déformer, tourner, ajouter d'ombre portée sur le S, ni changer les couleurs hors de la palette ci-dessus.
- Le S seul (`symbole-trait.svg`) ne s'emploie que sur une surface sarcelle ou neutre bien contrastée.
- Sur fond photo ou chargé, toujours utiliser la version sur tuile.
