"""
Audio management module for the Flood Early Warning Station.
Provides synthesized emergency siren tone playback (QSoundEffect + winsound fallback)
and recorded voice announcement text-to-speech playback (QTextToSpeech + SAPI fallback).

Audio design decisions:
- Siren: QSoundEffect with explicit audioDevice set to system default (without this the
  device descriptor is null and play() silently does nothing on some Windows builds).
  Volume raised to 1.0.  winsound loop is the automatic fallback if QSoundEffect errors.
- Voice (TTS): We discovered that the SAPI engine never emits a Speaking state event —
  only WinRT does.  To handle both engines reliably we use a 500-ms polling timer after
  say() to detect whether speech has actually started.  If the engine is still in Ready
  after 500 ms we assume SAPI-style silent completion and fall back to ANNOUNCE_DURATION_MS.
  We also avoid calling tts.stop() before tts.say() because on WinRT that emits a
  spurious Ready signal that can trip the completion handler prematurely.
"""

from __future__ import annotations

import math
import struct
import sys
import tempfile
import wave
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

try:
    from PySide6.QtTextToSpeech import QTextToSpeech
    HAS_QT_TTS = True
except ImportError:
    HAS_QT_TTS = False

if sys.platform == "win32":
    import winsound
else:
    winsound = None


class SirenAudioPlayer(QObject):
    """
    Generates and manages synthesized emergency siren tone playback.
    Uses QSoundEffect (with explicit audio-device binding) + Windows winsound fallback.
    """

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._wav_path: Optional[Path] = None
        self._sound_effect: Optional[QSoundEffect] = None
        self._is_muted: bool = False
        self._is_playing: bool = False
        self._pending_play: bool = False
        self._audio_available: bool = False
        self._used_winsound: bool = False

        self._initialize_audio()

    def _generate_siren_wav(self) -> Path:
        """Synthesize a 1.5-second two-tone emergency wail using the standard wave module."""
        sample_rate = 44100
        duration = 1.5
        total_samples = int(sample_rate * duration)

        temp_file = tempfile.NamedTemporaryFile(suffix="_flood_siren.wav", delete=False)
        temp_path = Path(temp_file.name)
        temp_file.close()

        with wave.open(str(temp_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)

            raw_frames = bytearray()
            phase = 0.0

            for i in range(total_samples):
                t = i / sample_rate
                freq = 875.0 + 225.0 * math.sin(2.0 * math.pi * (1.0 / duration) * t)
                phase += 2.0 * math.pi * freq / sample_rate
                envelope = 0.5 * (1.0 - math.cos(2.0 * math.pi * t / duration))
                sample_val = int(0.50 * envelope * 32767.0 * math.sin(phase))
                sample_val = max(-32768, min(32767, sample_val))
                raw_frames.extend(struct.pack("<h", sample_val))

            wf.writeframes(raw_frames)

        return temp_path

    def _initialize_audio(self) -> None:
        """Synthesize WAV and configure QSoundEffect with an explicit audio device."""
        try:
            self._wav_path = self._generate_siren_wav()

            effect = QSoundEffect(self)

            # KEY FIX: explicitly bind to the system default output device.
            # Without this, QSoundEffect.audioDevice() is null on many Windows builds
            # and play() silently does nothing even though status is Ready.
            default_device = QMediaDevices.defaultAudioOutput()
            if not default_device.isNull():
                effect.setAudioDevice(default_device)
                print(f"[SIREN AUDIO] Audio device set to: {default_device.description()}")
            else:
                print("[SIREN AUDIO WARNING] Default audio output device is null; using QSoundEffect default.")

            effect.statusChanged.connect(self._on_status_changed)
            effect.setSource(QUrl.fromLocalFile(str(self._wav_path)))

            loop_infinite = -2  # QSoundEffect.Loop.Infinite integer value
            if hasattr(QSoundEffect, "Loop") and hasattr(QSoundEffect.Loop, "Infinite"):
                loop_infinite = int(QSoundEffect.Loop.Infinite.value)
            effect.setLoopCount(loop_infinite)
            effect.setVolume(1.0)  # Full volume for audible emergency siren

            self._sound_effect = effect
            self._audio_available = True
            print(f"[SIREN AUDIO] Initialized siren audio with file: {self._wav_path}")
        except Exception as exc:
            print(f"[SIREN AUDIO WARNING] QSoundEffect initialization failed: {exc}. Will use winsound fallback.")
            self._audio_available = (winsound is not None)
            self._sound_effect = None

    def _on_status_changed(self) -> None:
        """Handle QSoundEffect status transitions."""
        if not self._sound_effect:
            return
        status = self._sound_effect.status()
        print(f"[SIREN AUDIO] QSoundEffect status: {status}")
        if status == QSoundEffect.Status.Ready and self._pending_play and not self._is_muted:
            self._pending_play = False
            self._sound_effect.play()
            print("[SIREN AUDIO] QSoundEffect playback started (deferred from pending).")
        elif status == QSoundEffect.Status.Error:
            print("[SIREN AUDIO ERROR] QSoundEffect reported Error status. Falling back to winsound.")
            self._fallback_to_winsound()

    def _fallback_to_winsound(self) -> None:
        """Use Windows winsound to loop-play the siren WAV when QSoundEffect fails."""
        if winsound and self._wav_path and self._wav_path.exists() and not self._is_muted:
            try:
                winsound.PlaySound(
                    str(self._wav_path),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP,
                )
                self._used_winsound = True
                print("[SIREN AUDIO] Playing siren via Windows winsound fallback.")
            except Exception as exc:
                print(f"[SIREN AUDIO ERROR] winsound playback failed: {exc}")

    @property
    def is_muted(self) -> bool:
        return self._is_muted

    def set_muted(self, muted: bool) -> None:
        self._is_muted = muted
        print(f"[SIREN AUDIO] Siren muted set to: {muted}")
        if self._sound_effect:
            try:
                self._sound_effect.setMuted(muted)
            except Exception as exc:
                print(f"[SIREN AUDIO ERROR] setMuted failed: {exc}")
        if self._used_winsound and muted and winsound:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        elif self._used_winsound and not muted and self._is_playing:
            self._fallback_to_winsound()

    def start_siren(self) -> None:
        """Begin continuous siren playback if not already playing and not muted."""
        if self._is_playing:
            return
        self._is_playing = True
        print("[SIREN AUDIO] start_siren() invoked.")

        if self._is_muted:
            print("[SIREN AUDIO] Siren is muted; audio suppressed.")
            return

        if self._sound_effect:
            try:
                status = self._sound_effect.status()
                if status == QSoundEffect.Status.Ready:
                    self._sound_effect.play()
                    print("[SIREN AUDIO] QSoundEffect.play() executed (Ready).")
                elif status == QSoundEffect.Status.Loading:
                    self._pending_play = True
                    print("[SIREN AUDIO] QSoundEffect still loading; play queued for Ready.")
                else:
                    # Error or Null — fall straight to winsound
                    print(f"[SIREN AUDIO] Unexpected status {status}; using winsound fallback.")
                    self._fallback_to_winsound()
            except Exception as exc:
                print(f"[SIREN AUDIO ERROR] QSoundEffect.play() raised: {exc}. Using winsound.")
                self._fallback_to_winsound()
        elif winsound:
            self._fallback_to_winsound()
        else:
            print("[SIREN AUDIO ERROR] No audio backend available for siren.")

    def stop_siren(self) -> None:
        """Stop siren playback."""
        if not self._is_playing:
            return
        self._is_playing = False
        self._pending_play = False
        print("[SIREN AUDIO] stop_siren() invoked.")

        if self._sound_effect:
            try:
                self._sound_effect.stop()
            except Exception as exc:
                print(f"[SIREN AUDIO ERROR] QSoundEffect.stop() raised: {exc}")

        if self._used_winsound and winsound:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
                self._used_winsound = False
            except Exception as exc:
                print(f"[SIREN AUDIO ERROR] winsound stop raised: {exc}")

    def cleanup(self) -> None:
        """Stop audio and delete the temporary WAV file."""
        self.stop_siren()
        if self._wav_path and self._wav_path.exists():
            try:
                self._wav_path.unlink()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# TTS engine behaviour notes (Windows, PySide6 6.x):
#   winrt  — emits Speaking then Ready correctly.
#   sapi   — say() starts speech but NEVER emits Speaking or Ready callbacks.
#            Speech plays physically, but no signal ever arrives.
#   mock   — instant, used only in tests.
#
# Strategy: after calling say(), wait 500 ms.
#   • If TTS is in Speaking state → wait for the Ready signal as normal.
#   • If TTS is still in Ready state (SAPI behaviour) → start the
#     ANNOUNCE_DURATION_MS safety timer so the system eventually transitions.
# ---------------------------------------------------------------------------

class VoiceAnnouncementPlayer(QObject):
    """
    Manages TTS voice announcements. Emits announcementFinished when speech ends,
    handling both winrt (signal-based) and sapi (silent, timer-based) engines.
    """
    announcementFinished = Signal()

    # How long to wait after say() before checking whether the engine emitted Speaking
    _ENGINE_CHECK_MS: int = 500

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._tts: Optional[QTextToSpeech] = None
        self._is_active: bool = False
        self._is_speaking: bool = False       # True while we expect speech to be ongoing
        self._engine_signalled: bool = False   # True if engine emitted Speaking signal
        self._is_muted: bool = False
        self._current_text: Optional[str] = None
        self._tts_available: bool = False
        self._loop_enabled: bool = False

        # Fallback timer used when the engine never signals completion (SAPI)
        self._fallback_timer = QTimer(self)
        self._fallback_timer.setSingleShot(True)
        self._fallback_timer.timeout.connect(self._on_fallback_timeout)

        self._initialize_tts()

    def _initialize_tts(self) -> None:
        if not HAS_QT_TTS:
            print("[VOICE] QTextToSpeech not installed.")
            return
        try:
            self._tts = QTextToSpeech(self)
            self._tts.setVolume(1.0)
            self._tts.stateChanged.connect(self._on_tts_state_changed)
            self._tts_available = True
            print(f"[VOICE] QTextToSpeech ready. Engine: {self._tts.engine()}, "
                  f"Available engines: {QTextToSpeech.availableEngines()}")
        except Exception as exc:
            print(f"[VOICE ERROR] QTextToSpeech init failed: {exc}")
            self._tts = None
            self._tts_available = False

    # ------------------------------------------------------------------
    def _on_tts_state_changed(self, state: QTextToSpeech.State) -> None:
        print(f"[VOICE] TTS state → {state}")
        if state == QTextToSpeech.State.Speaking:
            self._engine_signalled = True          # engine is confirmed speaking
            self._fallback_timer.stop()            # don't need the SAPI fallback
        elif state == QTextToSpeech.State.Ready:
            if self._is_speaking and self._engine_signalled:
                # Normal winrt completion path
                self._is_speaking = False
                self._engine_signalled = False
                print("[VOICE] Announcement finished (engine signal).")
                self._finish_announcement()

    def _check_engine_started(self) -> None:
        """
        Called 500 ms after say().  If the engine never emitted Speaking
        (SAPI behaviour), arm the duration-based fallback timer instead.
        """
        if not self._is_speaking:
            return  # already finished or stopped
        if self._engine_signalled:
            return  # winrt already confirmed — waiting for Ready
        # SAPI path: speech is playing but no signals will come.
        # Use ANNOUNCE_DURATION_MS as the minimum hold duration.
        from flood_fsm.presentation.constants import ANNOUNCE_DURATION_MS
        print(f"[VOICE] Engine emitted no Speaking signal after {self._ENGINE_CHECK_MS} ms "
              f"(SAPI behaviour). Starting {ANNOUNCE_DURATION_MS} ms fallback timer.")
        self._fallback_timer.start(ANNOUNCE_DURATION_MS)

    def _on_fallback_timeout(self) -> None:
        """Fallback fired: treat speech as complete (SAPI / muted / no-hardware path)."""
        if self._is_speaking:
            self._is_speaking = False
            self._engine_signalled = False
            print("[VOICE] Fallback timer fired — treating announcement as complete.")
            self._finish_announcement()

    def _finish_announcement(self) -> None:
        """Common completion path: emit signal, optionally loop."""
        self.announcementFinished.emit()
        if self._is_active and self._loop_enabled and not self._is_muted and self._current_text:
            QTimer.singleShot(1500, self._loop_speak)

    # ------------------------------------------------------------------
    def _loop_speak(self) -> None:
        if self._is_active and not self._is_muted and self._current_text and self._tts:
            print(f"[VOICE] Looping: \"{self._current_text}\"")
            self._start_say(self._current_text)

    def _start_say(self, text: str) -> None:
        """Internal: reset state flags and call tts.say()."""
        self._is_speaking = True
        self._engine_signalled = False
        self._fallback_timer.stop()
        try:
            self._tts.say(text)
            # 500 ms later, check whether the engine ever emitted Speaking
            QTimer.singleShot(self._ENGINE_CHECK_MS, self._check_engine_started)
            print(f"[VOICE] say() called. Waiting for engine state events...")
        except Exception as exc:
            print(f"[VOICE ERROR] say() raised: {exc}")
            self._is_speaking = False
            self.announcementFinished.emit()

    # ------------------------------------------------------------------
    @property
    def is_muted(self) -> bool:
        return self._is_muted

    def set_muted(self, muted: bool) -> None:
        self._is_muted = muted
        print(f"[VOICE] Muted → {muted}")
        if muted:
            self._stop_tts()
        elif self._is_active and self._current_text and self._tts:
            self._start_say(self._current_text)

    def _stop_tts(self) -> None:
        """Stop TTS engine and cancel all timers without touching _is_active."""
        self._is_speaking = False
        self._engine_signalled = False
        self._fallback_timer.stop()
        if self._tts:
            try:
                self._tts.stop()
            except Exception:
                pass

    def play_announcement(self, text: str, loop: bool = False) -> None:
        """Begin voice announcement playback; emits announcementFinished when done."""
        if not text:
            return
        self._current_text = text
        self._is_active = True
        self._loop_enabled = loop
        print(f"[VOICE] play_announcement(): \"{text}\"")

        if self._is_muted or not (self._tts and self._tts_available):
            reason = "muted" if self._is_muted else "TTS unavailable"
            print(f"[VOICE] {reason} — using duration fallback.")
            from flood_fsm.presentation.constants import ANNOUNCE_DURATION_MS
            self._is_speaking = True
            self._fallback_timer.start(ANNOUNCE_DURATION_MS)
            return

        self._start_say(text)

    def stop_announcement(self) -> None:
        """Stop all playback immediately."""
        if not self._is_active:
            return
        self._is_active = False
        self._current_text = None
        self._stop_tts()
        print("[VOICE] stop_announcement() — stopped.")
