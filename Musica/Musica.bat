@echo off
REM SPDX-License-Identifier: GPL-3.0-only
REM Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
setlocal enabledelayedexpansion
REM ============================================================
REM  Lanzador de Musica (web app) para Windows.
REM  Doble clic para arrancar: crea un entorno virtual local (.venv),
REM  instala las dependencias dentro de el y abre la app. Requiere
REM  Python 3.10 o superior.
REM ============================================================
cd /d "%~dp0"

REM --- Comprobar que existe el lanzador de Python (py) ---
where py >nul 2>nul
if errorlevel 1 (
    echo [ERROR] No se encuentra Python. Instala Python 3.10+ desde https://python.org
    pause
    exit /b 1
)

REM --- Validar version 3.10 o superior ---
REM El proyecto declara requires-python ^>=3.10; una version antigua daria
REM errores confusos, asi que lo comprobamos de verdad.
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo [ERROR] Se necesita Python 3.10 o superior. Instalalo desde https://python.org
    pause
    exit /b 1
)

REM --- Avisar (sin bloquear) si falta ffmpeg, necesario para exportar a MP3 ---
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo [AVISO] ffmpeg no esta instalado; la descarga a MP3 fallara.
    echo         Windows: winget install Gyan.FFmpeg
)

REM --- Entorno virtual local ---
REM Evita instalar en el Python del sistema y no requiere permisos de admin.
set "VENV=.venv"
set "VENV_PY=%VENV%\Scripts\python.exe"

REM ¿El .venv existente es utilizable? (su interprete existe y es ^>=3.10). Un
REM .venv con un Python antiguo o cuyo interprete ya no esta daria errores confusos.
set "RECREAR=0"
if exist "%VENV%" (
    if not exist "%VENV_PY%" (
        set "RECREAR=1"
    ) else (
        "%VENV_PY%" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
        if errorlevel 1 set "RECREAR=1"
    )
)

if "%RECREAR%"=="1" (
    echo [AVISO] El entorno virtual %VENV% no es valido ^(interprete ausente o ^<3.10^); se recreara.
    rmdir /s /q "%VENV%"
)

if not exist "%VENV%" (
    echo Creando entorno virtual en %VENV% ...
    py -3 -m venv "%VENV%"
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
)

echo Verificando dependencias...
REM Actualizar pip es "best-effort": si no hay red no debe abortar el arranque
REM (las dependencias pueden estar ya instaladas de una ejecucion anterior).
"%VENV_PY%" -m pip install -q --upgrade pip
if errorlevel 1 echo [AVISO] No se pudo actualizar pip (sin red?); se continua.

"%VENV_PY%" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo [ERROR] No se pudieron instalar las dependencias.
    pause
    exit /b 1
)

echo Arrancando Musica...
"%VENV_PY%" run.py

pause
