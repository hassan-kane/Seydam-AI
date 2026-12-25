"""Codes stables pour les messages du serveur montrés à l'utilisateur (erreurs HTTP, statuts, tâches longues).

Les messages restent écrits en français à l'endroit où ils sont levés ; ce module les reconnaît et ajoute à la réponse
JSON un `code` stable (et les `vars` d'un message à trous), que l'interface traduit avec la clé « error.<code> »
de seydam/ui/locales/*.json. Une réponse sans code reste affichée telle quelle (en français).

Ajouter un message : une ligne dans MESSAGES (gabarit identique au texte levé, {nom} pour une partie variable),
puis `python tests/i18n_tool.py sync` et la traduction dans chaque langue (tests/test_i18n.py le vérifie).
"""
from __future__ import annotations

import re

from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

MESSAGES: dict[str, str] = {
    # ── comptes et connexion (auth.py, auth_web.py) ──
    "auth.login_required": "Connexion requise.",
    "auth.2fa_required": "La politique impose la double authentification : active-la dans Réglages → Compte.",
    "auth.2fa_policy": "La politique impose la double authentification pour ton compte.",
    "auth.admin_only": "Réservé aux administrateurs.",
    "auth.no_host_access": "Ton compte n'a pas accès à la machine hôte (terminal, Atelier, Studio). Demande-le à un administrateur.",
    "auth.project_not_shared": "Ce projet n'est pas partagé avec toi.",
    "auth.project_read_only": "Lecture seule : ce projet est partagé avec toi en lecture, ou ton compte n'a pas accès à la machine hôte.",
    "auth.conv_read_only": "Conversation en lecture seule.",
    "auth.host_refused": "Hôte non autorisé.",
    "auth.too_large": "Requête trop volumineuse (64 Mo max).",
    "auth.origin_refused": "Origine refusée.",
    "auth.create_admin_first": "Crée d'abord ton compte administrateur (Réglages → Compte).",
    "auth.admin_exists": "Le compte administrateur existe déjà.",
    "auth.first_account_local": "Le premier compte se crée depuis l'ordinateur qui fait tourner Seydam.",
    "auth.invite_invalid": "Lien d'invitation invalide ou expiré.",
    "auth.invite_only": "Inscription sur invitation uniquement.",
    "auth.bad_username": "Identifiant : 2 à 32 caractères, lettres minuscules, chiffres, point, tiret ou souligné.",
    "auth.unknown_role": "Rôle inconnu.",
    "auth.username_taken": "Cet identifiant est déjà pris.",
    "auth.account_not_found": "Compte introuvable.",
    "auth.wrong_current_password": "Mot de passe actuel incorrect.",
    "auth.last_admin": "Impossible : c'est le dernier administrateur.",
    "auth.cannot_disable": "Impossible de désactiver ce compte (dernier administrateur ou ton propre compte).",
    "auth.last_owner": "Impossible : c'est le dernier propriétaire. Nomme d'abord un autre propriétaire.",
    "auth.cannot_disable_owner": "Impossible de désactiver ce compte (dernier propriétaire ou ton propre compte).",
    "auth.owner_only_role": "Seul un propriétaire peut modifier le rôle d'un propriétaire.",
    "auth.owner_only_disable": "Seul un propriétaire peut désactiver un propriétaire.",
    "auth.owner_only_name": "Seul un propriétaire peut nommer un propriétaire.",
    "auth.permission": "Ton compte n'a pas la permission « {perm} ». Demande-la à un administrateur.",
    "auth.ip_throttled": "Trop de tentatives depuis cette adresse. Réessaie dans quelques minutes.",
    "auth.bad_credentials": "Identifiant ou mot de passe incorrect.",
    "auth.account_disabled": "Ce compte est désactivé.",
    "auth.pending_expired": "Session de connexion expirée : recommence.",
    "auth.pending_too_many": "Trop d'essais : recommence la connexion.",
    "auth.bad_code": "Code incorrect.",
    "auth.scan_qr_first": "Commence par scanner le QR code.",
    "auth.bad_totp": "Code incorrect : vérifie l'heure de ton téléphone et réessaie.",
    "auth.wrong_password": "Mot de passe incorrect.",
    "auth.enroll_timeout": "Délai dépassé : recommence l'enrôlement.",
    "auth.enroll_refused": "Enrôlement refusé : {reason}",
    "auth.passkey_timeout": "Délai dépassé : recommence.",
    "auth.passkey_unknown": "Clé d'accès inconnue ou compte désactivé.",
    "auth.passkey_refused": "Clé d'accès refusée.",
    "auth.passkey_not_found": "Clé d'accès introuvable.",
    "auth.bad_lang": "Langue inconnue.",
    # ── dossiers de travail (workspace.py) ──
    "workspace.none": "Aucun dossier choisi.",
    "workspace.not_found": "Dossier introuvable : {path}",
    "workspace.not_dir": "Ce chemin n'est pas un dossier.",
    "workspace.drive_root": "Choisis un dossier précis, pas la racine d'un disque.",
    "workspace.home": "Choisis un sous-dossier précis plutôt que tout ton dossier personnel.",
    "workspace.system": "Dossier système : choisis un dossier de projet ou de documents.",
    "workspace.internal": "Le dossier interne de Seydam AI ne peut pas servir de dossier de travail.",
    "workspace.change_not_found": "Modification introuvable.",
    "workspace.change_not_found2": "modification introuvable",
    "workspace.no_folder": "conversation sans dossier de travail",
    "studio.not_project": "Ce dossier n'est pas un projet du Studio.",
    # ── envoi de fichiers ──
    "upload.too_large": "Fichier trop volumineux (50 Mo max).",
    "upload.unsupported": "Format non pris en charge, ou fichier abîmé (formats lus : PDF, Word, Excel, PowerPoint, OpenDocument, RTF, texte et code).",
    "upload.bad_sheet": "Classeur illisible (fichier abîmé ou protégé par un mot de passe).",
    # ── moteur, tâches ──
    "model.not_ready": "Le modèle n'est pas prêt.",
    "model.not_installed": "modèle non installé",
    "approval.expired": "demande expirée",
    "schedule.not_found": "tâche introuvable",
    "schedule.stopped": "planificateur arrêté",
    # ── réponses en arrière-plan (taches.py) ──
    "task.conv_busy": "Une réponse est déjà en cours dans cette conversation.",
    "queue.owner_only": "Seule la personne qui a lancé cette réponse peut lui écrire pendant qu'elle travaille.",
    "queue.already_read": "Ce message a déjà été lu.",
    "queue.full": "Trop de messages en attente ({n} au plus).",
    "task.too_many": "Trop de réponses en cours ({n} au plus) : attends qu'une se termine ou arrête-en une.",
    "task.model_busy": "Des réponses en cours utilisent le modèle chargé : attends qu'elles se terminent, ou arrête-les.",
    "task.not_found": "Tâche introuvable ou terminée depuis longtemps.",
    # ── statuts et tâches longues (/api/status : noticeCode, jobs[].labelCode) ──
    "status.unified_memory": "Ce modèle dépasse la mémoire graphique : il déborde dans la mémoire du PC, les réponses seront plus lentes. "
                             "Un modèle plus petit ou une quantification plus légère serait plus rapide.",
    "job.download": "Téléchargement de {name}",
    "job.tune": "Optimisation mesurée (rechargements successifs)",
    "job.embedder": "Modèle d'embeddings (330 Mo)",
    "job.voice": "Dictée locale (whisper.cpp)",
    "feature.off": "Cette fonction est désactivée (Réglages → Fonctions).",
    "workspace.already": "Ce dossier est déjà ouvert, ou contenu dans un dossier ouvert.",
    "workspace.too_many": "Trop de dossiers ouverts : ferme-en un d'abord.",
    "voice.gpu_small": "Cette voix demande une carte graphique d'au moins 8 Go.",
    "voice.gpu_engine": "Cette voix demande le moteur local, avec carte graphique : installe un modèle local d'abord.",
    "voice.gpu_update": "Mets à jour le moteur local pour utiliser cette voix.",
    "voice.gpu_busy": "La mémoire de la carte graphique est occupée par le modèle local : la voix arabe reprendra quand elle sera libre.",
    "voice.gpu_failed": "La voix arabe n'a pas pu démarrer.",
    "voice.gpu_mute": "La voix arabe n'a pas répondu.",
    "job.measure": "Mesure de vitesse",
    "job.measured": "{tps} tok/s mesurés",
    "job.engine": "Mise à jour du moteur llama.cpp",
    "job.engine_done": "Moteur mis à jour : llama.cpp {build}",
    "job.engine_current": "Moteur déjà à jour ({build})",
    "job.engine_mode": "Changement de moteur",
    "job.engine_native": "Moteur natif actif",
    "job.engine_wsl": "Moteur WSL actif",
    "job.engine_mode_same": "Moteur inchangé",
    "job.migrate": "Modèles de WSL vers le disque Windows",
    "job.migrate_done": "{n} fichier(s) copié(s) sur le disque Windows",
    "job.migrate_kept": "Modèles gardés dans WSL",
    # ── Hugging Face (explorateur et veille) ──
    "hub.bad_repo": "nom de dépôt invalide (attendu : organisation/modèle)",
    "hub.not_found": "dépôt introuvable sur Hugging Face",
    "hub.no_gguf": "aucun fichier GGUF exploitable dans ce dépôt",
    "hub.no_disk": "espace disque insuffisant",
    "hub.quant_missing": "{quant} indisponible dans {repo}. Disponibles : {list}",
    "hub.unreachable": "Hugging Face injoignable : {error}",
    "knowledge.no_space": "Pas assez de place sur le disque : {besoin} Go nécessaires, {libre} Go libres.",
    "knowledge.sciences_done": "Ces sources sont déjà installées.",
    "knowledge.sciences_running": "Une installation est déjà en cours : attends qu'elle se termine ou mets-la en pause.",
    "knowledge.sciences_job": "Connaissances scientifiques",
    "model.roles_required": "au moins un rôle : general, code, reasoning ou vision",
    # ── fournisseurs de modèles distants (providers.py) ──
    "provider.bad_url": "Adresse invalide : http(s)://hôte[:port][/v1] attendu.",
    "provider.credentials_in_url": "Ne mets pas d'identifiants dans l'adresse : utilise le champ « clé d'API ».",
    "provider.https_required": "Une API externe doit être jointe en HTTPS.",
    "provider.external_disabled": "Les API externes sont désactivées. Un administrateur peut les autoriser (Réglages → Fournisseurs de modèles).",
    "provider.bad_kind": "Sorte de fournisseur inconnue.",
    "provider.not_found": "Fournisseur introuvable.",
    "provider.key_refused": "Clé d'API refusée par {name} (HTTP {status}).",
    "provider.http_error": "Le serveur de modèles {name} a répondu HTTP {status} : {error}",
    "provider.unreachable": "Serveur de modèles injoignable : {name} ({error})",
    "provider.quota": "Quota dépassé chez {name} pour ce modèle : choisis-en un autre ou réessaie plus tard.",
    "provider.model_gone": "Ce modèle n'est plus proposé par {name}.",
    "provider.busy": "Ce modèle est saturé chez {name} en ce moment.",
    # ── création d'images (images.py) ──
    "images.no_system": "La création d'images n'existe pas encore pour ce système.",
    "images.no_ram": "La création d'images demande au moins 12 Go de mémoire.",
    "images.not_installed": "La création d'images n'est pas installée.",
    "images.blocked": "Le système a refusé de lancer le moteur d'images.",
    "images.no_start": "Le moteur d'images n'a pas pu démarrer.",
    "images.incomplete": "Le moteur d'images téléchargé est incomplet : réessaie.",
    "images.refused": "Le moteur d'images a refusé la demande.",
    "images.stopped": "Le moteur d'images s'est arrêté pendant la création : réessaie.",
    "images.failed": "L'image n'a pas pu être créée (mémoire insuffisante, ou demande refusée par le moteur).",
    "images.cancelled": "Création annulée.",
    "cours.absent": "Ce cours n'existe pas.",
    "cours.lecon": "Cette leçon n'existe pas.",
    "cours.exercice": "Cet exercice n'existe pas.",
    "cours.reponse": "Écris d'abord ta réponse.",
    "odf.abime": "Document illisible : le fichier est abîmé ou n'est pas un document {ext}.",
    "odf.mot_de_passe": "Ce document est protégé par un mot de passe : enlève-le, puis rouvre-le.",
    "cours.notion": "Notion introuvable.",
    "voix.seance": "Séance introuvable.",
    "examen.lecons": "Termine d'abord toutes les leçons du cours.",
    "examen.reussi": "Tu as déjà réussi cet examen.",
    "examen.ouvert": "Un examen est déjà ouvert pour ce cours.",
    "examen.attente": "Relis d'abord ce qui est à revoir : le prochain essai s'ouvre dix minutes après le dernier.",
    "examen.pret": "L'examen n'est pas prêt.",
    "examen.deja": "Tu passes déjà un examen.",
    "examen.proprietaire": "Seule la personne à qui appartient ce cours peut passer l'examen.",
    "examen.modele": "Aucun modèle n'est prêt pour préparer l'examen.",
    "examen.permis": "Ce modèle n'est pas permis pour cette conversation : choisis-en un autre.",
    "examen.pendant": "Tu passes un examen : Seydam répondra de nouveau quand il sera terminé.",
    # ── Machines reliées (machines.py) ──
    "machine.pret_inactif": "Active d'abord le prêt de cette machine.",
    "machine.reseau": "Ouvre d'abord Seydam à ton réseau (Réglages → Comptes → Réseau), puis redémarre-le.",
    "machine.plus_pretee": "Cette machine n'est plus prêtée. Relie-la de nouveau avec un code.",
    "machine.code_refuse": "Code refusé ou expiré. Demande un nouveau code sur l'autre machine.",
    "machine.code_forme": "Le code compte huit caractères, par exemple ABCD-2345.",
    "machine.adresse": "Adresse illisible. Recopie celle affichée sur l'autre machine, par exemple 192.168.1.20:8090.",
    "machine.introuvable_adresse": "Machine introuvable à cette adresse. Vérifie qu'elle est allumée et sur le même réseau.",
    "machine.internet": "Cette adresse est sur Internet. Le prêt se fait seulement entre machines d'un même réseau privé.",
    "machine.muette": "La machine ne répond pas à cette adresse. Vérifie l'adresse, le port et son pare-feu.",
    "machine.pas_seydam": "Cette adresse ne répond pas comme un Seydam à jour.",
    "machine.identite": "L'identité de l'autre machine n'est pas prouvée : liaison refusée. Quelque chose s'interpose peut-être sur le réseau.",
    "machine.elle_meme": "C'est cette machine elle-même : donne l'adresse de l'autre.",
    "machine.introuvable": "Machine introuvable.",
    "machine.occupee": "Cette machine est occupée.",
    # ── Git (depot.py) ──
    "git.lent": "Git met trop de temps à répondre : vérifie ta connexion, puis réessaie.",
    "git.retard": "Le dépôt distant a des commits que tu n'as pas encore : récupère-les d'abord.",
    "git.acces": "Le dépôt distant refuse l'accès : connecte Git une fois avec « git push » dans le terminal, puis réessaie.",
    "git.injoignable": "Le dépôt distant est injoignable : vérifie ta connexion.",
    "git.nom": "Ce nom de branche n'est pas valable : lettres, chiffres, tirets et « / », sans espace.",
    "git.a_valider": "Des modifications non validées seraient perdues : fais d'abord un commit.",
    "git.existe": "Cette branche existe déjà.",
    "git.diverge": "Ta branche et le dépôt distant ont avancé chacun de leur côté : demande à Seydam de les fusionner, puis relis le résultat.",
    "git.sans_distant": "Ce dépôt n'a pas encore d'adresse distante : crée-le sur ta forge, puis lance « git remote add origin <adresse> ».",
    "git.sans_branche": "Tu n'es sur aucune branche : choisis-en une ou crée-la d'abord.",
    "git.forge": "Seydam ne reconnaît pas la forge de ce dépôt : envoie ta branche, puis ouvre la demande sur son site.",
    "git.pr_branche": "Crée d'abord une branche pour ce travail : une demande de fusion part d'une branche vers la principale.",
    "git.pr_titre": "Donne un titre à la demande.",
    "git.pr_vide": "Cette branche n'apporte encore aucun commit.",
    "git.conflit": "Des fichiers sont en conflit : règle-les avant le commit.",
    "git.modele": "Aucun modèle n'est prêt : choisis-en un, puis réessaie.",
    "git.silence": "Le modèle n'a pas répondu : réessaie dans un instant.",
    "labo.impossible": "Le laboratoire n'existe pas encore pour ce type d'ordinateur.",
    "labo.langue": "Ce langage n'est pas dans le laboratoire.",
    "labo.vide": "Écris d'abord quelque chose à exécuter.",
    "labo.volume": "Cet essai est trop volumineux pour le laboratoire.",
    "labo.absent": "Ce langage n'est pas encore installé dans le laboratoire.",
    "labo.occupe": "Le laboratoire fait déjà deux essais : réessaie dans un instant.",
    "labo.r": "R n'a pas pu être préparé : réessaie après une mise à jour de Seydam.",
    "labo.fichier": "Fichier illisible.",
    "images.describe": "Décris l'image à créer.",
    "images.too_big": "Image trop grande.",
    "images.unreadable": "Image illisible.",
    "images.not_found": "Image introuvable.",
    "images.job_not_found": "Création introuvable.",
    "images.busy": "Trois créations sont déjà en cours : attends la fin de l'une d'elles.",
    "images.job": "Création d'images",
    "images.video_failed": "La vidéo n'a pas pu être créée (mémoire insuffisante, ou demande refusée par le moteur).",
    "images.video_describe": "Décris la vidéo à créer.",
    "images.video_missing": "La création de vidéos n'est pas installée.",
    "images.no_edit": "Ce modèle ne sait pas retoucher une image : choisis-en un autre.",
    "images.engine_busy": "Le moteur local sert une autre réponse : réessaie dans un instant, ou choisis le modèle déjà chargé.",
    "images.writer_failed": "Ce modèle n'a pas pu démarrer : choisis-en un autre.",
    # ── montage vidéo (video.py) ──
    "video.install_yourself": "Installe ffmpeg sur cet ordinateur, puis rouvre cette page.",
    "video.incomplete": "L'outil vidéo téléchargé est incomplet : réessaie.",
    "video.no_answer": "L'outil vidéo n'a pas répondu.",
    "video.unreadable": "Ce fichier n'a pas pu être lu comme une vidéo, une image ou un son.",
    "video.cancelled": "Travail annulé.",
    "video.stopped": "L'outil vidéo s'est arrêté pendant le travail.",
    "video.not_found": "Montage introuvable.",
    "video.too_many_files": "Ce montage contient déjà 60 fichiers.",
    "video.cannot_encode": "Cette version de ffmpeg ne sait pas enregistrer de vidéo.",
    "video.empty": "Ajoute au moins une vidéo ou une photo.",
    "video.no_text": "Cette version de ffmpeg ne sait pas écrire de texte : retire les titres et les sous-titres, ou installe une version complète.",
    "video.no_sound": "Ce fichier n'a pas de son.",
    "video.choose_plan": "Choisis un clip vidéo.",
    "video.only_silence": "Aucune parole ni aucun son dans ce clip.",
    "video.too_many_jobs": "Trop de travaux en cours : attends la fin de l'un d'eux.",
    "video.bad_answer": "Le modèle n'a pas donné de montage utilisable : reformule, ou choisis un modèle plus capable.",
    "video.model_silent": "Le modèle n'a pas répondu : réessaie dans un instant.",
    "video.job_not_found": "Travail introuvable.",
    "video.not_installed": "L'outil vidéo n'est pas installé.",
    "video.too_large": "Fichier trop volumineux (8 Go max).",
    "video.disk_full": "Plus assez de place sur le disque.",
    "video.media_not_found": "Média introuvable.",
    "video.say_what": "Dis ce qu'il faut changer.",
    "video.no_model": "Aucun modèle n'est prêt : choisis-en un, puis réessaie.",
    "video.exporting": "Cette vidéo est déjà en cours d'export.",
    "video.not_exported": "Cette vidéo n'a pas encore été exportée.",
    "video.job": "Montage vidéo",
    "assistant.silence": "Je n'ai rien entendu.",
    "connecteur.unknown": "Ce connecteur n'existe pas.",
    "connecteur.insecure": "Le service a donné une adresse non sécurisée : connexion refusée.",
    "connecteur.unreachable": "Ce service ne répond pas : réessaie dans un instant.",
    "connecteur.weak": "Ce service n'offre pas une connexion assez sûre pour Seydam.",
    "connecteur.no_registration": "Ce service n'accepte pas l'inscription automatique de Seydam.",
    "connecteur.refused": "Ce service a refusé d'enregistrer Seydam : il n'accepte peut-être que certaines applications.",
    "connecteur.needs_key": "Ce service se relie avec une clé personnelle.",
    "connecteur.no_key": "Ce service se relie avec ton compte, sans clé.",
    "connecteur.bad_key": "Cette clé n'a pas la bonne forme.",
    "connecteur.again": "Relie de nouveau ce compte dans les connecteurs.",
    "connecteur.not_linked": "Ce compte n'est pas relié.",
    "progres.gone": "Cette proposition n'existe plus.",
    "progres.unreadable": "Le modèle n'a pas rendu de proposition lisible : réessaie, ou choisis un modèle plus capable.",
    "progres.skill_gone": "La compétence à améliorer n'existe plus.",
    "progres.no_answer": "Le modèle n'a pas répondu pendant l'essai : réessaie dans un instant.",
    "progres.no_verdict": "Le modèle n'a pas su juger les réponses : réessaie, ou choisis un modèle plus capable.",
    "progres.answered": "Cette proposition a déjà reçu une réponse.",
    "progres.try_first": "Essaie d'abord cette proposition : elle ne s'applique qu'après un essai.",
    "progres.worse": "L'essai a dégradé une réponse : cette proposition ne peut pas être appliquée.",
    "progres.changed": "Cette compétence a changé depuis la proposition : relance une recherche.",
    "progres.not_applied": "Cette proposition n'est pas appliquée.",
    "progres.edited": "Tu as modifié cette compétence depuis : change-la ou supprime-la dans l'onglet Compétences.",
    "progres.searching": "Une recherche est déjà en cours.",
    "progres.nothing": "Aucune nouvelle correction à étudier : corrige une réponse, puis reviens.",
    "progres.trying": "Un essai est déjà en cours.",
    "provider.no_models": "Aucun modèle annoncé par {name} (/v1/models).",
    # ── gouvernance de la donnée (gouvernance.py, gouvernance_web.py) ──
    "gouv.refused_external": "Règle de gouvernance : les données « {label} » ne sortent jamais vers une API externe ({name}). Choisis un modèle local ou un serveur de l'entreprise.",
    "gouv.refused_local": "Règle de gouvernance : les données « {label} » ne quittent pas cette machine ({name}). Choisis un modèle local.",
    "gouv.unknown_label": "Étiquette inconnue : public, interne, confidentiel ou secret.",
    "gouv.label_below_team": "Étiquette plus basse que celle imposée à ton équipe : demande à un responsable de la gouvernance.",
    "gouv.lower_needs_admin": "Seul un responsable de la gouvernance peut baisser une étiquette.",
    "gouv.relay_label": "Étiquette inconnue ou plus basse que celle imposée à ton équipe.",
    "gouv.bad_retention": "Durée de conservation invalide (nombre de jours).",
    "gouv.bad_rule": "Règle de sortie inconnue : local, serveur ou externe.",
    "gouv.bad_mask": "Masquage inconnu : non, externe ou distant.",
    "gouv.incoherent": "Incohérent : « {b} » ne peut pas sortir plus loin que « {a} ».",
    "gouv.masked": "Données sensibles masquées avant l'envoi au modèle distant : {n}.",
    "gouv.collection_not_found": "Collection introuvable.",
    # ── pilotage (pilotage.py) ──
    "quota.tokens": "Quota de jetons atteint pour aujourd'hui ({used} / {limit}). Demande à un administrateur de l'augmenter.",
    "quota.budget": "Budget du mois atteint ({used} / {limit} {cur}). Demande à un administrateur de l'augmenter.",
    "pilot.bad_value": "Valeur invalide : {name}.",
    # ── Sentinelle (sentinelle_web.py) ──
    "sentinelle.consent": "Lance l'analyse en confirmant la liste de ce qui sera lu.",
    "sentinelle.no_category": "Choisis au moins une catégorie.",
    "sentinelle.busy": "Une analyse Sentinelle est déjà en cours.",
    "sentinelle.not_found": "Rapport introuvable.",
    "sentinelle.refused": "Autorisation refusée : rien n'a été changé.",
    "sentinelle.no_elevation": "Ce système ne permet pas à Seydam de demander l'autorisation. Copie la commande et lance-la toi-même.",
    "sentinelle.timeout": "Pas de réponse à temps. La correction a peut-être eu lieu : relance une vérification.",
    "sentinelle.failed": "La correction a échoué. Elle est peut-être bloquée par un réglage de ton organisation.",
    "sentinelle.no_api_key": "Une clé d'API ne peut pas modifier la machine : utilise l'interface de Seydam.",
    "sentinelle.local_only": "Va sur l'ordinateur qui fait tourner Seydam : c'est lui qui affichera la demande d'autorisation.",
    "sentinelle.stale": "La situation a changé depuis l'affichage : actualise Sentinelle.",
    "sentinelle.no_fix": "Sentinelle ne sait pas corriger ce point elle-même.",
    "sentinelle.confirm_change": "Relis la modification proposée, puis confirme-la.",
    "sentinelle.no_undo": "Cette correction ne peut plus être annulée d'ici.",
    "sentinelle.check_first": "Lance d'abord une vérification : la surveillance relira les mêmes informations.",
    "sentinelle.confirm_watch": "Confirme ce que la surveillance va relire.",
    "sentinelle.no_settings": "Impossible d'ouvrir ce réglage.",
    # ── éditeur de code (ide.py, et workspace.py pour les fichiers) ──
    "ide.no_editor": "Éditeur non détecté sur cette machine.",
    "ide.path_chars": "Ce chemin contient des caractères spéciaux (& | < > ^ % ! \") : ouvre le dossier sans le fichier.",
    "ide.internal": "Dossier géré par Git ou par Seydam : modification refusée depuis l'éditeur.",
    "ide.is_dir": "C'est un dossier.",
    "ide.too_big": "Fichier trop gros pour l'éditeur ({size} Mo).",
    "ide.exists": "Existe déjà : {path}",
    "ide.rename_root": "Impossible de renommer le dossier de travail lui-même.",
    "ide.delete_root": "Impossible de supprimer le dossier de travail lui-même.",
    "ide.empty_search": "Recherche vide.",
    "ide.bad_regex": "Expression régulière invalide : {detail}",
    "ide.bad_replace": "Remplacement invalide : {detail}",
    "ide.binary_diff": "Fichier binaire : pas de comparaison possible.",
    "ide.no_git": "Git n'est pas installé.",
    "ide.no_message": "Écris un message de commit.",
    "ide.git_identity": "Git ne connaît pas encore ton identité : dans le terminal, lance git config --global user.name \"Ton nom\" puis git config --global user.email \"toi@exemple.com\".",
    "ide.nothing_to_commit": "Commit impossible : rien à valider.",
    "ide.commit_failed": "Commit impossible : {detail}",
    "ide.no_content": "Contenu manquant.",
    "ide.outside": "Chemin hors du dossier de travail refusé : {path}",
    "ide.not_found": "Introuvable : {path}",
    "ide.target_exists": "La destination existe déjà : {path}",
    # ── mot de passe oublié (recuperation.py) ──
    "recover.local_only": "La récupération se fait sur l'ordinateur qui fait tourner Seydam.",
    "recover.expired": "Cette demande a expiré. Demande un nouveau code.",
    "recover.busy": "Une demande est déjà en cours : réponds à la fenêtre affichée sur l'ordinateur.",
    "recover.not_confirmed": "Identité non confirmée : aucun code n'a été affiché.",
    "recover.none": "Aucun compte de cet ordinateur n'a de mot de passe à récupérer.",
    "recover.no_screen": "Impossible d'afficher le code : cet ordinateur n'a pas d'écran disponible. Demande à l'administrateur un lien de réinitialisation.",
    # ── téléphone et autres appareils (telephone.py, workspace.py) ──
    "tel.expired": "Ce QR code a expiré ou a déjà servi. Affiche-en un nouveau sur l'ordinateur.",
    "direct.need_session": "Connecte-toi dans un navigateur pour suivre tes appareils.",
    "direct.gone": "Cet appareil n'est plus connecté à ton compte.",
    "direct.draft_too_long": "Brouillon trop long pour être envoyé à un autre appareil.",
    "direct.nothing": "Ouvre une conversation ou écris un message avant de continuer ailleurs.",
    "tel.need_session": "Connecte-toi dans un navigateur pour relier un téléphone.",
    "remote.folder_window": "Cette fenêtre s'ouvrirait sur l'ordinateur de Seydam. Choisis le dossier dans la liste.",
    "remote.editor": "L'éditeur s'ouvrirait sur l'ordinateur de Seydam, pas sur cet appareil.",
    "ws.no_read": "Seydam n'a pas le droit de lire ce dossier.",
    "server.network_needs_admin": "Accès réseau refusé : crée d'abord le compte administrateur (en local, Réglages → Compte, ou seydam compte --admin <nom>).",
    "job.installed": "{name} installé",  # en dernier : gabarit très large
}


def _pattern(t: str) -> re.Pattern:
    return re.compile("^" + re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", re.escape(t)) + "$", re.S)


_RX = [(c, _pattern(t)) for c, t in MESSAGES.items()]


def classify(msg) -> tuple[str | None, dict | None]:
    """(code, variables) du message s'il est connu, sinon (None, None)."""
    if not isinstance(msg, str) or not msg:
        return None, None
    for code, rx in _RX:
        m = rx.match(msg)
        if m:
            return code, (m.groupdict() or None)
    return None, None


def body(detail: str, **extra) -> dict:
    """Corps JSON d'une erreur : detail (français), code et vars si le message est connu ; un code fourni est gardé."""
    code, vs = classify(detail)
    out = {"detail": detail, **extra}
    if code:
        out.setdefault("code", code)
        if out["code"] != code:
            out["msgCode"] = code   # code historique conservé (ex. « login »), code de traduction à part
        if vs:
            out["vars"] = vs
    return out


async def _handler(request, exc: StarletteHTTPException):
    if isinstance(exc.detail, str):
        code, vs = classify(exc.detail)
        if code:
            return JSONResponse({"detail": exc.detail, "code": code, **({"vars": vs} if vs else {})}, exc.status_code,
                                headers=getattr(exc, "headers", None))
    return await http_exception_handler(request, exc)


def install(app) -> None:
    app.add_exception_handler(StarletteHTTPException, _handler)
