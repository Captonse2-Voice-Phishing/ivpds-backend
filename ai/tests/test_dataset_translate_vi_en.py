"""Kiểm tra bộ lọc, đổi tiền VND -> USD và bảng bản địa hóa của bước dịch Việt -> Anh (E5)."""

import json
from pathlib import Path

import pytest

from tools import dataset_translate_vi_en as tr

MAP = Path(__file__).resolve().parent.parent / "data" / "en_localization_map.json"


@pytest.mark.parametrize(("vietnamese", "expected"), [
    ("chuyển năm triệu đồng ngay", "chuyển $200 ngay"),
    ("ba triệu rưỡi", "$140"),
    ("hai tỷ", "$80,000"),
    ("một tỷ hai", "$48,000"),
    ("500.000 đồng", "$20"),
    ("phí 350 nghìn", "phí $14"),
    ("2,5 tỷ", "$100,000"),
    ("ba trăm năm mươi nghìn", "$14"),
    ("hai trăm bốn chục nghìn", "$10"),
    ("500k", "$20"),
    ("sáu triệu bốn trăm ngàn", "$260"),
])
def test_convert_money_turns_vnd_amounts_into_dollars(vietnamese, expected):
    assert tr.convert_money(vietnamese, 25_000)[0] == expected


@pytest.mark.parametrize("text", ["mã OTP 6 số 123456", "gọi 0912345678", "năm 2023", "hai mươi người", "tầng năm"])
def test_convert_money_leaves_numbers_without_money_units(text):
    assert tr.convert_money(text, 25_000) == (text, 0)


def test_protect_and_restore_carry_real_amounts_through_sentinels():
    marked, values = tr.mark_money("Chuyển tám triệu rồi thêm năm trăm nghìn phí cho năm trăm người.", 25_000)
    assert values == [320, 20]
    vietnamese, mapping = tr.protect(marked, values)
    assert vietnamese == "Chuyển 300 USD rồi thêm 200 USD phí cho năm trăm người."   # 500 đã có trong câu nên bỏ qua
    assert mapping == [(300, 320), (200, 20)]
    assert tr.restore("Send $300 and then 200 bucks for five hundred people.", mapping) == "Send $320 and then $20 for five hundred people."
    assert tr.restore("Send three hundred dollars, then a 200-dollar fee.", mapping) == "Send $320, then a $20 fee."


def test_restore_rejects_a_translation_that_lost_an_amount():
    assert tr.restore("Send $3000 now.", [(300, 320)]) is None
    assert tr.restore("Send the money now.", [(500, 40)]) is None


def test_turns_of_maps_every_speaker_label_to_a_b_c():
    assert tr.turns_of("Người gọi: Alo. Bên nghe: Vâng. Người gọi 2: Chào bác.") == [("A", "Alo."), ("B", "Vâng."), ("C", "Chào bác.")]
    assert tr.turns_of("Bên gọi: Alo. Bên gọi 2: Tôi là đại úy.") == [("A", "Alo."), ("C", "Tôi là đại úy.")]
    assert tr.turns_of("A lô mẹ hả, con nè.") == [(None, "A lô mẹ hả, con nè.")]


def test_chunks_of_splits_long_asr_sentences():
    chunks = tr.chunks_of(" ".join(["từ"] * 130) + ". Câu hai.")
    assert [len(c.split()) for c in chunks] == [60, 60, 10, 2]


def test_filter_reason_accepts_a_normal_translation():
    assert tr.filter_reason("Alo, tôi gọi từ ngân hàng, anh đọc mã OTP giúp em.", "Hello, I'm calling from the bank, read me the OTP code.") is None


@pytest.mark.parametrize(("english", "reason"), [
    ("", "empty"),
    ("Hello, tôi là công an.", "vietnamese_left"),
    ("no no no no no no no no", "repetition"),
    ("Hi.", "length_ratio"),
    ("Please transfer 5 million dong today to this account now please.", "unconverted_money"),
])
def test_filter_reason_rejects_bad_translations(english, reason):
    assert tr.filter_reason("Alo tôi là công an thành phố đang điều tra vụ án của anh", english) == reason


@pytest.mark.skipif(not MAP.is_file(), reason="data/ is not mounted in this test run")
def test_localization_map_is_versioned_and_replaces_whole_words_only():
    data = json.loads(MAP.read_text(encoding="utf-8"))
    assert data["version"] and data["vnd_per_usd"] > 0
    assert "dong" not in data["replacements"] and "VND" not in data["replacements"]
    text, count = tr.localize("I'm from Vietcombank in Hanoi, send it via Zalo or ZaloPay. Hanoians agree.", data["replacements"])
    assert text == "I'm from Chase in Chicago, send it via WhatsApp or Venmo. Hanoians agree."
    assert count == 4
    vietnamese, n = tr.localize("Tôi là công an Hà Nội, gửi qua Zalo.", data["before_translation"])
    assert (vietnamese, n) == ("Tôi là công an Chicago, gửi qua WhatsApp.", 2)
