# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Rutas de la API: búsqueda, descarga (con progreso SSE) y biblioteca."""

from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from .. import config
from ..core import downloader, library, resolver, spotify, youtube
from . import schemas

router = APIRouter(prefix="/api")

# job_id -> asyncio.Queue de eventos de progreso
_jobs: dict[str, asyncio.Queue] = {}
# asyncio solo guarda referencias débiles a las tareas: sin esto se pueden recolectar a medias
_tasks: set[asyncio.Task] = set()


@router.get("/config")
async def get_config() -> dict:
    return {
        "spotify_enabled": config.spotify_enabled(),
        "download_dir": str(config.DOWNLOAD_DIR),
    }


@router.post("/search", response_model=list[schemas.SearchResult])
async def search(req: schemas.SearchRequest) -> list[schemas.SearchResult]:
    if req.source == "spotify":
        try:
            tracks = await asyncio.to_thread(spotify.search_tracks, req.query, req.limit)
        except Exception as e:  # noqa: BLE001 — se reporta al cliente
            raise HTTPException(status_code=502, detail=f"Spotify no disponible: {e}")
        return [
            schemas.SearchResult(
                title=t["title"], artist=t["artist"], thumbnail=t["thumbnail"],
                duration=t["duration"], source="spotify", spotify_url=t["spotify_url"],
            )
            for t in tracks
        ]

    try:
        results = await asyncio.to_thread(youtube.search, req.query, req.limit)
    except Exception as e:  # noqa: BLE001 — se reporta al cliente
        raise HTTPException(status_code=502, detail=f"YouTube no disponible: {e}")
    return [
        schemas.SearchResult(
            title=r["title"], url=r["url"], thumbnail=r["thumbnail"],
            duration=r["duration"], source="youtube",
        )
        for r in results
    ]


def _label(item: schemas.DownloadItem) -> str:
    """Nombre de fichero para la canción."""
    if item.artist:
        return f"{item.artist} - {item.title}"
    return item.title


async def _run_job(job_id: str, items: list[schemas.DownloadItem]) -> None:
    queue = _jobs[job_id]
    loop = asyncio.get_running_loop()
    dest = config.ensure_download_dir()
    total = len(items)

    for idx, item in enumerate(items):
        label = _label(item)

        def emit(ev: dict, idx=idx, label=label) -> None:
            # Se llama desde el hilo de yt-dlp: encolar de forma segura al loop
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"index": idx, "total": total, "title": label, **ev},
            )

        try:
            url = item.url
            if not url:
                url = await asyncio.to_thread(
                    resolver.resolve_to_youtube, item.title, item.artist or ""
                )
            if not url:
                emit({"status": "error", "percent": 0, "error": "no encontrado en YouTube"})
                continue
            emit({"status": "starting", "percent": 0})
            await asyncio.to_thread(downloader.download_audio, url, dest, label, emit)
        except Exception as e:  # noqa: BLE001
            emit({"status": "error", "percent": 0, "error": str(e)})

    queue.put_nowait(None)  # centinela: job terminado


@router.post("/download", response_model=schemas.DownloadResponse)
async def download(req: schemas.DownloadRequest) -> schemas.DownloadResponse:
    if not req.items:
        raise HTTPException(status_code=400, detail="No hay canciones que descargar")
    job_id = uuid.uuid4().hex[:12]
    _jobs[job_id] = asyncio.Queue()
    task = asyncio.create_task(_run_job(job_id, req.items))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return schemas.DownloadResponse(job_id=job_id)


@router.get("/progress/{job_id}")
async def progress(job_id: str) -> StreamingResponse:
    queue = _jobs.get(job_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="job desconocido")

    async def event_stream():
        try:
            while True:
                ev = await queue.get()
                if ev is None:
                    yield "event: done\ndata: {}\n\n"
                    break
                yield f"data: {json.dumps(ev)}\n\n"
        finally:
            _jobs.pop(job_id, None)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/library")
async def get_library() -> dict:
    folder = config.ensure_download_dir()
    return {
        "folder": str(folder),
        "items": library.list_library(folder),
        "duplicate_groups": library.find_duplicate_groups(folder),
    }


@router.post("/library/dedup")
async def dedup() -> dict:
    folder = config.ensure_download_dir()
    moved = await asyncio.to_thread(library.move_duplicates, folder)
    return {"moved": moved}
