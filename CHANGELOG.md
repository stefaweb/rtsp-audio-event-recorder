# Changelog RTSP Audio Event Recorder

## Version 1.2.0
Date: 22-12-2026

### Added
- Event onset capture: a short rolling pre-trigger buffer (the last `CONSECUTIVE_CHUNKS_REQUIRED` chunks) now starts each segment, so the chunks that triggered detection are recorded instead of being discarded (previously the segment started from the current chunk only).

### Fixed
- Reliability: at session end, source WAV segments are now deleted **only** when both the concatenation and the MP3 conversion succeed. `concatenate_wavs()` and `convert_wav_to_mp3()` return a success flag. For concatenation the output **duration** is verified to cover the sum of the input segments, because the ffmpeg concat demuxer can exit 0 while producing a truncated file when a segment is missing or unreadable; the MP3 step already fails on a non-zero ffmpeg exit. On failure the segments are kept (in the temp dir) and the session is retried on the next expiry, instead of being lost.
- Error handling: an application bug is no longer reported as a stream error. Only genuine stream failures (`RuntimeError`, `OSError`, `IOError`, `BrokenPipeError`) trigger the support alert; other exceptions are logged as `[BUG]` with a traceback and no alert.
- Bounded temp usage: after `MAX_FINALIZE_RETRIES` (5) consecutive failed session finalizations, the kept source segments and the residual `_final.wav` are dropped and a support email is sent, instead of letting kept segments accumulate in the temp dir indefinitely (closes the accumulation caveat of the reliability fix above).

### Changed
- Performance: an active segment is accumulated as a list of chunks joined once with `np.concatenate` at save time, instead of `np.append` on every chunk. This removes the O(n²) buffer recopy on long events and lowers CPU and the memory peak.
- Installer unified: `install-systemd.sh` is merged into `install.sh` as a `systemd` sub-command (`sudo ./install.sh systemd [-f <conf>] [-d] [-c <instance>]`). The default `venv` phase is unchanged and now refuses to run as root; the `systemd` phase requires root. `install.sh` bumped to 1.2; `install-systemd.sh` removed (`install-systemd.conf` and `systemd-files/` unchanged).
- Emails (event notifications and support alerts) are now sent in a detached daemon thread (`send_email_async()`), so SMTP latency can no longer stall audio capture (the main loop is not blocked waiting on `smtplib`).
- Temp files moved out of the web output directory: the ffmpeg concat list (`concat_list_<PREFIX>.txt`) is now written to the temp dir instead of `OUTPUT_DIR`.
- The silence padding file uses a fixed name (`silence_<PREFIX>.wav`) instead of a timestamped one, so it is reused and no longer accumulates.

### Notes
- Output MP3 location, file names and ID3 tags are unchanged (musicindex compatibility).
- On repeated concatenation/MP3 failure, kept segments are retried, then dropped after `MAX_FINALIZE_RETRIES` attempts (bounded temp usage, support alerted).

## Version 1.1.0
Date: 22-12-2026

### Added
- `RTSP_USER` / `RTSP_PASSWORD` options: the connection URL is built with the password URL-encoded, so `@`, `:` or `/` are safe. `RTSP_URL` with inline credentials is still accepted. With configparser interpolation, a literal `%` in `RTSP_PASSWORD` must be written `%%`.
- `STATE_FILE`: a small state file updated on every audio chunk (timestamp, status, last RMS) for external activity supervision (e.g. Xymon).
- `requirements.txt` with pinned dependencies (numpy, soundfile, torch/torchaudio CPU); `install.sh` installs from it.

### Changed
- Silero VAD pinned to tag `v6.2.3` in `torch.hub.load` (was the moving `master`).
- Credentials masked (`rtsp://***@`) in the DEBUG FFmpeg command log and in `[FFMPEG]` stderr lines.
- FFmpeg "non monotonically increasing dts" messages moved from ERROR to DEBUG.
- Email template language fallback is now `.us` (the shipped templates) instead of the non-existent `.en`.
- `install.sh` requires `ffprobe` (used by the script) and no longer `sox` (removed in 1.0.4).
- `recorderlogs` aligned with the deployed logrotate (`copytruncate`, `su recorder recorder`).
- `-timeout` comment corrected (30 seconds, not 60).

### Notes
- Output MP3 location, file names and ID3 tags are unchanged (musicindex compatibility).
- Credentials still appear in the ffmpeg process arguments (`ps`), inherent to RTSP; mitigate at system level if needed.

## Version 1.0.5
Date: 16-07-2026

- Deployed baseline prior to 1.1.0 (see git history).

## Version 1.0.4
Date: 08-07-2026

### Added
- Improved RTSP stream error handling and recovery.
- Added email alerts for stream errors with templates and rate limiting.
- Added detailed DEBUG logs for segment timing and concatenation.

### Fixed
- Fixed WAV segment gap calculation in concatenate_wavs().
- Improved session concatenation using real audio duration.
- Improved PID cleanup and shutdown handling.
- Improved handling of incomplete FFmpeg audio chunks.

### Changed
- Added microsecond precision to WAV filenames.
- Removed SoX dependency.
- Improved event RMS/session tracking.
- Simplified FFmpeg process handling.

## Version 1.0.3
Date: 20-05-2026

## Improved
	• Reliable RTSP audio capture using a new read_full_chunk() function to prevent partial chunk loss.
	• Improved logging with structured tags ([STREAM], [EVENT], [SEGMENT], [SESSION], [MP3], [EMAIL]).
	• HTML email notifications with automatic plain-text fallback for better mail client compatibility.
	• Email template system with automatic language fallback to English.
	• Safer handling of PID files and RTSP credentials in logs.
	• Improved FFmpeg pipe configuration to reduce buffering issues.
	• Various stability fixes and logging improvements.
	• Added /etc/logrotate.d/recorderlogs file.

## Version 1.0.1
Date: 04-03-2026

## Added
	• Multilingual email support using language-specific template files
	• Singular and plural handling for minutes and seconds via minutes.LANG and seconds.LANG templates
	• Automatic support email notification on critical RTSP stream errors
	• Automatic session closing based on MAX_SESSION_DURATION
	• PID file mechanism to prevent multiple instances of the script

## Improved
	• More accurate SOUND_LENGTH calculation in minutes and seconds
	• Audio accumulation only when a segment is active
	• Proper buffer reset when a new segment starts
	• Safe termination of the ffmpeg process after stream errors
	• Segment concatenation with continuity handling using EVENT_CONTINUITY_SEC
	• Email configuration validation before startup

## Fixed
	• Moved EMAIL_TO_SUPPORT block inside the exception handler to prevent NameError
	• Corrected duration rendering for recordings longer than 60 seconds
	• Fixed dynamic MP3 download link generation
	• Improved active segment flushing at session end