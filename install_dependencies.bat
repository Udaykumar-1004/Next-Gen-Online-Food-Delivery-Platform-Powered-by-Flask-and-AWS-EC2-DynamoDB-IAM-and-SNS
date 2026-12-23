@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo NextGenFood - Dependency Installation
echo Project folder: %CD%
echo ==========================================

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python launcher "py" was not found. Install Python 3.10+ and enable Add Python to PATH.
  pause
  exit /b 1
)
where node >nul 2>nul
if errorlevel 1 (
  echo ERROR: Node.js was not found. Install Node.js 20.19+ or 22.12+ including npm.
  pause
  exit /b 1
)

echo [1/3] Creating backend virtual environment...
if not exist "backend\.venv\Scripts\python.exe" (
  py -3 -m venv "backend\.venv"
  if errorlevel 1 goto :failed
)

echo [2/3] Installing Python dependencies...
"backend\.venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :failed
"backend\.venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt"
if errorlevel 1 goto :failed

if not exist "backend\.env" copy "backend\.env.example" "backend\.env" >nul
if not exist "frontend\.env" copy "frontend\.env.example" "frontend\.env" >nul

echo [3/3] Installing frontend dependencies...
pushd "frontend"
call npm install
if errorlevel 1 (
  popd
  goto :failed
)
popd

echo SUCCESS: Dependencies installed.
echo Next: double-click start_all.bat
pause
exit /b 0

:failed
echo ERROR: Installation failed. Check the message above and verify internet access.
pause
exit /b 1
