"""Tests for English call support, step E1: the language parameter, English speech-to-text, language detection.

Stand-ins replace Whisper here to check the API contract and the routing between languages; they say nothing about
recognition quality. The tests marked ``model`` at the bottom run the real English Whisper model and the real
language detection model on synthesised speech (espeak-ng): that proves the pipeline runs, not that it is accurate on
real calls (step E2 measures that).
"""

from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.language import (LanguageDecision, LanguageSource, UncertainReason, WindowVote, decide, fallback,
                          pick_windows, user_choice)
from app.main import create_app
from app.stt import Segment, Transcript, WhisperTranscriber
from helpers import API_KEY, make_settings

URL = "/v1/transcriptions"
SR = 16_000


class StubTranscriber:
    """Not Whisper: answers with a fixed text in its language and records each call."""

    def __init__(self, language: str, text: str) -> None:
        self.language, self.text = language, text
        self.name = f"stub-{language}"
        self.calls = 0

    def transcribe(self, wav_path: Path) -> Transcript:
        self.calls += 1
        return Transcript(text=self.text, language=self.language, segments=[Segment(0.0, 1.0, self.text)])

    def transcribe_samples(self, samples: np.ndarray) -> Transcript:
        self.calls += 1
        return Transcript(text=self.text, language=self.language, segments=[])


class StubDetector:
    """Not a model: returns a fixed decision and records what it was asked."""

    name = "stub-detector"

    def __init__(self, decision: LanguageDecision) -> None:
        self.decision = decision
        self.calls = 0

    def detect_file(self, wav_path: Path) -> LanguageDecision:
        self.calls += 1
        return self.decision

    def detect(self, samples: np.ndarray) -> LanguageDecision:
        self.calls += 1
        return self.decision


class BrokenDetector(StubDetector):
    def detect_file(self, wav_path: Path) -> LanguageDecision:
        raise RuntimeError("detector crashed")


AUTO_EN = LanguageDecision("en", LanguageSource.AUTO, "en", 0.97)


def make_client(vi=None, en=None, detector=None, **settings) -> TestClient:
    app = create_app(make_settings(**settings), transcriber=vi, transcriber_en=en, language_detector=detector)
    return TestClient(app, raise_server_exceptions=False)


def upload(client, auth, path: Path, language: str | None = None):
    data = {} if language is None else {"language": language}
    return client.post(URL, headers=auth, data=data,
                       files={"audio": ("call.wav", path.read_bytes(), "application/octet-stream")})


# ------------------------------------------------------------------------------- decision rule


def votes(*pairs) -> list[WindowVote]:
    return [WindowVote(float(index * 30), language, probability) for index, (language, probability) in enumerate(pairs)]


def test_windows_that_agree_with_high_probability_are_accepted():
    decision = decide(votes(("en", 0.97), ("en", 0.91), ("en", 0.88)), threshold=0.8)

    assert (decision.language, decision.source, decision.confirmation_required) == ("en", LanguageSource.AUTO, False)
    assert decision.probability == pytest.approx((0.97 + 0.91 + 0.88) / 3, abs=1e-4)
    assert decision.reason is None


def test_low_average_probability_falls_back_to_vietnamese_and_asks_the_user():
    decision = decide(votes(("en", 0.7), ("en", 0.75)), threshold=0.8)

    assert (decision.language, decision.source) == ("vi", LanguageSource.FALLBACK)
    assert decision.detected_language == "en"
    assert decision.confirmation_required and decision.reason == UncertainReason.LOW_PROBABILITY


def test_windows_that_disagree_are_uncertain_even_with_high_probabilities():
    decision = decide(votes(("en", 0.99), ("vi", 0.99), ("en", 0.99)), threshold=0.8)

    assert (decision.language, decision.source) == ("vi", LanguageSource.FALLBACK)
    assert decision.detected_language == "en"  # the majority, reported for information only
    assert decision.reason == UncertainReason.WINDOWS_DISAGREE


def test_a_language_other_than_vi_or_en_is_never_used():
    decision = decide(votes(("zh", 0.99)), threshold=0.8)

    assert (decision.language, decision.detected_language) == ("vi", "zh")
    assert decision.reason == UncertainReason.UNSUPPORTED_LANGUAGE and decision.confirmation_required


def test_no_speech_means_no_vote_and_a_fallback():
    decision = decide([], threshold=0.8)

    assert (decision.language, decision.source, decision.reason) == ("vi", LanguageSource.FALLBACK,
                                                                      UncertainReason.NO_SPEECH)
    assert decision.detected_language is None and decision.probability is None


def test_vietnamese_detected_with_confidence_is_auto():
    decision = decide(votes(("vi", 0.95)), threshold=0.8)

    assert (decision.language, decision.source, decision.confirmation_required) == ("vi", LanguageSource.AUTO, False)


def test_threshold_is_inclusive():
    assert decide(votes(("en", 0.8)), threshold=0.8).source == LanguageSource.AUTO


# ------------------------------------------------------------------------------- window choice


def test_short_speech_is_one_window():
    speech = np.zeros(10 * SR, dtype=np.float32)

    windows = pick_windows(speech, count=3, window_seconds=30)

    assert [(start, len(chunk)) for start, chunk in windows] == [(0, 10 * SR)]


def test_long_speech_gets_windows_spread_from_start_to_end():
    speech = np.arange(300 * SR, dtype=np.float32)

    windows = pick_windows(speech, count=3, window_seconds=30)

    assert [start for start, _ in windows] == [0, 135 * SR, 270 * SR]
    assert all(len(chunk) == 30 * SR for _, chunk in windows)
    assert windows[-1][1][-1] == speech[-1]  # the last window reaches the end of the call


def test_windows_do_not_overlap_when_speech_is_only_a_little_longer_than_one_window():
    speech = np.zeros(45 * SR, dtype=np.float32)

    windows = pick_windows(speech, count=3, window_seconds=30)

    assert len(windows) == 1
    assert len(windows[0][1]) == 30 * SR


# -------------------------------------------------------------------------------------- config


def test_languages_default_to_vietnamese_and_english():
    settings = make_settings()

    assert settings.enabled_languages == ("vi", "en")
    assert settings.whisper_language == "vi"
    assert settings.language_detection_threshold == 0.8


@pytest.mark.parametrize("value", ["en", "vi,fr", "", "fr"])
def test_unknown_languages_or_missing_vietnamese_are_rejected(value):
    with pytest.raises(ValidationError):
        Settings(api_key=API_KEY, stt_languages=value)


def test_english_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("AI_STT_LANGUAGES", "vi")

    assert Settings().enabled_languages == ("vi",)


# ------------------------------------------------------------------------- transcription API


def test_without_a_language_the_vietnamese_model_is_used_as_before(auth, samples):
    vi, en = StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello")
    client = make_client(vi, en)

    response = upload(client, auth, samples["speech.wav"])

    assert response.status_code == 200
    body = response.json()
    assert (body["transcript"], body["language"], body["sttModel"]) == ("xin chào", "vi", "stub-vi")
    assert body["languageSource"] == "DEFAULT"
    assert body["detectedLanguage"] is None and body["languageProbability"] is None
    assert body["languageConfirmationRequired"] is False
    assert body["processing"]["languageDetectionMs"] is None
    assert (vi.calls, en.calls) == (1, 0)


def test_language_vi_is_the_users_choice(auth, samples):
    vi = StubTranscriber("vi", "xin chào")
    client = make_client(vi, StubTranscriber("en", "hello"))

    body = upload(client, auth, samples["speech.wav"], "vi").json()

    assert (body["language"], body["languageSource"], body["sttModel"]) == ("vi", "USER", "stub-vi")


def test_language_en_uses_the_english_model(auth, samples):
    vi, en = StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello there")
    client = make_client(vi, en)

    response = upload(client, auth, samples["speech.wav"], "en")

    assert response.status_code == 200
    body = response.json()
    assert (body["transcript"], body["language"], body["sttModel"], body["languageSource"]) == (
        "hello there", "en", "stub-en", "USER")
    assert (vi.calls, en.calls) == (0, 1)


# An empty form field is treated by FastAPI as not sent, i.e. the default (vi).
@pytest.mark.parametrize("value", ["fr", "EN", "vietnamese", "auto-detect"])
def test_an_unknown_language_is_a_validation_error(auth, samples, value):
    vi = StubTranscriber("vi", "xin chào")
    client = make_client(vi, StubTranscriber("en", "hello"))

    response = upload(client, auth, samples["speech.wav"], value)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_FAILED"
    assert response.json()["fieldErrors"][0]["field"] == "language"
    assert vi.calls == 0


def test_english_without_an_english_model_is_503_and_never_falls_back_to_vietnamese(auth, samples):
    vi = StubTranscriber("vi", "xin chào")
    client = make_client(vi, en=None)

    response = upload(client, auth, samples["speech.wav"], "en")

    assert (response.status_code, response.json()["code"]) == (503, "STT_UNAVAILABLE")
    assert "'en'" in response.json()["message"]
    assert vi.calls == 0


def test_english_switched_off_in_the_settings_is_503(auth, samples):
    client = make_client(StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello"), stt_languages="vi")

    response = upload(client, auth, samples["speech.wav"], "en")

    assert (response.status_code, response.json()["code"]) == (503, "STT_UNAVAILABLE")


def test_vietnamese_still_works_when_the_english_model_cannot_be_loaded(auth, samples):
    vi = StubTranscriber("vi", "xin chào")
    app = create_app(make_settings(whisper_model_en="/no/such/english/model", language_detector_model="/no/such/detector",
                                   stt_lazy_load_en=False), transcriber=vi)

    # Entering the context runs the real startup, including the failed English model load.
    with TestClient(app, raise_server_exceptions=False) as client:
        assert upload(client, auth, samples["speech.wav"]).json()["transcript"] == "xin chào"
        assert upload(client, auth, samples["speech.wav"], "vi").status_code == 200
        assert upload(client, auth, samples["speech.wav"], "en").json()["code"] == "STT_UNAVAILABLE"
        info = client.get("/v1/info", headers=auth).json()
    assert info["components"]["speechToText"] == "READY"
    assert info["languages"]["en"]["components"]["speechToText"] == "UNAVAILABLE"
    assert info["languageDetection"] == "UNAVAILABLE"


def test_lazy_loading_loads_the_english_model_once_on_first_use(auth, samples):
    en = StubTranscriber("en", "hello")
    loads = []
    client = make_client(StubTranscriber("vi", "xin chào"))
    service = client.app.state.transcription
    service.load_lazily("en", lambda: loads.append(1) or en)

    assert client.get("/v1/info", headers=auth).json()["languages"]["en"]["components"]["speechToText"] == "NOT_LOADED"
    assert upload(client, auth, samples["speech.wav"], "vi").status_code == 200
    assert loads == []
    assert upload(client, auth, samples["speech.wav"], "en").json()["transcript"] == "hello"
    assert upload(client, auth, samples["speech.wav"], "en").status_code == 200
    assert loads == [1]


def test_a_lazy_load_that_fails_is_503_and_is_not_retried_on_every_request(auth, samples):
    attempts = []

    def broken():
        attempts.append(1)
        raise RuntimeError("out of memory")

    client = make_client(StubTranscriber("vi", "xin chào"))
    client.app.state.transcription.load_lazily("en", broken)

    for _ in range(2):
        assert upload(client, auth, samples["speech.wav"], "en").json()["code"] == "STT_UNAVAILABLE"
    assert attempts == [1]


# ------------------------------------------------------------------------- automatic detection


def test_auto_uses_the_language_the_detector_found(auth, samples):
    vi, en = StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello")
    detector = StubDetector(AUTO_EN)
    client = make_client(vi, en, detector)

    body = upload(client, auth, samples["speech.wav"], "auto").json()

    assert (body["language"], body["languageSource"], body["detectedLanguage"]) == ("en", "AUTO", "en")
    assert body["languageProbability"] == 0.97 and body["languageConfirmationRequired"] is False
    assert body["processing"]["languageDetectionMs"] >= 0
    assert (detector.calls, vi.calls, en.calls) == (1, 0, 1)


def test_a_lazily_loaded_detector_is_loaded_on_the_first_auto_request(auth, samples):
    detector = StubDetector(AUTO_EN)
    loads = []
    client = make_client(StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello"))
    client.app.state.transcription.load_detector_lazily(lambda: loads.append(1) or detector)

    assert client.get("/v1/info", headers=auth).json()["languageDetection"] == "NOT_LOADED"
    assert upload(client, auth, samples["speech.wav"]).status_code == 200
    assert loads == []
    assert upload(client, auth, samples["speech.wav"], "auto").json()["language"] == "en"
    assert upload(client, auth, samples["speech.wav"], "auto").json()["language"] == "en"
    assert loads == [1] and detector.calls == 2
    assert client.get("/v1/info", headers=auth).json()["languageDetection"] == "READY"


def test_auto_when_uncertain_uses_vietnamese_and_asks_for_confirmation(auth, samples):
    uncertain = decide(votes(("en", 0.6)), threshold=0.8)
    vi, en = StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello")
    client = make_client(vi, en, StubDetector(uncertain))

    body = upload(client, auth, samples["speech.wav"], "auto").json()

    assert (body["language"], body["languageSource"], body["detectedLanguage"]) == ("vi", "FALLBACK", "en")
    assert body["languageConfirmationRequired"] is True
    assert body["languageUncertainReason"] == "LOW_PROBABILITY"
    assert (vi.calls, en.calls) == (1, 0)


def test_auto_without_a_detector_falls_back_to_vietnamese(auth, samples):
    client = make_client(StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello"), detector=None)

    body = upload(client, auth, samples["speech.wav"], "auto").json()

    assert (body["language"], body["languageSource"], body["languageUncertainReason"]) == (
        "vi", "FALLBACK", "DETECTOR_UNAVAILABLE")
    assert body["languageConfirmationRequired"] is True


def test_a_detector_crash_is_a_fallback_not_an_error(auth, samples):
    client = make_client(StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello"),
                         BrokenDetector(AUTO_EN))

    response = upload(client, auth, samples["speech.wav"], "auto")

    assert response.status_code == 200
    assert response.json()["languageUncertainReason"] == "DETECTOR_FAILED"
    assert "detector crashed" not in response.text


def test_auto_detecting_english_without_an_english_model_is_503(auth, samples):
    vi = StubTranscriber("vi", "xin chào")
    client = make_client(vi, en=None, detector=StubDetector(AUTO_EN))

    response = upload(client, auth, samples["speech.wav"], "auto")

    assert (response.status_code, response.json()["code"]) == (503, "STT_UNAVAILABLE")
    assert vi.calls == 0  # English audio is never sent to the Vietnamese model


def test_fallback_helper_always_asks_for_confirmation():
    assert fallback(UncertainReason.NO_SPEECH).confirmation_required
    assert not user_choice("en").confirmation_required


# --------------------------------------------------------------- analysis APIs and /v1/info


class FixedClassifier:
    """Not a model: always the same probability."""

    config = {"version": "stand-in", "aggregation": "top2"}
    name = "stand-in"

    def predict(self, text):
        from app.nlp import Prediction

        return Prediction(label="NORMAL", phishing_probability=0.1, chunk_probabilities=[0.1])


@pytest.mark.parametrize(("url", "code"), [
    ("/v1/classifications", "NLP_MODEL_UNAVAILABLE"),
    ("/v1/risk-assessments", "NLP_MODEL_UNAVAILABLE"),
])
def test_english_model_analysis_is_refused_until_the_english_model_exists(auth, url, code):
    client = TestClient(create_app(make_settings(), classifier=FixedClassifier()), raise_server_exceptions=False)
    text = "I'm calling from your bank. Read me the code we just sent."

    english = client.post(url, headers=auth, json={"text": text, "language": "en"})
    vietnamese = client.post(url, headers=auth, json={"text": "Tôi gọi từ ngân hàng.", "language": "vi"})
    default = client.post(url, headers=auth, json={"text": "Tôi gọi từ ngân hàng."})

    assert (english.status_code, english.json()["code"]) == (503, code)
    assert "riskScore" not in english.json() and "indicators" not in english.json()
    assert vietnamese.status_code == default.status_code == 200
    assert vietnamese.json() == default.json()


def test_english_indicators_use_the_english_rules_never_the_vietnamese_ones(auth):
    client = TestClient(create_app(make_settings(), classifier=FixedClassifier()), raise_server_exceptions=False)
    text = "I'm calling from your bank. There's a problem with your account. Read me the code we just sent."

    english = client.post("/v1/indicators", headers=auth, json={"text": text, "language": "en"}).json()
    as_vietnamese = client.post("/v1/indicators", headers=auth, json={"text": text, "language": "vi"}).json()

    assert english["rulesetVersion"].endswith("-en")
    assert {i["code"]: i["severity"] for i in english["indicators"]}["OTP_REQUEST"] == "HIGH"
    assert all(rule.startswith("EN-") for i in english["indicators"] for rule in i["ruleIds"])
    assert as_vietnamese["rulesetVersion"] != english["rulesetVersion"]


def test_english_custom_patterns_are_normalized_the_english_way(auth):
    client = TestClient(create_app(make_settings(), classifier=FixedClassifier()), raise_server_exceptions=False)
    pattern = {"id": "p1", "indicatorCode": "FINANCIAL_BAIT", "phrase": "you've been pre-selected"}

    response = client.post("/v1/indicators", headers=auth, json={
        "text": "Good news, you have been pre selected for a grant.", "language": "en", "customPatterns": [pattern]})

    assert "CUSTOM-p1" in [rule for i in response.json()["indicators"] for rule in i["ruleIds"]]


def test_english_risk_is_refused_even_with_an_english_model_while_english_rules_are_missing(auth):
    app = create_app(make_settings(), classifier=FixedClassifier())
    app.state.nlp_en = FixedClassifier()
    app.state.rules_en = None
    client = TestClient(app, raise_server_exceptions=False)

    response = client.post("/v1/risk-assessments", headers=auth, json={"text": "Hello", "language": "en"})

    assert (response.status_code, response.json()["code"]) == (503, "RULE_ENGINE_UNAVAILABLE")


@pytest.mark.parametrize("url", ["/v1/indicators", "/v1/classifications", "/v1/risk-assessments"])
def test_an_unknown_text_language_is_a_validation_error(auth, url):
    client = TestClient(create_app(make_settings(), classifier=FixedClassifier()), raise_server_exceptions=False)

    response = client.post(url, headers=auth, json={"text": "Bonjour", "language": "fr"})

    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_FAILED")


def test_info_reports_each_language_separately(auth):
    client = make_client(StubTranscriber("vi", "x"), StubTranscriber("en", "y"), StubDetector(AUTO_EN))

    body = client.get("/v1/info", headers=auth).json()

    assert body["languages"]["vi"]["components"] == body["components"]
    assert body["languages"]["vi"]["sttModel"] == body["sttModel"] == "stub-vi"
    assert body["languages"]["en"]["components"] == {
        "audioProcessing": "READY",
        "speechToText": "READY",
        # English rules exist since step E7 and the English model is loaded since step E9, but this client has no
        # English artifact: the model and the Risk Engine that needs it are UNAVAILABLE, never READY.
        "ruleEngine": "READY",
        "nlpModel": "UNAVAILABLE",
        "riskEngine": "UNAVAILABLE",
    }
    assert body["languages"]["en"]["riskEngineVersion"].endswith("-en")
    assert body["languages"]["vi"]["riskEngineVersion"] == "2026.10.2"
    assert body["languages"]["en"]["sttModel"] == "stub-en"
    assert (body["languageDetection"], body["languageDetectionModel"]) == ("READY", "stub-detector")


def test_info_reports_english_as_disabled_when_switched_off(auth):
    client = make_client(StubTranscriber("vi", "x"), stt_languages="vi")

    body = client.get("/v1/info", headers=auth).json()

    assert body["languages"]["en"]["components"]["speechToText"] == "DISABLED"
    assert body["languages"]["en"]["components"]["nlpModel"] == "DISABLED"


# ------------------------------------------------------------------- live decoding limit


class RecordingWhisperModel:
    """Replaces faster_whisper.WhisperModel to see the decoding options, without loading a model."""

    def __init__(self, *args, **kwargs) -> None:
        self.options = []

    def transcribe(self, audio, **options):
        self.options.append(options)
        return iter([]), None


@pytest.mark.parametrize(("language", "seconds", "limit"), [("vi", 5, 32 + 80), ("en", 5, 32 + 50),
                                                            ("vi", 15, 32 + 240), ("en", 15, 32 + 150)])
def test_live_token_limit_depends_on_the_language(monkeypatch, language, seconds, limit):
    monkeypatch.setattr("app.stt.WhisperModel", RecordingWhisperModel)
    transcriber = WhisperTranscriber(model="any", compute_type="int8", language=language, beam_size=5, cpu_threads=0)

    transcriber.transcribe_samples(np.zeros(seconds * SR, dtype=np.float32))

    options = transcriber._model.options[-1]
    assert options["max_new_tokens"] == limit
    assert options["language"] == language


def test_vietnamese_live_limit_is_unchanged_from_before_english_support(monkeypatch):
    monkeypatch.setattr("app.stt.WhisperModel", RecordingWhisperModel)
    transcriber = WhisperTranscriber(model="any", compute_type="int8", language="vi", beam_size=5, cpu_threads=0)

    # The formula before E1 was 32 + int(seconds * 16).
    assert [transcriber.live_token_limit(s) for s in (0.5, 2.3, 7.9)] == [32 + int(s * 16) for s in (0.5, 2.3, 7.9)]


# ---------------------------------------------------------------------------- live sessions


class KeywordClassifier:
    config = {"version": "stand-in", "aggregation": "top2"}
    name = "stand-in"

    def encode(self, text):
        return [[ord(char) for char in text[:40]]]

    def chunk_probabilities(self, windows):
        return [0.01 for _ in windows]


def tone(seconds: float) -> bytes:
    t = np.arange(int(seconds * SR)) / SR
    return (np.sin(2 * np.pi * 300 * t) * 8000).astype("<i2").tobytes()


def silence(seconds: float) -> bytes:
    return bytes(int(seconds * SR) * 2)


def live_client(vi=None, en=None, detector=None, **settings) -> TestClient:
    app = create_app(make_settings(**settings), transcriber=vi, classifier=KeywordClassifier(), transcriber_en=en,
                     language_detector=detector)
    return TestClient(app)


def closing_event(client, url):
    with client.websocket_connect(url, headers={"X-API-Key": API_KEY}) as websocket:
        event = websocket.receive_json()
        with pytest.raises(WebSocketDisconnect) as closed:
            websocket.receive_json()
    return event, closed.value.code


def test_live_english_is_refused_while_english_analysis_does_not_exist():
    client = live_client(StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello"))

    event, code = closing_event(client, "/v1/live-sessions?language=en")

    assert event["type"] == "error" and event["code"] == "NLP_MODEL_UNAVAILABLE"
    assert "'en'" in event["message"]
    assert code == 4503


def test_live_english_without_an_english_model_reports_speech_to_text_first():
    client = live_client(StubTranscriber("vi", "xin chào"), en=None)

    event, code = closing_event(client, "/v1/live-sessions?language=en")

    assert (event["code"], code) == ("STT_UNAVAILABLE", 4503)


def test_live_unknown_language_is_a_protocol_error():
    client = live_client(StubTranscriber("vi", "xin chào"))

    event, code = closing_event(client, "/v1/live-sessions?language=fr")

    assert (event["code"], code) == ("INVALID_LANGUAGE", 4400)


def test_live_without_language_is_vietnamese_as_before():
    client = live_client(StubTranscriber("vi", "xin chào"), StubTranscriber("en", "hello"))

    with client.websocket_connect("/v1/live-sessions", headers={"X-API-Key": API_KEY}) as websocket:
        ready = websocket.receive_json()
        websocket.send_text('{"type": "end"}')
        final = websocket.receive_json()

    assert (ready["language"], ready["languageSource"], ready["sttModel"]) == ("vi", "DEFAULT", "stub-vi")
    assert (final["language"], final["languageSource"]) == ("vi", "DEFAULT")


def test_live_auto_holds_speech_until_enough_is_heard_then_locks_the_language():
    vi = StubTranscriber("vi", "xin chào")
    detector = StubDetector(LanguageDecision("vi", LanguageSource.AUTO, "vi", 0.93))
    client = live_client(vi, StubTranscriber("en", "hello"), detector, live_language_detection_seconds=2)

    with client.websocket_connect("/v1/live-sessions?language=auto", headers={"X-API-Key": API_KEY}) as websocket:
        ready = websocket.receive_json()
        websocket.send_bytes(b"\x00" + tone(1.2) + silence(1))  # first utterance: not enough speech yet
        websocket.send_bytes(b"\x00" + tone(1.2) + silence(1))  # second: enough, language is detected
        events = [websocket.receive_json() for _ in range(5)]
        websocket.send_text('{"type": "end"}')
        final = websocket.receive_json()

    assert (ready["language"], ready["sttModel"]) == (None, None)
    assert [event["type"] for event in events] == ["language", "transcript", "risk", "transcript", "risk"]
    language = events[0]
    assert (language["language"], language["languageSource"], language["languageProbability"]) == ("vi", "AUTO", 0.93)
    assert detector.calls == 1 and vi.calls == 2
    assert (final["language"], final["languageSource"]) == ("vi", "AUTO")
    assert [turn["text"] for turn in final["turns"]] == ["xin chào", "xin chào"]


def test_live_auto_short_call_detects_on_what_was_heard_at_the_end():
    detector = StubDetector(LanguageDecision("vi", LanguageSource.AUTO, "vi", 0.9))
    client = live_client(StubTranscriber("vi", "alo"), detector=detector)

    with client.websocket_connect("/v1/live-sessions?language=auto", headers={"X-API-Key": API_KEY}) as websocket:
        websocket.receive_json()
        websocket.send_bytes(b"\x01" + tone(1) + silence(0.2))
        websocket.send_text('{"type": "end"}')
        events = [websocket.receive_json() for _ in range(4)]

    assert [event["type"] for event in events] == ["language", "transcript", "risk", "final"]
    assert detector.calls == 1


def test_live_auto_that_detects_english_stops_instead_of_using_vietnamese_rules():
    vi = StubTranscriber("vi", "xin chào")
    client = live_client(vi, StubTranscriber("en", "hello"), StubDetector(AUTO_EN), live_language_detection_seconds=1)

    with client.websocket_connect("/v1/live-sessions?language=auto", headers={"X-API-Key": API_KEY}) as websocket:
        websocket.receive_json()
        websocket.send_bytes(b"\x00" + tone(1.5) + silence(1))
        event = websocket.receive_json()
        with pytest.raises(WebSocketDisconnect) as closed:
            websocket.receive_json()

    assert (event["type"], event["code"], closed.value.code) == ("error", "NLP_MODEL_UNAVAILABLE", 4503)
    assert vi.calls == 0


def test_live_auto_with_no_speech_ends_without_a_language():
    client = live_client(StubTranscriber("vi", "xin chào"), detector=StubDetector(AUTO_EN))

    with client.websocket_connect("/v1/live-sessions?language=auto", headers={"X-API-Key": API_KEY}) as websocket:
        websocket.receive_json()
        websocket.send_bytes(b"\x00" + silence(2))
        websocket.send_text('{"type": "end"}')
        final = websocket.receive_json()

    assert final["type"] == "final" and final["language"] is None and final["riskLevel"] is None


# --------------------------------------------------------- real models on synthesised speech


@pytest.mark.model
def test_real_english_model_transcribes_english_speech(english_whisper, samples, auth, capsys):
    client = make_client(vi=None, en=english_whisper)

    response = upload(client, auth, samples["speech_en.wav"], "en")

    assert response.status_code == 200
    body = response.json()
    with capsys.disabled():
        print(f"\n  english synthetic speech: {body['transcript']!r} ({body['processing']['speechToTextMs']} ms)")
    words = body["transcript"].lower()
    assert body["language"] == "en" and body["sttModel"] == english_whisper.name
    assert "bank" in words and "code" in words


@pytest.mark.model
@pytest.mark.parametrize(("name", "expected"), [("speech_en.wav", "en"), ("speech.wav", "vi")])
def test_real_detector_on_synthesised_speech(language_detector, samples, tmp_path, name, expected, capsys):
    from app.audio import AudioProcessor

    wav = tmp_path / "normalized.wav"
    AudioProcessor(timeout_seconds=60, max_seconds=600).normalize(samples[name], wav)

    decision = language_detector.detect_file(wav)

    with capsys.disabled():
        print(f"\n  {name}: {decision}")
    assert decision.detected_language == expected


@pytest.mark.model
def test_real_detector_says_no_speech_for_silence(language_detector, samples, tmp_path):
    from app.audio import AudioProcessor

    wav = tmp_path / "normalized.wav"
    AudioProcessor(timeout_seconds=60, max_seconds=600).normalize(samples["silence.wav"], wav)

    decision = language_detector.detect_file(wav)

    assert (decision.language, decision.reason) == ("vi", UncertainReason.NO_SPEECH)
