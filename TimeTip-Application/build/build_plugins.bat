@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" -PluginsOnly %*
set "result=%errorlevel%"
if not "%result%"=="0" (
    echo Plugin packaging failed. See the error above.
) else (
    echo Created module ZIPs in "%~dp0..\plugin".
)
if not defined TIMETIP_BUILD_NO_PAUSE pause
exit /b %result%
