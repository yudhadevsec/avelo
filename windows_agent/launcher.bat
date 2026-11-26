@echo off
REM Muse Remote Agent v1.4 - single launcher. Double-click this file,
REM or use the Start Menu shortcut "Muse Remote Agent".
REM It finds its own folder, no manual cd, no manual path.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0menu.ps1"
