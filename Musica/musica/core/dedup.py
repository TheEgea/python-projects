# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Duplicados en la biblioteca: la misma canción en varios álbumes del mismo artista.

Ocurre porque una canción suele estar en el single, en el disco y en el
recopilatorio, y porque las reediciones cambian el título (`- Remastered`).
El criterio de igualdad es `songkey.song_key` (título sin sufijos, acentos ni
puntuación) dentro de la carpeta de un mismo artista.

Uso:

    python -m musica.core.dedup /ruta/musica           # informe
    python -m musica.core.dedup /ruta/musica --apply   # mueve las sobrantes
"""

from __future__ import annotations

import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from mutagen import File as MutagenFile

from .songkey import AUDIO_EXTS, file_key

DUPES_DIR = "_Duplicadas"


@dataclass
class Group:
    """Copias de una misma canción de un artista: la que se conserva y las que sobran."""

    artist: str
    title: str
    keep: Path
    extra: list[Path]

    @property
    def freed(self) -> int:
        """Bytes que se liberarían al apartar las sobrantes."""
        return sum(p.stat().st_size for p in self.extra if p.exists())


def _bitrate(path: Path) -> int:
    """Bitrate en bits/s (0 si no se puede leer): decide cuál es la mejor copia."""
    try:
        audio = MutagenFile(str(path))
        return int(getattr(audio.info, "bitrate", 0) or 0)
    except Exception:  # noqa: BLE001 — un fichero ilegible no debe parar el informe
        return 0


# Marcas de "esto es una versión, no el tema original" en el nombre del fichero o del álbum.
_VERSION = re.compile(
    r"\b(live|livestream|en directo|directo|remix|remaster|remastered|acoustic|ac[uú]stic[ao]|"
    r"version|versi[oó]n|radio edit|extended|instrumental|karaoke|demo|session|sped up|slowed)\b",
    re.IGNORECASE)


def _is_version(path: Path) -> bool:
    """True si el fichero o su álbum llevan marca de versión (directo, remix, remaster…)."""
    return bool(_VERSION.search(path.stem) or _VERSION.search(path.parent.name))


def _best(paths: list[Path]) -> Path:
    """Copia a conservar: primero la que no es una versión (directo/remix/remaster), luego
    mayor bitrate y, a igualdad, el nombre más corto."""
    return sorted(paths, key=lambda p: (_is_version(p), -_bitrate(p), len(p.stem), str(p)))[0]


def find_duplicates(music_dir, artist: Optional[str] = None) -> list[Group]:
    """Grupos con más de una copia de la misma canción, por artista.

    Con `artist` mira solo esa carpeta. La carpeta de duplicadas apartadas
    (`_Duplicadas/`) nunca se analiza.
    """
    root = Path(music_dir)
    artists = [root / artist] if artist else sorted(p for p in root.iterdir() if p.is_dir())
    groups: list[Group] = []
    for folder in artists:
        if not folder.is_dir() or folder.name == DUPES_DIR:
            continue
        by_key: dict[str, list[Path]] = {}
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix.lower() in AUDIO_EXTS:
                by_key.setdefault(file_key(path), []).append(path)
        for key, paths in by_key.items():
            if len(paths) < 2:
                continue
            keep = _best(paths)
            groups.append(Group(artist=folder.name, title=keep.stem.split(" - ", 1)[-1],
                                keep=keep, extra=[p for p in paths if p != keep]))
    return groups


def apply(music_dir, groups: list[Group]) -> list[Path]:
    """Mueve las copias sobrantes a `_Duplicadas/<artista>/` (nunca borra).

    Si ya hay un fichero con ese nombre se añade un sufijo `-2`, `-3`, … en vez
    de pisarlo. Devuelve los destinos.
    """
    root = Path(music_dir)
    moved: list[Path] = []
    for g in groups:
        dest_dir = root / DUPES_DIR / g.artist
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src in g.extra:
            if not src.exists():
                continue
            dest = dest_dir / src.name
            n = 2
            while dest.exists():
                dest = dest_dir / f"{src.stem}-{n}{src.suffix}"
                n += 1
            shutil.move(str(src), str(dest))
            moved.append(dest)
        _prune_empty(g.keep.parent.parent)
    return moved


def _prune_empty(folder: Path) -> None:
    """Borra las subcarpetas que hayan quedado vacías tras mover ficheros."""
    if not folder.is_dir():
        return
    for sub in sorted(folder.rglob("*"), reverse=True):
        if sub.is_dir() and not any(sub.iterdir()):
            sub.rmdir()


def main(argv: list[str]) -> int:
    """Informe por consola; con `--apply`, aparta las copias sobrantes."""
    if not argv:
        print(__doc__)
        return 2
    music_dir, do_apply = Path(argv[0]), "--apply" in argv[1:]
    groups = find_duplicates(music_dir)
    total = sum(len(g.extra) for g in groups)
    freed = sum(g.freed for g in groups)
    for g in groups:
        print(f"{g.artist} · {g.title}")
        print(f"   conservar: {g.keep.relative_to(music_dir)}  ({_bitrate(g.keep) // 1000} kbps)")
        for p in g.extra:
            print(f"   sobra    : {p.relative_to(music_dir)}  ({_bitrate(p) // 1000} kbps)")
    print(f"\n{len(groups)} canciones duplicadas · {total} ficheros sobrantes · {freed / 1e6:.1f} MB")
    if do_apply:
        moved = apply(music_dir, groups)
        print(f"Movidos a {DUPES_DIR}/: {len(moved)}")
    elif groups:
        print("Informe solamente. Añade --apply para apartarlos (no se borra nada).")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:]))
