"""Kiểm tra các hàm làm sạch, gom cụm và chia split của bước chuẩn bị dataset tiếng Anh (E6)."""

import json
import random
from pathlib import Path

import pytest

from tools import dataset_prepare_en as prep

AUDIT = Path(__file__).resolve().parent.parent / "data" / "processed" / "AUDIT_en.json"


def test_unify_speakers_maps_every_source_style_to_a_b():
    assert prep.unify_speakers("caller: Hi. receiver: Hello. Suspect: Pay. Innocent: No.") == "A: Hi. B: Hello. A: Pay. B: No."


def test_repair_mojibake_restores_dashes_and_cp1252_text():
    broken = "the gift card " + chr(0xFFFD) * 3 + " if you could"
    assert prep.repair_mojibake(broken) == ("the gift card — if you could", True)
    assert prep.repair_mojibake("I donâ€™t know")[0] == "I don’t know"
    assert prep.repair_mojibake("plain text") == ("plain text", False)


@pytest.mark.parametrize(("text", "reason"), [
    ("", "empty"),
    ("Yeah, thanks.", "too_short"),
    ("Hello, tôi là công an thành phố đây nhé.", "not_english"),
    ("xin chao anh oi em la nhan vien ngan hang goi den de bao cho anh biet rang tai khoan cua anh dang bi khoa vi co giao dich la", "not_english"),
    ("Hello I am " + chr(0xFFFD) + " calling you now", "encoding"),
])
def test_problem_of_rejects_bad_rows(text, reason):
    assert prep.problem_of(text) == reason


@pytest.mark.parametrize("text", [
    "Good morning, thank you for calling Intellibank. This is Gérard, what can I do for you today?",
    "It's two hours before you're paid.",
])
def test_problem_of_keeps_english_with_european_names_and_short_sentences(text):
    assert prep.problem_of(text) is None


def _row(id_, key, split=None, source="s", label="NORMAL"):
    return {"id": id_, "cluster_key": key, "fixed_split": split, "source": source, "label_name": label}


def test_components_join_same_key_and_near_duplicates():
    rows = [_row("a", "k1"), _row("b", "k1"), _row("c", "k2"), _row("d", "k3")]
    comp = prep.components(rows, [(2, 3, 0.9)])
    assert comp[0] == comp[1] and comp[2] == comp[3] and comp[0] != comp[2]


def test_assign_splits_keeps_translated_split_and_resolves_mixed_clusters():
    rows = [_row("t1", "vi:x", "validation"), _row("t2", "vi:y", "train"), _row("t3", "vi:z", "validation"), _row("n", "n1")]
    comp = prep.components(rows, [(1, 2, 0.95)])           # t2 (train) gần trùng t3 (validation)
    split, dropped = prep.assign_splits(rows, comp, random.Random(0))
    assert split[comp[0]] == "validation"
    assert split[comp[1]] == "train" and dropped == [2]
    assert split[comp[3]] in ("train", "validation")


def test_assign_splits_puts_about_the_validation_share_of_free_clusters_in_validation():
    rows = [_row(str(i), f"k{i}") for i in range(200)]
    split, _ = prep.assign_splits(rows, prep.components(rows, []), random.Random(1))
    assert 28 <= sum(v == "validation" for v in split.values()) <= 32


@pytest.mark.skipif(not AUDIT.is_file(), reason="data/ is not mounted in this test run")
def test_audit_reports_no_leakage_and_no_shared_clusters():
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    assert audit["frozen_test_sha256_checked"] is True
    assert audit["checks"]["clusters_in_both_splits"] == 0
    assert audit["checks"]["translated_rows_outside_original_split"] == 0
    assert audit["checks"]["pii_left_after_masking"] == {"phone_like": 0, "email_like": 0}
    assert "translated_from_vi:youtube_calls" in audit["inputs"]["translated_sources_excluded"]
    for split in audit["splits"].values():
        assert split["synthetic"] + split["real"] == split["total"]
