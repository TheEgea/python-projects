# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""API JSON de la web de descargas (`/musica/api/*`): buscar en Spotify, encolar y ver progreso.

La autenticación (HTTP Basic con un usuario de Navidrome) la aplica `app.py` a todo `/musica*`.
"""

from __future__ import annotations

import io
import logging
import re
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ..core import spotify, youtube
from .jobs import Job, JobStore

log = logging.getLogger("gateway.webapi")

KINDS = ("artist", "album", "track")


class DownloadRequest(BaseModel):
    kind: str
    id: str


class YoutubeRequest(BaseModel):
    url: str


def _names_for(kind: str, ident: str) -> tuple[str, str]:
    """(nombre, artista) del elemento de Spotify; lanza si no existe."""
    if kind == "artist":
        a = spotify.artist(ident)
        return a["name"], a["name"]
    if kind == "album":
        al = spotify.album(ident)
        return al["name"], al["artist"]
    t = spotify.track(ident)
    return t["title"], t["artist"]


def job_dict(store: JobStore, job: Job) -> dict:
    """Job serializado para la web; los de artista llevan el progreso agregado de sus álbumes."""
    d = {"id": job.id, "kind": job.kind, "name": job.name, "artist": job.artist, "status": job.status,
         "done": job.done, "total": job.total, "errors": job.errors, "error": job.error,
         "requested_by": job.requested_by}
    if job.kind == "artist":
        d["done"], d["total"], d["errors"] = store.artist_progress(job.id)
    return d


def convert_mp3(path: Path, bitrate: str = "192k") -> bytes:
    """Convierte un fichero de audio a MP3 con ffmpeg y devuelve los bytes (para bajarlo al PC)."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vn", "-codec:a", "libmp3lame",
                        "-b:a", bitrate, "-id3v2_version", "3", "-f", "mp3", "-"],
                       capture_output=True, check=True)
    return r.stdout


_BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n]+')


def _safe_name(text: str) -> str:
    """Nombre de fichero para el navegador: sin caracteres prohibidos ni saltos."""
    return _BAD_CHARS.sub("-", text).strip() or "musica"


def _attachment(filename: str) -> str:
    """`Content-Disposition` para cualquier nombre: las cabeceras solo admiten latin-1,
    así que va una versión ASCII y el nombre real codificado (RFC 6266)."""
    ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=utf-8''{quote(filename)}"


def _downloadable(track: dict, music_dir: Path) -> Path | None:
    """Ruta del fichero de una pista si está bajada (o ya existía) y vive dentro de `music_dir`."""
    if track.get("status") not in ("done", "skipped") or not track.get("path"):
        return None
    p = Path(track["path"])
    try:
        p.resolve().relative_to(music_dir.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def make_router(store: JobStore, music_dir: Path) -> APIRouter:
    """Rutas de la web, cerradas sobre el `JobStore` compartido con el proxy.
    `music_dir`: raíz de la música; solo se sirven al PC ficheros que vivan dentro."""
    router = APIRouter(prefix="/musica/api")
    music_dir = Path(music_dir)

    @router.get("/search")
    async def search(q: str = Query(min_length=2, max_length=200)) -> dict:
        try:
            found = await run_in_threadpool(spotify.search_all, q, 8)
        except Exception as e:  # noqa: BLE001
            log.warning("búsqueda web '%s': %s → reserva YouTube", q, e)
            return await _youtube_search(q, warning=f"Spotify no disponible: {e}")
        return {"source": "spotify", "artists": found["artists"], "albums": found["albums"], "tracks": found["tracks"]}

    async def _youtube_search(q: str, warning: str) -> dict:
        """Reserva sin Spotify: solo canciones, con la URL del vídeo para `/download/youtube`."""
        try:
            found = await run_in_threadpool(youtube.search, q, 8)
        except Exception as e:  # noqa: BLE001
            log.warning("búsqueda YouTube '%s': %s", q, e)
            raise HTTPException(status_code=502, detail=f"{warning}; YouTube tampoco responde: {e}")
        tracks = [{"id": v["id"], "title": v["title"], "artist": v.get("uploader") or "YouTube", "album": "YouTube",
                   "url": v["url"], "image": v.get("thumbnail") or youtube.standard_thumbnail(v["id"]),
                   "duration": v.get("duration")} for v in found if v.get("id")]
        return {"source": "youtube", "warning": warning, "artists": [], "albums": [], "tracks": tracks}

    @router.post("/download")
    async def download(req: DownloadRequest) -> dict:
        if req.kind not in KINDS:
            raise HTTPException(status_code=400, detail=f"kind debe ser uno de {KINDS}")
        try:
            name, artist = await run_in_threadpool(_names_for, req.kind, req.id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=404, detail=f"No encontrado en Spotify: {e}")
        job, created = store.enqueue(req.kind, req.id, name, artist, "web")
        log.info("%s job %s %s '%s' pedido desde la web", "nuevo" if created else "ya existente",
                 job.id, req.kind, name)
        return {"job": job_dict(store, job), "created": created}

    @router.post("/download/youtube")
    async def download_youtube(req: YoutubeRequest) -> dict:
        url = req.url.strip()
        if not youtube.is_youtube_url(url):
            raise HTTPException(status_code=400, detail="No es un enlace de YouTube")
        try:
            info = await run_in_threadpool(youtube.get_info, url)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=404, detail=f"YouTube no devuelve el enlace: {e}")
        name = info.get("title") or url
        job, created = store.enqueue("youtube", url, name, info.get("uploader") or "YouTube", "web")
        log.info("%s job %s youtube '%s' pedido desde la web", "nuevo" if created else "ya existente", job.id, name)
        return {"job": job_dict(store, job), "created": created}

    @router.get("/jobs")
    async def jobs() -> dict:
        return {"jobs": [job_dict(store, j) for j in store.recent(50)]}

    @router.get("/jobs/{job_id}")
    async def job_detail(job_id: str) -> dict:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job no encontrado")
        d = job_dict(store, job)
        d["tracks"] = [{"n": n, "title": t["title"], "artist": t["artist"], "status": t["status"], "error": t["error"],
                        "file": _downloadable(t, music_dir) is not None}
                       for n, t in enumerate(store.tracks(job.id))]
        if job.kind == "artist":
            d["albums"] = [job_dict(store, k) for k in store.children(job.id)]
        return d

    # --- bajar al PC (además de a Navidrome) ------------------------------
    def _job_or_404(job_id: str) -> Job:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job no encontrado")
        return job

    @router.get("/jobs/{job_id}/tracks/{n}/file")
    async def track_file(job_id: str, n: int, format: str = Query("opus", pattern="^(opus|mp3)$")):
        """Sirve una pista ya bajada como descarga del navegador (`format=mp3` la convierte al vuelo)."""
        job = _job_or_404(job_id)
        tracks = store.tracks(job.id)
        if n < 0 or n >= len(tracks):
            raise HTTPException(status_code=404, detail="pista no encontrada")
        path = _downloadable(tracks[n], music_dir)
        if path is None:
            raise HTTPException(status_code=404, detail="la pista aún no está descargada")
        stem = _safe_name(f"{tracks[n]['artist']} - {tracks[n]['title']}")
        if format == "mp3":
            try:
                data = await run_in_threadpool(convert_mp3, path)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(status_code=500, detail=f"no se pudo convertir a MP3: {e}")
            return Response(data, media_type="audio/mpeg",
                            headers={"Content-Disposition": _attachment(f"{stem}.mp3")})
        media = "audio/ogg" if path.suffix.lower() == ".opus" else "audio/mpeg"
        return FileResponse(path, media_type=media, filename=f"{stem}{path.suffix.lower()}")

    @router.get("/jobs/{job_id}/zip")
    async def job_zip(job_id: str, format: str = Query("opus", pattern="^(opus|mp3)$")):
        """Todas las pistas bajadas de un job en un zip (`format=mp3` las convierte)."""
        job = _job_or_404(job_id)
        files = [(t, p) for t in store.tracks(job.id) if (p := _downloadable(t, music_dir))]
        if not files:
            raise HTTPException(status_code=404, detail="el job no tiene pistas descargadas todavía")

        def build() -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
                for t, p in files:
                    if format == "mp3":
                        z.writestr(p.with_suffix(".mp3").name, convert_mp3(p))
                    else:
                        z.write(p, p.name)
            return buf.getvalue()

        data = await run_in_threadpool(build)
        stem = _safe_name(f"{job.artist} - {job.name}" if job.artist else job.name)
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": _attachment(f"{stem}.zip")})

    return router
