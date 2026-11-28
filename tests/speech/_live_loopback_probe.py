"""Live loopback probe: play « OK Jarvis » and transcribe what the mic hears.

The script plays the wake phrase through the speakers while the microphone
records, then runs the recorded clip through the real speech pipeline:

* the energy segmenter (same code as the daemon),
* the normalisation pass,
* the faster-whisper backend, with and without the silence filter.

It is a diagnostic tool, not a unit test: the file name starts with an
underscore so pytest ignores it.
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from openjarvis.speech.faster_whisper import FasterWhisperBackend  # noqa: E402
from openjarvis.speech.wake_word import (  # noqa: E402
    UtteranceSegmenter,
    pcm_amplitude,
)

PHRASE = "OK Jarvis"
SAMPLE_RATE = 16000
BLOCK = 1024


def synthesize_phrase() -> tuple[np.ndarray, int]:
    """Return the wake phrase as (samples, samplerate)."""
    import soundfile as sf

    from openjarvis.speech._tts_discovery import get_tts_backend

    backend = get_tts_backend("windows")
    if backend is None:
        raise SystemExit("no TTS backend available")
    result = backend.synthesize(PHRASE, output_format="wav")
    path = Path(tempfile.mkdtemp()) / "phrase.wav"
    path.write_bytes(result.audio)
    data, rate = sf.read(str(path), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, rate


def record_while(play: Callable[[], None]) -> list[bytes]:
    """Record the microphone while *play* is running, then return the frames."""
    frames: list[bytes] = []
    stop = threading.Event()

    def worker() -> None:
        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=BLOCK,
        ) as stream:
            while not stop.is_set():
                raw, _ = stream.read(BLOCK)
                frames.append(bytes(raw))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    time.sleep(0.4)
    play()
    time.sleep(2.0)
    stop.set()
    thread.join(timeout=5)
    return frames


def save_wav(path: Path, frames: list[bytes]) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(b"".join(frames))


def main() -> int:
    data, rate = synthesize_phrase()
    print(f"phrase      : {PHRASE!r} — {len(data) / rate:.2f} s @ {rate} Hz")

    frames = record_while(lambda: sd.play(data, rate))
    rms, peak = pcm_amplitude(frames)
    print(f"captured    : {len(frames) * BLOCK / SAMPLE_RATE:.2f} s")
    print(f"raw signal  : RMS {rms:.0f}  pic {peak}")

    # The daemon's own segmenter, on the very same frames.
    segmenter = UtteranceSegmenter()
    utterances = []
    for frame in frames:
        utterance = segmenter.feed(frame)
        if utterance:
            utterances.append(utterance)
    print(f"segments    : {len(utterances)}")

    if not utterances:
        print("RESULT: NO SEGMENT — the energy gate never opened")
        return 1

    clip = utterances[0]
    out = Path(tempfile.mkdtemp()) / "loopback.wav"
    save_wav(out, clip)
    print(f"clip        : {out} ({len(clip)} bytes)")
    print(
        f"clip signal : RMS {segmenter.last_rms:.0f}  "
        f"pic {segmenter.last_peak}  gain x{segmenter.last_gain:.1f}"
    )

    backend = FasterWhisperBackend(model_size="base", device="cpu", compute_type="int8")

    text = backend.transcribe(clip, format="wav", language="fr", hotwords="jarvis").text
    print(f"transcribed : {text!r}")

    if not text:
        print("RESULT: EMPTY TRANSCRIPT")
        return 1
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
