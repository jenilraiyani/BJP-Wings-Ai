@echo off
cd /d "%~dp0backend"
if not exist .venv\Scripts\python.exe (echo Run setup.bat first. & pause & exit /b 1)
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8000"
echo QueryCraft AI: http://127.0.0.1:8000   API docs: http://127.0.0.1:8000/docs
echo Press Ctrl+C to stop.
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
