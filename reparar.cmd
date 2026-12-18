@echo off
rem News Search - reparo: atualiza/recupera a instalacao sem depender do atualizador instalado
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0reparar.ps1" %*
echo.
pause
