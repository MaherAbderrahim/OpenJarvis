"""Ad-hoc diagnostic: per-block microphone RMS while the phrase plays."""

from __future__ import annotations

import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

import sounddevice as sd
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openjarvis.speech._tts_discovery import get_tts_backend  # noqa: E402


def rms(frame: bytes) -> float:
    count = len(frame) // 2
    if count == 0:
        return 0.0
    shorts = struct.unpack(f"{count}h", frame[: count * 2])
    return (sum(s * s for s in shorts) / count) ** 0.5


def main() -> None:
    backend = get_tts_backend("windows")
    result = backend.synthesize("OK Jarvis", output_format="wav")
    path = Path(tempfile.mkdtemp()) / "p.wav"
    path.write_bytes(result.audio)
    data, rate = sf.read(str(path), dtype="float32")
    print("phrase", data.shape, rate)

    frames: list[bytes] = []
    stop = threading.Event()

    def worker() -> None:
        with sd.RawInputStream(
            samplerate=16000, channels=1, dtype="int16", blocksize=1024
        ) as stream:
            while not stop.is_set():
                raw, _ = stream.read(1024)
                frames.append(bytes(raw))

    thread = threading.Thread(target=worker)
    thread.start()
    time.sleep(0.5)
    sd.play(data, rate)
    time.sleep(2.5)
    stop.set()
    thread.join()

    print("blocks:", len(frames))
    print(" ".join(f"{i * 0.064:.2f}:{rms(f):.0f}" for i, f in enumerate(frames)))


if __name__ == "__main__":
    main()
