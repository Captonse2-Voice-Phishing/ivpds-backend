# E2 — Model nhận dạng tiếng Anh (2026-12-08)

## Quyết định
- **D2 = faster-distil-whisper-large-v3 (int8, CPU)**. User chọn trực tiếp, **không đo** (lựa chọn "2" ngày 2026-12-08).
- Độ chính xác (WER) của model này trên tiếng Anh thật: **NOT VERIFIED**. Không có con số WER nào cho model đã chọn.
- Ngưỡng tự phát hiện ngôn ngữ (0,8): giữ mặc định, **NOT VERIFIED** trên audio thật.

## Số liệu tham khảo đã đo được (KHÔNG phải model đã chọn)
Model **faster-whisper-small.en** (int8, CPU, 16 luồng Docker), bộ `data/stt_en/eval/manifest.jsonl` (649 mẫu, 62,6 phút).
WER/CER tính theo corpus, chuẩn hóa bằng Whisper EnglishTextNormalizer. RTF = thời gian xử lý / thời lượng audio.

| Nguồn | WER gốc | WER điện thoại (8 kHz μ-law) | RTF gốc |
|---|---|---|---|
| harper_valley | 29,9% | 29,4% | 0,33 |
| earnings22 | 30,3% | 28,4% | 0,21 |
| ami_ihm | 20,3% | 23,3% | 0,41 |
| ami_sdm | 37,8% | 43,3% | 0,40 |
| librispeech_test_clean | 3,0% | 3,0% | 0,29 |
| librispeech_test_other | 5,7% | 6,4% | 0,23 |
| peoples_speech | 68,5% ⚠ | 66,7% ⚠ | 0,21 |
| **Tất cả** | **27,7%** | **28,0%** | 0,27 |

RAM đỉnh: 1201 MB (gốc), 1350 MB (điện thoại). Chi tiết từng mẫu: `*.samples.jsonl` (gitignored), tóm tắt: `*.summary.json`.

⚠ People's Speech: WER cao bất thường, nghi văn bản chuẩn lệch audio; chưa kiểm tra — **NOT VERIFIED**, không dùng số này để kết luận.

## Đã dừng / không có kết quả
- medium.en (âm thanh gốc) đã chạy xong 649 mẫu nhưng file kết quả bị xóa nhầm khi dừng phép đo — **không có số liệu**.
- medium.en (điện thoại), distil-large-v3, large-v3-turbo, toàn bộ CallHome: **không chạy** (user dừng đo).

## Chạy lại
```sh
# trong thư mục ai, Git Bash cần MSYS_NO_PATHCONV=1
docker run --rm --user root -v "$PWD:/work" -w /work ivpds/ai:test sh -c "pip install -q pyarrow==21.0.0 && python -m tools.stt_en_eval_build && python -m tools.stt_en_eval_callhome"
docker run --rm -v "$PWD:/work" -v "$PWD/models/stt:/opt/models/stt:ro" -w /work ivpds/ai:test sh training/run_stt_en.sh
# CallHome: thêm -e MANIFEST=data/stt_en/eval/manifest_callhome.jsonl -e TAG=.callhome (cần sửa run_stt_en.sh hỗ trợ TAG)
```
