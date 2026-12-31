#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
# ============================================================
#  Lanzador de Musica (web app) para Linux / macOS.
#  Ejecutar con:  ./musica.sh
#  Crea un entorno virtual local (.venv), instala las dependencias
#  dentro de él y arranca la app. Requiere Python 3.10 o superior.
# ============================================================
set -euo pipefail

# Situarse en la carpeta del script (aunque se llame desde otro sitio, vía symlink
# o a través del PATH; ${BASH_SOURCE[0]} resuelve la ruta real del propio script).
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- Localizar un Python 3.10+ ---
# El proyecto declara requires-python >=3.10; `python` a secas puede ser
# Python 2 o una versión antigua, así que validamos la versión de verdad.
find_python() {
    local candidate
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 \
           && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

if ! PY="$(find_python)"; then
    echo "[ERROR] Se necesita Python 3.10 o superior. Instálalo desde https://python.org"
    exit 1
fi

# --- Avisar (sin bloquear) si falta ffmpeg, necesario para exportar a MP3 ---
if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "[AVISO] ffmpeg no está instalado; la descarga a MP3 fallará."
    echo "        Debian/Ubuntu: sudo apt install ffmpeg"
    echo "        macOS (Homebrew): brew install ffmpeg"
fi

# --- Entorno virtual local ---
# Evita el error 'externally-managed-environment' (PEP 668) de Debian/Ubuntu y
# Homebrew, y no requiere permisos de root para instalar dependencias.
VENV=".venv"
VENV_PY="$VENV/bin/python"

# ¿El .venv existente es utilizable? (su intérprete existe y es >=3.10). Un .venv
# creado con un Python antiguo o cuyo intérprete ya no está daría errores confusos.
venv_is_valid() {
    [ -x "$VENV_PY" ] \
        && "$VENV_PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null
}

if [ -d "$VENV" ] && ! venv_is_valid; then
    echo "[AVISO] El entorno virtual $VENV no es válido (intérprete ausente o <3.10); se recreará."
    rm -rf "$VENV"
fi

if [ ! -d "$VENV" ]; then
    echo "Creando entorno virtual en $VENV ..."
    if ! "$PY" -m venv "$VENV"; then
        echo "[ERROR] No se pudo crear el entorno virtual."
        echo "        En Debian/Ubuntu instala el módulo venv: sudo apt install python3-venv"
        exit 1
    fi
fi

echo "Verificando dependencias..."
# Actualizar pip es "best-effort": si no hay red no debe abortar el arranque
# (las dependencias pueden estar ya instaladas de una ejecución anterior).
"$VENV_PY" -m pip install -q --upgrade pip || echo "[AVISO] No se pudo actualizar pip (¿sin red?); se continúa."
"$VENV_PY" -m pip install -q -r requirements.txt

echo "Arrancando Musica..."
exec "$VENV_PY" run.py
