"""Audioaufnahme und Spracherkennung mittels faster-whisper."""

from __future__ import annotations

import queue
import sys
import threading
from typing import Any

import numpy as np

try:
    import sounddevice as sd
except ImportError:
    sd = None

from faster_whisper import WhisperModel

_model: WhisperModel | None = None
_model_lock = threading.Lock()


def _get_whisper_model() -> WhisperModel:
    global _model
    with _model_lock:
        if _model is None:
            # Lade kleines lokales Modell (CPU-basiert auf Mac standardmäßig gut genug)
            _model = WhisperModel("tiny", device="cpu", compute_type="int8")
    return _model


class AudioRecorder:
    """Nimmt Audio vom Mikrofon auf und gibt die Audiodaten als Numpy Array zurück."""

    def __init__(self, sample_rate: int = 16000) -> None:
        if sd is None:
            raise RuntimeError("Das Modul 'sounddevice' ist nicht verfügbar.")

        self.sample_rate = sample_rate
        self.q: queue.Queue[np.ndarray] = queue.Queue()
        self.stream: sd.InputStream | None = None
        self._is_recording = False

    def _callback(self, indata: np.ndarray, frames: int, time: Any, status: Any) -> None:
        if status:
            print(status, file=sys.stderr)
        self.q.put(indata.copy())

    def start(self) -> None:
        if self._is_recording:
            return
        self._is_recording = True
        # faster-whisper erwartet 16kHz, mono
        self.stream = sd.InputStream(
            samplerate=self.sample_rate, channels=1, callback=self._callback, dtype="float32"
        )
        self.stream.start()

    def stop(self) -> np.ndarray:
        if not self._is_recording or self.stream is None:
            return np.array([], dtype=np.float32)

        self.stream.stop()
        self.stream.close()
        self._is_recording = False

        audio_chunks: list[np.ndarray] = []
        while not self.q.empty():
            audio_chunks.append(self.q.get())

        if not audio_chunks:
            return np.array([], dtype=np.float32)

        return np.concatenate(audio_chunks, axis=0).flatten()


def transcribe_audio(audio_data: np.ndarray) -> str:
    """Wandelt Audiodaten in Text um."""
    if len(audio_data) == 0:
        return ""

    model = _get_whisper_model()
    # transcribe erwartet ein 1D float32 numpy array
    segments, info = model.transcribe(audio_data, beam_size=5, language="de")

    text = "".join(segment.text for segment in segments)
    return text.strip()
