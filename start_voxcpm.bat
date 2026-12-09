@echo off
title OpenBMB VoxCPM 2 Studio Storytelling Server (RTX 4060 Ti - 48 kHz)

echo ================================================================
echo   OPENBMB VOXCPM 2 STUDIO SERVER (RTX 4060 Ti • 48 kHz)
echo ================================================================
echo.

set "PY_VOX=.venv_voxcpm\Scripts\python.exe"

if not exist "%PY_VOX%" (
    echo [ERROR] Python 3.11 environment .venv_voxcpm not found.
    pause
    exit /b 1
)

set HF_HUB_DISABLE_XET=1
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
echo [*] Starting VoxCPM 2 server on http://127.0.0.1:8021/ ...
echo.
"%PY_VOX%" scripts\voxcpm_server.py --port 8021

pause
