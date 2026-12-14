@echo off
rem News Search - inicia o motor local (se preciso) e abre a pesquisa no navegador
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0abrir.ps1" %*
