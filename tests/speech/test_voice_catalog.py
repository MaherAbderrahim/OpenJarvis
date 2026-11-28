"""Tests for the unified voice catalog."""

from __future__ import annotations

from openjarvis.speech.voice_catalog import (
    VoiceEntry,
    build_catalog,
    canonical_id,
    group_by_backend,
    is_french,
    language_display,
    normalize_gender,
    recommend_voice,
    split_voice_id,
)


def _entry(backend: str = "windows", **kwargs) -> VoiceEntry:
    defaults = {
        "backend": backend,
        "voice_id": "x",
        "name": "x",
        "language": "fr-FR",
        "language_name": "Français (France)",
        "gender": "female",
        "engine": "neural",
        "local": True,
        "cloud": False,
    }
    defaults.update(kwargs)
    defaults.setdefault("name", defaults["voice_id"])
    defaults["id"] = canonical_id(defaults["backend"], defaults["voice_id"])
    return VoiceEntry(**defaults)


def test_split_voice_id_with_prefix():
    assert split_voice_id("windows:Microsoft Julie") == ("windows", "Microsoft Julie")
    assert split_voice_id("kokoro:pf_dora") == ("kokoro", "pf_dora")
    assert split_voice_id("edge:fr-FR-DeniseNeural") == ("edge", "fr-FR-DeniseNeural")


def test_split_voice_id_without_prefix():
    assert split_voice_id("Microsoft Julie") == (None, "Microsoft Julie")
    assert split_voice_id("") == (None, "")


def test_split_voice_id_ignores_unknown_prefix():
    # A Windows voice name may contain a colon in theory; only known
    # backends are treated as a prefix.
    assert split_voice_id("unknown:thing") == (None, "unknown:thing")


def test_canonical_id_round_trip():
    assert canonical_id("edge", "fr-FR-HenriNeural") == "edge:fr-FR-HenriNeural"


def test_language_display():
    assert language_display("fr-FR") == ("fr-FR", "Français (France)")
    assert language_display("fr-CA")[1] == "Français (Canada)"
    assert language_display("") == ("", "Unknown")
    assert language_display("040c")[0] == "fr-FR"
    # SAPI reports the LCID in hex without the leading zero.
    assert language_display("40C")[0] == "fr-FR"
    assert language_display("409")[0] == "en-US"


def test_normalize_gender_handles_localized_words():
    assert normalize_gender("Female") == "female"
    assert normalize_gender("Masculin") == "male"
    assert normalize_gender("Féminin") == "female"
    assert normalize_gender("") == "neutral"


def test_is_french():
    assert is_french(_entry(language="fr-FR"))
    assert is_french(_entry(language="French"))
    assert not is_french(_entry(language="en-US"))


def test_recommend_voice_prefers_local_french_neural_female():
    entries = [
        _entry(backend="edge", voice_id="fr-FR-DeniseNeural", cloud=True),
        _entry(backend="kokoro", voice_id="pf_dora"),
        _entry(backend="windows", voice_id="Microsoft Julie"),
        _entry(
            backend="sapi",
            voice_id="Microsoft Hortense Desktop - French",
            engine="legacy",
        ),
    ]
    assert recommend_voice(entries) == "windows:Microsoft Julie"


def test_recommend_voice_falls_back_to_any_neural_voice():
    entries = [_entry(backend="kokoro", voice_id="pm_alex", gender="male")]
    assert recommend_voice(entries) == "kokoro:pm_alex"


def test_recommend_voice_on_empty_catalog():
    assert recommend_voice([]) == ""


def test_group_by_backend():
    entries = [
        _entry(backend="windows", voice_id="a"),
        _entry(backend="kokoro", voice_id="b"),
        _entry(backend="windows", voice_id="c"),
    ]
    grouped = group_by_backend(entries)
    assert list(grouped) == ["windows", "kokoro"]
    assert len(grouped["windows"]) == 2


def test_build_catalog_never_fails_on_a_missing_backend(monkeypatch):
    import openjarvis.speech.voice_catalog as catalog

    monkeypatch.setattr(catalog, "_raw_details", lambda backend: [])
    assert build_catalog() == []


def test_build_catalog_normalizes_entries(monkeypatch):
    import openjarvis.speech.voice_catalog as catalog

    monkeypatch.setattr(
        catalog,
        "_raw_details",
        lambda backend: [
            {
                "id": "Microsoft Julie",
                "name": "Microsoft Julie",
                "language": "fr-FR",
                "gender": "Female",
            }
        ],
    )
    entries = build_catalog(backends=["windows"])
    assert len(entries) == 1
    entry = entries[0]
    assert entry.id == "windows:Microsoft Julie"
    assert entry.language_name == "Français (France)"
    assert entry.gender == "female"
    assert entry.engine == "neural"
    assert entry.local is True
    assert entry.to_dict()["backend_label"] == "Windows OneCore"


def test_build_catalog_can_hide_legacy_voices(monkeypatch):
    import openjarvis.speech.voice_catalog as catalog

    def fake(backend: str):
        return [{"id": "v", "name": "v", "language": "fr-FR", "gender": "male"}]

    monkeypatch.setattr(catalog, "_raw_details", fake)
    entries = build_catalog(backends=["sapi"], include_legacy=False)
    assert entries == []
