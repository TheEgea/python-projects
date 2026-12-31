# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Búsqueda e información de YouTube mediante yt-dlp.

Reemplaza a la antigua dependencia `pytube` (sin mantenimiento).
"""

from __future__ import annotations

import re
from typing import Optional

import yt_dlp


def _watch_url(entry: dict) -> Optional[str]:
    """URL de visualización a partir de una entrada de yt-dlp."""
    vid = entry.get("id")
    if vid and not str(vid).startswith("http"):
        return f"https://www.youtube.com/watch?v={vid}"
    return entry.get("url") or entry.get("webpage_url")


def standard_thumbnail(video_id: str) -> str:
    """Miniatura estándar de un vídeo (siempre existe, sin consultar nada)."""
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def _thumbnail(entry: dict) -> str:
    """Mejor miniatura disponible de una entrada."""
    if entry.get("thumbnail"):
        return entry["thumbnail"]
    thumbs = entry.get("thumbnails") or []
    if thumbs:
        return thumbs[-1].get("url", "")
    vid = entry.get("id")
    if vid:
        return standard_thumbnail(vid)
    return ""


def search(query: str, max_results: int = 10) -> list[dict]:
    """Busca en YouTube. Devuelve [{id, title, url, uploader, thumbnail, duration}]."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)

    results = []
    for entry in (info.get("entries") or []):
        if not entry:
            continue
        results.append({
            "id": entry.get("id", ""),
            "title": entry.get("title", ""),
            "url": _watch_url(entry),
            "uploader": entry.get("uploader") or entry.get("channel") or "",
            "thumbnail": _thumbnail(entry),
            "duration": entry.get("duration"),
        })
    return results


def watch_url(video_id: str) -> str:
    """URL canónica de un vídeo a partir de su id."""
    return f"https://www.youtube.com/watch?v={video_id}"


def get_info(url: str) -> dict:
    """Metadatos de un vídeo: {title, uploader, thumbnail, duration}."""
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "title": info.get("title", ""),
        "uploader": info.get("uploader", ""),
        "thumbnail": info.get("thumbnail", ""),
        "duration": info.get("duration"),
    }


def is_youtube_url(url: str) -> bool:
    """True si `url` apunta a youtube.com / youtu.be / music.youtube.com."""
    m = re.match(r"^https?://(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", (url or "").strip(), re.I)
    return bool(m)


def is_playlist(url: str) -> bool:
    """True si el enlace es una playlist (`/playlist?list=` sin vídeo concreto)."""
    return "/playlist" in url and "list=" in url


def playlist_urls(playlist_url: str) -> list[str]:
    """URLs de los vídeos de una playlist de YouTube."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(playlist_url, download=False)
    return [u for e in (info.get("entries") or []) if e and (u := _watch_url(e))]


def first_result_url(query: str) -> Optional[str]:
    """URL del primer resultado de búsqueda (para resolver desde Spotify)."""
    results = search(query, max_results=1)
    return results[0]["url"] if results else None
