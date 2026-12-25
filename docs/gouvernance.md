# Gouvernance de la donnée

Seydam fait tourner les modèles sur la machine, mais une instance peut aussi utiliser des **serveurs de modèles de
l'entreprise** et, si un administrateur l'autorise, des **API externes**. La gouvernance décide, avant chaque envoi,
jusqu'où les données d'une conversation peuvent aller, masque si besoin les données sensibles, et garde la trace de
chaque envoi sans jamais en garder le contenu.

Réglages → **Gouvernance** (permission `gouvernance.admin` ; le journal des envois est aussi visible avec `audit.read`).
Code : `seydam/gouvernance.py`, `seydam/masquage.py`, routes dans `seydam/gouvernance_web.py`.
Configuration : `<dossier Seydam>/gouvernance.json`.

## Étiquettes

Quatre niveaux, du moins au plus sensible : **public**, **interne**, **confidentiel**, **secret**.

| Où | Comment l'étiquette est posée |
|---|---|
| Conversation | bouton « + » de la saisie → Confidentialité (pastille visible dès le niveau « confidentiel ») ; envoyée avec le premier message, puis modifiable (`PUT /api/conversations/{id}/label`) |
| Équipe | étiquette par défaut de ses membres (la plus stricte de leurs équipes) ; sinon celle de l'instance (« interne » par défaut) |
| Collection des Savoirs | Réglages → Gouvernance, ou `PUT /api/gouvernance/collections/{id}` (propriétaire de la collection ou `gouvernance.admin`) |
| Bibliothèque | dossiers suivis et documents hors collection |
| Projet / dossier de travail | Réglages → Gouvernance, ou `PUT /api/gouvernance/espaces` (propriétaire du projet ou `gouvernance.admin`) |
| Tâche programmée | champ `label` de la tâche (sinon le défaut de l'équipe de son propriétaire) |
| API `/v1` | en-tête `X-Seydam-Etiquette: confidentiel` (sinon le défaut du compte de la clé d'API) |

L'étiquette effective d'un envoi est la plus stricte entre celle de la conversation (ou le défaut de son propriétaire),
celle de son projet, et celle des documents cités dans la réponse : un extrait d'une collection « confidentiel » rend
l'envoi confidentiel. Monter une étiquette est toujours permis ; descendre sous le défaut de son équipe, ou baisser une
étiquette déjà posée, demande `gouvernance.admin`.

## Règles de sortie

Pour chaque étiquette : jusqu'où ses données peuvent aller.

| Destination | Ce que c'est |
|---|---|
| `local` | cette machine : moteur llama.cpp, ou serveur compatible lancé sur 127.0.0.1 |
| `serveur` | serveur de modèles de l'entreprise (vLLM, llama.cpp, Ollama… sur le réseau) |
| `externe` | API externe (Réglages → Fournisseurs de modèles, sorte « API externe ») |

Par défaut : public → jusqu'aux API externes ; **interne → jusqu'aux API externes, avec masquage** ; **confidentiel → jamais vers une API externe** ; **secret → ne
quitte jamais la machine**. Une étiquette plus sensible ne peut pas sortir plus loin qu'une moins sensible (refusé à
l'enregistrement).

La règle est appliquée **dans `providers.request`**, le point de passage unique de tout envoi vers un modèle distant :
discussion, Atelier, Studio, recherche approfondie, titres des conversations, Design, évaluation des compétences,
tâches programmées, mesure de vitesse et relais `/v1`. En amont, la discussion et les tâches programmées choisissent
directement un modèle permis :

1. si le modèle demandé n'est pas permis, le routeur prend un modèle permis : le modèle local déjà chargé, puis les
   serveurs de l'entreprise permis au choix automatique, puis le modèle local par défaut, puis les autres modèles
   locaux. La bascule s'affiche (« Qwen3 8B (règle de gouvernance : données « confidentiel ») ») ; le modèle du
   compte ne change pas ;
2. si aucun modèle n'est permis, la demande est refusée avec un message clair et traduit, par exemple : « Règle de
   gouvernance : les données « confidentiel » ne sortent jamais vers une API externe (Nuage). Choisis un modèle local
   ou un serveur de l'entreprise. » ;
3. un repli après panne d'un serveur distant ne choisit lui aussi que des modèles permis.

Le relais `/v1` répond `403` avec `{"error": {"type": "governance", "message": …}}`.

Chaque refus est inscrit dans le journal d'audit (`envoi_refuse` : compte, serveur, étiquette, destination, origine).

## Masquage des données sensibles

Actif d'office vers les API externes, sauf pour « public ». Réglable par étiquette : `non`, `externe` (vers les API externes seulement) ou `distant` (vers tout modèle
hors de la machine). Tout se fait sur la machine, sans modèle :

| Type | Détection |
|---|---|
| `EMAIL` | adresse e-mail |
| `TEL` | numéros français (01 à 09, +33) et internationaux (+CC) |
| `IBAN` | format et clé de contrôle (modulo 97) |
| `CARTE` | 13 à 19 chiffres validés par l'algorithme de Luhn |
| `NIR` | n° de sécurité sociale français, Corse (2A/2B) comprise, clé vérifiée |
| `IP` | IPv4 et IPv6 (validées) |
| `CLE` | clés et jetons de formats connus (`sk-…`, `ghp_…`, `AKIA…`, JWT, clés privées PEM…), valeurs après `password=`, `token:`…, et chaînes longues à forte entropie (au moins une lettre et un chiffre) |

Chaque valeur est remplacée par un jeton stable dans la conversation (« [EMAIL_1] », la même adresse garde le même
jeton d'un tour à l'autre), dans les messages, les pièces jointes en texte et les arguments d'outils. Le modèle distant
raisonne sur les jetons ; la réponse **affichée** contient les vraies valeurs, ré-injectées au fil du flux (un jeton
coupé entre deux morceaux est retenu jusqu'au suivant), et les outils exécutés sur la machine reçoivent les vraies
valeurs. La table jeton → valeur ne vit qu'en mémoire, le temps de la réponse. Les types masqués se choisissent dans
Réglages → Gouvernance → Masquage. Un avis signale le nombre d'éléments masqués.

Limites : la détection repose sur des motifs ; un nom propre, une adresse postale ou un secret sans forme reconnaissable
ne sont pas masqués. L'étiquette reste la vraie protection : pour des données qui ne doivent pas sortir, choisir
« confidentiel » ou « secret ».

## Journal des envois

`<dossier Seydam>/logs/envois.jsonl`, une ligne par envoi vers un modèle hors de la machine : date, compte, origine
(discussion, Atelier, Studio, recherche, tâche, `/v1`, titre…), serveur et sorte (serveur ou API externe), modèle,
étiquette, masquage oui/non et nombre d'éléments par type, jetons (estimés à l'envoi, réels quand le serveur les
renvoie). **Jamais de contenu**, aucune valeur masquée, aucune clé.

Réglages → Gouvernance → Journal des envois (`audit.read`) : filtre par étiquette et serveur, export CSV ou JSONL
(`GET /api/gouvernance/journal?format=csv|jsonl`). Chaque export est audité.

## Rétention

Durée de conservation en jours, **par étiquette** pour les conversations (et par équipe, la plus courte des équipes du
propriétaire l'emportant), et pour les journaux des envois et de la consommation. **Rien n'est jamais purgé tant qu'un
administrateur n'a pas fixé de durée** : par défaut tout est conservé.

Une fois une durée réglée, la tâche système « Rétention des données » du planificateur tourne une fois par jour ; elle
ne touche jamais une conversation dont une réponse est en cours. « Aperçu de la purge » compte ce qui serait supprimé
sans rien supprimer ; « Purger maintenant » demande confirmation. Chaque purge est inscrite dans le journal d'audit
(`retention_purge`, avec les nombres). Le journal d'audit lui-même n'est pas concerné.

## API

| Route | Permission | Rôle |
|---|---|---|
| `GET /api/gouvernance/moi` | compte connecté | étiquettes, défaut du compte, règles, étiquette d'une conversation (`?conversationId=`) |
| `GET/PUT /api/gouvernance` | `gouvernance.admin` | politique complète (défaut, équipes, règles, masquage, rétention) |
| `PUT /api/conversations/{id}/label` | droit d'édition de la conversation | étiquette d'une conversation |
| `PUT /api/gouvernance/collections/{id}` | propriétaire ou `gouvernance.admin` | étiquette d'une collection |
| `PUT /api/gouvernance/espaces` | propriétaire du projet ou `gouvernance.admin` | étiquette d'un projet (`{"path", "label"}`) |
| `POST /api/gouvernance/retention/purger` | `gouvernance.admin` | purge (`{"simuler": true}` pour un aperçu) |
| `GET /api/gouvernance/journal` | `audit.read` | journal des envois (`since`, `until`, `user`, `serveur`, `etiquette`, `format`) |

Toute modification de la politique est auditée (`gouvernance_modifiee`, `etiquette_posee`).
