#!/bin/bash

# RTSP Audio Event Recorder Systemd Installer
# Version : 1.0b2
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
        echo "Stopping instance: $instance"
        systemctl stop "$instance" 2>/dev/null || true
        echo "Disabling instance: $instance"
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
# Copy template to /etc/systemd/system if changed
# --------------------------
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

    for conf in "${CONFIG_FILES[@]}"; do
        name=$(basename "$conf" .conf)
        instance="${name#rtsp_audio_event_recorder-}"
        echo "Enabling and restarting instance: rtsp_audio_event_recorder@${instance}.service"
        systemctl enable "rtsp_audio_event_recorder@${instance}.service" >/dev/null 2>&1
        systemctl restart "rtsp_audio_event_recorder@${instance}.service"
    done
else
    echo "No changes in template. Skipping copy and service restart."
fi

# --------------------------
# Additional instructions
# --------------------------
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
echo "  ./install-systemd.sh -d"
echo
echo "Installer finished. All template files are in $SYSTEMD_DIR"