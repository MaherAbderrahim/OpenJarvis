"""Tests for the « OK Jarvis » wake word daemon."""

from __future__ import annotations

import struct

import pytest

from openjarvis.speech.wake_word import (
    UtteranceSegmenter,
    WakeConfig,
    WakeState,
    WakeWordDaemon,
    frames_to_wav,
    is_stop_phrase,
    is_wake_phrase,
    joined_speech,
    normalize_frames,
    normalize_speech,
    pcm_amplitude,
    strip_fillers,
)


def _pcm(amplitude: int, count: int = 512) -> bytes:
    """Return *count* 16-bit samples at the given amplitude."""
    return struct.pack(f"{count}h", *([amplitude] * count))


# --- wake phrase matching --------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "OK Jarvis",
        "ok jarvis",
        "Jarvis",
        "hey jarvis",
        "Salut Jarvis",
        "Ok Jarvis, envoie un mail à moi-même",
    ],
)
def test_wake_phrase_detected(text):
    assert is_wake_phrase(text)


@pytest.mark.parametrize(
    "text",
    [
        "bonjour",
        "je voudrais envoyer un mail à jarvis demain matin",
        "c'est quoi la météo",
        "",
    ],
)
def test_wake_phrase_not_detected(text):
    assert not is_wake_phrase(text)


@pytest.mark.parametrize(
    "text",
    [
        "OK Jarvis",
        "jarvis",
        "hey jarvis",
        "merci jarvis",
        "stop jarvis",
        "C'est tout Jarvis",
    ],
)
def test_stop_phrase_detected(text):
    assert is_stop_phrase(text)


@pytest.mark.parametrize(
    "text",
    [
        "envoie un mail à moi-même",
        "jarvis envoie un mail",
        "merci beaucoup pour ton aide jarvis",
    ],
)
def test_stop_phrase_not_detected(text):
    assert not is_stop_phrase(text)


def test_normalize_removes_accents_and_punctuation():
    assert normalize_speech("C'est l'astronaute, n'est-ce pas ?") == [
        "c",
        "est",
        "l",
        "astronaute",
        "n",
        "est",
        "ce",
        "pas",
    ]


def test_normalize_keeps_french_elisions_together():
    """An apostrophe must not split the wake word in two."""
    assert joined_speech("j'arvie") == ["jarvie"]
    assert joined_speech("C'est l'astronaute") == ["cest", "lastronaute"]
    assert is_wake_phrase("Ok, j'arvie")
    assert is_wake_phrase("OK Jervis")
    assert is_wake_phrase("ok charvis")


def test_strip_fillers():
    assert strip_fillers(["ok", "bonjour", "jarvis", "merci"]) == ["jarvis"]


# --- segmentation ----------------------------------------------------------


def test_segmenter_emits_one_utterance():
    segmenter = UtteranceSegmenter(silence_seconds=0.2, min_speech_seconds=0.05)
    loud = _pcm(8000)
    quiet = _pcm(10)

    result = None
    for _ in range(20):
        result = segmenter.feed(loud) or result
    for _ in range(30):
        out = segmenter.feed(quiet)
        if out:
            result = out
            break

    assert result is not None
    assert result[:4] == b"RIFF"


def test_segmenter_ignores_pure_silence():
    segmenter = UtteranceSegmenter(silence_seconds=0.1, min_speech_seconds=0.05)
    quiet = _pcm(5)
    for _ in range(50):
        assert segmenter.feed(quiet) is None


def test_frames_to_wav_header():
    data = frames_to_wav([_pcm(1000)])
    assert data[:4] == b"RIFF"
    assert data[8:12] == b"WAVE"


# --- signal normalisation ---------------------------------------------------


def test_normalize_frames_boosts_a_quiet_recording():
    """A laptop microphone is far too quiet for the speech-to-text model."""
    quiet = [_pcm(50)]
    scaled, gain = normalize_frames(quiet)

    assert gain > 1.0
    rms, _ = pcm_amplitude(scaled)
    assert rms > 1000


def test_normalize_frames_never_clips():
    loud = [_pcm(30000)]
    scaled, gain = normalize_frames(loud)

    assert gain == 1.0
    _, peak = pcm_amplitude(scaled)
    assert peak <= 32767


def test_normalize_frames_leaves_a_healthy_recording_alone():
    healthy = [_pcm(8000)]
    scaled, gain = normalize_frames(healthy)

    assert gain == 1.0
    assert scaled == healthy


def test_segmenter_normalizes_the_clip_it_returns():
    """The daemon hands the model a clip at the level the model expects."""
    segmenter = UtteranceSegmenter(silence_seconds=0.2, min_speech_seconds=0.05)
    loud = _pcm(120)
    quiet = _pcm(5)

    result = None
    for _ in range(20):
        result = segmenter.feed(loud) or result
    for _ in range(30):
        out = segmenter.feed(quiet)
        if out:
            result = out
            break

    assert result is not None
    assert segmenter.last_gain > 1.0
    assert segmenter.last_rms < 1000


# --- daemon state machine --------------------------------------------------


class _FakeDaemon(WakeWordDaemon):
    """Daemon with the microphone and the models replaced by stubs."""

    def __init__(self, **kwargs):
        super().__init__(WakeConfig(speak=False, execute=False, **kwargs))
        self.events = []

    def _prepare_backends(self) -> None:  # pragma: no cover - stub
        self._stt = object()

    def _emit(self, event):
        self.events.append(event)


def test_daemon_wake_then_command_then_stop():
    daemon = _FakeDaemon()
    daemon._handle_text("bonjour la maison")
    assert daemon.state is WakeState.IDLE

    daemon._handle_text("OK Jarvis")
    assert daemon.state is WakeState.LISTENING

    daemon._handle_text("envoie un mail à moi-même")
    assert daemon.state is WakeState.LISTENING

    daemon._handle_text("OK Jarvis")
    assert daemon.state is WakeState.IDLE

    kinds = [event.kind for event in daemon.events]
    assert kinds == ["wake", "command", "answer"]
    assert daemon.events[1].text == "envoie un mail à moi-même"


def test_daemon_command_sent_to_agent():
    calls = []

    class _Runner(_FakeDaemon):
        def _execute(self, command):
            calls.append(command)
            self._state = WakeState.IDLE

    daemon = _Runner()
    daemon._handle_text("OK Jarvis")
    daemon._handle_text("quelle heure est-il")
    daemon._handle_text("ok jarvis")

    assert calls == ["quelle heure est-il"]


def test_daemon_timeout_drops_pending_command():
    daemon = _FakeDaemon(listen_timeout_seconds=0.01)
    daemon._handle_text("OK Jarvis")
    daemon._handle_text("une commande jamais terminée")
    daemon._last_voice_activity -= 10
    daemon._check_timeout()

    assert daemon.state is WakeState.IDLE
    assert daemon.events[-1].kind == "timeout"


def test_parse_answer_from_cli_json():
    assert WakeWordDaemon._parse_answer('{"content": "Bonjour"}') == "Bonjour"
    assert WakeWordDaemon._parse_answer('noise\n{"answer": "Salut"}') == "Salut"
    assert WakeWordDaemon._parse_answer("") == ""
