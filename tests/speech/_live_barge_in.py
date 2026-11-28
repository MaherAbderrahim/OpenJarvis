"""Live check: « OK Jarvis » cuts the answer short.

The daemon speaks a long answer with the configured voice, then a wake
word arrives: the playback has to stop within a fraction of a second.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openjarvis.speech.wake_word import WakeConfig, WakeWordDaemon  # noqa: E402

LONG_ANSWER = (
    "Voici le détail complet de votre demande. "
    "Premier élément : la liste des messages non lus de votre boîte mail. "
    "Deuxième élément : le rendez-vous de demain matin. "
    "Troisième élément : les fichiers partagés dans votre Drive. "
    "Et pour finir, quelques précisions supplémentaires sur chaque point."
)


def main() -> int:
    daemon = WakeWordDaemon(WakeConfig(speak=True, execute=False))
    daemon._speak(LONG_ANSWER)

    # Wait for the playback to actually start: the synthesis itself cannot
    # be interrupted, so cancelling before it ends proves nothing.
    deadline = time.monotonic() + 30
    while daemon._player._stream is None and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.5)

    if daemon._player._stream is None:
        print("FAIL: the daemon never started playing")
        return 1

    start = time.monotonic()
    playing = daemon._player._thread
    daemon._handle_text("OK Jarvis")
    elapsed = time.monotonic() - start

    alive = playing is not None and playing.is_alive()
    if alive:
        print(f"FAIL: the playback thread is still running after {elapsed:.2f} s")
        return 1
    print(f"OK: the answer stopped {elapsed * 1000:.0f} ms after the wake word")
    print(f"    state: {daemon.state.value}")
    daemon._player.cancel()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
