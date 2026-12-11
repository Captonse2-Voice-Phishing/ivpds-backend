"""Rule Engine tiếng Anh (bước E7 của docs/PLAN_ENGLISH_SUPPORT.md).

Dùng chung bộ máy với luật tiếng Việt (app.rules: Indicator, Severity, Rule, Turn, RuleEngine, parse_turns...),
chỉ khác bộ luật, cách chuẩn hóa văn bản và các hàm xét ngữ cảnh. Mã luật có tiền tố "EN-" để phân biệt với luật
tiếng Việt trong ruleIds; phiên bản bộ luật riêng (RULESET_VERSION_EN).

Ngữ cảnh được xét như luật tiếng Việt:
* ai làm hành động: "I will send the money" (người nói tự làm) khác "send the money" (yêu cầu người nghe);
* phủ định / lời khuyên: "never share your code with anyone", "the bank will never ask for your PIN";
* kể lại: "scammers asked me to read the code", "did you send the money";
* đồ của chính người nói: "I entered my own one-time code";
* câu hỏi thật về sự việc: "will my account be locked?" (khác lời nhờ lịch sự "can you read me the code?",
  vẫn là yêu cầu).
Tiếng Anh phân biệt rõ I/we với you, nên loại trừ theo ngôi đáng tin hơn tiếng Việt.

Rule Engine chỉ báo dấu hiệu; kết luận mức rủi ro thuộc Risk Engine.
"""

import dataclasses
import re
from collections.abc import Sequence

from app.rules import (ConversationAnalysis, Exclusion, Indicator, IndicatorMatch, Rule, RuleEngine, Severity, Turn, _alt,
                       _clause_is_question, _compile, _gap, _Hits, _text_after, _words_before, custom_rule)
from app.rules import normalize as _normalize_common

RULESET_VERSION_EN = "2026.12.3-en"

# --------------------------------------------------------------------------------------------- chuẩn hóa

# Các dấu nháy đơn khác nhau (nháy cong, nháy ngược, dấu sắc) đưa về một dấu nháy thẳng.
_APOSTROPHES = re.compile("[" + "".join(chr(c) for c in (0x2019, 0x2018, 0x2BC, 0x60, 0xB4)) + "]")
_CONTRACTIONS = (
    (re.compile(r"\bwon't\b", re.I), "will not"), (re.compile(r"\bcan't\b", re.I), "can not"),
    (re.compile(r"\bcannot\b", re.I), "can not"), (re.compile(r"\bshan't\b", re.I), "shall not"),
    (re.compile(r"\bain't\b", re.I), "is not"), (re.compile(r"n't\b", re.I), " not"),
    (re.compile(r"'re\b", re.I), " are"), (re.compile(r"'m\b", re.I), " am"), (re.compile(r"'ll\b", re.I), " will"),
    (re.compile(r"'ve\b", re.I), " have"), (re.compile(r"'d\b", re.I), " would"),
    (re.compile(r"\b(it|that|there|here|what|who|he|she|this|where|how)'s\b", re.I), r"\1 is"),
    (re.compile(r"\blet's\b", re.I), "let us"), (re.compile(r"\bgonna\b", re.I), "going to"),
    (re.compile(r"\bwanna\b", re.I), "want to"), (re.compile(r"\bgotta\b", re.I), "got to"),
)
# Cách viết khác nhau của cùng một từ (và lỗi nghe hay gặp của Whisper), đưa về một dạng trước khi so luật.
_FIXES = {
    "o t p": "otp", "one time pass code": "one time passcode", "pass code": "passcode", "any desk": "anydesk",
    "team viewer": "teamviewer", "ultra viewer": "ultraviewer", "e mail": "email", "i r s": "irs",
    "s s n": "ssn", "log in to": "log into", "sign in to": "sign into", "giftcard": "gift card",
    "giftcards": "gift cards", "i tunes": "itunes", "bit coin": "bitcoin", "pin code": "pin",
    "pin number": "pin", "c v v": "cvv", "i cloud": "icloud", "direct tv": "directv",
}
_FIX_RX = re.compile(r"(?<!\S)(?:" + "|".join(re.escape(k) for k in sorted(_FIXES, key=len, reverse=True)) + r")(?!\S)")


def normalize(text: str) -> str:
    """Chuẩn hóa như luật tiếng Việt (chữ thường, dấu câu thành ký hiệu ngắt | và || cho câu hỏi), thêm: mở rộng
    dạng viết tắt ("don't" -> "do not", "I'm" -> "i am") và gộp các cách viết khác nhau ("one-time" -> "one time")."""
    text = _APOSTROPHES.sub("'", text)
    for pattern, replacement in _CONTRACTIONS:
        text = pattern.sub(replacement, text)
    normalized = _normalize_common(text)
    return _FIX_RX.sub(lambda m: _FIXES[m.group(0)], normalized)


# ------------------------------------------------------------------------------------------ xét ngữ cảnh

_FIRST_PERSON = {"i", "we"}
# Từ có thể đứng giữa chủ ngữ và động từ: "I [will] send", "we [just] need to send".
_AUXILIARIES = {"will", "would", "can", "could", "shall", "should", "must", "may", "might", "just", "already", "also",
                "now", "then", "need", "needs", "to", "want", "wants", "have", "has", "going", "am", "are", "do", "did",
                "actually", "really", "still", "first", "simply", "only", "gladly", "happily", "be", "able", "try"}
_NEGATORS = {"not", "never", "no", "nobody", "none", "neither", "nor", "without"}
_NOT_A_NEGATION_AFTER = {"worry", "worries", "problem", "problems", "hang", "disconnect", "panic", "rush", "doubt",
                         "matter"}
_PAST_ASK = {"did", "have", "has", "had", "already"}
_THIRD_PARTY = {"scammers", "scammer", "fraudsters", "fraudster", "criminals", "crooks", "they", "someone", "somebody",
                "he", "she", "people", "callers", "thieves", "hackers", "imposters", "impostors"}
_REPORTING = {"ask", "asks", "asked", "tell", "tells", "told", "say", "says", "said", "want", "wants", "wanted",
              "try", "tries", "tried", "pretend", "pretends", "pretended", "may", "might", "will", "would", "often",
              "usually", "always"}
_YES_NO_START = {"is", "are", "was", "were", "will", "would", "should", "do", "does", "did", "has", "have", "am",
                 "why", "shall"}
_OWN = re.compile(r"(?<!\S)(?:my|our|mine)(?!\S)")
_YOUR = re.compile(r"(?<!\S)(?:your|yours)(?!\S)")


def _anchor(match: re.Match[str]) -> int:
    return match.start("verb") if "verb" in match.re.groupindex else match.start()


def _negated(text: str, match: re.Match[str]) -> bool:
    """Hành động bị phủ định hoặc là lời khuyên đừng làm ("never share your code", "nobody will ask you to...").

    "If you do not pay ..." là đe dọa có điều kiện, không phải phủ định; "do not worry, just read me the code" là lời
    trấn an đứng trước yêu cầu; "do not hang up, read me the code" giữ người nghe trên máy rồi mới ra lệnh.
    """
    recent = _words_before(text, _anchor(match))[-6:]
    if {"if", "unless"} & set(_words_before(text, _anchor(match))[-10:]):
        return False
    for index, word in enumerate(recent):
        if word not in _NEGATORS:
            continue
        following = recent[index + 1:index + 3]
        if following and following[0] in _NOT_A_NEGATION_AFTER:
            continue
        if word == "not" and following[:1] == ["to"] and following[1:2] == ["worry"]:
            continue
        return True
    return False


# Động từ đòi hỏi: "we need your PIN", "I can take your bank information" là yêu cầu người nghe dù chủ ngữ là I/we.
_ASKING = {"need", "needs", "want", "take", "what is", "can i have", "can i get", "may i have", "update", "enter", "type in"}


def _speaker_is_actor(text: str, match: re.Match[str]) -> bool:
    """Người nói tự làm hành động ("I will transfer the money", "so I can pay you"), không yêu cầu người nghe."""
    if "verb" in match.re.groupindex and match.group("verb") in _ASKING:
        return False
    before = _words_before(text, _anchor(match))
    skipped = 0
    while before and before[-1] in _AUXILIARIES and skipped < 5:
        before.pop()
        skipped += 1
    return bool(before) and before[-1] in _FIRST_PERSON


def _speaker_offers(text: str, match: re.Match[str]) -> bool:
    """Người nói đề nghị tự làm ("let me pay", "allow me to send")."""
    before = _words_before(text, _anchor(match))[-3:]
    return (len(before) >= 2 and before[-2] in ("let", "allow") and before[-1] in ("me", "us")) or \
        (len(before) >= 3 and before[-3:] == ["allow", "me", "to"])


def _reported(text: str, match: re.Match[str]) -> bool:
    """Kể lại lời người khác ("scammers ask you to read the code") hoặc hỏi về việc đã làm ("did you send the money")."""
    before = _words_before(text, _anchor(match))
    window = before[-10:]
    third = [i for i, w in enumerate(window) if w in _THIRD_PARTY]
    if third and any(w in _REPORTING for w in window[third[-1]:]):
        return True
    return any(w in _PAST_ASK for w in before[-3:]) and _clause_is_question(text, match)


def _own_item(text: str, match: re.Match[str]) -> bool:
    """Thứ được nhắc là của chính người nói ("my own one-time code", "my account number")."""
    matched = match.group(0)
    if _OWN.search(matched) and not _YOUR.search(matched):
        return True
    following = " ".join(_text_after(text, match.end()).split()[:4])
    return bool(re.match(r"^(?:of )?(?:my|our)(?!\S)", following))


def _factual_question(text: str, match: re.Match[str]) -> bool:
    """Câu hỏi có/không về sự việc ("will my account be locked?", "is this the bank?"), không phải lời đe dọa
    hay tự xưng. Lời nhờ lịch sự ("can you read me the code?") không thuộc loại này."""
    if not _clause_is_question(text, match):
        return False
    clause = _words_before(text, match.start())
    first = clause[0] if clause else match.group(0).split()[0]
    return first in _YES_NO_START


def _negation_inside(text: str, match: re.Match[str]) -> bool:
    """Có phủ định trong đoạn khớp, trừ điều kiện "if you do not pay ... officers will come" (vẫn là đe dọa)."""
    matched = match.group(0)
    return bool(re.search(r"(?<!\S)(?:not|never|no)(?!\S)", matched)) and \
        not re.search(r"(?<!\S)(?:if|unless)(?!\S)", matched)


_VERIFY_QUESTIONS = {"what is", "can i have", "can i get", "may i have"}


def _verification_question(text: str, match: re.Match[str]) -> bool:
    """"Can I have your social security number?" là câu xác minh danh tính của tổng đài; mức HIGH chỉ dành cho lời
    bảo đọc/đưa ("read me your card number"). Luật EN-SI-12 giữ dạng câu hỏi ở mức MEDIUM."""
    return match.group("verb") in _VERIFY_QUESTIONS


def _last_four_only(text: str, match: re.Match[str]) -> bool:
    """Chỉ hỏi bốn số cuối ("last four of your social"): nhân viên thật cũng hỏi để xác minh."""
    window = " ".join(_words_before(text, match.end())[-12:]) + " " + match.group(0)
    return bool(re.search(r"last (?:four|4)(?: digits)?|final (?:four|4)", window))


_PAYER_INTENT = re.compile(r"^(?:[^\s|]+ ){0,3}?(?:so|to|and) (?:that )?(?:i|we) (?:can |could |will |may )?"
                           r"(?:send|transfer|wire|pay|deposit|refund|return|reimburse)(?!\S)|^(?:[^\s|]+ ){0,3}?to "
                           r"(?:send|transfer|wire|pay|deposit) (?:you|it|the)(?!\S)")


def _asker_wants_to_pay(text: str, match: re.Match[str]) -> bool:
    """Người hỏi số tài khoản là để tự trả tiền ("send me your account number so I can transfer the money")."""
    return bool(_PAYER_INTENT.match(_text_after(text, match.end()) + " "))


def _about_secrets(text: str, match: re.Match[str]) -> bool:
    """"Do not tell anyone your PIN" là lời khuyên giữ bí mật thông tin, không phải cô lập người nghe."""
    following = " ".join(_text_after(text, match.end()).split()[:8]) + " " + match.group(0)
    return bool(re.search(r"(?<!\S)(?:pin|password|passcode|otp|code|codes|card number|login|details|information)(?!\S)",
                          following))


def _speaker_is_victim(text: str, match: re.Match[str]) -> bool:
    """Người nói kể chuyện của mình ("I was told I would be arrested"), không đe dọa người nghe."""
    before = _words_before(text, match.start())[-6:]
    return bool(set(before) & {"i", "we", "me", "my", "our"}) and not _YOUR.search(match.group(0))


_REQUEST: tuple[Exclusion, ...] = (_negated, _speaker_is_actor, _reported, _own_item)
_DEMAND: tuple[Exclusion, ...] = (_negated, _speaker_is_actor, _reported, _speaker_offers)
_THREAT: tuple[Exclusion, ...] = (_negated, _factual_question, _negation_inside, _reported)

# --------------------------------------------------------------------------------------------- từ vựng

_SHARE = _alt("read", "read out", "read back", "tell", "give", "send", "share", "provide", "confirm", "repeat", "text",
              "say", "forward", "verify", "spell out", "type", "relay", "pass")
_TO_ME = _alt("me", "us", "to me", "to us", "for me", "for us", "with me", "with us", "back to me", "over to me",
              "back to us")
_OTP = _alt(
    "otp", "one time password", "one time passcode", "one time code", "one time pin", "verification code",
    "authentication code", "confirmation code", "security code we sent", "passcode", "2fa code", "two factor code",
    "six digit code", "6 digit code", "code we just sent", "code we sent", "code that we sent", "code i sent",
    "code i just sent", "code you just received", "code you received", "code you just got", "code you got",
    "code sent to your phone", "code on your phone", "code in the text", "code from the text", "text message code",
    "code that was sent", "code that just came", "code that came", "code you will receive", "code you will get",
    "code you are going to receive", "code you are about to receive",
)
_UNNAMED_CODE = _alt("the code", "that code", "this code", "the number we sent", "the digits", "those numbers",
                     "the numbers", "the codes", "those codes")
_INTO_LINK = _alt("link", "website", "web site", "site", "page", "web page", "form", "app i sent", "portal")

_SECRET_HIGH = _alt(
    "pin", "password", "passwords", "passcode", "login", "login details", "login credentials", "credentials",
    "username and password", "user name and password", "online banking password", "banking password", "cvv", "cvc",
    "cvv code", "security code on the back", "three digit code", "3 digit code", "three digits on the back",
    "atm pin", "card pin", "codes on the back", "code on the back",
)
# Câu hỏi bảo mật: tổng đài thật cũng hỏi để xác minh danh tính, nên mức trung bình.
_SECURITY_QUESTION = _alt("security question", "security answer", "answer to your security question",
                          "mother s maiden name", "maiden name")
_CARD = _alt("card number", "credit card number", "debit card number", "full card number", "long number on the card",
             "16 digit number", "sixteen digit number", "numbers on the front of your card", "number on your card",
             "card details", "card information", "credit card details", "credit card information",
             "card numbers", "credit card numbers", "debit card numbers")
_SSN = _alt("social security number", "ssn", "social security", "social insurance number", "tax id", "full social")
_IDENTITY = _alt("driver s license number", "drivers license number", "license number", "passport number",
                 "photo of your id", "picture of your id", "photo of your license", "picture of your license",
                 "copy of your id", "copy of your license", "photo of your passport", "id card number",
                 "green card number", "medicare number", "medicare card number")
_PERSONAL = _alt("date of birth", "birth date", "birthday", "dob", "home address", "full address", "address")
_ACCOUNT_NUMBER = _alt("account number", "bank account number", "routing number", "account and routing number",
                       "routing and account number", "bank details", "bank account details", "account details",
                       "account info", "bank info", "bank information", "banking information", "banking details")

_TRANSFER = _alt("transfer", "wire", "send", "pay", "deposit", "move", "withdraw", "pay off", "cover")
_MONEY = _alt("money", "funds", "cash", "payment", "the payment", "the amount", "the balance", "your savings",
              "savings", "dollars", "bucks", "the rest", "all of it", "a deposit", "the deposit",
              "the fee", "the fees", "the fine", "the bail", "bail", "bail money", "the money", "your money")
_AMOUNT = (r"(?:\d[\d,]*(?: \d+)?(?: dollars| bucks| usd)?|(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|"
           r"thirty|forty|fifty|hundred|a hundred|a thousand|thousand)(?: [a-z]+){0,3} (?:dollars|bucks|thousand|hundred))")
_NOW = _alt("now", "right now", "immediately", "right away", "today", "asap", "as soon as possible", "this instant",
            "within the hour", "before the end of the day", "by the end of the day", "tonight", "quickly", "urgently",
            "at once", "straight away", "in the next hour")
_SAFE_DESTINATION = _alt(
    "safe account", "secure account", "protected account", "holding account", "temporary account", "safety account",
    "government account", "federal account", "escrow account", "reserve account", "special account",
    "verification account", "bitcoin atm", "crypto atm", "bitcoin machine", "crypto wallet", "wallet address",
    "account i give you", "account we give you", "account i send you", "account we send you",
    "recovery account", "reversal account", "refund account",
)
_ADVANCE_FEE = _alt(
    "processing fee", "release fee", "clearance fee", "customs fee", "customs duty", "customs charges", "shipping fee",
    "delivery fee", "handling fee", "activation fee", "unlock fee", "unlocking fee", "insurance fee", "transfer fee",
    "tax on your prize", "taxes on your prize", "taxes on the prize", "tax on the winnings", "taxes on your winnings",
    "small fee", "one time fee", "registration fee", "verification fee", "administrative fee", "admin fee",
    "legal fee", "court fee", "bond", "enrollment fee", "training fee", "withdrawal fee", "installation fee",
    "upgrade fee", "starter kit", "release fee", "resort fee", "redelivery fee", "booking deposit", "storage fee",
    "customs charge", "bail", "penalty", "back taxes", "outstanding taxes", "the taxes you owe",
)
_UNLOCK_PURPOSE = _alt("unlock", "release", "claim", "activate", "receive", "get your", "collect", "clear", "unfreeze",
                       "reactivate", "process your", "avoid arrest", "avoid the arrest", "stop the warrant",
                       "cancel the warrant", "clear your name", "upgrade", "withdraw")

_BANK = _alt(
    "bank", "the bank", "your bank", "banking", "fraud department", "fraud prevention", "fraud team",
    "fraud prevention department", "security department", "card services", "card member services", "cardmember services",
    "credit card company", "card company", "credit union", "chase", "wells fargo", "bank of america", "citibank",
    "citi", "capital one", "td bank", "us bank", "pnc", "pnc bank", "hsbc", "truist", "citizens bank",
    "discover", "american express", "amex", "visa", "mastercard", "paypal", "venmo", "zelle", "cash app",
    "fraud prevention team", "card security",
)
_AUTHORITY = _alt(
    "irs", "internal revenue service", "social security administration", "ssa", "social security office",
    "police", "police department", "the police", "sheriff", "sheriff s office", "sheriff s department", "fbi",
    "federal bureau of investigation", "dea", "drug enforcement administration", "department of justice", "doj",
    "homeland security", "department of homeland security", "immigration", "uscis", "immigration office", "ice",
    "federal trade commission", "ftc", "medicare", "district court", "the court", "county court", "us marshals",
    "marshals service", "us marshal", "customs", "border protection", "customs and border protection",
    "us treasury", "treasury department", "department of treasury", "tax department", "tax office",
    "government", "federal government", "state department", "attorney general", "legal department of",
    "court house", "courthouse", "police station", "coroner s office", "prosecutor s office", "investigation department",
    "cyber crime unit", "cybercrime unit", "fraud investigation unit", "department of revenue",
    "department of education", "inland revenue", "hmrc", "embassy", "consulate", "consulate general",
    "legal department", "litigation unit", "legal division", "process server", "federal reserve", "federal reserve system",
)
_OFFICER = _alt("officer", "agent", "special agent", "detective", "sergeant", "lieutenant", "captain", "deputy",
                "inspector", "investigator", "marshal", "commander", "trooper", "federal agent", "case officer")
_SELF_CLAIM = _alt("i am", "i", "we are", "we", "this is", "my name is", "it is", "here is")
_CALL = _alt("calling", "call", "contacting", "reaching out", "phoning", "ringing")
_ON_BEHALF = _alt("from", "on behalf of", "with", "at", "for", "of")

_ACTION = _alt("transfer", "wire", "send", "pay", "read", "give", "confirm", "verify", "act", "do it", "do this",
               "call back", "buy", "purchase", "install", "download", "click", "press", "respond",
               "decide", "tell", "deposit", "withdraw", "make the payment", "settle", "resolve this", "provide")
_URGENT_LEAD = _alt("act now", "act fast", "act quickly", "hurry up", "without delay", "there is no time",
                    "we do not have time", "you do not have time", "time is running out", "time sensitive",
                    "this is urgent", "it is urgent", "urgent matter", "this is an emergency", "it is an emergency",
                    "very urgent", "extremely urgent", "urgent bill", "urgent payment")
_DEADLINE = (r"(?:within|in the next|in|before|by|no later than) (?:the )?(?:\d+|one|two|three|four|five|six|ten|"
             r"fifteen|twenty|thirty|forty five|twenty four|forty eight|an|a|half an)(?: \w+)? "
             r"(?:minutes?|hours?|days?)|(?:by|before) (?:the end of )?(?:today|tonight|tomorrow|end of (?:the )?day|"
             r"\d+ ?(?:pm|am|p m|a m)|noon|midnight)")
_SCARCITY = _alt("limited time", "limited time offer", "only today", "today only", "last chance", "final chance",
                 "expires today", "offer expires", "offer ends", "final notice", "last notice", "final warning",
                 "last warning", "only a few spots", "only a few left", "spots are limited", "while supplies last",
                 "first come first served", "one time offer", "never get this chance again", "second and final",
                 "once in a lifetime", "many people want it", "other people are interested", "lots of people are interested",
                 "final courtesy call", "last courtesy call")
_BAD_OUTCOME = _alt(
    "locked", "blocked", "suspended", "frozen", "closed", "deactivated", "disabled", "terminated", "cancelled",
    "canceled", "cut off", "shut off", "disconnected", "arrested", "charged", "sued", "prosecuted", "deported",
    "seized", "confiscated", "fined", "penalized", "taken to court", "put in jail", "sent to jail", "go to jail",
    "lose", "lost", "forfeit", "forfeited", "expire", "expired", "garnished", "revoked", "blacklisted",
    "jail", "prison", "a warrant", "legal action", "penalty", "penalties", "late fees", "consequences", "stop",
    "be stopped",
)
_OR_ELSE = (rf"(?:{_alt('or', 'otherwise', 'or else', 'unless', 'if you do not', 'if you fail to', 'if not', 'if you refuse to')}) "
            rf"{_gap(8)}{_alt('will', 'going to', 'would', 'could', 'may', 'face', 'be')} {_gap(4)}{_BAD_OUTCOME}")
_EMERGENCY = _alt("in an accident", "in a car accident", "had an accident", "in the hospital", "in hospital",
                  "in the emergency room", "in jail", "in custody", "been arrested", "was arrested", "got arrested",
                  "been kidnapped", "was kidnapped", "needs surgery", "needs bail", "need bail", "bail money")
_LOCKABLE = _alt("account", "accounts", "bank account", "card", "cards", "credit card", "debit card", "phone number",
                 "number", "line", "service", "services", "sim", "sim card", "social security number", "ssn",
                 "social security", "benefits", "license", "driver s license", "power", "electricity", "gas",
                 "internet", "water", "online banking", "access", "computer", "apple id", "amazon account",
                 "membership", "subscription", "passport", "funds", "assets", "money", "savings", "document", "documents",
                 "visa", "package", "parcel", "coverage", "plan")
_LOCKED = _alt("locked", "blocked", "suspended", "frozen", "closed", "deactivated", "disabled", "terminated",
               "cancelled", "canceled", "cut off", "shut off", "shut down", "disconnected", "restricted", "seized",
               "revoked", "compromised", "put on hold", "flagged", "permanently closed", "stopped", "on hold", "reduced", "destroyed",
               "disposed")
_LOCK_VERB = _alt("lock", "block", "suspend", "freeze", "close", "deactivate", "disable", "terminate", "cancel",
                  "cut off", "shut off", "disconnect", "restrict", "seize", "revoke", "shut down")

_LEGAL = _alt(
    "arrest warrant", "warrant for your arrest", "warrant out for your arrest", "warrant in your name",
    "a warrant", "be arrested", "get arrested", "arrest you", "arresting you", "lawsuit", "lawsuit against you",
    "sue you", "suing you", "be sued", "legal action", "criminal charges", "charges against you", "be charged with a crime",
    "face charges", "pressing charges", "press charges", "prosecuted", "prosecution", "go to jail", "go to prison",
    "jail time", "prison time", "court summons", "summons", "subpoena", "federal case", "criminal case",
    "criminal investigation", "under investigation", "being investigated", "money laundering", "drug trafficking",
    "involved in a crime", "linked to a crime", "linked to criminal", "used for illegal", "used in illegal",
    "illegal activity", "illegal activities", "freeze your assets", "seize your assets",
    "suspended your social security", "social security number has been suspended",
    "social security number is suspended", "social security number will be suspended", "deportation", "be deported",
    "tax evasion", "tax fraud", "lien on your", "garnish your wages", "officers will come", "police will come",
    "police are on their way", "officers are on their way", "come to arrest", "found in your name",
    "rented in your name",
)
_HARM = _alt("kidnapped", "hurt your", "harm your", "kill", "you will never see",
             "never see your", "post your photos", "post the photos", "post your pictures", "post the pictures",
             "post the video", "send the video", "send the photos", "share the photos", "share the video",
             "expose you", "ruin your", "everyone in your contacts", "all your contacts", "your contacts will",
             "embarrass you")
_RELATIVE = _alt("son", "daughter", "grandson", "granddaughter", "grandchild", "child", "kid", "husband", "wife",
                 "mother", "father", "mom", "dad", "brother", "sister", "nephew", "niece", "cousin", "boyfriend",
                 "girlfriend", "partner", "family member", "loved one", "grandma", "grandpa", "uncle", "aunt")
_OTHERS = _alt("anyone", "anybody", "anyone else", "anybody else", "no one", "nobody", "your family", "family",
               "your wife", "your husband", "your kids", "your children", "your parents", "your friends", "friends",
               "the bank", "your bank", "the teller", "bank staff", "bank employees", "the bank staff",
               "the police", "your relatives", "relatives", "your spouse", "your partner", "people", "your neighbors",
               "your son", "your daughter", "your coworkers", "your employer", "a lawyer", "an attorney", "mom", "dad",
               "your mom", "your dad", "grandma", "grandpa", "your mother", "your father")
_TELL = _alt("tell", "call", "inform", "mention", "discuss", "talk to", "talk with", "speak to", "speak with", "contact",
             "involve", "notify", "alert", "say anything to", "say a word to", "consult", "share this with",
             "share it with", "share anything with")
_REMOTE_TOOLS = _alt("anydesk", "teamviewer", "ultraviewer", "remote access", "remote desktop", "remote control",
                     "remote support", "logmein", "screen sharing", "share your screen", "screenconnect",
                     "connectwise", "quick assist", "quickassist", "supremo", "rustdesk", "zoho assist",
                     "access your computer", "access to your computer", "access your phone", "access to your phone",
                     "control your computer", "control of your computer", "into your computer remotely", "connect remotely",
                     "remote connection", "remotely connect", "log in remotely", "access remotely")
_INSTALL = _alt("install", "download", "set up")
_SOFTWARE = _alt("app", "application", "software", "program", "tool", "extension", "apk", "security app",
                 "protection app")
_OPEN = _alt("click", "click on", "tap", "tap on", "open", "go to", "visit", "follow", "press on", "access")
_LINK = _alt("link", "url", "web address", "website", "site")
_DEVICE = _alt("computer", "device", "phone", "pc", "laptop", "system", "mac", "windows", "ip address", "network",
               "router", "iphone", "android", "email account", "microsoft account", "apple id", "icloud")
_INFECTED = _alt("infected", "hacked", "compromised", "breached", "corrupted", "sending error", "sending errors",
                 "sending us errors", "has a virus", "got a virus", "has malware", "has viruses", "under attack",
                 "being hacked", "being used by hackers", "a virus", "a serious virus", "viruses", "malware",
                 "a trojan", "spyware")
_PRIZE = _alt(
    "you have won", "you won", "you are the winner", "you are a winner", "you are our winner", "lucky winner",
    "grand prize", "cash prize", "prize money", "your prize", "claim your prize", "sweepstakes", "lottery", "jackpot",
    "you have been selected to receive", "you have been chosen to receive",
    "free vacation", "free cruise", "free gift card", "free iphone", "free trip", "you qualify for a grant",
    "government grant", "free government grant",
    "you are owed", "eligible for a refund", "entitled to a refund", "unclaimed funds", "unclaimed money",
    "inheritance", "eligible for compensation", "settlement money", "we owe you a refund", "you are due a refund",
    "you are getting a rebate", "grant from the government", "have your loans erased", "loan forgiveness",
    "your loan is approved", "your loan has been approved", "your account has grown", "your investment has grown", "eligible for forgiveness", "eligible to have your loans forgiven",
    "qualify for forgiveness", "loans forgiven", "complete forgiveness", "forgiveness program", "lower interest rate",
    "lower your interest rate", "lower your interest rates", "rate as low as", "eligible for a lower", "free vacation voucher",
    "complimentary cruise", "complimentary stay", "free nights", "lucky winners", "qualifies for a rebate",
    "government is now paying", "grocery allowance", "approved for forgiveness", "forgiveness programs",
    "forgiveness options", "approved for an emergency loan", "fake passports", "pending energy credit", "additional health benefits",
    "insider information", "crypto trading", "profits within days", "see profits", "about to double",
    "drop down your interest rate", "interest rate below", "rate reduction", "zero percent interest", "0 percent interest",
    "qualified to drop", "rebate check", "your home is eligible", "home is qualified", "old tax debt", "old tax debts",
    "non collectible", "non collectable", "forced into settlement", "forced into a settlement", "student loan forgiveness",
    "eligible to be reduced", "possibly even eliminated", "hardship programs", "repayment options and hardship",
)
_GUARANTEE = _alt("guaranteed return", "guaranteed returns", "guaranteed profit", "guaranteed profits",
                  "guaranteed income", "risk free", "double your money", "triple your money",
                  "zero risk", "high returns", "huge returns", "passive income")
_TASK = _alt("complete tasks", "complete the tasks", "rate products", "like videos", "boost orders",
             "earn commission", "earn commissions", "daily commission", "pay to unlock tasks", "work from home and earn",
             "make money from home", "recharge your account to", "top up your account to", "liking videos", "earn money by",
             "work from home program")
_ODD_PAYMENT = _alt("gift card", "gift cards", "itunes card", "itunes cards", "google play card", "google play cards",
                    "apple card", "apple gift card", "steam card", "steam cards", "amazon card", "amazon gift card",
                    "amazon cards", "target gift card", "walmart gift card", "ebay gift card", "prepaid card",
                    "prepaid cards", "green dot", "moneypak", "vanilla card", "vanilla visa", "reload card",
                    "bitcoin", "bitcoins", "crypto", "cryptocurrency", "usdt", "tether", "ethereum", "bitcoin atm",
                    "crypto atm", "western union", "moneygram", "cash in an envelope", "cash by mail",
                    "cash by courier", "gold bars")
_GIFT_PAYMENT = _alt(
    "gift card", "gift cards", "itunes card", "itunes cards", "google play card", "google play cards", "apple gift card", "apple gift cards", "steam card", "steam cards", "amazon card", "amazon cards", "amazon gift card", "amazon gift cards", "prepaid card", "prepaid cards", "vanilla card", "vanilla visa", "target gift card", "walmart gift card", "ebay gift card", "bitcoin", "crypto", "bitcoin atm")
_HAND_OVER = _alt("transfer you", "transferring you", "connect you", "connecting you", "put you through",
                  "putting you through", "patch you through", "hand you over", "pass you to", "forward your call",
                  "forwarding your call", "transfer your call", "transferring your call", "conference in")
_COLLEAGUE = _alt("supervisor", "manager", "senior", "officer", "agent", "investigator", "detective", "department",
                  "colleague", "specialist", "fraud department", "legal department", "my boss", "the lieutenant",
                  "the sergeant", "the captain", "my partner", "the officer in charge", "senior agent", "case officer",
                  "technician", "senior technician", "doctor", "lawyer", "attorney")

# -------------------------------------------------------------------------------------------------- luật

RULES_EN: tuple[Rule, ...] = (
    # --- OTP_REQUEST ---
    Rule("EN-OTP-1", Indicator.OTP_REQUEST, Severity.HIGH,
         _compile(rf"(?P<verb>{_SHARE}) {_gap(5)}{_OTP}"), _REQUEST),
    Rule("EN-OTP-2", Indicator.OTP_REQUEST, Severity.HIGH,
         _compile(rf"{_OTP} {_gap(6)}(?P<verb>{_SHARE}) {_gap(2)}{_TO_ME}"), _REQUEST),
    Rule("EN-OTP-3", Indicator.OTP_REQUEST, Severity.HIGH,
         _compile(rf"(?P<verb>{_alt('enter', 'type', 'put', 'input', 'fill in')}) {_gap(3)}"
                  rf"{_alt('the code', 'that code', 'the otp', 'your otp', 'the verification code', 'the one time code', 'the passcode', 'your code')} "
                  rf"{_gap(4)}{_alt('on', 'into', 'in', 'onto')} {_gap(3)}{_INTO_LINK}"), _REQUEST),
    # Mã không gọi tên ("read me the code"): yếu hơn khi nói rõ là OTP.
    Rule("EN-OTP-4", Indicator.OTP_REQUEST, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('read', 'tell', 'give', 'send', 'repeat', 'read out', 'read back')}) {_TO_ME} {_gap(2)}{_UNNAMED_CODE}"),
         _REQUEST),
    # "We just sent a code to your phone ... read it to me".
    Rule("EN-OTP-5", Indicator.OTP_REQUEST, Severity.HIGH,
         # Được vượt qua ranh giới câu: "We sent you a code. Read it back to me."
         _compile(rf"{_alt('sent', 'texted', 'send', 'receive', 'received', 'get', 'got')} {_gap(4)}code (?:\S+ ){{0,10}}?"
                  rf"(?P<verb>{_alt('read', 'tell', 'give', 'repeat', 'confirm', 'read back', 'read out')}) {_gap(2)}"
                  rf"{_alt('it', 'that', 'them', 'the code', 'the numbers', 'those')} {_gap(1)}{_TO_ME}"), _REQUEST),

    # --- MONEY_TRANSFER ---
    Rule("EN-MT-1", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_TRANSFER}) {_gap(4)}(?:{_MONEY}|{_AMOUNT})"), (*_DEMAND, _factual_question)),
    Rule("EN-MT-2", Indicator.MONEY_TRANSFER, Severity.HIGH,
         _compile(rf"(?P<verb>{_TRANSFER}|{_alt('put', 'keep', 'place', 'convert')}) {_gap(10)}"
                  rf"{_alt('to', 'into', 'in', 'through', 'at', 'using', 'via')} {_gap(3)}{_SAFE_DESTINATION}"),
         (_negated, _speaker_is_actor, _reported)),
    Rule("EN-MT-3", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_TRANSFER}) {_gap(6)}{_NOW}"), (*_DEMAND, _factual_question)),
    Rule("EN-MT-4", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"if you {_alt('do not', 'can not', 'fail to', 'refuse to', 'will not')} (?P<verb>{_TRANSFER})"), ()),
    Rule("EN-MT-5", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('pay', 'paying', 'send', 'transfer', 'wire', 'cover', 'deposit', 'settle')}) {_gap(5)}{_ADVANCE_FEE}"),
         (*_DEMAND, _factual_question)),
    Rule("EN-MT-7", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"{_ADVANCE_FEE} {_gap(3)}payable"), (_negated, _factual_question)),
    # Người thân "gặp nạn" xin tiền bảo lãnh, viện phí.
    Rule("EN-MT-8", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"i {_alt('need', 'needs', 'have to get')} {_gap(3)}{_alt('bail money', 'bail', 'money for bail', 'money for a lawyer', 'money for the lawyer', 'money for the hospital', 'money for the hospital bill', 'money for the damages')}"),
         (_negated,)),
    Rule("EN-MT-9", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"{_alt('can you', 'could you', 'would you', 'please')} (?P<verb>{_alt('pay', 'send', 'transfer', 'cover', 'wire')}) {_alt('it', 'this', 'that', 'the bill', 'my bill', 'this bill')} for me"),
         (_negated, _reported)),
    Rule("EN-MT-10", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('invest', 'put in', 'start with')}) {_gap(3)}(?:{_alt('at least', 'a minimum of', 'a small amount', 'a small investment', 'a small deposit')}|{_AMOUNT})"),
         (*_DEMAND, _factual_question)),
    Rule("EN-MT-6", Indicator.MONEY_TRANSFER, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('pay', 'send', 'transfer', 'wire', 'deposit')}) {_gap(8)}"
                  rf"(?:to|in order to|so you can|so that you can|before you can) {_gap(2)}{_UNLOCK_PURPOSE}"),
         (*_DEMAND, _factual_question)),

    # --- BANK_IMPERSONATION (mức thấp: nhân viên ngân hàng thật cũng nói vậy) ---
    Rule("EN-BI-1", Indicator.BANK_IMPERSONATION, Severity.LOW,
         _compile(rf"{_SELF_CLAIM} {_gap(3)}(?P<verb>{_CALL}) {_gap(2)}{_ON_BEHALF} {_gap(3)}{_BANK}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-BI-2", Indicator.BANK_IMPERSONATION, Severity.LOW,
         _compile(rf"{_alt('this is', 'i am', 'we are', 'i work', 'my name is')} "
                  rf"{_gap(3)}{_alt('from', 'with', 'at', 'in', 'for', 'of')} {_gap(2)}{_BANK}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-BI-3", Indicator.BANK_IMPERSONATION, Severity.LOW,
         _compile(rf"{_alt('this is', 'you have reached', 'thank you for calling', 'welcome to')} {_gap(2)}{_BANK}"),
         (_factual_question,)),

    # --- URGENCY ---
    Rule("EN-U-1", Indicator.URGENCY, Severity.LOW,
         _compile(rf"(?P<verb>{_ACTION}) {_gap(5)}"
                  rf"{_alt('now', 'right now', 'immediately', 'right away', 'asap', 'as soon as possible', 'quickly', 'urgently', 'at once', 'straight away', 'this instant', 'without delay')}"),
         (*_DEMAND, _factual_question)),
    Rule("EN-U-2", Indicator.URGENCY, Severity.LOW, _compile(_URGENT_LEAD), (_negated, _factual_question)),
    Rule("EN-U-3", Indicator.URGENCY, Severity.LOW,
         _compile(rf"(?P<verb>{_alt('must', 'have to', 'need to', 'needs to', 'required to', 'has to')}) {_gap(10)}{_DEADLINE}"),
         (_negated, _speaker_is_actor, _factual_question)),
    Rule("EN-U-4", Indicator.URGENCY, Severity.LOW,
         _compile(rf"{_DEADLINE} {_gap(8)}{_alt('or', 'otherwise', 'or else', 'before')} {_gap(6)}{_BAD_OUTCOME}"), ()),
    Rule("EN-U-5", Indicator.URGENCY, Severity.LOW, _compile(_OR_ELSE), (_factual_question,)),
    Rule("EN-U-6", Indicator.URGENCY, Severity.LOW, _compile(_SCARCITY), (_negated,)),
    Rule("EN-U-8", Indicator.URGENCY, Severity.LOW,
         _compile(_alt("imperative that we speak", "it is imperative that", "we have been trying to reach you",
                       "for the last time", "final notice", "final attempt", "last attempt to reach you",
                       "the moment you receive this", "the second you receive this", "when you get this message")),
         (_negated,)),
    Rule("EN-U-7", Indicator.URGENCY, Severity.LOW,
         _compile(rf"{_alt('your', 'our')} {_gap(1)}{_RELATIVE} {_gap(4)}{_EMERGENCY}"), (_negated, _factual_question)),

    # --- ACCOUNT_LOCK_THREAT ---
    Rule("EN-AL-1", Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM,
         _compile(rf"{_alt('your', 'the')} {_gap(2)}{_LOCKABLE} {_gap(4)}"
                  rf"{_alt('will', 'is going to', 'are going to', 'would', 'may', 'might', 'could', 'can', 'is about to', 'will soon')} "
                  rf"{_gap(2)}be {_gap(1)}{_LOCKED}"), _THREAT),
    Rule("EN-AL-2", Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM,
         _compile(rf"{_alt('we', 'i', 'they', 'the bank', 'the system')} {_gap(2)}"
                  rf"{_alt('will', 'are going to', 'am going to', 'is going to', 'have to', 'must', 'need to', 'will have to', 'would have to', 'are forced to')} "
                  rf"{_gap(2)}(?P<verb>{_LOCK_VERB}) {_gap(2)}{_alt('your', 'the')} {_gap(2)}{_LOCKABLE}"),
         (_negated, _factual_question, _negation_inside)),
    # "Your account has been suspended": lời báo của người gọi, khác "my card was blocked" (người nói tự kể).
    Rule("EN-AL-3", Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM,
         _compile(rf"your {_gap(2)}{_LOCKABLE} {_gap(3)}"
                  rf"{_alt('has been', 'have been', 'was', 'were', 'is', 'are', 'is now', 'is currently', 'got')} {_gap(1)}{_LOCKED}"),
         (_negated, _factual_question, _negation_inside, _reported)),

    # --- SENSITIVE_INFORMATION ---
    Rule("EN-SI-1", Indicator.SENSITIVE_INFORMATION, Severity.HIGH,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('need', 'needs', 'want', 'update', 'enter', 'type in', 'what is', 'can i have', 'can i get', 'may i have')}) "
                  rf"{_gap(8)}{_SECRET_HIGH}"), (*_REQUEST, _last_four_only)),
    # Ghi mã PIN ra giấy để "người của ngân hàng" tới lấy thẻ.
    Rule("EN-SI-11", Indicator.SENSITIVE_INFORMATION, Severity.HIGH,
         _compile(rf"(?P<verb>{_alt('note', 'write', 'write down', 'written', 'note down')}) {_gap(2)}{_alt('of your', 'your', 'down your')} {_alt('pin', 'password', 'passcode')}"),
         _REQUEST),
    Rule("EN-SI-2", Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('need', 'want', 'what is', 'can i have', 'may i have', 'take', 'snap')}) {_gap(8)}{_IDENTITY}"),
         _REQUEST),
    # Số tài khoản không phải bí mật: dấu hiệu yếu, và không tính khi người hỏi muốn tự chuyển tiền tới.
    Rule("EN-SI-3", Indicator.SENSITIVE_INFORMATION, Severity.LOW,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('need', 'want', 'what is', 'can i have', 'can i get', 'may i have', 'take')}) {_gap(6)}{_ACCOUNT_NUMBER}"),
         (*_REQUEST, _asker_wants_to_pay)),
    Rule("EN-SI-4", Indicator.SENSITIVE_INFORMATION, Severity.HIGH,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('need', 'want', 'what is', 'can i have', 'can i get', 'may i have', 'take')}) {_gap(8)}{_CARD}"),
         (*_REQUEST, _last_four_only, _verification_question)),
    Rule("EN-SI-5", Indicator.SENSITIVE_INFORMATION, Severity.HIGH,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('need', 'want', 'what is', 'can i have', 'can i get', 'may i have')}) {_gap(8)}{_SSN}"),
         (*_REQUEST, _last_four_only, _verification_question)),
    Rule("EN-SI-12", Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('need', 'want', 'what is', 'can i have', 'can i get', 'may i have', 'take')}) {_gap(8)}(?:{_CARD}|{_SSN}|{_SECURITY_QUESTION})"),
         (*_REQUEST, _last_four_only)),
    # Ngày sinh, địa chỉ: nhân viên thật cũng hỏi để xác minh, nên mức thấp.
    Rule("EN-SI-6", Indicator.SENSITIVE_INFORMATION, Severity.LOW,
         _compile(rf"(?P<verb>{_SHARE}|{_alt('what is', 'can i have', 'may i have')}) {_gap(3)}{_alt('your', 'the')} {_gap(1)}{_PERSONAL}"),
         _REQUEST),
    # Đăng nhập ngân hàng theo hướng dẫn qua điện thoại.
    Rule("EN-SI-7", Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('log into', 'log in', 'log on', 'login', 'sign into', 'sign in', 'go into')}) {_gap(3)}{_alt('your', 'the')} "
                  rf"{_gap(1)}{_alt('online banking', 'bank', 'banking', 'bank account', 'banking app', 'bank app', 'bank s app')}"),
         (*_REQUEST, _factual_question)),
    # Thăm dò số dư: "how much money do you have in your account".
    Rule("EN-SI-8", Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM,
         _compile(rf"{_alt('how much money', 'how much', 'what is your balance', 'what is your current balance', 'tell me your balance', 'tell me how much')} "
                  rf"{_gap(3)}{_alt('do you have in', 'you have in', 'is in your', 'is there in your', 'have you got in', 'do you have saved')}"),
         (_negated, _own_item)),
    # Chụp thẻ hoặc gửi ảnh thẻ.
    Rule("EN-SI-9", Indicator.SENSITIVE_INFORMATION, Severity.HIGH,
         _compile(rf"(?P<verb>{_alt('take', 'send', 'snap', 'upload', 'text')}) {_gap(3)}{_alt('photo', 'picture', 'pic', 'image', 'scan')} {_gap(2)}of {_gap(1)}"
                  rf"{_alt('your card', 'the card', 'your credit card', 'your debit card', 'both sides of your card', 'the front and back', 'front and back of your card')}"),
         _REQUEST),
    Rule("EN-SI-10", Indicator.SENSITIVE_INFORMATION, Severity.LOW,
         _compile(rf"{_alt('we need to', 'i need to', 'i just need to', 'we just need to', 'i have to', 'we have to')} {_alt('verify', 'confirm', 'validate', 'update')} "
                  rf"{_gap(2)}{_alt('some information', 'your information', 'your details', 'your identity', 'some details', 'your account details', 'a few details')}"),
         (_negated,)),

    # --- AUTHORITY_IMPERSONATION (mức thấp: tự xưng chưa nói lên điều gì) ---
    Rule("EN-AU-1", Indicator.AUTHORITY_IMPERSONATION, Severity.LOW,
         _compile(rf"{_SELF_CLAIM} {_gap(3)}(?P<verb>{_CALL}) {_gap(2)}{_ON_BEHALF} {_gap(3)}{_AUTHORITY}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-AU-2", Indicator.AUTHORITY_IMPERSONATION, Severity.LOW,
         _compile(rf"{_alt('this is', 'i am', 'we are', 'i work', 'my name is')} {_gap(3)}{_alt('from', 'with', 'at', 'for', 'of')} {_gap(2)}{_AUTHORITY}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-AU-3", Indicator.AUTHORITY_IMPERSONATION, Severity.LOW,
         _compile(rf"{_alt('this is', 'i am', 'my name is', 'it is', 'here is', 'you are speaking with', 'you are talking to')} {_gap(1)}{_OFFICER}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-AU-5", Indicator.AUTHORITY_IMPERSONATION, Severity.LOW,
         _compile(rf"{_alt('this is', 'you have reached', 'this call is from')} {_gap(3)}{_AUTHORITY}"), (_factual_question, _reported)),
    Rule("EN-AU-4", Indicator.AUTHORITY_IMPERSONATION, Severity.LOW,
         _compile(_alt("my badge number", "badge number is", "my badge id", "my case number", "your case number is",
                       "case id is", "reference number for this case")), (_negated,)),

    # --- LEGAL_THREAT ---
    Rule("EN-LT-1", Indicator.LEGAL_THREAT, Severity.MEDIUM,
         _compile(rf"{_alt('you', 'your', 'yourself')} {_gap(8)}{_LEGAL}"), (*_THREAT, _speaker_is_victim)),
    Rule("EN-LT-3", Indicator.LEGAL_THREAT, Severity.MEDIUM,
         _compile(_alt("warrant for your arrest", "warrant out for your arrest", "warrant in your name", "lawsuit against you",
                       "charges against you", "arrest you", "sue you", "garnish your wages", "seize your assets",
                       "freeze your assets", "case against you", "complaint against you")), _THREAT),
    Rule("EN-LT-2", Indicator.LEGAL_THREAT, Severity.MEDIUM,
         _compile(rf"{_LEGAL} {_gap(4)}{_alt('against you', 'in your name', 'for you', 'on you', 'your name')}"), _THREAT),

    # --- HARM_THREAT ---
    Rule("EN-HT-4", Indicator.HARM_THREAT, Severity.MEDIUM,
         _compile(rf"{_alt('we have', 'i have', 'we got', 'we are holding', 'i am holding')} your {_RELATIVE}"),
         (_negated, _factual_question, _reported)),
    # Lời mời "bạn đủ điều kiện" của telesales thật cũng có: mức thấp, chỉ có nghĩa khi đi cùng dấu hiệu khác.
    Rule("EN-FB-14", Indicator.FINANCIAL_BAIT, Severity.LOW,
         _compile(_alt("you qualify for", "you may qualify for", "you are pre approved", "pre approved for", "pre qualified",
                       "you are eligible to receive", "you were approved for", "approved for a loan")),
         (_negated, _factual_question)),
    Rule("EN-HT-1", Indicator.HARM_THREAT, Severity.MEDIUM,
         _compile(rf"{_HARM} {_gap(3)}{_alt('you', 'your', 'him', 'her', 'them', 'son', 'daughter', 'family')}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-HT-2", Indicator.HARM_THREAT, Severity.MEDIUM,
         _compile(rf"your {_gap(1)}{_RELATIVE} {_gap(3)}{_alt('is', 'has been', 'was', 'got', 'is being')} {_gap(2)}"
                  rf"{_alt('kidnapped', 'held', 'taken', 'detained', 'arrested', 'in jail', 'in custody', 'in trouble', 'with us', 'with me')}"),
         (_negated, _factual_question)),
    Rule("EN-HT-3", Indicator.HARM_THREAT, Severity.MEDIUM,
         _compile(rf"{_alt('we will', 'i will', 'we are going to', 'i am going to')} {_gap(2)}{_alt('post', 'publish', 'send', 'share', 'leak', 'release', 'show')} {_gap(4)}"
                  rf"{_alt('photos', 'pictures', 'video', 'videos', 'images', 'screenshots')} {_gap(6)}"
                  rf"{_alt('your family', 'your contacts', 'everyone', 'your friends', 'your employer', 'your boss', 'online', 'social media', 'your wife', 'your husband')}"),
         (_negated,)),

    # --- SECRECY_DEMAND ---
    Rule("EN-SD-1", Indicator.SECRECY_DEMAND, Severity.MEDIUM,
         _compile(rf"{_alt('do not', 'never', 'you can not', 'you must not', 'you should not', 'you are not allowed to', 'you may not', 'make sure you do not', 'please do not')} "
                  rf"{_gap(1)}(?P<verb>{_TELL}) {_gap(3)}{_OTHERS}"), (_about_secrets, _reported)),
    Rule("EN-SD-2", Indicator.SECRECY_DEMAND, Severity.MEDIUM,
         _compile(rf"keep {_gap(3)}{_alt('this', 'it', 'our conversation', 'this conversation', 'the call', 'this call', 'everything', 'this matter', 'this investigation')} "
                  rf"{_gap(2)}{_alt('confidential', 'secret', 'private', 'between us', 'between you and me', 'to yourself', 'quiet', 'strictly confidential')}"),
         (_negated, _reported)),
    Rule("EN-SD-3", Indicator.SECRECY_DEMAND, Severity.MEDIUM,
         _compile(rf"{_alt('this', 'the')} {_alt('call', 'conversation', 'matter', 'investigation', 'case', 'operation')} "
                  rf"{_alt('is', 'must remain', 'must stay', 'has to stay', 'is strictly', 'must be kept')} "
                  rf"{_gap(1)}{_alt('confidential', 'classified', 'secret', 'top secret')}"),
         (_negated, _factual_question)),
    Rule("EN-SD-4", Indicator.SECRECY_DEMAND, Severity.MEDIUM,
         _compile(rf"if {_alt('the bank', 'the teller', 'anyone', 'they', 'the cashier', 'somebody', 'someone', 'the store')} "
                  rf"{_alt('asks', 'ask', 'questions you')} {_gap(6)}{_alt('tell them', 'say', 'just say', 'just tell them')}"), ()),
    # Giữ người nghe trên máy: hỗ trợ thật cũng nói, nên mức thấp.
    Rule("EN-SD-5", Indicator.SECRECY_DEMAND, Severity.LOW,
         _compile(_alt("do not hang up", "do not disconnect", "stay on the line", "stay on the phone", "keep me on the line",
                       "do not end this call", "do not end the call", "remain on the line", "keep the line open")), ()),

    # --- REMOTE_ACCESS_REQUEST ---
    Rule("EN-RA-1", Indicator.REMOTE_ACCESS_REQUEST, Severity.HIGH, _compile(_REMOTE_TOOLS), (_negated, _reported)),
    Rule("EN-RA-2", Indicator.REMOTE_ACCESS_REQUEST, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_INSTALL}) {_gap(4)}{_SOFTWARE}"), (*_DEMAND, _factual_question)),
    Rule("EN-RA-3", Indicator.REMOTE_ACCESS_REQUEST, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_OPEN}) {_gap(3)}{_LINK} {_gap(6)}{_alt('i', 'we')} {_gap(2)}"
                  rf"{_alt('sent', 'send', 'texted', 'emailed', 'just sent', 'will send', 'am sending', 'are sending', 'gave')}"),
         (*_DEMAND, _factual_question)),
    Rule("EN-RA-4", Indicator.REMOTE_ACCESS_REQUEST, Severity.LOW,
         _compile(rf"{_alt('i', 'we')} {_gap(2)}{_alt('will send', 'am sending', 'are sending', 'just sent', 'have sent', 'sent', 'will text', 'will email', 'texted', 'emailed')} "
                  rf"{_gap(4)}{_alt('a link', 'the link', 'this link', 'a url', 'a website')}"),
         (_negated, _factual_question)),
    Rule("EN-RA-5", Indicator.REMOTE_ACCESS_REQUEST, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('open', 'press', 'go to', 'type', 'click on', 'hold down', 'right click')}) {_gap(3)}"
                  rf"{_alt('your browser', 'the browser', 'google chrome', 'chrome', 'command prompt', 'run box', 'windows key', 'start menu', 'control panel', 'event viewer', 'www')}"),
         (*_DEMAND, _factual_question)),
    Rule("EN-RA-6", Indicator.REMOTE_ACCESS_REQUEST, Severity.HIGH,
         _compile(rf"(?P<verb>{_alt('give', 'grant', 'allow', 'let')}) {_gap(4)}{_alt('access', 'permission', 'control', 'remote access', 'full access')} "
                  rf"{_gap(3)}{_alt('to your', 'of your', 'on your', 'into your')} {_gap(1)}{_DEVICE}"), _DEMAND),
    Rule("EN-RA-8", Indicator.REMOTE_ACCESS_REQUEST, Severity.MEDIUM,
         _compile(rf"your {_gap(2)}{_DEVICE} {_gap(4)}{_alt('is', 'has been', 'was', 'have been', 'are', 'has')} {_gap(2)}{_INFECTED}"),
         (_negated, _factual_question, _negation_inside)),
    Rule("EN-RA-9", Indicator.REMOTE_ACCESS_REQUEST, Severity.MEDIUM,
         _compile(rf"{_alt('we', 'our system', 'our servers', 'our team', 'microsoft', 'apple', 'windows')} {_gap(4)}"
                  rf"{_alt('detected', 'received', 'got', 'noticed', 'found', 'picked up', 'is receiving', 'are receiving')} {_gap(4)}"
                  rf"{_alt('alert', 'alerts', 'warning', 'warnings', 'error', 'errors', 'virus', 'viruses', 'malware', 'hacker', 'hackers', 'suspicious activity')} {_gap(6)}your"),
         (_negated, _factual_question)),

    # --- FINANCIAL_BAIT ---
    Rule("EN-FB-1", Indicator.FINANCIAL_BAIT, Severity.MEDIUM, _compile(_PRIZE), (_negated, _factual_question, _reported)),
    Rule("EN-FB-2", Indicator.FINANCIAL_BAIT, Severity.MEDIUM, _compile(_GUARANTEE), (_negated, _factual_question)),
    Rule("EN-FB-3", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"\d+ {_alt('percent', '%')} {_gap(2)}{_alt('return', 'returns', 'profit', 'a day', 'per day', 'daily', 'a week', 'per week', 'weekly')}"),
         (_negated,)),
    Rule("EN-FB-4", Indicator.FINANCIAL_BAIT, Severity.MEDIUM, _compile(_TASK), (_negated, _factual_question)),
    Rule("EN-FB-5", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"congratulations {_gap(10)}{_alt('won', 'winner', 'selected', 'chosen', 'prize', 'eligible', 'qualified', 'approved', 'reward', 'job', 'hired')}"),
         (_negated,)),
    Rule("EN-FB-7", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"guaranteed {_gap(3)}{_alt('return', 'returns', 'profit', 'profits', 'income')}"), (_negated, _factual_question)),
    Rule("EN-FB-8", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"{_alt('you will earn', 'you can earn', 'you could earn', 'you will make', 'you can make', 'earn up to', 'make up to')} {_gap(3)}{_AMOUNT}? ?{_gap(1)}{_alt('a', 'per', 'every')} {_alt('day', 'week', 'month')}"),
         (_negated, _factual_question)),
    Rule("EN-FB-6", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"{_alt('lower', 'reduce', 'cut', 'eliminate', 'wipe out', 'erase', 'forgive')} {_gap(3)}"
                  rf"{_alt('your interest rate', 'your credit card interest', 'your credit card debt', 'your debt', 'your student loan', 'your student loans')}"),
         (_negated, _speaker_is_victim, _factual_question)),

    # --- UNUSUAL_PAYMENT ---
    Rule("EN-UP-1", Indicator.UNUSUAL_PAYMENT, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('pay', 'payable', 'paying', 'buy', 'purchase', 'get', 'send', 'use', 'load', 'put', 'deposit', 'transfer', 'convert', 'pick up', 'withdraw')}) "
                  rf"{_gap(9)}{_ODD_PAYMENT}"), (*_DEMAND, _factual_question)),
    # Trả tiền bằng thẻ quà tặng / tiền số: gần như chỉ kẻ lừa đảo đòi trả kiểu này.
    Rule("EN-UP-3", Indicator.UNUSUAL_PAYMENT, Severity.HIGH,
         _compile(rf"(?P<verb>{_alt('pay', 'payable', 'paid', 'paying', 'payment', 'send it', 'send the money', 'send', 'buy')}) {_gap(8)}{_alt('with', 'in', 'using', 'via', 'by', 'through')} {_gap(2)}{_GIFT_PAYMENT}"),
         (*_DEMAND, _factual_question)),
    # Séc giả: gửi séc rồi bảo chuyển lại phần dư.
    Rule("EN-UP-4", Indicator.UNUSUAL_PAYMENT, Severity.MEDIUM,
         _compile(rf"{_alt('deposit', 'cash')} {_gap(3)}{_alt('check', 'cheque', 'it')} {_gap(12)}{_alt('send', 'wire', 'transfer', 'forward')} {_gap(3)}{_alt('the rest', 'the remainder', 'the difference', 'the balance', 'back')}"),
         (_negated, _speaker_is_actor, _reported)),
    Rule("EN-UP-5", Indicator.UNUSUAL_PAYMENT, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('send', 'pay', 'transfer')}) {_gap(4)}{_alt('with', 'through', 'via', 'by', 'on')} {_alt('zelle', 'cash app', 'venmo', 'wire', 'paypal friends and family')} first"),
         _DEMAND),
    Rule("EN-UP-2", Indicator.UNUSUAL_PAYMENT, Severity.MEDIUM,
         _compile(rf"{_alt('numbers', 'number', 'code', 'codes', 'pin', 'claim code', 'redemption code')} {_gap(5)}"
                  rf"{_alt('on the back of', 'behind', 'from', 'on', 'of')} {_gap(2)}{_alt('the', 'each', 'those', 'these', 'your')} {_gap(1)}"
                  rf"{_alt('gift card', 'gift cards', 'card you bought', 'cards you bought', 'itunes card', 'google play card', 'steam card', 'amazon card')}"),
         (_negated, _speaker_is_actor, _reported)),

    # --- Tin nhắn tự động (robocall): lý do giả + bảo bấm phím / gọi lại ---
    # Đơn hàng hoặc khoản phí lạ kèm lời mời hủy / hoàn tiền: mồi "hoàn tiền" quen thuộc của robocall.
    Rule("EN-FB-9", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"{_alt('order', 'purchase', 'charge', 'renewal', 'renewed', 'auto renewal', 'auto renewed', 'subscription', 'membership will be renewed', 'deducted', 'debited')} "
                  rf"(?:\S+ ){{0,30}}?{_alt('to cancel', 'wish to cancel', 'want to cancel', 'get a refund', 'get refund', 'receive a refund', 'receive refund', 'full refund', 'to stop this payment', 'to stop the payment', 'did not authorize this order', 'did not place this order', 'not placed this order', 'refund agent', 'cancellation department', 'cancellation team')}"),
         (_negated, _factual_question)),
    Rule("EN-FB-10", Indicator.FINANCIAL_BAIT, Severity.LOW,
         _compile(rf"{_alt('extended warranty', 'factory warranty', 'vehicle warranty', 'car warranty', 'manufacturer warranty', 'service contract', 'warranty')} "
                  rf"(?:\S+ ){{0,20}}?{_alt('expire', 'expiring', 'expired', 'lapsed', 'close your file', 'close out your file', 'close the file', 'final notice', 'last chance', 'final courtesy call', 'reactivate', 'not been registered')}"),
         (_negated,)),
    # Đơn hàng bán lẻ "chưa xác nhận": ngân hàng nói "giao dịch", còn cuộc gọi về "đơn hàng" của Amazon/Apple kèm hủy
    # / xác nhận / hoàn tiền thì gần như luôn là lừa đảo.
    Rule("EN-FB-12", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"{_alt('order', 'purchase', 'charged', 'charge of', 'payment of', 'debited', 'login and purchase')} "
                  rf"(?:\S+ ){{0,30}}?(?:if you {_gap(2)}{_alt('do not', 'did not', 'have not', 'not')} "
                  rf"{_alt('authorize', 'approve', 'made', 'make', 'placed', 'place')}"
                  rf"|{_alt('to cancel your order', 'to cancel this order', 'to cancel the order', 'want to cancel it', 'authorize this order', 'authorize the order', 'refund your amount', 'confirm this order')})"
                  rf"|{_alt('order has been placed on your name', 'order has been placed under your name', 'order placed under your name', 'order placed on your name', 'pre authorized order', 'unauthorized charge', 'order placed for', 'using your amazon account')}"),
         (_factual_question,)),
    Rule("EN-AL-6", Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM,
         _compile(_alt("disconnection of service", "service interruption", "interruption of service", "will get disconnected",
                       "get disconnected in", "disconnection department", "automatic utility outage", "past due balance",
                       "pending balance on the account", "due to non payment", "due to not payment", "avoid power disconnection",
                       "power will get disconnected", "stop the interruption", "until your account will not get fixed",
                       "do not access your account", "unauthorized login attempt", "unauthorized login attempts",
                       "has been breached", "security has been breached", "suspended your social", "suspended your social insurance",
                       "your social will be suspended", "your social will get suspended")), (_factual_question,)),
    Rule("EN-LT-5", Indicator.LEGAL_THREAT, Severity.MEDIUM,
         _compile(_alt("enforcement action", "enforcement actions", "illegal infarctions", "filed on your social",
                       "come up in an investigation", "for fraudulent activities", "for illegal and fraudulent",
                       "used for some kind of fraudulent", "fraudulent activities in the", "discuss about your case",
                       "discuss your case", "take necessary action", "forced to take action", "forced to take legal action",
                       "take action against you", "take legal actions against you", "resolve a crime", "know about this case",
                       "band of drugs", "drugs and cash", "cbp officer", "connect the federal agent", "connect federal agent",
                       "concerned department", "moving forward through your county", "suspicious activities in your financial")),
         (_factual_question,)),
    Rule("EN-FB-13", Indicator.FINANCIAL_BAIT, Severity.MEDIUM,
         _compile(rf"{_alt('qualified for', 'eligible for', 'qualify for', 'give', 'offering')} {_gap(2)}\d+ (?:percent )?"
                  rf"{_alt('off', 'discount', 'interest rate', 'interest')}"),
         (_negated, _factual_question)),
    Rule("EN-LT-4", Indicator.LEGAL_THREAT, Severity.MEDIUM,
         _compile(_alt("case filed under your name", "case registered under your name", "case file registered under your name",
                       "case file under your name", "pending case", "lawsuit filed under your name", "lawsuit filed in your name",
                       "complaint has been filed in your name", "complaint filed against you", "legal proceedings against you",
                       "you are being sued", "being sued for", "allegations pending", "serious allegations", "take legal action",
                       "legal action against you", "proceed with the lawsuit", "property being seized", "will be seized",
                       "illegal activity on your name", "illegal activity in your name", "involved in an investigation",
                       "added to the international blacklist", "forwarded to the district attorney", "avoid arrest",
                       "avoid the proceedings", "sheriff will come", "officers will be dispatched", "local police are on the way",
                       "legal consequences", "settle this matter out of court", "resolve it out of court", "wages may be garnished",
                       "wage garnishment", "lien being placed", "with drugs and your")), (_negated, _factual_question)),
    Rule("EN-AL-4", Indicator.ACCOUNT_LOCK_THREAT, Severity.MEDIUM,
         _compile(rf"(?P<verb>{_alt('suspending', 'blocking', 'freezing', 'cancelling', 'canceling', 'terminating', 'deactivating', 'disconnecting', 'restricting', 'suspend', 'disconnect', 'cut off', 'shut off')}) "
                  rf"{_alt('your', 'the')} {_gap(2)}{_alt('ssn', 'social security', 'social security number', 'benefits', 'account', 'card', 'license', 'passport', 'visa', 'service', 'power', 'water', 'gas', 'electricity', 'internet')}"),
         (_negated, _factual_question, _reported)),
    Rule("EN-SI-13", Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM,
         _compile(rf"have your {_gap(3)}{_alt('card', 'credit card', 'debit card', 'card number', 'security code', 'fsa id', 'social security number', 'ssn', 'bank information', 'banking information', 'account number', 'pin')} {_gap(4)}ready"),
         (_negated,)),
    Rule("EN-SI-14", Indicator.SENSITIVE_INFORMATION, Severity.MEDIUM,
         _compile(rf"{_alt('verify', 'confirm', 'provide', 'update')} {_gap(5)}{_alt('the card for', 'your card for', 'billing information', 'your billing information', 'your billing details', 'your card details', 'the card on file')}"),
         (_negated, _speaker_is_actor, _reported)),
    # Bảo bấm phím / gọi lại một số: robocall thật và tin nhắn hợp pháp đều có, nên tự nó chỉ mức thấp.
    Rule("EN-CH-3", Indicator.CALL_HANDOFF, Severity.LOW,
         # Chỉ lời bảo có số máy hoặc phím bấm; "call back" trơn thì hội thoại hai chiều nào cũng có.
         _compile(rf"{_alt('call us back at', 'call back at', 'call us back on', 'return the call at', 'return this call at', 'call us at', 'call us now at', 'call', 'call now')} "
                  rf"(?:{_alt('at', 'on')} )?\d+"
                  rf"|call {_gap(3)}{_alt('at', 'on')} \d+"
                  rf"|{_alt('press', 'pressed')} {_alt('1', '2', '3', '4', '5', '6', '7', '8', '9', '0', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'zero')}"
                  rf"|{_alt('kindly call back', 'call back at the earliest', 'call us back on the number', 'give me a call back', 'give us a call back', 'number to reach our department', 'my number is', 'contact billing headquarters', 'call the direct billing', 'call our promotional department', 'number you see on your caller id')}"), ()),

    # --- CALL_HANDOFF ---
    Rule("EN-CH-1", Indicator.CALL_HANDOFF, Severity.LOW,
         _compile(rf"(?P<verb>{_HAND_OVER}) {_gap(5)}{_COLLEAGUE}"), (_negated, _factual_question)),
    Rule("EN-CH-2", Indicator.CALL_HANDOFF, Severity.LOW,
         _compile(rf"press {_alt('1', '2', '3', '4', '5', '6', '7', '8', '9', '0', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'zero')} {_gap(3)}"
                  rf"{_alt('to speak', 'to talk', 'to be connected', 'to connect', 'to reach', 'for an agent', 'to be transferred', 'to get', 'for more information', 'to opt out', 'to be removed')}"),
         ()),
)

# Luật bảo người nghe thao tác trên thiết bị.
_DEVICE_INSTRUCTIONS_EN = {"EN-RA-2", "EN-RA-3", "EN-RA-5", "EN-RA-6"}


# Lý do giả hay gặp trong robocall lừa đảo (đe dọa, mồi tiền, đòi trả bằng cách lạ, báo máy nhiễm virus).
_ROBOCALL_PRETEXTS = (Indicator.LEGAL_THREAT, Indicator.ACCOUNT_LOCK_THREAT, Indicator.FINANCIAL_BAIT,
                      Indicator.UNUSUAL_PAYMENT, Indicator.REMOTE_ACCESS_REQUEST, Indicator.HARM_THREAT)
_CALLBACK_RULES = {"EN-CH-2", "EN-CH-3", "EN-SD-5"}
_CH9_EVIDENCE = "callback instruction with a scam pretext"


def escalate(hits: _Hits) -> None:
    """Hai tổ hợp được nâng mức:

    * tự gọi tới báo máy bị nhiễm/bị hack (EN-RA-8, EN-RA-9) rồi hướng dẫn thao tác trên máy, hoặc bảo gọi lại: kịch bản
      giả danh hỗ trợ kỹ thuật, nâng lên HIGH (EN-RA-10);
    * lời bảo bấm phím / gọi lại / giữ máy đi cùng một lý do giả (đe dọa pháp lý, dọa khóa, mồi tiền, trả bằng thẻ quà
      tặng...): khuôn mẫu của robocall lừa đảo, CALL_HANDOFF thành MEDIUM (EN-CH-9). Tin nhắn hợp pháp ("đơn thuốc đã
      sẵn sàng, bấm 1 để nghe lại") không có lý do giả nên không bị nâng.
    """
    callback = set(hits.rule_ids(Indicator.CALL_HANDOFF)) | set(hits.rule_ids(Indicator.SECRECY_DEMAND))
    pretext = any(hits.rule_ids(indicator) for indicator in _ROBOCALL_PRETEXTS) or "EN-U-6" in hits.rule_ids(Indicator.URGENCY)
    if callback & _CALLBACK_RULES and pretext:
        hits.add(Indicator.CALL_HANDOFF, Severity.MEDIUM, _CH9_EVIDENCE, "EN-CH-9")
    remote = set(hits.rule_ids(Indicator.REMOTE_ACCESS_REQUEST))
    if remote & {"EN-RA-8", "EN-RA-9"} and callback & _CALLBACK_RULES:
        hits.add(Indicator.REMOTE_ACCESS_REQUEST, Severity.HIGH, "infection alert with a callback instruction", "EN-RA-10")
    if remote & {"EN-RA-8", "EN-RA-9"} and remote & _DEVICE_INSTRUCTIONS_EN:
        hits.add(Indicator.REMOTE_ACCESS_REQUEST, Severity.HIGH, "infection alert followed by device instructions",
                 "EN-RA-10")


# Câu mở đầu của tổng đài khi KHÁCH tự gọi đến ("Thank you for calling ..., how can I help you?").
_INBOUND_OPENING = re.compile(r"(?<!\S)(?:thank you for calling|thanks for calling|how may i help you|how can i help you|"
                              r"how can i assist you|how may i assist you|what can i help you with|how can i direct your call)(?!\S)")
# Trong cuộc gọi đó, hỏi thông tin để xác minh danh tính và các thao tác chuyển tiền của chính khách là việc bình thường:
# chỉ giữ ở mức thấp. Luật không bị hạ: ghi PIN ra giấy cho "người tới lấy thẻ" (EN-SI-11), chụp ảnh thẻ (EN-SI-9),
# chuyển vào "tài khoản an toàn" (EN-MT-2), phí trả trước, thẻ quà tặng, điều khiển từ xa, OTP...
_INBOUND_CAPPED = {
    Indicator.SENSITIVE_INFORMATION: {"EN-SI-1", "EN-SI-2", "EN-SI-3", "EN-SI-4", "EN-SI-5", "EN-SI-6", "EN-SI-7", "EN-SI-8",
                                      "EN-SI-10", "EN-SI-12", "EN-SI-13", "EN-SI-14"},
    Indicator.MONEY_TRANSFER: {"EN-MT-1", "EN-MT-3"},
    Indicator.REMOTE_ACCESS_REQUEST: {"EN-RA-2", "EN-RA-3", "EN-RA-4"},
    Indicator.FINANCIAL_BAIT: {"EN-FB-12", "EN-FB-14"},
}


def _inbound_service_call(text: str) -> bool:
    """Khách tự gọi tới tổng đài: câu chào của tổng đài viên nằm ở khoảng 60 từ đầu cuộc gọi."""
    opening = " ".join(normalize(text).split()[:60])
    return bool(_INBOUND_OPENING.search(opening))


def _drop_robocall_escalation(match: IndicatorMatch) -> IndicatorMatch:
    if match.code != Indicator.CALL_HANDOFF or "EN-CH-9" not in match.rule_ids:
        return match
    return dataclasses.replace(match, severity=Severity.LOW, rule_ids=[r for r in match.rule_ids if r != "EN-CH-9"],
                               evidence=[e for e in match.evidence if e != _CH9_EVIDENCE])


def _cap_for_inbound(matches: list[IndicatorMatch]) -> list[IndicatorMatch]:
    capped = []
    for match in matches:
        allowed = _INBOUND_CAPPED.get(match.code)
        if allowed and set(match.rule_ids) <= allowed and match.severity != Severity.LOW:
            match = dataclasses.replace(match, severity=Severity.LOW, rule_ids=[*match.rule_ids, "EN-CTX-INBOUND"])
        capped.append(match)
    return capped


class EnglishRuleEngine(RuleEngine):
    """Rule Engine cho transcript tiếng Anh: cùng bộ máy và cùng định dạng kết quả với bộ luật tiếng Việt.

    Khác bộ luật tiếng Việt ở một ngữ cảnh cấp cuộc gọi: khi khách tự gọi tới tổng đài (câu chào "thank you for
    calling ..." ở đầu cuộc), câu hỏi xác minh danh tính và thao tác tiền của chính khách bị hạ xuống LOW (mã EN-CTX-INBOUND
    được thêm vào ruleIds để giải thích). Kẻ lừa đảo gọi đi thì không mở đầu như vậy; với kiểu lừa "gọi lại số trên
    cửa sổ cảnh báo", các luật nguy hiểm thật (điều khiển từ xa, thẻ quà tặng, OTP) không bị hạ.
    """

    def analyze_text(self, text: str, extra_rules: Sequence[Rule] = ()) -> ConversationAnalysis:
        analysis = super().analyze_text(text, extra_rules)
        if _inbound_service_call(text):
            analysis = dataclasses.replace(analysis, indicators=_cap_for_inbound(analysis.indicators))
        return analysis

    def analyze_conversation(self, turns: list[Turn], extra_rules: Sequence[Rule] = ()) -> ConversationAnalysis:
        analysis = super().analyze_conversation(turns, extra_rules)
        if len({turn.speaker for turn in turns}) >= 2:
            # Nâng mức "bấm phím / gọi lại + lý do giả" (EN-CH-9) là khuôn mẫu của tin nhắn ghi âm một chiều; trong hội
            # thoại hai chiều lời hẹn gọi lại là chuyện thường, nên bỏ phần nâng mức đó.
            analysis = dataclasses.replace(analysis, indicators=[_drop_robocall_escalation(m) for m in analysis.indicators])
        if _inbound_service_call(" ".join(turn.text for turn in turns[:3])):
            analysis = dataclasses.replace(analysis, indicators=_cap_for_inbound(analysis.indicators))
        return analysis

    version = RULESET_VERSION_EN
    language = "en"
    rules = RULES_EN
    account_number_rules = ("EN-SI-3",)

    @staticmethod
    def normalize(text: str) -> str:
        return normalize(text)

    @staticmethod
    def escalate(hits: _Hits) -> None:
        escalate(hits)


def custom_rule_en(pattern_id: str, indicator: Indicator, phrase: str) -> Rule:
    """Mẫu do quản trị viên thêm cho cuộc gọi tiếng Anh: như app.rules.custom_rule, chuẩn hóa theo kiểu tiếng Anh."""
    return custom_rule(pattern_id, indicator, phrase, normalizer=normalize)


__all__ = ["RULESET_VERSION_EN", "RULES_EN", "EnglishRuleEngine", "custom_rule_en", "escalate", "normalize"]
