@echo off
setlocal
cd /d "%~dp0frontend"
if not exist "node_modules" (
  echo Frontend dependencies not found. Run install_dependencies.bat first.
  pause
  exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul
echo Starting NextGenFood React frontend...
echo Open http://localhost:5173
call npm run dev
pause
