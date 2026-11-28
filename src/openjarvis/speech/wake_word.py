"""Always-on « OK Jarvis » wake word and dictation loop.

The daemon keeps the microphone open, segments speech by energy, and
transcribes each utterance locally (faster-whisper). Two things can happen:

* **idle** — an utterance that contains the wake word (« OK Jarvis »,
  « Hey Jarvis », « Jarvis ») switches the daemon to *listening*.
* **listening** — every utterance is appended to the pending command until a
  second wake word closes it. The command is then handed to the agent and the
  answer is spoken aloud. If nobody says anything for five minutes the
  pending command is dropped and the daemon goes back to sleep.

Everything runs locally: the wake word is detected by the same Whisper model
that transcribes the command, and the answer is spoken by the configured
TTS backend.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

_SAMPLE_RATE = 16000
_CHANNELS = 1
_BLOCK = 1024

# Words that carry no intent and are stripped before matching the wake word.
_FILLERS = frozenset(
    {
        "euh",
        "hum",
        "hein",
        "ah",
        "oh",
        "ok",
        "okay",
        "hey",
        "yo",
        "salut",
        "bonjour",
        "bonsoir",
        "oui",
        "ouais",
        "ouai",
        "yes",
        "yeah",
        "yep",
        "yup",
        "stop",
        "arrete",
        "merci",
        "voila",
        "c",
        "est",
        "ca",
        "tout",
        "termine",
        "fini",
    }
)

# Words that may precede the wake token and still count as a wake phrase.
_WAKE_PREFIXES = frozenset(
    {"ok", "okay", "hey", "yo", "salut", "bonjour", "euh", "hum"}
)

# Words that make the wake word part of the sentence rather than its end:
# « envoie un mail à Jarvis » talks about Jarvis, it does not close anything.
_TRAILING_BLOCKERS = frozenset(
    {
        "a",
        "au",
        "aux",
        "de",
        "du",
        "des",
        "le",
        "la",
        "les",
        "pour",
        "avec",
        "sans",
        "chez",
        "vers",
        "sur",
        "en",
        "par",
        "contre",
        "entre",
        "pres",
        "depuis",
        "jusqu",
    }
)

# Accented characters are folded to their ASCII counterpart. The text is
# lower-cased first, so only the lowercase set is needed here.
_ACCENTS = str.maketrans(
    "àáâãäåèéêëìíîïòóôõöùúûüýÿç",
    "aaaaaaeeeeiiiiooooouuuuyyc",
)

_NON_WORD = re.compile(r"[^a-z0-9\s']")


class WakeState(str, Enum):
    """Lifecycle of the daemon."""

    IDLE = "idle"  # waiting for the wake word
    LISTENING = "listening"  # collecting the command
    THINKING = "thinking"  # the agent is working


@dataclass
class WakeEvent:
    """Something worth reporting to the user."""

    kind: str  # "wake" | "command" | "answer" | "timeout" | "error"
    text: str = ""
    detail: str = ""


def normalize_speech(text: str) -> List[str]:
    """Return the lower-cased, accent-free word list of *text*."""
    lowered = (text or "").lower().translate(_ACCENTS)
    cleaned = _NON_WORD.sub(" ", lowered).replace("'", " ")
    return [word for word in cleaned.split() if word]


def joined_speech(text: str) -> List[str]:
    """Return the word list of *text* with French elisions kept together.

    "j'arvie" becomes "jarvie" and not "j arvie", so the wake word
    survives a transcription that glues an apostrophe to it.
    """
    lowered = (text or "").lower().translate(_ACCENTS)
    cleaned = _NON_WORD.sub(" ", lowered).replace("'", "")
    return [word for word in cleaned.split() if word]


def _is_fillerish(token: str) -> bool:
    """Whether *token* carries no intent.

    A filler written without its elision — "cest" for "c'est" — is a
    filler too.
    """
    if token in _FILLERS:
        return True
    if len(token) > 2:
        for cut in range(1, len(token)):
            if token[:cut] in _FILLERS and token[cut:] in _FILLERS:
                return True
    return False


def _matches_wake_token(token: str, wake_token: str) -> bool:
    """Whether *token* is the wake word, allowing for transcription slips.

    A small speech-to-text model does not always spell a proper name the
    same way: "Jarvis" comes back as "Jervis", "Harvis" or "Charvis". The
    similarity cutoff is tight enough to leave ordinary French words such
    as "service" out.
    """
    if token == wake_token:
        return True
    if len(wake_token) < 4:
        return False
    from difflib import SequenceMatcher

    return SequenceMatcher(None, token, wake_token).ratio() >= 0.7


def _covers_tail(fragment: str, candidate: str) -> bool:
    """Whether *fragment* closes the wake word.

    The model often splits a name phonetically and adds a vowel: "mongol"
    comes back as "mon gole", where "gole" is the tail "gol" plus one
    sound.
    """
    if candidate.endswith(fragment):
        return True
    return len(fragment) >= 2 and candidate.endswith(fragment[:-1])


def _matches_wake_chunk(words: List[str], candidate: str) -> bool:
    """Whether a group of words is the wake word.

    A small model sometimes cuts a name in two — "mongol" comes back as
    "mon gole" — so the words are also tried glued together. The group has
    to *cover* the wake word: the first part opens it, the last one closes
    it. Otherwise "a" + "jarvis" would look like a wake phrase.
    """
    if not words or not candidate:
        return False
    chunk = "".join(words)
    if len(words) == 1:
        return _matches_wake_token(chunk, candidate)
    if abs(len(chunk) - len(candidate)) > 1:
        return False
    if not candidate.startswith(words[0]):
        return False
    if not _covers_tail(words[-1], candidate):
        return False
    if len(words) > 2 and any(part not in candidate for part in words[1:-1]):
        return False
    from difflib import SequenceMatcher

    return SequenceMatcher(None, chunk, candidate).ratio() >= 0.85


def _wake_match_size(words: List[str], index: int, candidates: List[str]) -> int:
    """How many words ending at *index* form a wake word (0 when none).

    The longest group wins: "mongol" split in two is caught before the
    single word "gole" is even tried.
    """
    for size in (3, 2, 1):
        if index - size + 1 < 0:
            continue
        group = words[index - size + 1 : index + 1]
        if any(_matches_wake_chunk(group, candidate) for candidate in candidates):
            return size
    return 0


def strip_fillers(tokens: List[str]) -> List[str]:
    """Remove filler words from a token list."""
    return [token for token in tokens if not _is_fillerish(token)]


def wake_tokens(wake_token: str | Iterable[str]) -> List[str]:
    """Return the list of accepted wake words.

    A single word or several: the daemon answers to every one of them.
    """
    if isinstance(wake_token, str):
        candidates = [wake_token]
    else:
        candidates = list(wake_token)
    tokens: List[str] = []
    for candidate in candidates:
        word = (candidate or "").strip().lower()
        if word and word not in tokens:
            tokens.append(word)
    return tokens


def is_wake_phrase(text: str, wake_token: str | Iterable[str] = "jarvis") -> bool:
    """Whether *text* contains a wake phrase.

    The token may open the utterance (« Jarvis, envoie un mail ») or follow a
    short prefix (« OK Jarvis »). A long sentence that merely mentions
    Jarvis mid-way does not trigger it.
    """
    candidates = wake_tokens(wake_token)
    tokens = joined_speech(text)
    if not tokens or not candidates:
        return False
    for index in range(len(tokens)):
        size = _wake_match_size(tokens, index, candidates)
        if not size:
            continue
        start = index - size + 1
        if start == 0:
            return True
        if tokens[start - 1] in _WAKE_PREFIXES:
            return True
        # "… Jarvis" as the whole utterance is a wake phrase too.
        if len(tokens) <= 4:
            return True
    return False


def is_stop_phrase(text: str, wake_token: str | Iterable[str] = "jarvis") -> bool:
    """Whether *text* is *only* a wake phrase — the command terminator."""
    candidates = wake_tokens(wake_token)
    tokens = strip_fillers(joined_speech(text))
    if not tokens or not candidates:
        return False
    # The wake word may come back cut in two: "Ok mon gole".
    return any(_matches_wake_chunk(tokens, candidate) for candidate in candidates)


def _word_positions(text: str) -> List[Tuple[str, int, int]]:
    """Return the (word, start, end) triplets of *text*, accents folded."""
    positions: List[Tuple[str, int, int]] = []
    for match in re.finditer(r"[^\W_]+", text or "", re.UNICODE):
        word = match.group(0).lower().translate(_ACCENTS)
        positions.append((word, match.start(), match.end()))
    return positions


def split_trailing_wake(
    text: str,
    wake_token: str | Iterable[str] = "jarvis",
) -> Tuple[str, str]:
    """Split a wake phrase that closes an utterance.

    People rarely pause between their command and the wake word that ends
    it, so both often land in the same utterance. The wake phrase is then
    at the very end of it, and the command is what comes before.

    Returns ``(command, wake phrase)``; the wake phrase is empty when the
    utterance does not end with one.
    """
    words = wake_tokens(wake_token)
    if not words or not text:
        return text, ""

    positions = _word_positions(text)
    if not positions:
        return text, ""
    tokens = [word for word, _, _ in positions]

    # The closing wake word is the last meaningful word of the utterance.
    index = None
    size = 0
    for position in range(len(positions) - 1, -1, -1):
        word = positions[position][0]
        if _is_fillerish(word):
            continue
        size = _wake_match_size(tokens, position, words)
        if size:
            index = position
        break

    if index is None:
        return text, ""

    start = positions[index - size + 1][1]
    before = index - size

    # « OK mongol » — the prefix belongs to the wake phrase, not to the command.
    prefix = before >= 0 and positions[before][0] in _WAKE_PREFIXES
    if prefix:
        start = positions[before][1]
    elif before >= 0 and positions[before][0] in _TRAILING_BLOCKERS:
        # « un mail à Jarvis » — the wake word belongs to the sentence.
        return text, ""

    command = text[:start].strip()
    closing = text[start:].strip()
    return command, closing


def strip_leading_wake(
    text: str,
    wake_token: str | Iterable[str] = "jarvis",
) -> str:
    """Remove a wake phrase that opens an utterance.

    « OK mongol, envoie un mail » leaves « envoie un mail » behind.
    """
    words = wake_tokens(wake_token)
    if not words or not text:
        return text

    positions = _word_positions(text)
    if not positions:
        return text
    tokens = [word for word, _, _ in positions]

    for index in range(min(3, len(positions))):
        size = _wake_match_size(tokens, index, words)
        if not size:
            continue
        start = index - size + 1
        if start > 0 and tokens[start - 1] not in _WAKE_PREFIXES:
            continue
        return text[positions[index][2] :].lstrip(" ,.:;!?-")
    return text


def _rms(data: bytes) -> float:
    """RMS amplitude of 16-bit PCM bytes."""
    import struct

    count = len(data) // 2
    if count == 0:
        return 0.0
    shorts = struct.unpack(f"{count}h", data[: count * 2])
    return (sum(s * s for s in shorts) / count) ** 0.5


def pcm_amplitude(frames: List[bytes]) -> Tuple[float, int]:
    """Return the (RMS, peak) amplitude of 16-bit PCM *frames*."""
    import array

    total = 0
    count = 0
    peak = 0
    for frame in frames:
        samples = array.array("h")
        samples.frombytes(frame[: len(frame) - (len(frame) % 2)])
        if not samples:
            continue
        total += sum(value * value for value in samples)
        count += len(samples)
        peak = max(peak, max(samples), -min(samples))
    if count == 0:
        return 0.0, 0
    return (total / count) ** 0.5, peak


def normalize_frames(
    frames: List[bytes],
    *,
    target_rms: float = 4000.0,
    max_peak: float = 29000.0,
    max_gain: float = 64.0,
) -> Tuple[List[bytes], float]:
    """Scale *frames* up to the level the speech-to-text model expects.

    A laptop microphone in a quiet room delivers a very weak signal: the
    ambient noise sits around an RMS of 20 and a normal speaking voice
    around 150, against a full scale of 32768. The speech-to-text model —
    and above it the silence filter — work on amplitudes they never see in
    training, so they both give up on the clip.

    The gain is derived from the RMS but capped so the loudest sample does
    not clip, and it never shrinks an already healthy recording.
    """
    rms, peak = pcm_amplitude(frames)
    if rms <= 0.0 or peak <= 0:
        return frames, 1.0

    gain = min(target_rms / rms, max_peak / peak, max_gain)
    if gain < 1.05:
        return frames, 1.0

    import array

    scaled: List[bytes] = []
    for frame in frames:
        samples = array.array("h")
        samples.frombytes(frame[: len(frame) - (len(frame) % 2)])
        for index, value in enumerate(samples):
            amplified = int(value * gain)
            if amplified > 32767:
                amplified = 32767
            elif amplified < -32768:
                amplified = -32768
            samples[index] = amplified
        scaled.append(samples.tobytes())
    return scaled, gain


def frames_to_wav(frames: List[bytes], sample_rate: int = _SAMPLE_RATE) -> bytes:
    """Wrap raw PCM frames into a WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(_CHANNELS)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(b"".join(frames))
    return buf.getvalue()


def _decode_audio(audio: bytes, sample_rate: int):
    """Return the samples of *audio* and the rate they must be played at."""
    import numpy as np
    import soundfile as sf

    buf = io.BytesIO(audio)
    try:
        data, rate = sf.read(buf, dtype="float32")
    except Exception:
        import struct

        count = len(audio) // 2
        data = (
            np.array(struct.unpack(f"{count}h", audio[: count * 2]), dtype="float32")
            / 32768.0
        )
        rate = sample_rate
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, rate


def fill_output(
    outdata,
    data,
    position: dict,
    frames: int,
) -> bool:
    """Fill *outdata* with the next samples of *data*.

    The sound card hands the buffer over with the shape
    ``(channels, frames)`` — a mono stream gives ``(1, frames)`` — so the
    samples are written on the flattened buffer. Returns ``False`` when the
    audio is exhausted.
    """
    start = position["offset"]
    end = start + frames
    flat = outdata.reshape(-1)
    if start >= len(data):
        flat[:] = 0
        return False
    chunk = data[start:end]
    flat[: len(chunk)] = chunk
    if len(chunk) < frames:
        flat[len(chunk) :] = 0
    position["offset"] = end
    return end < len(data)


class SpeechPlayer:
    """Speak the answers without blocking the daemon, and cut them short.

    The daemon has to keep hearing the microphone while it talks: the wake
    word is what interrupts an answer, and it is also the echo of the
    assistant's own voice coming back through the speakers.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._generation = 0
        self._spoken = ""
        self._thread: Optional[threading.Thread] = None
        self._stream: object | None = None

    # -- state -------------------------------------------------------------

    @property
    def spoken_text(self) -> str:
        """The text being spoken right now, empty when silent."""
        return self._spoken

    def is_echo(self, text: str) -> bool:
        """Whether *text* is the assistant's own voice coming back.

        The microphone picks up the speakers. Without this check the daemon
        would wake itself on its own answers.
        """
        spoken = self._spoken
        if not spoken:
            return False
        known = set(joined_speech(spoken))
        tokens = [token for token in joined_speech(text) if not _is_fillerish(token)]
        if not tokens:
            return False
        return all(token in known for token in tokens)

    # -- playback ----------------------------------------------------------

    def cancel(self) -> None:
        """Cut the current playback short."""
        with self._lock:
            self._generation += 1
            self._spoken = ""
            stream = self._stream
            self._stream = None
            thread = self._thread
        if stream is not None:
            # abort() drops the pending samples at once; stop() would wait
            # for them, and the answer would keep talking for a while.
            with contextlib.suppress(Exception):
                stream.abort()  # type: ignore[attr-defined]
        if thread is not None and thread.is_alive():
            # Waiting for the playback thread keeps the audio stack from
            # being torn down while it is still writing. The wait is short:
            # a synthesis already in progress cannot be interrupted, and
            # the thread stops on its own once it notices.
            thread.join(timeout=0.5)

    def speak(self, synth: Callable[[], Tuple[bytes, int]], text: str = "") -> None:
        """Speak the audio returned by *synth*, replacing anything playing."""
        with self._lock:
            self._generation += 1
            generation = self._generation
            self._spoken = text
        thread = threading.Thread(
            target=self._run,
            args=(synth, generation),
            name="wake-speaker",
            daemon=True,
        )
        self._thread = thread
        thread.start()

    def _cancelled(self, generation: int) -> bool:
        with self._lock:
            return generation != self._generation

    def _run(self, synth: Callable[[], Tuple[bytes, int]], generation: int) -> None:
        try:
            audio, sample_rate = synth()
        except Exception:  # noqa: BLE001 — audio is best effort
            logger.exception("Could not synthesize the answer")
            return
        if self._cancelled(generation):
            return
        try:
            self._play(audio, sample_rate, generation)
        except Exception:  # noqa: BLE001
            if not self._cancelled(generation):
                logger.exception("Could not play the answer")
        finally:
            with self._lock:
                if generation == self._generation:
                    self._spoken = ""
                    self._stream = None

    def _play(self, audio: bytes, sample_rate: int, generation: int) -> None:
        import sounddevice as sd

        data, rate = _decode_audio(audio, sample_rate)
        if len(data) == 0:
            return

        finished = threading.Event()
        position = {"offset": 0}

        def callback(outdata, frames, time_info, status):  # noqa: ANN001
            try:
                more = fill_output(outdata, data, position, frames)
                if not more:
                    finished.set()
                    raise sd.CallbackStop
            except sd.CallbackStop:
                raise
            except Exception:  # noqa: BLE001 — never let the audio stack raise
                logger.exception("Playback callback failed")
                finished.set()
                raise sd.CallbackStop

        # A callback-driven stream never blocks the writer: the audio is
        # pulled by the sound card, so an interruption is immediate.
        stream = sd.OutputStream(
            samplerate=rate,
            channels=1,
            dtype="float32",
            callback=callback,
        )
        with self._lock:
            if generation != self._generation:
                return
            self._stream = stream
        try:
            stream.start()
            logger.debug("playback started (%.1f s)", len(data) / rate)
            while not finished.wait(0.02):
                if self._cancelled(generation):
                    logger.debug("playback interrupted")
                    break
        except Exception:  # noqa: BLE001 — a cancelled playback raises here
            if not self._cancelled(generation):
                raise
        finally:
            if self._cancelled(generation):
                with contextlib.suppress(Exception):
                    stream.abort()
            else:
                # stop() lets the last samples out before closing.
                with contextlib.suppress(Exception):
                    stream.stop()
            with contextlib.suppress(Exception):
                stream.close()
            logger.debug("playback closed")


class UtteranceSegmenter:
    """Split the microphone stream into utterances using energy.

    A simple energy gate with an adaptive noise floor: the threshold follows
    the quietest recent frames, so a noisy room does not make the daemon
    deaf and a silent room does not make it hallucinate.

    The floor is deliberately low. A laptop microphone in a quiet room sits
    around an RMS of 20-40 and a normal speaking voice around 150-400, so a
    threshold of a few hundred misses most of what is actually said.
    """

    def __init__(
        self,
        *,
        sample_rate: int = _SAMPLE_RATE,
        silence_seconds: float = 1.3,
        min_speech_seconds: float = 0.25,
        max_seconds: float = 20.0,
        noise_multiplier: float = 2.0,
        min_threshold: float = 30.0,
        preroll_seconds: float = 0.3,
    ) -> None:
        self.sample_rate = sample_rate
        self.silence_seconds = silence_seconds
        self.min_speech_seconds = min_speech_seconds
        self.max_seconds = max_seconds
        self.noise_multiplier = noise_multiplier
        self.min_threshold = min_threshold
        self.preroll_seconds = preroll_seconds

        self._frames: List[bytes] = []
        self._preroll: List[bytes] = []
        self._speaking = False
        self._silence_blocks = 0
        self._noise_floor = min_threshold
        self._peak = 0.0
        self._block_seconds = 0.0
        # Statistics of the last completed utterance, for diagnostics.
        self.last_peak = 0.0
        self.last_rms = 0.0
        self.last_gain = 1.0

    def _chunks_per_second(self) -> float:
        return self.sample_rate / _BLOCK

    def _silence_blocks_needed(self) -> int:
        return max(1, int(self.silence_seconds * self._chunks_per_second()))

    def _preroll_blocks(self) -> int:
        return max(1, int(self.preroll_seconds * self._chunks_per_second()))

    def _min_transcribe_blocks(self) -> int:
        """Shortest clip the speech-to-text silence filter can work with."""
        return max(1, int(0.5 * self._chunks_per_second()))

    def _threshold(self) -> float:
        return max(self.min_threshold, self._noise_floor * self.noise_multiplier)

    @property
    def threshold(self) -> float:
        """The energy threshold currently used to detect speech."""
        return self._threshold()

    def feed(self, frame: bytes) -> Optional[bytes]:
        """Feed one block of audio; return a WAV utterance when it ends."""
        amplitude = _rms(frame)
        if amplitude < self._noise_floor:
            # Adapt down quickly so a quiet room is handled at once...
            self._noise_floor = max(self.min_threshold, amplitude)
        else:
            # ...and up slowly, so a louder room does not make the daemon
            # deaf for the rest of the session.
            self._noise_floor += (amplitude - self._noise_floor) * 0.002
            self._noise_floor = max(self.min_threshold, self._noise_floor)

        threshold = self._threshold()
        if amplitude > threshold:
            if not self._speaking:
                # Pre-roll: a few frames of context before the speech help
                # the speech-to-text silence filter detect it.
                self._frames = list(self._preroll)
            self._speaking = True
            self._silence_blocks = 0
            self._peak = max(self._peak, amplitude)
            self._frames.append(frame)
        elif self._speaking:
            self._silence_blocks += 1
            self._frames.append(frame)
            if self._silence_blocks >= self._silence_blocks_needed():
                return self._finish()
        else:
            self._preroll.append(frame)
            if len(self._preroll) > self._preroll_blocks():
                del self._preroll[: -self._preroll_blocks()]
            return None

        # Safety valve: never let an utterance grow without bound.
        max_blocks = int(self.max_seconds * self._chunks_per_second())
        if len(self._frames) >= max_blocks:
            return self._finish()
        return None

    def _finish(self) -> Optional[bytes]:
        frames = self._frames
        peak = self._peak
        self._frames = []
        self._speaking = False
        self._silence_blocks = 0
        self._peak = 0.0
        if not frames:
            return None
        min_blocks = max(1, int(self.min_speech_seconds * self._chunks_per_second()))
        # Drop the trailing silence blocks: only the speech itself matters.
        kept = len(frames)
        while (
            kept > 0
            and kept > min_blocks
            and _rms(frames[kept - 1]) <= self._threshold()
        ):
            kept -= 1
        # A clip shorter than half a second is dropped entirely by the
        # speech-to-text silence filter, so keep enough audio to be usable.
        minimum = self._min_transcribe_blocks()
        if kept < minimum:
            kept = min(len(frames), minimum)
        frames = frames[:kept]
        if len(frames) < min_blocks:
            return None
        rms, sample_peak = pcm_amplitude(frames)
        frames, gain = normalize_frames(frames)
        self.last_peak = max(peak, sample_peak)
        self.last_rms = rms
        self.last_gain = gain
        return frames_to_wav(frames, self.sample_rate)


@dataclass
class WakeConfig:
    """Tunables of the wake word daemon."""

    wake_token: str = "jarvis"
    wake_words: List[str] = field(default_factory=list)
    silence_seconds: float = 1.3
    listen_timeout_seconds: float = 300.0  # 5 minutes of silence aborts
    agent_timeout_seconds: float = 300.0
    execute: bool = True
    speak: bool = True
    acknowledge: bool = True
    energy_multiplier: float = 2.0
    energy_threshold: float = 30.0
    language: str = ""
    model_size: str = ""

    @property
    def tokens(self) -> List[str]:
        """Every word that wakes the daemon up."""
        return wake_tokens([self.wake_token, *self.wake_words])


class WakeWordDaemon:
    """Listen for « OK Jarvis », capture a command, run the agent, speak back."""

    def __init__(
        self,
        config: Optional[WakeConfig] = None,
        *,
        on_event: Optional[Callable[[WakeEvent], None]] = None,
    ) -> None:
        self.config = config or WakeConfig()
        self._on_event = on_event
        self._stop = threading.Event()
        self._utterances: "queue.Queue[bytes]" = queue.Queue()
        self._state = WakeState.IDLE
        self._command: List[str] = []
        self._last_voice_activity = 0.0
        self._stt: object | None = None
        self._tts: object | None = None
        self._tts_kwargs: dict = {}
        self._tts_key: Optional[tuple] = None
        self._player = SpeechPlayer()
        # Bumped whenever a pending answer must be dropped: the agent
        # keeps working, but its result is no longer spoken.
        self._agent_generation = 0

    # -- public API --------------------------------------------------------

    @property
    def state(self) -> WakeState:
        """Current lifecycle state."""
        return self._state

    def stop(self) -> None:
        """Ask the daemon to leave its loop."""
        self._stop.set()
        self._player.cancel()
        self._cancel_agent()

    def run(self) -> None:
        """Run the daemon until :meth:`stop` is called."""
        self._prepare_backends()
        reader = threading.Thread(
            target=self._reader_loop, name="wake-reader", daemon=True
        )
        reader.start()
        self._handle_loop()

    # -- backends ----------------------------------------------------------

    def _create_stt(self, config, fallback):
        """Build the speech-to-text backend the daemon transcribes with.

        The wake word is a proper noun heard through a noisy laptop
        microphone, which is a harder job than transcribing a clean file.
        The daemon therefore gets its own model — a larger one than the
        server uses — when one is configured.
        """
        if self.config.model_size:
            backend = config.speech.backend
            if backend in ("auto", "faster-whisper"):
                from openjarvis.speech.faster_whisper import FasterWhisperBackend

                return FasterWhisperBackend(
                    model_size=self.config.model_size,
                    device=config.speech.device,
                    compute_type=config.speech.compute_type,
                )
        return fallback(config)

    def _prepare_backends(self) -> None:
        from openjarvis.core.config import load_config
        from openjarvis.speech._discovery import get_speech_backend

        config = load_config()
        self._stt = self._create_stt(config, get_speech_backend)
        if self._stt is None:
            raise RuntimeError(
                "No speech-to-text backend available. "
                "Install the voice dependencies with: uv sync --extra desktop"
            )
        if not self.config.execute and not self.config.speak:
            return

        self._resolve_tts()

    def _resolve_tts(self) -> tuple[object | None, dict]:
        """Return the voice backend to speak with, following the settings.

        The configuration is read again for every answer: a voice chosen
        in the Console applies to the next answer, without restarting the
        daemon. The backend is only rebuilt when the selection actually
        changed, because loading a local model is expensive.
        """
        from openjarvis.core.config import load_config
        from openjarvis.speech._tts_discovery import get_tts_backend, voice_preferences

        try:
            load_config.cache_clear()
        except AttributeError:  # pragma: no cover — the cache is optional
            pass
        config = load_config()
        preferred, voice_id, speed = voice_preferences(config)
        key = (preferred, voice_id, round(speed, 3))
        if key == self._tts_key and self._tts is not None:
            return self._tts, self._tts_kwargs

        backend = get_tts_backend(preferred)
        if backend is None:
            # Keep the voice that works rather than going silent.
            return self._tts, self._tts_kwargs

        kwargs: dict = {"speed": speed, "output_format": "wav"}
        active = getattr(backend, "backend_id", "")
        if voice_id and active == preferred:
            kwargs["voice_id"] = voice_id
        self._tts = backend
        self._tts_kwargs = kwargs
        self._tts_key = key
        logger.info(
            "Voice: %s (%s, x%.2f)",
            kwargs.get("voice_id", "default"),
            preferred,
            speed,
        )
        return backend, kwargs

    def _transcribe(self, audio: bytes) -> str:
        if self._stt is None:
            return ""
        result = self._stt.transcribe(
            audio,
            format="wav",
            language=self.config.language or None,
            hotwords=", ".join(self.config.tokens),
        )
        return (result.text or "").strip()

    # -- microphone --------------------------------------------------------

    def _reader_loop(self) -> None:
        """Read the microphone and push utterances onto the queue."""
        try:
            import sounddevice as sd
        except ImportError as exc:  # pragma: no cover — dependency guard
            self._emit(WakeEvent("error", detail=f"sounddevice missing: {exc}"))
            return

        segmenter = UtteranceSegmenter(
            silence_seconds=self.config.silence_seconds,
            noise_multiplier=self.config.energy_multiplier,
            min_threshold=self.config.energy_threshold,
        )
        try:
            with sd.RawInputStream(
                samplerate=_SAMPLE_RATE,
                channels=_CHANNELS,
                dtype="int16",
                blocksize=_BLOCK,
            ) as stream:
                while not self._stop.is_set():
                    raw, _ = stream.read(_BLOCK)
                    frame = bytes(raw)
                    if _rms(frame) > segmenter.threshold:
                        self._last_voice_activity = time.monotonic()
                    utterance = segmenter.feed(frame)
                    if utterance:
                        self._utterances.put(utterance)
                        logger.info(
                            "utterance captured (RMS %.0f, pic %.0f, gain x%.1f, "
                            "seuil %.0f)",
                            segmenter.last_rms,
                            segmenter.last_peak,
                            segmenter.last_gain,
                            segmenter.threshold,
                        )
        except Exception as exc:  # noqa: BLE001 — a dead mic must be reported
            logger.exception("Microphone capture failed")
            self._emit(WakeEvent("error", detail=f"Microphone: {exc}"))

    # -- main loop ---------------------------------------------------------

    def _handle_loop(self) -> None:
        while not self._stop.is_set():
            try:
                utterance = self._utterances.get(timeout=0.5)
            except queue.Empty:
                self._check_timeout()
                continue

            try:
                text = self._transcribe(utterance)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Transcription failed")
                self._emit(WakeEvent("error", detail=f"Transcription: {exc}"))
                continue

            if not text:
                continue
            logger.info("heard: %s", text)
            self._handle_text(text)

    def _handle_text(self, text: str) -> None:
        if self._state is WakeState.THINKING:
            # The agent is working. A wake word abandons its answer and
            # starts a new request; anything else is noise for now.
            if is_wake_phrase(text, self.config.tokens):
                self._cancel_agent()
                self._player.cancel()
                self._state = WakeState.LISTENING
                self._command = []
                self._last_voice_activity = time.monotonic()
                self._emit(WakeEvent("wake", text=text))
                self._speak("Je vous écoute.")
            return

        if self._state is WakeState.IDLE:
            if self._player.is_echo(text):
                # The assistant hearing its own voice through the speakers.
                return
            spoken, closing = split_trailing_wake(text, self.config.tokens)
            if not closing and not is_wake_phrase(text, self.config.tokens):
                return
            # Interrupting: the answer being spoken stops right away.
            self._player.cancel()
            self._state = WakeState.LISTENING
            self._command = []
            self._last_voice_activity = time.monotonic()
            self._emit(WakeEvent("wake", text=text))
            if closing and spoken.strip():
                # The command and the wake word came in the same breath:
                # « … mon dernier mail ? OK mongol » is a complete request.
                self._state = WakeState.IDLE
                command = spoken.strip()
                self._emit(WakeEvent("command", text=command))
                self._execute(command)
                return
            rest = strip_leading_wake(text, self.config.tokens)
            if rest.strip():
                # The command came with the wake word: keep listening.
                self._command.append(rest.strip())
            else:
                self._speak("Je vous écoute.")
            return

        if self._state is WakeState.LISTENING:
            if is_stop_phrase(text, self.config.tokens):
                command = " ".join(self._command).strip()
                self._command = []
                self._state = WakeState.IDLE
                self._emit(WakeEvent("command", text=command))
                if command:
                    self._execute(command)
                else:
                    self._speak("Je n'ai rien entendu.")
                return

            # The wake word that closes the command often ends the very
            # same utterance, without a pause in between.
            spoken, closing = split_trailing_wake(text, self.config.tokens)
            if closing:
                command = " ".join([*self._command, spoken]).strip()
                self._command = []
                self._state = WakeState.IDLE
                self._emit(WakeEvent("command", text=command))
                if command:
                    self._execute(command)
                else:
                    self._speak("Je n'ai rien entendu.")
                return

            spoken = strip_leading_wake(text, self.config.tokens)
            if spoken:
                self._command.append(spoken)
            self._last_voice_activity = time.monotonic()

    def _check_timeout(self) -> None:
        if self._state is not WakeState.LISTENING:
            return
        idle_for = time.monotonic() - self._last_voice_activity
        if idle_for < self.config.listen_timeout_seconds:
            return
        self._state = WakeState.IDLE
        self._command = []
        self._emit(WakeEvent("timeout", detail=f"{int(idle_for)}s sans parole"))
        self._speak("Écoute terminée.")

    # -- execution ---------------------------------------------------------

    def _execute(self, command: str) -> None:
        """Run the agent on *command* and speak the answer.

        The agent runs in the background: it can take a minute, and the
        daemon has to keep hearing the microphone all the while — that is
        what makes an answer interruptible.
        """
        if not self.config.execute:
            self._emit(WakeEvent("answer", text="(exécution désactivée)"))
            return

        self._state = WakeState.THINKING
        self._agent_generation += 1
        generation = self._agent_generation
        if self.config.acknowledge:
            self._speak("Je m'en occupe.")
        threading.Thread(
            target=self._execute_worker,
            args=(command, generation),
            name="wake-agent",
            daemon=True,
        ).start()

    def _cancel_agent(self) -> None:
        """Drop the answer of the running agent, if any."""
        self._agent_generation += 1

    def _agent_cancelled(self, generation: int) -> bool:
        return generation != self._agent_generation

    def _execute_worker(self, command: str, generation: int) -> None:
        try:
            answer = self._run_agent(command)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent execution failed")
            if not self._agent_cancelled(generation):
                self._emit(WakeEvent("error", detail=str(exc)))
                self._speak("Désolé, la commande a échoué.")
            if self._state is WakeState.THINKING:
                self._state = WakeState.IDLE
            return

        if self._agent_cancelled(generation):
            logger.info("Answer dropped: the request was interrupted")
            return
        if self._state is WakeState.THINKING:
            self._state = WakeState.IDLE
        self._emit(WakeEvent("answer", text=answer))
        if answer:
            self._speak(answer)

    def _run_agent(self, command: str) -> str:
        """Run ``jarvis ask --json`` on *command* and return the answer."""
        argv = [sys.executable, "-m", "openjarvis.cli", "ask", "--json", command]
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=self.config.agent_timeout_seconds,
            cwd=self._workspace(),
        )
        if completed.returncode != 0:
            tail = (completed.stderr or "").strip().splitlines()
            raise RuntimeError(tail[-1] if tail else "agent exited with an error")
        return self._parse_answer(completed.stdout or "")

    @staticmethod
    def _workspace() -> str:
        """The project root the agent must run in.

        The tools resolve their paths relative to the working directory, so
        the daemon must not inherit an arbitrary one.
        """
        import pathlib

        try:
            import openjarvis

            root = pathlib.Path(openjarvis.__file__).resolve().parent.parent.parent
            if (root / "pyproject.toml").exists():
                return str(root)
        except Exception:  # noqa: BLE001
            pass
        return os.getcwd()

    @staticmethod
    def _parse_answer(stdout: str) -> str:
        """Extract the answer from the CLI's JSON output."""
        text = stdout.strip()
        if not text:
            return ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            if start < 0:
                return text
            try:
                data = json.loads(text[start:])
            except json.JSONDecodeError:
                return text
        if isinstance(data, dict):
            for key in ("content", "answer", "response", "text"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        return text

    # -- output ------------------------------------------------------------

    def _speak(self, text: str) -> None:
        """Say *text* without blocking the daemon.

        The playback runs in its own thread so the microphone keeps being
        listened to: the wake word interrupts an answer that is too long.
        """
        if not self.config.speak or not text.strip():
            return
        backend, kwargs = self._resolve_tts()
        if backend is None:
            return

        def synth() -> tuple[bytes, int]:
            result = backend.synthesize(text, **kwargs)
            return result.audio, result.sample_rate

        self._player.speak(synth, text)

    def _emit(self, event: WakeEvent) -> None:
        if self._on_event is not None:
            try:
                self._on_event(event)
            except Exception:  # noqa: BLE001
                logger.debug("Wake event handler failed", exc_info=True)


def process_create_time(pid: int) -> Optional[float]:
    """Return the creation time of *pid*, or None when it cannot be read.

    The creation time is what makes a PID verifiable: after a reboot the
    operating system hands out the same PID numbers again, so a bare PID
    file can point at an unrelated process.
    """
    try:
        import psutil
    except ImportError:
        return None
    try:
        return float(psutil.Process(pid).create_time())
    except Exception:  # noqa: BLE001 — no such process, or no permission
        return None


def read_daemon_identity(path) -> Tuple[Optional[int], Optional[float]]:
    """Read the ``(pid, creation_time)`` pair written by the daemon."""
    try:
        raw = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None, None
    if not raw:
        return None, None
    parts = raw.replace(",", " ").split()
    try:
        pid = int(parts[0])
    except (IndexError, ValueError):
        return None, None
    created: Optional[float] = None
    if len(parts) > 1:
        try:
            created = float(parts[1])
        except ValueError:
            created = None
    return pid, created


def write_daemon_identity(path, pid: int, created: Optional[float]) -> None:
    """Record the daemon's PID and creation time."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if created is None:
        target.write_text(str(pid), encoding="utf-8")
    else:
        target.write_text(f"{pid} {created}", encoding="utf-8")


def daemon_is_running(path) -> Tuple[bool, Optional[int]]:
    """Whether the daemon that wrote *path* is still alive.

    The PID alone is not enough: after a reboot the same PID can belong to
    an unrelated process, which would make a stale file look like a live
    daemon. The recorded creation time settles it.

    A file without a creation time cannot be verified (it was written by an
    older version), so it is treated as stale rather than as a lock: after
    an upgrade the daemon must still be able to start.
    """
    pid, created = read_daemon_identity(path)
    if not pid or created is None:
        return False, None
    actual = process_create_time(pid)
    if actual is None:
        return False, None
    if abs(actual - created) > 2.0:
        # The PID was recycled by another process.
        return False, None
    return True, pid


__all__ = [
    "WakeConfig",
    "WakeEvent",
    "WakeState",
    "WakeWordDaemon",
    "UtteranceSegmenter",
    "daemon_is_running",
    "frames_to_wav",
    "is_stop_phrase",
    "is_wake_phrase",
    "normalize_speech",
    "process_create_time",
    "read_daemon_identity",
    "strip_fillers",
    "write_daemon_identity",
]
