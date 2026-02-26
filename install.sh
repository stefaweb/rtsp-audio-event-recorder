#!/usr/bin/env bash
set -e

echo "=== RTSP Audio Event Recorder Installer ==="

# Default virtualenv location (override via environment)
VENV_PATH="${VENV_PATH:-$HOME/.venvs/rtsp-audio}"
echo "Virtualenv path: $VENV_PATH"

# Check Python 3
PYTHON_BIN=$(command -v python3)
if [ -z "$PYTHON_BIN" ]; then
    echo "Python3 not found"
    exit 1
fi

PY_MAJOR=$($PYTHON_BIN -c 'import sys; print(sys.version_info.major)')
PY_MINOR=$($PYTHON_BIN -c 'import sys; print(sys.version_info.minor)')

if (( PY_MAJOR < 3 )) || (( PY_MAJOR == 3 && PY_MINOR < 9 )); then
    echo "Python >= 3.9 required"
    exit 1
fi
echo "Python version OK: $PY_MAJOR.$PY_MINOR"

# Install system dependencies (requires sudo)
#echo "Installing system packages (root privileges required)..."
#sudo apt update
#sudo apt install -y \
#    python3-venv \
#    python3-pip \
#    ffmpeg \
#    libavcodec-dev \
#    libavformat-dev \
#    libavdevice-dev \
#    libavutil-dev \
#    libswresample-dev \
#    libswscale-dev \
#    build-essential \
#    git \
#    curl \
#    id3v2

# Create virtual environment (user)
echo "Creating virtualenv at $VENV_PATH"
mkdir -p "$(dirname "$VENV_PATH")"
python3 -m venv "$VENV_PATH"

source "$VENV_PATH/bin/activate"

echo "Upgrading pip, setuptools, wheel..."
pip install --upgrade pip setuptools wheel

echo "Installing Python dependencies..."
pip install \
    python-dotenv \
    numpy \
    soundfile \
    sounddevice \
    torch \
    torchaudio \
    librosa \
    tensorflow-cpu==2.15.* \
    tensorflow-hub \
    ffmpeg-python \
    loguru \
    av

echo "Downloading Silero VAD model..."
python - << 'EOF'
import torch
torch.hub.load(repo_or_dir='snakers4/silero-vad', model='silero_vad', force_reload=False)
EOF

echo "=== Installation Complete ==="
echo "Activate the environment with:"
echo "  source $VENV_PATH/bin/activate"
echo "Then run:"
echo "  python rtsp_audio_event_recorder.py"