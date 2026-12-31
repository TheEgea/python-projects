# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Punto de entrada de la web app.

Formas de arrancar:
    py -3 -m musica          (desde la carpeta del proyecto)
    musica                   (tras `pip install -e .`)
    py -3 run.py             (script directo)
    Musica.exe               (build de PyInstaller)
"""

from __future__ import annotations

import threading
import time
import webbrowser

import uvicorn

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"


def _open_browser() -> None:
    """Abre el navegador cuando el servidor ya está levantando."""
    time.sleep(1.5)
    webbrowser.open(URL)


def main() -> None:
    """Arranca el servidor y abre el navegador."""
    # Import diferido para que el arranque sea más rápido y limpio
    from musica.api.app import app

    print(f"\n  Musica corriendo en {URL}   (Ctrl+C para salir)\n")
    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()  # necesario para el .exe (onefile)
    main()
