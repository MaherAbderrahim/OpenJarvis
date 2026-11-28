"""Tests for the « OK Jarvis » wake word daemon."""

from __future__ import annotations

import struct
import threading
import time

import pytest

from openjarvis.speech.wake_word import (
    SpeechPlayer,
    UtteranceSegmenter,
    WakeConfig,
    WakeState,
    WakeWordDaemon,
    fill_output,
    frames_to_wav,
    is_stop_phrase,
    is_wake_phrase,
    joined_speech,
    normalize_frames,
    normalize_speech,
    pcm_amplitude,
    split_trailing_wake,
    strip_fillers,
    strip_leading_wake,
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


# --- several wake words -----------------------------------------------------


def test_several_wake_words_are_accepted():
    """« OK Jarvis » and « OK mongol » both wake the daemon."""
    words = ["jarvis", "mongol"]
    assert is_wake_phrase("OK Jarvis", words)
    assert is_wake_phrase("ok mongol", words)
    assert is_wake_phrase("mongol", words)
    assert not is_wake_phrase("bonjour", words)


def test_the_stop_phrase_accepts_every_wake_word():
    words = ["jarvis", "mongol"]
    assert is_stop_phrase("OK Jarvis", words)
    assert is_stop_phrase("ok mongol", words)
    assert not is_stop_phrase("mongo et jarvis", words)


def test_the_daemon_config_lists_every_wake_word():
    config = WakeConfig(wake_token="jarvis", wake_words=["mongol"])
    assert config.tokens == ["jarvis", "mongol"]


def test_the_daemon_wakes_on_the_second_phrase():
    daemon = _FakeDaemon(wake_token="jarvis", wake_words=["mongol"])
    daemon._handle_text("OK mongol")
    assert daemon.state is WakeState.LISTENING
    assert daemon.events[0].kind == "wake"


# --- the wake word that closes the command ---------------------------------


def test_a_trailing_wake_word_is_split_from_the_command():
    """People rarely pause before the wake word that ends their command."""
    command, closing = split_trailing_wake(
        "Est-ce que tu peux me dire de qui est mon dernier mail ? Ok mongol",
        ["jarvis", "mongol"],
    )
    assert closing.lower() == "ok mongol"
    assert command.endswith("dernier mail ?")


def test_an_utterance_without_a_wake_word_is_kept_whole():
    command, closing = split_trailing_wake(
        "envoie un mail à moi-même", ["jarvis", "mongol"]
    )
    assert closing == ""
    assert command == "envoie un mail à moi-même"


def test_the_daemon_closes_the_command_on_a_trailing_wake_word():
    calls = []

    class _Runner(_FakeDaemon):
        def _execute(self, command):
            calls.append(command)
            self._state = WakeState.IDLE

    daemon = _Runner(wake_token="jarvis", wake_words=["mongol"])
    daemon._handle_text("OK mongol")
    daemon._handle_text("quel temps fait-il ? OK mongol")

    assert calls == ["quel temps fait-il ?"]
    assert daemon.state is WakeState.IDLE


def test_a_wake_word_that_is_a_name_does_not_close_the_command():
    """« un mail à Jarvis » talks about Jarvis, it does not end anything."""
    command, closing = split_trailing_wake("envoie un mail à Jarvis", ["jarvis"])
    assert closing == ""
    assert command == "envoie un mail à Jarvis"


def test_the_leading_wake_phrase_is_removed_from_the_command():
    assert (
        strip_leading_wake("OK mongol, envoie un mail", ["jarvis", "mongol"])
        == "envoie un mail"
    )
    assert (
        strip_leading_wake("envoie un mail", ["jarvis", "mongol"]) == "envoie un mail"
    )


def test_the_daemon_does_not_keep_the_wake_phrase_in_the_command():
    calls = []

    class _Runner(_FakeDaemon):
        def _execute(self, command):
            calls.append(command)
            self._state = WakeState.IDLE

    daemon = _Runner(wake_token="jarvis", wake_words=["mongol"])
    daemon._handle_text("OK mongol")
    daemon._handle_text("OK mongol, envoie un mail à moi-même")

    assert daemon._command == ["envoie un mail à moi-même"]

    daemon._handle_text("OK mongol")
    assert calls == ["envoie un mail à moi-même"]


def test_a_command_closed_by_the_wake_word_runs_right_away():
    """The daemon is idle and hears the command and the wake word at once.

    This is what the microphone actually returns when the user speaks
    without a pause: « … mon dernier mail ? OK mongol ».
    """
    calls = []

    class _Runner(_FakeDaemon):
        def _execute(self, command):
            calls.append(command)
            self._state = WakeState.IDLE

    daemon = _Runner(wake_token="jarvis", wake_words=["mongol"])
    daemon._handle_text(
        "Est-ce que tu peux me dire de qui est mon dernier mail ? Ok mongol"
    )

    assert calls == ["Est-ce que tu peux me dire de qui est mon dernier mail ?"]
    assert daemon.state is WakeState.IDLE


def test_the_wake_word_alone_still_only_wakes_the_daemon():
    calls = []

    class _Runner(_FakeDaemon):
        def _execute(self, command):
            calls.append(command)
            self._state = WakeState.IDLE

    daemon = _Runner(wake_token="jarvis", wake_words=["mongol"])
    daemon._handle_text("OK mongol")

    assert calls == []
    assert daemon.state is WakeState.LISTENING


# --- a wake word the model cuts in two --------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Ok mon gole",
        "Ok mongolo",
        "OK mongol",
        "Ok mongol.",
    ],
)
def test_a_wake_word_split_in_two_is_still_a_wake_word(text):
    """The model sometimes cuts a name: « mongol » comes back as « mon gole »."""
    words = ["jarvis", "mongol"]
    assert is_wake_phrase(text, words)
    assert is_stop_phrase(text, words)


def test_a_split_wake_word_still_closes_the_command():
    command, closing = split_trailing_wake(
        "quel temps fait-il ? Ok mon gole.", ["jarvis", "mongol"]
    )
    assert command == "quel temps fait-il ?"
    assert closing.lower().startswith("ok mon gole")


def test_a_word_that_merely_ends_with_the_wake_word_is_not_one():
    """« un mail à Jarvis » talks about Jarvis, it does not end anything."""
    words = ["jarvis", "mongol"]
    assert not is_wake_phrase("envoie un mail à jarvis", words)
    command, closing = split_trailing_wake("envoie un mail à jarvis", words)
    assert closing == ""
    assert command == "envoie un mail à jarvis"


# --- the playback buffer ----------------------------------------------------


def test_the_playback_buffer_fills_a_mono_callback():
    """The sound card hands over a (channels, frames) buffer.

    Writing the samples as if the buffer were flat raised a
    ``could not broadcast input array`` error, and the answer was never
    played.
    """
    import numpy as np

    data = np.arange(1000, dtype="float32") / 1000
    position = {"offset": 0}
    outdata = np.zeros((1, 624), dtype="float32")

    assert fill_output(outdata, data, position, 624) is True
    assert outdata.shape == (1, 624)
    assert outdata[0, 0] == pytest.approx(0.0)
    assert outdata[0, 100] == pytest.approx(0.1)

    # The last chunk is shorter than the buffer: the rest must be silence.
    outdata = np.zeros((1, 624), dtype="float32")
    assert fill_output(outdata, data, position, 624) is False
    assert outdata[0, 0] == pytest.approx(624 / 1000)
    assert outdata[0, 375] == pytest.approx(0.999)
    assert outdata[0, 400] == 0.0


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
        kwargs.setdefault("speak", False)
        kwargs.setdefault("execute", False)
        super().__init__(WakeConfig(**kwargs))
        self.events = []
        self.spoken = []

    def _prepare_backends(self) -> None:  # pragma: no cover - stub
        self._stt = object()

    def _emit(self, event):
        self.events.append(event)

    def _speak(self, text):  # pragma: no cover - stub
        self.spoken.append(text)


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


# --- interrupting the assistant ---------------------------------------------


class _RecordingPlayer(SpeechPlayer):
    """A player that only records what happens to it."""

    def __init__(self) -> None:
        super().__init__()
        self.cancels = 0

    def cancel(self) -> None:
        self.cancels += 1
        super().cancel()

    def set_spoken(self, text: str) -> None:
        self._spoken = text


def _talking_daemon() -> tuple[_FakeDaemon, _RecordingPlayer]:
    daemon = _FakeDaemon()
    player = _RecordingPlayer()
    daemon._player = player
    return daemon, player


def test_wake_word_interrupts_the_answer():
    """Saying « OK Jarvis » while Jarvis talks cuts it short."""
    daemon, player = _talking_daemon()
    player.set_spoken("Voici le détail de votre demande")

    daemon._handle_text("OK Jarvis")

    assert player.cancels == 1
    assert daemon.state is WakeState.LISTENING


def test_the_daemon_ignores_its_own_voice():
    """The microphone hears the speakers: that echo must not wake it."""
    daemon, player = _talking_daemon()
    player.set_spoken("Ok jarvis, je m'en occupe")

    daemon._handle_text("ok jarvis")

    assert daemon.state is WakeState.IDLE
    assert daemon.events == []


def test_wake_word_cancels_the_answer_of_a_running_agent():
    """A wake word during the thinking time drops the pending answer."""
    daemon = _FakeDaemon()
    daemon._state = WakeState.THINKING
    daemon._agent_generation = 3

    daemon._handle_text("OK Jarvis")

    assert daemon._agent_generation == 4
    assert daemon.state is WakeState.LISTENING


def test_the_agent_does_not_block_the_daemon():
    """The daemon keeps listening while the agent works."""
    release = threading.Event()

    class _SlowDaemon(_FakeDaemon):
        def _run_agent(self, command):
            release.wait(10)
            return "La réponse"

    daemon = _SlowDaemon(execute=True)
    daemon._handle_text("OK Jarvis")
    daemon._handle_text("quelle heure est-il")
    daemon._handle_text("ok jarvis")
    assert daemon.state is WakeState.THINKING

    # The daemon still reacts while the agent is working.
    daemon._handle_text("OK Jarvis")
    assert daemon.state is WakeState.LISTENING

    release.set()
    time.sleep(0.2)
    assert "La réponse" not in daemon.spoken


# --- the voice follows the configuration ------------------------------------


def test_the_daemon_follows_the_voice_configuration(monkeypatch):
    """A voice chosen in the Console applies to the next answer."""
    import openjarvis.core.config as config_module
    import openjarvis.speech._tts_discovery as discovery

    class _Backend:
        backend_id = "windows"

    state = {"voice": "Microsoft Julie"}
    monkeypatch.setattr(config_module, "load_config", lambda: object())
    monkeypatch.setattr(
        discovery,
        "voice_preferences",
        lambda config: ("windows", state["voice"], 1.0),
    )
    monkeypatch.setattr(discovery, "get_tts_backend", lambda name: _Backend())

    daemon = _FakeDaemon()
    _, kwargs = daemon._resolve_tts()
    assert kwargs["voice_id"] == "Microsoft Julie"

    state["voice"] = "Microsoft Aria"
    _, kwargs = daemon._resolve_tts()
    assert kwargs["voice_id"] == "Microsoft Aria"
