@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt
if errorlevel 1 goto end
py -m uvicorn main:app --host 127.0.0.1 --port 8000
:end
pause
