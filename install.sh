#!/usr/bin/env bash

# RTSP Audio Event Recorder Installer
# Version : 1.2
# Date    : 22-12-2026
# Copyright (C) 2024-2026 by Stef
#
# Single installer with two phases, run under two different accounts:
#
#   ./install.sh [venv]                 Python venv + dependencies.
#                                       Run as the recorder user, NOT root.
#                                       Can be sourced to activate the venv.
#
#   sudo ./install.sh systemd [options] systemd template unit + instances.
#                                       Run as root.
#       -f <file>   installer config (default: install-systemd.conf beside this script)
#       -d          delete mode: stop, disable and remove installed units/instances
#       -c <name>   act on a single instance only
#
#   ./install.sh --help                 Show this help.

usage() {
    cat <<'USAGE'
RTSP Audio Event Recorder installer

Usage:
  ./install.sh [venv]                  Create the Python venv and install dependencies.
                                       Run as the recorder user (NOT root).
                                       Can be sourced to activate the venv in the current shell.

  sudo ./install.sh systemd [options]  Install/update the systemd template unit and instances.
                                       Run as root.
      -f <file>   installer config (default: install-systemd.conf beside this script)
      -d          delete mode: stop, disable and remove installed units/instances
      -c <name>   act on a single instance only

  ./install.sh --help                  Show this help.

Typical first install on a host:
  su - recorder -c '/path/to/install.sh'      # or run ./install.sh as the recorder user
  sudo ./install.sh systemd                   # install/enable all instances

Remove instances:
  sudo ./install.sh systemd -d                # all instances
  sudo ./install.sh systemd -d -c <name>      # one instance
USAGE
}

# --- Resolve this script's directory (works whether sourced or executed) ---
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- Detect if script is sourced or executed ---
if [[ "${BASH_SOURCE[0]}" != "${0}" ]]; then
    SCRIPT_MODE="sourced"
else
    SCRIPT_MODE="executed"
fi

# Abort helper: return when sourced, exit otherwise.
_fail() {
    echo "$1" >&2
    return 1 2>/dev/null || exit 1
}

CMD="${1:-venv}"

case "$CMD" in
    -h|--help|help)
        usage
        return 0 2>/dev/null || exit 0
        ;;
esac

# =======================================================================
# SYSTEMD PHASE (root)
# =======================================================================
if [ "$CMD" = "systemd" ]; then
    if [ "$SCRIPT_MODE" = "sourced" ]; then
        echo "Error: the 'systemd' phase must be executed, not sourced." >&2
        return 1 2>/dev/null || exit 1
    fi

    shift  # drop the 'systemd' sub-command

    # --- Must be root ---
    if [ "$EUID" -ne 0 ]; then
        echo "Error: the 'systemd' phase must be run as root (sudo ./install.sh systemd ...)."
        exit 1
    fi

    # --- Parse options ---
    MODE="install"
    INSTALLER_CONF=""
    SINGLE_INSTANCE=""

    while getopts "f:dc:" opt; do
        case $opt in
            f) INSTALLER_CONF="$OPTARG" ;;
            d) MODE="delete" ;;
            c) SINGLE_INSTANCE="$OPTARG" ;;
            *) echo "Usage: sudo $0 systemd [-f install-systemd.conf] [-d] [-c instance_name]"; exit 1 ;;
        esac
    done

    # --- Paths and defaults ---
    INSTALLER_CONF="${INSTALLER_CONF:-$SCRIPT_DIR/install-systemd.conf}"

    # Defaults (can be overridden by install-systemd.conf)
    TARGET_USER="recorder"
    TARGET_GROUP="recorder"
    TARGET_HOME="/home/$TARGET_USER"
    PYTHON_BIN="$TARGET_HOME/.venvs/bin/python"
    CONFIGS_FOLDER="rtsp_audio_configs"
    CONFIGS_PATH="$TARGET_HOME/$CONFIGS_FOLDER"
    WORKDIR="$TARGET_HOME"
    SYSTEMD_DIR="$SCRIPT_DIR/systemd-files"
    SYSTEMD_ETC_DIR="/etc/systemd/system"

    # --- Load installer configuration if present ---
    if [ -f "$INSTALLER_CONF" ]; then
        echo "Loading installer config: $INSTALLER_CONF"
        source "$INSTALLER_CONF"
    fi
    # Recompute derived paths in case the config changed base values.
    CONFIGS_PATH="$TARGET_HOME/$CONFIGS_FOLDER"

    # --- Delete mode ---
    if [ "$MODE" == "delete" ]; then
        echo "=== Delete mode: stopping, disabling, and removing installed systemd files in $SYSTEMD_ETC_DIR ==="

        TEMPLATE_FILE="$SYSTEMD_ETC_DIR/rtsp_audio_event_recorder@.service"

        if [ -n "$SINGLE_INSTANCE" ]; then
            SERVICE="rtsp_audio_event_recorder@${SINGLE_INSTANCE}.service"

            echo "Stopping instance: $SERVICE"
            systemctl stop "$SERVICE" 2>/dev/null || true

            echo "Disabling instance: $SERVICE"
            systemctl disable "$SERVICE" 2>/dev/null || true

            LINK_FILE="$SYSTEMD_ETC_DIR/multi-user.target.wants/$SERVICE"
            if [ -L "$LINK_FILE" ]; then
                echo "Removing symlink: $LINK_FILE"
                rm -f "$LINK_FILE"
            fi

            echo "Instance $SINGLE_INSTANCE removed."

        else
            FOUND=0

            for link in "$SYSTEMD_ETC_DIR"/multi-user.target.wants/rtsp_audio_event_recorder@*.service; do
                [ -e "$link" ] || continue
                FOUND=1
                SERVICE=$(basename "$link")

                echo "Stopping instance: $SERVICE"
                systemctl stop "$SERVICE" 2>/dev/null || true

                echo "Disabling instance: $SERVICE"
                systemctl disable "$SERVICE" 2>/dev/null || true

                echo "Removing symlink: $link"
                rm -f "$link"
            done

            if [ $FOUND -eq 0 ]; then
                echo "No enabled rtsp_audio_event_recorder instances found."
            else
                echo "All enabled instances removed."
            fi

            if [ -f "$TEMPLATE_FILE" ]; then
                echo "Removing template: $TEMPLATE_FILE"
                rm -f "$TEMPLATE_FILE"
                systemctl daemon-reload
            fi
        fi

        exit 0
    fi

    # --- Install mode ---
    echo "=== RTSP Audio Event Recorder Systemd Installer ==="
    echo "Target user        : $TARGET_USER"
    echo "Target group       : $TARGET_GROUP"
    echo "Target home        : $TARGET_HOME"
    echo "Config folder      : $CONFIGS_FOLDER"
    echo "Config path        : $CONFIGS_PATH"
    echo "Working directory  : $WORKDIR"
    echo "Python executable  : $PYTHON_BIN"
    echo "Systemd output dir : $SYSTEMD_DIR"
    echo

    # --- Prepare systemd-files dir ---
    mkdir -p "$SYSTEMD_DIR"
    rm -f "$SYSTEMD_DIR"/rtsp_audio_event_recorder@*.service

    # --- Check config files ---
    if [ -n "$SINGLE_INSTANCE" ]; then
        CONF_FILE="$CONFIGS_PATH/rtsp_audio_event_recorder-${SINGLE_INSTANCE}.conf"
        if [ ! -f "$CONF_FILE" ]; then
            echo "Error: No configuration file found: $CONF_FILE"
            exit 1
        fi
        CONFIG_FILES=("$CONF_FILE")
    else
        CONFIG_FILES=("$CONFIGS_PATH"/rtsp_audio_event_recorder-*.conf)
        if [ ${#CONFIG_FILES[@]} -eq 0 ] || [ ! -f "${CONFIG_FILES[0]}" ]; then
            echo "Error: No configuration files found in $CONFIGS_PATH"
            exit 1
        fi
    fi

    echo "Found configuration files:"
    for conf in "${CONFIG_FILES[@]}"; do
        echo "  - $(basename "$conf")"
    done
    echo

    # --- Create systemd template unit in systemd-files ---
    TEMPLATE_FILE="$SYSTEMD_DIR/rtsp_audio_event_recorder@.service"
    cat > "$TEMPLATE_FILE" <<EOF
[Unit]
Description=RTSP Audio Event Recorder (%i)
After=network.target

[Service]
User=$TARGET_USER
Group=$TARGET_GROUP
WorkingDirectory=$WORKDIR
ExecStart=$PYTHON_BIN $WORKDIR/rtsp_audio_event_recorder.py -f $CONFIGS_PATH/rtsp_audio_event_recorder-%i.conf
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

    chmod 644 "$TEMPLATE_FILE"
    echo "Systemd template created: $TEMPLATE_FILE"
    echo

    # --- Copy template to /etc/systemd/system if changed ---
    ETC_TEMPLATE="$SYSTEMD_ETC_DIR/rtsp_audio_event_recorder@.service"

    if [ -f "$ETC_TEMPLATE" ]; then
        OLD_HASH=$(sha256sum "$ETC_TEMPLATE" | awk '{print $1}')
    else
        OLD_HASH=""
    fi

    NEW_HASH=$(sha256sum "$TEMPLATE_FILE" | awk '{print $1}')

    if [ "$OLD_HASH" != "$NEW_HASH" ]; then
        echo "Template changed. Copying to /etc/systemd/system and updating instances."
        cp "$TEMPLATE_FILE" "$ETC_TEMPLATE"
        chmod 644 "$ETC_TEMPLATE"
        systemctl daemon-reload
    else
        echo "No changes in template. Skipping copy."
    fi

    # --- Enable and restart instances ---
    for conf in "${CONFIG_FILES[@]}"; do
        name=$(basename "$conf" .conf)
        instance="${name#rtsp_audio_event_recorder-}"
        echo "Enabling and restarting instance: rtsp_audio_event_recorder@${instance}.service"
        systemctl enable "rtsp_audio_event_recorder@${instance}.service" >/dev/null 2>&1
        systemctl restart "rtsp_audio_event_recorder@${instance}.service"
    done

    # --- Additional instructions ---
    echo
    echo "Basic systemctl commands for reference:"
    echo "  systemctl status rtsp_audio_event_recorder@<instance>.service"
    echo "  systemctl stop   rtsp_audio_event_recorder@<instance>.service"
    echo "  systemctl start  rtsp_audio_event_recorder@<instance>.service"
    echo "  systemctl restart rtsp_audio_event_recorder@<instance>.service"
    echo "  systemctl enable  rtsp_audio_event_recorder@<instance>.service"
    echo "  systemctl disable rtsp_audio_event_recorder@<instance>.service"
    echo
    echo "To remove all installed instances, run:"
    echo "  sudo ./install.sh systemd -d"
    echo "To remove a single instance:"
    echo "  sudo ./install.sh systemd -d -c instance_name"
    echo
    echo "Installer finished. All template files are in $SYSTEMD_DIR"
    exit 0
fi

# =======================================================================
# VENV PHASE (recorder user)
# =======================================================================
if [ "$CMD" != "venv" ]; then
    echo "Unknown command: $CMD" >&2
    usage
    return 1 2>/dev/null || exit 1
fi

# Refuse root: the venv must be owned by the recorder user.
if [ "${EUID:-$(id -u)}" -eq 0 ]; then
    _fail "Error: the venv phase must NOT be run as root (the venv would be owned by root). Run it as the recorder user. For systemd, use: sudo ./install.sh systemd"
fi

set -e

echo "=== RTSP Audio Event Recorder Installer (venv) ==="

# --- Virtualenv path ---
VENV_PATH="${VENV_PATH:-$HOME/.venvs}"
echo "Virtualenv path: $VENV_PATH"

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
REQ_FILE="$SCRIPT_DIR/requirements.txt"
if [ ! -f "$REQ_FILE" ]; then
    echo "requirements.txt not found next to install.sh: $REQ_FILE"
    return 1 2>/dev/null || exit 1
fi
echo "Installing pinned Python modules from $REQ_FILE..."
pip install -r "$REQ_FILE" --extra-index-url https://download.pytorch.org/whl/cpu

# --- Installation complete ---
echo "=== venv installation complete ==="

if [ "$SCRIPT_MODE" = "sourced" ]; then
    echo "Virtual environment activated in current shell."
    echo "You can now run:"
    echo "  python rtsp_audio_event_recorder.py"
else
    echo "To activate the environment, run:"
    echo "  source $VENV_PATH/bin/activate"
fi
echo "Next, install the services as root:"
echo "  sudo ./install.sh systemd"
