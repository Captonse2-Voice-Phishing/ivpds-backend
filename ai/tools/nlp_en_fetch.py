"""Tải các nguồn dữ liệu tiếng Anh cho NLP Model (bước E3, docs/PLAN_ENGLISH_SUPPORT.md, docs/E3_DATASET_EN_PROPOSAL.md).

Chạy trên máy host, từ thư mục ``ai``:  py -3 tools/nlp_en_fetch.py [tên nguồn ...]   (hoặc python3)

Chỉ dùng thư viện chuẩn. Kết quả ở data/raw/nlp_en/<nguồn>/ (không vào git) và data/raw/PROVENANCE_en.json.
Mỗi file tải theo đúng commit/revision đã ghi. File LFS của Hugging Face được kiểm SHA-256 công bố; các file khác
(CSV nhỏ của Hugging Face, file GitHub) được ghi SHA-256 lúc tải.
User duyệt ngày 2026-12-08 (CLAUDE.md §15). Vai trò: "train" hoặc "test" (chỉ test, không bao giờ vào train).

CallHome English (TalkBank, chỉ test) cần đăng nhập TalkBank: user tải tay https://talkbank.org/data/ca/CallHome/eng?f=zip
vào data/raw/nlp_en/callhome_talkbank/eng.zip, rồi chạy công cụ này với tên nguồn callhome_talkbank để ghi provenance.
"""

import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "raw"
ROOT = DATA / "nlp_en"
PROVENANCE = DATA / "PROVENANCE_en.json"
HF = "https://huggingface.co/datasets"
APPROVED = "2026-12-08"

SOURCES = {
    "bothbosu_scam_dialogue": {
        "role": "train", "synthetic": True, "license": "Apache-2.0",
        "repo": "BothBosu/scam-dialogue", "revision": "321b961b5ae353e19ed479b960658dcd223d5e06",
        "files": [
            ("README.md", None),
            ("scam-dialogue_test.csv", None),
            ("scam-dialogue_train.csv", None),
        ],
    },
    "bothbosu_single_agent": {
        "role": "train", "synthetic": True, "license": "Apache-2.0",
        "repo": "BothBosu/single-agent-scam-conversations", "revision": "1debe2743472927cd4ed3bf39e8b0d8234bd5e3f",
        "files": [
            ("README.md", None),
            ("single-agent-scam-dialogue_test.csv", None),
            ("single-agent-scam-dialogue_train.csv", None),
        ],
    },
    "bothbosu_multi_agent": {
        "role": "train", "synthetic": True, "license": "Apache-2.0",
        "repo": "BothBosu/multi-agent-scam-conversation", "revision": "709db2b6c37f424c3070f29138abb33971e21ab9",
        "files": [
            ("README.md", None),
            ("agent_conversation_test.csv", None),
            ("agent_conversation_train.csv", None),
        ],
    },
    "shakeleoatmeal": {
        "role": "train", "synthetic": True, "license": "MIT",
        "repo": "shakeleoatmeal/phone-scam-detection-synthetic", "revision": "27a1f6d0cf21dda995130d221383900b060dbcc9",
        "files": [
            ("README.md", None),
            ("data/test-00000-of-00001.parquet", "91687ddc04bb59b9865ed001782a8a542d9704491d11efe3bacbb7e15da124fb"),
            ("data/train-00000-of-00001.parquet", "628452503397e07261192fa361e1f9a0e02c6ac7eca61a2ea82406f54feb51e2"),
            ("data/validation-00000-of-00001.parquet", "034237e6f3a907c599d2b784c668f673e60fb9b943ed4d93561dadfaa886292c"),
        ],
    },
    "aixblock_callcenter": {
        "role": "train", "synthetic": False, "license": "CC-BY-NC-4.0 (research/AI development only; no redistribution)",
        "repo": "AIxBlock/92k-real-world-call-center-scripts-english",
        "revision": "9d40ca13f3e173ad815c89bb8fff144be3ae3146",
        "files": [
            ("(re-uploaded)PII_Redacted_Transcripts_aixblock-automotive-stereo-inbound-104h.zip", "a766d587b20bb26f1abf8c2294fbdf94469ad66166a126ecbe1773b09404d2cf"),
            ("(reupload)PII_redacted_auto_insurance_script.zip", "a81c948c30d829e861298ae60c66860723da69d90afb2ab14f0ebd1e9cd3d887"),
            ("README.md", None),
            ("auto_insurance_customer_service_inbound.zip", "d4892a2018db71290aba190fe4ee47c273b19ae18b185964ba2efc9b41f7e040"),
            ("automotive_and_healthcare_insurance_inbound.zip", "be202055cc7bc639b1590ea872991e2cce8240fb5b73d8f99a1de3dcfa991e3d"),
            ("automotive_inbound.zip", "290906d6b82fe4e343e89f3e0a6a1d4f83ce4fe7d0cad2c57522eb80aa08a387"),
            ("customer_service_general_inbound.zip", "43c1eae23ecd1db5afdcee54bcd7d38b15511faaf2775ae89006c48b183edb01"),
            ("home_ervice_inbound&telecom _outbound.zip", "e93803a9973464f07303efb321d7c340356aea51bb64a1d3aace14f47b268d1e"),
            ("home_service_inbound.zip", "e5ab0954890d413f0fbaf9468b8106a083a0e27ce412e9cceea468adb35e008b"),
            ("insurance_outbound.zip", "7315446229b8706136cc1f6934192710b391b908fb7ab2a3ebb44806f22641e0"),
            ("medical_equipment_outbound.zip", "0d5126014fb3a03d467df86b5d3a4b835f840339e4f1800c2ed53f9025aea00a"),
            ("medicare_inbound.zip", "50d8da9f556c48951cca27360771cd0564004fd7eed4e8f640236173b8b295ea"),
        ],
    },
    "youtube_scam": {
        "role": "test", "synthetic": False,
        "license": "Apache-2.0 (dataset card); copyright of the original YouTube videos NOT VERIFIED",
        "repo": "BothBosu/youtube-scam-conversations", "revision": "d0b94f1e2a9522af4703154c805d02d5c596110d",
        "files": [
            ("youtube_scam_conversations.csv", None),
        ],
    },
    "harper_valley": {
        "role": "train", "synthetic": False, "license": "CC-BY-4.0",
        "url": "https://github.com/cricketclub/gridspace-stanford-harper-valley",
        "revision": "0bd721e877c4a85d8c13ff837e68661ea6200a98",
        "files": [("https://codeload.github.com/cricketclub/gridspace-stanford-harper-valley/zip/"
                   "0bd721e877c4a85d8c13ff837e68661ea6200a98",
                   "f6a43e3597b9045f80d672fbd5ce870e8a5baaf11ce21885aedadf6a024a2276", "harper_valley.zip")],
    },
    "natcs_dstc11": {
        "role": "train", "synthetic": False, "license": "Apache-2.0",
        "url": "https://github.com/amazon-science/dstc11-track2-intent-induction",
        "revision": "969b95a0d7365fbc6cd0e05989f1be6b44e6680c",
        "files": [(f"https://raw.githubusercontent.com/amazon-science/dstc11-track2-intent-induction/"
                   f"969b95a0d7365fbc6cd0e05989f1be6b44e6680c/dstc11/{split}/dialogues.jsonl", None,
                   f"{split}-dialogues.jsonl") for split in ("development", "test-banking", "test-finance")],
    },
    "robocall": {
        "role": "test", "synthetic": False,
        "license": "CC-BY-ND-4.0 (internal use only; do not redistribute modified versions)",
        "url": "https://github.com/wspr-ncsu/robocall-audio-dataset",
        "revision": "5aa6f3bfa8563ce8c1c75ebf8a2271e6ff6b4272",
        "note": "only metadata.csv (Whisper-medium transcripts); audio not needed for NLP",
        "files": [("https://raw.githubusercontent.com/wspr-ncsu/robocall-audio-dataset/"
                   "5aa6f3bfa8563ce8c1c75ebf8a2271e6ff6b4272/metadata.csv", None, "metadata.csv"),
                  ("https://raw.githubusercontent.com/wspr-ncsu/robocall-audio-dataset/"
                   "5aa6f3bfa8563ce8c1c75ebf8a2271e6ff6b4272/LICENSE.md", None, "LICENSE.md")],
    },
    "callhome_talkbank": {
        "role": "test", "synthetic": False,
        "license": "CC-BY-NC-SA (TalkBank; non-commercial; cite LDC97S42 and doi:10.21415/T5KP54)",
        "url": "https://talkbank.org/ca/access/CallHome/eng.html",
        "manual": "https://talkbank.org/data/ca/CallHome/eng?f=zip",
        "files": [],
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, target: Path, expected: str | None) -> str:
    if target.is_file() and (expected is None or sha256(target) == expected):
        return sha256(target)
    partial = target.with_name(target.name + ".part")
    print(f"downloading {url}", flush=True)
    started = time.time()
    with urllib.request.urlopen(urllib.request.Request(url), timeout=120) as response, partial.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
    actual = sha256(partial)
    if expected is not None and actual != expected:
        partial.unlink()
        raise SystemExit(f"{target.name}: SHA-256 {actual} does not match {expected}")
    partial.replace(target)
    print(f"  {target.stat().st_size / 1e6:.1f} MB in {time.time() - started:.0f} s", flush=True)
    return actual


def local_name(remote: str) -> str:
    name = Path(remote).name
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in name)


def main(selected: list[str]) -> int:
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8")) if PROVENANCE.is_file() else {}
    for name, spec in SOURCES.items():
        if selected and name not in selected:
            continue
        folder = ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        files = {}
        if spec.get("manual"):
            target = folder / "eng.zip"
            if not target.is_file():
                print(f"skip {name}: download {spec['manual']} (TalkBank login) to {target}", file=sys.stderr)
                continue
            files["eng.zip"] = {"url": spec["manual"], "sha256": sha256(target), "bytes": target.stat().st_size,
                                "downloadedBy": "user (TalkBank login)"}
        for entry in spec["files"]:
            if "repo" in spec:
                remote, expected = entry
                url = f"{HF}/{spec['repo']}/resolve/{spec['revision']}/{urllib.parse.quote(remote)}"
                target = folder / local_name(remote)
            else:
                url, expected, local = entry
                target = folder / local
            files[target.name] = {"url": url, "sha256": download(url, target, expected),
                                  "bytes": target.stat().st_size}
        provenance[name] = {k: v for k, v in spec.items() if k != "files"} | {
            "files": files, "approved": APPROVED, "use": "English NLP model (E3+); role=" + spec["role"]}
        PROVENANCE.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        print(f"ok  {name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
