# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Clave de canción para no bajar dos veces lo mismo.

Una canción se identifica por su título "desnudo": sin acentos, sin puntuación
y sin los sufijos que Spotify y YouTube añaden a las reediciones (`- Remastered`,
`(feat. X)`, `- Radio Edit`, `- En Directo`, …). Con esa clave se construye un
índice de lo que ya hay en la carpeta de un artista, para saltar la descarga
aunque la canción esté en otro álbum (un single y el disco que lo incluye, un
recopilatorio, una reedición).
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Dict

AUDIO_EXTS = (".opus", ".mp3", ".m4a", ".flac", ".ogg")

# Sufijo tras " - " o entre paréntesis/corchetes: se recorta para comparar.
_SUFFIX = re.compile(r"\s+-\s+.*$|\s*[\(\[][^\)\]]*[\)\]]\s*$")
# Numeración inicial de los ficheros: "01 - ", "01-02 - ".
_TRACK_NO = re.compile(r"^\d{1,3}(?:-\d{1,3})?\s*-\s*")


def song_key(title: str) -> str:
    """Clave comparable de un título: sin sufijos, acentos ni puntuación."""
    base = (title or "").strip()
    # Recorta sufijos mientras quede algo con letras o dígitos.
    while True:
        trimmed = _SUFFIX.sub("", base).strip()
        if trimmed == base or not _alnum(trimmed):
            break
        base = trimmed
    if not _alnum(base):
        base = title or ""
    text = unicodedata.normalize("NFKD", base)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _alnum(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


def file_key(path: Path) -> str:
    """Clave de un fichero de audio a partir de su nombre (sin numeración ni extensión)."""
    return song_key(_TRACK_NO.sub("", path.stem))


def artist_index(music_dir, artist: str) -> Dict[str, Path]:
    """`{clave de canción: fichero}` de todo lo que hay en la carpeta de `artist`.

    Recorre los álbumes del artista; con varias copias de la misma canción se
    queda con la del nombre más corto (la que no lleva sufijos de reedición) y,
    a igualdad, con la primera por orden alfabético.
    """
    folder = Path(music_dir) / artist
    index: Dict[str, Path] = {}
    if not folder.is_dir():
        return index
    for path in sorted(folder.rglob("*")):
        if not (path.is_file() and path.suffix.lower() in AUDIO_EXTS):
            continue
        key = file_key(path)
        current = index.get(key)
        if current is None or len(path.stem) < len(current.stem):
            index[key] = path
    return index
