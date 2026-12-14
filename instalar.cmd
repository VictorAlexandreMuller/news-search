@echo off
rem News Search - instalacao (rodar uma vez por computador)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" %*
echo.
pause
