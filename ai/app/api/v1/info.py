"""Thông tin service và trạng thái thật của từng thành phần AI."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app import __version__
from app.audio import AudioProcessor
from app.config import Settings, get_settings
from app.language import SUPPORTED_LANGUAGES, classifier_for, rules_for
from app.risk import config_for
from app.schemas import ComponentStatus, LanguageInfo, PipelineComponents, ServiceInfo

router = APIRouter(tags=["Info"])

# Thành phần nào chưa có code nạp thì báo NOT_IMPLEMENTED, không báo UNAVAILABLE, để không ai hiểu nhầm là chỉ thiếu
# artifact. Tiếng Anh: Rule Engine có từ bước E7, NLP Model nạp từ bước E9.
_IMPLEMENTED_NLP_LANGUAGES = {"vi", "en"}
_IMPLEMENTED_RULE_LANGUAGES = {"vi", "en"}


def _language_info(request: Request, language: str, audio: ComponentStatus) -> LanguageInfo:
    state = request.app.state
    service = state.transcription
    classifier = classifier_for(state, language)
    rules = rules_for(state, language)
    stt = ComponentStatus(service.status(language))
    if rules is not None:
        rule_status = ComponentStatus.READY
    else:
        rule_status = (ComponentStatus.UNAVAILABLE if language in _IMPLEMENTED_RULE_LANGUAGES
                       else ComponentStatus.NOT_IMPLEMENTED)
    if classifier is not None:
        nlp_status = ComponentStatus.READY
    elif language not in state.settings.enabled_languages:
        # Ngôn ngữ bị tắt (AI_STT_LANGUAGES=vi): model của nó cố ý không được nạp.
        nlp_status = ComponentStatus.DISABLED
    else:
        nlp_status = (ComponentStatus.UNAVAILABLE if language in _IMPLEMENTED_NLP_LANGUAGES
                      else ComponentStatus.NOT_IMPLEMENTED)
    # Risk Engine cần cả Rule Engine lẫn NLP Model của cùng ngôn ngữ.
    if classifier is not None and rules is not None:
        risk_status = ComponentStatus.READY
    elif nlp_status == ComponentStatus.DISABLED:
        risk_status = ComponentStatus.DISABLED
    elif ComponentStatus.NOT_IMPLEMENTED in (rule_status, nlp_status):
        risk_status = ComponentStatus.NOT_IMPLEMENTED
    else:
        risk_status = ComponentStatus.UNAVAILABLE
    transcriber = service.transcribers.get(language)
    return LanguageInfo(
        components=PipelineComponents(audio_processing=audio, speech_to_text=stt, rule_engine=rule_status,
                                      nlp_model=nlp_status, risk_engine=risk_status),
        stt_model=transcriber.name if transcriber is not None else None,
        nlp_model=classifier.name if classifier is not None else None,
        ruleset_version=rules.version if rules is not None else None,
        risk_engine_version=config_for(language).version,
    )


@router.get("/info")
def info(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> ServiceInfo:
    """Cho backend biết thành phần nào của pipeline đã dùng được, cho từng ngôn ngữ.

    Trạng thái ở đây phải phản ánh đúng thực tế: thành phần nào chưa được triển khai thì báo
    NOT_IMPLEMENTED, thành phần đã triển khai nhưng không dùng được (thiếu ffmpeg, nạp model lỗi)
    thì báo UNAVAILABLE. Không báo READY khi chưa có model hay engine thật.
    ``components``, ``sttModel`` và ``nlpModel`` ở cấp ngoài cùng là của tiếng Việt, giữ nguyên như trước.
    """
    transcriber = request.app.state.transcription.transcriber
    classifier = request.app.state.nlp
    detector = request.app.state.transcription.detector
    audio = ComponentStatus.READY if AudioProcessor.available() else ComponentStatus.UNAVAILABLE
    return ServiceInfo(
        service=settings.service_name,
        version=__version__,
        components=PipelineComponents(
            audio_processing=audio,
            speech_to_text=ComponentStatus.READY if transcriber is not None else ComponentStatus.UNAVAILABLE,
            rule_engine=ComponentStatus.READY,
            nlp_model=ComponentStatus.READY if classifier is not None else ComponentStatus.UNAVAILABLE,
            # Risk Engine cần cả hai đầu vào; thiếu NLP Model thì nó không cho ra kết quả.
            risk_engine=ComponentStatus.READY if classifier is not None else ComponentStatus.UNAVAILABLE,
        ),
        stt_model=transcriber.name if transcriber is not None else None,
        nlp_model=classifier.name if classifier is not None else None,
        languages={language: _language_info(request, language, audio) for language in SUPPORTED_LANGUAGES},
        language_detection=ComponentStatus(request.app.state.transcription.detector_status),
        language_detection_model=detector.name if detector is not None else None,
    )
