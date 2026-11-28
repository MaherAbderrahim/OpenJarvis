"""Live probe: a command that ends with the wake word, in one utterance.

The probe synthesizes « … ? OK mongol », runs it through the very model
the daemon uses (faster-whisper, ``small``, French) and through the real
splitting code, so the result is what the daemon would do with a sentence
the user spoke without a pause.

The microphone is not involved: on this machine the speakers do not reach
the input, so a loopback would only measure the room. The acoustic part is
covered by the daemon's own log, which records what the user's voice
produced.

It is a diagnostic tool, not a unit test: the file name starts with an
underscore so pytest ignores it.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from openjarvis.speech.faster_whisper import FasterWhisperBackend  # noqa: E402
from openjarvis.speech.wake_word import split_trailing_wake  # noqa: E402

WAKE_WORDS = ["jarvis", "mongol"]
PHRASES = [
    "OK mongol",
    "Est-ce que tu peux me dire de qui est mon dernier mail ? OK mongol",
    "OK mongol, envoie un mail à moi-même",
]


def synthesize_phrase(text: str) -> bytes:
    """Return *text* as a WAV file."""
    from openjarvis.speech._tts_discovery import get_tts_backend

    backend = get_tts_backend("windows")
    if backend is None:
        raise SystemExit("no TTS backend available")
    result = backend.synthesize(text, output_format="wav")
    path = Path(tempfile.mkdtemp()) / "phrase.wav"
    path.write_bytes(result.audio)
    return path.read_bytes()


def main() -> int:
    backend = FasterWhisperBackend(
        model_size="small", device="cpu", compute_type="int8"
    )
    failures = 0

    for phrase in PHRASES:
        print(f"phrase      : {phrase!r}")
        audio = synthesize_phrase(phrase)
        heard = backend.transcribe(audio, format="wav", language="fr").text
        print(f"transcribed : {heard!r}")

        command, closing = split_trailing_wake(heard, WAKE_WORDS)
        print(f"command     : {command!r}")
        print(f"closing     : {closing!r}")

        expected_close = phrase.startswith("Est-ce")
        if expected_close and (not closing or not command):
            print("  -> FAIL: the command and the closing wake word were not separated")
            failures += 1
        elif not expected_close and closing and command:
            print("  -> FAIL: an unexpected closing wake word was found")
            failures += 1
        else:
            print("  -> OK")
        print()

    if failures:
        print(f"RESULT: {failures} FAILURE(S)")
        return 1
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
