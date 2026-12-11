"""Constants and helpers shared by the tests."""

import os

API_KEY = "test-api-key-0123456789"

# Must be set before app.main is imported: the app reads its settings at import time.
os.environ["AI_API_KEY"] = API_KEY
# Many tests start the app (its startup runs). Loading the English Whisper model and the language detector in each of
# them would only use memory: in tests they are loaded when a test actually asks for English or language=auto.
os.environ.setdefault("AI_STT_LAZY_LOAD_EN", "true")

from app.config import Settings  # noqa: E402

# Spoken by a speech synthesiser to make test audio. Synthetic speech only shows that the pipeline
# runs end to end; it is not evidence of accuracy on real phone calls.
SPEECH_TEXT = "Tôi gọi từ ngân hàng. Tài khoản của anh đang có vấn đề. Anh đọc mã OTP tôi vừa gửi."
# The same sentence in English, for the English speech-to-text and language detection tests.
SPEECH_TEXT_EN = "I am calling from your bank. There is a problem with your account. Read me the code we just sent."


def make_settings(**overrides) -> Settings:
    return Settings(api_key=API_KEY, **overrides)


def expected_model_name() -> str:
    """Name the service reports for the model under test (set AI_WHISPER_MODEL to test another model)."""
    from app.stt import model_label

    settings = make_settings()
    return f"faster-whisper/{model_label(settings.whisper_model)} ({settings.whisper_compute_type}, cpu)"
