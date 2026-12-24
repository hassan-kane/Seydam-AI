"""Voix arabe (carte graphique) : nombres en lettres, débit, cession de la mémoire graphique, apprentissage depuis zéro."""
import time

import numpy as np
import pytest

from seydam import errors
from seydam.kits import tts, voicechat, voix_gpu
from seydam.kits.nombres_ar import en_lettres, mots

GO = 1000 ** 3
MACHINE = {"engine": {"server": "x", "backend": "cuda", "build": "b13146"}, "hardware": {"gpus": [{"vram": 12 * GO, "integrated": False}]}}


@pytest.fixture
def gpu(tmp_path, monkeypatch):
    monkeypatch.setattr(voix_gpu, "dossier", lambda: tmp_path)
    monkeypatch.setattr(voix_gpu, "load", lambda: MACHINE)
    monkeypatch.setattr(voix_gpu, "_refus", (0.0, ""))
    monkeypatch.setattr(voix_gpu, "_proc", None)
    monkeypatch.setattr(voix_gpu, "_ref", None)
    return tmp_path


def test_nombres_en_lettres():
    assert mots(25000) == "خمسة وعشرون ألف" and mots(2026) == "ألفان وستة وعشرون" and mots(0) == "صفر"
    assert mots(1_002_011) == "مليون وألفان وأحد عشر" and mots(3_000_000) == "ثلاثة ملايين"
    assert en_lettres("12,5%") == "اثنا عشر فاصلة خمسة في المئة"
    assert en_lettres("الساعة 10:30") == "الساعة العاشرة والنصف" and en_lettres("18:45").endswith("مساء") and "خمس دقائق" not in en_lettres("8:05")
    assert en_lettres("1 250 €") == "ألف ومئتان وخمسون يورو" == en_lettres("€1,250")
    assert en_lettres("٢٥") == "خمسة وعشرون"
    assert en_lettres("ملف mp3") == "ملف mp3"                       # un nom reste un nom
    assert en_lettres("0612").count("،") == 3                       # téléphone : chiffre par chiffre
    assert not any(c.isdigit() for c in en_lettres("في 2026، ثم 3.14 و 1999."))


def test_debit_sans_changer_la_hauteur():
    r = 48000
    s = (np.sin(2 * np.pi * 220 * np.arange(r * 2) / r) * 9000).astype(np.int16)
    for v in (0.6, 0.8, 1.3):
        o = voix_gpu.etirer(s, r, v)
        assert abs(len(o) / r - 2 / v) < 0.15
        c = o[r // 4:-r // 4].astype(float)
        f = np.fft.rfftfreq(len(c), 1 / r)[np.argmax(np.abs(np.fft.rfft(c)))]
        assert abs(f - 220) < 4 and np.abs(c).max() > 7000
    assert voix_gpu.etirer(s, r, 1.0) is s


def test_machine_incapable_expliquee():
    assert voix_gpu.impossible(MACHINE) is None
    cas = [({**MACHINE, "hardware": {"gpus": [{"vram": 6 * GO}]}}, "gpu_small"), ({**MACHINE, "hardware": {}}, "gpu_small"),
           ({**MACHINE, "engine": {"server": "x", "backend": "cpu"}}, "gpu_engine"), ({**MACHINE, "engine": {**MACHINE["engine"], "wsl": "Ubuntu"}}, "gpu_engine"),
           ({**MACHINE, "engine": {**MACHINE["engine"], "build": "b12000"}}, "gpu_update")]
    for st, code in cas:
        assert errors.classify(voix_gpu.impossible(st))[0] == "voice." + code


def test_le_modele_local_passe_avant(gpu, monkeypatch):
    for f in voix_gpu.FICHIERS:
        (gpu / f).write_bytes(b"x")
    vus = []
    monkeypatch.setattr("seydam.hardware.free_vram_mib", lambda: vus.append(1) or 3000)
    for _ in range(3):
        with pytest.raises(LookupError, match="occupée"):
            voix_gpu.dire("مرحبا")
    assert len(vus) == 1                                             # pas de mesure à chaque phrase
    voix_gpu._refus = (0.0, "")
    voix_gpu.ceder()
    with pytest.raises(LookupError, match="occupée"):
        voix_gpu.dire("مرحبا")
    assert len(vus) == 1 and voix_gpu._refus[0] > time.time() + 50 and not voix_gpu.active()


def test_voix_arabe_retiree_et_langue_reconnue(gpu, monkeypatch):
    monkeypatch.delenv("SEYDAM_TTS_FAKE", raising=False)
    assert "ar" not in tts.installed_langs()
    for f in voix_gpu.FICHIERS:
        (gpu / f).write_bytes(b"x")
    assert "ar" in tts.installed_langs()
    tts.remove("ar")
    assert "ar" not in tts.installed_langs() and not list(gpu.iterdir())
    assert tts.detect_lang("نعم") == "ar" and tts.detect_lang("افتح ملف Excel الآن") == "ar"
    assert tts.detect_lang("Le mot arabe كتاب veut dire livre, et il est très courant.") != "ar"


def test_apprendre_depuis_zero():
    p = voicechat.learn_prompt({"lang": "ar", "level": "A0", "native": "fr"})
    assert "partant de zéro" in p and "arabe standard moderne" in p and "MOT:" in p and "Parle en français" in p
    assert "Converse en" not in p
    p = voicechat.learn_prompt({"lang": "es", "level": "A2", "native": "fr"})
    assert "Converse en espagnol" in p and "standard moderne" not in p and "partant de zéro" not in p
