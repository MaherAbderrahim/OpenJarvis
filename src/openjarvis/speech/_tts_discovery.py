"""Auto-discover available text-to-speech backends.

Mirrors ``speech/_discovery.py``, which does the same for speech-to-text. The
selection rules used to live in ``cli/_voice_chat.py``; they moved here so the
API server can reuse them instead of importing from the CLI package.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

from openjarvis.speech.elevenlabs_tts import _DEFAULT_VOICE_ID as _ELEVENLABS_VOICE_ID

if TYPE_CHECKING:
    from openjarvis.core.config import JarvisConfig

logger = logging.getLogger(__name__)

# Priority order: local first, then cloud. ``windows`` leads because the
# OneCore voices of Windows 11 are neural, instant and need no download;
# ``kokoro`` follows with the same kind of quality. ``sapi`` sits last
# because it is always present but mechanical — it is the safety net, not
# the preferred voice. ``edge`` is a cloud engine (the text leaves the
# machine) but offers by far the widest catalog of natural voices.
TTS_BACKEND_ORDER = (
    "windows",
    "kokoro",
    "edge",
    "sapi",
    "openai_tts",
    "cartesia",
    "elevenlabs",
)

# Voice IDs are backend-specific and NOT portable. ``speech.voice_id`` applies
# only to ``speech.tts_backend``; if synthesis falls back to another backend we
# use that backend's own default rather than passing an unrecognized ID through.
BACKEND_DEFAULT_VOICE = {
    "windows": "Microsoft Julie",  # French neural female
    "kokoro": "pf_dora",  # French neural female
    "edge": "fr-FR-DeniseNeural",  # French neural female
    "sapi": "",  # voice names are machine-specific; let SAPI pick its default
    "openai_tts": "onyx",  # deepest OpenAI preset
    "cartesia": "",  # no safe static default; let Cartesia choose
    "elevenlabs": _ELEVENLABS_VOICE_ID,
}


def default_voice_for(backend_id: str) -> str:
    """Return the fallback voice ID for *backend_id*, or an empty string."""
    return BACKEND_DEFAULT_VOICE.get(backend_id, "")


def get_tts_backend(
    preferred: str = "",
    *,
    attempted: Optional[set[str]] = None,
) -> Optional[Any]:
    """Return the first healthy TTS backend, preferring *preferred*.

    ``attempted`` lets a caller carry state across calls so a backend that
    already failed is not retried; it is mutated in place.
    """
    # Import triggers built-in backend registration only when voice output is
    # actually requested.
    import openjarvis.speech  # noqa: F401
    from openjarvis.core.registry import TTSRegistry

    seen = attempted if attempted is not None else set()

    for key in dict.fromkeys((preferred, *TTS_BACKEND_ORDER)):
        if not key or key in seen:
            continue
        seen.add(key)
        if not TTSRegistry.contains(key):
            continue
        try:
            candidate = TTSRegistry.get(key)()
            if candidate.health():
                return candidate
        except Exception:
            logger.debug("TTS backend %s unavailable", key, exc_info=True)
            continue
    return None


def get_tts_backend_exact(backend_id: str) -> Optional[Any]:
    """Return the named TTS backend, or None when it is unavailable.

    Unlike :func:`get_tts_backend` this never falls back to another engine:
    a request that names a voice of a specific backend must either be served
    by that backend or fail, never silently answered by another one.
    """
    if not backend_id:
        return None

    import openjarvis.speech  # noqa: F401
    from openjarvis.core.registry import TTSRegistry

    if not TTSRegistry.contains(backend_id):
        return None
    try:
        candidate = TTSRegistry.get(backend_id)()
        if candidate.health():
            return candidate
    except Exception:
        logger.debug("TTS backend %s unavailable", backend_id, exc_info=True)
    return None


def voice_preferences(config: "JarvisConfig") -> tuple[str, str, float]:
    """Resolve ``(tts_backend, voice_id, speed)`` from *config*.

    A ``voice_id`` written as ``backend:voice`` (``windows:Microsoft Julie``)
    also selects the backend: the prefix is authoritative, so one field is
    enough to restore an exact voice/engine pair. A bare voice ID keeps the
    legacy meaning — it belongs to ``speech.tts_backend``.
    """
    from openjarvis.speech.voice_catalog import split_voice_id

    speech = getattr(config, "speech", None)
    backend = getattr(speech, "tts_backend", "kokoro") or "kokoro"
    voice_id = getattr(speech, "voice_id", "") or ""
    speed = float(getattr(speech, "voice_speed", 1.0))

    prefix, bare = split_voice_id(voice_id)
    if prefix:
        backend = prefix
        voice_id = bare
    return backend, voice_id, speed


__all__ = [
    "BACKEND_DEFAULT_VOICE",
    "TTS_BACKEND_ORDER",
    "default_voice_for",
    "get_tts_backend",
    "get_tts_backend_exact",
    "voice_preferences",
]
