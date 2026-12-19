# Documents à côté de la conversation

Seydam crée et modifie des documents **Word (.docx)** et **Markdown (.md)**. Le document s'affiche à côté de la conversation.

## Utilisation
- **Créer** : « Rédige un document Word sur… ». Le document s'ouvre à droite (en plein écran sur un téléphone).
- **Ouvrir** : joins un fichier .docx ou .md, puis demande une modification, ou clique sur « Ouvrir à côté ».
- **Modifier en le demandant** : « raccourcis l'introduction », « ajoute une colonne marge », « traduis en anglais ».
- **Modifier à la main** : clique dans un passage et tape. Entrée ajoute un paragraphe, Échap quitte le passage.
- **Changements** : ce qui a été ajouté est en vert, ce qui a été remplacé ou retiré est barré.
- **Versions** : chaque modification est gardée (60 au plus, l'original toujours). « Revenir à cette version » crée une nouvelle version.
- **Télécharger** : en Word ou en Markdown.

Le fichier d'origine n'est jamais modifié : Seydam travaille sur une copie, supprimée avec la conversation.

## Ce qui est conservé
Une modification ne touche que les passages visés. Les styles, en-têtes, sections, images et liens du reste du fichier sont conservés ;
dans un paragraphe modifié, les mots conservés gardent leur police, leur taille et leur couleur.

## Mise en forme (Word)
- **Barre** : police, taille, gras, italique, souligné, barré, couleur, surlignage, alignement, interligne. Elle agit sur la sélection, sinon sur le paragraphe.
- **Paramètres** : espaces, retrait, fond de cellule, format, orientation et marges de la page.
- **Appliquer à** : la sélection, tous les blocs du même type (tous les titres 1, par exemple : leur style change, les prochains suivront) ou tout le document.
- **Image** : clique dessus, puis choisis l'alignement.
- **En le demandant** : « mets tous les titres en bleu », « passe la page en paysage avec des marges de 1,5 cm ».
- Dans **Changements**, un passage dont seul l'aspect a changé est en orange.

## Affichage
- **Dans le panneau** : le document Word apparaît avec ses polices, couleurs, images, marges, en-têtes, pieds de page et pages. On modifie directement dedans.
- **Pages exactes** : les pages telles que Word (Windows) ou LibreOffice les produit, en lecture seule, et le téléchargement en PDF.
  Ce bouton apparaît si l'un des deux est installé sur la machine de Seydam. Seydam ouvre une copie temporaire, sans fenêtre et macros désactivées.
- **Taille réelle** : la loupe agrandit la feuille, utile sur un téléphone.
- Un document ne peut pas charger d'image ou de police depuis Internet.

## Limites
- Dans le panneau, un paragraphe n'est jamais coupé entre deux pages : le bas d'une page peut différer un peu de Word. « Pages exactes » fait foi.
- Une police absente de l'appareil est remplacée, comme dans Word. Formes complexes et effets de texte peuvent manquer dans le panneau.
- Certains passages sont affichés mais protégés : images, champs calculés, notes de bas de page, commentaires, suivi des modifications,
  tableaux à cellules fusionnées. Ils se modifient dans Word.
- Les fichiers avec macros (.docm), protégés par un mot de passe ou de plus de 50 Mo ne s'ouvrent pas.
- La conversion entre Word et Markdown garde les titres, listes, tableaux, gras et italique ; les images ne sont pas converties.
- Excel se crée et se télécharge, mais ne se modifie pas encore dans ce panneau. PowerPoint se lit seulement.

## Confidentialité
Le texte du document est envoyé au modèle actif. Avec un modèle distant, les règles de gouvernance de la conversation s'appliquent
(étiquette, masquage), comme pour un fichier joint. Les droits sur un document sont ceux de sa conversation.
