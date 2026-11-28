"""Compare the silence filter on a synthetic clip and on a live recording."""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from faster_whisper.vad import (  # noqa: E402
    VadOptions,
    get_speech_timestamps,
    get_vad_model,
)

from openjarvis.speech.faster_whisper import _VAD_PARAMETERS  # noqa: E402

SAMPLE_RATE = 16000
BLOCK = 1024


def read_wav(path: Path) -> np.ndarray:
    import soundfile as sf

    data, _ = sf.read(str(path), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data


def report(label: str, audio: np.ndarray) -> None:
    print(f"--- {label} ---")
    rms = float(np.sqrt(np.mean(audio**2)))
    peak = float(np.max(np.abs(audio)))
    print(f"  samples {len(audio)}  ({len(audio) / SAMPLE_RATE:.2f} s)")
    print(f"  rms {rms:.4f}  peak {peak:.4f}")

    model = get_vad_model()
    padded = np.pad(audio, (0, 512 - audio.shape[0] % 512))
    probs = model(padded)
    print(f"  speech probs: {[round(float(p), 3) for p in probs]}")

    for name, options in (
        ("library defaults", VadOptions()),
        ("relaxed", VadOptions(**_VAD_PARAMETERS)),
    ):
        stamps = get_speech_timestamps(audio, options)
        spans = [
            (round(s["start"] / SAMPLE_RATE, 2), round(s["end"] / SAMPLE_RATE, 2))
            for s in stamps
        ]
        print(f"  {name}: {spans}")


def main() -> None:
    from openjarvis.speech._tts_discovery import get_tts_backend

    backend = get_tts_backend("windows")
    result = backend.synthesize("OK Jarvis", output_format="wav")
    path = Path(tempfile.mkdtemp()) / "phrase.wav"
    path.write_bytes(result.audio)
    report("synthetic « OK Jarvis »", read_wav(path))

    frames: list[bytes] = []
    stop = threading.Event()

    def worker() -> None:
        with sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=BLOCK
        ) as stream:
            while not stop.is_set():
                raw, _ = stream.read(BLOCK)
                frames.append(bytes(raw))

    thread = threading.Thread(target=worker)
    thread.start()
    time.sleep(8.0)
    stop.set()
    thread.join()

    live = Path(tempfile.mkdtemp()) / "live.wav"
    with wave.open(str(live), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(b"".join(frames))
    report("live microphone", read_wav(live))
    print(f"  saved to {live}")


if __name__ == "__main__":
    main()
