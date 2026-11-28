"""Live integration test of the « OK Jarvis » loop.

Real Whisper transcription, real agent execution, real TTS backend — only
the microphone is replaced by synthesized audio.
"""

from __future__ import annotations

import sys
import threading
import time

from openjarvis.speech.wake_word import WakeConfig, WakeEvent, WakeWordDaemon
from openjarvis.speech.windows_tts import WindowsOneCoreTTSBackend

PHRASES = [
    "OK Jarvis",
    "Quelle heure est-il et quel est mon prochain rendez-vous ?",
    "OK Jarvis",
]


def main() -> int:
    tts = WindowsOneCoreTTSBackend()
    clips = [tts.synthesize(p, voice_id="Microsoft Paul").audio for p in PHRASES]
    print(f"prepared {len(clips)} clips")

    events: list[WakeEvent] = []
    daemon = WakeWordDaemon(
        WakeConfig(execute=True, speak=False, listen_timeout_seconds=120.0),
        on_event=events.append,
    )
    daemon._prepare_backends()
    print("backends ready:", type(daemon._stt).__name__, type(daemon._tts).__name__)

    done = threading.Event()

    def feed() -> None:
        for clip in clips:
            time.sleep(0.3)
            daemon._utterances.put(clip)
        done.set()

    threading.Thread(target=feed, daemon=True).start()

    def watch() -> None:
        deadline = time.time() + 180
        while time.time() < deadline:
            time.sleep(1)
            kinds = [e.kind for e in events]
            if "answer" in kinds:
                break
        daemon.stop()
        done.set()

    threading.Thread(target=watch, daemon=True).start()
    daemon.run()

    print("--- events ---")
    for event in events:
        print(f"  {event.kind:8} | {event.text[:120]!r} {event.detail}")

    kinds = [e.kind for e in events]
    ok = "wake" in kinds and "command" in kinds and "answer" in kinds
    command = next((e.text for e in events if e.kind == "command"), "")
    answer = next((e.text for e in events if e.kind == "answer"), "")
    print("RESULT:", "OK" if ok else "FAILED")
    print("command:", command)
    print("answer:", answer[:300])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
