#!/usr/bin/env bash

# RTSP Audio Event Recorder Installer Script
# Version : 1.1
# Date    : 22-12-2026
# Copyright (C) 2024-2026 by Stef

set -e

echo "=== RTSP Audio Event Recorder Installer ==="

# --- Virtualenv path ---
VENV_PATH="${VENV_PATH:-$HOME/.venvs}"
echo "Virtualenv path: $VENV_PATH"

# --- Detect if script is sourced or executed ---
if [[ "${BASH_SOURCE[0]}" != "${0}" ]]; then
    SCRIPT_MODE="sourced"
else
    SCRIPT_MODE="executed"
fi

# --- Check Python 3 ---
PYTHON_BIN=$(command -v python3)
if [ -z "$PYTHON_BIN" ]; then
    echo "Python3 not found. Please install it before continuing."
    return 1 2>/dev/null || exit 1
fi

PY_MAJOR=$($PYTHON_BIN -c 'import sys; print(sys.version_info.major)')
PY_MINOR=$($PYTHON_BIN -c 'import sys; print(sys.version_info.minor)')
if (( PY_MAJOR < 3 )) || (( PY_MAJOR == 3 && PY_MINOR < 9 )); then
    echo "Python >= 3.9 required. Current version: $PY_MAJOR.$PY_MINOR"
    return 1 2>/dev/null || exit 1
fi
echo "Python version OK: $PY_MAJOR.$PY_MINOR"

# --- Check required system binaries ---
required_binaries=("ffmpeg" "ffprobe" "id3v2")
missing_binaries=()
for cmd in "${required_binaries[@]}"; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        missing_binaries+=("$cmd")
    fi
done

if [ ${#missing_binaries[@]} -ne 0 ]; then
    echo "Warning: missing system binaries: ${missing_binaries[*]}"
    echo "Install them via your package manager and rerun."
    return 1 2>/dev/null || exit 1
fi

# --- Create project directories ---
echo "Creating project directories (logs, web)..."
mkdir -p "$HOME/logs" "$HOME/web"

# --- Create virtual environment if not present ---
if [ ! -d "$VENV_PATH" ]; then
    echo "Creating virtual environment at $VENV_PATH"
    mkdir -p "$(dirname "$VENV_PATH")"
    python3 -m venv "$VENV_PATH"
else
    echo "Virtual environment already exists (preserved)"
fi

# --- Activate virtual environment ---
source "$VENV_PATH/bin/activate"

# --- Upgrade pip, setuptools, wheel ---
echo "Upgrading pip, setuptools, wheel..."
pip install --upgrade pip setuptools wheel --upgrade-strategy only-if-needed

# --- Python modules to install (pinned, see requirements.txt) ---
REQ_FILE="$(dirname "$0")/requirements.txt"
if [ ! -f "$REQ_FILE" ]; then
    echo "requirements.txt not found next to install.sh: $REQ_FILE"
    return 1 2>/dev/null || exit 1
fi
echo "Installing pinned Python modules from $REQ_FILE..."
pip install -r "$REQ_FILE" --extra-index-url https://download.pytorch.org/whl/cpu

# --- Installation complete ---
echo "=== Installation Complete ==="

if [ "$SCRIPT_MODE" = "sourced" ]; then
    echo "Virtual environment activated in current shell."
    echo "You can now run:"
    echo "  python rtsp_audio_event_recorder.py"
else
    echo "To activate the environment, run:"
    echo "  source $VENV_PATH/bin/activate"
fi