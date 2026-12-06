@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   Cloudflare Quick Tunnel для управления с телефона
echo   Локальный адрес: http://localhost:8501
echo ========================================================
echo.
echo Сейчас появится ссылка вида: https://xxxx-xxxx.try.cloudflare.com
echo Откройте её на телефоне (окно не закрывайте, пока пользуетесь).
echo.

where cloudflared >nul 2>nul
if %errorlevel% neq 0 (
    if exist "%LocalAppData%\Microsoft\WinGet\Packages\Cloudflare.cloudflared_Microsoft.Winget.Source_8wekyb3d8bbwe\cloudflared.exe" (
        "%LocalAppData%\Microsoft\WinGet\Packages\Cloudflare.cloudflared_Microsoft.Winget.Source_8wekyb3d8bbwe\cloudflared.exe" tunnel --url http://localhost:8501
        goto :end
    )
    if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" (
        "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://localhost:8501
        goto :end
    )
    if exist "C:\Program Files\cloudflared\cloudflared.exe" (
        "C:\Program Files\cloudflared\cloudflared.exe" tunnel --url http://localhost:8501
        goto :end
    )
    echo [!] cloudflared не найден в PATH. Перезапустите терминал или установите: winget install Cloudflare.cloudflared
    pause
    goto :end
)

cloudflared tunnel --url http://localhost:8501

:end
pause
