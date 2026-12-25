"""Aide à la prononciation : calcul des écarts, règles de prudence, routes. Sans modèle : un petit vocabulaire et des sons simulés."""
import io
import wave

import pytest
from fastapi.testclient import TestClient

from seydam import cours, server, store
from seydam.kits import prononciation as pr, tts
from test_cours import lieu  # noqa: F401

np = pytest.importorskip("numpy")
VOC = {k: i for i, k in enumerate(["<pad>", "<s>", "</s>", "<unk>", "θ", "s", "ɪ", "iː", "ŋ", "k", "ʃ", "p", "ə", "h", "x", "a1"])}
H = {"Origin": "http://localhost"}


def son(*suite):
    """Probabilités d'un enregistrement où ces sons se suivent nettement."""
    lp = np.full((len(suite) * 4 + 2, len(VOC)), -12.0)
    lp[:, 0] = -0.5
    for i, s in enumerate(suite):
        lp[i * 4 + 1:i * 4 + 3, VOC[s]] = -0.01
        lp[i * 4 + 1:i * 4 + 3, 0] = -7
    return lp


def wav(s=1.0, force=0.3):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.sin(np.arange(int(16000 * s)) / 5) * force * 32767).astype(np.int16).tobytes())
    return b.getvalue()


@pytest.fixture
def modele(monkeypatch):
    monkeypatch.setattr(pr, "_vocabulaire", lambda: (VOC, sorted((k for k, i in VOC.items() if i > 3 and k != "a1"), key=len, reverse=True)))
    monkeypatch.setattr(pr.g2p, "phonemes", lambda t, lang, voix=None: {"think ship": "θˈɪŋk ʃˈɪp.", "think": "θɪŋk", "ship": "ʃɪp"}[t.strip(".").lower()])
    monkeypatch.setattr(pr, "_reference", lambda phrase, lang: None)
    dit = {"lp": None}
    monkeypatch.setattr(pr, "_probabilites", lambda x: dit["lp"])
    return dit


def test_sons_attendus(modele):
    assert pr.attendus("Think ship.", "en") == [("Think", ["θ", "ɪ", "ŋ", "k"]), ("ship.", ["ʃ", "ɪ", "p"])]


def test_bien_dit(modele):
    modele["lp"] = son("θ", "ɪ", "ŋ", "k", "ʃ", "ɪ", "p")
    r = pr.analyser(wav(), "Think ship.", "en")
    assert r["etat"] == "ok" and r["pistes"] == [] and not any(m["doute"] for m in r["mots"])


def test_son_remplace_et_son_oublie(modele):
    modele["lp"] = son("s", "ɪ", "ŋ", "k", "ʃ", "ɪ")
    r = pr.analyser(wav(), "Think ship.", "en")
    p = {x["mot"]: x for x in r["pistes"]}
    assert p["Think"]["attendu"] == "θ" and p["Think"]["entendu"] == "s" and p["Think"]["exemple"] == "think" and p["ship"]["attendu"] == "p" and p["ship"]["entendu"] == ""
    assert [m["doute"] for m in r["mots"]] == [True, True] and "note" not in r and "score" not in r


def test_defaut_du_modele_pas_de_la_personne(modele, monkeypatch):
    modele["lp"] = son("s", "ɪ", "ŋ", "k", "ʃ", "ɪ", "p")
    monkeypatch.setattr(pr, "_reference", lambda phrase, lang: (-8.0, 5, 5, 5, 5, 5, 5))   # la voix de Seydam y est jugée fausse aussi
    assert pr.analyser(wav(), "Think ship.", "en")["pistes"] == []


def test_silence_et_autre_phrase(modele):
    modele["lp"] = son("h", "ə", "h", "ə", "s", "ə", "h", "ə", "s", "ə", "h", "ə")
    assert pr.analyser(wav(), "Think ship.", "en")["etat"] == "autre"
    assert pr.analyser(wav(force=0), "Think ship.", "en")["etat"] == "silence" and pr.analyser(wav(0.1), "Think ship.", "en")["etat"] == "silence"
    with pytest.raises(ValueError):
        pr.analyser(wav(), "Think ship.", "ar")


def test_variantes_admises():
    assert "ʌ" in pr._pareils("ə", "en") and "ɾ" in pr._pareils("t", "en") and "d" not in pr._pareils("t", "fr") and pr._pareils("θ", "en") == {"θ"}
    assert "ar" not in pr.SONS


def test_phrases_de_la_lecon():
    t = "Pour commander : « I would like a coffee, please » ou **Can I have the bill?**. Mot : *bill*. En français on dit « je voudrais bien un café »."
    assert pr.phrases(t, "en") == ["I would like a coffee, please", "Can I have the bill?"]


def test_routes(modele, monkeypatch):
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), headers=H)
    monkeypatch.setattr(pr, "pret", lambda: False)
    assert c.post("/api/voice/prononciation?lang=en", content=wav()).status_code == 409
    monkeypatch.setattr(pr, "pret", lambda: True)
    modele["lp"] = son("θ", "ɪ", "ŋ", "k", "ʃ", "ɪ", "p")
    r = c.post("/api/voice/prononciation?lang=en", content=wav(), headers={"X-Phrase": "Think%20ship."})
    assert r.status_code == 200 and r.json()["etat"] == "ok"
    assert c.post("/api/voice/prononciation?lang=en", content=b"pas un son", headers={"X-Phrase": "Think"}).status_code == 400
    assert c.post("/api/voice/prononciation?lang=en", content=b"0" * 2_000_001).status_code == 413
    conv = {"id": "c1", "owner": None, "messages": [{"role": "user", "content": "x", "lecon": "1.1"}, {"role": "assistant", "content": "Dis « Where are you from my friend »."}]}
    monkeypatch.setattr(store, "get", {"c1": conv}.get)
    cours.creer("c1", None, {"subject": "Anglais", "chapters": [{"title": "a", "lessons": ["un", "deux", "trois"]}]})
    cours.noter_pratique("c1", "1.1", 1, [{"said": "a", "fix": "I went to the park", "why": ""}], [])
    e = c.get("/api/voice/prononciation?lang=en&cours_id=c1&n=1.1").json()
    assert e["phrases"] == ["I went to the park", "Where are you from my friend"] and "en" in e["langues"]


def test_fichier_altere_refuse(lieu, monkeypatch):
    def faux(url, dest, label=None, on_progress=None):
        dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(b"autre chose")
    monkeypatch.setattr(pr, "download", faux); monkeypatch.setattr(tts, "deps_ok", lambda: True)
    with pytest.raises(RuntimeError, match="attendu"):
        pr.installer()
    assert not (pr.dossier() / "model_int8.onnx").exists()
