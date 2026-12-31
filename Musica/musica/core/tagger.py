# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Escritura de etiquetas y carátula con mutagen (Opus/Vorbis comments y MP3/ID3).

Navidrome organiza la biblioteca por etiquetas, no por nombres de fichero: sin esto
todo aparecería como "Unknown Artist / Unknown Album".
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

from mutagen.flac import Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK
from mutagen.oggopus import OggOpus


@dataclass
class TrackMeta:
    title: str
    artist: str
    album_artist: str
    album: str
    track: int = 0
    track_total: int = 0
    disc: int = 1
    year: str = ""
    comment: str = ""


def _artists(artist: str) -> list[str]:
    """"Nimbo, Vera Sol" → ["Nimbo", "Vera Sol"] (un solo valor si no hay comas)."""
    return [a.strip() for a in artist.split(",") if a.strip()] or [artist]


def _track_str(meta: TrackMeta) -> str:
    return f"{meta.track}/{meta.track_total}" if meta.track_total else str(meta.track)


def _write_opus(path: Path, meta: TrackMeta, cover: bytes | None, cover_mime: str) -> None:
    f = OggOpus(str(path))
    f["title"] = meta.title
    f["artist"] = _artists(meta.artist)  # multivalor
    f["albumartist"] = meta.album_artist
    f["album"] = meta.album
    f["tracknumber"] = str(meta.track)
    if meta.track_total:
        f["tracktotal"] = str(meta.track_total)
    f["discnumber"] = str(meta.disc)
    if meta.year:
        f["date"] = meta.year
    if meta.comment:
        f["comment"] = meta.comment
    if cover:
        pic = Picture()
        pic.type = 3  # portada
        pic.mime = cover_mime
        pic.data = cover
        f["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
    f.save()


def _write_mp3(path: Path, meta: TrackMeta, cover: bytes | None, cover_mime: str) -> None:
    tags = ID3()  # tag nuevo: al guardar sustituye cualquier ID3v2 previo del fichero
    tags.add(TIT2(encoding=3, text=meta.title))
    tags.add(TPE1(encoding=3, text=meta.artist))
    tags.add(TPE2(encoding=3, text=meta.album_artist))
    tags.add(TALB(encoding=3, text=meta.album))
    tags.add(TRCK(encoding=3, text=_track_str(meta)))
    tags.add(TPOS(encoding=3, text=str(meta.disc)))
    if meta.year:
        tags.add(TDRC(encoding=3, text=meta.year))
    if meta.comment:
        tags.add(COMM(encoding=3, lang="spa", desc="", text=meta.comment))
    if cover:
        tags.add(APIC(encoding=3, mime=cover_mime, type=3, desc="Cover", data=cover))
    tags.save(str(path), v2_version=3)


def write_tags(path, meta: TrackMeta, cover: bytes | None = None,
               cover_mime: str = "image/jpeg") -> None:
    """Escribe las etiquetas en el fichero según su extensión (.opus o .mp3)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".opus":
        _write_opus(p, meta, cover, cover_mime)
    elif ext == ".mp3":
        _write_mp3(p, meta, cover, cover_mime)
    else:
        raise ValueError(f"Formato no soportado para etiquetar: {ext}")


def read_tags(path) -> dict:
    """Lee las etiquetas principales (uso en tests y diagnóstico)."""
    p = Path(path)
    if p.suffix.lower() == ".opus":
        f = OggOpus(str(p))
        g = lambda k: (f.get(k) or [""])[0]  # noqa: E731
        return {"title": g("title"), "artist": g("artist"), "albumartist": g("albumartist"),
                "album": g("album"), "tracknumber": g("tracknumber"), "date": g("date"),
                "has_cover": bool(f.get("metadata_block_picture"))}
    tags = ID3(str(p))
    g = lambda k: str(tags[k].text[0]) if k in tags else ""  # noqa: E731
    return {"title": g("TIT2"), "artist": g("TPE1"), "albumartist": g("TPE2"),
            "album": g("TALB"), "tracknumber": g("TRCK"), "date": g("TDRC"),
            "has_cover": any(k.startswith("APIC") for k in tags.keys())}
