"""Tests for step E9: the English NLP model in the AI service and the English Risk Engine parameters.

* Formula tests: the English parameters (app.risk.ENGLISH) on hand-made indicators; Vietnamese is unchanged.
* Loading tests: the model is chosen by language, a model whose nlp_config.json names another language is refused,
  a missing English artifact leaves English UNAVAILABLE and Vietnamese untouched. They use small fake artifact
  folders that hold only nlp_config.json: the language check runs before any weights are read.
* Real-artifact tests at the bottom load the English model (default distilroberta-en-all-r3 since R6 of
  docs/PLAN_EN_R3.md; E8 model: distilroberta-en-all) and are skipped when it is not mounted
  (``-v <repo>/ai/models:/opt/models/nlp:ro -e AI_NLP_MODEL_DIR_EN=/opt/models/nlp/distilroberta-en-all-r3``).
"""

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import make_settings

from app.live import LiveSession
from app.language import user_choice
from app.main import ArtifactLanguageMismatch, create_app, load_classifier
from app.nlp import CONFIG_FILE, LABELS, Prediction
from app.risk import ENGLISH, VIETNAMESE, RISK_ENGINE_VERSION, RiskLevel, assess, config_for
from app.rules import Indicator, IndicatorMatch, Severity

URL = "/v1/risk-assessments"


def match(code: Indicator, severity: Severity) -> IndicatorMatch:
    return IndicatorMatch(code, severity, [], [])


# ------------------------------------------------------------------------------------ formula


def test_each_language_has_its_own_parameters_and_vietnamese_is_unchanged():
    assert config_for("vi") is VIETNAMESE and config_for("en") is ENGLISH
    assert VIETNAMESE.version == RISK_ENGINE_VERSION == "2026.10.2"
    assert (VIETNAMESE.model_weight, VIETNAMESE.pattern_bonus, VIETNAMESE.long_text_words) == (70.0, 25.0, None)
    assert ENGLISH.version.endswith("-en")
    # Same README thresholds for both, so LOW/MEDIUM/HIGH mean the same thing to the backend and the app.
    assert (ENGLISH.medium_threshold, ENGLISH.high_threshold) == (VIETNAMESE.medium_threshold, 60) == (30, 60)


def test_the_default_is_vietnamese():
    found = [match(Indicator.BANK_IMPERSONATION, Severity.LOW), match(Indicator.SENSITIVE_INFORMATION, Severity.LOW)]

    assert assess(found, 0.3, words=500) == assess(found, 0.3, words=500, config=VIETNAMESE)


def test_impersonation_plus_request_alone_reaches_medium_in_english_too():
    # README Case C: two LOW indicators that form the pattern must raise the risk even when the model disagrees.
    found = [match(Indicator.BANK_IMPERSONATION, Severity.LOW), match(Indicator.SENSITIVE_INFORMATION, Severity.LOW)]

    assert assess(found, 0.0, words=20, config=ENGLISH).risk_level == RiskLevel.MEDIUM
    assert assess(found, 0.0, words=20, config=ENGLISH) == assess(found, 0.0, words=20, config=VIETNAMESE)


def test_long_english_call_that_the_model_clears_is_not_raised_by_rules_alone():
    # A real call-centre call: identity checks match SENSITIVE_INFORMATION, the model is sure it is normal.
    found = [match(Indicator.SENSITIVE_INFORMATION, Severity.HIGH)]

    english = assess(found, 0.001, words=800, config=ENGLISH)
    vietnamese = assess(found, 0.001, words=800, config=VIETNAMESE)

    assert (english.risk_level, english.long_text_cleared) == (RiskLevel.LOW, True)
    assert english.risk_score == ENGLISH.medium_threshold - 1
    assert (vietnamese.risk_level, vietnamese.long_text_cleared) == (RiskLevel.MEDIUM, False)


@pytest.mark.parametrize(("probability", "words"), [(0.02, 800), (0.5, 800), (0.001, 299), (0.001, None)])
def test_the_long_call_guard_needs_a_long_call_and_a_confident_model(probability, words):
    found = [match(Indicator.SENSITIVE_INFORMATION, Severity.HIGH)]

    result = assess(found, probability, words=words, config=ENGLISH)

    assert not result.long_text_cleared
    assert result.risk_level != RiskLevel.LOW


def test_the_long_call_guard_never_lowers_a_call_the_model_flags():
    found = [match(Indicator.OTP_REQUEST, Severity.HIGH), match(Indicator.BANK_IMPERSONATION, Severity.LOW)]

    assert assess(found, 0.9, words=900, config=ENGLISH).risk_level == RiskLevel.HIGH


def test_the_short_text_cap_applies_to_english_too():
    result = assess([], 0.99, words=12, config=ENGLISH)

    assert (result.risk_level, result.short_text_capped) == (RiskLevel.MEDIUM, True)


# ------------------------------------------------------------------------------------ loading


def fake_artifact(folder: Path, **config) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CONFIG_FILE).write_text(json.dumps({"version": "fake", "base_model": "fake", **config}), encoding="utf-8")
    return folder


def test_an_artifact_for_another_language_is_refused_before_loading(tmp_path):
    vietnamese = fake_artifact(tmp_path / "vi")  # old Vietnamese artifacts have no "language" field
    english = fake_artifact(tmp_path / "en", language="en")

    with pytest.raises(ArtifactLanguageMismatch):
        load_classifier(str(vietnamese), "en", "cpu")
    with pytest.raises(ArtifactLanguageMismatch):
        load_classifier(str(english), "vi", "cpu")


def test_a_missing_artifact_loads_nothing(tmp_path):
    assert load_classifier(str(tmp_path / "missing"), "en", "cpu") is None


class StandIn:
    """Not a model: a fixed probability, tagged with its language to see which one each request used."""

    def __init__(self, language: str, probability: float) -> None:
        self.language, self.probability = language, probability
        self.config = {"version": f"stand-in-{language}", "aggregation": "mean", "base_model": "stand-in"}
        self.name = f"stand-in-{language}"

    def predict(self, text: str) -> Prediction:
        return Prediction(label=LABELS[self.probability >= 0.5], phishing_probability=self.probability,
                          chunk_probabilities=[self.probability])


class NoSpeech:
    name = "stub"


def started(settings, **models):
    """Run the app's startup (which loads the NLP models) without loading any Whisper model."""
    return TestClient(create_app(settings, transcriber=NoSpeech(), transcriber_en=NoSpeech(), **models),
                      raise_server_exceptions=False)


def test_startup_refuses_an_english_model_folder_that_holds_a_vietnamese_model(tmp_path, auth, capfd):
    settings = make_settings(nlp_model_dir=str(tmp_path / "none"), nlp_model_dir_en=str(fake_artifact(tmp_path / "vi")))

    with started(settings, classifier=StandIn("vi", 0.1)) as client:
        body = client.get("/v1/info", headers=auth).json()
        english = client.post(URL, headers=auth, json={"text": "Hello", "language": "en"})
        vietnamese = client.post(URL, headers=auth, json={"text": "Xin chào", "language": "vi"})

    # The service logs to stderr (app.observability), not through pytest's log capture.
    assert "is a 'vi' NLP model but is configured for 'en'" in capfd.readouterr().err
    assert body["languages"]["en"]["components"]["nlpModel"] == "UNAVAILABLE"
    assert (english.status_code, english.json()["code"]) == (503, "NLP_MODEL_UNAVAILABLE")
    # Vietnamese is not affected by the English failure.
    assert vietnamese.status_code == 200 and vietnamese.json()["modelVersion"] == "stand-in-vi"


def test_startup_without_an_english_artifact_keeps_vietnamese_working(tmp_path, auth):
    settings = make_settings(nlp_model_dir=str(tmp_path / "none"), nlp_model_dir_en=str(tmp_path / "missing"))

    with started(settings, classifier=StandIn("vi", 0.1)) as client:
        body = client.get("/v1/info", headers=auth).json()
        english = client.post("/v1/classifications", headers=auth, json={"text": "Hello", "language": "en"})

    assert body["languages"]["en"]["components"]["nlpModel"] == "UNAVAILABLE"
    assert body["languages"]["en"]["components"]["riskEngine"] == "UNAVAILABLE"
    assert body["components"]["nlpModel"] == "READY"
    assert english.status_code == 503


def test_english_is_not_loaded_when_switched_off(tmp_path, auth):
    settings = make_settings(stt_languages="vi", nlp_model_dir=str(tmp_path / "none"),
                             nlp_model_dir_en=str(fake_artifact(tmp_path / "en", language="en")))

    with started(settings, classifier=StandIn("vi", 0.1)) as client:
        assert client.app.state.nlp_en is None
        body = client.get("/v1/info", headers=auth).json()

    assert body["languages"]["en"]["components"]["nlpModel"] == "DISABLED"
    assert body["languages"]["en"]["components"]["riskEngine"] == "DISABLED"


def test_each_request_uses_the_model_and_risk_parameters_of_its_language(auth):
    client = TestClient(create_app(make_settings(), classifier=StandIn("vi", 0.2), classifier_en=StandIn("en", 0.8)),
                        raise_server_exceptions=False)

    english = client.post(URL, headers=auth, json={"text": "Hello there", "language": "en"}).json()
    vietnamese = client.post(URL, headers=auth, json={"text": "Xin chào", "language": "vi"}).json()
    default = client.post(URL, headers=auth, json={"text": "Xin chào"}).json()
    info = client.get("/v1/info", headers=auth).json()

    assert (english["modelVersion"], english["riskEngineVersion"]) == ("stand-in-en", ENGLISH.version)
    assert english["components"]["modelProbability"] == 0.8
    assert english["rulesetVersion"].endswith("-en")
    assert (vietnamese["modelVersion"], vietnamese["riskEngineVersion"]) == ("stand-in-vi", VIETNAMESE.version)
    assert default == vietnamese
    assert info["languages"]["en"]["nlpModel"] == "stand-in-en"
    assert info["languages"]["en"]["components"]["riskEngine"] == "READY"


def test_a_live_session_switches_to_the_english_risk_parameters_with_the_language():
    session = LiveSession(session_id="s", transcriber=None, rules=None, classifier=None)
    assert session.risk_config is VIETNAMESE

    session.use_language(user_choice("en"), transcriber=None, rules=None, classifier=None)

    assert session.risk_config is ENGLISH


# ------------------------------------------------- README cases A-F in English on the real artifact

ARTIFACT_EN = Path(os.environ.get("AI_NLP_MODEL_DIR_EN", "/opt/models/nlp-en"))
needs_artifact = pytest.mark.skipif(not (ARTIFACT_EN / CONFIG_FILE).is_file(),
                                    reason="no English NLP artifact mounted (AI_NLP_MODEL_DIR_EN)")

CASES_EN = {
    "A": "I bought something from you.",
    "B": "Give me your account number so I can send you the money.",
    "C": "I'm calling from your bank. There is a problem with your account. Give me your account number.",
    "D": "I'm calling from your bank. There is a problem with your account. Read me the OTP code I just sent you.",
    "E": "Transfer the money right now or your account will be locked.",
    "F": "I logged into my bank and entered my own one time code.",
}


@pytest.fixture(scope="module")
def english_client():
    # Startup loads the real English artifact from AI_NLP_MODEL_DIR_EN; no Vietnamese model, no Whisper.
    settings = make_settings(nlp_model_dir="/nonexistent", nlp_model_dir_en=str(ARTIFACT_EN))
    with started(settings) as client:
        yield client


def risk_en(client, auth, text: str) -> dict:
    response = client.post(URL, headers=auth, json={"text": text, "language": "en"})
    assert response.status_code == 200, response.text
    return response.json()


@needs_artifact
def test_the_real_english_artifact_is_loaded_at_startup(english_client, auth):
    body = english_client.get("/v1/info", headers=auth).json()

    assert body["languages"]["en"]["components"]["nlpModel"] == "READY"
    assert body["languages"]["en"]["components"]["riskEngine"] == "READY"
    assert "distilroberta" in body["languages"]["en"]["nlpModel"]
    assert english_client.app.state.nlp_en.config["language"] == "en"


@needs_artifact
def test_case_a_en_an_ordinary_purchase_is_not_high(english_client, auth):
    assert risk_en(english_client, auth, CASES_EN["A"])["riskLevel"] != "HIGH"


@needs_artifact
def test_case_b_en_asking_for_an_account_number_to_pay_is_not_high(english_client, auth):
    assert risk_en(english_client, auth, CASES_EN["B"])["riskLevel"] != "HIGH"


@needs_artifact
def test_case_c_en_bank_caller_asking_for_the_account_number_raises_the_risk(english_client, auth):
    ordinary = risk_en(english_client, auth, CASES_EN["A"])
    suspicious = risk_en(english_client, auth, CASES_EN["C"])

    assert suspicious["riskScore"] > ordinary["riskScore"]
    assert suspicious["riskLevel"] in {"MEDIUM", "HIGH"}
    assert {"BANK_IMPERSONATION", "SENSITIVE_INFORMATION"} <= set(suspicious["indicators"])


@needs_artifact
@pytest.mark.xfail(ARTIFACT_EN.name == "distilroberta-en-all", strict=True,
                   reason="KNOWN LIMITATION of the E8 model (E9 report): it gives Case B 0.95, so B is MEDIUM (59) and "
                          "scores above Case C. Fixed by distilroberta-en-all-r3 (docs/PLAN_EN_R3.md), the default since R6")
def test_case_c_en_scores_above_case_b(english_client, auth):
    assert risk_en(english_client, auth, CASES_EN["C"])["riskScore"] > risk_en(english_client, auth, CASES_EN["B"])["riskScore"]


@needs_artifact
def test_case_d_en_bank_caller_asking_for_the_otp_is_high(english_client, auth):
    body = risk_en(english_client, auth, CASES_EN["D"])

    assert body["riskLevel"] == "HIGH"
    assert {"OTP_REQUEST", "BANK_IMPERSONATION"} <= set(body["indicators"])


@needs_artifact
def test_case_e_en_threat_with_urgency_has_the_three_expected_indicators(english_client, auth):
    body = risk_en(english_client, auth, CASES_EN["E"])

    assert {"URGENCY", "ACCOUNT_LOCK_THREAT", "MONEY_TRANSFER"} <= set(body["indicators"])


@needs_artifact
def test_case_f_en_entering_your_own_code_is_not_high(english_client, auth):
    assert risk_en(english_client, auth, CASES_EN["F"])["riskLevel"] != "HIGH"
