# Plugins de la communauté

Un plugin ajoute à Seydam des compétences, des documents ou de petites applications. **Seuls les plugins relus et signés par l'équipe s'installent.**

## Proposer un plugin

1. Dans Seydam, prépare-le : **Savoirs → Kits → Exporter un kit**. Donne un identifiant `auteur.nom`, une description, un auteur et une licence libre (MIT, Apache-2.0, CC-BY-4.0…). Tu peux l'installer chez toi pour l'essayer.
2. Range-le dans ta copie du dépôt : `python outils/plugins.py deplier mon-kit.seydamkit`.
3. Contrôle-le : `python outils/plugins.py verifier`.
4. Ouvre une demande de fusion qui ne touche que `plugins/sources/auteur.nom/`.

## Ce qu'un plugin ne peut pas faire

- Lancer un programme, ajouter un outil connecté ou changer les capacités de Seydam.
- Aller sur Internet : une application est **une seule page HTML** qui contient tout (images comprises), 2 Mo au plus. Elle s'affiche dans un cadre isolé, sans accès aux conversations, aux fichiers ni au stockage. Elle reçoit seulement la langue et le thème dans son adresse : `#lang=fr&theme=dark`.
- Cacher quelque chose : caractères invisibles et fichiers non déclarés sont refusés ; un code illisible n'est pas accepté.

## Pour l'équipe : valider

1. Lis tous les fichiers de la proposition. Le contrôle automatique indique où regarder, il ne décide pas. Lis aussi les consignes des compétences : elles parlent au modèle.
2. Fusionne la demande, puis, sur ton poste : `python outils/plugins.py catalogue --cle DOSSIER_DE_LA_CLE`. Le programme demande un « oui » pour chaque nouvelle version, puis signe `plugins/catalogue/`. La clé est celle des versions de Seydam (`python outils/publier.py cle`) ; elle reste hors ligne.
3. Envoie `plugins/catalogue/` sur GitHub. Les Seydam le voient quand on y cherche les plugins.

**Retirer un plugin** : ajoute-le à `plugins/retires.json`, puis refais le catalogue. Ses applications ne s'ouvrent plus chez ceux qui l'ont, et une notification leur dit pourquoi. Leur Seydam l'apprend avec sa veille quotidienne.

```json
[{ "id": "auteur.nom", "versions": ["1.0.0"], "raison": "Il affichait de faux résultats." }]
```

`"*"` retire toutes les versions.
