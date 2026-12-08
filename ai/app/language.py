"""Ngôn ngữ của cuộc gọi: tự phát hiện (vi/en) và chọn bộ xử lý theo ngôn ngữ.

Quyết định D1 trong docs/PLAN_ENGLISH_SUPPORT.md:

* Khi upload, mặc định hệ thống tự phát hiện ngôn ngữ; người dùng có thể chọn tay để ghi đè.
* Phát hiện bằng một model Whisper đa ngôn ngữ nhỏ (``base``): lấy tối đa 3 đoạn lời nói 30 s rải đều cuộc gọi,
  mỗi đoạn cho một phiếu (ngôn ngữ + xác suất). Mọi phiếu cùng một ngôn ngữ được hỗ trợ và xác suất trung bình
  không dưới ngưỡng thì nhận kết quả (``AUTO``). Ngược lại kết quả là không chắc chắn: dùng tiếng Việt
  (``FALLBACK``) và đánh dấu để người dùng xác nhận.
* Không dùng PhoWhisper hay distil-large-v3 để phát hiện: một model chỉ học tiếng Việt, model kia chỉ học tiếng Anh.

Các ngưỡng ở đây là tạm thời; chúng được chốt bằng số đo thật ở bước E2.
"""

import logging
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

SUPPORTED_LANGUAGES = ("vi", "en")
DEFAULT_LANGUAGE = "vi"
SAMPLE_RATE = 16_000
# Ít hơn chừng này giây lời nói thì không đủ để đoán ngôn ngữ.
MIN_SPEECH_SECONDS = 1.0


class LanguageSource(StrEnum):
    """Ngôn ngữ dùng để phân tích đến từ đâu."""

    USER = "USER"  # bên gọi chọn rõ vi hoặc en
    DEFAULT = "DEFAULT"  # bên gọi không gửi ngôn ngữ: giữ hành vi cũ, tiếng Việt
    AUTO = "AUTO"  # tự phát hiện, đủ chắc chắn
    FALLBACK = "FALLBACK"  # tự phát hiện nhưng không chắc chắn (hoặc không phát hiện được): dùng tiếng Việt


class UncertainReason(StrEnum):
    """Vì sao kết quả tự phát hiện không được dùng."""

    NO_SPEECH = "NO_SPEECH"
    LOW_PROBABILITY = "LOW_PROBABILITY"
    WINDOWS_DISAGREE = "WINDOWS_DISAGREE"
    UNSUPPORTED_LANGUAGE = "UNSUPPORTED_LANGUAGE"
    DETECTOR_UNAVAILABLE = "DETECTOR_UNAVAILABLE"
    DETECTOR_FAILED = "DETECTOR_FAILED"


@dataclass(frozen=True)
class WindowVote:
    """Phiếu của một đoạn lời nói: ngôn ngữ model đoán và xác suất của nó."""

    start_seconds: float
    language: str
    probability: float


@dataclass(frozen=True)
class LanguageDecision:
    """Ngôn ngữ được dùng để nhận dạng và phân tích, kèm căn cứ."""

    language: str
    source: LanguageSource
    # Ngôn ngữ model phát hiện đoán (có thể ngoài vi/en); None nếu không chạy phát hiện.
    detected_language: str | None = None
    # Xác suất trung bình của ngôn ngữ đó trên các phiếu bầu cho nó.
    probability: float | None = None
    # True khi người dùng nên xác nhận lại ngôn ngữ (kết quả tự phát hiện không chắc chắn).
    confirmation_required: bool = False
    reason: UncertainReason | None = None
    votes: tuple[WindowVote, ...] = ()


def user_choice(language: str) -> LanguageDecision:
    """Bên gọi chọn rõ ngôn ngữ."""
    return LanguageDecision(language=language, source=LanguageSource.USER)


def default_choice() -> LanguageDecision:
    """Bên gọi không gửi ngôn ngữ: tiếng Việt như trước khi có hỗ trợ tiếng Anh."""
    return LanguageDecision(language=DEFAULT_LANGUAGE, source=LanguageSource.DEFAULT)


def fallback(reason: UncertainReason) -> LanguageDecision:
    """Không phát hiện được ngôn ngữ: dùng tiếng Việt và yêu cầu người dùng xác nhận."""
    return LanguageDecision(language=DEFAULT_LANGUAGE, source=LanguageSource.FALLBACK, confirmation_required=True,
                            reason=reason)


def decide(votes: list[WindowVote], threshold: float) -> LanguageDecision:
    """Gộp các phiếu thành một quyết định (hàm thuần, không cần model)."""
    if not votes:
        return fallback(UncertainReason.NO_SPEECH)
    counts = Counter(vote.language for vote in votes)
    # Ngôn ngữ nhiều phiếu nhất; hòa thì lấy ngôn ngữ có tổng xác suất cao hơn.
    top = max(counts, key=lambda lang: (counts[lang], sum(v.probability for v in votes if v.language == lang)))
    probability = round(sum(v.probability for v in votes if v.language == top) / counts[top], 4)
    reason = None
    if len(counts) > 1:
        reason = UncertainReason.WINDOWS_DISAGREE
    elif top not in SUPPORTED_LANGUAGES:
        reason = UncertainReason.UNSUPPORTED_LANGUAGE
    elif probability < threshold:
        reason = UncertainReason.LOW_PROBABILITY
    if reason is not None:
        return LanguageDecision(language=DEFAULT_LANGUAGE, source=LanguageSource.FALLBACK, detected_language=top,
                                probability=probability, confirmation_required=True, reason=reason,
                                votes=tuple(votes))
    return LanguageDecision(language=top, source=LanguageSource.AUTO, detected_language=top, probability=probability,
                            votes=tuple(votes))


def pick_windows(speech: np.ndarray, count: int, window_seconds: float) -> list[tuple[int, np.ndarray]]:
    """Chọn tối đa ``count`` đoạn dài ``window_seconds``, rải đều từ đầu tới cuối phần lời nói.

    Lời nói ngắn hơn một đoạn thì chỉ có một đoạn là toàn bộ. Số đoạn không vượt quá số đoạn không chồng lên nhau
    mà lời nói chứa được, để các phiếu không chấm cùng một đoạn âm thanh. Trả về (vị trí bắt đầu theo mẫu, mẫu).
    """
    width = int(window_seconds * SAMPLE_RATE)
    if len(speech) <= width:
        return [(0, speech)]
    count = max(1, min(count, len(speech) // width))
    if count == 1:
        starts = [(len(speech) - width) // 2]
    else:
        last = len(speech) - width
        starts = [round(index * last / (count - 1)) for index in range(count)]
    return [(start, speech[start:start + width]) for start in starts]


class WhisperLanguageDetector:
    """Đoán ngôn ngữ của cuộc gọi bằng model Whisper đa ngôn ngữ (faster-whisper, CPU)."""

    def __init__(self, model: str, compute_type: str, cpu_threads: int, windows: int, window_seconds: float,
                 threshold: float) -> None:
        from faster_whisper import WhisperModel

        from app.stt import model_label

        self._model = WhisperModel(model, device="cpu", compute_type=compute_type, cpu_threads=cpu_threads)
        self._windows = windows
        self._window_seconds = window_seconds
        self._threshold = threshold
        self.name = f"faster-whisper/{model_label(model)} ({compute_type}, cpu)"

    def detect_file(self, wav_path: Path) -> LanguageDecision:
        """Đoán ngôn ngữ của một file WAV đã chuẩn hóa (16 kHz, mono)."""
        from faster_whisper.audio import decode_audio

        return self.detect(decode_audio(str(wav_path), sampling_rate=SAMPLE_RATE))

    def detect(self, samples: np.ndarray) -> LanguageDecision:
        """Đoán ngôn ngữ của âm thanh trong bộ nhớ (float32, 16 kHz, mono, -1 đến 1).

        Chỉ xét phần có tiếng nói (bộ lọc VAD), vì đoạn im lặng hay nhạc chờ cho phiếu vô nghĩa.
        """
        speech = _speech_only(samples)
        if len(speech) < MIN_SPEECH_SECONDS * SAMPLE_RATE:
            return decide([], self._threshold)
        votes = []
        for start, window in pick_windows(speech, self._windows, self._window_seconds):
            language, probability, _ = self._model.detect_language(audio=window, language_detection_segments=1)
            votes.append(WindowVote(round(start / SAMPLE_RATE, 2), language, round(float(probability), 4)))
        decision = decide(votes, self._threshold)
        log.info("Language detection: %s (%s, p=%s, votes=%s)", decision.language, decision.source.value,
                 decision.probability, [(v.language, v.probability) for v in votes])
        return decision


def _speech_only(samples: np.ndarray) -> np.ndarray:
    """Ghép các đoạn có tiếng nói theo bộ lọc VAD của faster-whisper (Silero)."""
    from faster_whisper.vad import get_speech_timestamps

    if len(samples) == 0:
        return samples
    stamps = get_speech_timestamps(samples, sampling_rate=SAMPLE_RATE)
    if not stamps:
        return samples[:0]
    return np.concatenate([samples[stamp["start"]:stamp["end"]] for stamp in stamps])


def rules_for(state, language: str):
    """Rule Engine cho ngôn ngữ; None nếu ngôn ngữ đó chưa có bộ luật (tiếng Anh: bước E7)."""
    return state.rules if language == "vi" else getattr(state, f"rules_{language}", None)


def classifier_for(state, language: str):
    """NLP Model cho ngôn ngữ; None nếu chưa nạp được (tiếng Anh: bước E8/E9)."""
    return state.nlp if language == "vi" else getattr(state, f"nlp_{language}", None)


def unavailable_message(component: str, language: str) -> str:
    """Thông báo lỗi 503. Với tiếng Việt giữ nguyên câu cũ để không đổi API contract."""
    if language == "vi":
        return f"The {component} is not available."
    return f"The {component} for language '{language}' is not available."


__all__ = ["DEFAULT_LANGUAGE", "SUPPORTED_LANGUAGES", "LanguageDecision", "LanguageSource", "UncertainReason",
           "WhisperLanguageDetector", "WindowVote", "classifier_for", "decide", "default_choice", "fallback",
           "pick_windows", "rules_for", "unavailable_message", "user_choice"]
