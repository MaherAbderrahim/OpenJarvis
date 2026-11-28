"""Unified voice catalog across every TTS backend.

Each backend speaks its own vocabulary: Kokoro uses ``pf_dora``, the Windows
OneCore engine uses ``Microsoft Julie``, Edge uses ``fr-FR-DeniseNeural`` and
SAPI5 uses the full display name of an installed token. Those IDs are not
interchangeable, so the catalog gives every voice a canonical, globally
unique ID of the form ``<backend>:<voice-id>`` (``windows:Microsoft Julie``).

The prefix is what the rest of the system persists: ``speech.voice_id`` in
``config.toml`` therefore identifies both the voice *and* the engine that
produces it, and a single field is enough to restore an exact setup.

Entries carry the metadata a person needs to choose a voice: display name,
language, gender, whether the engine is neural or legacy, and whether the
audio is produced locally or by a cloud service.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Backends exposed in the catalog, in display order. ``sapi`` comes last: it
# is always installed but its voices are the robotic ones the catalog exists
# to move away from.
CATALOG_BACKENDS: Tuple[str, ...] = ("windows", "kokoro", "edge", "sapi")

# Human labels for the Console.
BACKEND_LABELS: Dict[str, str] = {
    "windows": "Windows OneCore",
    "kokoro": "Kokoro (local)",
    "edge": "Edge TTS (cloud)",
    "sapi": "Windows SAPI5 (legacy)",
}

# Which engine produced the voice. ``sapi`` is the only legacy one here.
BACKEND_ENGINES: Dict[str, str] = {
    "windows": "neural",
    "kokoro": "neural",
    "edge": "neural",
    "sapi": "legacy",
}

# Cloud backends ship the text to a remote service.
BACKEND_CLOUD: Dict[str, bool] = {
    "windows": False,
    "kokoro": False,
    "edge": True,
    "sapi": False,
}

# Locale -> display name. Anything unknown is shown as-is, so a newly
# installed Windows language pack still reads correctly.
_LANGUAGE_NAMES: Dict[str, str] = {
    "fr": "Français",
    "fr-fr": "Français (France)",
    "fr-ca": "Français (Canada)",
    "fr-be": "Français (Belgique)",
    "fr-ch": "Français (Suisse)",
    "en": "English",
    "en-us": "English (États-Unis)",
    "en-gb": "English (Royaume-Uni)",
    "es": "Español",
    "it": "Italiano",
    "de": "Deutsch",
    "pt": "Português",
    "pt-br": "Português (Brasil)",
    "zh": "中文",
    "ja": "日本語",
    "ru": "Русский",
    "ar": "العربية",
    "hi": "हिन्दी",
}

# Windows LCID (hex, as SAPI reports it) -> locale.
_LCID_LOCALES: Dict[str, str] = {
    "0409": "en-US",
    "0809": "en-GB",
    "040c": "fr-FR",
    "0c0c": "fr-CA",
    "080c": "fr-BE",
    "100c": "fr-CH",
    "040a": "es-ES",
    "0410": "it-IT",
    "0407": "de-DE",
    "0416": "pt-BR",
    "0804": "zh-CN",
    "0411": "ja-JP",
    "0419": "ru-RU",
}

# SAPI reports the gender with a localized word; both spellings appear.
_GENDER_ALIASES: Dict[str, str] = {
    "male": "male",
    "masculin": "male",
    "female": "female",
    "feminin": "female",
    "féminin": "female",
    "neutral": "neutral",
    "neutre": "neutral",
    "unknown": "neutral",
}


@dataclass(slots=True)
class VoiceEntry:
    """One selectable voice, from any backend."""

    id: str  # canonical "<backend>:<voice-id>"
    backend: str
    voice_id: str  # ID as the backend itself knows it
    name: str
    language: str = ""  # machine-readable, e.g. "fr-FR" or "French"
    language_name: str = ""  # display name, e.g. "Français (France)"
    gender: str = "neutral"  # "male" | "female" | "neutral"
    engine: str = "neural"  # "neural" | "legacy"
    local: bool = True
    cloud: bool = False
    default: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable view of the entry."""
        data = asdict(self)
        data.pop("extra", None)
        data["backend_label"] = BACKEND_LABELS.get(self.backend, self.backend)
        return data


def canonical_id(backend: str, voice_id: str) -> str:
    """Return the canonical ``backend:voice_id`` identifier."""
    return f"{backend}:{voice_id}"


def split_voice_id(value: str) -> Tuple[Optional[str], str]:
    """Split ``backend:voice_id`` into its parts.

    A bare voice ID returns ``(None, value)``: it is interpreted against the
    configured backend, exactly like before the catalog existed.
    """
    raw = (value or "").strip()
    if not raw:
        return None, ""
    backend, separator, rest = raw.partition(":")
    if separator and backend in BACKEND_LABELS:
        return backend, rest.strip()
    return None, raw


def language_display(raw: str) -> Tuple[str, str]:
    """Return ``(locale, display_name)`` for a raw language string."""
    text = (raw or "").strip()
    if not text:
        return "", "Unknown"
    key = text.replace("_", "-").lower()
    # SAPI reports the language as an LCID in hex, without the leading zero
    # ("40C" for French); the table is keyed on the four-digit form.
    if len(key) == 3 and all(c in "0123456789abcdef" for c in key):
        padded = "0" + key
        if padded in _LCID_LOCALES:
            key = _LCID_LOCALES[padded]
            return key, _LANGUAGE_NAMES.get(key.lower(), key)
    if key in _LCID_LOCALES:
        key = _LCID_LOCALES[key]
        return key, _LANGUAGE_NAMES.get(key.lower(), key)
    if key in _LANGUAGE_NAMES:
        return text, _LANGUAGE_NAMES[key]
    # "French" / "english" style names.
    for known, name in _LANGUAGE_NAMES.items():
        if len(known) == 2 and known == key[:2]:
            return text, name
    return text, text


def normalize_gender(raw: str) -> str:
    """Map a backend's gender string onto ``male``/``female``/``neutral``."""
    text = (raw or "").strip().lower()
    if not text:
        return "neutral"
    if text in _GENDER_ALIASES:
        return _GENDER_ALIASES[text]
    if "male" in text and "female" not in text:
        return "male"
    if "female" in text:
        return "female"
    return "neutral"


def _backend_instance(backend: str) -> Optional[Any]:
    """Instantiate a TTS backend by name, or return None when unavailable."""
    try:
        import openjarvis.speech  # noqa: F401 — triggers backend registration
        from openjarvis.core.registry import TTSRegistry

        if not TTSRegistry.contains(backend):
            return None
        return TTSRegistry.get(backend)()
    except Exception:  # noqa: BLE001 — a broken backend must not break the list
        logger.debug("TTS backend %s could not be instantiated", backend, exc_info=True)
        return None


def _raw_details(backend: str) -> List[Dict[str, Any]]:
    """Return the backend's voices as plain dictionaries."""
    instance = _backend_instance(backend)
    if instance is None:
        return []
    try:
        details = getattr(instance, "voice_details", None)
        if callable(details):
            return list(details() or [])
        return [
            {"id": voice_id, "name": voice_id, "language": "", "gender": "neutral"}
            for voice_id in (instance.available_voices() or [])
        ]
    except Exception:  # noqa: BLE001
        logger.debug("Could not list voices of %s", backend, exc_info=True)
        return []


def build_catalog(
    backends: Optional[Iterable[str]] = None,
    *,
    include_legacy: bool = True,
) -> List[VoiceEntry]:
    """Return every selectable voice, grouped by backend.

    Backends that are unavailable (no ``winsdk``, no network for Edge, no
    Kokoro install) are simply absent from the result — the catalog never
    fails because one engine is missing.
    """
    wanted = [b for b in (backends or CATALOG_BACKENDS) if b in BACKEND_LABELS]
    if not include_legacy:
        wanted = [b for b in wanted if BACKEND_ENGINES.get(b) != "legacy"]

    entries: List[VoiceEntry] = []
    for backend in wanted:
        for raw in _raw_details(backend):
            voice_id = str(raw.get("id") or "").strip()
            if not voice_id:
                continue
            locale, display = language_display(str(raw.get("language") or ""))
            entries.append(
                VoiceEntry(
                    id=canonical_id(backend, voice_id),
                    backend=backend,
                    voice_id=voice_id,
                    name=str(raw.get("name") or voice_id),
                    language=locale,
                    language_name=display,
                    gender=normalize_gender(str(raw.get("gender") or "")),
                    engine=BACKEND_ENGINES.get(backend, "neural"),
                    local=not BACKEND_CLOUD.get(backend, False),
                    cloud=BACKEND_CLOUD.get(backend, False),
                    extra={
                        k: v
                        for k, v in raw.items()
                        if k not in {"id", "name", "language", "gender"}
                    },
                )
            )
    return entries


def is_french(entry: VoiceEntry) -> bool:
    """Whether the entry's language is French."""
    return entry.language.lower().startswith("fr") or "french" in entry.language.lower()


# Explicit preference order for the recommended voice. The Windows OneCore
# "Julie" and "Paul" are the two most natural French voices on a stock
# Windows 11 install, and they need no download.
_PREFERRED_VOICE_NAMES = (
    "Microsoft Julie",
    "Microsoft Paul",
    "pf_dora",
    "fr-FR-DeniseNeural",
)


def recommend_voice(entries: List[VoiceEntry]) -> str:
    """Pick the best default voice from *entries*.

    Preference order: a French neural voice, local before cloud, female
    before male (the assistant's default voice should not startle), and the
    local Windows voices first because they need no download and no latency.
    """
    neural = [e for e in entries if e.engine == "neural"]
    pool = neural or entries
    if not pool:
        return ""
    french = [e for e in pool if is_french(e)] or pool
    local = [e for e in french if e.local] or french
    female = [e for e in local if e.gender == "female"] or local

    def rank(entry: VoiceEntry) -> tuple:
        try:
            preferred = _PREFERRED_VOICE_NAMES.index(entry.voice_id)
        except ValueError:
            preferred = len(_PREFERRED_VOICE_NAMES)
        return (preferred, entry.backend != "windows", entry.id)

    return sorted(female, key=rank)[0].id


def group_by_backend(entries: List[VoiceEntry]) -> Dict[str, List[VoiceEntry]]:
    """Group catalog entries by backend, preserving the catalog order."""
    grouped: Dict[str, List[VoiceEntry]] = {}
    for entry in entries:
        grouped.setdefault(entry.backend, []).append(entry)
    return grouped


__all__ = [
    "BACKEND_LABELS",
    "CATALOG_BACKENDS",
    "VoiceEntry",
    "build_catalog",
    "canonical_id",
    "group_by_backend",
    "is_french",
    "language_display",
    "normalize_gender",
    "recommend_voice",
    "split_voice_id",
]
