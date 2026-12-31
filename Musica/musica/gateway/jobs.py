# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Cola persistente de descargas (SQLite, segura entre hilos con un lock)."""

from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

PRIORITY = {"track": 0, "album": 1, "artist": 2}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, spotify_id TEXT NOT NULL, name TEXT, artist TEXT,
  requested_by TEXT, status TEXT NOT NULL, total INTEGER DEFAULT 0, done INTEGER DEFAULT 0,
  errors INTEGER DEFAULT 0, parent_id TEXT, error TEXT DEFAULT '',
  created_at REAL, updated_at REAL, only_artist TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS tracks (
  job_id TEXT NOT NULL, spotify_id TEXT NOT NULL, title TEXT, artist TEXT, album_artist TEXT,
  album TEXT, disc INTEGER, track INTEGER, year TEXT, duration INTEGER, cover_url TEXT,
  yt_url TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', error TEXT DEFAULT '',
  path TEXT DEFAULT '', PRIMARY KEY (job_id, spotify_id));
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS auto_runs (
  spotify_id TEXT PRIMARY KEY, last_run REAL NOT NULL);
"""


@dataclass
class Job:
    """Trabajo de descarga (artista, álbum o pista) con su progreso."""

    id: str
    kind: str
    spotify_id: str
    name: str
    artist: str
    requested_by: str
    status: str
    total: int
    done: int
    errors: int
    parent_id: Optional[str]
    error: str
    only_artist: str = ""  # colaboraciones: id de Spotify del artista cuyas pistas se bajan


def _row_job(r: sqlite3.Row) -> Job:
    """Convierte una fila de la tabla `jobs` en un `Job`."""
    return Job(r["id"], r["kind"], r["spotify_id"], r["name"], r["artist"], r["requested_by"],
               r["status"], r["total"], r["done"], r["errors"], r["parent_id"], r["error"],
               r["only_artist"] or "")


class JobStore:
    """Cola persistente de trabajos de descarga, respaldada por SQLite.

    Segura para usarse desde varios hilos: todo el acceso a la conexión SQLite
    pasa por un `threading.RLock`.
    """

    def __init__(self, path: str | Path):
        """Abre (o crea) la base de datos en `path` y garantiza el esquema.

        `path` puede ser ``":memory:"`` para tests.
        """
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            self._migrate()

    def _migrate(self) -> None:
        """Añade columnas nuevas a bases de datos creadas con esquemas anteriores."""
        cols = {r["name"] for r in self._db.execute("PRAGMA table_info(jobs)")}
        if "only_artist" not in cols:
            self._db.execute("ALTER TABLE jobs ADD COLUMN only_artist TEXT DEFAULT ''")
            self._db.commit()

    def _q(self, sql, *args) -> list[sqlite3.Row]:
        """Ejecuta `sql` con `args`, confirma la transacción y devuelve las filas."""
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur.fetchall()

    # --- jobs -------------------------------------------------------------
    def enqueue(self, kind, spotify_id, name, artist, requested_by, parent_id=None,
                only_artist="") -> tuple[Job, bool]:
        """Encola un trabajo nuevo, o devuelve el existente si ya está activo.

        La clave de idempotencia es `kind:spotify_id`: si ya hay un job
        `queued` o `running` con esa clave se devuelve `(existente, False)`;
        en caso contrario se crea uno nuevo y se devuelve `(nuevo, True)`.
        """
        with self._lock:
            rows = self._q("SELECT * FROM jobs WHERE kind=? AND spotify_id=? AND status IN ('queued','running')",
                           kind, spotify_id)
            if rows:
                return _row_job(rows[0]), False
            jid = uuid.uuid4().hex[:12]
            now = time.time()
            self._q("INSERT INTO jobs (id,kind,spotify_id,name,artist,requested_by,status,parent_id,"
                    "created_at,updated_at,only_artist) VALUES (?,?,?,?,?,?,'queued',?,?,?,?)",
                    jid, kind, spotify_id, name, artist, requested_by, parent_id, now, now, only_artist)
            return self.get(jid), True

    def auto_allowed(self, spotify_id: str, window: float) -> bool:
        """True (y lo apunta) si toca auto-encolar ese artista: no se ha hecho en `window`
        segundos. Evita que teclear la misma búsqueda encole el mismo artista sin parar."""
        now = time.time()
        with self._lock:
            rows = self._q("SELECT last_run FROM auto_runs WHERE spotify_id=?", spotify_id)
            if rows and now - rows[0]["last_run"] < window:
                return False
            self._q("INSERT INTO auto_runs (spotify_id,last_run) VALUES (?,?)"
                    " ON CONFLICT(spotify_id) DO UPDATE SET last_run=excluded.last_run", spotify_id, now)
            return True

    def get(self, job_id) -> Optional[Job]:
        """Devuelve el `Job` con ese id, o `None` si no existe."""
        rows = self._q("SELECT * FROM jobs WHERE id=?", job_id)
        return _row_job(rows[0]) if rows else None

    def next_queued(self) -> Optional[Job]:
        """Toma el siguiente job en cola (prioridad track > album > artist, luego FIFO).

        Lo marca como `running` antes de devolverlo. Devuelve `None` si no
        hay ningún job en estado `queued`.
        """
        with self._lock:
            rows = self._q("SELECT * FROM jobs WHERE status='queued' ORDER BY "
                           "CASE kind WHEN 'track' THEN 0 WHEN 'album' THEN 1 ELSE 2 END, created_at LIMIT 1")
            if not rows:
                return None
            job = _row_job(rows[0])
            self.set_status(job.id, "running")
            return self.get(job.id)

    def set_status(self, job_id, status, error="") -> None:
        """Cambia el estado (y opcionalmente el error) de un job."""
        self._q("UPDATE jobs SET status=?, error=?, updated_at=? WHERE id=?", status, error, time.time(), job_id)

    def children(self, parent_id) -> list[Job]:
        """Devuelve los jobs hijos de `parent_id`, ordenados por creación."""
        return [_row_job(r) for r in self._q("SELECT * FROM jobs WHERE parent_id=? ORDER BY created_at", parent_id)]

    def recent(self, limit: int = 50) -> list[Job]:
        """Últimos `limit` jobs de primer nivel (sin hijos de artista), más recientes primero."""
        return [_row_job(r) for r in self._q(
            "SELECT * FROM jobs WHERE parent_id IS NULL ORDER BY created_at DESC LIMIT ?", limit)]

    def tracks(self, job_id) -> list[dict]:
        """Todas las pistas del job (filas de `tracks`), ordenadas por disco/pista."""
        return [dict(r) for r in self._q("SELECT * FROM tracks WHERE job_id=? ORDER BY disc, track", job_id)]

    def active(self) -> list[Job]:
        """Devuelve los jobs en estado `queued` o `running`, ordenados por creación."""
        return [_row_job(r) for r in self._q("SELECT * FROM jobs WHERE status IN ('queued','running') ORDER BY created_at")]

    def recover(self) -> int:
        """Vuelve a poner en `queued` los jobs que quedaron `running` (p.ej. tras un reinicio).

        Devuelve cuántos jobs se han recuperado.
        """
        rows = self._q("SELECT id FROM jobs WHERE status='running'")
        for r in rows:
            self.set_status(r["id"], "queued")
        return len(rows)

    def artist_progress(self, job_id) -> tuple[int, int, int]:
        """Progreso agregado de los hijos de un job de artista.

        Devuelve `(álbumes done, total hijos, errores)`.
        """
        kids = self.children(job_id)
        done = sum(1 for k in kids if k.status in ("done", "failed"))
        errors = sum(k.errors for k in kids) + sum(1 for k in kids if k.status == "failed")
        return done, len(kids), errors

    # --- tracks -----------------------------------------------------------
    def add_tracks(self, job_id, tracks: list[dict]) -> None:
        """Registra las pistas de un job (dicts de `spotify.album_tracks`/`track`).

        Ignora las que ya existiesen (misma `job_id`+`spotify_id`) y
        actualiza `total` en el job con el recuento final de pistas.
        """
        with self._lock:
            for t in tracks:
                self._q("INSERT OR IGNORE INTO tracks (job_id,spotify_id,title,artist,album_artist,album,disc,track,"
                        "year,duration,cover_url) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        job_id, t["id"], t["title"], t["artist"], t.get("album_artist") or t["artist"],
                        t.get("album", ""), t.get("disc", 1), t.get("track", 0), t.get("year", ""),
                        t.get("duration"), t.get("image", ""))
            n = self._q("SELECT COUNT(*) AS n FROM tracks WHERE job_id=?", job_id)[0]["n"]
            self._q("UPDATE jobs SET total=?, updated_at=? WHERE id=?", n, time.time(), job_id)

    def update_track(self, job_id, spotify_id, status, error="", path="", yt_url="") -> None:
        """Actualiza el estado de una pista y recalcula `done`/`errors` del job."""
        with self._lock:
            self._q("UPDATE tracks SET status=?, error=?, path=?, yt_url=? WHERE job_id=? AND spotify_id=?",
                    status, error, path, yt_url, job_id, spotify_id)
            done = self._q("SELECT COUNT(*) AS n FROM tracks WHERE job_id=? AND status IN ('done','skipped')", job_id)[0]["n"]
            errs = self._q("SELECT COUNT(*) AS n FROM tracks WHERE job_id=? AND status='error'", job_id)[0]["n"]
            self._q("UPDATE jobs SET done=?, errors=?, updated_at=? WHERE id=?", done, errs, time.time(), job_id)

    def pending_tracks(self, job_id) -> list[dict]:
        """Devuelve las pistas `pending` del job (filas de la tabla `tracks`), ordenadas por disco/pista."""
        return [dict(r) for r in self._q("SELECT * FROM tracks WHERE job_id=? AND status='pending' ORDER BY disc, track", job_id)]
