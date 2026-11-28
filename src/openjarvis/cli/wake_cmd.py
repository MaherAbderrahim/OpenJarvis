"""``jarvis wake`` — the always-on « OK Jarvis » voice daemon."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from pathlib import Path

import click
from rich.console import Console

from openjarvis.core.config import DEFAULT_CONFIG_DIR

logger = logging.getLogger(__name__)

_PID_FILE = Path(DEFAULT_CONFIG_DIR) / "wake.pid"
_LOG_FILE = Path(DEFAULT_CONFIG_DIR) / "wake.log"


def _configure_logging(log_path: Path) -> None:
    """Send the daemon's log to *log_path* (and keep INFO on stderr)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter("%(levelname)-7s %(message)s"))
    root.addHandler(console)


def _pid_alive(pid: int) -> bool:
    """Whether a process with this PID is running."""
    if pid <= 0:
        return False
    try:
        import psutil  # type: ignore
    except ImportError:
        psutil = None  # type: ignore
    if psutil is not None:
        return psutil.pid_exists(pid)
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _read_pid() -> int:
    try:
        return int(_PID_FILE.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


@click.command("wake")
@click.option(
    "--wake-word",
    default="jarvis",
    show_default=True,
    help="Token that wakes Jarvis up (the word inside « OK Jarvis »).",
)
@click.option(
    "--timeout",
    default=300.0,
    show_default=True,
    type=float,
    help="Seconds of silence after which a pending command is dropped.",
)
@click.option(
    "--silence",
    default=1.3,
    show_default=True,
    type=float,
    help="Seconds of silence that close an utterance.",
)
@click.option(
    "--no-exec",
    is_flag=True,
    help="Transcribe only: never run the agent.",
)
@click.option(
    "--no-speak",
    is_flag=True,
    help="Never play the answers aloud.",
)
@click.option(
    "--language",
    default="",
    help="Force the transcription language (e.g. 'fr'). Auto by default.",
)
@click.option(
    "--energy",
    default=300.0,
    show_default=True,
    type=float,
    help="RMS threshold above which the microphone picks up speech.",
)
@click.option(
    "--log-file",
    default=str(_LOG_FILE),
    show_default=True,
    help="Where the daemon writes its log.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Start even if another daemon seems to be running.",
)
def wake(
    wake_word: str,
    timeout: float,
    silence: float,
    no_exec: bool,
    no_speak: bool,
    language: str,
    energy: float,
    log_file: str,
    force: bool,
) -> None:
    """Listen for « OK Jarvis » and run the spoken commands."""
    console = Console()

    if not force:
        running = _read_pid()
        if running and _pid_alive(running):
            console.print(
                f"[red]La veille vocale est déjà active (PID {running}).[/red]"
            )
            raise SystemExit(1)

    _configure_logging(Path(log_file))
    logger.info("Wake daemon starting (wake word: %s)", wake_word)

    from openjarvis.speech.wake_word import WakeConfig, WakeEvent, WakeWordDaemon

    config = WakeConfig(
        wake_token=wake_word.strip().lower() or "jarvis",
        silence_seconds=silence,
        listen_timeout_seconds=timeout,
        execute=not no_exec,
        speak=not no_speak,
        language=language,
        energy_threshold=energy,
    )

    def report(event: WakeEvent) -> None:
        stamp = time.strftime("%H:%M:%S")
        if event.kind == "wake":
            console.print(f"[cyan]{stamp} — wake word détectée[/cyan]")
        elif event.kind == "command":
            console.print(f"[green]{stamp} — commande : {event.text}[/green]")
        elif event.kind == "answer":
            console.print(f"[green]{stamp} — réponse : {event.text}[/green]")
        elif event.kind == "timeout":
            console.print(f"[yellow]{stamp} — {event.detail}, veille refermée[/yellow]")
        elif event.kind == "error":
            console.print(f"[red]{stamp} — erreur : {event.detail}[/red]")

    daemon = WakeWordDaemon(config, on_event=report)

    def shutdown(signum, frame):  # noqa: ANN001 — signal handler signature
        logger.info("Wake daemon stopping (signal %s)", signum)
        daemon.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, shutdown)
        except (ValueError, OSError):
            pass

    _PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    _PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        console.print(
            f"[bold cyan]Veille vocale active[/bold cyan] — dites "
            f"« OK {config.wake_token} », puis votre commande, "
            f"puis « OK {config.wake_token} » pour l'envoyer."
        )
        daemon.run()
    finally:
        try:
            _PID_FILE.unlink()
        except OSError:
            pass
        logger.info("Wake daemon stopped")


__all__ = ["wake"]
