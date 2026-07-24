#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
LOG_FILE="build_macos.log"
exec > >(tee "$LOG_FILE") 2>&1

echo "============================================================"
echo " Listening EOI Trainer v11 - macOS build"
echo "============================================================"
echo "Working directory: $(pwd)"
echo "Date: $(date)"
echo "Mac architecture: $(uname -m)"

required_files=("listening_eoi_trainer_v11.py" "ListeningEOITrainer.spec" "requirements-build.txt")
for f in "${required_files[@]}"; do
  if [[ ! -f "$f" ]]; then
    echo "ERROR: missing required file: $f"
    echo "Make sure you are running this script inside the unzipped build kit folder."
    exit 1
  fi
done

if ! xcode-select -p >/dev/null 2>&1; then
  echo "ERROR: Apple Command Line Tools are not installed."
  echo "Run this command, complete the Apple installer, and then run this script again:"
  echo "  xcode-select --install"
  exit 1
fi

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "$PYTHON_BIN" ]]; then
  for candidate in python3.12 python3.11; do
    if command -v "$candidate" >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  done
fi

if [[ -z "$PYTHON_BIN" ]]; then
  echo "ERROR: Python 3.12 or 3.11 was not found."
  echo "Recommended with Homebrew:"
  echo "  brew install python@3.12"
  exit 1
fi

echo "Python command: $PYTHON_BIN"
"$PYTHON_BIN" --version
"$PYTHON_BIN" - <<'PY'
import platform, sys
print("Python executable:", sys.executable)
print("Python architecture:", platform.machine())
if sys.version_info >= (3, 13):
    raise SystemExit("ERROR: Please build with Python 3.12 or 3.11. Python 3.13/3.14 often lacks binary wheels for native packages.")
if sys.version_info < (3, 11):
    raise SystemExit("ERROR: Please build with Python 3.12 or 3.11.")
PY

echo "Cleaning previous build outputs..."
rm -rf build dist .venv_build

"$PYTHON_BIN" -m venv .venv_build
source .venv_build/bin/activate
python -m pip install --upgrade pip setuptools wheel

# Force binary wheel for PyAV to avoid compiling FFmpeg bindings locally.
python -m pip install --upgrade --only-binary=:all: "av>=14.0.0"
python -m pip install --upgrade -r requirements-build.txt

echo "Installed package versions:"
python - <<'PY'
import importlib.metadata as m
for pkg in ["pyinstaller", "requests", "feedparser", "yt-dlp", "faster-whisper", "imageio-ffmpeg", "reportlab", "av", "ctranslate2"]:
    try:
        print(f"{pkg}: {m.version(pkg)}")
    except Exception as exc:
        print(f"{pkg}: not found ({exc})")
PY

echo "Running PyInstaller..."
python -m PyInstaller --clean --noconfirm ListeningEOITrainer.spec

echo "============================================================"
echo "Build result:"
if [[ -d "dist/Listening EOI Trainer.app" ]]; then
  echo "OK: dist/Listening EOI Trainer.app"
fi
if [[ -f "dist/ListeningEOITrainer/ListeningEOITrainer" ]]; then
  echo "OK: dist/ListeningEOITrainer/ListeningEOITrainer"
fi
if [[ ! -d "dist/Listening EOI Trainer.app" && ! -f "dist/ListeningEOITrainer/ListeningEOITrainer" ]]; then
  echo "ERROR: no app/executable was created. Last files in dist:"
  find dist -maxdepth 4 -print || true
  exit 1
fi

echo "Contents of dist:"
find dist -maxdepth 3 -print

echo "============================================================"
echo "Finished. Build log saved in: $LOG_FILE"
echo "To open the app:"
echo "  open \"dist/Listening EOI Trainer.app\""
echo "============================================================"
