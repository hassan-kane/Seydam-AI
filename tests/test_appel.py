"""« Dis Seydam » : l'appel est reconnu tel que la dictée l'écrit vraiment, et rien d'autre ne sort du serveur."""
import pytest
from fastapi.testclient import TestClient

from seydam import appel, server
from seydam.kits import vad, voice


@pytest.mark.parametrize("texte, reste", [   # transcriptions réelles, mesurées avec les voix de Seydam
    ("Disseidam.", ""), ("Disseidam, ouvre le Studio.", "ouvre le Studio."), ("Dis Seydam", ""), 
    ("Hé Seydam, quelle heure est-il ?", "quelle heure est-il ?"), ("Hey Seydam.", ""), ("Hayseydam, open the Studio.", "open the Studio."), ("Hayse Seydam, ouvre le Studio.", "ouvre le Studio."),
    ("Okay, Seydam, what time is it?", "what time is it?"), ("Ocasidam", "")])
def test_appels(texte, reste):
    assert appel.reconnaitre(texte) == reste


@pytest.mark.parametrize("texte", ["Seydames sont arrivées ce matin.", "Ces dames sont arrivées ce matin.", "C'est Seydam pour moi.", "Seydam again, please.", "Samedi on ira au marché.", "Hey, Adam, come here.",
                                   "Dis-moi où est Adam.", "Je cède ma place à madame.", "Je travaille avec Seydam depuis lundi.", "Et ces dames sont là.", "Et Seydam pour elle.", ""])
def test_pas_un_appel(texte):
    assert appel.reconnaitre(texte) is None


def test_route_ne_renvoie_jamais_ce_qu_elle_entend(monkeypatch):
    monkeypatch.setattr(vad, "analyse", lambda w: {"ok": w != b"bruit", "speech": 1.0, "trimmed": w})
    monkeypatch.setattr(voice, "transcribe_turn", lambda w, *a: {"text": w.decode()})
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), headers={"Origin": "http://localhost"})
    u = "/api/voice/appel?lang=fr&ui=fr"
    assert c.post(u, content="Mon code secret est quatre".encode()).json() == {"appel": False, "reste": ""}
    assert c.post(u, content=b"bruit").json() == {"appel": False, "reste": ""}
    assert c.post(u, content="Disseidam, ouvre le Studio".encode()).json() == {"appel": True, "reste": "ouvre le Studio"}
    assert c.post("/api/voice/appel?lang=en&ui=de", content=b"Hey Seydam, offne das Studio").json() == {"appel": True, "reste": ""}
    assert c.post(u, content=b"x" * (appel.OCTETS_MAX + 1)).status_code == 413
