# Changelog RTSP Audio Event Recorder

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