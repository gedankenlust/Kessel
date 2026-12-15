"""Microphone recording and local speech recognition with faster-whisper."""

from __future__ import annotations

import queue
import threading
from typing import Any

import numpy as np

from kessel.i18n import current_language

_WHISPER_MODEL = "base"
_SAMPLE_RATE = 16000  # Whisper expects 16 kHz mono.

_model: Any = None
_model_lock = threading.Lock()


def _get_whisper_model() -> Any:
    """Load the speech model; the first call downloads it from Hugging Face."""
    from faster_whisper import WhisperModel

    global _model
    with _model_lock:
        if _model is None:
            _model = WhisperModel(_WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model


class AudioRecorder:
    """Record from the default microphone into memory."""

    def __init__(self) -> None:
        self._blocks: queue.Queue[np.ndarray] = queue.Queue()
        self._stream: Any = None

    @property
    def is_recording(self) -> bool:
        """Whether a recording is in progress."""
        return self._stream is not None

    def _on_audio(self, indata: np.ndarray, frames: int, time: Any, status: Any) -> None:
        self._blocks.put(indata.copy())

    def start(self) -> None:
        """Start recording."""
        if self._stream is not None:
            return
        import sounddevice

        stream = sounddevice.InputStream(
            samplerate=_SAMPLE_RATE, channels=1, callback=self._on_audio, dtype="float32"
        )
        stream.start()
        self._stream = stream

    def stop(self) -> np.ndarray:
        """Stop recording and return the samples."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        blocks: list[np.ndarray] = []
        while not self._blocks.empty():
            blocks.append(self._blocks.get())
        if not blocks:
            return np.array([], dtype=np.float32)
        return np.concatenate(blocks, axis=0).flatten()


def transcribe_audio(samples: np.ndarray) -> str:
    """Convert recorded speech to text in the language of the interface."""
    if samples.size == 0:
        return ""
    segments, _ = _get_whisper_model().transcribe(samples, beam_size=5, language=current_language())
    return "".join(segment.text for segment in segments).strip()
