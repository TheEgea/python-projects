# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Descarga de audio de YouTube (yt-dlp + ffmpeg), con progreso.

Formatos: "mp3" (192 kbps, comportamiento histórico de la web app) y "opus"
(remux sin recodificar cuando la fuente ya es opus, lo habitual en YouTube).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Optional

import yt_dlp

ProgressCallback = Optional[Callable[[dict], None]]

FORMATS = {"mp3", "opus"}


def _safe_stem(name: str) -> str:
    """Nombre de fichero seguro (sin separadores ni caracteres problemáticos)."""
    return re.sub(r'[\\/:*?"<>|]', "-", name).strip()


def track_path(root, album_artist: str, album: str, track: int, title: str, ext: str) -> Path:
    """Ruta destino de una pista: root/<artista>/<álbum>/<NN> - <título>.<ext>."""
    return (Path(root) / _safe_stem(album_artist) / _safe_stem(album)
            / f"{track:02d} - {_safe_stem(title)}.{ext}")


def find_existing(dest_dir, title: str, ext: str) -> Optional[Path]:
    """Fichero ya presente para ese título (cualquier prefijo de numeración), o None."""
    d = Path(dest_dir)
    if not d.is_dir():
        return None
    suffix = f" - {_safe_stem(title)}.{ext}".lower()
    for p in d.iterdir():
        if p.is_file() and p.name.lower().endswith(suffix):
            return p
    return None


def _postprocessor(audio_format: str) -> dict:
    if audio_format == "mp3":
        return {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
    # opus: sin preferredquality yt-dlp remuxea sin recodificar si el códice coincide
    return {"key": "FFmpegExtractAudio", "preferredcodec": "opus"}


def download_audio(
    url: str,
    dest_folder,
    filename: Optional[str] = None,
    progress_cb: ProgressCallback = None,
    audio_format: str = "mp3",
) -> str:
    """
    Descarga el mejor audio de `url` en `audio_format` y devuelve su ruta.

    Si se indica `filename` (sin extensión) se usa como nombre; en otro caso
    se usa el título del vídeo. `progress_cb` recibe dicts con el progreso:
    {"status": "downloading"|"converting"|"finished", "percent": float}.
    """
    if audio_format not in FORMATS:
        raise ValueError(f"audio_format debe ser uno de {sorted(FORMATS)}")
    dest = Path(dest_folder)
    dest.mkdir(parents=True, exist_ok=True)

    stem = _safe_stem(filename) if filename else "%(title)s"
    outtmpl = str(dest / (stem + ".%(ext)s"))

    def hook(d: dict) -> None:
        if not progress_cb:
            return
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes", 0)
            percent = round(done / total * 100, 1) if total else 0.0
            progress_cb({"status": "downloading", "percent": percent})
        elif d["status"] == "finished":
            progress_cb({"status": "converting", "percent": 100.0})

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,  # el progreso va por `progress_hooks`, no a stdout (logs del contenedor)
        "format": "bestaudio/best",
        "outtmpl": outtmpl,
        "progress_hooks": [hook],
        "postprocessors": [_postprocessor(audio_format)],
    }

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        base = os.path.splitext(ydl.prepare_filename(info))[0]

    if progress_cb:
        progress_cb({"status": "finished", "percent": 100.0})

    if filename:
        return str(dest / f"{_safe_stem(filename)}.{audio_format}")
    return f"{base}.{audio_format}"
