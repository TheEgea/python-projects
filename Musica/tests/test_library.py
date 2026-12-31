# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from musica.core import library


def _crear(carpeta, *nombres):
    for nombre in nombres:
        (carpeta / nombre).write_text(nombre, encoding="utf-8")


def test_canciones_numeradas_no_son_duplicados(tmp_path):
    _crear(tmp_path, "Lumbreras - Canción 1.mp3", "Lumbreras - Canción 2.mp3")
    assert library.find_duplicate_groups(tmp_path) == []


def test_variantes_de_mayusculas_si_son_duplicados(tmp_path):
    _crear(tmp_path, "Tejados - Tu balcón.mp3", "Tejados - Tu Balcón.mp3")
    assert len(library.find_duplicate_groups(tmp_path)) == 1


def test_mover_no_pisa_lo_que_ya_habia_en_duplicadas(tmp_path):
    _crear(tmp_path, "Tejados - Tu balcón.mp3", "Tejados - Tu Balcón.mp3")
    apartadas = tmp_path / library.DUPLICATES_SUBDIR
    apartadas.mkdir()
    (apartadas / "Tejados - Tu balcón.mp3").write_text("antigua", encoding="utf-8")

    moved = library.move_duplicates(tmp_path)

    assert moved == ["Tejados - Tu balcón.mp3"]
    assert (apartadas / "Tejados - Tu balcón.mp3").read_text(encoding="utf-8") == "antigua"
    assert (apartadas / "Tejados - Tu balcón-2.mp3").exists()
