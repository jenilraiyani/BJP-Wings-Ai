@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul || (echo Python was not found. Install Python 3.12 or newer from python.org & exit /b 1)
where npm >nul 2>nul || (echo Node.js was not found. Install Node.js 22 or newer from nodejs.org & exit /b 1)

if not exist backend\.venv\Scripts\python.exe py -3 -m venv backend\.venv || exit /b 1
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt || exit /b 1
if /i "%~1"=="--no-ml" (
  echo Skipping PyTorch. Local Hugging Face models and training will be unavailable.
) else (
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-ml.txt || exit /b 1
)
backend\.venv\Scripts\python.exe backend\scripts\init_env.py || exit /b 1
if not exist samples\voters_sample.db backend\.venv\Scripts\python.exe backend\scripts\create_sample_db.py || exit /b 1

pushd frontend
call npm ci || (popd & exit /b 1)
call npm run build || (popd & exit /b 1)
popd
echo.
echo Setup finished. Run start.bat to open QueryCraft AI.
