[![en](https://img.shields.io/badge/lang-en-red.svg)](README.md)
[![fr](https://img.shields.io/badge/lang-fr-yellow.svg)](README.fr.md)

# RTSP Audio Event Recorder

`rtsp-audio-event-recorder` records audio from an RTSP stream (typically an AXIS audio device such as the C8110 or P8221), detects sound events, and saves them as MP3 files with ID3 tags. It can send an HTML email notification for each event and alert a support address when the stream fails.

It is designed to run as a long-lived service, one instance per stream, under `systemd`.

## Features

- RTSP audio capture over TCP or UDP, with automatic reconnection.
- Event detection combining a Silero VAD model and an RMS threshold.
- Event segmentation with silence trimming, session rotation, and event continuity handling.
- MP3 conversion with ID3 tags (artist/score/track set from the configuration).
- Multilingual HTML email notifications with an automatic plain-text fallback.
- Stream-error alerts to a support address, rate-limited to avoid flooding.
- One PID file per instance to prevent duplicate runs.
- Multi-instance `systemd` template installer.

## Requirements

- Linux with Python **3.9+**.
- System binaries: **ffmpeg** (including **ffprobe**) and **id3v2**.
- Python modules (installed in a virtualenv): **numpy**, **soundfile**, **torch**, **torchaudio**, pinned in `requirements.txt`.
- The Silero VAD model is downloaded from `torch.hub` on first run (pinned to tag `v6.2.3`; network access required once).
- An SMTP server for notifications (e.g. a local Postfix on `localhost:25`).

## Installation

```bash
git clone https://github.com/stefaweb/rtsp-audio-event-recorder.git
cd rtsp-audio-event-recorder
./install.sh
```

`install.sh` has two phases. The command above runs the **venv** phase, which:

- checks Python ≥ 3.9 and the required system binaries;
- creates `~/logs` and `~/web`;
- creates a virtualenv at `~/.venvs` (override with `VENV_PATH=/path ./install.sh`);
- installs the pinned Python modules (`requirements.txt`) into that virtualenv.

Run the venv phase as the user that will own the service (e.g. a dedicated `recorder` user); it refuses to run as root. The **systemd** phase (`sudo ./install.sh systemd`, see below) installs the services. Run `./install.sh --help` for the full usage.

## Configuration

Copy the example configuration and edit it:

```bash
cp rtsp_audio_event_recorder.conf rtsp_audio_event_recorder-myinstance.conf
```

Key parameters (see the example file for the full list and comments):

| Parameter | Description |
|---|---|
| `PREFIX` | Name used for file names, ID3 artist, and in emails. |
| `RTSP_URL` | RTSP URL, e.g. `rtsp://host:554/axis-media/media.amp`. May include inline credentials. |
| `RTSP_USER` / `RTSP_PASSWORD` | Optional: credentials added to `RTSP_URL` with the password URL-encoded (`@`, `:`, `/` safe). A literal `%` must be written `%%`. |
| `RTSP_TRANSPORT` | `tcp` (recommended) or `udp`. |
| `SAMPLE_RATE` / `CHANNELS` | Capture format (default `16000` / `1`). |
| `VAD_THRESHOLD` / `RMS_THRESHOLD` | Event-detection sensitivity. |
| `MIN_SOUND_DURATION`, `MAX_EVENT_DURATION`, `MAX_SILENCE_DURATION`, `EVENT_CONTINUITY_SEC` | Event timing. |
| `MAX_SESSION_DURATION` | Forces a new session after this many seconds. |
| `ENABLE_MP3_CONVERSION`, `KEEP_FINAL_WAV` | Output options. |
| `HOME_DIR`, `OUTPUT_DIR`, `TEMPLATE_DIR` | File-system paths. |
| `ENABLE_EVENT_EMAILS`, `LANG`, `ERROR_MAIL_INTERVAL` | Email behaviour and language. |
| `EMAIL_FROM`, `EMAIL_TO`, `EMAIL_TO_SUPPORT` | Sender, recipient, and error recipient. |
| `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USERNAME`, `SMTP_PASSWORD` | SMTP settings. |
| `DOWNLOAD_LINK`, `URL_SERVER`, `URL_LIVE`, `WEB_LOGIN`, `WEB_PWD` | Links and credentials shown in emails. |
| `LOG_LEVEL`, `LOG_FILE` | Logging. |
| `STATE_FILE` | State file updated on each audio chunk, for external supervision (e.g. Xymon). |

## Running

### Manually

```bash
source ~/.venvs/bin/activate
python rtsp_audio_event_recorder.py -f rtsp_audio_event_recorder-myinstance.conf
```

### As a systemd service (multi-instance)

Place one configuration file per stream in `~/rtsp_audio_configs/`, named `rtsp_audio_event_recorder-<instance>.conf`. Adjust `install-systemd.conf` (target user, home, virtualenv path, config folder), then run the **systemd** phase of `install.sh` as root:

```bash
sudo ./install.sh systemd                   # install/enable/restart all instances
sudo ./install.sh systemd -c myinstance     # a single instance
sudo ./install.sh systemd -d                # remove all instances
sudo ./install.sh systemd -d -c myinstance  # remove one instance
```

The installer generates a `rtsp_audio_event_recorder@.service` template, copies it to `/etc/systemd/system/` only when it changed, runs `daemon-reload`, then enables and restarts each instance. Manage instances with the usual `systemctl` commands:

```bash
systemctl status rtsp_audio_event_recorder@myinstance.service
journalctl -u rtsp_audio_event_recorder@myinstance.service -f
```

## Email templates

Templates live in `recorder_templates/`, one set per language (suffix `.fr`, `.us`, `.de`, …). `LANG` in the configuration selects the language, with a fallback to the `.us` templates when a `LANG` template is missing:

- `email_subject_file_html.<lang>` / `email_body_file_html.<lang>` — event notification;
- `email_subject_error_html.<lang>` / `email_body_error_html.<lang>` — stream-error alert;
- `minutes.<lang>` / `seconds.<lang>` — singular/plural labels for durations.

Placeholders substituted at send time:

| Placeholder | Meaning |
|---|---|
| `{PREFIX}` | Instance name. |
| `{AMPLITUDE_ADJUSTMENT}` | Event score (RMS). |
| `{SOUND_LENGTH}` | Event duration. |
| `{INPUT_THRESHOLD}` | Auto-deletion threshold. |
| `{DOWNLOAD_LINK}` | Direct link to the MP3. |
| `{URL_SERVER}` | Web index of recordings. |
| `{URL_LIVE}` | Live-stream URL. |
| `{WEB_LOGIN}` / `{WEB_PWD}` | Storage-site credentials. |
| `{ERROR_MSG}` / `{TIMESTAMP}` | Error message and time (error templates). |

## Logs

Each instance writes to `LOG_FILE` (default `~/logs/rtsp_audio_event_recorder-<PREFIX>.log`). A sample `recorderlogs` file is provided for `/etc/logrotate.d/` (uses `copytruncate`).

Each instance also updates `STATE_FILE` (default `~/state/rtsp_audio_event_recorder-<PREFIX>.state`) on every audio chunk, for external activity supervision.

## License

GNU General Public License v3.0 — see [LICENSE](LICENSE).
