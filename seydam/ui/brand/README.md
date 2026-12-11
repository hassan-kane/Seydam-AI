# Charte Seydam Group

Seydam Group est la marque mère. Ses filiales — **Seydam AI**, **Seydam Pay**, **Seydam Telecom**… — partagent un même système : une tuile orange aux angles arrondis, un tracé bleu nuit, un anneau bleu, et la signature manuscrite « by Seydam Group ».

## Architecture de marque

| Marque | Symbole | Fichiers |
|---|---|---|
| **Seydam Group** | anneau bleu avec un petit « satellite » à 3 h, disque blanc, point orange ; cible bleu / bleu nuit / orange sur tuile | `groupe-symbole*.svg`, `groupe-horizontal-*.svg`, `groupe-512.png` |
| **Seydam AI** | cercle bleu fin, gros nœud central bleu nuit, trois branches vers trois nœuds sur le cercle (haut, 10 h, 2 h) | `symbole*.svg`, `logo-horizontal-*.svg`, `icone-512*.png`, `favicon*`, `seydam.ico` |
| **Seydam Pay** | lignes de transfert et flèches | `pay-symbole.svg` |
| **Seydam Telecom** | quatre barres de signal croissantes | `telecom-symbole.svg` |

Planches : `systeme-marques.svg` (famille sur fond bleu nuit), `ecran-demarrage.svg` (écran de démarrage), `apercu.html` (toute la charte sur une page).

## Couleurs

| Nom | Hex | Rôle |
|---|---|---|
| Orange | `#F5A623` | marque Seydam Group : tuile des icônes, logo, écran de démarrage |
| Vert Seydam AI | `#0F766E` (clair) · `#2DD4BF` (sombre) | interface de la filiale : boutons, sélection, mode actif, graphiques |
| Bleu nuit | `#1B1A2E` | tracés, nœuds, texte ; fonds sombres |
| Bleu | `#1E88E5` | anneaux, soulignement de la signature, accent secondaire (liens, focus) |
| Blanc cassé | `#FAFAF5` | fond clair |
| Crème | `#F6D58E` | signature manuscrite sur fond sombre |

Accessibilité (WCAG AA) : le texte posé sur l'orange est **toujours bleu nuit** (contraste 8,4:1), jamais blanc (2:1, refusé). Pour du texte orange sur fond clair, utiliser `#9A5A00` ; pour un lien bleu sur fond clair, `#1565C0`.

## Typographie

- **Poppins ExtraBold / Bold** — noms de marque (« SEYDAM », « Seydam AI ») ; « GROUP » en petites capitales très espacées (≈ 0,6 em), gris-bleu.
- **Caveat** (semi-gras) — uniquement pour la signature « by Seydam Group ».
- Interface : pile système (Segoe UI, SF, Inter…).

Les polices sont livrées dans `../fonts/` (woff2 réduits au latin et aux accents français) avec leur licence SIL Open Font License (`OFL-Caveat.txt`, `OFL-Poppins.txt`). Aucune police n'est chargée depuis Internet. Dans les SVG, le texte est vectorisé : ils s'affichent sans police installée.

## Tailles minimales et zone de protection

- Symbole avec tuile : 16 px à l'écran (favicon), 8 mm à l'impression.
- Logo horizontal avec signature : 120 px de large ; en dessous, retirer la signature.
- Signature seule : 14 px de corps minimum.
- Zone de protection : un quart de la hauteur de la tuile tout autour.

## Interdits

- Mettre du texte blanc sur l'orange, ou recolorer la tuile hors de la palette.
- Déformer, incliner, ombrer ou contourner le symbole ; changer le rayon des angles (≈ 28 %).
- Réécrire la signature dans une autre police que Caveat, ou retirer son soulignement bleu.
- Utiliser le symbole d'une filiale pour une autre, ou mettre « by Seydam Group » sur une marque extérieure au groupe.
- Placer la version claire sur un fond sombre (utiliser les versions `-sombre`).

## Archives

`archives/pistes/` conserve les anciennes directions (« S-circuit », « Trame ») pour mémoire ; elles ne sont plus utilisées.
