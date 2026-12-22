#!/usr/bin/env python3

"""
RTSP Audio Event Recorder
Version : 1.2.0
Date    : 22-12-2026
Copyright (C) 2024-2026 by Stef

Description:
    Records an RTSP audio stream, detects sound events using Silero VAD,
    saves detected segments as WAV files, converts them to MP3 with RMS
    and event metadata, splits recordings based on silence or
    maximum event/session duration, and can send email alerts for events.
"""

import sys
import importlib.util

# ---------------- CHECK REQUIRED MODULES ----------------
# Ensures all Python dependencies exist before running.
required_modules = {
    "numpy": "pip install numpy",
    "soundfile": "pip install soundfile",
    "torch": "pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu",
}

missing_modules = []

for module in required_modules:
    if importlib.util.find_spec(module) is None:
        missing_modules.append(module)

if missing_modules:
    print("Error: Missing required Python modules:\n")

    for module in missing_modules:
        print(f"  - {module}")

    print("\nInstallation commands:\n")

    for module in missing_modules:
        print(f"  {required_modules[module]}")

    print(f"\nPython version: {sys.version.split()[0]}")
    sys.exit(1)

# ---------------- CHECK REQUIRED BINARIES ----------------
# Ensures required external binaries are available.
import shutil
required_binaries = ["ffmpeg", "ffprobe", "id3v2"]
missing_binaries = [cmd for cmd in required_binaries if not shutil.which(cmd)]
if missing_binaries:
    print("Error: Missing required binaries:")
    for b in missing_binaries:
        print(f"  - {b}")
    print(f"  sudo apt install {' '.join(missing_binaries)}")
    sys.exit(1)

# ---------------- IMPORTS ----------------
import os
import time
import logging
import threading
import subprocess
import numpy as np
import soundfile as sf
import torch
from datetime import datetime
import argparse
import configparser
import signal
import io
import contextlib
from collections import deque
import smtplib
import re
from urllib.parse import quote, urlsplit, urlunsplit
from email.message import EmailMessage

# ---------------- ARGUMENT PARSING ----------------
parser = argparse.ArgumentParser(description="RTSP Audio Event Recorder")
parser.add_argument("-f", "--config", default=None, help="Optional config file (.conf)")
args = parser.parse_args()

# ---------------- DEFAULT CONFIG ----------------
defaults = {
    "HOME_DIR": "/home/recorder",
    "PREFIX": "segment_name",
    "RTSP_URL": "",
    "RTSP_USER": "",
    "RTSP_PASSWORD": "",
    "RTSP_TRANSPORT": "tcp",
    "RECONNECT_DELAY": 5,
    "SAMPLE_RATE": 16000,
    "CHANNELS": 1,
    "MIN_SOUND_DURATION": 1.0,
    "MAX_SILENCE_DURATION": 5.0,
    "VAD_THRESHOLD": 0.5,
    "RMS_THRESHOLD": 0.05,
    "STARTUP_IGNORE_SEC": 3,
    "CONSECUTIVE_CHUNKS_REQUIRED": 2,
    "ENABLE_SOUND_EVENTS": True,
    "ENABLE_MP3_CONVERSION": True,
    "ENABLE_EVENT_EMAILS": True,
    "OUTPUT_DIR": None,
    "LOG_FILE": None,
    "STATE_FILE": None,
    "LOG_LEVEL": "INFO",
    "SILENCE_PADDING_SEC": 1.0,
    "TRIM_START_SEC": 0.05,
    "KEEP_FINAL_WAV": False,
    "MAX_EVENT_DURATION": 240.0,
    "MAX_SESSION_DURATION": 900.0,
    "EVENT_CONTINUITY_SEC": 60.0,
    "LANG": "us",
    "ERROR_MAIL_INTERVAL": 1800,
    "EMAIL_FROM": "",
    "EMAIL_TO": "",
    "EMAIL_TO_SUPPORT": "",
    "SMTP_SERVER": "localhost",
    "SMTP_PORT": 25,
    "SMTP_USE_TLS": False,
    "SMTP_USERNAME": "",
    "SMTP_PASSWORD": "",
    "DOWNLOAD_LINK": "",
    "WEB_LOGIN": "",
    "WEB_PWD": "",
    "URL_SERVER": "",
    "URL_LIVE": "",
    "TEMPLATE_DIR": None,
    "STREAM_RECOVERY_DELAY": 10,
}

# Load configuration from file if provided
config_values = defaults.copy()
if args.config:
    if not os.path.exists(args.config):
        print(f"Config file not found: {args.config}")
        sys.exit(1)
    cfg = configparser.ConfigParser()
    cfg.read(args.config)
    for key in defaults.keys():
        if key in cfg["DEFAULT"]:
            val = cfg["DEFAULT"][key]
            if val.lower() in ("true", "false"):
                config_values[key] = val.lower() == "true"
            else:
                try:
                    config_values[key] = int(val)
                except ValueError:
                    try:
                        config_values[key] = float(val)
                    except ValueError:
                        config_values[key] = val

# ---------------- PATHS ----------------
HOME_DIR = config_values.get("HOME_DIR", "/home/recorder")
os.makedirs(HOME_DIR, exist_ok=True)
TEMPLATE_DIR = config_values.get("TEMPLATE_DIR") or os.path.join(HOME_DIR, "recorder_templates")

if not os.path.isdir(TEMPLATE_DIR):
    print(f"Template directory not found: {TEMPLATE_DIR}")
    sys.exit(1)

OUTPUT_DIR = config_values.get("OUTPUT_DIR") or os.path.join(HOME_DIR, "recordings")
LOG_FILE = config_values.get("LOG_FILE") or os.path.join(HOME_DIR, "logs", f"rtsp_audio_event_recorder-{config_values['PREFIX']}.log")
STATE_FILE = config_values.get("STATE_FILE") or os.path.join(HOME_DIR, "state", f"rtsp_audio_event_recorder-{config_values['PREFIX']}.state")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)

SEGMENT_TMP_DIR = "/tmp"
os.makedirs(SEGMENT_TMP_DIR, exist_ok=True)

# ---------------- APPLY CONFIG VALUES ----------------
PREFIX = config_values["PREFIX"]
RTSP_URL = config_values["RTSP_URL"]
RTSP_USER = config_values["RTSP_USER"]
RTSP_PASSWORD = config_values["RTSP_PASSWORD"]
RTSP_TRANSPORT = config_values["RTSP_TRANSPORT"]
RECONNECT_DELAY = config_values["RECONNECT_DELAY"]
SAMPLE_RATE = config_values["SAMPLE_RATE"]
CHANNELS = config_values["CHANNELS"]
MIN_SOUND_DURATION = config_values["MIN_SOUND_DURATION"]
MAX_SILENCE_DURATION = config_values["MAX_SILENCE_DURATION"]
VAD_THRESHOLD = config_values["VAD_THRESHOLD"]
RMS_THRESHOLD = config_values["RMS_THRESHOLD"]
STARTUP_IGNORE_SEC = config_values["STARTUP_IGNORE_SEC"]
CONSECUTIVE_CHUNKS_REQUIRED = config_values["CONSECUTIVE_CHUNKS_REQUIRED"]
ENABLE_SOUND_EVENTS = config_values["ENABLE_SOUND_EVENTS"]
ENABLE_MP3_CONVERSION = config_values["ENABLE_MP3_CONVERSION"]
ENABLE_EVENT_EMAILS = config_values["ENABLE_EVENT_EMAILS"]
SILENCE_PADDING_SEC = config_values["SILENCE_PADDING_SEC"]
TRIM_START_SEC = config_values["TRIM_START_SEC"]
KEEP_FINAL_WAV = config_values["KEEP_FINAL_WAV"]
LOG_LEVEL = config_values["LOG_LEVEL"].upper()
MAX_EVENT_DURATION = config_values["MAX_EVENT_DURATION"]
MAX_SESSION_DURATION = config_values["MAX_SESSION_DURATION"]
EVENT_CONTINUITY_SEC = config_values["EVENT_CONTINUITY_SEC"]
LANG = config_values["LANG"]
ERROR_MAIL_INTERVAL = config_values["ERROR_MAIL_INTERVAL"]
EMAIL_FROM = config_values["EMAIL_FROM"]
EMAIL_TO = config_values["EMAIL_TO"]
EMAIL_TO_SUPPORT = config_values["EMAIL_TO_SUPPORT"]
SMTP_SERVER = config_values["SMTP_SERVER"]
SMTP_PORT = config_values["SMTP_PORT"]
SMTP_USE_TLS = config_values["SMTP_USE_TLS"]
SMTP_USERNAME = config_values["SMTP_USERNAME"]
SMTP_PASSWORD = config_values["SMTP_PASSWORD"]
DOWNLOAD_LINK = config_values["DOWNLOAD_LINK"]
WEB_LOGIN = config_values["WEB_LOGIN"]
WEB_PWD = config_values["WEB_PWD"]
URL_SERVER = config_values["URL_SERVER"]
URL_LIVE = config_values["URL_LIVE"]
STREAM_RECOVERY_DELAY = config_values["STREAM_RECOVERY_DELAY"]

# ---------------- BUILD RTSP URL FROM SEPARATE CREDENTIALS ----------------
# If RTSP_USER is set, build the connection URL from RTSP_USER / RTSP_PASSWORD,
# URL-encoding each so that '@', ':' or '/' in the password do not break the URL.
# Any credentials already present in RTSP_URL are replaced. Note: with the
# default configparser interpolation, a literal '%' in RTSP_PASSWORD must be
# written '%%' in the .conf file.
if RTSP_USER:
    _parts = urlsplit(RTSP_URL)
    _host = _parts.netloc.split("@")[-1]
    _userinfo = quote(RTSP_USER, safe="")
    if RTSP_PASSWORD != "":
        _userinfo += ":" + quote(RTSP_PASSWORD, safe="")
    RTSP_URL = urlunsplit((_parts.scheme, f"{_userinfo}@{_host}", _parts.path, _parts.query, _parts.fragment))

# ---------------- EMAIL CONFIG VALIDATION ----------------
if EMAIL_TO and not EMAIL_FROM:
    print("Error: EMAIL_FROM must be set when EMAIL_TO is defined.")
    sys.exit(1)

# ---------------- CHECK CONFIG ----------------
if not RTSP_URL:
    print("RTSP_URL must be set in config file.")
    sys.exit(1)

# ---------------- PID MANAGEMENT ----------------
SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]
PID_FILE = f"/tmp/{SCRIPT_NAME}_{PREFIX}.pid"

def pid_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    else:
        return True

if os.path.exists(PID_FILE):
    with open(PID_FILE, "r") as f:
        try:
            old_pid = int(f.read().strip())
        except:
            old_pid = None
    if old_pid and pid_running(old_pid):
        print(f"Program already running with PID {old_pid} ({PID_FILE})")
        sys.exit(1)
    else:
        os.remove(PID_FILE)

with open(PID_FILE, "w") as f:
    f.write(str(os.getpid()))

# ---------------- LOGGING ----------------
logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()]
)
logger = logging.getLogger("rtsp_audio")

def redact(text):
    """Mask RTSP credentials (user:password@) before logging."""
    return re.sub(r"(rtsp://)[^/@\s]+@", r"\1***@", text)

# ---------------- SIGNAL HANDLING ----------------
import atexit

cleanup_done = False

def cleanup():
    global cleanup_done

    if cleanup_done:
        return

    cleanup_done = True

    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)

    if "logger" in globals():
        logger.info(f"RTSP stream {PREFIX} stopped.")

atexit.register(cleanup)

def handle_interrupt(signum, frame):
    logger.info(
        f"Interrupt received. Shutting down RTSP stream {PREFIX} cleanly."
    )
    cleanup()
    sys.exit(0)

signal.signal(signal.SIGINT, handle_interrupt)
signal.signal(signal.SIGTERM, handle_interrupt)

# ---------------- LOAD VAD MODEL ----------------
logger.info("============================================================")
safe_rtsp = RTSP_URL.split("@")[-1]
logger.info(f"Starting RTSP stream {PREFIX} ({safe_rtsp})")
logger.info("Loading Silero VAD model")
f = io.StringIO()
with contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
    vad_model, vad_utils = torch.hub.load(
        repo_or_dir="snakers4/silero-vad:v6.2.3",
        model="silero_vad",
        force_reload=False,
        trust_repo=True
    )
    vad_model.eval()
get_speech_timestamps = vad_utils[0]
output = f.getvalue().strip()
if output:
    for line in output.splitlines():
        logger.info(line)
logger.info("Silero VAD loaded successfully")

# ---------------- UTILITY FUNCTIONS ----------------
def now_ts():
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")

def write_state(status="ok", rms_value=None):
    """Write a small state file for external supervision (e.g. Xymon).

    Updated on every audio chunk so a probe can detect a stalled stream
    (stale timestamp) even when the tunnel is up.
    """
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as sfh:
            sfh.write(f"timestamp={int(time.time())}\n")
            sfh.write(f"iso={datetime.now().isoformat(timespec='seconds')}\n")
            sfh.write(f"prefix={PREFIX}\n")
            sfh.write(f"status={status}\n")
            if rms_value is not None:
                sfh.write(f"rms={rms_value:.4f}\n")
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        logger.debug(f"[STATE] Could not write state file: {e}")

def rms(audio):
    return np.sqrt(np.mean(np.square(audio)))

def save_wav_file(audio, sr, name_suffix="", trim_silence_ms=50):
    """Save WAV file after trimming initial/final silence"""
    if len(audio)/sr < MIN_SOUND_DURATION:
        return None
    abs_audio = np.abs(audio)
    threshold = RMS_THRESHOLD / 2
    non_silent_idx = np.where(abs_audio > threshold)[0]
    if len(non_silent_idx) == 0:
        return None
    start_idx = max(0, non_silent_idx[0] - int(trim_silence_ms/1000 * sr))
    end_idx = min(len(audio), non_silent_idx[-1] + int(trim_silence_ms/1000 * sr))
    trimmed_audio = audio[start_idx:end_idx]
    file_path = os.path.join(SEGMENT_TMP_DIR, f"{PREFIX}_{now_ts()}{name_suffix}.wav")
    sf.write(file_path, trimmed_audio, sr, subtype='PCM_16')
    logger.info(f"[SEGMENT] Saved {os.path.basename(file_path)} ({len(trimmed_audio)/sr:.2f}s)")
    return file_path

def concatenate_wavs(wav_files, output_file):
    """Concatenate segments, adding padding for continuity and EVENT_CONTINUITY_SEC"""
    if not wav_files:
        return False
    tmp_list_file = os.path.join(SEGMENT_TMP_DIR, f"concat_list_{PREFIX}.txt")
    silence_file = os.path.join(SEGMENT_TMP_DIR, f"silence_{PREFIX}.wav")
    if SILENCE_PADDING_SEC > 0 and not os.path.exists(silence_file):
        silence_samples = np.zeros(int(SILENCE_PADDING_SEC * SAMPLE_RATE), dtype=np.float32)
        sf.write(silence_file, silence_samples, SAMPLE_RATE, subtype='PCM_16')

    with open(tmp_list_file, "w") as f:
        if SILENCE_PADDING_SEC > 0:
            f.write(f"file '{silence_file}'\n")

        prev_end_ts = None
        total_input_duration = 0.0

        for wf in wav_files:

            ts_str = os.path.basename(wf).replace(f"{PREFIX}_", "").rsplit(".wav", 1)[0]
            ts = datetime.strptime(ts_str, "%Y-%m-%d_%H-%M-%S-%f")

            duration = get_audio_duration(wf)
            total_input_duration += duration

            start_ts = ts.timestamp()

            if prev_end_ts is not None:

                gap = start_ts - prev_end_ts

                logger.debug(
                    f"[SESSION] Gap between segments: {gap:.2f}s"
                )

                if gap > EVENT_CONTINUITY_SEC and SILENCE_PADDING_SEC > 0:
                    f.write(f"file '{silence_file}'\n")

            f.write(f"file '{wf}'\n")

            prev_end_ts = start_ts + duration

            logger.debug(
                f"[SESSION] Segment {os.path.basename(wf)} "
                f"start={datetime.fromtimestamp(start_ts)} "
                f"duration={duration:.2f}s "
                f"end={datetime.fromtimestamp(prev_end_ts)}"
            )

    result = subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", tmp_list_file,
        "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-c:a", "pcm_s16le",
        output_file
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.path.exists(tmp_list_file):
        os.remove(tmp_list_file)
    # The concat demuxer can exit 0 while producing a truncated file when a
    # segment is missing or unreadable, so check the output duration covers the
    # inputs (padding only adds to it) rather than trusting the return code alone.
    out_duration = get_audio_duration(output_file) if os.path.exists(output_file) else 0.0
    if result.returncode != 0 or out_duration <= 0 or out_duration + 1.0 < total_input_duration:
        logger.error(
            f"[SESSION] Concatenation failed for {os.path.basename(output_file)} "
            f"(ffmpeg exit={result.returncode}, output={out_duration:.2f}s, "
            f"expected>={total_input_duration:.2f}s); source segments kept."
        )
        return False
    logger.info(f"[SESSION] Concatenated {len(wav_files)} segments -> {os.path.basename(output_file)}")
    return True

def load_template(base_name):
    """
    Load template with language fallback.
    Example:
        base_name = "email_body_file_html"
        tries:
            email_body_file_html.fr
            email_body_file_html.us
    """

    candidates = [
        f"{base_name}.{LANG}",
        f"{base_name}.us"
    ]

    for filename in candidates:
        path = os.path.join(TEMPLATE_DIR, filename)


        if os.path.exists(path):
            logger.info(f"Loaded template: {filename}")
            with open(path, "r", encoding="utf-8") as f:
                return f.read()

    logger.error(f"No template found for {base_name} (LANG={LANG})")
    return ""

def render_template(template_str, variables):
    class SafeDict(dict):
        def __missing__(self, key):
            logger.error(f"Missing template variable: {key}")
            return "{" + key + "}"

    return template_str.format_map(SafeDict(variables))

def send_stream_error_alert(error_msg):
    logger.info("[EMAIL] send_stream_error_alert() called")
    global stream_error_active
    global last_error_mail_time

    now = time.time()

    # First error or reminder interval reached
    if (
        not stream_error_active
        or (now - last_error_mail_time) >= ERROR_MAIL_INTERVAL
    ):

        if not EMAIL_TO_SUPPORT:
            logger.error("[EMAIL] EMAIL_TO_SUPPORT is empty")
            return

        stream_error_active = True

        try:
            subject_template = load_template("email_subject_error")
            body_template = load_template("email_body_error_html")

            if subject_template and body_template:

                variables = {
                    "PREFIX": PREFIX,
                    "ERROR_MSG": error_msg,
                    "TIMESTAMP": now_ts(),
                }

                subject = render_template(subject_template, variables)
                body = render_template(body_template, variables)

            else:

                subject = f"Recorder error on {PREFIX}"
                body = (
                    f"An error occurred:\n\n"
                    f"{error_msg}\n\n"
                    f"Timestamp: {now_ts()}"
                )

            send_email_async(
                EMAIL_TO_SUPPORT,
                subject,
                body
            )

            last_error_mail_time = time.time()

            logger.info(
                f"[EMAIL] Error notification sent "
                f"(next reminder in {ERROR_MAIL_INTERVAL}s)"
            )

        except Exception as e:
            logger.error(
                f"Failed to send error alert: {e}"
            )

    else:
        logger.debug(
            "[EMAIL] Error notification skipped "
            "(waiting reminder interval)"
        )

def send_email(to_address, subject, html_body):
    if not to_address:
        return

    try:
        msg = EmailMessage()
        msg["From"] = EMAIL_FROM
        msg["To"] = to_address
        msg["Subject"] = subject

        # --- Create clean text fallback ---
        text_body = html_body

        text_body = re.sub(r"<br\s*/?>", "\n", text_body, flags=re.IGNORECASE)
        text_body = re.sub(r"</p>", "\n\n", text_body, flags=re.IGNORECASE)
        text_body = re.sub(r"</div>", "\n\n", text_body, flags=re.IGNORECASE)
        text_body = re.sub(r"<[^<]+?>", "", text_body)
        text_body = re.sub(r"\n\s+\n", "\n\n", text_body).strip()

        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=10) as server:

            if SMTP_USE_TLS:
                server.starttls()
                server.ehlo()

            if SMTP_USERNAME:
                server.login(SMTP_USERNAME, SMTP_PASSWORD)

            server.send_message(msg)

        logger.info(f"[EMAIL] Alert sent to {to_address}")

    except Exception as e:
        logger.error(f"[EMAIL] Email sending failed: {e}")

def send_email_async(to_address, subject, html_body):
    """Send an email in a detached thread so SMTP latency never blocks capture."""
    threading.Thread(
        target=send_email,
        args=(to_address, subject, html_body),
        daemon=True,
    ).start()

def convert_wav_to_mp3(wav_file, vad_detected=False, high_sound=False, avg_rms=0):
    """Convert WAV to MP3 with metadata and optionally send alert email"""
    if not ENABLE_MP3_CONVERSION:
        return True

    mp3_file = wav_file.replace("_final.wav", ".mp3")

    # --- Determine track value for metadata ---
    if vad_detected and high_sound:
        trck_value = 3
    elif vad_detected:
        trck_value = 1
    elif high_sound:
        trck_value = 2
    else:
        trck_value = 0

    # --- Read audio and compute RMS ---
    duration_sec = get_audio_duration(wav_file)

    # --- Convert WAV to MP3 ---
    try:
        subprocess.check_call(
            ["ffmpeg", "-y", "-i", wav_file, "-codec:a", "libmp3lame", "-qscale:a", "2", mp3_file],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError as e:
        logger.error(f"FFmpeg conversion failed for {wav_file}: {e}; source segments kept.")
        return False

    # --- Add ID3 metadata ---
    try:
        subprocess.check_call(
            ["id3v2", "-a", PREFIX, "-A", f"{avg_rms:.3f}", "-T", str(trck_value), mp3_file],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError as e:
        logger.error(f"ID3 metadata tagging failed: {e}")

    logger.info(
        f"[MP3] Converted {os.path.basename(mp3_file)} duration={duration_sec:.2f}s rms={avg_rms:.3f} track={trck_value}"
    )

    # --- Prepare download link dynamically ---
    final_mp3_name = os.path.basename(mp3_file)
    download_link = f"{DOWNLOAD_LINK.rstrip('/')}/{final_mp3_name}" if DOWNLOAD_LINK else ""
    if not DOWNLOAD_LINK:
        logger.warning("DOWNLOAD_LINK not configured, email link will be empty.")

    # --- Load email templates ---
    subject_filename = f"email_subject_file.{LANG}"
    body_filename = f"email_body_file_html.{LANG}"
    subject_template = load_template("email_subject_file")
    body_template = load_template("email_body_file_html")
    logger.info(f"Loaded subject template: {subject_filename}")
    logger.info(f"Loaded body template: {body_filename}")

    # --- Load minute/second localization ---
    minutes_file = load_template("minutes")
    seconds_file = load_template("seconds")

    # Defaults if template missing
    minutes_singular, minutes_plural = ("minute", "minutes")
    seconds_singular, seconds_plural = ("second", "seconds")

    if minutes_file:
        lines = minutes_file.splitlines()
        if len(lines) >= 2:
            minutes_singular = lines[0].split("=", 1)[-1].strip()
            minutes_plural = lines[1].split("=", 1)[-1].strip()
    if seconds_file:
        lines = seconds_file.splitlines()
        if len(lines) >= 2:
            seconds_singular = lines[0].split("=", 1)[-1].strip()
            seconds_plural = lines[1].split("=", 1)[-1].strip()

    # --- Compute SOUND_LENGTH with minutes/seconds ---
    minutes = int(duration_sec // 60)
    seconds = int(duration_sec % 60)

    if minutes > 0:
        min_text = minutes_singular if minutes == 1 else minutes_plural
        sec_text = seconds_singular if seconds == 1 else seconds_plural
        SOUND_LENGTH = f"{minutes} {min_text} {seconds} {sec_text}" if seconds > 0 else f"{minutes} {min_text}"
    else:
        sec_text = seconds_singular if seconds == 1 else seconds_plural
        SOUND_LENGTH = f"{seconds} {sec_text}"

    # --- Prepare variables and render email ---
    if subject_template and body_template:
        variables = {
            "PREFIX": PREFIX,
            "AMPLITUDE_ADJUSTMENT": f"{avg_rms:.3f}",
            "SOUND_LENGTH": SOUND_LENGTH,
            "DOWNLOAD_LINK": download_link,
            "INPUT_THRESHOLD": RMS_THRESHOLD,
            "WEB_LOGIN": WEB_LOGIN,
            "WEB_PWD": WEB_PWD,
            "URL_SERVER": URL_SERVER,
            "URL_LIVE": URL_LIVE,
        }

        subject = render_template(subject_template, variables)
        body = render_template(body_template, variables)

        if ENABLE_EVENT_EMAILS:
            if EMAIL_TO:
                send_email_async(EMAIL_TO, subject, body)
        else:
            logger.info("[EMAIL] Event email disabled by configuration.")

    # --- Clean up WAV if not needed ---
    if KEEP_FINAL_WAV:
        logger.info(f"Final WAV retained: {os.path.basename(wav_file)}")
    else:
        if os.path.exists(wav_file):
            os.remove(wav_file)

    return True

def get_audio_duration(file_path):
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                file_path
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        return float(result.stdout.strip())
    except Exception:
        return 0.0

def read_full_chunk(pipe, chunk_size):
    """Read exactly chunk_size bytes from a stdout pipe"""
    buffer = bytearray()
    while len(buffer) < chunk_size:
        data = pipe.read(chunk_size - len(buffer))
        if not data:
            # EOF or ffmpeg process terminated
            break
        buffer.extend(data)
    return bytes(buffer)

# ---------------- FFMPEG STREAM ----------------
def ffmpeg_stream():
    cmd = [
        "ffmpeg",
        "-loglevel", "error",
        "-nostdin",
        "-rtsp_transport", RTSP_TRANSPORT,
        "-timeout", "30000000",    # 30 seconds (in microseconds)
        "-fflags", "nobuffer",
        "-flags", "low_delay",
        "-use_wallclock_as_timestamps", "1",
        "-i", RTSP_URL,
        "-f", "s16le",
        "-ac", str(CHANNELS),
        "-ar", str(SAMPLE_RATE),
        "-"
    ]

    if LOG_LEVEL == "DEBUG":
        logger.debug(f"FFmpeg command: {redact(' '.join(cmd))}")

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )

    def read_stderr():
        for line in iter(process.stderr.readline, b''):
            msg = redact(line.decode(errors="replace").strip())
            if not msg:
                continue
            # Known benign, high-frequency message: keep it out of ERROR.
            if "non monotonically increasing dts" in msg:
                logger.debug(f"[FFMPEG] {msg}")
            else:
                logger.error(f"[FFMPEG] {msg}")

    threading.Thread(
        target=read_stderr,
        daemon=True
    ).start()

    return process

# ---------------- ERROR ALERT STATE ----------------
stream_error_active = False
last_error_mail_time = 0
stream_recovery_time = 0

# Give up and drop the kept source segments after this many consecutive failed
# session finalizations, to bound temp-dir usage (otherwise they accumulate).
MAX_FINALIZE_RETRIES = 5

# ---------------- MAIN LOOP ----------------
def main():
    process = None
    recording_start_time = None
    global stream_error_active
    global stream_recovery_time
    global last_error_mail_time
    segment_files = []
    finalize_failures = 0
    session_vad_detected = False
    session_high_sound = False
    session_rms_sum = 0.0
    session_rms_count = 0
    buffer_parts = []
    pretrigger_chunks = deque(maxlen=max(1, CONSECUTIVE_CHUNKS_REQUIRED))
    last_activity_ts = None
    segment_start_ts = None
    consecutive_chunks = 0
    vad_detected = False
    high_sound = False
    startup_time = time.time()
    chunk_size = SAMPLE_RATE * CHANNELS * 2  # 16-bit audio

    while True:
        try:
            logger.info(f"[STREAM] Connecting to RTSP stream {PREFIX}")
            process = ffmpeg_stream()
            logger.debug("[STREAM] FFmpeg process started.")
            startup_time = time.time()
            if recording_start_time is None:
                recording_start_time = time.time()

            while True:
                if process.poll() is not None:
                    raise RuntimeError(
                        f"FFmpeg terminated unexpectedly (exit={process.returncode})"
                    )

                raw = read_full_chunk(process.stdout, chunk_size)

                if len(raw) == 0:
                    raise RuntimeError("No audio received from RTSP stream")

                if len(raw) < chunk_size:
                    logger.warning(
                        f"[STREAM] Incomplete audio chunk ({len(raw)} bytes), waiting..."
                    )
                    continue

                if stream_error_active:

                    if stream_recovery_time == 0:
                        stream_recovery_time = time.time()
                        logger.info(
                            f"[STREAM] RTSP stream recovered, waiting {STREAM_RECOVERY_DELAY}s confirmation..."
                        )

                    elif time.time() - stream_recovery_time >= STREAM_RECOVERY_DELAY:
                        logger.info("[STREAM] RTSP stream stable again.")
                        stream_error_active = False
                        last_error_mail_time = 0
                        stream_recovery_time = 0

                audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                audio /= 32768.0

                now = time.time()

                # Ignore startup noise
                if now - startup_time < STARTUP_IGNORE_SEC:
                    continue

                # Keep a short rolling pre-trigger buffer so an event's onset
                # (the chunks that trigger detection) is captured, not discarded.
                pretrigger_chunks.append(audio)

                # Only accumulate audio if a segment is active. Chunks are kept
                # in a list and joined once at save time (avoids O(n^2) recopy).
                if segment_start_ts is not None:
                    buffer_parts.append(audio)

                speech = get_speech_timestamps(
                    torch.from_numpy(audio),
                    vad_model,
                    threshold=VAD_THRESHOLD,
                    sampling_rate=SAMPLE_RATE
                )

                rms_value = rms(audio)
                write_state("ok", rms_value)
                high_sound_chunk = rms_value >= RMS_THRESHOLD
                count_chunk = bool(speech) or (high_sound_chunk and ENABLE_SOUND_EVENTS)
                consecutive_chunks = consecutive_chunks + 1 if count_chunk else 0

                if consecutive_chunks >= CONSECUTIVE_CHUNKS_REQUIRED and segment_start_ts is None:

                    # Start the segment from the pre-trigger buffer so the onset
                    # (the chunks that triggered detection) is not lost.
                    buffer_parts = list(pretrigger_chunks) if pretrigger_chunks else [audio]

                    segment_start_ts = now
                    vad_detected = bool(speech)
                    high_sound = high_sound_chunk

                    session_vad_detected = session_vad_detected or vad_detected
                    session_high_sound = session_high_sound or high_sound

                    logger.info(
                        f"[EVENT] Activity detected | VAD={vad_detected} RMS={rms_value:.3f} HighSound={high_sound}"
                    )

                if count_chunk:
                    last_activity_ts = now
                    session_rms_sum += rms_value
                    session_rms_count += 1

                # --- SAVE SEGMENT ON SILENCE ---
                if segment_start_ts:

                    if last_activity_ts is None:
                        last_activity_ts = now
                    silence_elapsed = now - last_activity_ts

                    if silence_elapsed >= MAX_SILENCE_DURATION:
                        segment_audio = np.concatenate(buffer_parts) if buffer_parts else np.array([], dtype=np.float32)
                        wav_file = save_wav_file(segment_audio, SAMPLE_RATE, trim_silence_ms=int(TRIM_START_SEC * 1000))
                        if wav_file:
                            segment_files.append(wav_file)
                        buffer_parts = []
                        segment_start_ts = None
                        last_activity_ts = None
                        consecutive_chunks = 0

                # --- FORCE EVENT DURATION ---
                if segment_start_ts and now - segment_start_ts >= MAX_EVENT_DURATION:
                    logger.info(f"[EVENT] Event duration exceeded {MAX_EVENT_DURATION}s - forcing segment save.")
                    segment_audio = np.concatenate(buffer_parts) if buffer_parts else np.array([], dtype=np.float32)
                    wav_file = save_wav_file(segment_audio, SAMPLE_RATE)
                    if wav_file:
                        segment_files.append(wav_file)
                    buffer_parts = []
                    segment_start_ts = None
                    last_activity_ts = None
                    consecutive_chunks = 0

                # --- SESSION DURATION CHECK ---
                session_expired = recording_start_time is not None and now - recording_start_time >= MAX_SESSION_DURATION
                if session_expired:
                    # 1. Flush active segment
                    if segment_start_ts and buffer_parts:
                        logger.info("[SESSION] Maximum session duration reached. Flushing active segment.")
                        segment_audio = np.concatenate(buffer_parts) if buffer_parts else np.array([], dtype=np.float32)
                        wav_file = save_wav_file(segment_audio, SAMPLE_RATE)
                        if wav_file:
                            segment_files.append(wav_file)
                        buffer_parts = []
                        segment_start_ts = None
                        last_activity_ts = None
                        consecutive_chunks = 0

                    # 2. Concatenate existing segments
                    if segment_files:
                        first_file_ts = os.path.basename(segment_files[0]).replace(f"{PREFIX}_", "").split(".wav")[0]
                        final_wav = os.path.join(OUTPUT_DIR, f"{PREFIX}_{first_file_ts}_final.wav")
                        avg_rms = session_rms_sum / session_rms_count if session_rms_count > 0 else 0
                        if concatenate_wavs(segment_files, final_wav) and convert_wav_to_mp3(
                            final_wav,
                            session_vad_detected,
                            session_high_sound,
                            avg_rms
                        ):
                            # Success: source segments can be removed safely
                            for f in segment_files:
                                if os.path.exists(f) and f != final_wav:
                                    os.remove(f)
                            segment_files = []
                            session_vad_detected = False
                            session_high_sound = False
                            finalize_failures = 0
                        else:
                            finalize_failures += 1
                            logger.error(
                                f"[SESSION] Concatenation or MP3 conversion failed "
                                f"(attempt {finalize_failures}/{MAX_FINALIZE_RETRIES}); "
                                f"source segments kept for the next attempt."
                            )
                            if finalize_failures >= MAX_FINALIZE_RETRIES:
                                # Bound temp-dir usage: drop the kept segments (and
                                # the residual _final.wav) and alert support.
                                dropped = sum(
                                    1 for f in segment_files
                                    if f != final_wav and os.path.exists(f)
                                )
                                for f in segment_files:
                                    if os.path.exists(f) and f != final_wav:
                                        os.remove(f)
                                if final_wav and os.path.exists(final_wav):
                                    os.remove(final_wav)
                                segment_files = []
                                session_vad_detected = False
                                session_high_sound = False
                                finalize_failures = 0
                                logger.error(
                                    f"[SESSION] Giving up after {MAX_FINALIZE_RETRIES} failed "
                                    f"attempts; dropped {dropped} segment(s) to bound temp usage."
                                )
                                if EMAIL_TO_SUPPORT:
                                    send_email_async(
                                        EMAIL_TO_SUPPORT,
                                        f"Recorder {PREFIX}: session finalize failed",
                                        f"Session finalize (concatenation/MP3) failed "
                                        f"{MAX_FINALIZE_RETRIES} times on {PREFIX}. "
                                        f"{dropped} source segment(s) were dropped to bound "
                                        f"temp usage.<br>Timestamp: {now_ts()}",
                                    )

                    # 3. Reset session timer
                    session_rms_sum = 0.0
                    session_rms_count = 0
                    recording_start_time = now
                    logger.info(
                        f"[SESSION] Maximum session duration ({MAX_SESSION_DURATION}s) reached. Starting a new session."
)

        except Exception as e:
            write_state("error")

            if isinstance(e, (RuntimeError, OSError, IOError, BrokenPipeError)):
                # Genuine stream failure: alert support and reconnect
                logger.error(f"[STREAM] Error: {e}")
                send_stream_error_alert(str(e))
            else:
                # Application bug: log with traceback, no false support alert
                logger.error(f"[BUG] Application error (no support alert): {e}", exc_info=True)

            # --- Kill ffmpeg safely ---
            try:
                if process is not None:

                    if process.poll() is None:

                        logger.info("[STREAM] Stopping FFmpeg...")

                        process.terminate()

                        try:
                            process.wait(timeout=5)

                        except subprocess.TimeoutExpired:

                            logger.warning(
                                "[STREAM] FFmpeg did not terminate, killing process."
                            )

                            process.kill()
                            process.wait()

                    logger.info("[STREAM] FFmpeg stopped.")

                    if process.stdout:
                        process.stdout.close()

                    if process.stderr:
                        process.stderr.close()

            except Exception as kill_err:
                logger.error(f"Failed to stop FFmpeg: {kill_err}")

            # --- Wait before reconnect ---
            logger.warning(
                f"[STREAM] Reconnecting in {RECONNECT_DELAY} seconds..."
            )
            time.sleep(RECONNECT_DELAY)
            logger.info("[STREAM] Reconnecting now.")

# ---------------- ENTRY POINT ----------------
if __name__ == "__main__":
    try:
        main()
    finally:
        cleanup()