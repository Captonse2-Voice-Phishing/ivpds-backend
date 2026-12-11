# Plan R3: thêm hội thoại BÌNH THƯỜNG tự nhiên, train lại NLP tiếng Anh

> Trạng thái: **R0–R6 XONG (2026-12-10).** R4: r3 trượt điều kiện 4 (robocall −3,72 điểm %). R5: chấm test một lần, user chưa chốt A/B trước đó. Sau R5 user chọn **B (r3)**: ngoại lệ so với quy tắc, nên số test không độc lập hoàn toàn. R6: đã tích hợp, pytest 781 passed, E2E 97 HIGH. Báo cáo: `docs/R3_EN_REPORT.md`.
> Nối tiếp `PLAN_EN_TWOWAY_DATA.md` (T1–T6 xong; r2 không được chọn).
> Phạm vi: chỉ NLP Model tiếng Anh. Không đổi tiếng Việt, luật hay tham số Risk Engine.

## 0. Vì sao làm

Ở T5/T6, model r2 (train thêm 411 cuộc lừa đảo hai chiều thật) cho kết quả:
- bắt được nhiều hơn cuộc lừa đảo hai chiều: youtube_scam 8/20 → 15/20;
- nhưng **báo nhầm cuộc gọi gia đình thật** tăng mạnh: CallHome 2 → 19/176. Toàn hệ thống báo nhầm 7 → 32/377;
- robocall một chiều tụt: 87 → 78/108.

Giả thuyết (chưa kiểm chứng): trong train, hội thoại tự nhiên (ấp úng, từ đệm, nói chen) **chỉ có ở lớp PHISHING**. NORMAL trong train là tổng đài (AIxBlock) và nhập vai (Harper Valley, NatCS), nói năng gọn gàng. Vì vậy model học nhầm "tự nhiên = lừa đảo".

R3 thêm **hội thoại điện thoại BÌNH THƯỜNG tự nhiên** vào train để kiểm giả thuyết này. Kết quả có thể không cải thiện; nếu vậy sẽ báo đúng như thế.

## 1. Nguồn đề xuất (CHỜ USER DUYỆT)

```text
==============================
DATASET APPROVAL REQUIRED
==============================
```

### Dataset 1 (đề xuất): Switchboard Dialog Act Corpus (SwDA)

| Mục | Nội dung |
|---|---|
| Nguồn | Christopher Potts (Stanford), dựa trên Switchboard-1 Release 2 (LDC97S62) |
| URL | https://github.com/cgpotts/swda (file `swda.zip`, 14,4 MB); bản HF `cgpotts/swda` @ `f1b0395d` chỉ là script tải lại file này |
| License | Dữ liệu: **CC BY-NC-SA 3.0** (theo dataset card và script HF). Code trong repo: GPL-2.0. Dự án local, không thương mại → dùng được |
| Ngôn ngữ | Tiếng Anh Mỹ |
| Nội dung | **1.155 cuộc gọi điện thoại thật** giữa hai người lạ, nói tự nhiên về một chủ đề được giao (thẻ tín dụng, thuế, mua xe, chăm sóc người già...). Theo README nguồn, CHƯA đếm lại trên máy |
| Transcript | Có, do người gõ, giữ cả từ đệm (`{F uh}`), nói lặp, ngắt câu. Không có audio (không cần) |
| Nhãn | Không có nhãn lừa đảo. Toàn bộ là cuộc gọi thật giữa người tình nguyện, ánh xạ **NORMAL** |
| Mức phù hợp | **Cao**: đúng thứ đang thiếu. Đây là cuộc gọi điện thoại thật, tự nhiên, hai chiều, và nhiều cuộc nói về tiền, thẻ, ngân hàng mà vẫn bình thường (mẫu NORMAL "khó") |
| Rủi ro | (a) Văn phong Switchboard (thập niên 1990, người lạ nói theo chủ đề) khác cuộc gọi đời thường hiện nay. (b) Cùng người nói có thể xuất hiện ở nhiều cuộc → chia theo cuộc gọi, ghi hạn chế. (c) Transcript người gõ, không phải Whisper (giống cách CallHome đang được dùng trong test) |
| PII | Thấp: người tham gia đồng ý ghi âm, transcript đã công bố công khai hơn 25 năm |

### Dataset 2 (đề xuất, chỉ làm TEST): CallFriend English (TalkBank CABank)

| Mục | Nội dung |
|---|---|
| Nguồn | LDC CALLFRIEND American English (LDC96S46 Non-Southern, LDC96S47 Southern), transcript CA-CHAT trên TalkBank |
| URL | https://talkbank.org/ca/access/CallFriend/eng-n.html và `.../eng-s.html` |
| License | TalkBank (Creative Commons, phải trích dẫn DOI 10.21415/T5B61M và 10.21415/T5S880). Giống CallHome đang dùng |
| Nội dung | Cuộc gọi thật **cho người thân, bạn bè**, không có chủ đề định trước, dài tới 30 phút. Đếm trên trang: eng-n 41 file, eng-s 60 cuộc |
| Cách tải | **Cần đăng nhập TalkBank** (giống CallHome trước đây): user tải tay `https://talkbank.org/data/ca/CallFriend/eng-n?f=zip` và `.../eng-s?f=zip` vào `ai/data/raw/nlp_en/callfriend_talkbank/` |
| Vai trò đề xuất | **Chỉ dùng làm tập test mới**, không train. Đây là cuộc gọi đời thường giống CallHome, chưa model nào thấy, để đo lại đúng lỗi báo nhầm của r2 |
| Rủi ro | Cùng thời kỳ và định dạng với CallHome. Ít cuộc (khoảng 100) |

### Không đề xuất

| Nguồn | Lý do |
|---|---|
| CANDOR (BetterUp, HF `betterup/candor-tabular`) | Gọi video giữa người lạ, rất lớn (1.656 cuộc), nhưng **gated: phải gửi đơn xin quyền** trên HF và BetterUp. Có thể dùng sau nếu cần thêm |
| Fisher, Switchboard bản đầy đủ (LDC) | License LDC trả phí |
| CallHome | Đang là tập test |

**Dataset đề xuất:** SwDA (train + validation) và CallFriend (test mới).

**TRẠNG THÁI: ĐÃ DUYỆT CẢ HAI (2026-12-10).** (Lúc đề xuất ghi CallFriend "khoảng 100 cuộc" theo trang web; thực tế TalkBank chỉ có transcript cho 41 cuộc.) User có thể duyệt cả hai, chỉ SwDA (khi đó test chỉ dùng lại tập cũ, có ghi hạn chế), hoặc từ chối.

## 2. Nguyên tắc

1. Test đóng băng cũ giữ nguyên hash (`MANIFEST_en_test.json`). Ở T6 đã chấm r2 trên tập này, nhưng **chỉ xem số tổng, không xem nội dung lỗi**. R3 vẫn báo cáo trên tập này và ghi rõ hạn chế đó.
2. CallFriend (nếu được duyệt) đóng băng ngay sau khi tạo, trước khi train, có hash riêng (`MANIFEST_en_test_r3.json`).
3. Cấu hình train giữ đúng E8 / r2. Chỉ thay đổi dữ liệu, để biết khác biệt đến từ đâu.
4. **Quy tắc chọn model ghi TRƯỚC khi train** (mục R4). Test chỉ chấm một lần sau khi ghi quyết định.
5. Ghi nguồn gốc vào `ai/data/raw/PROVENANCE_en.json`.

## 3. Các bước

### R1: Tải + ghi nguồn gốc
- SwDA: tải `swda.zip` từ GitHub theo commit cố định, ghi SHA-256.
- CallFriend: user tải tay (đăng nhập TalkBank), tôi kiểm tra file và ghi SHA-256.
- Thêm các mục vào `PROVENANCE_en.json`.

### R2: Làm sạch
- SwDA: bỏ ký hiệu chú thích (`{F uh}` → `uh`, bỏ `[ + ]`, `/`, `<laughter>`, `#`...), **giữ từ đệm và nói lặp** vì đây chính là văn phong cần dạy. Ghép theo lượt `A:`/`B:`, một cuộc = một dòng.
- CallFriend: đọc CHAT bằng `parse_cha` (như CallHome).
- Kiểm trùng gần (MinHash 5-gram ≥0,8 và 8-gram ≥20%) với mọi tập test/validation hiện có.

### R3: Chia tập
- SwDA chia theo cuộc gọi (seed cố định): khoảng 80% train, 20% validation (`validation_en_natural_normal`). Ghi hạn chế: cùng người nói có thể có ở cả hai phía.
- `train_en_r3` = `train_en_r2` + phần train SwDA (giữ nguyên các dòng cũ, chỉ nối thêm).
- CallFriend → `test_en_callfriend` (chỉ test), đóng băng ngay.

**DỪNG**: báo cáo số liệu dữ liệu, chờ `Continue R4`.

**Kết quả R1–R3 (2026-12-10):**
- R1 (`tools/nlp_en_r3_fetch.py`, host): SwDA `swda.zip` @ GitHub `3baa1fe4`, SHA-256 `0a08b8dd…9ccad2`, 1.155 cuộc + `swda-metadata.csv`. CallFriend do user tải (đăng nhập TalkBank), chuyển vào `data/raw/nlp_en/callfriend_talkbank/`: `eng-n.zip` `a6e95c8b…793783` (31 transcript), `eng-s.zip` `35e6f535…700d78` (10 transcript). Thêm 2 mục vào `PROVENANCE_en.json`; các mục cũ không đổi (đã so với bản sao lưu).
- R2–R3 (`tools/dataset_prepare_en_r3.py`, trong `ivpds/ai:dev`; `--verify` đạt):

| Tập | Số mẫu | Nhãn | Ghi chú |
|---|---|---|---|
| `train_en_r3` | 19.869 (= train_en_r2 18.945 + SwDA 924) | 12.778 NORMAL / 7.091 PHISHING | synthetic 61,3% (PHISHING thật vẫn 387, như r2) |
| SwDA vào train | 924 cuộc, 52 chủ đề | NORMAL | cả cuộc, có `A:`/`B:`; trung vị 1.097 từ |
| `validation_en_natural_normal` | 231 cuộc, 14 chủ đề **không có trong train** | NORMAL | 250 từ đầu mỗi cuộc (giống cách CallHome được cắt trong test) |
| `test_en_callfriend` (đóng băng, `MANIFEST_en_test_r3.json`) | 459 đoạn từ 40 cuộc | NORMAL | các đoạn 250 từ liên tiếp; cụm = cuộc gọi |

- Chủ đề validation: AUTO REPAIRS, BOATING AND SAILING, COMPUTERS, **CREDIT CARD USE**, CRIME, ETHICS IN GOVERNMENT, **FEDERAL BUDGET**, HOBBIES AND CRAFTS, MUSIC, RESTAURANTS, SPACE FLIGHT, TV PROGRAMS, UNIVERSAL HEALTH INS, WEATHER CLIMATE.
- Kiểm rò rỉ (MinHash 5-gram ≥0,8 và chứa ≥20% 8-gram) với 6 tập đánh giá cũ và train_en/validation_en: **0 trùng**. Trùng nội bộ: 0. Hash của các tập test cũ, `train_en_r2` và `validation_en_twoway_real` được kiểm trước khi ghi: khớp.
- Bị loại: 6 đoạn CallFriend < 40 từ (đuôi cuộc gọi, kể cả 1 cuộc chỉ có 15 từ → còn 40 cuộc).
- Làm sạch:
  - SwDA: bỏ ký hiệu chú thích, giữ từ đệm (uh, um, uh-huh), lặp từ, câu bỏ dở; bỏ từ bị cắt dở (`s-`).
  - CallFriend: ký hiệu CA (Jefferson) dày hơn CallHome nhiều (nói chồng ⌈⌉, kéo dài âm `scree::n`, ngắt nghỉ `(0.4)`, hơi thở `hhh`). Nếu để nguyên, bộ làm sạch của CallHome sẽ bỏ cả câu có nói chồng và làm vỡ từ, nên phải thêm `ca_normalize`. **Tập test được tạo lại một lần với bộ làm sạch này TRƯỚC khi có model nào chấm** (MANIFEST ghi hash cuối). Còn chút nhiễu nhỏ (`m hm`, `l c d`, vài chữ cái lẻ).
- Hạn chế:
  - Người nói SwDA trùng giữa train và validation: 207/233 người của validation cũng có trong train (Switchboard: mỗi người gọi nhiều cuộc). Chia theo chủ đề nên nội dung khác nhau, nhưng giọng/văn phong người nói thì không.
  - CallFriend chỉ có 40 cuộc; 459 đoạn không độc lập (cùng cuộc).
  - Transcript người gõ, không phải Whisper (giống CallHome trong test cũ).

### R4: Train + chọn model (không chấm test)
- Train `distilroberta-en-all-r3` (cấu hình E8) và baseline TF-IDF. Thời gian khoảng 30 phút trên GPU.
- **Quy tắc chọn (ghi trước khi train):** chọn r3 thay `distilroberta-en-all` chỉ khi **đủ cả bốn** điều kiện:
  1. recall PHISHING trên `validation_en_twoway_real` tăng so với model hiện tại;
  2. macro F1 trên tập chọn model E8 giảm không quá 0,01;
  3. **báo nhầm trên `validation_en_natural_normal`** (SwDA validation) không cao hơn model hiện tại quá 1 điểm phần trăm;
  4. **recall trên robocall thật của tập chọn model** giảm không quá 3 điểm phần trăm.
- (Điều kiện "viết thường" của T5 bỏ vì model đã tự chuẩn hóa văn bản, nên điều kiện đó không đo được gì.)
- Ghi `training/reports/r3-en-selection.json` trước khi chấm test.

**DỪNG**: báo cáo, chờ `Continue R5`.

**Kết quả R4 (2026-12-10):** `training/run_r3_en.sh` trong `ivpds/train:dev`, `--gpus all`. Script so sánh: `training/r3_en_check.py` → `training/reports/r3-en-selection.json`. Không chấm tập test nào.
- `distilroberta-en-all-r3`: 19.869 mẫu, train **1.837 giây (30,6 phút)**, checkpoint tốt nhất epoch 3 (`mean`).

| Model | Selection E8 macro F1 / FP / FN | robocall thật (selection) | validation_en macro F1 / FP | twoway_real recall | SwDA natural normal: báo nhầm |
|---|---|---|---|---|---|
| distilroberta-en-all (hiện tại) | **0,9473** / 21 / 41 | **0,856** | 0,972 / 41 | 0,506 | 5/231 (2,2%) |
| **distilroberta-en-all-r3** | 0,9430 / **6** / 59 | 0,819 | **0,979 / 27** | **0,954** | **0/231** |
| baseline-en-all (TF-IDF) | 0,9142 / 6 / 89 | 0,716 | 0,969 / 29 | 0,115 | 3/231 |
| baseline-en-all-r3 (TF-IDF) | 0,9534 / 10 / 44 | 0,884 | 0,967 / 38 | 0,966 | 3/231 |

- Điều kiện: (1) ĐẠT 0,506 → 0,954; (2) ĐẠT, giảm 0,0043; (3) ĐẠT, báo nhầm 2,16% → 0%; (4) **TRƯỢT**, robocall 0,856 → 0,819 (giảm 3,72 điểm %, ngưỡng 3).
- **Quyết định theo quy tắc: giữ `distilroberta-en-all`.**
- Nhận xét:
  - So với r2, thêm SwDA đã sửa được lỗi báo nhầm hội thoại tự nhiên trên validation (r3: 0/231). Báo nhầm trên selection giảm 21 → 6. Selection macro F1 gần như không đổi.
  - robocall vẫn tụt, nhưng ít hơn r2 (r2 0,749 → r3 0,819). Đây là mức trượt sát ngưỡng: khoảng 8 cuộc robocall trên 218.
  - Baseline TF-IDF r3 có robocall 0,884, cao hơn cả hai transformer, nhưng không phải ứng viên (quy tắc so model DistilRoBERTa).

### R5: Chấm test một lần
- Test đóng băng cũ (ghi hạn chế đã nêu ở mục 2.1) + `test_en_callfriend` mới, cho cả model hiện tại và r3.
- Risk Engine với tham số cũ (2026.12.1-en).

**Kết quả R5 (2026-12-10):** `training/r3_en_tests.py` → `training/reports/r3-en-tests.json`. Hash của 3 tập test cũ (MANIFEST_en_test.json) và `test_en_callfriend` (MANIFEST_en_test_r3.json) được kiểm trước khi chấm. Dấu hiệu Rule Engine tính lại bằng `EnglishRuleEngine` (2026.12.3-en); Risk Engine dùng tham số cũ 2026.12.1-en. Model hiện tại chấm lại ra đúng số E9 (Risk 104/128, báo nhầm 7/377), nên cách chấm nhất quán.

> **Hạn chế quy trình:** user chưa chốt chọn A (giữ model cũ theo quy tắc) hay B (ngoại lệ, chọn r3) trước khi chấm test. Nếu quyết định dựa trên các số dưới đây, tập test đã tham gia vào việc chọn model, nên kết quả không còn là ước lượng độc lập hoàn toàn. Báo cáo cuối phải ghi điều này.

| test_real_calls_en (505 cuộc thật) | Hiện tại | r3 |
|---|---|---|
| NLP P / R / F1 | 0,979 / 0,742 / 0,844 | 0,981 / **0,805** / **0,884** |
| NLP youtube_scam | 8/20 | **17/20** |
| NLP robocall | 87/108 | 86/108 |
| NLP báo nhầm (CallHome / AIxBlock) | 2 / 0 | 2 / 0 |
| **Risk Engine phát hiện / báo nhầm** | 104/128 (81,3%) / 7/377 | **108/128 (84,4%)** / 7/377 |
| Risk: youtube_scam / robocall | 12/20 · 92/108 | **19/20** · 89/108 |
| Risk: báo nhầm CallHome / AIxBlock | 6 / 1 | 5 / 2 |

| test_en_callfriend (459 đoạn, 40 cuộc người thân; MỚI) | Hiện tại | r3 |
|---|---|---|
| NLP báo nhầm (đoạn) | **1** | 6 |
| Cuộc có ít nhất 1 đoạn NLP báo nhầm | **1/40** | 5/40 |
| Risk Engine báo nhầm (đoạn, MEDIUM+) | **4/459 (0,9%)** | 14/459 (3,1%) |

| Test synthetic (NLP F1 / FP / FN) | Hiện tại | r3 |
|---|---|---|
| test_en_context (50) | 0,954 / 2 / 1 | 0,969 / 1 / 1 |
| test_en_native_synth (1.071) | 0,982 / 9 / 1 | **0,996 / 2 / 0** |

- Phân tích lỗi r3 trên CallFriend (6 đoạn NLP báo nhầm):
  - 3 đoạn sát ngưỡng (xác suất 0,50–0,56): chuyện bạn bè, đại học, phần mềm.
  - 3 đoạn chắc chắn: 0,84, kể chuyện gọi tới một số máy để được ghi âm; 1,00, chuyện công việc qua công ty việc làm và "sếp của sếp"; 1,00, chuyện mặc cả giá, "I got some good news and I got some bad news".
  - Không đoạn nào có dấu hiệu luật. Văn bản CallFriend còn nhiễu do cách phiên âm (`awk ward`, `peop le`), có thể góp phần gây lỗi (CHƯA kiểm chứng).
- Kết luận khách quan:
  - r3 tốt hơn rõ trên cuộc gọi lừa đảo thật: Risk 104 → 108/128, youtube 12 → 19/20, báo nhầm trên 377 cuộc bình thường không đổi.
  - robocall qua Risk Engine giảm 3 cuộc (92 → 89).
  - Trên tập mới CallFriend, r3 báo nhầm nhiều hơn: 4 → 14/459 đoạn (5/40 cuộc có ít nhất một đoạn bị NLP báo nhầm), nhưng ít hơn rất nhiều so với r2 (r2 trên CallHome: 19/176 cuộc).

**Quyết định (2026-12-10):** user chọn **B (r3)** sau khi xem kết quả R5.

### R6: Tích hợp (chỉ khi r3 được chọn)

**Kết quả R6:** xem `docs/R3_EN_REPORT.md` mục 4–5.
- Đổi model mặc định trong `docker-compose.yml`, giữ artifact cũ, chạy pytest và E2E smoke test, viết báo cáo, cập nhật RTM.

## 4. Rủi ro
- Switchboard là người lạ nói theo chủ đề, khác cuộc gọi lừa đảo thật. Model có thể học "đúng chủ đề Switchboard = bình thường" thay vì "tự nhiên ≠ lừa đảo".
- Robocall tụt ở r2 không liên quan đến dữ liệu NORMAL. R3 có thể không sửa được điểm này, và điều kiện 4 sẽ chặn nếu vẫn tụt.
- Hai tập test nhỏ (youtube_scam 20, CallFriend khoảng 100).
