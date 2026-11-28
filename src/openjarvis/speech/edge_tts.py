"""Microsoft Edge text-to-speech backend — the widest catalog of natural voices.

Edge TTS is the speech service behind the browser's "Read aloud" feature.
It needs no API key and no account, but it is a *cloud* backend: the text
is sent to Microsoft. That trade-off is deliberate and explicit here — it
buys ~300 genuinely human voices (13 of them French) that no local engine
ships with.

Voice IDs are the Edge short names (``fr-FR-DeniseNeural``).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

logger = logging.getLogger(__name__)

# The edge-tts service writes MP3; the server always asks for WAV, so the
# payload is converted on the fly.
_MP3_SUFFIX = ".mp3"

# The voice list is a network round-trip; it is stable for the session, so
# it is cached at module level rather than per backend instance.
_VOICE_CACHE: Optional[List[Dict[str, Any]]] = None


def _import_edge_tts() -> Any:
    """Import ``edge_tts``, raising ImportError when it is not installed."""
    import edge_tts

    return edge_tts


async def _list_voices_async() -> List[Dict[str, Any]]:
    edge_tts = _import_edge_tts()
    return await edge_tts.list_voices()


async def _synthesize_async(
    text: str, voice: str, rate: str, volume: str, pitch: str
) -> bytes:
    edge_tts = _import_edge_tts()
    communicate = edge_tts.Communicate(
        text, voice, rate=rate, volume=volume, pitch=pitch
    )
    chunks: List[bytes] = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.append(chunk["data"])
    return b"".join(chunks)


def _rate_string(speed: float) -> str:
    """Convert a speed multiplier into the edge-tts ``+12%`` notation."""
    percent = int(round((float(speed) - 1.0) * 100))
    percent = max(-50, min(percent, 100))
    return f"{percent:+d}%"


def _to_wav(mp3_bytes: bytes) -> bytes:
    """Convert MP3 audio to a 24 kHz mono WAV payload."""
    import io

    import soundfile as sf

    with sf.SoundFile(io.BytesIO(mp3_bytes)) as handle:
        data = handle.read(dtype="float32")
        rate = handle.samplerate
    if data.ndim > 1:
        data = data.mean(axis=1)
    buf = io.BytesIO()
    sf.write(buf, data, rate, format="WAV", subtype="PCM_16")
    buf.seek(0)
    return buf.read()


@TTSRegistry.register("edge")
class EdgeTTSBackend(TTSBackend):
    """Edge TTS — Microsoft's cloud neural voices (no key required)."""

    backend_id = "edge"

    def __init__(self) -> None:
        self._voices: Optional[List[Dict[str, Any]]] = None

    def _load_voices(self) -> List[Dict[str, Any]]:
        global _VOICE_CACHE
        if _VOICE_CACHE is None:
            _VOICE_CACHE = asyncio.run(_list_voices_async())
        return _VOICE_CACHE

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

        voices = self._load_voices()
        if not voice_id:
            voice_id = "fr-FR-DeniseNeural"
        known = {str(v.get("ShortName", "")) for v in voices}
        if voice_id not in known:
            raise RuntimeError(f"Voice '{voice_id}' is not available on Edge TTS")

        mp3 = asyncio.run(
            _synthesize_async(text, voice_id, _rate_string(speed), "+0%", "+0Hz")
        )
        if not mp3:
            raise RuntimeError("Edge TTS returned no audio")

        audio = _to_wav(mp3)
        return TTSResult(
            audio=audio,
            format="wav",
            duration_seconds=round(len(mp3) / 24000, 2),
            voice_id=voice_id,
            sample_rate=24000,
            metadata={"backend": "edge", "engine": "neural", "cloud": True},
        )

    def available_voices(self) -> List[str]:
        try:
            return [
                str(v.get("ShortName", ""))
                for v in self._load_voices()
                if v.get("ShortName")
            ]
        except Exception:  # noqa: BLE001 — the catalog needs the network
            return []

    def voice_details(self) -> List[Dict[str, str]]:
        """Return the Edge voices with their language and gender."""
        try:
            voices = self._load_voices()
        except Exception:  # noqa: BLE001
            return []
        details: List[Dict[str, str]] = []
        for voice in voices:
            short = str(voice.get("ShortName", ""))
            if not short:
                continue
            details.append(
                {
                    "id": short,
                    "name": str(voice.get("FriendlyName", short)),
                    "language": str(voice.get("Locale", "")),
                    "gender": str(voice.get("Gender", "")).lower() or "neutral",
                }
            )
        return details

    def health(self) -> bool:
        try:
            return bool(self._load_voices())
        except Exception:  # noqa: BLE001
            return False


__all__ = ["EdgeTTSBackend"]
