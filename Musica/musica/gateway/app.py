# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Aplicación FastAPI del gateway: intercepta búsquedas vacías e ids `dl:*`, reenvía el resto."""

from __future__ import annotations

import base64
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from ..core import spotify, youtube
from . import config, proxy, subsonic, webapi
from .catalog import Catalog, similar
from .jobs import JobStore
from .workers import DownloadManager

log = logging.getLogger("gateway.app")

SEARCH_PATHS = ("/rest/search3", "/rest/search3.view", "/rest/search2", "/rest/search2.view")


def _fetch_bytes(client: httpx.AsyncClient, url: str) -> tuple[bytes, str]:
    """Descarga síncrona pequeña (carátulas). Separada para poder simularla en tests."""
    r = httpx.get(url, timeout=15, follow_redirects=True)
    r.raise_for_status()
    return r.content, r.headers.get("content-type", "image/jpeg")


class _WebAuth:
    """Exige HTTP Basic, con un usuario de Navidrome, en la web de descargas (`/musica*`).
    ASGI puro para no interponerse en el streaming del proxy."""

    def __init__(self, app, check):
        self.app, self.check = app, check

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/musica"):
            params = _basic_params(Request(scope).headers.get("authorization", ""))
            if params is None or not await self.check(params):
                challenge = {"WWW-Authenticate": 'Basic realm="Musica", charset="UTF-8"'}
                return await Response("Usuario de Navidrome requerido", 401, challenge)(scope, receive, send)
        await self.app(scope, receive, send)


def _basic_params(header: str) -> Optional[dict]:
    """Cabecera `Basic` -> parámetros Subsonic de un `ping`; None si falta o está mal formada."""
    scheme, _, value = header.partition(" ")
    try:
        user, sep, password = base64.b64decode(value, validate=True).decode("utf-8").partition(":")
    except ValueError:
        return None
    if scheme.lower() != "basic" or not (sep and user and password):
        return None
    return {"u": user, "p": "enc:" + password.encode("utf-8").hex(), "v": subsonic.VERSION, "c": "musica-web"}


def create_app(upstream_client: Optional[httpx.AsyncClient] = None, store: Optional[JobStore] = None,
               catalog: Optional[Catalog] = None, manager: Optional[DownloadManager] = None,
               tone_path: Optional[Path] = None, start_workers: bool = True,
               music_dir: Optional[Path] = None) -> FastAPI:
    """Construye la app. Todos los colaboradores son inyectables (tests sin red ni disco)."""
    music_dir = Path(music_dir or config.MUSIC_DIR)
    client = upstream_client or httpx.AsyncClient(base_url=config.UPSTREAM, timeout=httpx.Timeout(None, connect=10))
    store = store or JobStore(config.DB_PATH)
    catalog = catalog or Catalog()
    manager = manager or DownloadManager(store, config.MUSIC_DIR, config.FORMAT,
                                         config.ALBUM_WORKERS, config.TRACK_THREADS,
                                         max_albums=config.MAX_ALBUMS)
    tone = tone_path or config.TONE_PATH

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_workers:
            manager.start()
        yield
        manager.stop()
        await client.aclose()

    app = FastAPI(title="navidrome-gw", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    # ---------------------------------------------------------------- helpers
    async def _auth_ok(credentials) -> bool:
        """Valida unas credenciales Subsonic con un `ping` a Navidrome."""
        params = {k: v for k, v in credentials.items() if k not in ("id", "query", "size")}
        params["f"] = "json"
        try:
            r = await client.get("/rest/ping", params=params)
            return r.json()["subsonic-response"]["status"] == "ok"
        except Exception as e:  # noqa: BLE001
            log.warning("ping de autenticación falló: %s", e)
            return False

    def _status_songs(query: str) -> list[dict]:
        """Canciones sintéticas `dl:status:*` con el progreso de los jobs activos que casan con `query`."""
        songs = []
        for job in store.active():
            if job.parent_id or max(similar(query, job.artist), similar(query, job.name)) < config.FUZZY:
                continue
            if job.kind == "artist":
                done, total, errors = store.artist_progress(job.id)
                text = f"⏳ {job.name} · descargando {done}/{total} álbumes"
            else:
                done, total, errors = job.done, job.total, job.errors
                text = f"⏳ {job.name} · descargando {done}/{total} temas"
            if errors:
                text += f" · {errors} errores"
            if job.status == "queued":
                text = text.replace("descargando", "en cola")
            songs.append(subsonic.synthetic_song(subsonic.make_dl_id("status", job.id), text, job.artist,
                                                 album="Descargas"))
        return songs

    async def _search(request: Request) -> Response:
        """search2/search3: si Navidrome no devuelve nada, añade ofertas de descarga y estado de jobs."""
        params = dict(request.query_params)
        fmt = subsonic.response_format(params)
        upstream = await proxy.fetch(client, request)
        query = (params.get("query") or "").strip()
        # sin credenciales válidas no se añade nada ni se encola: la respuesta de Navidrome pasa tal cual
        if upstream.status_code != 200 or not query or not subsonic.is_ok(upstream.content, fmt):
            return proxy.passthrough(upstream)
        body = upstream.content
        try:
            extra: list[dict] = []
            if config.AUTO_SEARCH and len(query) >= config.AUTO_MIN_QUERY:
                await run_in_threadpool(_auto_download, query, params.get("u", ""))
            if len(query) >= config.MIN_QUERY:
                # Spotify es red: fuera del event loop o una llamada lenta congela todo el gateway
                if subsonic.is_empty_search(body, fmt):
                    offers = await run_in_threadpool(catalog.offers, query)
                    extra += catalog.songs(_without_active(offers))
                else:
                    local = subsonic.artist_names(body, fmt)
                    if local:
                        offers = await run_in_threadpool(catalog.missing_offers, query, local)
                        extra += catalog.songs(_without_active(offers))
            extra += _status_songs(query)
            new_body = subsonic.inject_songs(body, fmt, extra) if extra else None
        except Exception as e:  # noqa: BLE001 — la búsqueda normal nunca se rompe por el gateway
            log.warning("no se pudo enriquecer la búsqueda '%s': %s", query, e)
            new_body = None
        return proxy.passthrough(upstream, new_body)

    def _without_active(offers: list) -> list:
        """Quita las ofertas de artistas que ya tienen job en curso: el ⏳ de estado las sustituye."""
        activos = {j.spotify_id for j in store.active() if j.kind == "artist"}
        return [o for o in offers if not (o.kind == "artist" and o.spotify_id in activos)]

    def _auto_download(query: str, user: str) -> None:
        """Si la consulta es el nombre de un artista, encola su descarga sin esperar al play.
        Una vez por artista y ventana (`AUTO_WINDOW`); el job salta lo que ya existe y el
        tope `MAX_ALBUMS` frena las discografías enormes."""
        try:
            artist = catalog.auto_artist(query, config.AUTO_FUZZY)
            if artist is None or not store.auto_allowed(artist["id"], config.AUTO_WINDOW):
                return
            job, created = store.enqueue("artist", artist["id"], artist["name"], artist["name"], user or "auto")
            if created:
                log.info("auto: '%s' → job %s artista '%s'", query, job.id, artist["name"])
        except Exception as e:  # noqa: BLE001 — la búsqueda nunca se rompe por el auto
            log.warning("auto-descarga de '%s': %s", query, e)

    def _names_for(kind: str, ident: str) -> tuple[str, str]:
        """(nombre, artista) para el job, consultando Spotify (o YouTube); `(ident, "")` si falla."""
        try:
            if kind == "youtube":
                info = youtube.get_info(youtube.watch_url(ident))
                return info.get("title") or ident, info.get("uploader") or "YouTube"
            if kind == "artist":
                a = spotify.artist(ident)
                return a["name"], a["name"]
            if kind == "album":
                al = spotify.album(ident)
                return al["name"], al["artist"]
            t = spotify.track(ident)
            return t["title"], t["artist"]
        except Exception as e:  # noqa: BLE001
            log.warning("nombres de %s:%s no disponibles: %s", kind, ident, e)
            return ident, ""

    async def _dl_request(request: Request, method: str, kind: str, ident: str) -> Response:
        """Atiende cualquier método Subsonic cuyo `id` sea sintético (`dl:*`); Navidrome nunca lo ve."""
        params = dict(request.query_params)
        fmt = subsonic.response_format(params)
        dl_id = params["id"]
        if not await _auth_ok(request.query_params):
            body, ct = subsonic.envelope(fmt, error=(40, "Wrong username or password"))
            return Response(body, media_type=ct)
        if method.startswith("stream") or method.startswith("download"):
            if kind == "status":
                return FileResponse(tone, media_type="audio/ogg")
            name, artist = await run_in_threadpool(_names_for, kind, ident)
            # los jobs `youtube` guardan la URL del vídeo como id (mismo pipeline que la web)
            job_id = youtube.watch_url(ident) if kind == "youtube" else ident
            job, created = store.enqueue(kind, job_id, name, artist, params.get("u", ""))
            log.info("%s job %s %s '%s' pedido por %s", "nuevo" if created else "ya existente",
                     job.id, kind, name, params.get("u"))
            return FileResponse(tone, media_type="audio/ogg")
        if method.startswith("getCoverArt"):
            url = catalog.cover_url(dl_id)
            if url:
                try:
                    data, ct = await run_in_threadpool(_fetch_bytes, client, url)
                    return Response(data, media_type=ct)
                except Exception as e:  # noqa: BLE001
                    log.warning("carátula %s: %s", dl_id, e)
            return Response(status_code=404)
        if method.startswith("getSong"):
            name, artist = await run_in_threadpool(_names_for, kind, ident)
            body, ct = subsonic.envelope(fmt, {"song": subsonic.synthetic_song(dl_id, f"⬇ {name}", artist)})
            return Response(body, media_type=ct)
        body, ct = subsonic.envelope(fmt)  # scrobble, star, getLyrics, ... -> ok vacío
        return Response(body, media_type=ct)

    # ---------------------------------------------------------------- web de descargas (/musica/)
    # Registradas antes del catch-all: Navidrome no usa la ruta /musica.
    app.add_middleware(_WebAuth, check=_auth_ok)
    app.include_router(webapi.make_router(store, music_dir))
    app.mount("/musica", StaticFiles(directory=str(config.WEB_DIR), html=True), name="musica-web")

    # ---------------------------------------------------------------- rutas
    @app.api_route("/{path:path}", methods=["GET", "POST", "HEAD", "PUT", "PATCH", "DELETE", "OPTIONS"])
    async def any_route(path: str, request: Request):
        p = request.url.path
        if p in SEARCH_PATHS:
            return await _search(request)
        if p.startswith("/rest/"):
            parsed = subsonic.parse_dl_id(request.query_params.get("id", ""))
            if parsed:
                return await _dl_request(request, p[len("/rest/"):], *parsed)
        return await proxy.forward(client, request)

    app.state.store, app.state.catalog, app.state.manager = store, catalog, manager
    return app
