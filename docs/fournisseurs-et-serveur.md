# Fournisseurs de modèles et mode serveur

Seydam parle à tous ses modèles avec la même **API compatible OpenAI** (`/v1/chat/completions`, flux SSE, appels d'outils).
Seuls changent l'adresse, la clé et le nom du modèle. On peut donc mélanger :

| Fournisseur | Où tourne le modèle | Par défaut |
|---|---|---|
| **Moteur local** | llama.cpp sur la machine qui fait tourner Seydam, lié à `127.0.0.1` | toujours disponible |
| **Serveur de l'entreprise** | tout serveur compatible OpenAI du réseau (vLLM, SGLang, TGI, llama.cpp server, LM Studio, Ollama…) | à ajouter |
| **API externe** | fournisseur commercial compatible OpenAI, hors de l'entreprise | **refusée** tant qu'un administrateur ne l'autorise pas |

## 1. Installer Seydam sur un serveur d'entreprise

```sh
git clone … seydam-ai && cd seydam-ai
./install.sh --no-setup          # Linux / macOS (Windows : .\install.ps1)
seydam setup                     # facultatif : seulement si le serveur doit aussi faire tourner des modèles locaux
seydam compte --admin admin      # premier compte administrateur (mot de passe demandé, ou SEYDAM_ADMIN_PASSWORD)
```

Sans `seydam setup`, Seydam fonctionne uniquement avec des serveurs distants : il suffit d'en ajouter un (section 2).

Le premier compte peut aussi se créer dans le navigateur, **depuis la machine elle-même** (Réglages → Compte) ou à travers
un tunnel SSH : `ssh -L 8090:127.0.0.1:8090 serveur`, puis http://127.0.0.1:8090 sur ton poste.

Ensuite, invite les employés (Réglages → Compte, liens d'invitation) ; chacun peut créer une clé d'API
personnelle pour `seydam code --server https://seydam.entreprise.fr` ou pour d'autres applications (`/v1`).

## 2. Brancher un serveur de modèles

### vLLM

```sh
vllm serve Qwen/Qwen3-32B --host 0.0.0.0 --port 8000 --api-key "$CLE_VLLM" --enable-auto-tool-choice --tool-call-parser hermes
```

`--enable-auto-tool-choice` et l'analyseur d'appels d'outils adapté au modèle sont nécessaires pour que l'Atelier, le Studio
et Seydam Code puissent agir (écrire des fichiers, lancer des commandes).

### llama.cpp server

```sh
llama-server -m modele.gguf --host 0.0.0.0 --port 8080 --api-key "$CLE_LLAMA" --jinja -c 32768
```

`--jinja` active les appels d'outils. `-c` fixe le contexte : Seydam le lit dans `/v1/models`.

### Ollama

Ollama expose l'API compatible sur `http://hote:11434/v1` (sans clé par défaut : à réserver à un réseau privé).

### Ajouter le serveur dans Seydam

- Interface : **Réglages → Fournisseurs de modèles → Serveur de l'entreprise** : nom, adresse (`http://serveur-gpu:8000/v1`),
  clé facultative, **Ajouter et tester**.
- Ligne de commande (la clé est lue dans une variable d'environnement, jamais passée en argument) :

```sh
CLE_VLLM=… seydam fournisseurs http://serveur-gpu:8000/v1 --nom "GPU du service" --cle-env CLE_VLLM
seydam fournisseurs                      # liste, état, vitesses mesurées
seydam fournisseurs --retirer gpu-du-service
seydam fournisseurs --choix-auto gpu-du-service=oui   # le choix automatique peut retenir ses modèles
```

Seydam lit la liste des modèles (`GET /v1/models`) et leur contexte quand le serveur l'annonce. Les modèles d'embeddings, de
reconnaissance vocale ou de reclassement sont écartés par défaut. Pour chaque modèle on choisit s'il est proposé et ses
**rôles** (généraliste, code, raisonnement, vision). Par défaut, un modèle distant ne sert que si on le choisit à la main
(menu des modèles, rôles) : le **choix automatique** (modèle par défaut, rôles, routeur, repli) ne retient les modèles d'un
serveur que si un administrateur l'active (interrupteur **Choix automatique** du serveur, ou `--choix-auto ID=oui`). Il les
compare alors aux modèles locaux grâce à une courte mesure faite depuis Seydam (délai avant le premier mot, tokens par
seconde) : aucun GPU local n'est sollicité.

Tant qu'aucune API externe n'est autorisée et qu'aucun modèle distant hors de cette machine n'est utilisable, l'interface
affiche « 100 % local ». Sinon elle indique à quels serveurs les conversations sont envoyées ; la page de connexion n'affiche
qu'une mention générique (jamais le nom ni l'adresse des serveurs).

Un modèle distant porte l'identifiant `@<serveur>/<modèle>`. Le relais `/v1` de Seydam le transmet au bon serveur, avec sa
clé : les applications de l'entreprise n'ont besoin que de l'adresse de Seydam et d'une clé d'API personnelle.

### API externes

Désactivées par défaut. Un administrateur les autorise (case **Autoriser les API externes**, ou
`seydam fournisseurs --externes oui`) en connaissance de cause : le contenu des conversations qui utilisent ces modèles
quitte l'entreprise. HTTPS obligatoire. Seydam ne les mesure jamais automatiquement (chaque requête peut être facturée)
et ne leur envoie pas les paramètres propres à llama.cpp. Les retirer de la politique les rend aussitôt inutilisables.

### Clés et journaux

Les clés sont rangées dans `providers-secrets.json` (droits restreints au compte), jamais renvoyées à l'interface
(« •••• ») et retirées des messages d'erreur et des journaux. L'ajout, le retrait et le changement de politique sont notés
dans le journal d'audit (sans secret).

### Pannes et repli

Délais courts (connexion 5 s), deux essais au plus, puis message clair (« Serveur de modèles injoignable : … »). Si le
serveur tombe avant le début de la réponse, Seydam bascule sur un autre modèle disponible : le modèle local resté chargé
d'abord, puis les modèles d'autres serveurs permis au choix automatique, puis le modèle local par défaut. Au démarrage, même repli si le modèle choisi
est sur un serveur injoignable.

## 3. Mode serveur et sécurité réseau

Par défaut, `seydam serve` n'écoute que sur **127.0.0.1** : seul l'ordinateur lui-même y accède, avec connexion
automatique. Le moteur llama.cpp local est **toujours** lié à 127.0.0.1 (port 8091), quel que soit le mode.

Pour ouvrir Seydam à plusieurs employés, deux façons :

### a) Seydam en HTTPS directement

```sh
seydam serve --host 0.0.0.0 --no-browser       # ou --lan
```

- Seydam **refuse de démarrer** tant qu'aucun compte administrateur n'existe.
- Connexion obligatoire (mot de passe, double authentification, clés d'accès selon la politique), protection CSRF,
  en-têtes de sécurité.
- HTTPS obligatoire : par défaut un certificat **auto-signé** (chaque navigateur demande de l'accepter, et
  `seydam code` exige `SEYDAM_CA=chemin/cert.pem`). En entreprise, dépose plutôt un vrai certificat :
  `<dossier Seydam>/tls/cert.pem` et `tls/key.pem` (certificat de l'autorité interne ou public).

### b) Derrière un proxy inverse (recommandé)

Le proxy (nginx, Caddy, Traefik…) porte le certificat de l'entreprise et transmet à Seydam, qui reste sur 127.0.0.1 :

```sh
seydam serve --proxy --no-browser
```

En mode `--proxy`, la connexion automatique est **coupée** (toutes les requêtes du proxy arrivent de 127.0.0.1), l'adresse
réelle du client et le schéma HTTPS sont lus dans `X-Forwarded-For` / `X-Forwarded-Proto` (proxys de confiance : 127.0.0.1,
réglable par `server.trustedProxies` dans `state.json`), et le démarrage est refusé sans compte administrateur.

Exemple nginx :

```nginx
server {
    listen 443 ssl;
    server_name seydam.entreprise.fr;
    ssl_certificate     /etc/ssl/seydam.crt;
    ssl_certificate_key /etc/ssl/seydam.key;
    client_max_body_size 64m;
    location / {
        proxy_pass http://127.0.0.1:8090;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade $http_upgrade;       # terminal intégré (WebSocket)
        proxy_set_header Connection "upgrade";
        proxy_buffering off;                          # réponses en flux
        proxy_read_timeout 3600s;
    }
}
```

Exemple Caddy : `seydam.entreprise.fr { reverse_proxy 127.0.0.1:8090 { flush_interval -1 } }`.

### Recommandations

- Garde les serveurs de modèles (vLLM, llama.cpp…) sur un réseau privé, avec une clé d'API, et pare-feu ouvert seulement
  pour la machine Seydam.
- Le terminal, l'Atelier et le Studio agissent **sur la machine qui fait tourner Seydam** : ils sont réservés aux
  administrateurs, sauf si la politique les ouvre aux membres. Sur un serveur partagé, laisse ce réglage fermé.
- Les réglages des fournisseurs sont réservés aux administrateurs.
