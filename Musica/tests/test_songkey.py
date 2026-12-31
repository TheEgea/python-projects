# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from pathlib import Path

from musica.core import songkey


def test_song_key_quita_sufijos_y_acentos():
    k = songkey.song_key
    assert k("SOLAMENTE - Parte 1: Inicio") == k("solamente")
    assert k("Con Calma (feat. J Prieto)") == k("Con Calma")
    assert k("La Feria [Remastered 2024]") == k("la feria")
    assert k("I'm Fine (Azul)") == k("im fine")
    assert k("Granito - Radio Edit") == k("Granito")
    assert k("Pájaros - En Directo") == k("Pájaros")
    assert k("Ruta") != k("Ruta Nº5")
    assert k("") == ""


def test_song_key_no_vacia_titulos_que_son_solo_sufijo():
    assert songkey.song_key("(Interludio)") == songkey.song_key("Interludio")
    assert songkey.song_key("- Intro -") != ""


def test_artist_index_agrupa_por_titulo(tmp_path):
    base = tmp_path / "Nimbo"
    (base / "Ídolo").mkdir(parents=True)
    (base / "Grandes Éxitos").mkdir(parents=True)
    (base / "Ídolo" / "01 - Noche Larga.opus").write_bytes(b"x")
    (base / "Grandes Éxitos" / "05 - Noche Larga - Remastered.opus").write_bytes(b"x")
    (base / "Ídolo" / "02 - Otra.opus").write_bytes(b"x")
    idx = songkey.artist_index(tmp_path, "Nimbo")
    # con dos copias se queda con la del nombre más corto (sin sufijo de reedición)
    assert idx[songkey.song_key("Noche Larga")] == base / "Ídolo" / "01 - Noche Larga.opus"
    assert songkey.song_key("otra") in idx
    assert songkey.artist_index(tmp_path, "Nadie") == {}


def test_artist_index_ignora_numeracion_y_extension(tmp_path):
    d = tmp_path / "A" / "Al"; d.mkdir(parents=True)
    (d / "01-02 - Con Calma (feat. J Prieto).opus").write_bytes(b"x")
    idx = songkey.artist_index(tmp_path, "A")
    assert songkey.song_key("Con Calma") in idx
