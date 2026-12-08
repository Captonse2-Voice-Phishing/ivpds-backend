"""Các cấu trúc dữ liệu dùng chung của API."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """Lớp cơ sở cho mọi dữ liệu vào/ra của API.

    Tên trường trong JSON dùng camelCase (``riskScore``) để khớp với API contract trong README
    và với DTO của backend Spring Boot, còn trong code Python vẫn dùng snake_case.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class FieldViolation(ApiModel):
    """Lỗi của một trường dữ liệu đầu vào."""

    field: str
    message: str


class ErrorResponse(ApiModel):
    """Cấu trúc lỗi chung, giống hệt cấu trúc lỗi của backend để hai service xử lý thống nhất."""

    timestamp: datetime
    status: int
    code: str
    message: str
    path: str
    request_id: str | None
    field_errors: list[FieldViolation] | None = None


_MAX_TEXT_LENGTH = 100_000

# Ngôn ngữ của nội dung cần phân tích. Mặc định là tiếng Việt để bên gọi cũ (chưa gửi trường này) không bị ảnh hưởng.
CallLanguage = Literal["vi", "en"]


class HealthResponse(ApiModel):
    """Kết quả health check."""

    status: str


class ComponentStatus(StrEnum):
    """Trạng thái của một thành phần trong pipeline AI."""

    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"  # Chưa được triển khai.
    READY = "READY"  # Đã nạp và sẵn sàng xử lý.
    UNAVAILABLE = "UNAVAILABLE"  # Đã triển khai nhưng hiện không dùng được (ví dụ nạp model lỗi).
    NOT_LOADED = "NOT_LOADED"  # Được bật, sẽ nạp model khi có yêu cầu đầu tiên.
    DISABLED = "DISABLED"  # Tắt trong cấu hình.


class PipelineComponents(ApiModel):
    """Trạng thái từng tầng của pipeline: Audio -> FFmpeg -> Whisper -> Rule Engine + NLP -> Risk Engine."""

    audio_processing: ComponentStatus
    speech_to_text: ComponentStatus
    rule_engine: ComponentStatus
    nlp_model: ComponentStatus
    risk_engine: ComponentStatus


class LanguageInfo(ApiModel):
    """Trạng thái của pipeline cho một ngôn ngữ cuộc gọi."""

    components: PipelineComponents
    stt_model: str | None = None
    nlp_model: str | None = None
    # Phiên bản bộ luật và bộ tham số Risk Engine của ngôn ngữ này (bước E9: mỗi ngôn ngữ một bộ tham số).
    ruleset_version: str | None = None
    risk_engine_version: str | None = None


class ServiceInfo(ApiModel):
    """Thông tin về service và trạng thái thật của từng thành phần AI."""

    service: str
    version: str
    # Trạng thái pipeline tiếng Việt (giữ nguyên ý nghĩa như trước khi có hỗ trợ tiếng Anh).
    components: PipelineComponents
    # Tên model speech-to-text đang nạp; None nếu chưa nạp được.
    stt_model: str | None = None
    # Tên và phiên bản NLP Model đang nạp; None nếu chưa có artifact.
    nlp_model: str | None = None
    # Trạng thái theo từng ngôn ngữ ("vi", "en").
    languages: dict[str, LanguageInfo] = Field(default_factory=dict)
    # Model tự phát hiện ngôn ngữ (dùng khi gửi language=auto).
    language_detection: ComponentStatus = ComponentStatus.UNAVAILABLE
    language_detection_model: str | None = None


class ClassificationRequest(ApiModel):
    """Transcript cần NLP Model phân loại."""

    text: str = Field(max_length=_MAX_TEXT_LENGTH)
    language: CallLanguage = "vi"


class ClassificationResponse(ApiModel):
    """Kết quả của NLP Model. Đây là xác suất do model tính, chưa phải điểm hay mức rủi ro."""

    # NORMAL hoặc PHISHING theo ngưỡng của model.
    label: str
    # Xác suất model gán cho lớp PHISHING (0 đến 1).
    phishing_probability: float
    # Số đoạn mà transcript được cắt ra để chấm, và xác suất của từng đoạn theo thứ tự.
    chunk_count: int
    chunk_probabilities: list[float]
    model_version: str


class ConversationTurn(ApiModel):
    """Một lượt lời: ai nói và nói gì."""

    # Tên hoặc nhãn bất kỳ của người nói ("A", "Người gọi 1"); cùng một người phải dùng cùng một nhãn.
    speaker: str = Field(min_length=1, max_length=50)
    text: str = Field(max_length=20_000)


class CustomPattern(ApiModel):
    """Một mẫu lừa đảo do quản trị viên quản lý, gửi kèm yêu cầu để Rule Engine dùng thêm cho lần phân tích đó.

    AI service không lưu các mẫu này: backend gửi danh sách đang bật trong mỗi yêu cầu, nên sửa mẫu ở trang quản
    trị là có hiệu lực ngay ở lần phân tích kế tiếp.
    """

    # Mã định danh của mẫu ở backend; xuất hiện trong ``ruleIds`` của kết quả dưới dạng ``CUSTOM-<id>``.
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    # Dấu hiệu mà mẫu này báo; phải là một mã Rule Engine biết.
    indicator_code: str
    # Cụm từ cần khớp, ít nhất hai từ.
    phrase: str = Field(min_length=3, max_length=200)

    @model_validator(mode="after")
    def _must_compile(self) -> "CustomPattern":
        """Từ chối ngay mẫu không dùng được, để lỗi cấu hình không bị bỏ qua trong im lặng."""
        self.to_rule()
        return self

    def to_rule(self, language: str = "vi"):
        """Chuyển thành luật của Rule Engine của ngôn ngữ đó (cụm từ được chuẩn hóa như bộ luật sẽ chạy nó)."""
        from app.rules import Indicator, custom_rule
        from app.rules_en import custom_rule_en

        try:
            indicator = Indicator(self.indicator_code)
        except ValueError:
            raise ValueError(f"unknown indicator code {self.indicator_code!r}") from None
        if language == "en":
            return custom_rule_en(self.id, indicator, self.phrase)
        return custom_rule(self.id, indicator, self.phrase)


class IndicatorRequest(ApiModel):
    """Nội dung cần tìm dấu hiệu lừa đảo. Gửi đúng một trong hai trường ``text`` hoặc ``turns``.

    ``text`` là transcript liền (như Whisper trả về); nếu trong đó có nhãn người nói ("A: ... B: ...")
    thì nó vẫn được tách thành lượt lời. ``turns`` là hội thoại đã tách sẵn, từ hai người nói trở lên.
    """

    text: str | None = Field(default=None, max_length=_MAX_TEXT_LENGTH)
    turns: list[ConversationTurn] | None = Field(default=None, min_length=1, max_length=2_000)
    # Các mẫu bổ sung do quản trị viên quản lý; bỏ trống thì chỉ dùng bộ luật có sẵn.
    custom_patterns: list[CustomPattern] | None = Field(default=None, max_length=500)
    # Ngôn ngữ của nội dung; quyết định bộ luật (và NLP Model) được dùng.
    language: CallLanguage = "vi"

    def extra_rules(self) -> list:
        """Các luật bổ sung của yêu cầu này."""
        return [pattern.to_rule(self.language) for pattern in self.custom_patterns or []]

    @model_validator(mode="after")
    def _exactly_one_input(self) -> "IndicatorRequest":
        """Phải có đúng một trong ``text`` và ``turns``, và tổng độ dài các lượt lời không vượt giới hạn."""
        if (self.text is None) == (self.turns is None):
            raise ValueError("exactly one of 'text' or 'turns' is required")
        if self.turns is not None and sum(len(turn.text) for turn in self.turns) > _MAX_TEXT_LENGTH:
            raise ValueError(f"turns must not contain more than {_MAX_TEXT_LENGTH} characters in total")
        return self


class IndicatorResult(ApiModel):
    """Một dấu hiệu lừa đảo tìm thấy trong văn bản."""

    # Mã dấu hiệu. Sáu mã theo README: OTP_REQUEST, MONEY_TRANSFER, BANK_IMPERSONATION, URGENCY,
    # ACCOUNT_LOCK_THREAT, SENSITIVE_INFORMATION. Các mã mở rộng: AUTHORITY_IMPERSONATION, LEGAL_THREAT,
    # HARM_THREAT, SECRECY_DEMAND, REMOTE_ACCESS_REQUEST, FINANCIAL_BAIT, UNUSUAL_PAYMENT, CALL_HANDOFF, COORDINATED_CALLERS.
    code: str
    # Mức nghiêm trọng khi dấu hiệu đứng riêng: LOW, MEDIUM hoặc HIGH.
    severity: str
    # Các đoạn văn bản (đã chuẩn hóa về chữ thường) khiến dấu hiệu được báo.
    evidence: list[str]
    # Mã các luật đã khớp.
    rule_ids: list[str]


class SpeakerResult(ApiModel):
    """Các dấu hiệu do một người nói gây ra."""

    speaker: str
    # Số lượt lời của người này.
    turns: int
    # Mã các dấu hiệu xuất hiện trong lời của người này; rỗng nếu không có.
    indicators: list[str]


class IndicatorResponse(ApiModel):
    """Kết quả của Rule Engine. Đây chỉ là các dấu hiệu, chưa phải điểm hay mức rủi ro."""

    indicators: list[IndicatorResult]
    ruleset_version: str
    # Theo thứ tự xuất hiện; rỗng khi không biết ai nói câu nào (transcript liền không có nhãn người nói).
    speakers: list[SpeakerResult]
    speaker_count: int


class RiskAssessmentRequest(IndicatorRequest):
    """Nội dung cuộc gọi cần đánh giá rủi ro. Giống ``IndicatorRequest``: gửi ``text`` hoặc ``turns``."""


class RiskComponents(ApiModel):
    """Ba thành phần cộng lại thành điểm rủi ro, để giải thích được vì sao điểm cao hay thấp."""

    # Xác suất lừa đảo do NLP Model tính (0 đến 1), và số điểm nó đóng góp.
    model_probability: float
    model_points: float
    # Điểm theo số lượng và loại dấu hiệu Rule Engine tìm thấy.
    rule_score: float
    # Mức nghiêm trọng cao nhất trong các dấu hiệu (None nếu không có dấu hiệu), và số điểm nó đóng góp.
    highest_severity: str | None
    severity_points: float
    # Điểm đã bị giữ ở mức MEDIUM vì nội dung quá ngắn và Rule Engine không thấy đủ dấu hiệu (xem app/risk.py).
    short_text_capped: bool = False
    # Cuộc gọi dài mà NLP Model chắc chắn là bình thường: điểm do riêng Rule Engine bị giữ ở LOW (chỉ tiếng Anh).
    long_text_cleared: bool = False


class RiskAssessmentResponse(ApiModel):
    """Kết quả của Risk Engine. Ba trường đầu và ``indicators`` theo đúng API contract trong README."""

    # Điểm rủi ro cuối cùng, từ 0 đến 100.
    risk_score: int
    # LOW (0-29), MEDIUM (30-59) hoặc HIGH (60-100).
    risk_level: str
    # Mức chắc chắn của kết quả (0 đến 1): cao khi model dứt khoát và Rule Engine không nói ngược lại.
    # Đây không phải xác suất lừa đảo.
    confidence: float
    # Mã các dấu hiệu Rule Engine tìm thấy.
    indicators: list[str]
    # Chi tiết từng dấu hiệu (mức nghiêm trọng, bằng chứng, luật đã khớp).
    indicator_details: list[IndicatorResult]
    components: RiskComponents
    model_version: str
    ruleset_version: str
    risk_engine_version: str


class AudioMetadata(ApiModel):
    """Thông tin kỹ thuật của file audio nhận được (trước khi chuẩn hóa)."""

    container: str
    codec: str
    sample_rate: int
    channels: int
    duration_seconds: float


class TranscriptSegment(ApiModel):
    """Một đoạn lời nói kèm mốc thời gian (giây) trong audio."""

    start: float
    end: float
    text: str


class ProcessingTime(ApiModel):
    """Thời gian xử lý của từng tầng, tính bằng mili giây."""

    audio_ms: int
    speech_to_text_ms: int
    # Chỉ có khi gửi language=auto.
    language_detection_ms: int | None = None


class TranscriptionResponse(ApiModel):
    """Kết quả chuyển audio thành văn bản."""

    # Văn bản nhận dạng được; rỗng nếu audio không có tiếng nói.
    transcript: str
    # Ngôn ngữ đã dùng để nhận dạng (vi hoặc en).
    language: str
    # Ngôn ngữ đó đến từ đâu: USER (bên gọi chọn), DEFAULT (không gửi, tiếng Việt), AUTO (tự phát hiện, đủ chắc
    # chắn), FALLBACK (tự phát hiện không chắc chắn, dùng tiếng Việt).
    language_source: str
    # Kết quả của model phát hiện ngôn ngữ (chỉ khi gửi language=auto): ngôn ngữ đoán được và xác suất trung bình.
    detected_language: str | None = None
    language_probability: float | None = None
    # True khi ứng dụng nên hỏi người dùng xác nhận lại ngôn ngữ.
    language_confirmation_required: bool = False
    # NO_SPEECH, LOW_PROBABILITY, WINDOWS_DISAGREE, UNSUPPORTED_LANGUAGE, DETECTOR_UNAVAILABLE hoặc DETECTOR_FAILED.
    language_uncertain_reason: str | None = None
    stt_model: str
    audio: AudioMetadata
    segments: list[TranscriptSegment]
    processing: ProcessingTime
