#!/bin/bash

# RTSP Audio Event Recorder Systemd Installer
# Version : 1.0b5
# Date    : 01-03-2026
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
SINGLE_INSTANCE=""

while getopts "f:dc:" opt; do
  case $opt in
    f) INSTALLER_CONF="$OPTARG" ;;
    d) MODE="delete" ;;
    c) SINGLE_INSTANCE="$OPTARG" ;;
    *) echo "Usage: $0 [-f install-systemd.conf] [-d] [-c instance_name]"; exit 1 ;;
  esac
done

# --------------------------
# Paths and defaults
# --------------------------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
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

# --------------------------
# Load installer configuration if exists
# --------------------------
if [ -f "$INSTALLER_CONF" ]; then
    echo "Loading installer config: $INSTALLER_CONF"
    source "$INSTALLER_CONF"
fi

# --------------------------
# Delete mode
# --------------------------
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

# --------------------------
# Install mode
# --------------------------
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

# --------------------------
# Prepare systemd-files dir
# --------------------------
mkdir -p "$SYSTEMD_DIR"
rm -f "$SYSTEMD_DIR"/rtsp_audio_event_recorder@*.service

# --------------------------
# Check config files
# --------------------------
if [ -n "$SINGLE_INSTANCE" ]; then
    CONF_FILE="$CONFIGS_PATH/rtsp_audio_event_recorder-${SINGLE_INSTANCE}.conf"
    if [ ! -f "$CONF_FILE" ]; then
        echo "Error: No configuration file found: $CONF_FILE"
        exit 1
    fi
    CONFIG_FILES=("$CONF_FILE")
else
    CONFIG_FILES=("$CONFIGS_PATH"/rtsp_audio_event_recorder-*.conf)
    if [ ${#CONFIG_FILES[@]} -eq 0 ]; then
        echo "Error: No configuration files found in $CONFIGS_PATH"
        exit 1
    fi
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
ExecStart=$PYTHON_BIN $WORKDIR/rtsp_audio_event_recorder.py -f $CONFIGS_PATH/rtsp_audio_event_recorder-%i.conf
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
else
    echo "No changes in template. Skipping copy."
fi

# --------------------------
# Enable and restart instances
# --------------------------
for conf in "${CONFIG_FILES[@]}"; do
    name=$(basename "$conf" .conf)
    instance="${name#rtsp_audio_event_recorder-}"
    echo "Enabling and restarting instance: rtsp_audio_event_recorder@${instance}.service"
    systemctl enable "rtsp_audio_event_recorder@${instance}.service" >/dev/null 2>&1
    systemctl restart "rtsp_audio_event_recorder@${instance}.service"
done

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
echo "To remove a single instance:"
echo "  ./install-systemd.sh -d -c instance_name"
echo
echo "Installer finished. All template files are in $SYSTEMD_DIR"