# KẾ HOẠCH BỔ SUNG CUỘC GỌI LỪA ĐẢO HAI CHIỀU THẬT CHO NLP TIẾNG ANH

> Trạng thái: **NGUỒN ĐÃ DUYỆT (2026-12-09)**: rivalcults, sumitkant, UCI Beat Scams. **T1–T5 XONG (2026-12-09). T5: r2 KHÔNG đạt quy tắc chọn (điều kiện 2) → giữ `distilroberta-en-all`.** T6 XONG (chấm test một lần, chỉ để tham khảo; xác nhận giữ model cũ). T7 KHÔNG làm (r2 không được chọn).
> Ngày lập: 2026-12-09. Nối tiếp `PLAN_ENGLISH_SUPPORT.md` (E0–E12 đã xong, English support = PARTIALLY VERIFIED).
> Phạm vi: chỉ NLP Model tiếng Anh. Không đổi PhoBERT, luật hay Risk Engine tiếng Việt, và không chỉnh luật hay Risk Engine tiếng Anh theo test.

---

## 0. Vì sao làm

Trên test đóng băng `test_real_calls_en` (E8/E12), `distilroberta-en-all` cho kết quả:
- robocall một chiều: 87/108 cuộc (81%)
- **cuộc lừa đảo hội thoại hai chiều (youtube_scam): chỉ bắt được 8/20 cuộc (40%)**

Train hiện có 6.704 mẫu PHISHING, **toàn bộ là synthetic**: dịch từ tiếng Việt, BothBosu, shakeleoatmeal, hội thoại do Claude viết. Phần lớn là hội thoại ngắn, lộ liễu. Hiện chưa có cuộc lừa đảo tiếng Anh thật nào trong train.

Mục tiêu: thêm cuộc gọi lừa đảo **thật, hai chiều, dài, dấu hiệu rải rác** vào train, rồi đo lại.
Kết quả có thể không cải thiện. Nếu vậy, báo cáo đúng như thế.

## 1. Nguồn đã duyệt (user, 2026-12-09)

| Nguồn | License | Nội dung | Vai trò |
|---|---|---|---|
| `rivalcults/youtube-scam-phone-call-transcripts` (Kaggle, version 2) | CC0 | 243 transcript thật (219 video, khoảng 30 kênh scam-baiting), chỉ phần đầu cuộc gọi, trung vị 154 từ, người đã sửa tay; đã xóa tên, số điện thoại, địa chỉ | PHISHING, train + validation |
| `sumitkant/scam-nonscam-youtube-calls` (HF @ `3fc2cfac7b16`) | **UNKNOWN**: user chấp nhận vì dự án chỉ chạy local, không phát tán, không thương mại | Audio thật: 13 cuộc lừa đảo (1 cuộc tiếng Hindi bị loại ở T2 → 12 cuộc tiếng Anh, **152 phút đo thật**), 9 cuộc chăm sóc khách hàng bình thường hoặc căng thẳng (**70 phút đo thật**). Lúc duyệt đã báo nhầm khoảng 427/206 phút (ước theo dung lượng file với giả định sai 16 kHz; thực tế đoạn là 48 kHz, 30 giây) | PHISHING + NORMAL, train + validation |
| UCI "Study on Scam Calls" (Beat Scams, `gitlab.com/beatscams/study-on-scam-calls`, nhánh `master`; NSF #1813858; bài báo Harris, Derakhshan, Carlsson, STAST 2021). Duyệt thêm 2026-12-09 | **UNKNOWN**: không có file license, README yêu cầu trích dẫn bài báo. User chấp nhận vì chỉ dùng local | 186 cuộc tấn công thật gọi tới sinh viên thật (27 kịch bản, 3 kiểu cớ), có audio mp3 + transcript do người gõ (docx) + `CallInfo.xlsx` (kịch bản, thành công hay không) | PHISHING, train + validation |

Đã kiểm trước khi duyệt:
- rivalcults không trùng video nào với 20 cuộc youtube_scam của test. Mức giống tối đa là 13,8% tính theo 6-gram, chỉ là câu thoại chung của kịch bản lừa đảo.
- **4 dòng rivalcults trùng robocall** của test hoặc tune (id 3, 4, 24, 34) → **loại**.
- Tên video sumitkant không trùng tên video youtube_scam. Chưa kiểm được nội dung (chưa chép lời), sẽ kiểm ở T3.

Hạn chế đã biết:
- Người nghe là scam-baiter, không phải nạn nhân thật. Lời kẻ lừa đảo là thật, phản ứng của người nghe thì không điển hình.
- rivalcults viết thường, không dấu câu, và chỉ có lớp PHISHING. Model có thể học mẹo "không dấu câu = lừa đảo" (xem T4).
- sumitkant có ít cuộc. Một cuộc dài phải cắt nhỏ, nên một đoạn của cuộc lừa đảo có thể không chứa dấu hiệu nào nhưng vẫn mang nhãn PHISHING (nhiễu nhãn).
- UCI: bối cảnh hẹp (giả phòng đào tạo/IT của trường, đòi địa chỉ, IP, SSN), và mỗi kịch bản lặp lại ở nhiều cuộc. Cuối mỗi cuộc có đoạn tiết lộ "đây là nghiên cứu của giáo sư Harris" → **phải cắt** (xem T3), nếu không model sẽ học nhầm câu tiết lộ.
- Ưu điểm của UCI: người nghe là **nạn nhân thật** (nhiều người bị lừa), không phải scam-baiter.

## 2. Nguyên tắc (không đổi so với E4–E8)

1. **Test đóng băng giữ nguyên**: `test_real_calls_en`, `test_en_context`, `test_en_native_synth`. Hash phải khớp `MANIFEST_en_test.json` trước và sau.
2. Không xem nội dung test trong lúc làm dữ liệu hay chọn model. Kiểm trùng thì chỉ chạy bằng script và chỉ in con số.
3. Chia theo **video/cuộc gọi**: mọi đoạn của cùng một cuộc nằm trọn trong một split.
4. **Quy tắc chọn model được ghi TRƯỚC khi train** (mục T5). Test chỉ chấm **một lần** sau khi đã ghi quyết định.
5. Ghi nguồn gốc đầy đủ vào `ai/data/raw/PROVENANCE_en.json`: revision, SHA256, license, quyết định của user.

## 3. Các bước

### T1: Tải dữ liệu + ghi nguồn gốc
- `ai/tools/nlp_en_twoway_fetch.py`: tải đúng revision đã kiểm, ghi SHA256, giải nén vào `ai/data/raw/nlp_en/rivalcults/`, `ai/data/raw/nlp_en/sumitkant/` và `ai/data/raw/nlp_en/uci_beatscams/` (UCI tải qua GitLab API, ghi commit SHA của nhánh `master`).
- Kaggle tải qua `https://www.kaggle.com/api/v1/datasets/download/...`; HF tải theo commit cố định.
- Thêm 3 mục vào `PROVENANCE_en.json`. Với sumitkant và UCI ghi `license: UNKNOWN`, `user_decision: "local-only, approved 2026-12-09"`.
- Không commit audio hay dữ liệu thô (giống các nguồn trước).

**DONE khi:** file có đủ, SHA khớp, provenance ghi xong.

**Kết quả T1 (2026-12-09):** `py -3 tools/nlp_en_twoway_fetch.py` trên host (Python 3.13.7).
| Nguồn | File tải | SHA-256 | Đã giải nén |
|---|---|---|---|
| rivalcults (Kaggle v2) | `rivalcults_v2.zip`, 0,15 MB | `3f674977…384cedd` (ghi lúc tải) | `FullTranscriptData.csv` + `.xlsx` |
| sumitkant (HF @ 3fc2cfac) | `NONSCAM.tar.gz` 324,7 MB; `SCAM.tar.gz` 986,2 MB | **khớp SHA LFS công bố** | 439 đoạn wav; 13 file gốc mp3 (chỉ phía SCAM) |
| uci_beatscams (GitLab @ d28e0167) | `uci_beatscams_d28e0167.zip`, 300,7 MB | `32968eb4…d8870a` (ghi lúc tải) | 186 mp3, 185 transcript docx, 27 kịch bản, `CallInfo.xlsx`, `ScriptInfo.xlsx` |
- `PROVENANCE_en.json`: thêm 3 mục; các mục cũ không đổi (đã so sánh với bản trước T1). Có `archive_folders` (thư mục nào thuộc file nén nào) và SHA-256 của 217 file văn bản sau giải nén.
- Phát hiện, xử lý ở T2/T3:
  - sumitkant: SCAM và NONSCAM **cùng giải nén vào `my_folder/`**. Nhãn lấy theo `archive_folders`, **không** theo tên thư mục. SCAM = 12 cuộc (có file gốc trong `downloads_originals/`), NONSCAM = 9 cuộc (**không có file gốc** → ghép các đoạn theo thứ tự rồi mới chép lời).
  - sumitkant: file gốc `Flipkart Fraud call Recording…` có tiêu đề tiếng Hindi và không có thư mục đoạn tương ứng. Nhiều khả năng không phải tiếng Anh → kiểm ngôn ngữ ở T2, không phải tiếng Anh thì loại.
  - UCI: cuộc **149** có audio nhưng **không có transcript**. Mặc định loại (không chép lời bằng máy để giữ nguồn "người gõ" đồng nhất).

### T2: Chép lời audio sumitkant
- `ai/tools/en_twoway_transcribe.py`: dùng **đúng pipeline của AI service** (FFmpeg chuẩn hóa + `distil-large-v3`, như `tools/en_test_transcribe.py`), chạy trong container `ivpds/ai:test`.
- SCAM: dùng file gốc trong `downloads_originals/` (trọn cuộc), không chép cả các đoạn đã cắt vì chúng trùng với file gốc. NONSCAM không có file gốc: ghép các đoạn `segmentN*.wav` theo số thứ tự rồi chép lời. File chỉ có ở một bên (`Flipkart`) thì kiểm ngôn ngữ, không phải tiếng Anh thì loại.
- Ghi ra `transcripts_whisper_en.jsonl`: id cuộc, nhãn SCAM hoặc NONSCAM theo thư mục, tên model, thời gian xử lý. Chạy lại thì bỏ qua cuộc đã chép.
- Ước tính ban đầu (sai, xem kết quả): khoảng 10,5 giờ audio. Thực tế 3,8 giờ.
- Claude đọc lướt từng transcript để xác nhận nhãn thư mục đúng (ví dụ cuộc "NONSCAM" không phải lừa đảo). Ghi `annotator: claude`.

**DONE khi:** đủ transcript, không cuộc nào lỗi, nhãn đã xác nhận.

**Kết quả T2 (2026-12-09):** `tools/en_twoway_transcribe.py` trong `ivpds/ai:dev`, faster-distil-whisper-large-v3 (int8, CPU, beam 5, VAD), 4 tiến trình × 4 luồng CPU, gộp bằng `--merge` → `data/raw/nlp_en/sumitkant/transcripts_whisper_en.jsonl` (22 dòng, không thiếu cuộc nào).
| Nhóm | Cuộc | Audio (đo thật) | Số từ | Thời gian STT |
|---|---|---|---|---|
| PHISHING tiếng Anh | 12 | 152,4 phút | 22.113 | 57,2 phút |
| NORMAL tiếng Anh | 9 | 70,0 phút | 10.465 | 36,3 phút |
| Bị loại: Flipkart (nhận là tiếng Hindi) | 1 | 7,5 phút | — | không chép lời |
- Ngôn ngữ: 21 cuộc còn lại nhận là `en` với xác suất 0,90–1,00.
- Sự cố khi chạy, đã xử lý:
  - (1) tên thư mục có dấu nháy đơn làm hỏng danh sách FFmpeg concat → sửa escape;
  - (2) thiếu RAM (Docker 8 GB): 4 tiến trình chạy cùng container `ivpds-ai` của compose thì bị OOM (exit 137) → dừng `ivpds-ai` trong lúc chạy (đã bật lại sau T2), cuộc 43 phút chạy một mình.
  - Kết quả không đổi vì mỗi cuộc chép lời một lần, từ đầu.
- Claude đọc lướt cả 21 transcript: **nhãn theo thư mục đúng** (9 NORMAL là chăm sóc khách hàng thật hoặc đóng vai; 12 PHISHING là lừa đảo hỗ trợ kỹ thuật, giả ngân hàng, giả IRS, Telstra, DEA). `annotator: claude`.
- **Phát hiện cho T3:** nhiều video PHISHING có **lời dẫn của YouTuber** ở đầu/cuối ("welcome to another video", "in this episode…", "check out more videos like this one…", lời khuyên chống lừa đảo). Phải cắt theo mốc thời gian trong `segments`, nếu không model học nhầm lời dẫn video là dấu hiệu lừa đảo. "ESI Phone Scam" (64 từ) là cuộc kẻ lừa đảo bỏ ngang, gần như không có dấu hiệu → xét loại ở T3.

### T3: Làm sạch + kiểm trùng
- rivalcults: loại 4 dòng trùng robocall (id 3, 4, 24, 34); loại dòng < 20 từ; gộp các dòng cùng video vào một cluster.
- UCI: dùng **transcript do người gõ** (docx), không chép lời lại audio. Bỏ dòng "Participant ID", mốc thời gian `[m:ss]`, ghi chú trong ngoặc vuông (`[censored]`, `[long pause]`…); đổi Attacker/Victim thành A:/B:. **Cắt từ câu tiết lộ nghiên cứu trở về sau** (tìm "research study", "Professor Harris", "the study"…). Claude kiểm tay một mẫu để chắc đã cắt đúng chỗ. Cuộc nào sau khi cắt còn < 20 từ thì loại. `cluster_key` = số kịch bản.
- sumitkant: cắt mỗi cuộc thành đoạn khoảng 400 từ (theo ranh giới câu của Whisper), `cluster_key` = id cuộc.
- Che số điện thoại và email bằng `mask_phones` (giống E4).
- Kiểm trùng gần đúng (`near_duplicate_pairs`) với **cả 3 tập test, tune_en_robocall_real và train/validation hiện có**. Có trùng thì loại và ghi lại. Chỉ in số lượng, không in nội dung test.

**DONE khi:** báo cáo số dòng còn lại theo nguồn/nhãn, số dòng bị loại kèm lý do, số trùng với test = 0.

**Kết quả T3 (2026-12-09):** `tools/en_twoway_clean.py` trong `ivpds/ai:dev` → `data/raw/nlp_en/twoway_clean.jsonl` + `twoway_clean_report.json`.
| Nguồn / nhãn | Mẫu | Cluster (đơn vị chia split) | Số từ (min / trung vị / max) |
|---|---|---|---|
| rivalcults / PHISHING | 238 | 220 video | 23 / 155 / 306 |
| uci_beatscams / PHISHING | 184 | 27 kịch bản | 25 / 90 / 303 |
| sumitkant / PHISHING | 52 đoạn | 10 cuộc | 64 / 403 / 456 |
| sumitkant / NORMAL | 28 đoạn | 9 cuộc | 71 / 403 / 483 |
| **Tổng** | **502** (474 PHISHING, 28 NORMAL), tất cả `synthetic: false` | | |
- Bị loại:
  - 4 dòng rivalcults trùng robocall;
  - 2 mẫu gần trùng trong chính dữ liệu mới (Jaccard ≥ 0,9: rc-137, uci-202);
  - sumitkant "Scam Amazon Suspicious Order Call": người dẫn chen lời suốt cuộc, lời khuyên chống lừa đảo sẽ bị gán nhãn PHISHING;
  - sumitkant Flipkart: tiếng Hindi.
- **Kiểm trùng = 0** với test_real_calls_en, test_en_context, test_en_native_synth, validation_en_context, tune_en_robocall_real, validation_en_robocall, train_en, validation_en. Hai cách kiểm: Jaccard 5-gram ≥ 0,8 và ≥ 20% 8-gram của mẫu mới nằm trong một dòng cũ. Chỉ in số đếm, không in nội dung test.
- UCI:
  - cắt câu tiết lộ ở 169/185 cuộc; 16 cuộc nạn nhân cúp máy trước khi tiết lộ nên giữ cả cuộc;
  - luật cắt gồm "study/professor/harris/research" (trừ "study room", cuộc 85) và "I'm (actually) not from/with/at…", "I'm part of…" (câu tiết lộ bị tách dòng, ví dụ cuộc 86);
  - `[censored]` → "Alex"; các ghi chú trong ngoặc vuông và mốc thời gian bị bỏ; Attacker/Victim → A:/B:;
  - `86.docx` hỏng mục lục zip, đọc thẳng local header;
  - Claude kiểm tay dòng cuối của các mẫu và 17 cuộc không có câu "study".
- sumitkant, phần giữ lại (giây):
  - Pure Raging 24,0–2576,5;
  - Cold Call 10,9–1301,9;
  - British 39,35–hết;
  - Julie 0–808,3 (bỏ khoảng 4,5 phút bình luận BBB);
  - các cuộc khác giữ cả cuộc.
  - Mỗi cuộc cắt thành đoạn khoảng 400 từ theo ranh giới câu Whisper; đoạn cuối < 100 từ thì gộp vào đoạn trước.
- Che 7 số điện thoại/email bằng `mask_phones`.
- **Lưu ý cho T4/T5:**
  - lớp NORMAL mới chỉ có 28 đoạn (9 cuộc). Mất cân bằng nằm trong phần dữ liệu mới, nhưng train cũ đã có 6.162 cuộc NORMAL thật;
  - UCI là transcript do người gõ, có nhiều "Uhm", "…" và chỉ có lớp PHISHING. Ngoài kiểu chữ thường/không dấu câu, mục "kiểm mẹo" ở T5 cũng nên xét kiểu ngập ngừng này.

### T4: Chia split + dựng lại train/validation
- Thêm 3 nguồn vào `tools/dataset_prepare_en.py`, `synthetic: false`, `transcript` ghi rõ nguồn: "YouTube auto-caption, sửa tay", "Whisper distil-large-v3" hoặc "người gõ (UCI)".
- Chia theo cluster (video/cuộc), seed 20261209:
  - khoảng **80% → `train_en`**
  - khoảng **20% → tập mới `validation_en_twoway_real.jsonl`**: không train, dùng để đo cải thiện thay cho test.
  - UCI chia **theo kịch bản** (27 kịch bản): khoảng 5–6 kịch bản vào validation, phủ đủ 3 kiểu cớ.
  - sumitkant ít cuộc nên chia tay theo cuộc: ít nhất 2 cuộc lừa đảo và 2 cuộc bình thường vào validation, ghi danh sách cụ thể.
- **Chống mẹo "không dấu câu = lừa đảo"**: tạo thêm một bản viết thường, bỏ dấu câu của một số cuộc NORMAL thật trong train (AIxBlock/Harper Valley/NatCS), số lượng bằng số dòng rivalcults trong train, cùng cluster với bản gốc. Kiểm lại ở T5 (mục "kiểm mẹo").
- Chạy lại `dataset_prepare_en.py`; cập nhật `AUDIT_en.json`; kiểm hash test vẫn khớp MANIFEST.

**DONE khi:** AUDIT mới cho thấy số mẫu PHISHING thật trong train > 0, tỷ lệ synthetic mới, rò rỉ = 0, hash test không đổi.
**DỪNG**: báo cáo dữ liệu, chờ `Continue T5`.

**Kết quả T4 (2026-12-09):** `tools/dataset_prepare_en_twoway.py` trong `ivpds/ai:dev`; `--verify` đạt.

**Thay đổi so với plan:** không chạy lại `dataset_prepare_en.py` mà ghép thêm:
- `train_en.jsonl` và `validation_en.jsonl` **giữ nguyên từng byte** (SHA khớp AUDIT_en.json trước và sau) để model E8 vẫn tái tạo được và phép so sánh công bằng;
- dữ liệu train mới ở **file mới `train_en_r2.jsonl`**;
- T5 cần thêm tùy chọn chọn file train cho `training/finetune.py` / `baseline.py`, và thêm `validation_en_twoway_real` vào danh sách tập đánh giá trong `training/common.py`.

| Tập | Tổng | Thật | Synthetic | Bản viết thường | NORMAL / PHISHING | PHISHING thật | PHISHING synthetic |
|---|---|---|---|---|---|---|---|
| train_en (E8, không đổi) | 18.344 | 6.162 | 12.182 (66,4%) | 0 | 11.640 / 6.704 | 0 | 100% |
| **train_en_r2** | **18.945** | 6.573 + 190 bản viết thường | 12.182 (64,3%) | 190 | 11.854 / 7.091 | **387** | **94,5%** |
| **validation_en_twoway_real** (mới, không train) | **91** | 91 | 0 | 0 | 4 / 87 | 87 | 0% |

- Phần mới trong train: 411 dòng (rivalcults 190, UCI 147, sumitkant 50 PHISHING + 24 NORMAL), 219 cụm.
- Validation mới:
  - rivalcults 48 dòng (39 video);
  - UCI 37 cuộc thuộc **kịch bản 6, 11, 16, 18, 23** (đủ 3 kiểu cớ);
  - sumitkant 2 cuộc NORMAL (IrateCustomerServicecall, UnexpectedCreditCardFee) và 2 cuộc PHISHING (DEA, Actual live SCAM CALL).
  - Danh sách cụm đầy đủ ở `AUDIT_en_twoway.json`.
- 190 bản "viết thường, bỏ dấu câu" lấy ngẫu nhiên (seed 20261209) từ NORMAL thật của train cũ (AIxBlock/Harper Valley/NatCS). Số lượng bằng số dòng rivalcults trong train. Cùng cụm với bản gốc. Đánh dấu `augmentation: lowercase_no_punctuation` (không phải synthetic: chữ vẫn là cuộc gọi thật).
- Kiểm tra:
  - 0 cụm chung giữa train_en_r2 và validation mới;
  - 0 cặp gần trùng giữa validation mới và train_en_r2;
  - 0 cặp gần trùng giữa dữ liệu mới và các tập đóng băng/tune/validation_en;
  - hash 4 tập test đóng băng khớp MANIFEST.
- Hash: `train_en_r2.jsonl` `87e2c9d0…d1b27b696`, `validation_en_twoway_real.jsonl` `67870829…a768522b2ed1d78baf` (đủ ở AUDIT).
- **Hạn chế của validation mới:**
  - chỉ có 4 dòng NORMAL, nên chủ yếu đo **recall**; báo nhầm vẫn đo trên tập chọn model E8 (có cuộc NORMAL thật);
  - trung vị 98 từ, chỉ 2 cuộc lừa đảo dài khoảng 300–400 từ: đo kém kiểu cuộc gọi dài như youtube_scam của test;
  - 91 mẫu còn ít: chênh 2–3 mẫu là khoảng 2–3 điểm recall.

### T5: Train + chọn model (không chấm test)
- Train `distilroberta-en-all-r2`: cùng cấu hình E8 (distilroberta-base @ fb53ab88, seed 20261009, max_length 256, stride 128, tối đa 6 đoạn/cuộc/epoch, AdamW lr 2e-5, bf16, batch 16), GPU RTX 3050 4 GB.
- Kèm baseline TF-IDF + LogReg trên dữ liệu mới để so sánh.
- Chấm trên: tập chọn model của E8 (`load_selection_en`, 1.607 mẫu), `validation_en`, **`validation_en_twoway_real`**.
- **Kiểm mẹo**: chấm lại các cuộc NORMAL thật của validation sau khi viết thường và bỏ dấu câu. Tỷ lệ báo nhầm không được tăng quá 2 điểm phần trăm so với bản gốc.
- **Quy tắc chọn model (ghi trước khi train):** chọn r2 thay `distilroberta-en-all` chỉ khi **đủ cả ba** điều kiện:
  1. recall PHISHING trên `validation_en_twoway_real` tăng so với model hiện tại;
  2. macro F1 trên tập chọn model E8 giảm không quá 0,01;
  3. đạt yêu cầu ở mục "kiểm mẹo".
  Nếu không đạt thì giữ model cũ và báo cáo.
- Ghi quyết định vào `training/reports/twoway-en-selection.json` **trước khi** chấm test.

**DỪNG**: báo cáo số liệu validation và quyết định chọn, chờ `Continue T6`.

**Kết quả T5 (2026-12-09):** `training/run_twoway_en.sh` trong `ivpds/train:dev` (build lại), `--gpus all`, RTX 3050 Laptop 4 GB. Thêm `--train-file` vào `training/finetune.py` / `baseline.py`, thêm `validation_en_twoway_real` vào tập đánh giá tiếng Anh (`training/common.py`), script so sánh `training/twoway_en_check.py`. Không chấm tập test đóng băng; hash 4 file trong `MANIFEST_en_test.json` vẫn khớp sau khi chạy.
- `distilroberta-en-all-r2`: train 18.945 mẫu (46.321 đoạn/epoch), **1.656 giây (27,6 phút)**, checkpoint tốt nhất epoch 3 (gộp `mean`). (Ghi chú: model cũ cũng chỉ train 27 phút; con số "5 tiếng" trước đây là cả đợt E8 gồm 5 model.)
- Số liệu (ngưỡng 0,5, chấm lại cả hai model trong cùng lần chạy):

| Model | Selection E8 (1.607) macro F1 / FP / FN | validation_en macro F1 / FP / FN | twoway_real recall (87 PHISHING) | rivalcults / UCI / sumitkant |
|---|---|---|---|---|
| distilroberta-en-all (hiện tại) | **0,9473** / 21 / 41 | 0,9720 / 41 / 42 | 0,506 | 22/48 · 21/37 · 1/2 |
| **distilroberta-en-all-r2** | 0,9252 / 7 / 77 | 0,9806 / 11 / 46 | **0,943** | 44/48 · 37/37 · 1/2 |
| baseline-en-all (TF-IDF) | 0,9142 / 6 / 89 | 0,9694 / 29 / 61 | 0,115 | |
| baseline-en-all-r2 (TF-IDF) | 0,9425 / 10 / 56 | 0,9712 / 41 / 44 | 0,977 | |

- Selection theo nguồn (r2 so với hiện tại): robocall thật recall 0,856 → **0,749**; robocall Claude viết 0,975 → 0,892; hội thoại viết tay 0,887 → 0,839; báo nhầm 21 → 7.
- Kiểm mẹo: FP trên 1.089 cuộc NORMAL thật của validation_en: gốc 0%, viết thường + bỏ dấu câu 0% (Δ = 0 do `normalize_for_model` đã chuẩn hóa sẵn; điều kiện này không phân biệt được gì). Thêm (chỉ tham khảo): chèn từ đệm uh/um → 0,46% (model cũ 0,37%).
- Model cũ chấm lại ra selection macro F1 0,9473 (nhật ký E8 ghi 0,9482): chênh nhỏ do chấm bằng `TextClassifier` ngoài vòng train; quyết định dùng số chấm lại cho cả hai.
- **Quyết định (`training/reports/twoway-en-selection.json`):** điều kiện 1 ĐẠT (0,506 → 0,943), điều kiện 2 **TRƯỢT** (giảm 0,0221 > 0,01), điều kiện 3 ĐẠT. → **Giữ `distilroberta-en-all`.**
- Nhận xét:
  - r2 học được hội thoại hai chiều nhưng mất recall trên robocall một chiều, tức đổi một kiểu lừa đảo lấy kiểu khác, đồng thời bớt báo nhầm.
  - `validation_en_twoway_real` cùng nguồn với dữ liệu train mới (khác video/kịch bản nhưng cùng kênh, cùng bối cảnh UCI), nên recall 0,94 lạc quan hơn thực tế; TF-IDF cũng đạt 0,98, cho thấy tập này dễ khi đã thấy nguồn.
  - Chỉ có 4 mẫu NORMAL trong tập này nên không đo được báo nhầm trên hội thoại hai chiều.
- Artifact `models/baseline-en-all-r2/` được giữ lại để tham khảo. `models/distilroberta-en-all-r2/` **đã xóa theo yêu cầu user (2026-12-10)**; chỉ số và nhật ký train vẫn nằm trong `training/reports/` (`distilroberta-en-all-r2/`, `twoway-en-selection.json`, `twoway-en-tests.json`). Muốn tạo lại thì chạy `training/run_twoway_en.sh` (cùng seed).

### T6: Chấm test đóng băng (một lần)
- `training/evaluate.py --language en --include-tests` cho model được chọn (kiểm hash trước).
- Báo cáo:
  - P/R/F1 trên `test_real_calls_en`
  - **riêng youtube_scam (hiện là 8/20)** và robocall (hiện là 87/108)
  - báo nhầm trên CallHome và AIxBlock
  - 2 tập test synthetic
- `tools/risk_evaluate.py --language en`: Risk Engine dùng **tham số cũ** (2026.12.1-en), không chỉnh lại. So với recall 81,3% và báo nhầm 7/377 hiện tại.
- Nói rõ: 20 cuộc là quá ít. Thay đổi 2–3 cuộc có thể chỉ do ngẫu nhiên.

**Kết quả T6 (2026-12-09):** model được chọn là model cũ, vốn đã có điểm test từ E8/E9. Theo lựa chọn A của user, chấm thêm `distilroberta-en-all-r2` **một lần** trên 3 tập test đóng băng bằng `training/twoway_en_tests.py` (hash khớp MANIFEST trước khi chấm), **chỉ để tham khảo**, không đổi quyết định T5. Báo cáo: `training/reports/twoway-en-tests.json`.

| test_real_calls_en (505 cuộc thật) | Model hiện tại | r2 |
|---|---|---|
| NLP: P / R / F1 | 0,979 / 0,742 / 0,844 | 0,830 / 0,727 / 0,775 |
| NLP: youtube_scam (hai chiều) | 8/20 | **15/20** |
| NLP: robocall (một chiều) | 87/108 | 78/108 |
| NLP: báo nhầm CallHome (176 cuộc gọi gia đình thật) | 2 | **19** |
| NLP: báo nhầm AIxBlock (200 cuộc tổng đài thật) | 0 | 0 |
| Risk Engine (tham số cũ 2026.12.1-en): phát hiện / báo nhầm | 104/128 (81,3%) / 7/377 | 100/128 (78,1%) / **32/377** |
| Risk Engine: youtube_scam | 12/20 | 17/20 |

| Tập test synthetic (NLP) | Model hiện tại | r2 |
|---|---|---|
| test_en_context (50): F1 / FP / FN | 0,954 / 2 / 1 | 0,985 / 1 / 0 |
| test_en_native_synth (1.071): F1 / FP / FN | 0,982 / 9 / 1 | 0,994 / 3 / 0 |

- Kết luận: trên cuộc gọi thật, r2 bắt thêm 7 cuộc lừa đảo hai chiều, nhưng sót thêm 9 robocall và **báo nhầm gấp khoảng 10 lần trên cuộc gọi đời thường thật** (CallHome: hội thoại tự nhiên, nhiều từ đệm, giống văn phong YouTube). Risk Engine báo nhầm tăng từ 7 lên 32 trên 377 cuộc bình thường. → Quyết định giữ model cũ ở T5 là đúng; tập validation của T5 (chỉ 4 mẫu NORMAL) không phát hiện được vấn đề này.
- Giả thuyết (CHƯA kiểm chứng): dữ liệu PHISHING thật mới đều là hội thoại tự nhiên, còn NORMAL tự nhiên trong train ít (CallHome không có trong train), nên r2 học một phần "hội thoại tự nhiên, rời rạc → lừa đảo".
- 20 cuộc youtube_scam là quá ít: chênh 7 cuộc có ý nghĩa, nhưng không đủ để tính chính xác mức cải thiện.
- Tập test đã chấm cho r2: **không được dùng kết quả này để chỉnh r2 rồi chấm lại**. Vòng sau (nếu có) phải có tập test mới hoặc ghi rõ hạn chế.

### T7: Tích hợp (chỉ khi r2 được chọn ở T5)
- Đổi `AI_NLP_MODEL_NAME_EN` mặc định sang artifact mới trong `docker-compose.yml`. Artifact cũ giữ nguyên để có thể quay lại.
- Chạy pytest AI (hiện tại: 780 passed, 1 xfailed). Case A–F tiếng Anh có thể đổi điểm: báo cáo, không sửa ngưỡng theo test.
- Chạy E2E nhanh: upload robocall EN + upload một cuộc tiếng Việt, xác nhận luồng tiếng Việt không đổi.
- Viết `docs/T_EN_TWOWAY_REPORT.md`; cập nhật dòng trạng thái trong file này và RTM ở `E12_EN_FINAL_REPORT.md`.

## 4. Rủi ro

| Rủi ro | Cách xử lý |
|---|---|
| Dữ liệu ít, cải thiện không rõ | Quy tắc chọn ghi trước; không đạt thì giữ model cũ |
| Nhiễu nhãn khi cắt cuộc dài | Đoạn khoảng 400 từ; báo cáo recall theo độ dài; có thể thử bỏ các đoạn đầu chỉ có lời chào |
| Mẹo về kiểu chữ | Bản NORMAL viết thường + kiểm mẹo ở T5 |
| Rò rỉ với test | Kiểm trùng bằng script ở T3; hash test kiểm ở T4 và T6 |
| Chép lời CPU chậm | Chạy nền, có thể chạy lại tiếp từ chỗ dừng |
| License UNKNOWN (sumitkant, UCI) | Chỉ dùng local, ghi trong provenance và báo cáo cuối, không phát tán dữ liệu hay model |

## 5. Thứ tự và điểm dừng

```text
T1 tải + provenance → T2 chép lời → T3 làm sạch + kiểm trùng → T4 split + dựng lại dữ liệu   [DỪNG: duyệt dữ liệu]
→ T5 train + chọn model trên validation                                                    [DỪNG: duyệt quyết định]
→ T6 chấm test một lần → T7 tích hợp + báo cáo
```
