"""
Synthesized emergency siren audio driver using pure Python wave synthesis and QSoundEffect.
Gracefully falls back to visual-only if audio output hardware is absent.
"""

from __future__ import annotations

import math
import struct
import tempfile
import wave
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QSoundEffect


class SirenAudioPlayer:
    """Generates and manages synthesized emergency siren tone playback."""

    def __init__(self):
        self._wav_path: Optional[Path] = None
        self._sound_effect: Optional[QSoundEffect] = None
        self._is_muted: bool = False
        self._is_playing: bool = False
        self._audio_available: bool = False

        self._initialize_audio()

    def _generate_siren_wav(self) -> Path:
        """Synthesize a 1.5-second two-tone emergency wail using standard wave module."""
        sample_rate = 44100
        duration = 1.5
        total_samples = int(sample_rate * duration)

        temp_file = tempfile.NamedTemporaryFile(suffix="_flood_siren.wav", delete=False)
        temp_path = Path(temp_file.name)
        temp_file.close()

        with wave.open(str(temp_path), "wb") as wf:
            wf.setnchannels(1)       # Mono
            wf.setsampwidth(2)       # 16-bit
            wf.setframerate(sample_rate)

            raw_frames = bytearray()
            phase = 0.0

            for i in range(total_samples):
                t = i / sample_rate
                # Modulate frequency smoothly between 650 Hz and 1100 Hz
                freq = 875.0 + 225.0 * math.sin(2.0 * math.pi * (1.0 / duration) * t)
                phase += 2.0 * math.pi * freq / sample_rate
                
                # Sine wave with gentle envelope to eliminate clicks at loop boundary
                envelope = 0.5 * (1.0 - math.cos(2.0 * math.pi * t / duration))
                amplitude = 0.55 * envelope
                sample_val = int(amplitude * 32767.0 * math.sin(phase))
                # Clamp within int16 bounds
                sample_val = max(-32768, min(32767, sample_val))
                raw_frames.extend(struct.pack("<h", sample_val))

            wf.writeframes(raw_frames)

        return temp_path

    def _initialize_audio(self) -> None:
        """Synthesize sound file and configure QSoundEffect."""
        try:
            self._wav_path = self._generate_siren_wav()
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(str(self._wav_path)))
            effect.setLoopCount(QSoundEffect.Loop.Infinite)
            effect.setVolume(0.7)
            self._sound_effect = effect
            self._audio_available = True
        except Exception as exc:
            # Fallback gracefully if audio device or subsystem is unavailable
            self._audio_available = False
            self._sound_effect = None

    @property
    def is_muted(self) -> bool:
        return self._is_muted

    def set_muted(self, muted: bool) -> None:
        self._is_muted = muted
        if self._sound_effect:
            try:
                self._sound_effect.setMuted(muted)
            except Exception:
                pass

    def start_siren(self) -> None:
        """Begin continuous siren playback if not muted."""
        if self._is_playing:
            return
        self._is_playing = True
        if self._audio_available and self._sound_effect:
            try:
                self._sound_effect.setMuted(self._is_muted)
                self._sound_effect.play()
            except Exception:
                pass

    def stop_siren(self) -> None:
        """Stop siren playback."""
        if not self._is_playing:
            return
        self._is_playing = False
        if self._sound_effect:
            try:
                self._sound_effect.stop()
            except Exception:
                pass

    def cleanup(self) -> None:
        """Stop audio and remove temporary file."""
        self.stop_siren()
        if self._wav_path and self._wav_path.exists():
            try:
                self._wav_path.unlink()
            except Exception:
                pass

