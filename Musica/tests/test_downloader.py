# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from pathlib import Path

from musica.core import downloader


def test_track_path_sanea_y_numera(tmp_path):
    p = downloader.track_path(tmp_path, "AB/CD", "Old and New: Live?", 3, "Cold Bells / Intro", "opus")
    assert p == tmp_path / "AB-CD" / "Old and New- Live-" / "03 - Cold Bells - Intro.opus"


def test_find_existing_ignora_prefijo_y_mayusculas(tmp_path):
    d = tmp_path / "Lumbreras" / "Album"
    d.mkdir(parents=True)
    (d / "01-01 - Paseando Por La Playa.opus").write_bytes(b"x")
    assert downloader.find_existing(d, "paseando por la playa", "opus") is not None
    assert downloader.find_existing(d, "otra", "opus") is None
    assert downloader.find_existing(tmp_path / "no-existe", "x", "opus") is None


def test_download_audio_opus_no_recodifica(monkeypatch, tmp_path):
    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def extract_info(self, url, download=True):
            return {"title": "t", "ext": "webm"}
        def prepare_filename(self, info):
            return str(tmp_path / "t.webm")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", FakeYDL)
    out = downloader.download_audio("u", tmp_path, "Lumbreras - X", audio_format="opus")
    assert out.endswith("Lumbreras - X.opus")
    pp = captured["postprocessors"][0]
    assert pp["preferredcodec"] == "opus"
    assert "preferredquality" not in pp


def test_download_audio_mp3_mantiene_192k(monkeypatch, tmp_path):
    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def extract_info(self, url, download=True):
            return {}
        def prepare_filename(self, info):
            return str(tmp_path / "t.webm")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", FakeYDL)
    out = downloader.download_audio("u", tmp_path, "A - B")
    assert out.endswith("A - B.mp3")
    assert captured["postprocessors"][0]["preferredquality"] == "192"
