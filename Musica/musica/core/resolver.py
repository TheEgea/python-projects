# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Resuelve una canción (título + artista) a una URL de YouTube."""

from __future__ import annotations

from typing import Optional

from . import youtube

# Diferencia máxima (s) entre la duración esperada y la del vídeo elegido.
# Descarta vídeos "full album", directos largos y recortes.
MAX_DELTA = 90
CANDIDATES = 5


def resolve_to_youtube(title: str, artist: str = "", duration: Optional[int] = None) -> Optional[str]:
    """Devuelve la URL del mejor resultado de YouTube para una canción.

    Con `duration` (segundos, p. ej. la de Spotify) elige entre los primeros
    resultados el de duración más parecida; sin ella, el primero.
    """
    primary = artist.split(",")[0].strip()
    # Con todos los artistas ("Nimbo, Vera Sol, Lia Mar …") YouTube suele no devolver nada;
    # se empieza por el principal y solo si no hay coincidencia se prueba con todos.
    queries = [f"{primary} {title}".strip(), f"{primary} {title} audio".strip()]
    if primary != artist.strip():
        queries.append(f"{artist} {title}".strip())
    if duration is None:
        return youtube.first_result_url(queries[0])

    for query in queries:
        url = _closest(youtube.search(query, max_results=CANDIDATES), duration)
        if url:
            return url
    return None


def _closest(results: list[dict], duration: int) -> Optional[str]:
    """URL del resultado con duración más parecida, o None si ninguno está a menos de MAX_DELTA."""
    best, best_delta = None, None
    for r in results:
        d = r.get("duration")
        if not d:
            continue
        delta = abs(int(d) - int(duration))
        if best_delta is None or delta < best_delta:
            best, best_delta = r, delta
    if best is None or best_delta > MAX_DELTA:
        return None
    return best["url"]
