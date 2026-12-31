# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Reenvío transparente de peticiones HTTP a Navidrome (httpx, streaming)."""

from __future__ import annotations

import httpx
from fastapi import Request
from fastapi.responses import Response, StreamingResponse

# Cabeceras hop-by-hop (RFC 9110 §7.6.1): nunca se reenvían en ningún sentido.
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
              "trailers", "transfer-encoding", "upgrade"}
# En la petición al upstream, httpx pone `Host` y `Content-Length` por su cuenta.
REQUEST_STRIP = HOP_BY_HOP | {"host", "content-length"}
# Cuerpos leídos (httpx ya los descomprime) o reescritos: la codificación y longitud originales no valen.
REWRITTEN_STRIP = HOP_BY_HOP | {"content-encoding", "content-length"}


def _req_headers(request: Request) -> dict:
    h = {k: v for k, v in request.headers.items() if k.lower() not in REQUEST_STRIP}
    h["x-forwarded-for"] = request.client.host if request.client else ""
    h["x-forwarded-proto"] = request.url.scheme
    # httpx añadiría `gzip, deflate` por su cuenta: el upstream solo comprime si el cliente lo pidió.
    h.setdefault("accept-encoding", "identity")
    return h


def _build(client: httpx.AsyncClient, request: Request, body: bytes) -> httpx.Request:
    url = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return client.build_request(request.method, url, headers=_req_headers(request), content=body)


def _filter(headers: httpx.Headers, strip: set[str]) -> dict:
    return {k: v for k, v in headers.multi_items() if k.lower() not in strip}


async def fetch(client: httpx.AsyncClient, request: Request) -> httpx.Response:
    """Petición completa (sin streaming) para poder inspeccionar el cuerpo.

    Pide el cuerpo sin comprimir: httpx descomprimiría igualmente, y así el
    `content-encoding` de la respuesta nunca deja de corresponder al cuerpo."""
    req = _build(client, request, await request.body())
    req.headers["accept-encoding"] = "identity"
    return await client.send(req)


async def forward(client: httpx.AsyncClient, request: Request) -> StreamingResponse:
    """Reenvía la petición y devuelve la respuesta en streaming, cabeceras intactas.

    Los bytes van tal cual (`aiter_raw`), así que `content-encoding` y
    `content-length` del upstream siguen siendo válidos y se conservan."""
    upstream = await client.send(_build(client, request, await request.body()), stream=True)
    # Cuerpo ya en memoria (p. ej. `MockTransport` con `content=`): no se puede re-iterar, se sirve
    # `content`. Si venía comprimido, httpx ya lo descomprimió y codificación/longitud no valen.
    in_memory = upstream.is_stream_consumed
    decoded = in_memory and "content-encoding" in upstream.headers
    headers = _filter(upstream.headers, REWRITTEN_STRIP if decoded else HOP_BY_HOP)

    async def body():
        try:
            if in_memory:
                yield upstream.content
                return
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(body(), status_code=upstream.status_code, headers=headers)


def passthrough(resp: httpx.Response, body: bytes | None = None) -> Response:
    """Convierte una respuesta ya leída (cuerpo descomprimido) en respuesta FastAPI.

    `body` permite sustituir el contenido (búsqueda enriquecida); en ambos casos
    se descartan `content-encoding` y `content-length`, que Starlette recalcula."""
    headers = _filter(resp.headers, REWRITTEN_STRIP)
    return Response(content=resp.content if body is None else body, status_code=resp.status_code,
                    headers=headers)
