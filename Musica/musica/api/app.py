# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Aplicación FastAPI: API + frontend estático."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .routes import router

app = FastAPI(title="Musica", description="Buscador y descargador de música")

# Rutas de la API (se registran antes del montaje estático)
app.include_router(router)

# Frontend estático servido en la raíz (index.html por defecto)
_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
app.mount("/", StaticFiles(directory=str(_WEB_DIR), html=True), name="web")
