@echo off
chcp 65001 >nul
rem Share with teammates through Cloudflare Tunnel. This file starts the tunnel (cloudflared) by itself.
rem   Do NOT start another "cloudflared tunnel" yourself, or there will be two tunnels.
rem The server still listens on 127.0.0.1 only. Requests from *.trycloudflare.com must enter the access code.
rem To keep a fixed code, run first: set SEMOGWI_ACCESS_CODE=your-code-8-or-more-chars
rem Instagram publish: Meta downloads images from the tunnel (/ig-media/ opens without the code).
rem   The server finds the tunnel address itself (cloudflared metrics /quicktunnel, or data\cloudflared.log).
rem   To force an address: set SEMOGWI_PUBLIC_URL=https://xxxx.trycloudflare.com
cd /d "%~dp0"
set SEMOGWI_SHARE=1
set SEMOGWI_TUNNEL_METRICS=127.0.0.1:20241
set "SEMOGWI_TUNNEL_LOG=%~dp0data\cloudflared.log"

set "CF="
where cloudflared >nul 2>nul && set "CF=cloudflared"
if not defined CF if exist "%ProgramFiles%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles%\cloudflared\cloudflared.exe"
if not defined CF if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\cloudflared.exe" set "CF=%LOCALAPPDATA%\Microsoft\WinGet\Links\cloudflared.exe"

if not defined CF goto :no_tunnel
if not exist "%~dp0data" mkdir "%~dp0data"
if exist "%SEMOGWI_TUNNEL_LOG%" del "%SEMOGWI_TUNNEL_LOG%"
start "semogwi tunnel (close this window to stop sharing)" /min "%CF%" tunnel --no-autoupdate --url http://127.0.0.1:8000 --metrics %SEMOGWI_TUNNEL_METRICS% --logfile "%SEMOGWI_TUNNEL_LOG%"
echo   [share] Tunnel started in a separate window (minimized).
echo   [share] Public address: see the tunnel window, or data\cloudflared.log (https://....trycloudflare.com)
goto :server

:no_tunnel
echo   [share] cloudflared not found. Install once:  winget install --id Cloudflare.cloudflared
echo   [share] Then open a NEW window and run share.bat again. (Starting the server without a tunnel.)

:server
call "%~dp0run.bat"
