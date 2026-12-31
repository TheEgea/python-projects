# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Cliente de Spotify (Client Credentials): solo lectura de metadatos.

Spotify NO permite descargar el audio completo. Se usa para leer metadatos
(tracks de una búsqueda, playlist o artista) y luego cada tema se resuelve a
YouTube (`resolver.py`) para descargar el audio con yt-dlp.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Optional

from spotipy import Spotify
from spotipy.cache_handler import MemoryCacheHandler
from spotipy.exceptions import SpotifyException
from spotipy.oauth2 import SpotifyClientCredentials

from .. import config

log = logging.getLogger(__name__)

_client: Optional[Spotify] = None
# Cortacircuitos: por endpoint ("artists/{id}/albums", "search", …) → epoch hasta el que Spotify
# nos tiene limitados (429). Spotify limita por endpoint: un 429 en álbumes no afecta a la búsqueda.
_blocked_until: dict[str, float] = {}
MIN_INTERVAL = float(os.getenv("SPOTIFY_MIN_INTERVAL", "0.4"))  # s entre llamadas (protege el rate limit)
_last_call: float = 0.0
_throttle = threading.Lock()


class SpotifyRateLimited(RuntimeError):
    """Spotify ha devuelto 429 (Retry-After) y aún no ha vencido el plazo."""


def rate_limited_for(endpoint: str = "") -> float:
    """Segundos que faltan para volver a llamar a ese endpoint (0 si no hay bloqueo);
    sin `endpoint`, el mayor bloqueo vigente de cualquier endpoint."""
    now = time.time()
    if endpoint:
        return max(0.0, _blocked_until.get(endpoint, 0.0) - now)
    return max([0.0] + [until - now for until in _blocked_until.values()])


def _endpoint(url: str) -> str:
    """Familia del endpoint de una URL de la API: `artists/abc123/albums` → `artists/{id}/albums`."""
    path = url.split("api.spotify.com/v1/")[-1].split("?")[0].strip("/")
    return re.sub(r"^(artists|albums|tracks|playlists|users)/[^/]+", lambda m: m.group(1) + "/{id}", path)


class _Client(Spotify):
    """spotipy con cortacircuitos: un 429 no se reintenta (spotipy dormiría el
    `Retry-After` entero, horas, dentro del hilo que llama) sino que se recuerda
    el plazo y todas las llamadas fallan al instante hasta que venza."""

    def _internal_call(self, method, url, payload, params):
        global _last_call
        endpoint = _endpoint(url)
        remaining = rate_limited_for(endpoint)
        if remaining > 0:
            raise SpotifyRateLimited(f"Spotify limitado (429) en {endpoint}: reintentar en "
                                     f"{int(remaining // 60)} min ({int(remaining)} s)")
        with _throttle:  # serializa y espacia las llamadas de todos los hilos
            wait = _last_call + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last_call = time.monotonic()
        try:
            return super()._internal_call(method, url, payload, params)
        except SpotifyException as e:
            if e.http_status == 429:
                retry_after = _retry_after(getattr(e, "headers", None))
                _blocked_until[endpoint] = time.time() + retry_after
                log.warning("Spotify 429 en %s: bloqueo de %d s (%d min)", endpoint, retry_after, retry_after // 60)
                raise SpotifyRateLimited(f"Spotify limitado (429) en {endpoint}: reintentar en "
                                         f"{retry_after // 60} min ({retry_after} s)") from e
            raise


def _retry_after(headers) -> int:
    """Segundos del `Retry-After` (mínimo 30 s si falta o no es numérico)."""
    try:
        return max(30, int((headers or {}).get("Retry-After", 0)))
    except (TypeError, ValueError):
        return 30


def _get_client() -> Spotify:
    """Devuelve un cliente Spotify autenticado (Client Credentials)."""
    global _client
    if not config.spotify_enabled():
        raise RuntimeError(
            "Spotify no está configurado: define SPOTIPY_CLIENT_ID y "
            "SPOTIPY_CLIENT_SECRET en el .env de la raíz."
        )
    if _client is None:
        # Token en memoria: el fichero `.cache` por defecto no se puede escribir en el
        # contenedor (cwd de root) y sin caché spotipy pediría un token por llamada.
        auth = SpotifyClientCredentials(
            client_id=config.SPOTIPY_CLIENT_ID,
            client_secret=config.SPOTIPY_CLIENT_SECRET,
            cache_handler=MemoryCacheHandler(),
        )
        # Sin reintentos: spotipy reintenta los 429 (y 5xx) durmiendo el Retry-After
        # completo; aquí el 429 debe ser una excepción inmediata (ver _Client).
        _client = _Client(auth_manager=auth, requests_timeout=10, retries=0, status_retries=0,
                          status_forcelist=(500, 502, 503, 504))  # 429 fuera: llega como excepción con Retry-After
    return _client


def _normalize(track: dict) -> dict:
    """Normaliza un objeto track de Spotify al formato interno."""
    album = track.get("album", {}) or {}
    images = album.get("images") or []
    return {
        "title": track.get("name", ""),
        "artist": ", ".join(a["name"] for a in track.get("artists", [])),
        "album": album.get("name", ""),
        "spotify_url": (track.get("external_urls") or {}).get("spotify", ""),
        "thumbnail": images[0]["url"] if images else "",
        "duration": round(track["duration_ms"] / 1000) if track.get("duration_ms") else None,
    }


def _extract_id(url_or_id: str, kind: str) -> str:
    """Extrae el ID de una URL de Spotify (o lo devuelve si ya es un ID)."""
    m = re.search(rf"{kind}[/:]([A-Za-z0-9]+)", url_or_id)
    return m.group(1) if m else url_or_id


def search_tracks(query: str, limit: int = 10) -> list[dict]:
    """Busca canciones en Spotify."""
    results = _get_client().search(q=query, type="track", limit=limit)
    items = results.get("tracks", {}).get("items", [])
    return [_normalize(t) for t in items]


def playlist_tracks(playlist_url_or_id: str, limit: int = 50) -> list[dict]:
    """Devuelve las canciones de una playlist de Spotify."""
    pid = _extract_id(playlist_url_or_id, "playlist")
    results = _get_client().playlist_items(pid, limit=limit)
    tracks = []
    for item in results.get("items", []):
        track = item.get("track")
        if track:
            tracks.append(_normalize(track))
    return tracks


def artist_top_tracks(artist_query: str, country: str = "ES") -> list[dict]:
    """Devuelve los temas más populares de un artista (por nombre o ID)."""
    client = _get_client()
    # Si no es un ID, buscamos el artista por nombre
    if re.fullmatch(r"[A-Za-z0-9]{22}", artist_query):
        artist_id = artist_query
    else:
        found = client.search(q=artist_query, type="artist", limit=1)
        items = found.get("artists", {}).get("items", [])
        if not items:
            return []
        artist_id = items[0]["id"]
    top = client.artist_top_tracks(artist_id, country=country)
    return [_normalize(t) for t in top.get("tracks", [])]


# ---------------------------------------------------------------------------
# Lecturas de catálogo para el gateway (artista / álbum / pista completos)
# ---------------------------------------------------------------------------

def _image(obj: dict) -> str:
    """Devuelve la URL de la primera imagen del objeto, o cadena vacía si no hay."""
    images = obj.get("images") or []
    return images[0]["url"] if images else ""


def _year(obj: dict) -> str:
    """Extrae el año (4 dígitos) de la fecha de publicación del objeto."""
    return (obj.get("release_date") or "")[:4]


def _artist_dict(a: dict) -> dict:
    """Normaliza un objeto artist de Spotify al formato interno {id,name,image}."""
    return {"id": a["id"], "name": a.get("name", ""), "image": _image(a)}


def _first_artist(obj: dict) -> str:
    """Nombre del primer artista de un álbum o pista ('' si no hay)."""
    artists = obj.get("artists") or []
    return artists[0].get("name", "") if artists else ""


def _album_dict(al: dict) -> dict:
    """Normaliza un objeto album de Spotify al formato interno del gateway."""
    return {
        "id": al["id"],
        "name": al.get("name", ""),
        "artist": ", ".join(x["name"] for x in al.get("artists", [])),
        # carpeta y tag albumartist: solo el primero (una carpeta por artista principal)
        "album_artist": _first_artist(al),
        "year": _year(al),
        "image": _image(al),
        "total_tracks": al.get("total_tracks", 0),
        # "album" | "single" | "appears_on" | "compilation": en appears_on el artista es invitado
        "group": al.get("album_group") or al.get("album_type") or "album",
    }


def _track_dict(t: dict, album: Optional[dict] = None) -> dict:
    """Normaliza un objeto track de Spotify al formato interno del gateway."""
    al = album or t.get("album") or {}
    return {
        "id": t["id"],
        "title": t.get("name", ""),
        "artist": ", ".join(x["name"] for x in t.get("artists", [])),
        "album": al.get("name", ""),
        "album_id": al.get("id", ""),
        "album_artist": _first_artist(al) or _first_artist(t),
        "year": _year(al),
        "image": _image(al),
        "duration": round(t["duration_ms"] / 1000) if t.get("duration_ms") else None,
        "track": t.get("track_number", 0),
        "disc": t.get("disc_number", 1),
        "track_total": al.get("total_tracks", 0),
    }


def search_all(query: str, limit: int = 5) -> dict:
    """Busca artistas, álbumes y canciones en una sola llamada."""
    r = _get_client().search(q=query, type="artist,album,track", limit=limit)
    return {
        "artists": [_artist_dict(a) for a in r.get("artists", {}).get("items", [])],
        "albums": [_album_dict(a) for a in r.get("albums", {}).get("items", [])],
        "tracks": [_track_dict(t) for t in r.get("tracks", {}).get("items", [])],
    }


def artist(artist_id: str) -> dict:
    """Devuelve los datos básicos de un artista por su ID de Spotify."""
    return _artist_dict(_get_client().artist(artist_id))


def album(album_id: str) -> dict:
    """Devuelve los datos básicos de un álbum por su ID de Spotify."""
    return _album_dict(_get_client().album(album_id))


def track(track_id: str) -> dict:
    """Devuelve los datos completos de una pista por su ID de Spotify."""
    return _track_dict(_get_client().track(track_id))


def _paged(fetch) -> list[dict]:
    """Agota una lista paginada de Spotify (`fetch(offset) -> {"items": [...]}`)."""
    items, offset = [], 0
    while True:
        page = fetch(offset).get("items", [])
        if not page:
            return items
        items.extend(page)
        offset += len(page)


def artist_albums(artist_id: str, appears_on: bool = False) -> list[dict]:
    """Álbumes y singles/EPs del artista, sin reediciones duplicadas por nombre.

    Con `appears_on` añade los discos de otros en los que participa
    (`group == "appears_on"`); de esos solo interesan sus pistas
    (`album_tracks(..., only_artist=artist_id)`)."""
    client = _get_client()
    groups = "album,single,appears_on" if appears_on else "album,single"
    # Spotify (2026-09) devuelve 400 "Invalid limit" en este endpoint con limit > 10.
    raw = _paged(lambda off: client.artist_albums(
        artist_id, include_groups=groups, limit=10, offset=off))
    seen, out = set(), []
    for al in raw:
        key = re.sub(r"[^a-z0-9]", "", al.get("name", "").lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(_album_dict(al))
    return out


def artist_albums_by_search(artist_name: str) -> list[dict]:
    """Reserva de `artist_albums` cuando `/artists/{id}/albums` está limitado (429 diario):
    álbumes y singles del artista vía el buscador (`artist:"Nombre"`, type=album, 10 por
    página: Spotify 2026-09 responde 400 "Invalid limit" con más), solo los que llevan
    al artista como autor del álbum, sin reediciones.
    No incluye colaboraciones (el buscador no las devuelve)."""
    client = _get_client()
    q = f'artist:"{artist_name}"'
    wanted = artist_name.strip().lower()
    seen, out = set(), []
    offset, total, empty_pages = 0, 1000, 0
    # El buscador es por relevancia y puede traer hasta 1000 discos de otros artistas
    # parecidos: se para en `total`, en el tope de offset de Spotify (1000) o tras 3
    # páginas seguidas sin nada del artista.
    while offset < min(total, 1000) and empty_pages < 3:
        page = client.search(q=q, type="album", limit=10, offset=offset).get("albums", {})
        items = page.get("items", [])
        if not items:
            break
        total = int(page.get("total") or total)
        found = 0
        for al in items:
            if not any(a.get("name", "").strip().lower() == wanted for a in al.get("artists", [])):
                continue
            found += 1
            key = re.sub(r"[^a-z0-9]", "", al.get("name", "").lower())
            if key in seen:
                continue
            seen.add(key)
            out.append(_album_dict(al))
        empty_pages = 0 if found else empty_pages + 1
        offset += len(items)
    return out


def artist_album_count(artist_id: str) -> int:
    """Nº de álbumes+singles del artista según Spotify (`total` de la primera página: 1 llamada)."""
    page = _get_client().artist_albums(artist_id, include_groups="album,single", limit=10, offset=0)
    return int(page.get("total") or len(page.get("items", [])))


def album_tracks(album_id: str, only_artist: str = "") -> list[dict]:
    """Pistas de un álbum con número, disco, total, año y carátula del álbum.

    `only_artist` (id de Spotify) deja solo las pistas en las que participa ese
    artista: para colaboraciones no se baja el disco entero del otro."""
    client = _get_client()
    al = client.album(album_id)
    raw = _paged(lambda off: client.album_tracks(album_id, limit=50, offset=off))
    if only_artist:
        raw = [t for t in raw if any(a.get("id") == only_artist for a in t.get("artists", []))]
    return [_track_dict(t, album=al) for t in raw]
