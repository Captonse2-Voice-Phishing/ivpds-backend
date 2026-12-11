"""Điểm khởi động của AI service."""

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app import __version__
from app.api import health
from app.api import v1
from app.api.v1 import live_sessions
from app.config import Settings, get_settings
from app.errors import install_error_handlers
from app.language import WhisperLanguageDetector
from app.limits import MaxBodySizeMiddleware
from app.nlp import CONFIG_FILE, TextClassifier
from app.observability import RequestContextMiddleware, configure_logging
from app.rules import RuleEngine
from app.rules_en import EnglishRuleEngine
from app.stt import LIVE_TOKENS_PER_SECOND, Transcriber, WhisperTranscriber
from app.transcription import TranscriptionService

log = logging.getLogger(__name__)


class ArtifactLanguageMismatch(RuntimeError):
    """Artifact NLP được cấu hình cho một ngôn ngữ nhưng nlp_config.json ghi ngôn ngữ khác."""


def load_classifier(directory: str, language: str, device: str) -> TextClassifier | None:
    """Nạp NLP Model của một ngôn ngữ; None nếu thư mục không có artifact.

    ``nlp_config.json`` phải ghi đúng ngôn ngữ đang cấu hình. Artifact tiếng Việt cũ (trước bước E9) không có trường
    ``language`` nên được coi là "vi". Lệch ngôn ngữ thì raise ``ArtifactLanguageMismatch`` trước khi nạp trọng số:
    dùng model tiếng Việt cho cuộc gọi tiếng Anh (hoặc ngược lại) sẽ cho xác suất vô nghĩa mà không ai biết.
    """
    config_path = Path(directory) / CONFIG_FILE
    if not config_path.is_file():
        return None
    declared = json.loads(config_path.read_text(encoding="utf-8")).get("language", "vi")
    if declared != language:
        raise ArtifactLanguageMismatch(
            f"{directory} is a '{declared}' NLP model but is configured for '{language}'; not loaded")
    return TextClassifier(directory, device=device)

# Phần dư cho các trường khác và phần bao của multipart quanh file audio.
_MULTIPART_OVERHEAD_BYTES = 1024 * 1024


def _load_english_transcriber(settings: Settings) -> WhisperTranscriber:
    """Nạp model nhận dạng tiếng Anh (Whisper gốc, mặc định distil-large-v3)."""
    log.info("Loading English Whisper model %s", settings.whisper_model_en)
    transcriber = WhisperTranscriber(
        model=settings.whisper_model_en,
        compute_type=settings.whisper_compute_type_en,
        language="en",
        beam_size=settings.whisper_beam_size,
        cpu_threads=settings.whisper_cpu_threads,
        live_tokens_per_second=LIVE_TOKENS_PER_SECOND["en"],
    )
    log.info("English Whisper model ready: %s", transcriber.name)
    return transcriber


def _load_language_detector(settings: Settings) -> WhisperLanguageDetector:
    """Nạp model Whisper đa ngôn ngữ nhỏ dùng để phát hiện ngôn ngữ (quyết định D1)."""
    log.info("Loading language detection model %s", settings.language_detector_model)
    detector = WhisperLanguageDetector(
        model=settings.language_detector_model,
        compute_type=settings.whisper_compute_type,
        cpu_threads=settings.whisper_cpu_threads,
        windows=settings.language_detection_windows,
        window_seconds=settings.language_detection_window_seconds,
        threshold=settings.language_detection_threshold,
    )
    log.info("Language detection model ready: %s", detector.name)
    return detector


def _load_nlp(directory: str, language: str, device: str) -> TextClassifier | None:
    """Nạp NLP Model lúc khởi động; mọi lỗi được ghi log và trả None (service vẫn chạy, ngôn ngữ đó UNAVAILABLE)."""
    try:
        log.info("Loading %s NLP model from %s", language, directory)
        classifier = load_classifier(directory, language, device)
    except ArtifactLanguageMismatch as error:
        log.error("%s", error)
        return None
    except Exception:
        log.exception("Could not load the %s NLP model; classification is unavailable for %s", language, language)
        return None
    if classifier is None:
        log.warning("No NLP model artifact in %s; classification is unavailable for %s", directory, language)
    else:
        log.info("%s NLP model ready: %s", language, classifier.name)
    return classifier


def create_app(settings: Settings | None = None, transcriber: Transcriber | None = None,
               classifier: TextClassifier | None = None, transcriber_en: Transcriber | None = None,
               language_detector: WhisperLanguageDetector | None = None,
               classifier_en: TextClassifier | None = None) -> FastAPI:
    """Tạo ứng dụng FastAPI: nạp cấu hình, cấu hình log, đăng ký middleware, xử lý lỗi và các router.

    Các tham số chỉ dùng trong test: ``settings`` để thay cấu hình; ``transcriber`` (tiếng Việt),
    ``transcriber_en``, ``language_detector``, ``classifier`` và ``classifier_en`` để dùng sẵn một bộ nhận dạng, bộ phát hiện ngôn ngữ
    hoặc bộ phân loại thay vì nạp model khi khởi động.
    """
    # Đọc cấu hình ngay khi khởi động để thiếu biến môi trường bắt buộc thì dừng luôn.
    resolved = settings or get_settings()
    configure_logging(resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Nạp model Whisper khi service khởi động.

        Nạp lỗi (không tải được model, thiếu bộ nhớ...) không làm service dừng: service vẫn chạy,
        ``/v1/info`` báo speech-to-text là UNAVAILABLE và các yêu cầu nhận dạng nhận lỗi 503.
        """
        service: TranscriptionService = app.state.transcription
        if service.transcriber is None:
            try:
                log.info("Loading Whisper model %s", resolved.whisper_model)
                service.transcriber = WhisperTranscriber(
                    model=resolved.whisper_model,
                    compute_type=resolved.whisper_compute_type,
                    language=resolved.whisper_language,
                    beam_size=resolved.whisper_beam_size,
                    cpu_threads=resolved.whisper_cpu_threads,
                )
                log.info("Whisper model ready: %s", service.transcriber.name)
            except Exception:
                log.exception("Could not load the Whisper model; speech-to-text is unavailable")
        # Tiếng Anh: lỗi nạp chỉ làm tiếng Anh UNAVAILABLE, tiếng Việt không bị ảnh hưởng.
        if service.enabled("en") and service.transcribers["en"] is None:
            if resolved.stt_lazy_load_en:
                service.load_lazily("en", lambda: _load_english_transcriber(resolved))
            else:
                try:
                    service.transcribers["en"] = _load_english_transcriber(resolved)
                except Exception:
                    log.exception("Could not load the English Whisper model; English speech-to-text is unavailable")
        if service.detector is None and len(resolved.enabled_languages) > 1:
            # Cùng chế độ nạp với model tiếng Anh: cả hai chỉ cần khi có cuộc gọi không chắc là tiếng Việt.
            if resolved.stt_lazy_load_en:
                service.load_detector_lazily(lambda: _load_language_detector(resolved))
            else:
                try:
                    service.detector = _load_language_detector(resolved)
                except Exception:
                    log.exception("Could not load the language detection model; language=auto falls back to vi")
        if app.state.nlp is None:
            # Artifact của NLP Model nằm ngoài image. Thiếu hoặc nạp lỗi thì API phân loại trả 503.
            app.state.nlp = _load_nlp(resolved.nlp_model_dir, "vi", resolved.nlp_device)
        if "en" in resolved.enabled_languages and app.state.nlp_en is None:
            # Tiếng Anh (bước E9): lỗi chỉ làm tiếng Anh UNAVAILABLE; không bao giờ dùng model tiếng Việt thay.
            app.state.nlp_en = _load_nlp(resolved.nlp_model_dir_en, "en", resolved.nlp_device)
        yield

    app = FastAPI(
        title="IVPDS AI Service",
        description="Voice phishing risk analysis for the IVPDS backend. Internal service: called only by the backend.",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.transcription = TranscriptionService(resolved, transcriber, transcriber_en, language_detector)
    app.state.rules = RuleEngine()
    app.state.nlp = classifier
    # Rule Engine tiếng Anh (bước E7) và NLP Model tiếng Anh (bước E9). Khi NLP tiếng Anh là None (thiếu artifact, nạp
    # lỗi, lệch ngôn ngữ), phân loại và đánh giá rủi ro tiếng Anh nhận lỗi 503; model tiếng Việt không bao giờ được dùng thay.
    app.state.rules_en = EnglishRuleEngine()
    app.state.nlp_en = classifier_en
    app.state.settings = resolved
    # Số cuộc gọi trực tiếp đang được phân tích.
    app.state.live_sessions = 0
    if settings is not None:
        # Để các route lấy cấu hình qua Depends(get_settings) cũng dùng cấu hình được truyền vào.
        app.dependency_overrides[get_settings] = lambda: settings

    # Middleware thêm sau nằm ngoài cùng: RequestContext bọc ngoài để mọi phản hồi đều có mã request.
    app.add_middleware(MaxBodySizeMiddleware, max_bytes=resolved.max_audio_bytes + _MULTIPART_OVERHEAD_BYTES)
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(v1.router)
    app.include_router(live_sessions.router)
    return app


app = create_app()
