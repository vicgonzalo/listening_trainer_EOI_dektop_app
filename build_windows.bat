@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
set LOG_FILE=build_windows.log

echo ============================================================ > "%LOG_FILE%"
echo  Listening EOI Trainer v11 - Windows build >> "%LOG_FILE%"
echo ============================================================ >> "%LOG_FILE%"
echo Working directory: %CD% >> "%LOG_FILE%"
echo Date: %DATE% %TIME% >> "%LOG_FILE%"

echo ============================================================
echo  Listening EOI Trainer v11 - Windows build
echo ============================================================
echo Working directory: %CD%

if not exist "listening_eoi_trainer_v11.py" (
  echo ERROR: missing listening_eoi_trainer_v11.py
  echo ERROR: missing listening_eoi_trainer_v11.py >> "%LOG_FILE%"
  pause
  exit /b 1
)
if not exist "ListeningEOITrainer.spec" (
  echo ERROR: missing ListeningEOITrainer.spec
  echo ERROR: missing ListeningEOITrainer.spec >> "%LOG_FILE%"
  pause
  exit /b 1
)
if not exist "requirements-build.txt" (
  echo ERROR: missing requirements-build.txt
  echo ERROR: missing requirements-build.txt >> "%LOG_FILE%"
  pause
  exit /b 1
)

set PY_CMD=
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3.12 --version >nul 2>nul
  if !ERRORLEVEL!==0 set PY_CMD=py -3.12
  if "!PY_CMD!"=="" (
    py -3.11 --version >nul 2>nul
    if !ERRORLEVEL!==0 set PY_CMD=py -3.11
  )
)
if "%PY_CMD%"=="" (
  where python >nul 2>nul
  if %ERRORLEVEL%==0 set PY_CMD=python
)
if "%PY_CMD%"=="" (
  echo ERROR: Python 3.12 or 3.11 was not found.
  echo Install Python 3.12 from python.org and tick "Add Python to PATH".
  echo ERROR: Python was not found. >> "%LOG_FILE%"
  pause
  exit /b 1
)

echo Python command: %PY_CMD%
echo Python command: %PY_CMD% >> "%LOG_FILE%"
%PY_CMD% --version
%PY_CMD% --version >> "%LOG_FILE%" 2>>&1

%PY_CMD% -c "import sys; raise SystemExit(0 if (sys.version_info[:2] in [(3,11),(3,12)]) else 1)"
if %ERRORLEVEL% NEQ 0 (
  echo ERROR: Please build with Python 3.12 or 3.11. Python 3.13/3.14 can cause native package issues.
  echo ERROR: unsupported Python version. >> "%LOG_FILE%"
  pause
  exit /b 1
)

%PY_CMD% -c "import platform, sys; print('Python executable:', sys.executable); print('Python architecture:', platform.machine())" >> "%LOG_FILE%" 2>>&1

echo Cleaning previous build outputs...
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
rmdir /s /q .venv_build 2>nul

%PY_CMD% -m venv .venv_build
if %ERRORLEVEL% NEQ 0 goto build_error
call .venv_build\Scripts\activate.bat

python -m pip install --upgrade pip setuptools wheel >> "%LOG_FILE%" 2>>&1
if %ERRORLEVEL% NEQ 0 goto build_error
python -m pip install --upgrade --only-binary=:all: "av>=14.0.0" >> "%LOG_FILE%" 2>>&1
if %ERRORLEVEL% NEQ 0 goto build_error
python -m pip install --upgrade -r requirements-build.txt >> "%LOG_FILE%" 2>>&1
if %ERRORLEVEL% NEQ 0 goto build_error

echo Installed package versions: >> "%LOG_FILE%"
python -c "import importlib.metadata as m; pkgs=['pyinstaller','requests','feedparser','yt-dlp','faster-whisper','imageio-ffmpeg','reportlab','av','ctranslate2']; [print(f'{p}: '+(m.version(p) if True else '')) for p in pkgs]" >> "%LOG_FILE%" 2>>&1

echo Running PyInstaller...
echo Running PyInstaller... >> "%LOG_FILE%"
python -m PyInstaller --clean --noconfirm ListeningEOITrainer.spec >> "%LOG_FILE%" 2>>&1
if %ERRORLEVEL% NEQ 0 goto build_error

if exist "dist\ListeningEOITrainer\ListeningEOITrainer.exe" (
  echo OK: dist\ListeningEOITrainer\ListeningEOITrainer.exe
  echo OK: dist\ListeningEOITrainer\ListeningEOITrainer.exe >> "%LOG_FILE%"
  echo.
  echo Distribuye la carpeta completa:
  echo   dist\ListeningEOITrainer
  echo.
  pause
  exit /b 0
) else (
  echo ERROR: no executable was created.
  echo ERROR: no executable was created. >> "%LOG_FILE%"
  dir dist /s >> "%LOG_FILE%" 2>>&1
  pause
  exit /b 1
)

:build_error
echo.
echo ERROR: Build failed. Open build_windows.log and copy the last lines if you need help.
echo ERROR: Build failed. >> "%LOG_FILE%"
pause
exit /b 1
