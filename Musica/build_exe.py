# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Construye un ejecutable único de Musica con PyInstaller.

Uso:
    py -3 -m pip install pyinstaller     # Windows
    python3 -m pip install pyinstaller   # Linux / macOS
    py -3 build_exe.py                    # (o python3 build_exe.py)

El ejecutable queda en `dist/Musica` (`dist/Musica.exe` en Windows). Es autónomo
salvo por **ffmpeg**, que debe estar instalado en el sistema (yt-dlp lo usa para
exportar a MP3).
"""

import os

import PyInstaller.__main__

# Ejecutar siempre desde el directorio de este script, para que las rutas
# relativas (run.py, musica/web) sean válidas aunque se lance desde otro sitio
# (p. ej. `python3 Musica/build_exe.py` desde la raíz del repo).
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# PyInstaller separa origen y destino del --add-data con `;` en Windows y `:`
# en Linux/macOS. `os.pathsep` da el correcto en cada sistema.
web_data = f"musica/web{os.pathsep}musica/web"

PyInstaller.__main__.run([
    "run.py",
    "--name=Musica",
    "--onefile",
    "--console",
    # Incluye el frontend estático dentro del ejecutable
    f"--add-data={web_data}",
    # Dependencias con imports dinámicos que PyInstaller no detecta solo
    "--collect-all=yt_dlp",
    "--collect-all=uvicorn",
    "--collect-submodules=musica",
    "--noconfirm",
    "--clean",
])
