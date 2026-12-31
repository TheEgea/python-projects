# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
# Gateway Subsonic (navidrome-gw): python -m musica.gateway
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DENO_INSTALL=/usr/local
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates unzip \
    && curl -fsSL https://deno.land/install.sh | sh -s -- --no-modify-path \
    && apt-get purge -y unzip && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
    && deno --version

WORKDIR /app
COPY requirements.txt requirements-gateway.txt ./
RUN pip install -r requirements.txt -r requirements-gateway.txt
COPY musica ./musica
COPY pyproject.toml README.md ./

# Tono de "descarga iniciada" generado en la build si no existe
RUN python -c "from musica.gateway.__main__ import ensure_tone; ensure_tone()"

ENV MUSICA_DOWNLOAD_DIR=/music GW_DB=/config/jobs.db GW_LOG_DIR=/config/logs
EXPOSE 4533
CMD ["python", "-m", "musica.gateway"]
