@echo off
chcp 65001 >nul
rem Started by share.bat. Keeps one cloudflared quick tunnel running and retries if it stops
rem (e.g. "status 429" = Cloudflare rate limit, or a network drop). Close this window to stop sharing.
set "CF=%~1"
if not defined CF set "CF=cloudflared"
if not defined SEMOGWI_TUNNEL_METRICS set SEMOGWI_TUNNEL_METRICS=127.0.0.1:20241
if not defined SEMOGWI_TUNNEL_LOG set "SEMOGWI_TUNNEL_LOG=%~dp0data\cloudflared.log"
set /a TRY=0

:loop
set /a TRY+=1
echo [tunnel] Starting cloudflared (try %TRY%). Log: %SEMOGWI_TUNNEL_LOG%
"%CF%" tunnel --no-autoupdate --url http://127.0.0.1:8000 --metrics %SEMOGWI_TUNNEL_METRICS% 2>>"%SEMOGWI_TUNNEL_LOG%"
echo [tunnel] cloudflared stopped (exit code %ERRORLEVEL%). Last log lines:
powershell -NoProfile -Command "Get-Content -LiteralPath $env:SEMOGWI_TUNNEL_LOG -Tail 3"
if %TRY% GEQ 8 goto :giveup
set /a WAIT=60*TRY
if %WAIT% GTR 300 set WAIT=300
echo [tunnel] Retrying in %WAIT% seconds. Close this window to stop.
timeout /t %WAIT% /nobreak >nul
goto :loop

:giveup
echo [tunnel] Gave up after %TRY% tries. Check the internet connection, then run share.bat again.
pause