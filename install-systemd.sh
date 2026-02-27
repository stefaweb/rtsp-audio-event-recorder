#!/bin/bash

# RTSP Audio Event Recorder Systemd Installer
# Version : 1.0b1
# Date    : 27-02-2026
# Copyright (C) 2024-2026 by Stef

# --------------------------
# Check if running as root
# --------------------------
if [ "$EUID" -ne 0 ]; then
    echo "Error: This installer must be run as root."
    exit 1
fi

# --------------------------
# Parse options
# --------------------------
MODE="install"
INSTALLER_CONF=""
while getopts "f:d" opt; do
  case $opt in
    f) INSTALLER_CONF="$OPTARG" ;;
    d) MODE="delete" ;;
    *) echo "Usage: $0 [-f installer.conf] [-d]"; exit 1 ;;
  esac
done

# --------------------------
# Paths and defaults
# --------------------------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
INSTALLER_CONF="${INSTALLER_CONF:-$SCRIPT_DIR/installer.conf}"

TARGET_USER="recorder"
TARGET_GROUP="recorder"
TARGET_HOME="/home/$TARGET_USER"
PYTHON_BIN="$TARGET_HOME/.venvs/bin/python"
CONFIG_DIR="$TARGET_HOME"
WORKDIR="$TARGET_HOME"
SYSTEMD_DIR="$SCRIPT_DIR/systemd-files"
SYSTEMD_ETC_DIR="/etc/systemd/system"

# --------------------------
# Load installer configuration if exists
# --------------------------
if [ -f "$INSTALLER_CONF" ]; then
    echo "Loading installer config: $INSTALLER_CONF"
    source "$INSTALLER_CONF"
fi

# --------------------------
# Delete mode (stop, disable, remove systemd files)
# --------------------------
if [ "$MODE" == "delete" ]; then
    echo "=== Delete mode: stopping, disabling, and removing installed systemd files in $SYSTEMD_ETC_DIR ==="

    shopt -s nullglob
    FOUND=0
    for f in "$SYSTEMD_ETC_DIR"/rtsp_audio_event_recorder@*.service; do
        FOUND=1
        instance=$(basename "$f" .service)
        echo "Stopping and disabling systemd instance: $instance"
        systemctl stop "$instance" 2>/dev/null || true
        systemctl disable "$instance" 2>/dev/null || true
        echo "Removing systemd file: $f"
        rm -f "$f"
    done
    shopt -u nullglob

    if [ $FOUND -eq 0 ]; then
        echo "No rtsp_audio_event_recorder systemd files found in $SYSTEMD_ETC_DIR"
    else
        echo "All systemd instances removed."
    fi

    exit 0
fi

# --------------------------
# Install mode
# --------------------------
echo "=== RTSP Audio Event Recorder Systemd Installer ==="
echo "Target user        : $TARGET_USER"
echo "Target group       : $TARGET_GROUP"
echo "Target home        : $TARGET_HOME"
echo "Config directory   : $CONFIG_DIR"
echo "Working directory  : $WORKDIR"
echo "Python executable  : $PYTHON_BIN"
echo "Systemd output dir : $SYSTEMD_DIR"
echo

# --------------------------
# Prepare systemd-files dir
# --------------------------
mkdir -p "$SYSTEMD_DIR"
# Remove old template locally
rm -f "$SYSTEMD_DIR"/rtsp_audio_event_recorder@*.service

# --------------------------
# Check config files
# --------------------------
CONFIG_FILES=("$CONFIG_DIR"/rtsp_audio_event_recorder-*.conf)
if [ ${#CONFIG_FILES[@]} -eq 0 ]; then
    echo "Error: No configuration files found in $CONFIG_DIR"
    exit 1
fi

echo "Found configuration files:"
for conf in "${CONFIG_FILES[@]}"; do
    echo "  - $(basename "$conf")"
done
echo

# --------------------------
# Create systemd template unit in systemd-files
# --------------------------
TEMPLATE_FILE="$SYSTEMD_DIR/rtsp_audio_event_recorder@.service"
cat > "$TEMPLATE_FILE" <<EOF
[Unit]
Description=RTSP Audio Event Recorder (%i)
After=network.target

[Service]
User=$TARGET_USER
Group=$TARGET_GROUP
WorkingDirectory=$WORKDIR
ExecStart=$PYTHON_BIN $WORKDIR/rtsp_audio_event_recorder.py -f $CONFIG_DIR/rtsp_audio_event_recorder-%i.conf
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

chmod 644 "$TEMPLATE_FILE"
echo "Systemd template created: $TEMPLATE_FILE"
echo

# --------------------------
# Copy template to /etc/systemd/system and enable instances
# --------------------------
echo "Installing template into $SYSTEMD_ETC_DIR..."
cp "$TEMPLATE_FILE" "$SYSTEMD_ETC_DIR/" || { echo "Error: failed to copy template"; exit 1; }

for conf in "${CONFIG_FILES[@]}"; do
    name=$(basename "$conf" .conf)
    instance="${name#rtsp_audio_event_recorder-}"
    echo "Enabling and starting instance: rtsp_audio_event_recorder@${instance}.service"
    systemctl enable --now "rtsp_audio_event_recorder@${instance}.service" || echo "Warning: failed to enable/start $instance"
done

# --------------------------
# Useful commands
# --------------------------
echo
echo "=== Useful systemd commands for RTSP Audio Event Recorder ==="
echo "List all running instances:"
echo "  systemctl status 'rtsp_audio_event_recorder@*'"
echo "Stop an instance:"
echo "  systemctl stop rtsp_audio_event_recorder@<instance>.service"
echo "Start an instance:"
echo "  systemctl start rtsp_audio_event_recorder@<instance>.service"
echo "Restart an instance:"
echo "  systemctl restart rtsp_audio_event_recorder@<instance>.service"
echo "Enable an instance at boot:"
echo "  systemctl enable rtsp_audio_event_recorder@<instance>.service"
echo "Disable an instance at boot:"
echo "  systemctl disable rtsp_audio_event_recorder@<instance>.service"
echo "Follow logs of an instance:"
echo "  journalctl -fu rtsp_audio_event_recorder@<instance>.service"
echo "Remove all instances (delete mode):"
echo "  sudo ./install-systemd.sh -d"
echo

echo "All instances installed and started."
echo "Installer finished. All template files are in $SYSTEMD_DIR"