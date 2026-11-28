"""Reproduce the wake-word failure on a synthetic clip.

A laptop microphone delivers a much weaker signal than a synthesis engine.
This script takes a clean « OK Jarvis » clip, scales it down to the level the
microphone actually produces (RMS ~50 against a full scale of 32768) and
runs it through the speech backend:

* with the library defaults (strict silence filter) — expected to fail,
* with the normalised signal and the relaxed filter — expected to work.
"""

from __future__ import annotations

import array
import struct
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openjarvis.speech._tts_discovery import get_tts_backend  # noqa: E402
from openjarvis.speech.faster_whisper import (  # noqa: E402
    FasterWhisperBackend,
)
from openjarvis.speech.wake_word import normalize_frames  # noqa: E402


def wav_bytes(samples: list[int]) -> bytes:
    import io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(struct.pack(f"{len(samples)}h", *samples))
    return buf.getvalue()


def to_pcm(wav: bytes) -> list[bytes]:
    import io

    with wave.open(io.BytesIO(wav), "rb") as handle:
        raw = handle.readframes(handle.getnframes())
    return [raw]


def scale(frames: list[bytes], factor: float) -> list[bytes]:
    out = []
    for frame in frames:
        samples = array.array("h")
        samples.frombytes(frame[: len(frame) - (len(frame) % 2)])
        for index, value in enumerate(samples):
            scaled = int(value * factor)
            samples[index] = max(-32768, min(32767, scaled))
        out.append(samples.tobytes())
    return out


def rms(frames: list[bytes]) -> float:
    values = array.array("h")
    for frame in frames:
        values.frombytes(frame)
    if not values:
        return 0.0
    return (sum(v * v for v in values) / len(values)) ** 0.5


def main() -> int:
    backend_tts = get_tts_backend("windows")
    result = backend_tts.synthesize("OK Jarvis", output_format="wav")
    clean = to_pcm(result.audio)
    print(f"clean clip   : RMS {rms(clean):.0f}")

    # Bring it down to what the microphone really delivers.
    target = 50.0
    factor = target / rms(clean)
    quiet = scale(clean, factor)
    print(f"quiet clip   : RMS {rms(quiet):.0f} (x{factor:.3f})")

    stt = FasterWhisperBackend(model_size="base", device="cpu", compute_type="int8")

    # 1. What the daemon used to send: raw signal, library defaults.
    strict = stt._run_model(
        stt._ensure_model(),
        _write(quiet),
        {"language": "fr", "hotwords": "jarvis", "vad_filter": True},
    )[0]
    print(f"strict VAD   : {strict!r}")

    # 2. Normalised signal, library defaults.
    normalized, gain = normalize_frames(quiet)
    print(f"normalised   : RMS {rms(normalized):.0f} (gain x{gain:.1f})")
    loose = stt._run_model(
        stt._ensure_model(),
        _write(normalized),
        {"language": "fr", "hotwords": "jarvis", "vad_filter": True},
    )[0]
    print(f"normalised   : {loose!r}")

    # 3. What the daemon sends now (normalised + relaxed filter).
    final = stt.transcribe(
        _wav(normalized),
        format="wav",
        language="fr",
        hotwords="jarvis",
    ).text
    print(f"daemon path  : {final!r}")

    ok = bool(final.strip())
    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


def _wav(frames: list[bytes]) -> bytes:
    import io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"".join(frames))
    return buf.getvalue()


def _write(frames: list[bytes]) -> str:
    path = Path(tempfile.mkdtemp()) / "clip.wav"
    path.write_bytes(_wav(frames))
    return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
