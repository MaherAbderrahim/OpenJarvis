"""Windows SAPI text-to-speech backend — the voices already installed on the box.

SAPI5 ships with every Windows install, so this backend gives a working local
voice with no model download, no API key and no network. It is the fallback
when no neural backend (Kokoro) and no cloud backend (OpenAI, Cartesia,
ElevenLabs) is configured.

Output is a real RIFF/WAVE file written by SAPI itself; the sample rate is
read back from the header instead of being assumed, because the effective
format depends on the installed voice and the system audio configuration.
"""

from __future__ import annotations

import contextlib
import io
import logging
import os
import tempfile
import threading
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

logger = logging.getLogger(__name__)

# SAPI's ``Rate`` is an integer from -10 (slowest) to 10 (fastest). The
# config exposes a float multiplier, so map 1.0 -> 0 and scale from there.
_MAX_SAPI_RATE = 10
_RATE_PER_MULTIPLIER = 5

# Default sample rate reported when the WAV header cannot be parsed.
_FALLBACK_SAMPLE_RATE = 22050

_import_lock = threading.RLock()


def _import_win32() -> Any:
    """Import the COM layer, raising ImportError when pywin32 is missing."""
    import win32com.client  # noqa: PLC0415 — optional dependency, imported lazily

    return win32com.client


@contextlib.contextmanager
def _sapi_voice(voice_name: str = ""):
    """Yield a configured ``SAPI.SpVoice`` instance."""
    win32 = _import_win32()
    voice = win32.Dispatch("SAPI.SpVoice")
    if voice_name:
        for token in voice.GetVoices():
            try:
                if str(token.GetDescription()) == voice_name:
                    voice.Voice = token
                    break
            except Exception:  # noqa: BLE001 — a broken token must not break the scan
                continue
    with contextlib.suppress(Exception):
        voice.Volume = 100
    yield voice


@TTSRegistry.register("sapi")
class WindowsSapiTTSBackend(TTSBackend):
    """SAPI5 synthesis — the system voices, always present, fully offline."""

    backend_id = "sapi"

    def _voice_names(self) -> List[str]:
        try:
            with _sapi_voice() as voice:
                names: List[str] = []
                for token in voice.GetVoices():
                    try:
                        names.append(str(token.GetDescription()))
                    except Exception:  # noqa: BLE001
                        continue
                return names
        except Exception:  # noqa: BLE001 — no COM / no pywin32
            return []

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str = "",
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> TTSResult:
        if not text.strip():
            raise ValueError("Nothing to synthesize")

        win32 = _import_win32()

        with _import_lock:
            voice = win32.Dispatch("SAPI.SpVoice")
            if voice_id:
                for token in voice.GetVoices():
                    try:
                        if str(token.GetDescription()) == voice_id:
                            voice.Voice = token
                            break
                    except Exception:  # noqa: BLE001
                        continue

            rate = int(round((float(speed) - 1.0) * _RATE_PER_MULTIPLIER))
            voice.Rate = max(-_MAX_SAPI_RATE, min(_MAX_SAPI_RATE, rate))

            handle, path = tempfile.mkstemp(suffix=".wav", prefix="jarvis-sapi-")
            os.close(handle)
            wav_path = Path(path)

            try:
                stream = win32.Dispatch("SAPI.SpFileStream")
                stream.Open(str(wav_path), 3)  # SSFMCreateForWrite
                voice.AudioOutputStream = stream
                voice.Speak(text, 0)  # SVSFlagsAsync = 0 -> speak synchronously
                stream.Close()
                audio = wav_path.read_bytes()
            finally:
                with contextlib.suppress(OSError):
                    wav_path.unlink()

        sample_rate = _FALLBACK_SAMPLE_RATE
        with contextlib.suppress(Exception):
            with contextlib.closing(wave.open(io.BytesIO(audio), "rb")) as wav:
                sample_rate = wav.getframerate()

        return TTSResult(
            audio=audio,
            format="wav",
            duration_seconds=round(len(text) / 15.0, 2),
            voice_id=voice_id or self._default_voice_name(),
            sample_rate=sample_rate,
            metadata={"backend": "sapi"},
        )

    def _default_voice_name(self) -> str:
        names = self._voice_names()
        return names[0] if names else ""

    def available_voices(self) -> List[str]:
        return self._voice_names()

    def voice_details(self) -> List[Dict[str, str]]:
        """Return the SAPI voices with their language and gender.

        SAPI tokens expose both as attributes; ``Gender`` is localized, so
        the value is normalized by the catalog rather than trusted as-is.
        """
        try:
            with _sapi_voice() as voice:
                details: List[Dict[str, str]] = []
                for token in voice.GetVoices():
                    try:
                        name = str(token.GetDescription())
                    except Exception:  # noqa: BLE001
                        continue
                    try:
                        language = str(token.GetAttribute("Language") or "")
                    except Exception:  # noqa: BLE001
                        language = ""
                    try:
                        gender = str(token.GetAttribute("Gender") or "")
                    except Exception:  # noqa: BLE001
                        gender = ""
                    details.append(
                        {
                            "id": name,
                            "name": name,
                            "language": language,
                            "gender": gender,
                        }
                    )
                return details
        except Exception:  # noqa: BLE001 — no COM / no pywin32
            return []

    def health(self) -> bool:
        """Ready when COM is reachable and at least one voice is installed."""
        try:
            return bool(self._voice_names())
        except Exception:  # noqa: BLE001
            return False


def _read_wav_rate(data: bytes) -> Optional[int]:
    """Best-effort sample-rate read for a RIFF/WAVE payload."""
    with contextlib.suppress(Exception):
        with contextlib.closing(wave.open(io.BytesIO(data), "rb")) as wav:
            return int(wav.getframerate())
    return None


__all__ = ["WindowsSapiTTSBackend"]
