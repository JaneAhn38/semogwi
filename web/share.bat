@echo off
chcp 65001 >nul
rem Share with teammates through Cloudflare Tunnel. This file starts the tunnel (cloudflared) by itself.
rem   Do NOT start another "cloudflared tunnel" yourself, or there will be two tunnels.
rem   An old semogwi tunnel (metrics 127.0.0.1:20241) left over from before is stopped first.
rem The server still listens on 127.0.0.1 only. Requests from *.trycloudflare.com must enter the access code.
rem To keep a fixed code, run first: set SEMOGWI_ACCESS_CODE=your-code-8-or-more-chars
rem Instagram publish: Meta downloads images from the tunnel (/ig-media/ opens without the code).
rem   The server window prints the tunnel address as soon as it is ready (and again if it changes).
rem   To force an address: set SEMOGWI_PUBLIC_URL=https://xxxx.trycloudflare.com
cd /d "%~dp0"
set SEMOGWI_SHARE=1
set SEMOGWI_TUNNEL_METRICS=127.0.0.1:20241
set "SEMOGWI_TUNNEL_LOG=%~dp0data\cloudflared.log"

set "CF="
where cloudflared >nul 2>nul && set "CF=cloudflared"
if not defined CF if exist "%ProgramFiles%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles%\cloudflared\cloudflared.exe"
if not defined CF if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
if not defined CF if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\cloudflared.exe" set "CF=%LOCALAPPDATA%\Microsoft\WinGet\Links\cloudflared.exe"

if not defined CF goto :no_tunnel
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='cloudflared.exe'\" | Where-Object { $_.CommandLine -like '*127.0.0.1:20241*' } | ForEach-Object { Write-Host ('  [share] Stopping old semogwi tunnel (pid ' + $_.ProcessId + ')'); Stop-Process -Id $_.ProcessId -Force }"
if not exist "%~dp0data" mkdir "%~dp0data"
if exist "%SEMOGWI_TUNNEL_LOG%" del "%SEMOGWI_TUNNEL_LOG%"
start "semogwi tunnel (close this window to stop sharing)" /min cmd /c ""%~dp0tunnel.bat" "%CF%""
echo   [share] Tunnel started in a separate window (minimized: "semogwi tunnel").
echo   [share] The public address will be printed below when it is ready.
goto :server

:no_tunnel
echo   [share] cloudflared not found. Install once:  winget install --id Cloudflare.cloudflared
echo   [share] Then open a NEW window and run share.bat again. (Starting the server without a tunnel.)

:server
call "%~dp0run.bat"