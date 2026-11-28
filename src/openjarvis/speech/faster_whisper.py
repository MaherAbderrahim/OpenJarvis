"""Faster-Whisper speech-to-text backend (local, CTranslate2-based)."""

from __future__ import annotations

import logging
import os
import tempfile
from inspect import signature
from typing import List, Optional

from openjarvis.core.registry import SpeechRegistry
from openjarvis.speech._stubs import Segment, SpeechBackend, TranscriptionResult

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None  # type: ignore[assignment, misc]

try:
    import ctranslate2
except ImportError:
    ctranslate2 = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# Silero VAD settings used when a vocabulary hint is supplied.
#
# The library defaults are too strict for a laptop microphone: the speech
# threshold of 0.5 is never reached by a quiet recording, and the default
# 2 second silence window discards every clip shorter than that — which is
# exactly what a wake word is. These values accept short utterances and
# keep a comfortable margin around the speech.
_VAD_PARAMETERS = {
    "threshold": 0.15,
    "min_speech_duration_ms": 100,
    "min_silence_duration_ms": 200,
    "speech_pad_ms": 300,
}

# Guards against the hallucinations Whisper produces on a clip that holds
# nothing but noise. They are the same values the library uses when it
# drops a segment on its own.
_NO_SPEECH_PROB = 0.6
_LOG_PROB_THRESHOLD = -0.6


def _plausible_segments(segments: list) -> list:
    """Drop the segments the model itself considers to be non-speech."""
    kept = []
    for segment in segments:
        no_speech = getattr(segment, "no_speech_prob", None)
        if no_speech is None:
            kept.append(segment)
            continue
        if no_speech <= _NO_SPEECH_PROB:
            kept.append(segment)
            continue
        logprob = getattr(segment, "avg_logprob", None)
        if logprob is not None and logprob > _LOG_PROB_THRESHOLD:
            kept.append(segment)
    return kept


@SpeechRegistry.register("faster-whisper")
class FasterWhisperBackend(SpeechBackend):
    """Local speech-to-text using Faster-Whisper (CTranslate2)."""

    backend_id = "faster-whisper"
    supports_hotwords = True

    def __init__(
        self,
        model_size: str = "base",
        device: str = "auto",
        compute_type: str = "float16",
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model: Optional[WhisperModel] = None
        self._last_error: Optional[str] = None

    def _resolve_compute_type(self) -> str:
        """Pick a CTranslate2 compute type supported by the configured device."""
        if ctranslate2 is None:
            return self._compute_type

        try:
            supported = set(ctranslate2.get_supported_compute_types(self._device))
        except Exception as exc:
            logger.debug(
                "Could not inspect CTranslate2 compute types for %s: %s",
                self._device,
                exc,
            )
            return self._compute_type

        if self._compute_type in supported:
            return self._compute_type

        preferences = (
            ("int8", "float32", "int8_float32", "int16")
            if self._compute_type == "float16"
            else ("float32", "int8", "int8_float32", "int16")
        )
        fallback = next((value for value in preferences if value in supported), None)
        if fallback is None:
            return self._compute_type

        logger.warning(
            "CTranslate2 compute_type=%r is not supported on device=%r; "
            "using %r instead",
            self._compute_type,
            self._device,
            fallback,
        )
        return fallback

    def _ensure_model(self) -> WhisperModel:
        """Lazy-load the Whisper model on first use."""
        if self._model is None:
            if WhisperModel is None:
                self._last_error = (
                    "faster-whisper is not installed. "
                    "Install with: uv sync --extra desktop"
                )
                raise ImportError(self._last_error)
            compute_type = self._resolve_compute_type()
            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type=compute_type,
            )
        self._last_error = None
        return self._model

    def _run_model(
        self,
        model: WhisperModel,
        path: str,
        kwargs: dict,
    ) -> tuple[str, list, object]:
        """Transcribe *path* and return (text, segments, info)."""
        segments_iter, info = model.transcribe(path, **kwargs)
        segments_list = list(segments_iter)
        text = "".join(seg.text for seg in segments_list).strip()
        return text, segments_list, info

    def transcribe(
        self,
        audio: bytes,
        *,
        format: str = "wav",
        language: Optional[str] = None,
        hotwords: Optional[str] = None,
    ) -> TranscriptionResult:
        """Transcribe audio bytes using Faster-Whisper."""
        try:
            model = self._ensure_model()

            # Write audio to a temp file (faster-whisper needs a file path).
            # delete=False + manual unlink: on Windows an open
            # NamedTemporaryFile holds an exclusive handle, so PyAV's reopen
            # of tmp.name inside model.transcribe() fails with EACCES.
            suffix = f".{format}" if not format.startswith(".") else format
            tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            try:
                with tmp:
                    tmp.write(audio)

                kwargs: dict = {}
                if language:
                    kwargs["language"] = language
                # Older supported Faster-Whisper releases lack this keyword.
                use_hotwords = bool(hotwords) and (
                    "hotwords" in signature(model.transcribe).parameters
                )

                if use_hotwords:
                    # A vocabulary hint fixes names Whisper otherwise
                    # mishears ("Jarvis" -> "Charis", "Service"). On its own
                    # it can make the model "hear" the hinted word in noise,
                    # so it always comes with the VAD filter (#1301).
                    kwargs["hotwords"] = hotwords
                    vad_kwargs = dict(kwargs)
                    vad_kwargs["vad_filter"] = True
                    vad_kwargs["vad_parameters"] = dict(_VAD_PARAMETERS)
                    text, segments_list, info = self._run_model(
                        model, tmp.name, vad_kwargs
                    )
                    if not text:
                        # The silence filter threw the whole utterance away.
                        # The clip comes from an energy gate, so it holds
                        # speech: transcribe it raw instead of losing it.
                        logger.info(
                            "Silence filter discarded the whole clip; "
                            "retrying without it"
                        )
                        raw_kwargs = dict(kwargs)
                        raw_kwargs["no_speech_threshold"] = None
                        text, segments_list, info = self._run_model(
                            model, tmp.name, raw_kwargs
                        )
                        if text:
                            # The filter is off, so the model may invent a
                            # sentence out of the background noise. Its own
                            # confidence says which segments are real.
                            kept = _plausible_segments(segments_list)
                            if len(kept) != len(segments_list):
                                segments_list = kept
                                text = "".join(
                                    seg.text for seg in segments_list
                                ).strip()
                else:
                    text, segments_list, info = self._run_model(model, tmp.name, kwargs)
            finally:
                try:
                    os.unlink(tmp.name)
                except OSError as unlink_exc:
                    logger.debug(
                        "Could not remove temp audio file %s: %s",
                        tmp.name,
                        unlink_exc,
                    )
        except Exception as exc:
            self._last_error = str(exc)
            raise

        # Build result
        segments = [
            Segment(
                text=seg.text.strip(),
                start=seg.start,
                end=seg.end,
                confidence=None,
            )
            for seg in segments_list
        ]

        self._last_error = None
        return TranscriptionResult(
            text=text,
            language=getattr(info, "language", None),
            confidence=getattr(info, "language_probability", None),
            duration_seconds=getattr(info, "duration", 0.0),
            segments=segments,
        )

    def health(self) -> bool:
        """Check if model is loaded or loadable."""
        try:
            self._ensure_model()
            return True
        except Exception as exc:
            self._last_error = str(exc)
            logger.debug("Faster-Whisper health check failed: %s", exc)
            return False

    def last_error(self) -> Optional[str]:
        """Return the last model load or transcription error, if any."""
        return self._last_error

    def supported_formats(self) -> List[str]:
        """Supported audio formats (same as ffmpeg/Whisper)."""
        return ["wav", "mp3", "m4a", "ogg", "flac", "webm"]
