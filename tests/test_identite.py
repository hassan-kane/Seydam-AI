"""Seydam sait qui il est, et ne se dit local que lorsqu'il l'est."""
from seydam import agent, identite


def test_qui_il_est():
    s = agent._system({}, [], [], False, "", "fr", {"name": "Qwen3 8B"})
    assert "Seydam AI" in s and "Hassan Kane" in s and "« Qwen3 8B »" in s and "en local" in s
    assert "answer in English" in s.split("\n\n")[-1]          # la règle de langue vient en dernier


def test_modele_distant():
    t = identite.texte("m1", "Serveur Lyon")
    assert "Serveur Lyon" in t and "en local" not in t
    s = agent._system({}, [], [], False, "", "fr", {"remote": "srv1", "providerName": "Serveur Lyon", "model": "m1"})
    assert "Serveur Lyon" in s and "fonctionne entièrement en local" not in s
