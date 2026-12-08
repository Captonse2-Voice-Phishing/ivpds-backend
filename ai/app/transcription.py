"""Ghép các tầng đầu của pipeline: Audio -> FFmpeg -> (phát hiện ngôn ngữ) -> Whisper -> Transcript."""

import logging
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

from app.audio import AudioProcessor
from app.config import Settings
from app.errors import ApiError
from app.language import (LanguageDecision, UncertainReason, WhisperLanguageDetector, default_choice, fallback,
                          user_choice)
from app.schemas import AudioMetadata, ProcessingTime, TranscriptionResponse, TranscriptSegment
from app.stt import Transcriber

if TYPE_CHECKING:
    import numpy as np

log = logging.getLogger(__name__)


class TranscriptionService:
    """Nhận một file audio tải lên và trả về transcript (tiếng Việt hoặc tiếng Anh).

    Mỗi ngôn ngữ có bộ nhận dạng riêng: tiếng Việt dùng PhoWhisper, tiếng Anh dùng Whisper gốc. Bộ nhận dạng của
    một ngôn ngữ không nạp được thì chỉ ngôn ngữ đó trả lỗi 503; ngôn ngữ kia vẫn chạy bình thường.
    """

    def __init__(self, settings: Settings, transcriber: Transcriber | None, transcriber_en: Transcriber | None = None,
                 detector: WhisperLanguageDetector | None = None) -> None:
        self._max_bytes = settings.max_audio_bytes
        self._audio = AudioProcessor(settings.audio_processing_timeout_seconds, settings.max_audio_seconds)
        self._enabled = settings.enabled_languages
        # None nghĩa là model chưa nạp được; khi đó mọi yêu cầu nhận dạng ngôn ngữ đó bị từ chối với lỗi 503.
        self.transcribers: dict[str, Transcriber | None] = {"vi": transcriber, "en": transcriber_en}
        # Model phát hiện ngôn ngữ; None thì language=auto luôn dùng tiếng Việt và yêu cầu người dùng xác nhận.
        self.detector = detector
        # Nạp model khi có yêu cầu đầu tiên (AI_STT_LAZY_LOAD_EN). Mỗi ngôn ngữ chỉ thử nạp một lần.
        self._loaders: dict[str, Callable[[], Transcriber]] = {}
        self._detector_loader: Callable[[], WhisperLanguageDetector] | None = None
        self._load_lock = threading.Lock()
        # Giới hạn số lượt nhận dạng chạy cùng lúc (mọi ngôn ngữ cộng lại); các request khác xếp hàng chờ.
        self._slots = threading.Semaphore(settings.max_concurrent_transcriptions)

    @property
    def transcriber(self) -> Transcriber | None:
        """Bộ nhận dạng tiếng Việt (giữ tên cũ cho các phần code chỉ biết tiếng Việt)."""
        return self.transcribers["vi"]

    @transcriber.setter
    def transcriber(self, value: Transcriber | None) -> None:
        self.transcribers["vi"] = value

    def enabled(self, language: str) -> bool:
        return language in self._enabled

    def load_lazily(self, language: str, loader: Callable[[], Transcriber]) -> None:
        """Hẹn nạp bộ nhận dạng của ``language`` khi có yêu cầu đầu tiên."""
        self._loaders[language] = loader

    def load_detector_lazily(self, loader: Callable[[], WhisperLanguageDetector]) -> None:
        """Hẹn nạp model phát hiện ngôn ngữ khi có yêu cầu language=auto đầu tiên."""
        self._detector_loader = loader

    @property
    def detector_status(self) -> str:
        """READY, NOT_LOADED (hẹn nạp khi cần) hoặc UNAVAILABLE."""
        if self.detector is not None:
            return "READY"
        return "NOT_LOADED" if self._detector_loader is not None else "UNAVAILABLE"

    def _ensure_detector(self) -> None:
        if self.detector is None and self._detector_loader is not None:
            with self._load_lock:
                loader, self._detector_loader = self._detector_loader, None
                if loader is not None:
                    try:
                        self.detector = loader()
                    except Exception:
                        log.exception("Could not load the language detection model")

    def status(self, language: str) -> str:
        """READY, NOT_LOADED (hẹn nạp khi cần), DISABLED (tắt trong cấu hình) hoặc UNAVAILABLE."""
        if not self.enabled(language):
            return "DISABLED"
        if self.transcribers.get(language) is not None:
            return "READY"
        return "NOT_LOADED" if language in self._loaders else "UNAVAILABLE"

    def transcriber_for(self, language: str) -> Transcriber:
        """Bộ nhận dạng của ngôn ngữ, nạp nếu đang hẹn nạp; không có thì lỗi 503."""
        if not self.enabled(language):
            raise ApiError(503, "STT_UNAVAILABLE", f"Speech-to-text for language '{language}' is not enabled.")
        if self.transcribers.get(language) is None and language in self._loaders:
            with self._load_lock:
                loader = self._loaders.pop(language, None)
                if loader is not None:
                    try:
                        log.info("Loading the speech-to-text model for %s on first use", language)
                        self.transcribers[language] = loader()
                    except Exception:
                        log.exception("Could not load the speech-to-text model for %s", language)
        transcriber = self.transcribers.get(language)
        if transcriber is None:
            message = ("The speech-to-text model is not available." if language == "vi"
                       else f"The speech-to-text model for language '{language}' is not available.")
            raise ApiError(503, "STT_UNAVAILABLE", message)
        return transcriber

    def bound(self, language: str) -> "LanguageBoundTranscription":
        """Bộ nhận dạng câu nói cho chế độ trực tiếp, cố định một ngôn ngữ."""
        return LanguageBoundTranscription(self, language)

    def detect_file(self, wav_path: Path) -> LanguageDecision:
        """Đoán ngôn ngữ của file đã chuẩn hóa. Không đoán được thì dùng tiếng Việt và yêu cầu xác nhận."""
        self._ensure_detector()
        if self.detector is None:
            return fallback(UncertainReason.DETECTOR_UNAVAILABLE)
        try:
            with self._slots:
                return self.detector.detect_file(wav_path)
        except Exception:
            log.exception("Language detection failed")
            return fallback(UncertainReason.DETECTOR_FAILED)

    def detect_samples(self, samples: "np.ndarray") -> LanguageDecision:
        """Như ``detect_file`` nhưng với âm thanh trong bộ nhớ (float32, 16 kHz, mono)."""
        self._ensure_detector()
        if self.detector is None:
            return fallback(UncertainReason.DETECTOR_UNAVAILABLE)
        try:
            with self._slots:
                return self.detector.detect(samples)
        except Exception:
            log.exception("Language detection failed")
            return fallback(UncertainReason.DETECTOR_FAILED)

    def transcribe(self, upload: BinaryIO, language: str | None = None) -> TranscriptionResponse:
        """Chạy toàn bộ chuỗi xử lý cho một file audio.

        File được ghi vào một thư mục tạm riêng và bị xóa ngay khi xử lý xong, dù thành công hay lỗi.
        Mọi thất bại đều trả về lỗi rõ ràng; không bao giờ thay bằng một transcript giả.

        ``language``: ``vi`` hoặc ``en`` (bên gọi chọn), ``auto`` (tự phát hiện), hoặc None (không gửi: tiếng Việt như
        trước khi có hỗ trợ tiếng Anh).
        """
        if language == "auto":
            decision: LanguageDecision | None = None
            # Không ngôn ngữ nào nhận dạng được thì báo lỗi ngay, không xử lý audio vô ích.
            if not any(self.transcribers.get(lang) is not None or lang in self._loaders for lang in self._enabled):
                self.transcriber_for("vi")
        else:
            decision = default_choice() if language is None else user_choice(language)
            transcriber = self.transcriber_for(decision.language)

        with tempfile.TemporaryDirectory(prefix="ivpds-audio-") as workdir:
            # Tên file do server đặt; tên file của bên gọi không được dùng ở bất kỳ đâu.
            source = Path(workdir) / "input"
            normalized = Path(workdir) / "normalized.wav"
            self._save(upload, source)

            started = time.perf_counter()
            source_info = self._audio.probe(source)
            normalized_info = self._audio.normalize(source, normalized)
            audio_ms = _elapsed_ms(started)

            detection_ms = None
            if decision is None:
                started = time.perf_counter()
                decision = self.detect_file(normalized)
                detection_ms = _elapsed_ms(started)
                transcriber = self.transcriber_for(decision.language)

            with self._slots:
                started = time.perf_counter()
                try:
                    transcript = transcriber.transcribe(normalized)
                except Exception:
                    log.exception("Speech-to-text failed")
                    raise ApiError(500, "STT_FAILED", "Speech-to-text failed.") from None
                stt_ms = _elapsed_ms(started)

        return TranscriptionResponse(
            transcript=transcript.text,
            language=transcript.language,
            language_source=decision.source.value,
            detected_language=decision.detected_language,
            language_probability=decision.probability,
            language_confirmation_required=decision.confirmation_required,
            language_uncertain_reason=decision.reason.value if decision.reason else None,
            stt_model=transcriber.name,
            audio=AudioMetadata(
                container=source_info.container,
                codec=source_info.codec,
                sample_rate=source_info.sample_rate,
                channels=source_info.channels,
                # Thời lượng lấy từ file đã chuẩn hóa vì một số định dạng nguồn không ghi thời lượng.
                duration_seconds=round(normalized_info.duration_seconds, 3),
            ),
            segments=[TranscriptSegment(start=s.start, end=s.end, text=s.text) for s in transcript.segments],
            processing=ProcessingTime(audio_ms=audio_ms, speech_to_text_ms=stt_ms,
                                      language_detection_ms=detection_ms),
        )

    def transcribe_samples(self, samples: "np.ndarray", language: str = "vi") -> str:
        """Nhận dạng một câu nói của cuộc gọi trực tiếp và trả về văn bản (rỗng nếu không có lời nói).

        Dùng chung giới hạn số lượt nhận dạng với việc phân tích file, vì cả hai cùng dùng hết CPU.
        """
        transcriber = self.transcriber_for(language)
        with self._slots:
            return transcriber.transcribe_samples(samples).text

    def _save(self, upload: BinaryIO, target: Path) -> None:
        """Ghi file tải lên ra đĩa, dừng ngay khi vượt giới hạn kích thước."""
        written = 0
        with target.open("wb") as out:
            while chunk := upload.read(1024 * 1024):
                written += len(chunk)
                if written > self._max_bytes:
                    raise ApiError(413, "AUDIO_TOO_LARGE", f"Audio is larger than the {self._max_bytes} byte limit.")
                out.write(chunk)
        if written == 0:
            raise ApiError(422, "EMPTY_AUDIO", "The audio file is empty.")


class LanguageBoundTranscription:
    """Nhận dạng câu nói của một phiên trực tiếp bằng bộ nhận dạng của một ngôn ngữ cố định."""

    def __init__(self, service: TranscriptionService, language: str) -> None:
        self.service = service
        self.language = language

    @property
    def name(self) -> str:
        return self.service.transcriber_for(self.language).name

    def transcribe_samples(self, samples: "np.ndarray") -> str:
        return self.service.transcribe_samples(samples, self.language)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
