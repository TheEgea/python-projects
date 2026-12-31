# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import subprocess, shutil
from pathlib import Path

import pytest

from musica.core import dedup


def _audio(path: Path, seconds=1.0, bitrate="64k"):
    """Fichero opus real (para que `bitrate` se pueda leer)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "libopus", "-b:a", bitrate, str(path)],
                   check=True)
    return path


@pytest.fixture
def biblioteca(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("sin ffmpeg")
    _audio(tmp_path / "Nimbo" / "Ídolo" / "01 - Noche Larga.opus", bitrate="96k")
    _audio(tmp_path / "Nimbo" / "Grandes Éxitos" / "05 - Noche Larga - Remastered.opus", bitrate="64k")
    _audio(tmp_path / "Nimbo" / "Ídolo" / "02 - Otra.opus")
    _audio(tmp_path / "Brisa" / "beta" / "01 - Otra.opus")  # mismo título, otro artista: no es duplicado
    return tmp_path


def test_informe_agrupa_solo_duplicados_del_mismo_artista(biblioteca):
    grupos = dedup.find_duplicates(biblioteca)
    assert len(grupos) == 1
    g = grupos[0]
    assert g.artist == "Nimbo" and g.title == "Noche Larga"
    assert g.keep.name == "01 - Noche Larga.opus"          # mayor bitrate
    assert [p.name for p in g.extra] == ["05 - Noche Larga - Remastered.opus"]
    assert g.freed > 0


def test_apply_mueve_a_duplicadas_y_no_borra(biblioteca):
    grupos = dedup.find_duplicates(biblioteca)
    movidos = dedup.apply(biblioteca, grupos)
    assert len(movidos) == 1
    destino = biblioteca / dedup.DUPES_DIR / "Nimbo" / "05 - Noche Larga - Remastered.opus"
    assert destino.is_file() and not (biblioteca / "Nimbo" / "Grandes Éxitos" / "05 - Noche Larga - Remastered.opus").exists()
    assert (biblioteca / "Nimbo" / "Ídolo" / "01 - Noche Larga.opus").is_file()
    assert dedup.find_duplicates(biblioteca) == []       # la carpeta de duplicadas no se analiza


def test_conflicto_de_nombre_no_pisa(biblioteca):
    d = biblioteca / dedup.DUPES_DIR / "Nimbo"
    _audio(d / "05 - Noche Larga - Remastered.opus")
    dedup.apply(biblioteca, dedup.find_duplicates(biblioteca))
    assert len(list(d.glob("05 - Noche Larga - Remastered*.opus"))) == 2


def test_prefiere_la_version_original_al_directo(biblioteca):
    """Entre la de estudio y una versión (directo, remix, remaster) se conserva la original,
    aunque la versión tenga más bitrate: el sufijo puede estar en el fichero o en el álbum."""
    _audio(biblioteca / "Faro" / "Disco" / "03 - Tema.opus", bitrate="64k")
    _audio(biblioteca / "Faro" / "Disco (Live Session)" / "03 - Tema.opus", bitrate="128k")
    _audio(biblioteca / "Faro" / "Disco" / "04 - Otro.opus", bitrate="64k")
    _audio(biblioteca / "Faro" / "Disco" / "09 - Otro - Remix.opus", bitrate="128k")
    grupos = {g.title: g for g in dedup.find_duplicates(biblioteca, artist="Faro")}
    assert grupos["Tema"].keep.parent.name == "Disco"
    assert grupos["Otro"].keep.name == "04 - Otro.opus"
