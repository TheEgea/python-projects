# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Utilidades del protocolo Subsonic: ids sintéticos `dl:*`, canciones sintéticas y
manipulación de respuestas JSON/XML de Navidrome."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import Optional

from defusedxml.ElementTree import fromstring as safe_fromstring  # evita XXE / billion laughs

NS = "http://subsonic.org/restapi"
VERSION = "1.16.1"
DL_PREFIX = "dl:"
KINDS = ("artist", "album", "track", "youtube", "status")  # youtube: reserva cuando Spotify falla

ET.register_namespace("", NS)


def parse_dl_id(value: str) -> Optional[tuple[str, str]]:
    """'dl:album:xyz' -> ('album', 'xyz'); None si no es un id sintético válido."""
    if not value or not value.startswith(DL_PREFIX):
        return None
    parts = value.split(":", 2)
    if len(parts) != 3 or parts[1] not in KINDS or not parts[2]:
        return None
    return parts[1], parts[2]


def make_dl_id(kind: str, ident: str) -> str:
    return f"{DL_PREFIX}{kind}:{ident}"


def synthetic_song(id_: str, title: str, artist: str, album: str = "Descargar",
                   year: Optional[int] = None, playable: bool = True) -> dict:
    """Objeto `song` mínimo que Tempo/Subsonic aceptan en resultados de búsqueda."""
    song = {
        "id": id_, "parent": "dl", "isDir": False, "title": title, "album": album,
        "artist": artist, "track": 1, "coverArt": id_, "size": 24000,
        "contentType": "audio/ogg", "suffix": "opus", "duration": 3, "bitRate": 64,
        "path": f"Descargar/{title}.opus", "discNumber": 1, "albumId": "dl",
        "artistId": "dl", "type": "music", "isVideo": False, "mediaType": "song",
    }
    if year:
        song["year"] = year
    return song


def response_format(params: dict) -> str:
    return "json" if str(params.get("f", "")).lower() in ("json", "jsonp") else "xml"


def is_ok(body: bytes, fmt: str) -> bool:
    """True solo si la respuesta Subsonic es `status="ok"` (una credencial mala llega como HTTP 200)."""
    try:
        if fmt == "json":
            return json.loads(body)["subsonic-response"]["status"] == "ok"
        return safe_fromstring(body).get("status") == "ok"
    except Exception:  # noqa: BLE001 — ante la duda, no se considera autenticado
        return False


def _search_key(payload: dict) -> Optional[str]:
    for k in ("searchResult3", "searchResult2"):
        if k in payload:
            return k
    return None


def is_empty_search(body: bytes, fmt: str) -> bool:
    """True solo si la respuesta es una búsqueda válida sin artistas, álbumes ni canciones."""
    try:
        if fmt == "json":
            payload = json.loads(body)["subsonic-response"]
            key = _search_key(payload)
            if key is None or payload.get("status") != "ok":
                return False
            res = payload.get(key) or {}
            return not any(res.get(k) for k in ("artist", "album", "song"))
        root = safe_fromstring(body)
        if root.get("status") != "ok":
            return False
        for key in ("searchResult3", "searchResult2"):
            node = root.find(f"{{{NS}}}{key}")
            if node is not None:
                return len(list(node)) == 0
        return False
    except Exception:  # noqa: BLE001 — cuerpo inesperado: no interceptar
        return False


def artist_names(body: bytes, fmt: str) -> list[str]:
    """Nombres de los artistas que trae una respuesta de búsqueda (`[]` si no hay o no se entiende)."""
    try:
        if fmt == "json":
            payload = json.loads(body)["subsonic-response"]
            key = _search_key(payload)
            res = (payload.get(key) or {}) if key else {}
            return [a.get("name", "") for a in res.get("artist", []) if a.get("name")]
        root = safe_fromstring(body)
        for key in ("searchResult3", "searchResult2"):
            node = root.find(f"{{{NS}}}{key}")
            if node is not None:
                return [a.get("name") for a in node.findall(f"{{{NS}}}artist") if a.get("name")]
        return []
    except Exception:  # noqa: BLE001
        return []


def _song_xml(song: dict) -> ET.Element:
    el = ET.Element(f"{{{NS}}}song")
    for k, v in song.items():
        el.set(k, str(v).lower() if isinstance(v, bool) else str(v))
    return el


def inject_songs(body: bytes, fmt: str, songs: list[dict]) -> bytes:
    """Devuelve `body` con `songs` añadidas al final de la lista de canciones."""
    if not songs:
        return body
    if fmt == "json":
        data = json.loads(body)
        payload = data["subsonic-response"]
        key = _search_key(payload) or "searchResult3"
        res = payload.setdefault(key, {}) or {}
        res.setdefault("song", []).extend(songs)
        payload[key] = res
        return json.dumps(data, ensure_ascii=False).encode("utf-8")
    root = safe_fromstring(body)
    node = None
    for key in ("searchResult3", "searchResult2"):
        node = root.find(f"{{{NS}}}{key}")
        if node is not None:
            break
    if node is None:
        node = ET.SubElement(root, f"{{{NS}}}searchResult3")
    for s in songs:
        node.append(_song_xml(s))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def envelope(fmt: str, payload: Optional[dict] = None,
             error: Optional[tuple[int, str]] = None) -> tuple[bytes, str]:
    """Respuesta Subsonic propia del gateway: (cuerpo, content-type)."""
    if fmt == "json":
        resp = {"status": "failed" if error else "ok", "version": VERSION,
                "type": "navidrome", "openSubsonic": True}
        if error:
            resp["error"] = {"code": error[0], "message": error[1]}
        if payload:
            resp.update(payload)
        return json.dumps({"subsonic-response": resp}).encode("utf-8"), "application/json; charset=utf-8"
    root = ET.Element(f"{{{NS}}}subsonic-response", status="failed" if error else "ok",
                      version=VERSION, type="navidrome", openSubsonic="true")
    if error:
        ET.SubElement(root, f"{{{NS}}}error", code=str(error[0]), message=error[1])
    for k, v in (payload or {}).items():
        if isinstance(v, dict):
            el = ET.SubElement(root, f"{{{NS}}}{k}")
            for kk, vv in v.items():
                el.set(kk, str(vv).lower() if isinstance(vv, bool) else str(vv))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), "application/xml; charset=utf-8"
