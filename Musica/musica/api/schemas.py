# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Modelos Pydantic de la API."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


class SearchRequest(BaseModel):
    query: str
    source: Literal["youtube", "spotify"] = "youtube"
    limit: int = 10


class SearchResult(BaseModel):
    title: str
    source: Literal["youtube", "spotify"]
    thumbnail: str = ""
    duration: Optional[int] = None
    url: Optional[str] = None          # presente en resultados de YouTube
    artist: Optional[str] = None       # presente en resultados de Spotify
    spotify_url: Optional[str] = None


class DownloadItem(BaseModel):
    title: str
    url: Optional[str] = None          # si falta, se resuelve por title+artist
    artist: Optional[str] = None


class DownloadRequest(BaseModel):
    items: list[DownloadItem]


class DownloadResponse(BaseModel):
    job_id: str
