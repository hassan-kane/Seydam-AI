"""Réglages communs des tests."""
import os
import socket
import tempfile

# Jamais les données réelles : sans SEYDAM_HOME, seydam.config prendrait ~/.seydam-ai (comptes, état, journaux).
# Un test qui oublie d'isoler un fichier écrit donc dans un dossier jetable, pas dans l'instance de l'utilisateur.
if not os.environ.get("SEYDAM_HOME"):
    os.environ["SEYDAM_HOME"] = tempfile.mkdtemp(prefix="seydam-tests-")

# Les tests vérifient les textes français du terminal : la langue du système (LANG=en_US sur les machines de CI) ne doit pas jouer.
os.environ["SEYDAM_LANG"] = "fr"

# Faux serveurs des tests : http.server cherche le nom complet de la machine à l'ouverture, jusqu'à 35 s sur un Mac de CI.
socket.getfqdn = lambda nom="": nom
