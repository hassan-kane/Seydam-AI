# Identités et accès (IAM)

Seydam sait servir toute une entreprise : une organisation, des équipes, des rôles et des permissions fines, un modèle
par personne, la connexion par l'annuaire de l'entreprise (OpenID Connect ou LDAP) et le provisionnement automatique des comptes
(SCIM 2.0). Tout se règle dans **Réglages → Organisation** ; seule la permission `iam.admin` y donne accès (le journal
d'audit seul est visible avec `audit.read`).

## Organisation, équipes, comptes

- **Organisation** : une par instance (`auth.json` → `org`). La structure des données est prête pour plusieurs.
- **Équipes** : imbriquables (« Ingénierie » → « Données » → « Plateforme »). Une sous-équipe hérite de tout ce que
  donnent les équipes qui la contiennent : rôles, permissions, restrictions de modèles. Supprimer une équipe fait
  remonter ses sous-équipes d'un niveau. Les cycles sont refusés.
- **Comptes** : un rôle, des équipes, et éventuellement des permissions ajoutées directement au compte.
  Désactiver un compte coupe aussitôt ses sessions, révoque ses clés d'API et arrête ses réponses en cours.
- **Invitations** : lien à usage unique, avec le rôle et les équipes de départ.

## Rôles et permissions

Rôles intégrés (non modifiables) :

| Rôle | Contenu |
|---|---|
| Propriétaire | Tout, y compris nommer ou retirer un propriétaire. Il en reste toujours au moins un actif. |
| Administrateur | Tout sauf la gestion des propriétaires. |
| Membre | `chat.use`, `savoirs.read`, `savoirs.write`, `outils.use`, `modeles.choose`, `api_externes.use` |
| Lecteur | `chat.use`, `savoirs.read` |

Permissions :

| Permission | Donne accès à |
|---|---|
| `chat.use` | discussions, relais `/v1` |
| `atelier.use` | Atelier et terminal sur la machine hôte |
| `studio.use` | Studio (projets sur la machine hôte) |
| `savoirs.read` / `savoirs.write` / `savoirs.admin` | consulter / ajouter / administrer (dossiers indexés, paquets) les savoirs |
| `outils.use` / `outils.admin` | utiliser / ajouter et configurer les outils connectés (MCP, API) |
| `modeles.choose` / `modeles.admin` | choisir son modèle / installer, optimiser, modèle de l'instance |
| `fournisseurs.admin` | serveurs de modèles distants et API externes |
| `api_externes.use` | utiliser les modèles des API externes |
| `reglages.admin` | réglages de l'instance (capacités, voix, réseau) |
| `iam.admin` | comptes, équipes, rôles, connexion unique, provisionnement |
| `audit.read` | journal d'audit, export |

Un **rôle personnalisé** réunit des permissions choisies et peut limiter les modèles utilisables. Les permissions
effectives d'un compte = celles de son rôle ∪ celles ajoutées au compte ∪ celles de ses équipes (et de leurs équipes
parentes, rôles d'équipe compris). Toutes les routes passent par une seule vérification (`auth.can`, table
`auth_web.RULES`) ; l'interface masque ce qui n'est pas permis, le serveur refuse de toute façon.

**Propriétaire protégé** : seul un propriétaire nomme, rétrograde ou désactive un propriétaire ; le dernier propriétaire
actif ne peut être ni rétrogradé, ni désactivé, ni supprimé (même par SCIM). Une équipe ne peut pas donner le rôle
propriétaire.

**Migration** : au premier démarrage, `auth.json` passe en version 2. `admin` → administrateur (le premier
administrateur actif devient propriétaire), `membre` → membre, `invite` → lecteur. Mots de passe, double
authentification, clés d'accès, sessions et clés d'API sont gardés ; l'ancien fichier est copié dans
`auth.json.avant-iam.bak`. L'ancienne option « les membres peuvent utiliser le terminal, l'Atelier et le Studio » reste
respectée.

## Modèle par personne

- Chacun choisit son modèle (permission `modeles.choose`) sans toucher aux autres ; un administrateur peut fixer le
  modèle d'un compte ou d'une équipe (défaut et rôles : général, code, raisonnement, vision). Ordre : choix du compte →
  équipe → modèle de l'instance.
- **Modèles autorisés** par rôle ou par équipe (`@serveur/*` couvre tout un serveur). Les API externes demandent en plus
  `api_externes.use` : on peut les réserver à quelques équipes.
- **Moteur local partagé** : un seul modèle local est chargé à la fois. Si deux personnes veulent deux modèles locaux
  différents, Seydam les sert **à tour de rôle** (file d'attente : la réponse en cours se termine, puis le modèle suivant
  est chargé). Les modèles distants ne sont pas concernés. En conversation vocale, Seydam garde le modèle déjà chargé
  plutôt que de faire attendre.

## Connexion unique (OpenID Connect)

Seydam est le client (« relying party ») : flux *authorization code* + PKCE S256, découverte
`/.well-known/openid-configuration`, signature du jeton d'identité vérifiée avec les clés JWKS (RS256/384/512,
PS256/384/512, ES256/384/512 ; `none` et HS* refusés), `iss`, `aud`, `azp`, `exp`, `iat`, `nbf`, `nonce`, tolérance
d'horloge réglable (120 s par défaut). Le `state` est lié au navigateur par un cookie : un retour commencé ailleurs est
refusé. Vérification faite avec `cryptography` (déjà requis par Seydam), sans autre dépendance.

Adresse de retour à déclarer chez l'annuaire : `https://<seydam>/api/auth/oidc/callback` (affichée dans l'écran ;
derrière un proxy, l'imposer dans « Adresse de retour imposée »). L'émetteur doit être en HTTPS (sauf localhost).

Options : création du compte à la première connexion (rôle choisi), domaines autorisés, liaison d'un compte local
existant par adresse vérifiée (désactivée par défaut), règles **groupe → équipes et rôle** (jamais propriétaire ; les
équipes gérées sont resynchronisées à chaque connexion), **connexion unique obligatoire** : les mots de passe locaux sont
alors refusés, sauf pour les propriétaires (compte de secours). Le secret client est rangé à part
(`oidc-secrets.json`, droits restreints) et n'est jamais renvoyé à l'interface.

### Microsoft Entra ID

1. Portail Entra → **Inscriptions d'applications** → *Nouvelle inscription* ; type **Web** ; URI de redirection :
   l'adresse de retour ci-dessus.
2. **Certificats et secrets** → nouveau secret client ; noter la valeur.
3. **Configuration du jeton** → *Ajouter une revendication de groupe* (ID de groupe, ou noms pour les groupes
   synchronisés) ; facultatif : `preferred_username`, `email`.
4. Dans Seydam : émetteur `https://login.microsoftonline.com/<ID du locataire>/v2.0`, ID client = *ID d'application*,
   secret ; claim de l'identifiant `preferred_username` ; claim des groupes `groups` ; règles avec les ID de groupe.
5. **Tester l'annuaire**, puis activer.

### Okta

1. Admin → **Applications** → *Create App Integration* → **OIDC – Web Application**.
2. *Sign-in redirect URI* : l'adresse de retour ; *Grant type* : Authorization Code ; affecter les personnes ou groupes.
3. Onglet *Sign On* → *Groups claim* : nom `groups`, filtre (ex. *Starts with* `seydam-`).
4. Dans Seydam : émetteur `https://<domaine>.okta.com` (ou le serveur d'autorisation `…/oauth2/default`), ID et secret
   client, portées `openid email profile groups`.

### Keycloak

1. Royaume → **Clients** → *Create client* (OpenID Connect), *Client authentication* activé, flux *Standard flow*.
2. *Valid redirect URIs* : l'adresse de retour ; onglet *Credentials* : secret.
3. *Client scopes* → scope dédié → *Add mapper* → **Group Membership**, nom du claim `groups`, sans le chemin complet.
4. Dans Seydam : émetteur `https://<keycloak>/realms/<royaume>`.

Google Workspace (émetteur `https://accounts.google.com`, pas de claim de groupes) et Authentik (émetteur
`https://<authentik>/application/o/<application>/`) fonctionnent de la même façon.

## Connexion SAML 2.0 (AD FS, Shibboleth…)

Pour les annuaires sans OpenID Connect. Si le tien propose les deux, préfère OpenID Connect. Désactivée par défaut.

1. **Réglages → Organisation → Connexion SAML** : donne à l'annuaire l'*identifiant de Seydam* et l'*adresse de réponse*, ou le
   fichier « métadonnées de Seydam ». L'adresse affichée est celle par laquelle tu as ouvert Seydam : règle *Adresse de Seydam
   imposée* si les autres utilisent une autre adresse.
2. Chez l'annuaire, règle la signature des assertions en SHA-256 et **désactive leur chiffrement**. Envoie un identifiant fixe
   (NameID persistant ou adresse e-mail) et, si besoin, un attribut `groups`.
   Avec Keycloak : *Clients* → *Import client* avec le fichier de Seydam, puis désactive *Client signature required* (onglet
   *Keys*), sinon Keycloak répond « Invalid requester ».
3. Donne à Seydam les métadonnées de l'annuaire (fichier XML, ou son adresse en HTTPS), puis active.

- **Vérifié à chaque connexion** : signature avec le certificat enregistré (jamais celui du message), émetteur, destinataire,
  audience, dates, et demande d'origine à usage unique, dans le navigateur qui l'a commencée.
- **Portail de l'annuaire** : une réponse que Seydam n'a pas demandée n'ouvre pas de session, elle relance une connexion normale.
- **Changement de certificat** : *Lire à cette adresse* le relit. Un certificat expiré est signalé, mais pas refusé, car c'est
  la clé que tu as choisie qui compte.
- **Non pris en charge** : assertions chiffrées, déconnexion unique (SLO), demandes signées, réponse en HTTP-Artifact.
- Passer d'OpenID Connect à SAML crée de nouveaux comptes : les identifiants envoyés ne sont pas les mêmes.

## Compte d'annuaire (LDAP, Active Directory)

Pour les annuaires sans OpenID Connect. La page de connexion propose alors deux sortes de compte : « Compte de l'entreprise »
et « Compte Seydam ». Le mot de passe saisi ne part vers l'annuaire que si la personne choisit le premier. Désactivé par défaut.

1. **Réglages → Organisation → Annuaire (LDAP)** → *Remplir pour Active Directory* ou *OpenLDAP*.
2. **Adresse** : `ldaps://ad.example.com` (port 636), ou `ldap://…` (port 389) avec StartTLS. Sans chiffrement, l'adresse est
   refusée, sauf si c'est cet ordinateur (`localhost`). Utilise le nom inscrit dans le certificat, pas l'adresse IP.
3. **Certificat de l'autorité** : à coller si l'annuaire a un certificat délivré par l'entreprise. Seules les autorités
   collées sont alors acceptées ; champ vide : celles du système. La vérification ne peut pas être coupée.
4. **Base de recherche** (`DC=example,DC=com`) et **filtre** ; `{login}` est remplacé par l'identifiant saisi. Pour réserver
   l'accès à un groupe : `(&(objectClass=user)(sAMAccountName={login})(memberOf=CN=seydam,OU=Groups,DC=example,DC=com))`.
5. **Compte de lecture** : un compte ordinaire, sans droit d'écriture. Sans lui, règle la *forme du nom de connexion*
   (`{login}@example.com` ou `uid={login},ou=people,dc=example,dc=com`) ; si les deux sont vides, la recherche est anonyme.
6. **Tester** essaie les réglages affichés sans les enregistrer. Avec un identifiant, l'essai montre la personne trouvée,
   ses groupes et les règles qui s'appliquent.

Bon à savoir :

- **Lien** : le compte Seydam est lié à l'identifiant stable de l'annuaire (`objectGUID`, `entryUUID`…). Un compte local du même
  nom ou de la même adresse n'est jamais repris : la personne reçoit un nouveau compte (`alice2`). Un compte provisionné par SCIM
  est repris si son `externalId` est ce même identifiant.
- **Groupes** : lus dans `memberOf`, ou cherchés avec un filtre (`{dn}` = nom complet de la personne). Groupes imbriqués
  d'Active Directory : `(member:1.2.840.113556.1.4.1941:={dn})`. Une règle accepte le nom complet du groupe ou son nom court ;
  préfère le nom complet pour un rôle sensible. Rôle et équipes sont remis à jour à chaque connexion ; sorti du groupe, la
  personne revient au rôle par défaut. Jamais le rôle propriétaire.
- **Départ d'une personne** : retirée ou désactivée dans l'annuaire, elle ne peut plus se connecter, y compris avec une clé d'accès
  ou un mot de passe local (sauf un propriétaire : accès de secours). Une session déjà ouverte dure jusqu'à sa limite (réglable dans
  *Sécurité et réseau*) et une clé d'API reste valable : pour tout couper aussitôt, désactive aussi le compte dans Seydam, ou
  utilise SCIM. Si l'annuaire marque le compte comme désactivé, un nouvel essai de connexion coupe aussi sessions et clés.
- **Double authentification** : celle de Seydam s'applique aux comptes LDAP (l'annuaire ne vérifie que le mot de passe).
- **Connexion unique obligatoire** (OpenID Connect) : elle ne ferme pas la connexion LDAP, qui se désactive à part.
- **Tentatives** : mêmes limites que pour les comptes locaux. L'annuaire peut aussi verrouiller le compte de son côté.
- **Panne** : l'annuaire a 20 secondes au plus pour répondre ; les comptes Seydam continuent de fonctionner.
- **Secrets** : le mot de passe des personnes n'est ni enregistré ni journalisé. Celui du compte de lecture est dans
  `ldap-secrets.json` (droits restreints), jamais renvoyé, et à ressaisir si l'adresse ou le compte change.
- **Bibliothèque** : `ldap3` (LGPL v3), installée par pip avec les autres, chargée seulement si cette connexion sert.

## Provisionnement (SCIM 2.0)

Adresse : `https://<seydam>/scim/v2`. Authentification par **jeton porteur** créé dans *Réglages → Organisation →
Provisionnement* : affiché une seule fois, stocké haché (SHA-256), révocable ; ni session ni clé d'API ne donnent accès à
SCIM.

- `Users` et `Groups` : GET (liste avec `filter`, `startIndex`, `count`, `excludedAttributes`), GET d'un élément, POST,
  PUT, PATCH, DELETE. Filtres : `eq`, `ne`, `co`, `sw`, `ew`, `pr` reliés par `and`, dont
  `userName eq "…"`, `externalId eq "…"`, `emails[type eq "work"].value eq "…"`, `members[value eq "…"]`.
- `ServiceProviderConfig`, `ResourceTypes`, `Schemas`.
- `active=false` (PATCH ou PUT) : désactivation immédiate (sessions, clés d'API, réponses en cours). DELETE désactive le
  compte et le retire de SCIM (les données restent, un administrateur peut le réactiver).
- Particularités gérées : opérations `Replace`/`Add` en majuscule et booléens en chaîne (`"False"`) d'Entra ID, PATCH
  sans `path` d'Okta, chemins filtrés (`emails[type eq "work"].value`), extension *enterprise*.
- Un groupe SCIM devient une équipe Seydam (source « scim ») ; les comptes provisionnés reçoivent le rôle choisi dans
  l'écran (membre par défaut) et se connectent ensuite par l'annuaire (OIDC) : le compte est retrouvé par son identifiant
  ou son adresse, sans doublon.

### Entra ID

Application d'entreprise → **Provisionnement** → mode *Automatique* ; *URL du locataire* : `https://<seydam>/scim/v2` ;
*Jeton secret* : le jeton Seydam → *Tester la connexion*. Mappage : `userPrincipalName` → `userName`. Activer le
provisionnement des groupes si besoin.

### Okta

Application → *General* → activer **SCIM provisioning** ; *SCIM connector base URL* : `https://<seydam>/scim/v2` ;
*Unique identifier field* : `userName` ; actions : Push New Users, Push Profile Updates, Push Groups ; authentification
**HTTP Header** avec le jeton. Onglet *To App* : cocher Create / Update / Deactivate Users.

## Journal d'audit

`logs/audit.log` (une ligne JSON par évènement) : connexions et échecs, comptes, rôles, permissions, équipes, rôles
personnalisés, connexion unique, provisionnement, choix de modèles, migration. Filtres par type, compte, période et
texte ; export CSV (protégé contre l'injection de formules dans un tableur) ou JSON
(`GET /api/auth/admin/audit/search?format=csv|download`). Ni mot de passe, ni jeton, ni secret n'y sont écrits.

## Sécurité

- Une seule fonction de décision (`auth.can`) ; table des routes protégées dans `seydam/auth_web.py`.
- Jetons SCIM hachés ; secret OIDC séparé, jamais renvoyé ; les jetons d'identité ne sont pas conservés.
- Connexion unique : PKCE, `state` à usage unique lié au navigateur, `nonce`, liste blanche d'algorithmes, clés RSA ≥ 2048
  bits, rafraîchissement JWKS limité (une fois par minute) en cas de clé inconnue, redirection finale limitée aux chemins
  locaux.
- Désactivation = coupure immédiate (sessions, clés d'API, tâches).

## Phase 2 (prévue, non faite)

- **Seydam fournisseur d'identité** : connexion unique vers les applications internes branchées sur le relais `/v1`.
- **Synchronisation LDAP / Active Directory** en arrière-plan, pour les entreprises sans SCIM (la connexion LDAP existe déjà).
