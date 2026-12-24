@echo off
cd /d "%~dp0"
python -m pc_helper.server %*
pause
