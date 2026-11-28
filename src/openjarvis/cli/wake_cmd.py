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
    from openjarvis.security.credential_stripper import CredentialStripper

    log_path.parent.mkdir(parents=True, exist_ok=True)
    stripper = CredentialStripper()

    class _Sanitizing(logging.Formatter):
        """Formatter that redacts credentials from log messages."""

        def format(self, record: logging.LogRecord) -> str:
            return stripper.strip(super().format(record))

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(
        _Sanitizing("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter("%(levelname)-7s %(message)s"))
    root.addHandler(console)

    # The CLI lowers the "openjarvis" logger to WARNING, which silently
    # drops every message the daemon and the speech backends emit — the
    # wake word would then be impossible to diagnose.
    logging.getLogger("openjarvis").setLevel(logging.INFO)


def _running_daemon() -> tuple[bool, int]:
    """Whether a wake daemon is already running.

    The PID file records the PID *and* the daemon's creation time: after a
    reboot the operating system hands the same PID numbers out again, so a
    bare PID check would mistake an unrelated process (a service, say) for
    a live daemon and refuse to start.
    """
    from openjarvis.speech.wake_word import daemon_is_running

    alive, pid = daemon_is_running(_PID_FILE)
    return alive, pid or 0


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
    default="fr",
    show_default=True,
    help="Langue de transcription (fr, en, ...). 'auto' pour la detection auto.",
)
@click.option(
    "--energy",
    default=30.0,
    show_default=True,
    type=float,
    help="RMS seuil au-dessus duquel le micro capte la parole.",
)
@click.option(
    "--no-ack",
    is_flag=True,
    help="Ne pas annoncer la prise en charge de la commande.",
)
@click.option(
    "--also-wake",
    "also_wake",
    multiple=True,
    help=(
        "Autre mot qui reveille le daemon (repetable). "
        "Exemple : --also-wake mongol pour « OK mongol »."
    ),
)
@click.option(
    "--model",
    default="small",
    show_default=True,
    help=(
        "Taille du modele de transcription utilise par la veille "
        "(base, small, medium). 'auto' pour celui de la configuration."
    ),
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
    no_ack: bool,
    language: str,
    energy: float,
    also_wake: tuple,
    model: str,
    log_file: str,
    force: bool,
) -> None:
    """Listen for « OK Jarvis » and run the spoken commands."""
    console = Console()

    if not force:
        running, running_pid = _running_daemon()
        if running:
            console.print(
                f"[red]La veille vocale est déjà active (PID {running_pid}).[/red]"
            )
            raise SystemExit(1)
        # A stale file (from a reboot or a crash) must not block the start.
        try:
            _PID_FILE.unlink()
        except OSError:
            pass

    _configure_logging(Path(log_file))

    from openjarvis.core.config import load_config
    from openjarvis.speech.wake_word import (
        WakeConfig,
        WakeEvent,
        WakeWordDaemon,
        process_create_time,
        write_daemon_identity,
    )

    # The configuration file may name extra wake words; the command line
    # adds its own. Both are accepted.
    configured_words: list[str] = []
    try:
        configured = getattr(load_config().speech, "wake_words", "") or ""
        configured_words = [word for word in configured.split(",") if word.strip()]
    except Exception:  # noqa: BLE001 — the configuration is optional here
        configured_words = []

    words = [
        word for word in [*(configured_words or []), *also_wake] if str(word).strip()
    ]
    logger.info(
        "Wake daemon starting (wake words: %s)",
        ", ".join([wake_word, *words]) or wake_word,
    )

    config = WakeConfig(
        wake_token=wake_word.strip().lower() or "jarvis",
        wake_words=[str(word).strip().lower() for word in words],
        silence_seconds=silence,
        listen_timeout_seconds=timeout,
        execute=not no_exec,
        speak=not no_speak,
        acknowledge=not no_ack,
        # "auto" means "let Whisper decide"; on a short utterance its guess
        # is unreliable, and a French word read as English never matches the
        # wake word.
        language="" if language.strip().lower() == "auto" else language.strip(),
        energy_threshold=energy,
        model_size="" if model.strip().lower() == "auto" else model.strip(),
    )

    def report(event: WakeEvent) -> None:
        stamp = time.strftime("%H:%M:%S")
        logger.info("event %s %s %s", event.kind, event.text, event.detail)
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
    write_daemon_identity(_PID_FILE, os.getpid(), process_create_time(os.getpid()))
    try:
        phrases = " ou ".join(f"« OK {word} »" for word in config.tokens)
        console.print(
            f"[bold cyan]Veille vocale active[/bold cyan] — dites "
            f"{phrases}, puis votre commande, "
            f"puis {phrases} pour l'envoyer. "
            f"Vous pouvez aussi enchaîner : "
            f"« votre commande OK {config.tokens[0]} » part tout de suite."
        )
        daemon.run()
    finally:
        try:
            _PID_FILE.unlink()
        except OSError:
            pass
        logger.info("Wake daemon stopped")


__all__ = ["wake"]
