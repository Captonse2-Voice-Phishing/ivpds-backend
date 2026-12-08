"""Risk Engine: ghép kết quả của Rule Engine và NLP Model thành một điểm rủi ro 0-100 và một mức rủi ro.

Theo README, điểm cuối gồm ba thành phần cộng lại:

    Rule Score + Model Probability + Indicator Severity = Final Risk Score

* **Model Probability** (0 đến ``MODEL_WEIGHT`` điểm): xác suất lừa đảo do NLP Model tính, nhân với trọng số.
* **Rule Score** (0 đến ``RULE_SCORE_CAP`` điểm): Rule Engine tìm thấy bao nhiêu dấu hiệu và loại gì; mỗi dấu hiệu
  cộng điểm theo mức nghiêm trọng của nó. Tổ hợp "giả danh + đòi hỏi" (tự xưng ngân hàng hoặc cơ quan nhà nước,
  rồi đòi thông tin, mã, tiền hoặc cài ứng dụng) được cộng thêm ``PATTERN_BONUS``.
* **Indicator Severity** (0 đến 20 điểm): mức nghiêm trọng của dấu hiệu nặng nhất.

Ba con số này khác nhau và không thay thế cho nhau: xác suất của model không phải điểm rủi ro, và điểm rủi ro
không phải độ tin cậy (``confidence``).

Vì sao trọng số được chọn như vậy (số liệu đo trên tập validation, xem ``training/README.md``):

* NLP Model một mình đủ để lên mức HIGH. Một nửa số cuộc gọi lừa đảo thật trong bộ test không có dấu hiệu nào
  từ Rule Engine, nên nếu bắt buộc phải có cả hai thì các cuộc đó bị hạ mức.
* Rule Engine một mình chỉ lên tới MEDIUM. Luật khớp theo cụm từ nên cũng khớp cả lời kể lại ("có người đòi
  con đọc mã OTP"); khi model không đồng ý thì kết quả là "đáng ngờ", không phải "lừa đảo".
* Một dấu hiệu mức MEDIUM hay LOW đứng riêng, model không đồng ý, thì vẫn là LOW: các dấu hiệu này xuất hiện
  thường xuyên trong cuộc gọi bình thường.
* Tổ hợp "giả danh + đòi hỏi" đủ để lên MEDIUM dù từng dấu hiệu chỉ ở mức LOW. Trong tập validation, tổ hợp này
  có ở 232 cuộc lừa đảo và không có ở cuộc bình thường nào.

Chốt chặn cho đoạn ngắn (thêm ở bản 2026.10.2): với nội dung dưới ``SHORT_TEXT_WORDS`` từ (khoảng mười lăm giây lời
nói), riêng NLP Model không đủ để lên HIGH; phải có Rule Engine cùng thấy một dấu hiệu mức HIGH hoặc ít nhất hai dấu
hiệu. Thiếu thì điểm dừng ở sát ngưỡng HIGH (mức MEDIUM, "đáng ngờ"). Lý do: một đoạn ghi âm ngắn chỉ có lời người
gọi ("anh chuyển khoản đặt cọc để em giữ phòng") không có đủ ngữ cảnh để phân biệt khách sạn thật với kẻ lừa đảo,
và model từng báo mức cao cho 13/36 đoạn bình thường như vậy. Chốt này chỉ hạ HIGH xuống MEDIUM, không bao giờ hạ
xuống LOW, nên không làm sót thêm cuộc lừa đảo nào; cái giá là một số đoạn lừa đảo ngắn không có dấu hiệu rõ được
báo "đáng ngờ" thay vì "nguy cơ cao".
"""

from dataclasses import dataclass
from enum import StrEnum

from app.rules import Indicator, IndicatorMatch, Severity

RISK_ENGINE_VERSION = "2026.10.2"

# Điểm tối đa của thành phần Model Probability. Lớn hơn ngưỡng HIGH để model rất chắc chắn thì tự lên HIGH.
MODEL_WEIGHT = 70.0
# Điểm cộng cho mỗi dấu hiệu theo mức nghiêm trọng, và trần của tổng (Rule Score).
INDICATOR_POINTS = {Severity.LOW: 3.0, Severity.MEDIUM: 8.0, Severity.HIGH: 15.0}
RULE_SCORE_CAP = 35.0
# Tổ hợp "giả danh + đòi hỏi": người gọi tự xưng là một tổ chức rồi đòi thứ gì đó.
PATTERN_BONUS = 25.0
_IMPERSONATION = {Indicator.BANK_IMPERSONATION, Indicator.AUTHORITY_IMPERSONATION}
_REQUEST = {Indicator.SENSITIVE_INFORMATION, Indicator.OTP_REQUEST, Indicator.MONEY_TRANSFER,
            Indicator.REMOTE_ACCESS_REQUEST, Indicator.UNUSUAL_PAYMENT}
# Điểm của thành phần Indicator Severity, theo dấu hiệu nặng nhất.
SEVERITY_POINTS = {Severity.LOW: 3.0, Severity.MEDIUM: 8.0, Severity.HIGH: 20.0}
# Ngưỡng ban đầu theo README: 0-29 LOW, 30-59 MEDIUM, 60-100 HIGH.
MEDIUM_THRESHOLD = 30
HIGH_THRESHOLD = 60

# Chốt chặn cho đoạn ngắn: dưới chừng này từ thì model một mình không lên được HIGH...
SHORT_TEXT_WORDS = 45
# ...trừ khi Rule Score + Indicator Severity đạt mức này. Một dấu hiệu MEDIUM đứng riêng cho 8 + 8 = 16 điểm (chưa
# đủ); một dấu hiệu HIGH cho 15 + 20 = 35, hai dấu hiệu MEDIUM và LOW cho 11 + 8 = 19 (đủ).
SHORT_TEXT_SUPPORT = 17.0


@dataclass(frozen=True)
class RiskConfig:
    """Bộ tham số của Risk Engine cho một ngôn ngữ (bước E9 của docs/PLAN_ENGLISH_SUPPORT.md).

    Công thức dùng chung cho mọi ngôn ngữ; chỉ các con số khác nhau, vì Rule Engine và NLP Model của mỗi ngôn ngữ
    khác nhau. Ngưỡng mức rủi ro (30/60) giữ như README cho mọi ngôn ngữ để LOW/MEDIUM/HIGH có cùng ý nghĩa với
    backend và app.
    """

    version: str
    model_weight: float
    indicator_points: dict
    rule_score_cap: float
    pattern_bonus: float
    severity_points: dict
    short_text_words: int
    short_text_support: float
    medium_threshold: int = MEDIUM_THRESHOLD
    high_threshold: int = HIGH_THRESHOLD
    # Chốt chặn cho cuộc gọi dài (chỉ tiếng Anh; None là tắt): từ ``long_text_words`` từ trở lên mà NLP Model cho
    # xác suất dưới ``long_text_clear_probability`` thì riêng Rule Engine không đẩy được lên MEDIUM. Xem ENGLISH.
    long_text_words: int | None = None
    long_text_clear_probability: float = 0.0

    def parameters(self) -> dict:
        """Tham số dạng JSON, để ghi vào báo cáo đánh giá."""
        return {
            "version": self.version, "model_weight": self.model_weight, "rule_score_cap": self.rule_score_cap,
            "pattern_bonus": self.pattern_bonus,
            "indicator_points": {key.value: value for key, value in self.indicator_points.items()},
            "severity_points": {key.value: value for key, value in self.severity_points.items()},
            "medium_threshold": self.medium_threshold, "high_threshold": self.high_threshold,
            "short_text_words": self.short_text_words, "short_text_support": self.short_text_support,
            "long_text_words": self.long_text_words, "long_text_clear_probability": self.long_text_clear_probability,
        }


# Tiếng Việt: đúng các hằng số ở trên, không đổi so với trước khi có tiếng Anh.
VIETNAMESE = RiskConfig(
    version=RISK_ENGINE_VERSION, model_weight=MODEL_WEIGHT, indicator_points=INDICATOR_POINTS,
    rule_score_cap=RULE_SCORE_CAP, pattern_bonus=PATTERN_BONUS, severity_points=SEVERITY_POINTS,
    short_text_words=SHORT_TEXT_WORDS, short_text_support=SHORT_TEXT_SUPPORT,
)

# Tiếng Anh (bước E9, ruleset 2026.12.3-en + NLP distilroberta-en-all). Chỉnh bằng
# ``python -m tools.risk_evaluate --language en --tuning-only`` CHỈ trên các tập tuning (validation_en,
# validation_en_context, validation_en_robocall, tune_en_robocall_real; 3.817 cuộc), chốt trước khi chấm test đóng
# băng. Báo cáo: training/reports/risk-engine-en-tuning.json và risk-engine-en.json, docs/E9_EN_REPORT.md.
#
# Khác tiếng Việt đúng một điểm, chốt chặn cho cuộc gọi dài: từ 300 từ trở lên mà model cho xác suất < 0,02 thì riêng
# luật không lên được MEDIUM. Lý do: 47/48 cuộc tổng đài THẬT bị báo nhầm trên tập tuning là cuộc dài (458-1.697 từ),
# model cho ~0, còn luật khớp các câu xác minh danh tính thật ("can I have your date of birth"). Với chốt này cuộc
# thật bị báo nhầm giảm 48 -> 4 / 1.092. Trên tập tuning không có cuộc lừa đảo dài nào bị model chấm < 0,02 (0/204),
# nên không thấy cái giá ở đó; nhưng cái giá có thật: một cuộc lừa đảo dài mà model bỏ sót sẽ không còn được luật
# cứu. Đây là KNOWN LIMITATION.
#
# Đã thử và KHÔNG dùng:
# * PATTERN_BONUS 25 -> 15: bớt 6 cuộc bình thường tổng hợp bị báo nhầm trên tập tuning, nhưng làm Case C của README
#   ("I'm calling from your bank ... Give me your account number": hai dấu hiệu LOW) rơi xuống LOW (25 điểm).
#   Tổ hợp "giả danh + đòi hỏi" phải đủ lên MEDIUM như ở tiếng Việt.
# * Trọng số model 60-80, điểm dấu hiệu, chốt đoạn ngắn 45/60 từ: không giảm được cuộc lừa đảo bị sót trên tập tuning
#   (các cuộc sót là robocall ngắn model cho ~0 và luật chỉ thấy dấu hiệu LOW/MEDIUM).
# * Hạ đoạn ngắn không có dấu hiệu nào xuống LOW (để Case F "I logged into my bank and entered my own one time code",
#   model 0,986, thành LOW): làm sót 271 đoạn lừa đảo ngắn của tập tuning. Case F giữ ở MEDIUM (59) nhờ chốt đoạn ngắn.
ENGLISH = RiskConfig(
    version="2026.12.1-en", model_weight=MODEL_WEIGHT, indicator_points=INDICATOR_POINTS,
    rule_score_cap=RULE_SCORE_CAP, pattern_bonus=PATTERN_BONUS, severity_points=SEVERITY_POINTS,
    short_text_words=SHORT_TEXT_WORDS, short_text_support=SHORT_TEXT_SUPPORT,
    long_text_words=300, long_text_clear_probability=0.02,
)


CONFIGS = {"vi": VIETNAMESE, "en": ENGLISH}


def config_for(language: str) -> RiskConfig:
    """Bộ tham số Risk Engine của ngôn ngữ cuộc gọi."""
    return CONFIGS[language]


_SEVERITY_ORDER = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2}


class RiskLevel(StrEnum):
    """Mức rủi ro cuối cùng của một cuộc gọi."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True)
class RiskAssessment:
    """Kết quả của Risk Engine, kèm từng thành phần để giải thích được điểm số."""

    # Điểm rủi ro cuối cùng, số nguyên từ 0 đến 100.
    risk_score: int
    risk_level: RiskLevel
    # Mức chắc chắn của kết quả, từ 0 đến 1 (xem ``_confidence``). Không phải xác suất lừa đảo.
    confidence: float
    # Ba thành phần đã cộng lại thành điểm cuối (trước khi cắt ở 100).
    model_points: float
    rule_score: float
    severity_points: float
    # Xác suất model đưa vào, và mức nghiêm trọng cao nhất trong các dấu hiệu (None nếu không có dấu hiệu).
    model_probability: float
    highest_severity: Severity | None
    # Điểm đã bị giữ dưới ngưỡng HIGH vì nội dung quá ngắn và Rule Engine không thấy đủ dấu hiệu.
    short_text_capped: bool = False
    # Cuộc gọi dài, NLP Model chắc chắn là bình thường: điểm do riêng luật bị giữ dưới MEDIUM (chỉ tiếng Anh).
    long_text_cleared: bool = False


def level_of(score: int, config: RiskConfig = VIETNAMESE) -> RiskLevel:
    """Đổi điểm rủi ro thành mức rủi ro theo hai ngưỡng."""
    if score >= config.high_threshold:
        return RiskLevel.HIGH
    if score >= config.medium_threshold:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def _confidence(model_probability: float, rule_points: float, medium_threshold: int = MEDIUM_THRESHOLD) -> float:
    """Mức chắc chắn của kết quả: cao khi model dứt khoát và Rule Engine không nói ngược lại.

    Gồm hai nửa, mỗi nửa tối đa 0.5:

    * Model dứt khoát đến đâu: ``|2p - 1|`` (p = 0.5 là không biết, p = 0 hoặc 1 là dứt khoát).
    * Rule Engine ủng hộ model đến đâu. Luật có ba trạng thái: "đáng ngờ" (riêng điểm của luật đã đủ mức MEDIUM),
      "sạch" (không có dấu hiệu nào), và "yếu" (có dấu hiệu nhưng chưa đủ MEDIUM).

      ================  =========  ======  ======
      Model / Luật      đáng ngờ   yếu     sạch
      ================  =========  ======  ======
      lừa đảo (p>=0.5)  1.0        0.75    0.5
      bình thường       0.0        0.75    1.0
      ================  =========  ======  ======

      Model báo lừa đảo mà luật không thấy gì thì vẫn được 0.5: luật bỏ sót nhiều cuộc gọi lừa đảo thật nên sự im
      lặng của luật không phải bằng chứng ngược lại. Model báo bình thường mà luật thấy đáng ngờ thì được 0.
    """
    decisiveness = abs(2.0 * model_probability - 1.0)
    says_scam = model_probability >= 0.5
    if rule_points >= medium_threshold:
        support = 1.0 if says_scam else 0.0
    elif rule_points == 0:
        support = 0.5 if says_scam else 1.0
    else:
        support = 0.75
    return round(0.5 * decisiveness + 0.5 * support, 2)


def assess(indicators: list[IndicatorMatch], model_probability: float, words: int | None = None,
           config: RiskConfig = VIETNAMESE) -> RiskAssessment:
    """Tính điểm và mức rủi ro từ các dấu hiệu của Rule Engine và xác suất của NLP Model.

    :param indicators: các dấu hiệu Rule Engine tìm thấy (có thể rỗng)
    :param model_probability: xác suất lừa đảo do NLP Model tính, từ 0 đến 1
    :param words: số từ của nội dung được đánh giá, để áp dụng chốt chặn cho đoạn ngắn; ``None`` thì không áp dụng
    :param config: bộ tham số của ngôn ngữ cuộc gọi (mặc định tiếng Việt)
    :raises ValueError: nếu xác suất nằm ngoài khoảng 0 đến 1
    """
    if not 0.0 <= model_probability <= 1.0:
        raise ValueError("model_probability must be between 0 and 1")

    model_points = config.model_weight * model_probability
    codes = {match.code for match in indicators}
    pattern = config.pattern_bonus if codes & _IMPERSONATION and codes & _REQUEST else 0.0
    rule_score = min(config.rule_score_cap,
                     sum(config.indicator_points[match.severity] for match in indicators) + pattern)
    highest = max((match.severity for match in indicators), key=_SEVERITY_ORDER.__getitem__, default=None)
    severity_points = config.severity_points[highest] if highest is not None else 0.0

    score = int(round(min(100.0, model_points + rule_score + severity_points)))
    confidence = _confidence(model_probability, rule_score + severity_points, config.medium_threshold)
    capped = (words is not None and words < config.short_text_words and score >= config.high_threshold
              and rule_score + severity_points < config.short_text_support)
    if capped:
        score = config.high_threshold - 1
        # Kết luận đã bị hạ vì thiếu ngữ cảnh, nên không thể báo là chắc chắn.
        confidence = min(confidence, 0.5)
    long_cleared = (config.long_text_words is not None and words is not None and words >= config.long_text_words
                    and model_probability < config.long_text_clear_probability
                    and score >= config.medium_threshold)
    if long_cleared:
        score = config.medium_threshold - 1
    return RiskAssessment(
        risk_score=score,
        risk_level=level_of(score, config),
        confidence=confidence,
        model_points=round(model_points, 2),
        rule_score=round(rule_score, 2),
        severity_points=round(severity_points, 2),
        model_probability=model_probability,
        highest_severity=highest,
        short_text_capped=capped,
        long_text_cleared=long_cleared,
    )
