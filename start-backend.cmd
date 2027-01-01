@echo off
rem Start the LearnSphere API on http://127.0.0.1:8000
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Creating Python virtual environment...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
)
if not exist "backend\.env" (
  copy "backend\.env.example" "backend\.env" >nul
  echo Created backend\.env from backend\.env.example. Edit it to change settings.
)
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
