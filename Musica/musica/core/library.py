# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Gestión de la biblioteca local de MP3: limpieza de nombres y duplicados.

Reimplementa, desacoplada de tkinter, la lógica de los antiguos
`clean_name.py` (limpieza de nombres) y `similar.py` (detección por similitud).
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
from pathlib import Path

SIMILARITY_THRESHOLD = 0.8
DUPLICATES_SUBDIR = "Duplicadas"


def clean_name(filename: str) -> str:
    """Elimina sufijos tipo '(MP3_...)' y la extensión '.mp3' de un nombre."""
    return (
        filename.split("(MP3_")[0]
        .split("(Mp3_")[0]
        .split("(mp3_")[0]
        .split(".mp3")[0]
        .strip()
    )


def _titles(folder: Path) -> list[tuple[str, str]]:
    """Lista de (nombre_fichero, título_sin_extensión) de los MP3 de la carpeta."""
    if not folder.exists():
        return []
    out = []
    for name in os.listdir(folder):
        if name.lower().endswith(".mp3"):
            out.append((name, os.path.splitext(name)[0]))
    return out


def _same_song(a: str, b: str, threshold: float) -> bool:
    """Títulos parecidos y con los mismos números ("Parte 1" no es "Parte 2")."""
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= threshold


def find_similar(folder, title: str, threshold: float = SIMILARITY_THRESHOLD) -> list[str]:
    """Devuelve los títulos existentes en `folder` similares a `title`."""
    folder = Path(folder)
    matches = []
    for _, existing in _titles(folder):
        ratio = difflib.SequenceMatcher(None, title.lower(), existing.lower()).ratio()
        if ratio >= threshold:
            matches.append(existing)
    return matches


def list_library(folder) -> list[dict]:
    """Lista los MP3 de la carpeta: [{name, title, size_mb}]."""
    folder = Path(folder)
    items = []
    for name, title in sorted(_titles(folder)):
        size = (folder / name).stat().st_size
        items.append({
            "name": name,
            "title": title,
            "size_mb": round(size / (1024 * 1024), 2),
        })
    return items


def find_duplicate_groups(folder, threshold: float = SIMILARITY_THRESHOLD) -> list[list[str]]:
    """Agrupa ficheros MP3 que son duplicados entre sí por similitud de título."""
    folder = Path(folder)
    files = sorted(name for name, _ in _titles(folder))  # orden estable: se conserva el primero
    seen: set[str] = set()
    groups: list[list[str]] = []

    for i, name_i in enumerate(files):
        if name_i in seen:
            continue
        title_i = os.path.splitext(name_i)[0].lower()
        group = [name_i]
        for name_j in files[i + 1:]:
            if name_j in seen:
                continue
            title_j = os.path.splitext(name_j)[0].lower()
            if _same_song(title_i, title_j, threshold):
                group.append(name_j)
                seen.add(name_j)
        if len(group) > 1:
            seen.add(name_i)
            groups.append(group)
    return groups


def move_duplicates(folder, threshold: float = SIMILARITY_THRESHOLD) -> list[str]:
    """Mueve los duplicados (todos menos el primero de cada grupo) a Duplicadas/.

    Devuelve la lista de ficheros movidos.
    """
    folder = Path(folder)
    dupes_dir = folder / DUPLICATES_SUBDIR
    moved = []
    for group in find_duplicate_groups(folder, threshold):
        for name in group[1:]:  # conserva el primero, mueve el resto
            dupes_dir.mkdir(exist_ok=True)
            dest = dupes_dir / name
            n = 2
            while dest.exists():  # nunca pisar un fichero apartado antes
                dest = dupes_dir / f"{Path(name).stem}-{n}{Path(name).suffix}"
                n += 1
            shutil.move(str(folder / name), str(dest))
            moved.append(name)
    return moved
