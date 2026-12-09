@echo off
cd /d "%~dp0"
echo ========================================================
echo   Cloudflare Quick Tunnel -> http://localhost:8501
echo   Wait 3-5 sec for https://xxxx.try.cloudflare.com
echo ========================================================
echo.

where cloudflared >nul 2>nul
if %errorlevel% equ 0 (
    cloudflared tunnel --protocol http2 --url http://localhost:8501
    goto :end
)

if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" (
    "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --protocol http2 --url http://localhost:8501
    goto :end
)

if exist "C:\Program Files\cloudflared\cloudflared.exe" (
    "C:\Program Files\cloudflared\cloudflared.exe" tunnel --protocol http2 --url http://localhost:8501
    goto :end
)

echo [!] cloudflared.exe not found. Run: winget install Cloudflare.cloudflared
:end
pause
