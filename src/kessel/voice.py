"""Voice input: record, transcribe on this computer, hand over the text."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Signal

from kessel.worker import AudioTranscriber

# Qt aborts if a thread is collected while it runs, even if its page is long gone.
_running: set[AudioTranscriber] = set()


class VoiceInput(QObject):
    """A microphone that is started and stopped with the same button."""

    changed = Signal()
    transcribed = Signal(str)
    record_failed = Signal(str)
    transcription_failed = Signal(str)

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._recorder: Any = None
        self._transcriber: AudioTranscriber | None = None

    @property
    def recording(self) -> bool:
        """Whether the microphone is on."""
        return self._recorder is not None and bool(self._recorder.is_recording)

    @property
    def transcribing(self) -> bool:
        """Whether a recording is being turned into text."""
        return self._transcriber is not None

    def toggle(self) -> None:
        """Start recording, or stop and transcribe."""
        try:
            if self._recorder is None:
                from kessel.audio import AudioRecorder

                self._recorder = AudioRecorder()
            if self._recorder.is_recording:
                self._transcribe(self._recorder.stop())
            else:
                self._recorder.start()
        except Exception as exc:
            self.record_failed.emit(str(exc))
        self.changed.emit()

    def _transcribe(self, samples: Any) -> None:
        self._transcriber = transcriber = AudioTranscriber(samples)
        _running.add(transcriber)
        transcriber.finished.connect(lambda: _running.discard(transcriber))
        self._transcriber.succeeded.connect(self.transcribed)
        self._transcriber.failed.connect(self.transcription_failed)
        self._transcriber.finished.connect(self._on_finished)
        self._transcriber.start()

    def _on_finished(self) -> None:
        self._transcriber = None
        self.changed.emit()
