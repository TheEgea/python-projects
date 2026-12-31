# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Construcción de las ofertas "⬇ Descargar" a partir de Spotify, con filtro fuzzy."""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Optional

from rapidfuzz import fuzz

from ..core import spotify, youtube
from . import config, subsonic

log = logging.getLogger("gateway.catalog")

MAX_ARTISTS, MAX_ALBUMS, MAX_TRACKS = 1, 2, 3


def normalize(text: str) -> str:
    """Minúsculas, sin acentos/diacríticos y con espacios colapsados."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


def similar(a: str, b: str) -> int:
    """Similitud difusa (0-100) entre dos textos ya pasados por `normalize()`.

    `token_set_ratio` puro devuelve 100 en cuanto los tokens de `a` son un
    subconjunto de los de `b`, sin importar cuánto "ruido" adicional tenga `b`
    (p. ej. "asdf" dentro de "asdf movie song" puntuaría 100). Promediarlo con
    `ratio()` —que sí penaliza la diferencia de longitud— evita esos falsos
    positivos con consultas cortas, sin perder la tolerancia a palabras
    reordenadas o añadidas que aporta `token_set_ratio`.
    """
    na, nb = normalize(a), normalize(b)
    return int((fuzz.ratio(na, nb) + fuzz.token_set_ratio(na, nb)) / 2)


def short_title(text: str) -> str:
    """Título sin los sufijos habituales de Spotify: `" - Parte 1: Inicio"`,
    `" (feat. X)"`, `" [Remastered]"`. Si no queda nada, devuelve el original."""
    base = re.split(r"\s+-\s+|\s+[\(\[]", text or "", maxsplit=1)[0].strip()
    return base or text


def matches(query: str, threshold: int, *texts: str) -> bool:
    """`True` si `query` se parece (>= `threshold`) a alguno de `texts`."""
    return any(similar(query, t) >= threshold for t in texts if t)


@dataclass
class Offer:
    id: str
    kind: str
    spotify_id: str
    title: str      # texto que se muestra en Tempo
    artist: str
    name: str       # nombre real (artista, álbum o canción) para el job
    year: Optional[int]
    image: str


class Catalog:
    """Busca en Spotify y construye ofertas "⬇ Descargar" filtradas por similitud
    difusa con la consulta, con caché en memoria de carátulas y nº de álbumes."""

    def __init__(self, fuzzy: int = config.FUZZY, ttl: int = 600):
        self.fuzzy = fuzzy
        self.ttl = ttl
        self._covers: dict[str, str] = {}
        self._album_count: dict[str, tuple[float, int]] = {}
        self._searches: dict[str, tuple[float, dict]] = {}  # caché de search_all por consulta normalizada

    def _search(self, query: str) -> dict:
        """`spotify.search_all` con caché `ttl` por consulta (Tempo repite consultas al teclear)."""
        key, now = normalize(query), time.time()
        cached = self._searches.get(key)
        if cached and now - cached[0] < self.ttl:
            return cached[1]
        found = spotify.search_all(query, limit=5)
        self._searches[key] = (now, found)
        return found

    # --- ofertas ---------------------------------------------------------
    def _album_total(self, artist_id: str) -> int:
        now = time.time()
        cached = self._album_count.get(artist_id)
        if cached and now - cached[0] < self.ttl:
            return cached[1]
        try:
            n = spotify.artist_album_count(artist_id)
        except Exception as e:  # noqa: BLE001
            log.warning("artist_album_count(%s) falló: %s", artist_id, e)
            n = 0
        self._album_count[artist_id] = (now, n)
        return n

    def offers(self, query: str) -> list[Offer]:
        """Ofertas de descarga para `query`: como mucho 1 artista, 2 álbumes y 3
        canciones, todos con similitud >= `self.fuzzy` respecto a la consulta.
        Devuelve `[]` si Spotify falla (la búsqueda normal de Navidrome no se ve
        afectada)."""
        try:
            found = self._search(query)
        except Exception as e:  # noqa: BLE001
            log.warning("Spotify no disponible para '%s': %s → reserva YouTube", query, e)
            return self.youtube_offers(query)
        out: list[Offer] = []

        artists = [a for a in found["artists"] if similar(query, a["name"]) >= self.fuzzy][:MAX_ARTISTS]
        for a in artists:
            n = self._album_total(a["id"])
            label = f"({n} álbumes)" if n else ""
            out.append(self._offer("artist", a["id"], f"⬇ {a['name']} · Discografía completa {label}".strip(),
                                   a["name"], a["name"], None, a["image"]))

        albums = [al for al in found["albums"]
                  if matches(query, self.fuzzy, al["name"], f"{al['artist']} {al['name']}",
                             short_title(al["name"]), f"{al['artist']} {short_title(al['name'])}")]
        for al in albums[:MAX_ALBUMS]:
            out.append(self._offer("album", al["id"], f"⬇ {al['name']} · álbum ({al['total_tracks']} temas)",
                                   al["artist"], al["name"], _int(al["year"]), al["image"]))

        tracks = [t for t in found["tracks"]
                  if matches(query, self.fuzzy, t["title"], f"{t['artist']} {t['title']}",
                             short_title(t["title"]), f"{t['artist']} {short_title(t['title'])}")]
        for t in tracks[:MAX_TRACKS]:
            out.append(self._offer("track", t["id"], f"⬇ {t['title']} · canción",
                                   t["artist"], t["title"], _int(t["year"]), t["image"]))
        return out

    def youtube_offers(self, query: str, limit: int = 5) -> list[Offer]:
        """Reserva cuando Spotify falla: canciones de YouTube (`dl:youtube:<video>`),
        sin filtro difuso (YouTube ya ordena por relevancia). `[]` si YouTube falla."""
        try:
            found = youtube.search(query, max_results=limit)
        except Exception as e:  # noqa: BLE001
            log.warning("YouTube no disponible para '%s': %s", query, e)
            return []
        return [self._offer("youtube", v["id"], f"⬇ {v['title']} · YouTube ({v['uploader']})" if v.get("uploader")
                            else f"⬇ {v['title']} · YouTube", v.get("uploader") or "YouTube", v["title"], None,
                            v.get("thumbnail") or youtube.standard_thumbnail(v["id"]))
                for v in found if v.get("id")]

    def missing_offers(self, query: str, local_artists: list[str]) -> list[Offer]:
        """Oferta "bajar lo que falta" cuando la consulta es un artista que YA está en
        Navidrome (`local_artists` = artistas de su respuesta): una sola oferta de
        artista (el job salta lo que exista e incluye colaboraciones). `[]` si la
        consulta no coincide con ningún artista local o Spotify no lo encuentra/falla.
        No consulta Spotify si no hay artista local parecido."""
        local = [n for n in local_artists if similar(query, n) >= self.fuzzy]
        if not local:
            return []
        try:
            found = self._search(query)
        except Exception as e:  # noqa: BLE001
            log.warning("Spotify no disponible para '%s': %s", query, e)
            return []
        for a in found["artists"]:
            if any(similar(a["name"], n) >= self.fuzzy for n in local):
                return [self._offer("artist", a["id"], f"⬇ {a['name']} · bajar lo que falta (discografía + colaboraciones)",
                                    a["name"], a["name"], None, a["image"])]
        return []

    def auto_artist(self, query: str, threshold: int) -> Optional[dict]:
        """Artista de Spotify cuyo nombre coincide con la consulta (>= `threshold`), o None.
        Es lo que dispara la descarga automática al buscar; usa la misma caché que las ofertas."""
        try:
            found = self._search(query)
        except Exception as e:  # noqa: BLE001
            log.warning("Spotify no disponible para '%s': %s", query, e)
            return None
        for a in found["artists"]:
            if similar(query, a["name"]) >= threshold:
                return a
        return None

    def _offer(self, kind, sid, title, artist, name, year, image) -> Offer:
        id_ = subsonic.make_dl_id(kind, sid)
        if image:
            self._covers[id_] = image
        return Offer(id_, kind, sid, title, artist, name, year, image)

    def songs(self, offers: list[Offer]) -> list[dict]:
        """Convierte `offers` en canciones sintéticas Subsonic listas para inyectar."""
        return [subsonic.synthetic_song(o.id, o.title, o.artist, year=o.year) for o in offers]

    # --- carátulas -------------------------------------------------------
    def cover_url(self, dl_id: str) -> Optional[str]:
        """URL de la carátula de un id sintético `dl:*`: de caché, o consultando
        Spotify por tipo/id. `None` si el id no es válido o Spotify falla."""
        if dl_id in self._covers:
            return self._covers[dl_id]
        parsed = subsonic.parse_dl_id(dl_id)
        if not parsed or parsed[0] == "status":
            return None
        kind, sid = parsed
        if kind == "youtube":
            return youtube.standard_thumbnail(sid)
        try:
            obj = {"artist": spotify.artist, "album": spotify.album, "track": spotify.track}[kind](sid)
        except Exception as e:  # noqa: BLE001
            log.warning("cover_url(%s) falló: %s", dl_id, e)
            return None
        url = obj.get("image") or None
        if url:
            self._covers[dl_id] = url
        return url


def _int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
