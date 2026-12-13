"""Seydam AI — moteur d'inférence local pour LLM open source."""
import sys

__version__ = "1.0.0"

# Console Windows (cp1252) ou sortie redirigée : on force l'UTF-8 pour ne jamais planter sur « → », « é »…
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
