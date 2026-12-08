"""Kiểm tra công cụ dựng tập test tiếng Anh (bước E4) và tính toàn vẹn của các tập đã đóng băng."""

import hashlib
import json
from pathlib import Path

import pytest

from tools import en_test_build as build

MANIFEST = Path(__file__).resolve().parent.parent / "data" / "processed" / "MANIFEST_en_test.json"


def test_plain_removes_speaker_tags_of_every_source_format():
    text = "caller: Hello. receiver: Hi there. A: test B: ok Suspect: one Innocent: two Person A: three Agent: four"
    assert build.plain(text) == "Hello. Hi there. test ok one two three four"


def test_plain_keeps_ordinary_colons_and_single_letters():
    assert build.plain("A: The meeting is at 10:30. I have a plan: call B.") == "The meeting is at 10:30. I have a plan: call B."


def test_mask_phones_replaces_callback_numbers_but_not_money_or_years():
    text, count = build.mask_phones("Call 844-649-1413 or 2-1-3-6-0-0-7-5-7-9 now. It cost $1,537.35 in 2023.")
    assert text == "Call 555-0100 or 555-0100 now. It cost $1,537.35 in 2023."
    assert count == 2
    assert build.mask_phones("Write to portal@example.com today.") == ("Write to an email address today.", 1)


def test_fill_aix_replaces_redaction_placeholders_with_plain_words():
    assert build.fill_aix("My name is [PERSON_NAME] from [LOCATION], it costs $[MONEY_AMOUNT].") == \
        "My name is Alex from Springfield, it costs $50."
    assert "[" not in build.fill_aix("[SOMETHING_NEW] here")


def test_near_duplicate_pairs_finds_copies_and_ignores_different_texts():
    base = "this is officer miller from the sheriff department you missed jury duty and must pay a bond today " * 3
    texts = [base, base + " thank you", "hi mom we are coming for dinner on sunday with the kids and the dog " * 3]
    pairs = build.near_duplicate_pairs(texts)
    assert [(i, j) for i, j, _ in pairs] == [(0, 1)]
    cross = build.near_duplicate_pairs([texts[2]], texts[:2])
    assert cross == []


def test_speakers_counts_distinct_tags():
    assert build.speakers("A: hi B: hello A: bye") == 2
    assert build.speakers("A: hi B: hello C: hey") == 3
    assert build.speakers("no tags here") == 1


@pytest.mark.skipif(not MANIFEST.is_file(), reason="English test sets not built on this machine")
def test_frozen_english_test_sets_match_manifest():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for name, info in manifest["files"].items():
        path = MANIFEST.parent / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == info["sha256"], f"{name} changed after freezing"
        rows = [json.loads(line) for line in path.open(encoding="utf-8")]
        assert len(rows) == info["samples"]
        assert all(r["language"] == "en" and r["label_name"] in ("NORMAL", "PHISHING") for r in rows)
    reserved = MANIFEST.parent / manifest["reserved"]["file"]
    assert hashlib.sha256(reserved.read_bytes()).hexdigest() == manifest["reserved"]["sha256"]
