"""Windows OneCore text-to-speech backend — the neural voices of Windows 11.

Windows ships a second, higher-quality set of voices under
``Speech_OneCore`` (the ``Microsoft Julie`` / ``Microsoft Paul`` family).
They are not registered for the classic SAPI5 engine, but the WinRT
``Windows.Media.SpeechSynthesis`` API exposes them directly.

This backend is fully local: no network, no API key, no model download.
Voice IDs are the OneCore display names (``Microsoft Julie``).
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import wave
from typing import Any, Dict, List, Optional

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

logger = logging.getLogger(__name__)

# OneCore voices are stored as 16 kHz mono PCM.
_SAMPLE_RATE = 16000


def _import_winrt() -> Any:
    """Import the WinRT speech projection, raising ImportError when absent."""
    from winsdk.windows.media.speechsynthesis import SpeechSynthesizer

    return SpeechSynthesizer


def _voice_entries() -> List[Dict[str, str]]:
    """Return the OneCore voices as plain dictionaries."""
    try:
        synth_cls = _import_winrt()
        from winsdk.windows.media.speechsynthesis import VoiceGender
    except ImportError:
        return []

    entries: List[Dict[str, str]] = []
    try:
        for voice in synth_cls.all_voices:
            try:
                entries.append(
                    {
                        "id": str(voice.display_name),
                        "name": str(voice.display_name),
                        "language": str(voice.language),
                        "gender": (
                            "female" if voice.gender == VoiceGender.FEMALE else "male"
                        ),
                    }
                )
            except Exception:  # noqa: BLE001 — one broken token must not break the list
                continue
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not enumerate OneCore voices: %s", exc)
    return entries


def _pick_default_voice(entries: List[Dict[str, str]]) -> str:
    """Choose a sensible default among the installed OneCore voices.

    A French female neural voice wins; without one, the first entry is used.
    """
    french = [
        entry
        for entry in entries
        if str(entry.get("language", "")).lower().startswith("fr")
    ]
    female = [entry for entry in french if entry.get("gender") == "female"]
    pool = female or french or entries
    return pool[0]["id"] if pool else ""


async def _synthesize_bytes(voice_id: str, text: str) -> bytes:
    """Synthesize *text* with *voice_id* and return the raw WAV bytes."""
    import winsdk.system as ws
    from winsdk.windows.storage.streams import DataReader

    synth_cls = _import_winrt()
    synth = synth_cls()
    target = None
    for voice in synth_cls.all_voices:
        if str(voice.display_name) == voice_id:
            target = voice
            break
    if target is None:
        raise RuntimeError(f"Voice '{voice_id}' is not installed on this machine")
    synth.voice = target

    stream = await synth.synthesize_text_to_stream_async(text)
    size = int(stream.size)
    reader = DataReader(stream.get_input_stream_at(0))
    await reader.load_async(size)
    # ``read_bytes`` fills a caller-provided array; ``Array('B', n)`` is the
    # projection's unsigned-byte buffer (the winsdk ``UInt8`` alias is a
    # typing construct the native layer does not accept).
    buffer = ws.Array("B", size)
    reader.read_bytes(buffer)
    return bytes(buffer)


@TTSRegistry.register("windows")
class WindowsOneCoreTTSBackend(TTSBackend):
    """Windows OneCore neural voices — local, instant, no download."""

    backend_id = "windows"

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

        entries = _voice_entries()
        if not entries:
            raise RuntimeError("No Windows OneCore voice is available on this machine")
        if not voice_id:
            voice_id = _pick_default_voice(entries)
        elif not any(entry["id"] == voice_id for entry in entries):
            # A voice that is not installed must not break the chain: the
            # backend degrades to its best local voice instead.
            logger.warning(
                "Voice %r is not installed; falling back to %r",
                voice_id,
                _pick_default_voice(entries),
            )
            voice_id = _pick_default_voice(entries)

        audio = asyncio.run(_synthesize_bytes(voice_id, text))

        sample_rate = _SAMPLE_RATE
        duration = 0.0
        with contextlib.suppress(Exception):
            with contextlib.closing(wave.open(io.BytesIO(audio), "rb")) as wav:
                sample_rate = wav.getframerate()
                duration = wav.getnframes() / max(1, sample_rate)

        # WinRT has no speaking-rate control per voice; the rate is baked in.
        return TTSResult(
            audio=audio,
            format="wav",
            duration_seconds=round(duration, 2),
            voice_id=voice_id,
            sample_rate=sample_rate,
            metadata={"backend": "windows", "engine": "neural"},
        )

    def available_voices(self) -> List[str]:
        return [entry["id"] for entry in _voice_entries()]

    def voice_details(self) -> List[Dict[str, str]]:
        """Return the OneCore voices with their language and gender."""
        return _voice_entries()

    def health(self) -> bool:
        try:
            return bool(_voice_entries())
        except Exception:  # noqa: BLE001
            return False


def _default_voice() -> Optional[str]:
    entries = _voice_entries()
    return entries[0]["id"] if entries else None


__all__ = ["WindowsOneCoreTTSBackend"]
