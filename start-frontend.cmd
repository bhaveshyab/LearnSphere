@echo off
rem Start the LearnSphere web app in development mode on http://127.0.0.1:5173
rem The API must be running on http://127.0.0.1:8000 (see start-backend.cmd).
cd /d "%~dp0frontend"
if not exist "node_modules" (
  echo Installing frontend packages...
  call npm install
)
call npm run dev
