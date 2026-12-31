# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Configuración del gateway (variables GW_*). Reutiliza musica.config para Spotify y carpeta."""

from __future__ import annotations

import os
from pathlib import Path

from .. import config as base

UPSTREAM = os.getenv("GW_UPSTREAM", "http://navidrome:4533").rstrip("/")
_listen = os.getenv("GW_LISTEN", "0.0.0.0:4533")
LISTEN_HOST, LISTEN_PORT = _listen.rsplit(":", 1)[0], int(_listen.rsplit(":", 1)[1])

ALBUM_WORKERS = int(os.getenv("GW_ALBUM_WORKERS", "4"))
TRACK_THREADS = int(os.getenv("GW_TRACK_THREADS", "3"))
FORMAT = os.getenv("GW_FORMAT", "opus")
MIN_QUERY = int(os.getenv("GW_MIN_QUERY", "3"))
FUZZY = int(os.getenv("GW_FUZZY", "85"))
MAX_ALBUMS = int(os.getenv("GW_MAX_ALBUMS", "150"))  # tope por job de artista (0 = sin tope)
AUTO_SEARCH = os.getenv("GW_AUTO_SEARCH", "1") not in ("0", "false", "no")  # buscar un artista lo descarga
AUTO_FUZZY = int(os.getenv("GW_AUTO_FUZZY", "90"))   # coincidencia mínima consulta↔artista para el auto
AUTO_MIN_QUERY = int(os.getenv("GW_AUTO_MIN_QUERY", "4"))  # caracteres mínimos (Tempo busca al teclear)
AUTO_WINDOW = float(os.getenv("GW_AUTO_WINDOW", "86400"))  # segundos entre auto-descargas del mismo artista

DB_PATH = Path(os.getenv("GW_DB", "/config/jobs.db"))
LOG_DIR = Path(os.getenv("GW_LOG_DIR", "/config/logs"))
MUSIC_DIR = base.DOWNLOAD_DIR  # MUSICA_DOWNLOAD_DIR (=/music en el contenedor)

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
TONE_PATH = ASSETS_DIR / "descarga_iniciada.opus"
WEB_DIR = Path(__file__).resolve().parent / "web"
