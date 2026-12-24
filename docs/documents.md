# Documents à côté de la conversation

Seydam crée et modifie des documents **Word (.docx)**, **Excel (.xlsx)**, **PowerPoint (.pptx)** et **Markdown (.md)**. Le document s'affiche à côté de la conversation.

## Utilisation
- **Créer** : « Rédige un document Word sur… ». Le document s'ouvre à droite (en plein écran sur un téléphone).
- **Ouvrir** : joins un fichier .docx, .xlsx, .pptx ou .md, puis demande une modification, ou clique sur « Ouvrir à côté ».
- **Modifier en le demandant** : « raccourcis l'introduction », « ajoute une colonne marge », « traduis en anglais ».
- **Modifier à la main** : clique dans un passage et tape. Entrée ajoute un paragraphe, Échap quitte le passage.
- **Changements** : ce qui a été ajouté est en vert, ce qui a été remplacé ou retiré est barré.
- **Versions** : chaque modification est gardée (60 au plus, l'original toujours). « Revenir à cette version » crée une nouvelle version.
- **Télécharger** : dans son format, en Word, en Markdown ou en PDF.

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

## Excel
- **Créer** : « Fais un tableau Excel du budget avec un total et un graphique ». Les formules sont de vraies formules Excel, déjà calculées.
- **Écrire** : clique dans une cellule et tape, ou double-clique pour la reprendre. Sur un téléphone, touche deux fois la cellule.
  Les formules s'écrivent en français (`=SOMME(A1;B2)`) ou en anglais (`=SUM(A1,B2)`).
- **Sélection** : glisse, Maj+flèches, ou clique sur un en-tête. La somme et la moyenne s'affichent en bas. Copier, couper et coller marchent aussi avec Excel.
- **Recopier** : tire le petit carré en bas à droite de la sélection (suites de nombres, dates, formules).
- **Barre** : lignes et colonnes, feuilles, somme, tri, graphiques, police, couleurs, formats de nombre, bordures, fusion. Les largeurs se règlent en tirant les en-têtes.
- **Graphiques** : colonnes, barres, courbes, aires, secteurs, anneaux, nuages de points. Fais-les glisser, Suppr les efface.
- **En le demandant** : « ajoute une colonne TVA à 20 % », « trie par montant », « fais un graphique par mois ».
- Insérer ou supprimer des lignes adapte les formules, les fusions, les mises en forme conditionnelles, les filtres et les graphiques.
- **Lecture seule** : un classeur avec des macros, des segments, des formes dessinées ou des graphiques récents (cascade, carte…) s'affiche, mais se modifie dans Excel : Seydam ne saurait pas garder ces éléments.
- Une formule que Seydam ne sait pas calculer garde sa dernière valeur connue, en plus clair ; Excel la recalcule à l'ouverture.

## PowerPoint
- **Créer** : « Fais une présentation de 8 diapositives sur… ». Dessin 16:9 sobre : ouverture, intercalaires, puces, colonnes, tableaux, graphiques et notes.
  Tout le dessin suit le thème du fichier (couleurs et polices).
- **Écrire** : clique dans un texte ou un tableau. Tabulation crée une sous-puce, Maj+Tabulation la remonte, Échap termine.
- **Placer** : fais glisser un bloc, ou choisis-le puis utilise les flèches (Maj : 1 cm). Le rond en bas à droite change sa taille. Suppr l'efface.
- **Diapositives** : ajouter, dupliquer, monter, descendre, supprimer, couleur du fond, notes de l'orateur.
- **En le demandant** : « ajoute une diapositive sur les risques après la 2 », « mets tous les titres en Georgia », « traduis la diapositive 3 ».
- **Protégé** : images, graphiques, objets et formes d'un groupe. Ils sont affichés et conservés ; leur contenu se modifie dans PowerPoint.
  Les animations sont conservées, pas jouées. Une diapositive avec un graphique ne se duplique pas encore.

## PDF
Un PDF s'ouvre à côté de la conversation, ses pages dessinées telles quelles (pdf.js, licence Apache 2.0).
- **Modifier le texte** : clique dans un paragraphe et écris. Seydam retire les lettres d'origine et redessine les nouvelles au même endroit, avec la police du fichier si elle contient les lettres voulues, sinon avec une police proche. Le nouveau texte doit tenir à la place de l'ancien.
- **Annoter** : surlignage, notes, texte, dessin, formes, images. Ces ajouts se déplacent et s'effacent, ici ou dans un autre lecteur PDF. « Rendre les ajouts définitifs » les fait entrer dans la page.
- **Remplir** les champs d'un formulaire, et **signer** par un dessin ou ton nom écrit. C'est une image : elle n'a pas la valeur d'une signature électronique certifiée. Seydam ne signe jamais à ta place.
- **Caviarder** : les lettres couvertes sont retirées du fichier téléchargé, elles ne se retrouvent ni par recherche ni par copie. Les versions précédentes, gardées dans Seydam, contiennent encore le texte.
- **Pages** : tourner, déplacer, supprimer, ajouter une page blanche ou un autre PDF, extraire.

Limites : un document numérisé s'annote mais son texte ne se réécrit pas ; un PDF signé électroniquement, ou protégé par son auteur, s'affiche en lecture seule ; 500 pages au plus. La conversion en Word ou en Markdown ne garde que le texte et sa structure simple.

## Charte graphique
Réglages → Charte graphique (administrateurs). Importe un modèle PowerPoint ou Word, un logo, ou la charte en PDF : Seydam y lit les couleurs, les polices et le logo, puis tu ajustes.
- Les nouveaux documents Word, PowerPoint et Excel suivent la charte. « Fais-le sans la charte » la met de côté pour un document.
- S'il y a un modèle, le document est créé dedans : en-têtes, marges, masques et styles de l'entreprise sont gardés, le contenu d'exemple part.
- Document déjà ouvert : bouton « Charte », ou « applique la charte ». C'est une version de plus, donc on peut revenir en arrière.
- Dans un PDF, seules les couleurs écrites (#1F5C8B, RVB 31 92 139) sont lues, pas les aplats dessinés.
- Couleurs écrites en dur dans une présentation existante : elles ne changent pas, seules celles du thème suivent.

## Affichage
- **Dans le panneau** : le document Word apparaît avec ses polices, couleurs, images, marges, en-têtes, pieds de page et pages. On modifie directement dedans.
- **Pages exactes** : les pages telles que Word, PowerPoint (Windows) ou LibreOffice les produit, en lecture seule, et le téléchargement en PDF.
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
- Excel : au-delà de plusieurs milliers de lignes, le panneau ne montre que le début de la feuille ; le fichier reste entier.

## Confidentialité
Le texte du document est envoyé au modèle actif. Avec un modèle distant, les règles de gouvernance de la conversation s'appliquent
(étiquette, masquage), comme pour un fichier joint. Les droits sur un document sont ceux de sa conversation.
