"""Réglages communs des tests."""
import os

# Les tests vérifient les textes français du terminal : la langue du système (LANG=en_US sur les machines de CI) ne doit pas jouer.
os.environ["SEYDAM_LANG"] = "fr"
