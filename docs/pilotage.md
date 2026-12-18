# Pilotage : consommation, coûts, quotas, conseiller de modèles

Réglages → **Pilotage** (permission `pilotage.read` pour le tableau de bord, `pilotage.admin` pour les prix et les
quotas). Code : `seydam/pilotage.py`, `seydam/conseiller.py`, interface `seydam/ui/gouvernance.js` et
`seydam/ui/conseiller.js`. Configuration : `<dossier Seydam>/pilotage.json`.

## Ce qui est mesuré

Chaque réponse (toutes ses étapes d'outils comprises) et chaque requête annexe (titre, recherche, Design, évaluation
d'une compétence, appel `/v1`) ajoute une ligne à `<dossier Seydam>/logs/consommation.jsonl` : date, compte, équipes,
modèle, fournisseur, sorte (local, serveur de l'entreprise, API externe), origine, jetons d'entrée et de sortie, durée,
délai avant le premier jeton, et pour le moteur local la puissance et l'énergie (Wh). **Aucun contenu.** Les jetons
viennent du moteur (`timings`) ou du serveur distant (`usage`), sinon d'une estimation (≈ 4 caractères par jeton).

## Tableau de bord

Période : aujourd'hui, 7 jours, ce mois-ci (30 jours), 90 jours, cette année. Totaux (requêtes, jetons d'entrée et de
sortie, latence moyenne et premier jeton, coût des API, énergie locale et son coût), graphique des jetons par jour
(entrée et sortie empilées, coût en pointillés), et tableaux par utilisateur, équipe, modèle, fournisseur et origine.
Graphiques en SVG faits main, sans bibliothèque. Export CSV (`GET /api/pilotage/export?periode=mois`), audité.

## Coûts

- **API externes et serveurs payants** : prix saisi par un administrateur, en devise par million de jetons d'entrée et
  de sortie, par serveur ou par modèle (`@serveur/modèle`, prioritaire). Sans prix : coût nul.
- **Énergie du moteur local** : puissance × durée de génération × prix du kWh (0,25 par défaut). La puissance est, dans
  l'ordre : celle réglée par l'administrateur ; celle lue par `nvidia-smi` (carte NVIDIA, relue au plus toutes les
  15 s) ; sinon une estimation d'après le matériel détecté (carte graphique : 0,75 × borne(50 + 12 × Go de VRAM, 75,
  450) W ; Mac : 30 W, 60 W au-delà de 40 Go ; processeur seul : 6 W par cœur, entre 25 et 150 W). L'origine est
  affichée (« réglée », « mesurée », « estimée »).

## Quotas

Par compte, par équipe, et un quota par défaut (pour les comptes sans quota propre ni d'équipe) :

- **jetons par jour** (tous modèles confondus, local compris) ;
- **budget du mois** (coût des API + énergie, dans la devise réglée) ;
- au dépassement : **bloquer** (la discussion répond `429` avec un message traduit, le relais `/v1` aussi, une tâche
  programmée échoue avec ce message) ou **alerter seulement** (un avis s'affiche, la réponse continue).

Un compte est soumis à son quota et à ceux de toutes ses équipes ; le plus contraignant l'emporte. Chaque dépassement
est inscrit une fois par jour dans le journal d'audit (`quota_bloque`, `quota_alerte`). `GET /api/pilotage/moi` donne
l'état du compte connecté.

## Conseiller de modèles

Modèles → **Conseiller** (permission `modeles.admin`), et une carte discrète sur l'accueil quand il y a une raison :

- **premier lancement** (jamais consulté) ;
- **matériel changé** : au démarrage, Seydam détecte le matériel en arrière-plan et le compare à celui de l'état (carte
  graphique, VRAM, RAM, cœurs) ;
- **veille** : la veille des modèles a tourné depuis la dernière consultation.

Il propose un **ensemble complet** pour la machine : discussion, code, raisonnement, vision (un même modèle peut couvrir
plusieurs rôles et n'est alors téléchargé qu'une fois), dictée (whisper.cpp, taille choisie selon le processeur), voix
de synthèse (français, anglais) et modèle d'embeddings pour la recherche dans les documents. Pour chaque élément :
quantification, vitesse et contexte attendus, mode (carte graphique, hybride, processeur), taille à télécharger, gain
par rapport au modèle installé (vitesse, qualité) ou rôle nouvellement couvert, licence et usage commercial ; en bas,
le total à télécharger et l'espace disque libre (« Tout installer » est désactivé s'il ne reste pas 2 Go).

Le calcul part des **mesures réelles** de la machine, pas d'une liste figée :

- le plan de l'optimiseur (`optimizer.make_plan`) pour chaque modèle du catalogue, sur la capacité de la machine
  (VRAM totale et RAM, et non la mémoire libre à l'instant, souvent occupée par un modèle déjà chargé) ;
- les vitesses estimées recalées par le rapport médian « mesuré / estimé » des modèles installés (borné entre 0,3 et 2) ;
- les propositions de la veille, dont le verdict est déjà calculé pour la machine ;
- le même score que le choix automatique (qualité, vitesse visée, spécialité du rôle). Un modèle installé est gardé s'il
  est presque aussi bon (3 points) ; un généraliste déjà retenu couvre aussi le code et le raisonnement s'il est à
  moins de 5 points du meilleur spécialiste.

**Rien n'est installé sans un clic** (installation par élément ou « Tout installer », avec confirmation de la taille et
de la licence) et **rien n'est jamais supprimé** : les installations passent par les routes habituelles
(`/api/models/install`, `/api/hub/install`, `/api/voice/install`, `/api/voice/tts/install`, `/api/embedder/install`).
« Plus tard » masque la carte jusqu'à la prochaine raison (`POST /api/conseiller/vu`).

## API

| Route | Permission | Rôle |
|---|---|---|
| `GET /api/pilotage?periode=mois` | `pilotage.read` ou `pilotage.admin` | tableau de bord |
| `GET /api/pilotage/export?periode=` | `pilotage.read` ou `pilotage.admin` | export CSV |
| `GET/PUT /api/pilotage/reglages` | lecture : `pilotage.read` ; écriture : `pilotage.admin` | prix, kWh, devise, puissance, quotas |
| `GET /api/pilotage/moi` | compte connecté | état des quotas du compte |
| `GET /api/conseiller` | `modeles.admin` | proposition complète pour la machine |
| `POST /api/conseiller/vu` | `modeles.admin` | proposition vue (masque la carte de l'accueil) |
