# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Configuración central del paquete, leída del entorno (.env de la raíz)."""

import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

# Carga el .env de la raíz del repo (sube por el árbol hasta encontrarlo)
load_dotenv(find_dotenv())

# --- Spotify (opcional; si falta, la app funciona solo con YouTube) ---
SPOTIPY_CLIENT_ID = os.getenv("SPOTIPY_CLIENT_ID", "")
SPOTIPY_CLIENT_SECRET = os.getenv("SPOTIPY_CLIENT_SECRET", "")

# --- Carpeta de descargas ---
_default_dir = Path.home() / "Music" / "Musica"
DOWNLOAD_DIR = Path(os.getenv("MUSICA_DOWNLOAD_DIR", str(_default_dir)))


def spotify_enabled() -> bool:
    """True si hay credenciales de Spotify configuradas."""
    return bool(SPOTIPY_CLIENT_ID and SPOTIPY_CLIENT_SECRET)


def ensure_download_dir() -> Path:
    """Crea (si no existe) y devuelve la carpeta de descargas."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return DOWNLOAD_DIR
