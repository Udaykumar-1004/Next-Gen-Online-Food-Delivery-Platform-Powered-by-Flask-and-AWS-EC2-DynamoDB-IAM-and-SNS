@echo off
setlocal
cd /d "%~dp0"
if not exist "backend\.venv\Scripts\python.exe" (
  echo Please run install_dependencies.bat first.
  pause
  exit /b 1
)
if not exist "frontend\node_modules" (
  echo Please run install_dependencies.bat first.
  pause
  exit /b 1
)
start "NextGenFood Backend - Flask" cmd /k call "%~dp0start_backend.bat"
timeout /t 3 /nobreak >nul
start "NextGenFood Frontend - React" cmd /k call "%~dp0start_frontend.bat"
echo Backend and frontend terminals have been opened.
echo Frontend: http://localhost:5173
echo Backend:  http://localhost:5000/api/health
