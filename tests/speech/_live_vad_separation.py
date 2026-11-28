"""Where does the silence filter separate speech from room noise?

The daemon normalises every clip before the transcription, so both the
speech and the noise reach the filter at the same amplitude. This script
measures the speech probability of both, on the very same path, to check
where a threshold can be drawn.
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from faster_whisper.vad import get_vad_model  # noqa: E402

from openjarvis.speech._tts_discovery import get_tts_backend  # noqa: E402
from openjarvis.speech.wake_word import normalize_frames  # noqa: E402

SAMPLE_RATE = 16000
BLOCK = 1024


def probabilities(audio: np.ndarray) -> np.ndarray:
    model = get_vad_model()
    padded = np.pad(audio, (0, 512 - audio.shape[0] % 512))
    return model(padded)


def summarize(label: str, audio: np.ndarray) -> None:
    probs = probabilities(audio)
    rms = float(np.sqrt(np.mean(audio**2)))
    print(f"{label}")
    print(f"  rms {rms:.4f}")
    print(f"  max {float(np.max(probs)):.3f}  mean {float(np.mean(probs)):.3f}")
    print(f"  {np.round(probs, 3).tolist()}")


def attenuate_to(audio: np.ndarray, target_rms: float) -> np.ndarray:
    rms = float(np.sqrt(np.mean(audio**2)))
    if rms == 0:
        return audio
    return audio * (target_rms / rms)


def main() -> None:
    # 1. A clean synthetic phrase, brought down to the microphone level.
    backend = get_tts_backend("windows")
    result = backend.synthesize("OK Jarvis", output_format="wav")
    path = Path(tempfile.mkdtemp()) / "phrase.wav"
    path.write_bytes(result.audio)

    import soundfile as sf

    clean, _ = sf.read(str(path), dtype="float32")
    if clean.ndim > 1:
        clean = clean.mean(axis=1)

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
    time.sleep(6.0)
    stop.set()
    thread.join()

    noise = np.frombuffer(b"".join(frames), dtype=np.int16).astype(np.float32) / 32768
    print(f"room noise rms {float(np.sqrt(np.mean(noise**2))):.5f}")

    # 2. The noise, normalised the way the daemon normalises it.
    import array

    pcm = array.array("h")
    pcm.frombytes(b"".join(frames))
    normalised, gain = normalize_frames([pcm.tobytes()])
    scaled = np.frombuffer(normalised[0], dtype=np.int16).astype(np.float32) / 32768
    print(f"noise normalised with a gain of x{gain:.1f}")
    summarize("room noise, normalised", scaled)

    # 3. The phrase, attenuated to the microphone level then normalised.
    quiet = attenuate_to(clean, float(np.sqrt(np.mean(noise**2))) * 8)
    pcm = array.array("h")
    pcm.frombytes((quiet * 32767).astype(np.int16).tobytes())
    normalised, gain = normalize_frames([pcm.tobytes()])
    scaled = np.frombuffer(normalised[0], dtype=np.int16).astype(np.float32) / 32768
    print(f"phrase normalised with a gain of x{gain:.1f}")
    summarize("speech, weak and normalised", scaled)


if __name__ == "__main__":
    main()
