"""Rule Engine tiếng Anh (bước E7): dương tính, âm tính, ngữ cảnh, báo nhầm và trường hợp biên cho mọi dấu hiệu.

Các câu ở đây do Claude viết (tổng hợp), không lấy từ tập test tiếng Anh đã đóng băng ở bước E4.
"""

import pytest

from app.rules import RULESET_VERSION, Indicator, RuleEngine, Severity, Turn
from app.rules_en import RULESET_VERSION_EN, RULES_EN, EnglishRuleEngine, custom_rule_en, normalize
from tools.evaluate_rules import is_suspicious

ENGINE = EnglishRuleEngine()


def found(text: str) -> dict[str, str]:
    return {m.code.value: m.severity.value for m in ENGINE.analyze(text)}


def has(text: str, indicator: Indicator, severity: Severity | None = None) -> bool:
    result = found(text)
    return indicator.value in result and (severity is None or result[indicator.value] == severity.value)


# ------------------------------------------------------------------------- case A–F (CLAUDE.md §31)


def test_case_a_normal_purchase_is_not_high():
    assert found("I'd like to buy your product.") == {}


def test_case_b_asking_for_an_account_number_to_pay_into_it_is_not_flagged():
    result = ENGINE.analyze("Send me your account number so I can transfer the money.")
    assert result == []
    assert not is_suspicious(result)


def test_case_c_bank_caller_asking_for_the_account_number_raises_risk():
    plain = ENGINE.analyze("Give me your account number.")
    framed = ENGINE.analyze("I'm calling from your bank. There's a problem with your account. Give me your account number.")
    assert {m.code for m in framed} >= {Indicator.BANK_IMPERSONATION, Indicator.SENSITIVE_INFORMATION}
    assert len(framed) > len(plain)
    assert all(m.severity != Severity.HIGH for m in framed)


def test_case_d_bank_caller_asking_for_the_code_just_sent_is_high():
    text = "I'm calling from your bank. There's a problem with your account. Read me the code we just sent."
    assert has(text, Indicator.OTP_REQUEST, Severity.HIGH)
    assert is_suspicious(ENGINE.analyze(text))


def test_case_e_transfer_now_or_the_account_is_locked():
    assert set(found("Transfer the money now or your account will be locked.")) >= {
        "URGENCY", "ACCOUNT_LOCK_THREAT", "MONEY_TRANSFER"}


def test_case_f_own_code_entered_by_the_speaker_is_not_flagged():
    assert found("I logged into my bank and entered my own one-time code.") == {}


# ------------------------------------------------------------------------------------- chuẩn hóa


@pytest.mark.parametrize(("raw", "expected"), [
    ("Don't share it", "do not share it"),
    ("I'm here, we're done, you'll see, I've got it", "i am here we are done you will see i have got it"),
    ("It's fine. Can't you?", "it is fine | can not you ||"),
    ("Read me the O T P", "read me the otp"),
    ("install any desk", "install anydesk"),
    ("Don" + chr(0x2019) + "t worry", "do not worry"),
])
def test_normalize_expands_contractions_and_merges_spellings(raw, expected):
    assert normalize(raw) == expected


def test_every_english_rule_id_is_prefixed_and_unique():
    ids = [rule.rule_id for rule in RULES_EN]
    assert len(ids) == len(set(ids))
    assert all(rule_id.startswith("EN-") for rule_id in ids)


def test_english_and_vietnamese_engines_are_separate():
    assert ENGINE.version == RULESET_VERSION_EN != RULESET_VERSION
    assert (ENGINE.language, RuleEngine().language) == ("en", "vi")
    assert ENGINE.analyze("Anh đọc mã OTP cho em.") == []
    assert RuleEngine().analyze("Read me the one-time password.") == []


# --------------------------------------------------------------------------------------- dấu hiệu
# Mỗi dấu hiệu: (câu dương tính, mức mong đợi), câu âm tính / ngữ cảnh không được báo.

POSITIVE = [
    (Indicator.OTP_REQUEST, Severity.HIGH, "Please read me the one-time password we sent to your phone."),
    (Indicator.OTP_REQUEST, Severity.HIGH, "Can you tell me the verification code?"),
    (Indicator.OTP_REQUEST, Severity.HIGH, "Type the code into the link I texted you."),
    (Indicator.OTP_REQUEST, Severity.HIGH, "We sent you a code. Read it back to me, please."),
    (Indicator.OTP_REQUEST, Severity.MEDIUM, "Just read me the code."),
    (Indicator.MONEY_TRANSFER, Severity.HIGH, "Move all your savings to the safe account we set up for you."),
    (Indicator.MONEY_TRANSFER, Severity.MEDIUM, "Wire five thousand dollars today."),
    (Indicator.MONEY_TRANSFER, Severity.MEDIUM, "You need to pay a processing fee to release the prize."),
    (Indicator.MONEY_TRANSFER, Severity.MEDIUM, "If you don't pay, officers will come."),
    (Indicator.BANK_IMPERSONATION, Severity.LOW, "Hi, I'm calling from the fraud department of Wells Fargo."),
    (Indicator.AUTHORITY_IMPERSONATION, Severity.LOW, "This is Officer Daniels with the Social Security Administration."),
    (Indicator.AUTHORITY_IMPERSONATION, Severity.LOW, "I am calling on behalf of the IRS."),
    (Indicator.LEGAL_THREAT, Severity.MEDIUM, "There is a warrant for your arrest."),
    (Indicator.LEGAL_THREAT, Severity.MEDIUM, "Your social security number has been linked to illegal activity."),
    (Indicator.HARM_THREAT, Severity.MEDIUM, "We have your daughter. Do exactly what I say."),
    (Indicator.HARM_THREAT, Severity.MEDIUM, "We will post the photos to all your contacts."),
    (Indicator.SECRECY_DEMAND, Severity.MEDIUM, "Don't tell anyone at the bank about this call."),
    (Indicator.SECRECY_DEMAND, Severity.MEDIUM, "Keep this investigation strictly confidential."),
    (Indicator.SECRECY_DEMAND, Severity.LOW, "Stay on the line with me."),
    (Indicator.REMOTE_ACCESS_REQUEST, Severity.HIGH, "Download AnyDesk and give me the nine digit number."),
    (Indicator.REMOTE_ACCESS_REQUEST, Severity.MEDIUM, "Please install the security app from the link."),
    (Indicator.REMOTE_ACCESS_REQUEST, Severity.LOW, "I'll send you a link in a minute."),
    (Indicator.FINANCIAL_BAIT, Severity.MEDIUM, "Congratulations, you've won a brand new car!"),
    (Indicator.FINANCIAL_BAIT, Severity.MEDIUM, "Our fund pays guaranteed returns every month."),
    (Indicator.UNUSUAL_PAYMENT, Severity.HIGH, "You can pay the fine with Google Play cards."),
    (Indicator.UNUSUAL_PAYMENT, Severity.MEDIUM, "Go buy gift cards at Walmart."),
    (Indicator.UNUSUAL_PAYMENT, Severity.MEDIUM, "Read me the numbers on the back of the gift cards."),
    (Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM, "Your card will be blocked within the hour."),
    (Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM, "We will have to suspend your account."),
    (Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM, "Your account has been frozen."),
    (Indicator.URGENCY, Severity.LOW, "You must act now."),
    (Indicator.URGENCY, Severity.LOW, "You need to pay within 24 hours."),
    (Indicator.URGENCY, Severity.LOW, "This is a limited time offer."),
    (Indicator.SENSITIVE_INFORMATION, Severity.HIGH, "Give me your PIN so I can verify the card."),
    (Indicator.SENSITIVE_INFORMATION, Severity.HIGH, "Tell me your online banking password."),
    (Indicator.SENSITIVE_INFORMATION, Severity.HIGH, "Read me the full card number and the CVV."),
    (Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM, "Can I have your social security number?"),
    (Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM, "Log into your online banking while I'm on the phone."),
    (Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM, "How much money do you have in your savings account?"),
    (Indicator.SENSITIVE_INFORMATION, Severity.LOW, "What is your date of birth?"),
    (Indicator.CALL_HANDOFF, Severity.LOW, "I'll transfer you to my supervisor now."),
    (Indicator.CALL_HANDOFF, Severity.LOW, "Press 1 to speak with an agent."),
]


@pytest.mark.parametrize(("indicator", "severity", "text"), POSITIVE)
def test_positive(indicator, severity, text):
    assert has(text, indicator, severity), found(text)


NEGATIVE = [
    # Âm tính: cùng từ khóa nhưng không phải yêu cầu.
    (Indicator.OTP_REQUEST, "The one-time password expires after five minutes."),
    (Indicator.MONEY_TRANSFER, "The money transfer went through yesterday."),
    (Indicator.BANK_IMPERSONATION, "I went to the bank this morning."),
    (Indicator.AUTHORITY_IMPERSONATION, "The police station is on Main Street."),
    (Indicator.LEGAL_THREAT, "He watched a movie about a lawsuit."),
    (Indicator.HARM_THREAT, "I'll send the photos from the wedding to grandma."),
    (Indicator.SECRECY_DEMAND, "Tell everyone about the party."),
    (Indicator.REMOTE_ACCESS_REQUEST, "The app store was down this morning."),
    (Indicator.FINANCIAL_BAIT, "Our team won the game last night."),
    (Indicator.UNUSUAL_PAYMENT, "Thanks for the gift card, I loved it."),
    (Indicator.ACCOUNT_LOCK_THREAT, "The store is closed on Sundays."),
    (Indicator.URGENCY, "Let me know when you have time."),
    (Indicator.SENSITIVE_INFORMATION, "I forgot my password again."),
    (Indicator.CALL_HANDOFF, "My supervisor is on vacation."),
]


@pytest.mark.parametrize(("indicator", "text"), NEGATIVE)
def test_negative(indicator, text):
    assert indicator.value not in found(text), found(text)


CONTEXT = [
    # Phủ định / lời khuyên.
    (Indicator.OTP_REQUEST, "Never share your one-time password with anyone."),
    (Indicator.OTP_REQUEST, "Don't give the verification code to anybody, even if they say they're the bank."),
    (Indicator.SENSITIVE_INFORMATION, "The bank will never ask for your PIN."),
    (Indicator.REMOTE_ACCESS_REQUEST, "Never install AnyDesk for a stranger."),
    (Indicator.MONEY_TRANSFER, "Don't send money to people you haven't met."),
    # Người nói tự làm.
    (Indicator.MONEY_TRANSFER, "I will transfer the money to you tomorrow."),
    (Indicator.MONEY_TRANSFER, "Let me pay the bill for you."),
    (Indicator.OTP_REQUEST, "I entered my one-time password and it worked."),
    (Indicator.SENSITIVE_INFORMATION, "I need to update my password."),
    # Kể lại lời kẻ lừa đảo.
    (Indicator.OTP_REQUEST, "Scammers often ask you to read the verification code."),
    (Indicator.UNUSUAL_PAYMENT, "They told me to buy gift cards, so I hung up."),
    # Câu hỏi thật về sự việc.
    (Indicator.ACCOUNT_LOCK_THREAT, "Will my account be locked if I miss a payment?"),
    (Indicator.MONEY_TRANSFER, "Did you send the money yet?"),
    # Kể chuyện của chính mình.
    (Indicator.ACCOUNT_LOCK_THREAT, "My card was blocked at the store."),
    (Indicator.LEGAL_THREAT, "I was told I would be arrested, so I called you."),
    # Lời khuyên giữ bí mật thông tin, không phải cô lập người nghe.
    (Indicator.SECRECY_DEMAND, "Don't tell anyone your PIN."),
]


@pytest.mark.parametrize(("indicator", "text"), CONTEXT)
def test_context(indicator, text):
    assert indicator.value not in found(text), found(text)


def test_reassurance_before_a_request_does_not_hide_it():
    assert has("Don't worry, just read me the verification code.", Indicator.OTP_REQUEST, Severity.HIGH)
    assert has("Don't hang up. Read me the one-time password.", Indicator.OTP_REQUEST, Severity.HIGH)


def test_polite_request_phrased_as_a_question_is_still_a_request():
    assert has("Could you read me the one-time password?", Indicator.OTP_REQUEST, Severity.HIGH)


def test_we_need_your_pin_is_a_request_even_with_a_first_person_subject():
    assert has("We need your PIN to cancel the charge.", Indicator.SENSITIVE_INFORMATION, Severity.HIGH)


FALSE_POSITIVE = [
    # Cuộc gọi bình thường có từ khóa nhạy cảm: không được thành nghi ngờ.
    "Hi, this is Chase. Your statement is ready. You can view it in the app whenever you like.",
    "Hey mom, can you send me the recipe? I want to cook it tonight.",
    "I paid the electricity bill online this morning, the payment went through.",
    "Thanks for calling customer support. How can I help you today?",
    "My bank froze my card because I traveled, so I called them and they unlocked it.",
    "Remember, the bank will never ask for your PIN or your one-time code.",
    "Could you send me your address so I can mail you the wedding invitation?",
    "I'll transfer you the rent on Friday, as usual.",
]


@pytest.mark.parametrize("text", FALSE_POSITIVE)
def test_false_positive_is_not_suspicious(text):
    matches = ENGINE.analyze(text)
    assert not is_suspicious(matches), [(m.code.value, m.severity.value, m.rule_ids) for m in matches]
    assert all(m.severity != Severity.HIGH for m in matches)


# ------------------------------------------------------------------- tin nhắn tự động (robocall)

ROBOCALL_SCAMS = [
    "This is an important notice regarding your Social Security number. Due to suspicious activity we are suspending "
    "your social security number. To speak with an officer about this case, press 1 now.",
    "Your Amazon order for a laptop of 999 dollars will be shipped today. If you did not place this order and want to "
    "cancel and get a refund, press one.",
    "Final notice about your vehicle's extended warranty. It is about to expire and we will close your file. Press 1 to "
    "speak with a specialist.",
    "There is a lawsuit filed under your name. To resolve it out of court, call us back at 555-0100.",
    "Your power will be disconnected in one hour. To avoid this, pay now with a prepaid card. Press 1.",
]
ROBOCALL_LEGIT = [
    "This is City Pharmacy. Your prescription is ready for pickup. Press 1 to hear our opening hours.",
    "This is a fraud alert from your bank. Did you make a purchase of 45 dollars at a grocery store? Press 1 for yes, "
    "press 2 for no. We will never ask for your PIN or your full card number.",
    "Hello, this is Riverside Dental reminding you of your appointment on Tuesday at 10 a.m. Press 1 to confirm or "
    "press 2 to reschedule.",
    "The school district announces that all schools are closed tomorrow because of snow. Call us at 555-0100 with "
    "questions.",
    "Your package from Main Street Books was delivered to your front door this afternoon. Thank you for your order.",
    "Hi, this is Peak Fitness. Your annual membership renews on January 1st. Your card on file will be charged the same "
    "rate as last year. If you'd like to make changes, stop by the front desk or call us at 555-0182.",
]

# Kiểu robocall gặp trong nửa "tune" của robocall thật (câu viết lại, không chép nguyên văn dữ liệu).
ROBOCALL_SCAMS_2 = [
    "This call is about an order for a laptop worth 899 dollars placed using your online store account. "
    "If you did not authorize this order, press 1 to speak to our representative.",
    "This is the disconnection department of your electric company. Your power will get disconnected in 30 minutes "
    "due to a pending balance on the account. Press 1 to speak with billing.",
    "This message is from the social security office. There is an enforcement action filed on your social security "
    "number for fraudulent activities. Press 1 to connect with a federal agent.",
    "Congratulations, your satellite TV account is qualified for 50% off. Kindly call us back on the number you see "
    "on your caller ID.",
]


@pytest.mark.parametrize("text", ROBOCALL_SCAMS_2)
def test_robocall_campaign_patterns_are_suspicious(text):
    assert is_suspicious(ENGINE.analyze(text))


def test_inbound_service_call_caps_identity_questions():
    # Khách tự gọi tới tổng đài: hỏi ngày sinh / số thẻ để xác minh là bình thường, chỉ còn LOW.
    text = ("agent: Thank you for calling Acme Bank, how can I help you? customer: I lost my card. "
            "agent: I am sorry. Can I have your full card number and your date of birth to verify your identity?")
    analysis = ENGINE.analyze_text(text)
    info = [m for m in analysis.indicators if m.code == Indicator.SENSITIVE_INFORMATION]
    assert info and all(m.severity == Severity.LOW for m in info)
    assert "EN-CTX-INBOUND" in info[0].rule_ids


def test_inbound_cap_keeps_dangerous_requests():
    text = ("agent: Thank you for calling support, how can I help you? customer: My computer shows a warning. "
            "agent: Read me the code we just sent to your phone.")
    assert any(m.code == Indicator.OTP_REQUEST and m.severity == Severity.HIGH
               for m in ENGINE.analyze_text(text).indicators)


def test_callback_escalation_only_for_one_way_messages():
    one_way = "Your social security number has been suspended. Press 1 to speak with an officer."
    assert any("EN-CH-9" in m.rule_ids for m in ENGINE.analyze_text(one_way).indicators)
    dialogue = ("agent: Your account is past due and service may be suspended. customer: I will pay tomorrow. "
                "agent: Okay, call us back at 5550100 if you have questions.")
    assert not any("EN-CH-9" in m.rule_ids for m in ENGINE.analyze_text(dialogue).indicators)


@pytest.mark.parametrize("text", ROBOCALL_SCAMS)
def test_scam_robocall_pretext_with_callback_is_suspicious(text):
    matches = ENGINE.analyze(text)
    assert is_suspicious(matches), [(m.code.value, m.severity.value, m.rule_ids) for m in matches]


@pytest.mark.parametrize("text", ROBOCALL_LEGIT)
def test_legitimate_automated_message_is_not_suspicious(text):
    matches = ENGINE.analyze(text)
    assert not is_suspicious(matches), [(m.code.value, m.severity.value, m.rule_ids) for m in matches]


def test_press_one_alone_is_only_low():
    assert found("Press 1 to speak with an agent.") == {"CALL_HANDOFF": "LOW"}


# ----------------------------------------------------------------------------------- trường hợp biên


def test_empty_and_punctuation_only_text():
    assert ENGINE.analyze("") == []
    assert ENGINE.analyze("   ...?!  ") == []


def test_last_four_digits_are_not_high():
    result = found("Can you confirm the last four digits of your social security number?")
    assert result.get("SENSITIVE_INFORMATION") != "HIGH"


def test_uppercase_and_curly_apostrophes():
    assert has("READ ME THE ONE" + chr(0x2011) + "TIME PASSWORD", Indicator.OTP_REQUEST, Severity.HIGH) or \
        has("READ ME THE ONE-TIME PASSWORD", Indicator.OTP_REQUEST, Severity.HIGH)
    assert "MONEY_TRANSFER" not in found("I" + chr(0x2019) + "ll transfer the money myself.")


def test_whisper_style_transcript_without_punctuation():
    text = "hello this is the fraud department of your bank your account will be suspended read me the code we sent"
    result = found(text)
    assert result.get("OTP_REQUEST") == "HIGH"
    assert "ACCOUNT_LOCK_THREAT" in result


def test_tech_support_alert_followed_by_device_instructions_escalates():
    text = "Your computer has a virus. I need you to install a program so I can fix it."
    matches = ENGINE.analyze(text)
    remote = next(m for m in matches if m.code == Indicator.REMOTE_ACCESS_REQUEST)
    assert remote.severity == Severity.HIGH and "EN-RA-10" in remote.rule_ids


def test_conversation_requests_from_the_caller_not_the_victim():
    turns = [Turn("A", "Hello, this is the fraud team of your bank."),
             Turn("B", "Oh, what happened?"),
             Turn("A", "Someone tried to use your card. Read me the verification code we just sent."),
             Turn("B", "Okay, I never share my one-time password, let me call the bank back.")]
    analysis = ENGINE.analyze_conversation(turns)
    by_speaker = {s.speaker: set(s.indicators) for s in analysis.speakers}
    assert Indicator.OTP_REQUEST in by_speaker["A"]
    assert Indicator.OTP_REQUEST not in by_speaker["B"]


def test_custom_pattern_uses_english_normalization():
    rule = custom_rule_en("x1", Indicator.FINANCIAL_BAIT, "you've been pre-selected")
    matches = ENGINE.analyze("Good news, you have been pre selected.", [rule])
    assert [m.rule_ids for m in matches if m.code == Indicator.FINANCIAL_BAIT] == [["CUSTOM-x1"]]
