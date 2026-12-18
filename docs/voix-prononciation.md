# Prononciation des voix : polyg2p à la place d'espeak-ng

Les voix Piper lisent des phonèmes, pas du texte. espeak-ng les produisait jusqu'ici, sous licence GPL-3.0 : elle impose ses
conditions au logiciel distribué avec elle. Seydam utilise maintenant **polyg2p 0.1.0** (Apache-2.0), qui écrit les mêmes symboles.
Les voix n'ont pas changé.

## Mesure

Méthode : 20 phrases en français et en anglais, 10 dans les autres langues, lues 3 fois par chaque moteur avec la même voix, puis
transcrites par whisper (modèle small). Le tableau donne la part de mots mal retranscrits. Les nombres écrits autrement comptent
comme des erreurs pour les deux moteurs. Chaque lecture varie un peu : un écart de 1 à 2 points n'est pas significatif.

| Langue | espeak-ng | polyg2p |
|---|---|---|
| Français | 11,2 % | 9,4 % |
| Anglais | 6,1 % | 5,1 % |
| Espagnol | 2,3 % | 3,1 % |
| Allemand | 5,6 % | 6,9 % |
| Italien | 13,3 % | 11,2 % |
| Portugais | 19,7 % | 14,1 % |

Mesure faite le 18/12/2026, avant la correction des milliers écrits avec une espace (« 1 250 »).

## Adaptations (`seydam/kits/g2p/`)

- **Anglais** : la voix a été entraînée avec une prononciation britannique. Les symboles américains de polyg2p sont convertis ;
  sans cela, 10,9 % des mots sont mal retranscrits au lieu de 5,0 % (mesure séparée).
- **Dictionnaire anglais** : absent du paquet publié, il est fourni avec Seydam. Il dérive du CMUdict (BSD) ; voir `LICENCES.txt`.
- **Version figée** : le projet est jeune. Toute mise à jour doit refaire cette mesure.

## Limites connues

- Quelques homographes français sont mal lus (« les poules du couvent couvent »).
- Le h aspiré est parfois lié (« des haricots »).
- Une installation existante télécharge polyg2p (2,7 Mo) au premier démarrage ou à la première ouverture du mode vocal. Sans
  connexion, la voix du système prend le relais.
