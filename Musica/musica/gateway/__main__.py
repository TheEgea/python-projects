# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Arranque del gateway: `python -m musica.gateway`."""

from __future__ import annotations

import logging
import subprocess
import sys

import uvicorn

from . import config


def ensure_tone() -> None:
    """Genera el aviso sonoro (dos tonos, ~0,6 s) con ffmpeg si aún no existe."""
    if config.TONE_PATH.exists():
        return
    config.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "lavfi", "-i", "sine=frequency=880:duration=0.25",
           "-f", "lavfi", "-i", "sine=frequency=1320:duration=0.35",
           "-filter_complex", "[0][1]concat=n=2:v=0:a=1,volume=0.4",
           "-c:a", "libopus", str(config.TONE_PATH)]
    subprocess.run(cmd, check=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(config.LOG_DIR / "gateway.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(fh)
    # httpx registra en INFO cada URL completa (con `p=<contraseña>` de Subsonic): nunca al log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ensure_tone()
    from .app import create_app
    uvicorn.run(create_app(), host=config.LISTEN_HOST, port=config.LISTEN_PORT, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())
