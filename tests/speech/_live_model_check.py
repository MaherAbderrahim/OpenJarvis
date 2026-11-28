"""Check the wake-word transcription on the daemon's own model.

Runs the phrase « OK Jarvis » and a command through the model the daemon
uses, so the accuracy of the wake word can be measured without a human in
front of the microphone.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openjarvis.speech.faster_whisper import FasterWhisperBackend  # noqa: E402
from openjarvis.speech.wake_word import normalize_frames  # noqa: E402

PHRASES = [
    "OK Jarvis",
    "OK Jarvis, envoie un mail à moi-même",
]


def synthesize(text: str) -> bytes:
    from openjarvis.speech._tts_discovery import get_tts_backend

    backend = get_tts_backend("windows")
    return backend.synthesize(text, output_format="wav").audio


def as_frames(wav: bytes) -> list[bytes]:
    import io
    import wave

    with wave.open(io.BytesIO(wav), "rb") as handle:
        raw = handle.readframes(handle.getnframes())
    return [raw]


def attenuate(frames: list[bytes], target_rms: float) -> list[bytes]:
    """Bring the clip down to the level a laptop microphone delivers."""
    import array

    samples = array.array("h")
    for frame in frames:
        samples.frombytes(frame)
    rms = (sum(v * v for v in samples) / len(samples)) ** 0.5
    factor = target_rms / rms if rms else 1.0
    out = array.array("h")
    for value in samples:
        out.append(max(-32768, min(32767, int(value * factor))))
    return [out.tobytes()]


def main() -> None:
    model_size = sys.argv[1] if len(sys.argv) > 1 else "small"
    backend = FasterWhisperBackend(
        model_size=model_size, device="cpu", compute_type="int8"
    )
    print(f"model: {model_size}")

    for phrase in PHRASES:
        frames = attenuate(as_frames(synthesize(phrase)), 50.0)
        scaled, gain = normalize_frames(frames)
        clip = b"".join(scaled)
        result = backend.transcribe(
            _wav(clip), format="wav", language="fr", hotwords="jarvis"
        )
        print(f"  {phrase!r}")
        print(f"    gain x{gain:.1f} -> {result.text!r}")


def _wav(pcm: bytes) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(pcm)
    return buf.getvalue()


if __name__ == "__main__":
    main()
