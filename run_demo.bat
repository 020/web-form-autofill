@echo off
rem Double-click to watch the demo: a browser opens and fills in the form row by row.
cd /d "%~dp0"
python demo.py --on-error continue
echo.
pause
