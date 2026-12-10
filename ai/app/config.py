"""Cấu hình của AI service, đọc từ biến môi trường có tiền tố ``AI_``."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Toàn bộ cấu hình của service. Thiếu hoặc sai giá trị bắt buộc thì service không khởi động."""

    model_config = SettingsConfigDict(env_prefix="AI_", extra="ignore")

    # Khóa bí mật dùng chung với backend Spring Boot; mọi API nghiệp vụ đều yêu cầu khóa này.
    api_key: str = Field(min_length=16)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    service_name: str = "ivpds-ai"

    # --- Xử lý audio (FFmpeg) ---
    # Kích thước tối đa của file audio gửi lên (mặc định 50 MB, bằng giới hạn của backend).
    max_audio_bytes: int = Field(default=50 * 1024 * 1024, gt=0)
    # Thời lượng tối đa của audio. Nhận dạng trên CPU mất thời gian xấp xỉ thời lượng audio,
    # nên audio quá dài sẽ làm request chờ rất lâu.
    max_audio_seconds: int = Field(default=600, gt=0)
    # Thời gian tối đa cho một lệnh ffmpeg/ffprobe.
    audio_processing_timeout_seconds: int = Field(default=120, gt=0)

    # --- Speech-to-text (Whisper) ---
    # Model speech-to-text. Mặc định là PhoWhisper-medium của VinAI (Whisper huấn luyện thêm cho
    # tiếng Việt), đã được chuyển sang CTranslate2 và đóng sẵn vào image khi build (xem Dockerfile),
    # nên máy nào cũng dùng cùng một model mà không cần tải hay cài thêm gì.
    # Đo trên 19 đoạn giọng đọc tiếng Việt thật (bộ FOSD, 258 từ): Whisper small đúng 75.6% số từ,
    # medium 81.0%, large-v3-turbo 85.3%, PhoWhisper-small 94.6%, PhoWhisper-medium 99.6%.
    # Có thể đổi sang thư mục model CTranslate2 khác, hoặc tên một model Whisper gốc
    # (small, medium, large-v3-turbo...; khi đó model được tải từ Hugging Face lúc khởi động).
    whisper_model: str = "/opt/models/phowhisper-medium-int8"
    # Kiểu số khi tính toán; int8 nhanh và ít tốn RAM nhất trên CPU.
    whisper_compute_type: str = "int8"
    # Ngôn ngữ mà model ở trên nhận dạng: luôn là tiếng Việt (PhoWhisper chỉ được huấn luyện cho tiếng Việt).
    whisper_language: str = "vi"

    # --- Hỗ trợ nhiều ngôn ngữ (docs/PLAN_ENGLISH_SUPPORT.md, bước E1) ---
    # Các ngôn ngữ cuộc gọi được bật, cách nhau bằng dấu phẩy. Tiếng Việt luôn phải có (yêu cầu gốc của README);
    # đặt "vi" để tắt hẳn tiếng Anh (không nạp model tiếng Anh, tiết kiệm RAM).
    stt_languages: str = "vi,en"
    # Model nhận dạng tiếng Anh: Whisper gốc (không phải PhoWhisper). Mặc định là distil-large-v3 (MIT) ở định
    # dạng CTranslate2, tải bằng tools/stt_models_fetch.py và gắn vào /opt/models/stt (không đóng trong image, xem lý do
    # trong script đó). Lựa chọn tạm thời, sẽ chốt bằng số đo ở bước E2.
    # Có thể đặt tên model Whisper gốc (small.en, medium.en, large-v3-turbo...) để tải từ Hugging Face khi khởi động.
    whisper_model_en: str = "/opt/models/stt/faster-distil-whisper-large-v3"
    whisper_compute_type_en: str = "int8"
    # true: chỉ nạp model tiếng Anh khi có yêu cầu tiếng Anh đầu tiên (khởi động nhanh hơn, ít RAM hơn khi chỉ
    # dùng tiếng Việt; đổi lại yêu cầu tiếng Anh đầu tiên phải chờ nạp model).
    stt_lazy_load_en: bool = False

    # --- Tự phát hiện ngôn ngữ (quyết định D1) ---
    # Model Whisper đa ngôn ngữ nhỏ chỉ dùng để đoán ngôn ngữ, không dùng để nhận dạng. Không dùng PhoWhisper hay
    # distil-large-v3 cho việc này: một model chỉ học tiếng Việt, model kia chỉ học tiếng Anh.
    language_detector_model: str = "/opt/models/stt/faster-whisper-base"
    # Xác suất trung bình dưới ngưỡng này, hoặc các đoạn ra ngôn ngữ khác nhau, thì kết quả là không chắc chắn:
    # dùng tiếng Việt và yêu cầu người dùng xác nhận. Ngưỡng tạm thời, chốt bằng số đo thật ở bước E2.
    language_detection_threshold: float = Field(default=0.8, gt=0, le=1)
    # Số đoạn lời nói được lấy rải đều trong cuộc gọi để bỏ phiếu, và độ dài mỗi đoạn (Whisper xét tối đa 30 s).
    language_detection_windows: int = Field(default=3, ge=1, le=10)
    language_detection_window_seconds: float = Field(default=30, ge=2, le=30)
    whisper_beam_size: int = Field(default=5, ge=1, le=10)
    # Số luồng CPU cho model; 0 nghĩa là để thư viện tự chọn.
    whisper_cpu_threads: int = Field(default=0, ge=0)
    # Số request được nhận dạng cùng lúc. Nhận dạng dùng hết CPU nên mặc định xử lý lần lượt.
    max_concurrent_transcriptions: int = Field(default=1, ge=1)

    # --- NLP Model ---
    # Thư mục chứa artifact đã fine-tune (trọng số, tokenizer, nlp_config.json). Artifact không nằm trong image
    # hay trong git vì nặng; docker-compose gắn thư mục artifact của máy vào đường dẫn này.
    # Không có artifact thì service vẫn chạy, /v1/info báo NLP Model là UNAVAILABLE và API phân loại trả 503.
    nlp_model_dir: str = "/opt/models/nlp"
    nlp_device: Literal["cpu", "cuda"] = "cpu"
    # NLP Model tiếng Anh (bước E9). Model mặc định trong docker-compose: distilroberta-en-all-r3 (PLAN_EN_R3, 2026-12-10;
    # trước đó là distilroberta-en-all của E8). Chỉ nạp khi "en" có trong stt_languages.
    # nlp_config.json của artifact phải ghi "language": "en"; lệch ngôn ngữ thì không nạp (tiếng Anh UNAVAILABLE).
    nlp_model_dir_en: str = "/opt/models/nlp-en"

    # --- Phân tích cuộc gọi trực tiếp (WebSocket /v1/live-sessions) ---
    # Số cuộc gọi được phân tích cùng lúc. Mỗi cuộc cần nhận dạng liên tục nên trên CPU chỉ nên để nhỏ.
    live_max_sessions: int = Field(default=2, ge=1)
    # Thời lượng tối đa của một cuộc gọi trực tiếp; tới giới hạn thì phiên được chốt kết quả và đóng.
    live_max_session_seconds: int = Field(default=1800, gt=0)
    # Không nhận được gì trong khoảng này thì coi như cuộc gọi đã kết thúc.
    live_idle_timeout_seconds: float = Field(default=30, gt=0)
    # Lượng âm thanh tối đa được phép chờ nhận dạng; vượt quá nghĩa là máy không theo kịp tốc độ nói.
    live_max_pending_seconds: float = Field(default=60, gt=0)
    # Ngưỡng độ lớn (RMS trên thang 16 bit, tối đa 32768) để coi một khung 20 ms là có tiếng nói.
    live_speech_threshold: float = Field(default=300, gt=0)
    # Im lặng bao lâu thì coi là hết một câu.
    live_end_silence_ms: int = Field(default=700, ge=100)
    # Một câu nói liên tục dài tới mức này thì bị cắt để nhận dạng, không chờ người nói nghỉ.
    live_max_utterance_seconds: float = Field(default=15, gt=1)
    # Phiên trực tiếp với language=auto: gom chừng này giây lời nói đầu tiên để phát hiện ngôn ngữ, rồi khóa ngôn ngữ
    # cho cả phiên.
    live_language_detection_seconds: float = Field(default=10, ge=1, le=60)

    @field_validator("stt_languages")
    @classmethod
    def _known_languages(cls, value: str) -> str:
        """Chỉ nhận vi và en; tiếng Việt bắt buộc phải bật."""
        languages = [item.strip() for item in value.split(",") if item.strip()]
        unknown = sorted(set(languages) - {"vi", "en"})
        if unknown:
            raise ValueError(f"unsupported language(s): {', '.join(unknown)}; allowed: vi, en")
        if "vi" not in languages:
            raise ValueError("vi must always be enabled")
        return ",".join(dict.fromkeys(languages))

    @property
    def enabled_languages(self) -> tuple[str, ...]:
        """Các ngôn ngữ cuộc gọi được bật, theo thứ tự cấu hình."""
        return tuple(self.stt_languages.split(","))


@lru_cache
def get_settings() -> Settings:
    """Trả về cấu hình (chỉ đọc biến môi trường một lần rồi dùng lại)."""
    return Settings()
