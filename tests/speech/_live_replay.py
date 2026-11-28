"""Live probe: replay what the microphone really produced.

The daemon's log holds the real transcriptions of the user's voice. This
script feeds them back to the daemon — microphone and models replaced by
stubs — and prints what the daemon does with them.

It is a diagnostic tool, not a unit test: the file name starts with an
underscore so pytest ignores it.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from openjarvis.speech.wake_word import (  # noqa: E402
    WakeConfig,
    WakeState,
    WakeWordDaemon,
    strip_leading_wake,
)

WAKE_WORDS = ["jarvis", "mongol"]

# Taken from ~/.openjarvis/wake.log, the user's own voice.
REAL_TRANSCRIPTS = [
    "OK mongol",
    "Est-ce que tu peux me dire de qui appartient mon dernier mail ? Ok mongol",
    "Ok mon gole",
    "Est-ce que tu peux me dire de qui est mon dernier mail ? Ok mon gole.",
]


class _Daemon(WakeWordDaemon):
    """Daemon with the microphone and the models replaced by stubs."""

    def __init__(self, **kwargs):
        kwargs.setdefault("speak", False)
        kwargs.setdefault("execute", False)
        super().__init__(WakeConfig(**kwargs))
        self.events = []
        self.executed = []

    def _prepare_backends(self) -> None:  # pragma: no cover - stub
        self._stt = object()

    def _emit(self, event):
        self.events.append(event)

    def _speak(self, text):  # pragma: no cover - stub
        self.events.append(("spoken", text))

    def _execute(self, command):
        self.executed.append(command)
        self._state = WakeState.IDLE


def main() -> int:
    print("--- the wake phrase on its own ---")
    daemon = _Daemon(wake_token="jarvis", wake_words=WAKE_WORDS)
    daemon._handle_text("OK mongol")
    print(f"state       : {daemon.state.value}")
    print(f"spoken      : {[e for e in daemon.events if isinstance(e, tuple)]}")

    for transcript in REAL_TRANSCRIPTS[1:]:
        print()
        print(f"--- {transcript!r} ---")
        daemon = _Daemon(wake_token="jarvis", wake_words=WAKE_WORDS)
        daemon._handle_text(transcript)
        print(f"state       : {daemon.state.value}")
        print(f"events      : {[e.kind for e in daemon.events if hasattr(e, 'kind')]}")
        print(f"command     : {daemon.executed or daemon._command}")

    print()
    print("--- the wake phrase opening the sentence ---")
    for text in (
        "Ok mongol, envoie un mail à moi-même",
        "Ok mon gole, envoie un mail à moi-même.",
    ):
        rest = strip_leading_wake(text, WAKE_WORDS)
        print(f"{text!r} -> {rest!r}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
