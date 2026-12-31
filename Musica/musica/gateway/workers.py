# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Pool de descarga: N jobs de álbum en paralelo, M pistas por álbum, canciones sueltas primero."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

import httpx

from ..core import downloader, resolver, songkey, spotify, tagger, youtube
from .jobs import Job, JobStore

log = logging.getLogger("gateway.workers")


def _default_fetch_cover(url: str) -> Optional[bytes]:
    """Descarga la carátula de `url`; devuelve `None` (y avisa en el log) si falla."""
    try:
        r = httpx.get(url, timeout=15, follow_redirects=True)
        r.raise_for_status()
        return r.content
    except Exception as e:  # noqa: BLE001
        log.warning("carátula %s: %s", url, e)
        return None


class DownloadManager:
    """Ejecuta los jobs de `JobStore`: hasta `album_workers` jobs a la vez, `track_threads` pistas por job.

    El despachador (`start`) toma jobs de la cola con la prioridad de
    `JobStore.next_queued` (pistas sueltas antes que álbumes, y estos antes
    que artistas). Un job de artista solo encola sus álbumes como hijos y
    queda `running` hasta que todos terminan.
    """

    def __init__(self, store: JobStore, music_dir, audio_format: str = "opus",
                 album_workers: int = 4, track_threads: int = 3,
                 fetch_cover: Optional[Callable[[str], Optional[bytes]]] = None,
                 max_albums: int = 150):
        """`fetch_cover(url) -> bytes | None` permite inyectar la descarga de carátulas (por defecto httpx).
        `max_albums`: tope de álbumes (propios + colaboraciones) por job de artista; 0 = sin tope."""
        self.store = store
        self.music_dir = Path(music_dir)
        self.audio_format = audio_format
        self.track_threads = track_threads
        self.max_albums = max_albums
        self.fetch_cover = fetch_cover or _default_fetch_cover
        self._slots = ThreadPoolExecutor(max_workers=album_workers, thread_name_prefix="gw-job")
        self._sem = threading.Semaphore(album_workers)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # --- ciclo de vida ----------------------------------------------------
    def start(self) -> None:
        """Recupera los jobs que quedaron `running` y arranca el hilo despachador (daemon)."""
        self.store.recover()
        self._thread = threading.Thread(target=self._dispatch_loop, name="gw-dispatch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Detiene el despachador y cancela los jobs aún no iniciados (los en curso terminan solos)."""
        self._stop.set()
        self._slots.shutdown(wait=False, cancel_futures=True)

    def _dispatch_loop(self) -> None:
        """Bucle del despachador: espera un hueco libre, toma el siguiente job y lo lanza en el pool."""
        while not self._stop.is_set():
            if not self._sem.acquire(timeout=1):
                continue  # todos los huecos ocupados; reevaluar `_stop`
            job = None
            try:
                job = None if self._stop.is_set() else self.store.next_queued()
                if job is None:
                    self._sem.release()
                    self._stop.wait(1)
                    continue
                self._slots.submit(self._run_and_release, job)
            except Exception as e:  # noqa: BLE001  (pool cerrado, SQLite caído, …)
                self._sem.release()
                if job is not None:
                    self.store.set_status(job.id, "queued")
                if self._stop.is_set():
                    return
                log.exception("despachador: %s", e)
                self._stop.wait(1)

    def _run_and_release(self, job: Job) -> None:
        """Ejecuta `job` y libera su hueco del semáforo pase lo que pase."""
        try:
            self.run_job(job)
        finally:
            self._sem.release()

    # --- jobs -------------------------------------------------------------
    def run_job(self, job: Job) -> None:
        """Ejecuta un job de forma síncrona (lo usa el despachador; también sirve para tests).

        Cualquier excepción (Spotify caído, etc.) deja el job en `failed` con
        el mensaje de error. Si el job tiene padre, al terminar se comprueba
        si el padre puede cerrarse.
        """
        log.info("job %s %s '%s' (%s) por %s", job.id, job.kind, job.name, job.spotify_id, job.requested_by)
        try:
            if job.kind == "artist":
                self._run_artist(job)
            elif job.kind == "album":
                self._run_tracks(job, spotify.album_tracks(job.spotify_id, only_artist=job.only_artist))
            elif job.kind == "youtube":
                self._run_youtube(job)
            else:
                self._run_tracks(job, [spotify.track(job.spotify_id)])
        except Exception as e:  # noqa: BLE001
            log.exception("job %s falló", job.id)
            self.store.set_status(job.id, "failed", str(e))
        finally:
            if job.parent_id:
                self._maybe_finish_parent(job.parent_id)

    def _run_artist(self, job: Job) -> None:
        """Encola un job de álbum (hijo) por cada álbum del artista que falte en disco.

        Incluye las colaboraciones (`appears_on`), de las que solo se bajan sus
        pistas (`only_artist`). Los álbumes cuya carpeta ya tiene tantos ficheros
        como pistas no se encolan (ni se consultan a Spotify). Por encima de
        `max_albums` el job falla en vez de arrasar con discografías enormes.
        """
        try:
            albums = spotify.artist_albums(job.spotify_id, appears_on=True)
        except spotify.SpotifyRateLimited as e:
            # el listado por artista tiene cuota diaria; el buscador no → misma lista sin colaboraciones
            log.warning("artista '%s': %s → lista de álbumes por el buscador (sin colaboraciones)", job.name, e)
            albums = spotify.artist_albums_by_search(job.name)
        if self.max_albums and len(albums) > self.max_albums:
            raise RuntimeError(f"demasiados álbumes ({len(albums)} > tope {self.max_albums}): "
                               "usa la web /musica/ y elige álbumes")
        pending = [al for al in albums if not self._album_complete(al)]
        log.info("artista '%s': %d álbumes, %d ya completos, %d a bajar",
                 job.name, len(albums), len(albums) - len(pending), len(pending))
        for al in pending:
            only = job.spotify_id if al.get("group") == "appears_on" else ""
            self.store.enqueue("album", al["id"], al["name"], al.get("artist") or job.artist,
                               job.requested_by, parent_id=job.id, only_artist=only)
        if not pending:
            self.store.set_status(job.id, "done")
        # si hay hijos, el job artista sigue 'running' hasta que terminen (ver _maybe_finish_parent)

    def _album_complete(self, al: dict) -> bool:
        """True si la carpeta `<artista>/<álbum>` ya tiene al menos `total_tracks` ficheros de audio.
        Solo para álbumes propios: de una colaboración interesan pocas pistas de un disco ajeno."""
        total = al.get("total_tracks") or 0
        if al.get("group") == "appears_on" or total <= 0:
            return False
        folder = (self.music_dir / downloader._safe_stem(al.get("album_artist") or al.get("artist", ""))
                  / downloader._safe_stem(al["name"]))
        if not folder.is_dir():
            return False
        have = sum(1 for p in folder.iterdir() if p.is_file() and p.suffix.lower() == f".{self.audio_format}")
        return have >= total

    def _maybe_finish_parent(self, parent_id: str) -> None:
        """Marca `done` el job padre cuando todos sus hijos han terminado (`done` o `failed`)."""
        kids = self.store.children(parent_id)
        if kids and all(k.status in ("done", "failed") for k in kids):
            self.store.set_status(parent_id, "done")

    def _run_tracks(self, job: Job, tracks: list[dict]) -> None:
        """Registra las pistas del job y las procesa en paralelo (`track_threads` a la vez)."""
        self.store.add_tracks(job.id, tracks)
        pending = self.store.pending_tracks(job.id)
        cover = self.fetch_cover(pending[0]["cover_url"]) if pending and pending[0].get("cover_url") else None
        # Índice de lo que ya hay del artista: una lectura de disco por job, no por pista.
        artist = (pending[0].get("album_artist") if pending else "") or job.artist
        have = songkey.artist_index(self.music_dir, artist) if artist else {}
        with ThreadPoolExecutor(max_workers=self.track_threads, thread_name_prefix="gw-track") as pool:
            list(pool.map(lambda t: self.process_track(job.id, t, cover, have), pending))
        self.store.set_status(job.id, "done")

    # --- YouTube (vídeo o playlist, sin metadatos de Spotify) --------------
    def _run_youtube(self, job: Job) -> None:
        """Pistas = vídeos del enlace (`spotify_id` guarda la URL); van a `/_YouTube/<Título>.<ext>`."""
        urls = youtube.playlist_urls(job.spotify_id) if youtube.is_playlist(job.spotify_id) else [job.spotify_id]
        self.store.add_tracks(job.id, [{"id": u, "title": u, "artist": "", "album_artist": "YouTube",
                                        "album": "YouTube", "track": i} for i, u in enumerate(urls, 1)])
        pending = self.store.pending_tracks(job.id)
        with ThreadPoolExecutor(max_workers=self.track_threads, thread_name_prefix="gw-yt") as pool:
            list(pool.map(lambda t: self.process_youtube(job.id, t), pending))
        self.store.set_status(job.id, "done")

    def process_youtube(self, job_id: str, t: dict) -> str:
        """Descarga y etiqueta un vídeo de YouTube (`t["spotify_id"]` = URL); `done`/`skipped`/`error`."""
        url, ext = t["spotify_id"], self.audio_format
        try:
            info = youtube.get_info(url)
            title = info.get("title") or url
            dest = Path(self.music_dir) / "_YouTube" / f"{downloader._safe_stem(title)}.{ext}"
            if dest.exists():
                self.store.update_track(job_id, url, "skipped", path=str(dest))
                return "skipped"
            path = downloader.download_audio(url, dest.parent, dest.stem, audio_format=ext)
            cover = self.fetch_cover(info["thumbnail"]) if info.get("thumbnail") else None
            meta = tagger.TrackMeta(title=title, artist=info.get("uploader") or "YouTube", album_artist="YouTube",
                                    album="YouTube", track=t["track"] or 0, track_total=0, disc=1, year="",
                                    comment=url)
            tagger.write_tags(path, meta, cover=cover)
            self.store.update_track(job_id, url, "done", path=path, yt_url=url)
            return "done"
        except Exception as e:  # noqa: BLE001
            log.warning("youtube '%s': %s", url, e)
            self.store.update_track(job_id, url, "error", error=str(e)[:500])
            return "error"

    # --- pistas -----------------------------------------------------------
    def process_track(self, job_id: str, t: dict, cover: Optional[bytes],
                      have: Optional[dict] = None) -> str:
        """Resuelve, descarga y etiqueta una pista; devuelve `"done"`, `"skipped"` o `"error"`.

        `t` es una fila de la tabla `tracks` (claves `spotify_id`, `cover_url`, …),
        no un dict de `spotify.album_tracks`. No se descarga nada si la canción ya
        existe en la carpeta del álbum o, con `have` (índice `songkey.artist_index`),
        en cualquier otro álbum del artista: la misma canción suele estar en el
        single, en el disco y en el recopilatorio.
        """
        ext = self.audio_format
        dest = downloader.track_path(self.music_dir, t["album_artist"], t["album"], t["track"], t["title"], ext)
        try:
            if downloader.find_existing(dest.parent, t["title"], ext):
                self.store.update_track(job_id, t["spotify_id"], "skipped", path=str(dest))
                return "skipped"
            ya = (have or {}).get(songkey.song_key(t["title"]))
            if ya is not None:
                log.info("'%s' ya está en %s: no se baja otra vez", t["title"], ya.parent.name)
                self.store.update_track(job_id, t["spotify_id"], "skipped", path=str(ya))
                return "skipped"
            url = resolver.resolve_to_youtube(t["title"], t["artist"], duration=t.get("duration"))
            if not url:
                self.store.update_track(job_id, t["spotify_id"], "error", error="no encontrado en YouTube")
                return "error"
            path = downloader.download_audio(url, dest.parent, dest.stem, audio_format=ext)
            meta = tagger.TrackMeta(title=t["title"], artist=t["artist"], album_artist=t["album_artist"],
                                    album=t["album"], track=t["track"] or 0,
                                    track_total=self.store.get(job_id).total, disc=t.get("disc") or 1,
                                    year=t.get("year") or "", comment=url)
            tagger.write_tags(path, meta, cover=cover)
            self.store.update_track(job_id, t["spotify_id"], "done", path=path, yt_url=url)
            return "done"
        except Exception as e:  # noqa: BLE001
            log.warning("pista '%s - %s': %s", t["artist"], t["title"], e)
            self.store.update_track(job_id, t["spotify_id"], "error", error=str(e)[:500])
            return "error"
