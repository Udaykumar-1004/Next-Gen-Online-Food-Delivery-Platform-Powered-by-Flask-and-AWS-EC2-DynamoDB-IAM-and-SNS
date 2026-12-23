@echo off
setlocal
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
  echo Backend environment not found. Run install_dependencies.bat first.
  pause
  exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul
echo Starting NextGenFood Flask API...
echo API: http://localhost:5000
echo Health check: http://localhost:5000/api/health
".venv\Scripts\python.exe" app.py
pause
