#!/usr/bin/env python3

"""
RTSP Audio Event Recorder
Version : 1.0b7
Date    : 01-03-2026
Copyright (C) 2024-2026 by Stef

Description:
    Records an RTSP audio stream, detects sound events using Silero VAD,
    saves segments as WAV files, and concatenates them into MP3 files.
    MP3 metadata includes RMS, event type, and track info.
    Event splitting is based on silence, max event duration, and session duration.
"""

# ---------------- CHECK REQUIRED MODULES ----------------
# Ensures all Python dependencies exist before running.
required_modules = [
    "os", "time", "logging", "subprocess", "numpy", "soundfile", "torch",
    "datetime", "argparse", "configparser", "signal", "sys", "io", "contextlib", "shutil"
]
missing_modules = []
for mod in required_modules:
    try:
        __import__(mod)
    except ImportError:
        missing_modules.append(mod)

if missing_modules:
    print("Error: Missing required Python modules:")
    for m in missing_modules:
        print(f"  - {m}")
    if "torch" in missing_modules:
        print("  pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu")
    print("  pip install " + " ".join([m for m in missing_modules if m != "torch"]))
    sys.exit(1)

# ---------------- CHECK REQUIRED BINARIES ----------------
# Ensures external binaries like ffmpeg, sox, and id3v2 are available.
import shutil
required_binaries = ["ffmpeg", "sox", "id3v2"]
missing_binaries = [cmd for cmd in required_binaries if not shutil.which(cmd)]
if missing_binaries:
    print("Error: Missing required binaries:")
    for b in missing_binaries:
        print(f"  - {b}")
    print(f"  sudo apt install {' '.join(missing_binaries)}")
    sys.exit(1)

# ---------------- IMPORTS ----------------
import os, time, logging, subprocess, numpy as np, soundfile as sf, torch
from datetime import datetime
import argparse, configparser, signal, sys, io, contextlib

# ---------------- ARGUMENT PARSING ----------------
parser = argparse.ArgumentParser(description="RTSP Audio Event Recorder")
parser.add_argument("-f", "--config", default=None, help="Optional config file (.conf)")
args = parser.parse_args()

# ---------------- DEFAULT CONFIG ----------------
defaults = {
    "HOME_DIR": "/home/recorder",
    "PREFIX": "segment_name",
    "RTSP_URL": "",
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
    "OUTPUT_DIR": None,
    "LOG_FILE": None,
    "LOG_LEVEL": "INFO",
    "SILENCE_PADDING_SEC": 1.0,
    "TRIM_START_SEC": 0.05,
    "KEEP_FINAL_WAV": False,
    "MAX_EVENT_DURATION": 240.0,
    "MAX_SESSION_DURATION": 900.0,
    "EVENT_CONTINUITY_SEC": 60.0,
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

OUTPUT_DIR = config_values.get("OUTPUT_DIR") or os.path.join(HOME_DIR, "recordings")
LOG_FILE = config_values.get("LOG_FILE") or os.path.join(HOME_DIR, "logs", f"rtsp_audio_event_recorder-{config_values['PREFIX']}.log")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

SEGMENT_TMP_DIR = "/tmp"
os.makedirs(SEGMENT_TMP_DIR, exist_ok=True)

# ---------------- APPLY CONFIG VALUES ----------------
PREFIX = config_values["PREFIX"]
RTSP_URL = config_values["RTSP_URL"]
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
SILENCE_PADDING_SEC = config_values["SILENCE_PADDING_SEC"]
TRIM_START_SEC = config_values["TRIM_START_SEC"]
KEEP_FINAL_WAV = config_values["KEEP_FINAL_WAV"]
LOG_LEVEL = config_values["LOG_LEVEL"].upper()
MAX_EVENT_DURATION = config_values["MAX_EVENT_DURATION"]
MAX_SESSION_DURATION = config_values["MAX_SESSION_DURATION"]
EVENT_CONTINUITY_SEC = config_values["EVENT_CONTINUITY_SEC"]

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
        return True
    except OSError:
        return False

if os.path.exists(PID_FILE):
    with open(PID_FILE, "r") as f:
        old_pid = int(f.read().strip())
    if pid_running(old_pid):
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

# ---------------- SIGNAL HANDLING ----------------
cleanup_done = False
def cleanup_and_exit(code=0):
    global cleanup_done
    if cleanup_done:
        return
    cleanup_done = True
    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)
    logger.info(f"RTSP stream {PREFIX} stopped.")
    sys.exit(code)

def handle_interrupt(signum, frame):
    logger.info(f"Interrupt received. Shutting down RTSP stream {PREFIX} cleanly.")
    cleanup_and_exit(0)

signal.signal(signal.SIGINT, handle_interrupt)
signal.signal(signal.SIGTERM, handle_interrupt)

# ---------------- LOAD VAD MODEL ----------------
logger.info(f"Starting RTSP stream {PREFIX}.")
logger.info("Loading Silero VAD model")
f = io.StringIO()
with contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
    vad_model, vad_utils = torch.hub.load(
        repo_or_dir="snakers4/silero-vad",
        model="silero_vad",
        force_reload=False
    )
get_speech_timestamps = vad_utils[0]
output = f.getvalue().strip()
if output:
    for line in output.splitlines():
        logger.info(line)
logger.info("Silero VAD loaded successfully")

# ---------------- UTILITY FUNCTIONS ----------------
def now_ts():
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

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
    logger.info(f"Saved WAV segment {os.path.basename(file_path)} ({len(trimmed_audio)/sr:.2f}s)")
    return file_path

def concatenate_wavs(wav_files, output_file):
    """Concatenate segments, adding padding for continuity and EVENT_CONTINUITY_SEC"""
    if not wav_files:
        return
    tmp_list_file = os.path.join(OUTPUT_DIR, "concat_list.txt")
    silence_file = os.path.join(OUTPUT_DIR, "silence.wav")
    if SILENCE_PADDING_SEC > 0 and not os.path.exists(silence_file):
        silence_samples = np.zeros(int(SILENCE_PADDING_SEC * SAMPLE_RATE), dtype=np.float32)
        sf.write(silence_file, silence_samples, SAMPLE_RATE, subtype='PCM_16')

    with open(tmp_list_file, "w") as f:
        if SILENCE_PADDING_SEC > 0:
            f.write(f"file '{silence_file}'\n")
        prev_ts = None
        for wf in wav_files:
            ts_str = os.path.basename(wf).replace(f"{PREFIX}_", "").split(".wav")[0]
            ts = datetime.strptime(ts_str, "%Y-%m-%d_%H-%M-%S")
            if prev_ts:
                gap = (ts - prev_ts).total_seconds()
                if gap > EVENT_CONTINUITY_SEC and SILENCE_PADDING_SEC > 0:
                    f.write(f"file '{silence_file}'\n")
            f.write(f"file '{wf}'\n")
            prev_ts = ts

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", tmp_list_file,
        "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-c:a", "pcm_s16le",
        output_file
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.remove(tmp_list_file)
    logger.info(f"Concatenated {len(wav_files)} segments into {os.path.basename(output_file)}")

def convert_wav_to_mp3(wav_file, vad_detected=False, high_sound=False):
    """Convert WAV to MP3 with metadata"""
    if not ENABLE_MP3_CONVERSION:
        return
    mp3_file = wav_file.replace("_final.wav", ".mp3")
    trck_value = 0
    if vad_detected and high_sound:
        trck_value = 3
    elif vad_detected:
        trck_value = 1
    elif high_sound:
        trck_value = 2

    audio_data, sr = sf.read(wav_file)
    rms_value = rms(audio_data)
    duration_sec = len(audio_data) / sr

    subprocess.run([
        "ffmpeg", "-y", "-i", wav_file, "-codec:a", "libmp3lame", "-qscale:a", "2", mp3_file
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    subprocess.run([
        "id3v2", "-a", PREFIX, "-A", f"{rms_value:.4f}", "-T", str(trck_value), mp3_file
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    logger.info(f"Converted final MP3: {os.path.basename(mp3_file)} ({duration_sec:.2f}s) metadata -a {PREFIX}, -A {rms_value:.4f}, -T {trck_value}")

    if KEEP_FINAL_WAV:
        logger.info(f"Final WAV retained: {os.path.basename(wav_file)}")
    else:
        os.remove(wav_file)

# ---------------- FFMPEG STREAM ----------------
def ffmpeg_stream():
    """Start ffmpeg to pull RTSP audio stream"""
    cmd = [
        "ffmpeg", "-loglevel", "error", "-nostdin",
        "-rtsp_transport", RTSP_TRANSPORT,
        "-fflags", "nobuffer", "-flags", "low_delay",
        "-use_wallclock_as_timestamps", "1",
        "-i", RTSP_URL,
        "-f", "s16le", "-ac", str(CHANNELS), "-ar", str(SAMPLE_RATE), "-"
    ]
    if LOG_LEVEL == "DEBUG":
        logger.debug(f"FFmpeg command: {' '.join(cmd)}")
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

# ---------------- MAIN LOOP ----------------
def main():
    segment_files = []
    buffer = np.array([], dtype=np.float32)
    last_activity_ts = None
    segment_start_ts = None
    consecutive_chunks = 0
    vad_detected = False
    high_sound = False
    startup_time = time.time()
    recording_start_time = None
    session_vad_detected = False
    session_high_sound = False
    chunk_size = SAMPLE_RATE * CHANNELS * 2  # 16-bit audio

    while True:
        try:
            logger.info(f"Connecting to RTSP stream {PREFIX}.")
            process = ffmpeg_stream()
            recording_start_time = time.time()

            while True:
                raw = process.stdout.read(chunk_size)
                if not raw:
                    raise RuntimeError(f"RTSP stream ended for {PREFIX}.")

                audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                buffer = np.concatenate((buffer, audio))
                now = time.time()

                if now - startup_time < STARTUP_IGNORE_SEC:
                    continue

                speech = get_speech_timestamps(
                    torch.from_numpy(audio),
                    vad_model,
                    threshold=VAD_THRESHOLD,
                    sampling_rate=SAMPLE_RATE
                )

                rms_value = rms(audio)
                high_sound_chunk = rms_value >= RMS_THRESHOLD
                count_chunk = speech or (high_sound_chunk and ENABLE_SOUND_EVENTS)
                consecutive_chunks = consecutive_chunks + 1 if count_chunk else 0

                if consecutive_chunks >= CONSECUTIVE_CHUNKS_REQUIRED and segment_start_ts is None:
                    segment_start_ts = now
                    vad_detected = bool(speech)
                    high_sound = high_sound_chunk

                    session_vad_detected = session_vad_detected or vad_detected
                    session_high_sound = session_high_sound or high_sound

                    logger.info(
                        f"Activity detected - Starting recording. "
                        f"VAD events: {vad_detected}, RMS: {rms_value:.4f}, HighSound: {high_sound}"
                    )

                if count_chunk:
                    last_activity_ts = now

                # --- SAVE SEGMENT ON SILENCE ---
                if segment_start_ts:
                    silence_elapsed = now - last_activity_ts if last_activity_ts else 0
                    if silence_elapsed >= MAX_SILENCE_DURATION:
                        wav_file = save_wav_file(buffer, SAMPLE_RATE)
                        if wav_file:
                            segment_files.append(wav_file)
                        buffer = np.array([], dtype=np.float32)
                        segment_start_ts = None
                        last_activity_ts = None
                        consecutive_chunks = 0

                # --- FORCE EVENT DURATION ---
                if segment_start_ts and now - segment_start_ts >= MAX_EVENT_DURATION:
                    logger.info(f"Event duration exceeded {MAX_EVENT_DURATION}s - forcing segment save.")
                    wav_file = save_wav_file(buffer, SAMPLE_RATE)
                    if wav_file:
                        segment_files.append(wav_file)
                    buffer = np.array([], dtype=np.float32)
                    segment_start_ts = None
                    last_activity_ts = None
                    consecutive_chunks = 0

                # --- SESSION DURATION CHECK ---
                session_expired = recording_start_time and now - recording_start_time >= MAX_SESSION_DURATION
                if session_expired:
                    # 1. Flush segment actif
                    if segment_start_ts and len(buffer) > 0:
                        logger.info("Session duration reached - flushing active segment.")
                        wav_file = save_wav_file(buffer, SAMPLE_RATE)
                        if wav_file:
                            segment_files.append(wav_file)
                        buffer = np.array([], dtype=np.float32)
                        segment_start_ts = None
                        last_activity_ts = None
                        consecutive_chunks = 0

                    # 2. Concat segments existants
                    if segment_files:
                        first_file_ts = os.path.basename(segment_files[0]).replace(f"{PREFIX}_", "").split(".wav")[0]
                        final_wav = os.path.join(OUTPUT_DIR, f"{PREFIX}_{first_file_ts}_final.wav")
                        concatenate_wavs(segment_files, final_wav)
                        convert_wav_to_mp3(final_wav, vad_detected, high_sound)
                        for f in segment_files:
                            if os.path.exists(f) and f != final_wav:
                                os.remove(f)
                        segment_files = []

                    # 3. Reset session timer
                    recording_start_time = now
                    logger.info(f"Session duration exceeded {MAX_SESSION_DURATION}s - starting new session.")

        except Exception as e:
            logger.error(f"Stream error: {e}")
            time.sleep(RECONNECT_DELAY)

# ---------------- ENTRY POINT ----------------
if __name__ == "__main__":
    try:
        main()
    finally:
        cleanup_and_exit(0)