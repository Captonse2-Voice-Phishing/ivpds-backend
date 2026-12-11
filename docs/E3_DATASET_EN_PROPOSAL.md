# E3 — Đề xuất dataset tiếng Anh (Phase 9A) — 2026-12-08

Trạng thái: **CHỜ USER PHÊ DUYỆT**. Chưa tải dataset nào cho E3.
Cách kiểm tra: đọc dataset card và metadata qua Hugging Face API / datasets-server (size, statistics, search), GitHub API
(license, cây file), web search cho nguồn ngoài HF. Ghi rõ mục nào chưa xác minh.

## 1. Nguồn tiếng Anh gốc của `adamtc/scam_dialogues` — PARTIALLY VERIFIED

Dataset card của adamtc không ghi nguồn. Bằng chứng gián tiếp (đo trên file đã tải ở Phase 9B tiếng Việt):
- adamtc có **3.840** hội thoại = 3 × 1.280 = đúng tổng split `train` của 3 bộ BothBosu dưới đây.
- Phân bố loại khớp **9/9**: mỗi loại lừa đảo (support, refund, reward, ssn) và delivery, insurance, wrong = 480 = 3 × 160;
  "tiếp thị qua điện thoại" = 160 (chỉ `scam-dialogue` có telemarketing); "cuộc hẹn" = 320 (chỉ `single-agent` và `multi-agent` có appointment).
- Nội dung: hội thoại đầu adamtc ("John từ bộ phận Hỗ trợ kỹ thuật Windows… máy tính bị nhiễm phần mềm độc hại") cùng kịch bản với các mẫu BothBosu.
- **Chưa so khớp từng câu** (cần tải bộ tiếng Anh). Kết luận: rất có thể adamtc = bản dịch máy split train của
  `BothBosu/scam-dialogue` + `BothBosu/single-agent-scam-conversations` + `BothBosu/multi-agent-scam-conversation`.

## 2. Bảng đánh giá (§14, rút gọn — mọi ô không ghi là đã xác minh qua API/card ngày 2026-12-08)

### Nhóm A — Lừa đảo + bình thường, tổng hợp (synthetic)
| | BothBosu/scam-dialogue | BothBosu/single-agent-scam-conversations | BothBosu/multi-agent-scam-conversation | shakeleoatmeal/phone-scam-detection-synthetic | BothBosu/Scammer-Conversation |
|---|---|---|---|---|---|
| Revision | 321b961b | 1debe274 | 709db2b6 | 27a1f6d0 | fc11160c |
| License | Apache-2.0 | Apache-2.0 | Apache-2.0 | MIT | Apache-2.0 |
| Ngôn ngữ / domain | en, cuộc gọi điện thoại | en, điện thoại | en, điện thoại (8 kiểu tính cách người nghe) | en, điện thoại | en |
| Số mẫu | 1.280 train + 320 test | 1.280 + 320 | 1.280 + 320 | 1.259 / 361 / 180 | 1.000 |
| Nhãn | binary; 4 loại scam (ssn, refund, support, reward) × 160, 4 loại normal (delivery, insurance, telemarketing, wrong) × 160 | binary; normal có appointment thay telemarketing | binary; giống single-agent | binary, cân bằng; scam: support, ssn, refund | label (giá trị chưa xem được) |
| Synthetic | có (LLM) | có (Llama-3) | có (2 agent LLM) | có (Llama 8B) | có (gretelai/tabular-v0) |
| Audio / transcript | không / có (văn bản) | không / có | không / có | không / có | không / có |
| Chất lượng nhãn | nhãn theo kịch bản sinh, không người duyệt | như trên | như trên | như trên | NOT VERIFIED (card 2 dòng) |
| Rò rỉ | split train = nguồn của adamtc (VI train và VI test 576 mẫu); **trùng nội dung giữa scam-dialogue và single-agent** (cùng câu mở đầu, chỉ đổi nhãn người nói) → phải khử trùng chéo trước khi chia | như trên | như trên | **toàn bộ 1.800 mẫu đã dịch sang tiếng Việt** trong `data/extra_tests/translated_calls*.jsonl` (test VI) | chưa kiểm |
| PII | tên/số giả | như trên | như trên | như trên | chưa kiểm |
| Thương mại / nghiên cứu | được / được | được / được | được / được | được / được | được / được |
| Hạn chế | kịch bản lặp, chủ yếu kiểu lừa đảo Mỹ, ngắn | như trên | như trên | như trên, 3 loại scam | không có mô tả dữ liệu |

### Nhóm B — Cuộc gọi lừa đảo **thật**
| | BothBosu/youtube-scam-conversations | wspr-ncsu/robocall-audio-dataset |
|---|---|---|
| Nguồn | YouTube (Scammer Jammer 13, Rinoa Poison 3, scambait tv 2, Scammer Payback 1, Lewis's Tech 1) | FTC Project Point of No Entry (thư cảnh cáo nhà mạng) |
| URL / revision | huggingface.co/datasets/BothBosu/youtube-scam-conversations @ d0b94f1e | github.com/wspr-ncsu/robocall-audio-dataset (cập nhật 2024-07-25) |
| License | Apache-2.0 (card); **bản quyền video gốc thuộc các kênh YouTube — NOT VERIFIED** | **CC BY-ND 4.0** (LICENSE.md) — không được phân phối bản sửa đổi |
| Số mẫu | 20 cuộc, toàn scam (ssn 4, support 5, refund 4, reward 7) | 1.432 bản ghi (1.378 tiếng Anh, 54 tiếng Trung) |
| Audio / transcript | không / có (người chép, có Suspect/Innocent) | có (16 kHz) / có (Whisper medium, **không phải người chép**) |
| Nhãn | đều scam | "phần lớn là cuộc gọi nghi bất hợp pháp" — gồm cả telemarketing trái phép, **không phải tất cả là lừa đảo**; không có nhãn từng cuộc |
| Dạng | hội thoại 2 người, scam-baiting (người nghe cố tình kéo dài) | **độc thoại** (tin nhắn ghi sẵn của robocall), một chiều |
| Rò rỉ | đã dịch sang tiếng Việt trong `translated_calls.jsonl` (test VI) | không |
| PII | thấp (scammer giọng/tên giả) | có thể có số gọi lại/tên công ty thật trong lời nhắn |
| Phù hợp | cao (cuộc gọi thật), nhưng rất ít | trung bình — dùng làm **test** "lừa đảo một chiều" sau khi tự gán nhãn lại từng cuộc |

### Nhóm C — Hội thoại điện thoại **bình thường** (thay vai VLSP)
| | Harper Valley (Gridspace-Stanford) | AIxBlock/92k-real-world-call-center-scripts-english | NatCS / DSTC11 Track 2 (Amazon) | CallHome English (TalkBank) | Taskmaster-1 (Google) | ABCD (ASAPP) |
|---|---|---|---|---|---|---|
| URL | github.com/cricketclub/gridspace-stanford-harper-valley | huggingface.co/datasets/AIxBlock/92k-real-world-call-center-scripts-english @ 9d40ca13 | github.com/amazon-science/dstc11-track2-intent-induction | talkbank.org/ca/access/CallHome/eng.html | huggingface.co/datasets/google-research-datasets/taskmaster1 @ fc239783 | github.com/asappresearch/abcd |
| License | CC BY 4.0 | **CC BY-NC 4.0**, cấm phân phối lại | Apache-2.0 | CC BY-NC-SA (TalkBank), cần đăng nhập | CC BY 4.0 | MIT |
| Domain | **tổng đài ngân hàng** (nhập vai, nói thật) | tổng đài thật nhiều ngành: bảo hiểm, ô tô, y tế, viễn thông, dịch vụ nhà | **ngân hàng & tài chính** chăm sóc khách hàng (nhập vai) | gọi điện người thân (đời thường) | đặt chỗ, đặt hàng (nói và viết) | chăm sóc khách hàng bán lẻ (chat) |
| Số mẫu | 1.446 cuộc (đã đếm ở E2) | 91.706 transcript (card) | 3.948 hội thoại (dev 948 + banking 1.000 + finance 2.000; đếm sau khi tải) | ~180 cuộc (đếm từ zip ở E2) | ~13.200 (theo paper, NOT VERIFIED) | ~10.000 (theo paper, NOT VERIFIED) |
| Thật? | người thật nói theo kịch bản | **cuộc gọi thật**, chép bằng ASR AssemblyAI | người viết/nói theo vai | **cuộc gọi thật** | người thật, có kịch bản | chat thật theo vai |
| PII | thấp | đã che PII (card) | thấp | đã ẩn tên theo chuẩn LDC | thấp | thấp |
| Rò rỉ với VI | không | không | không | không | không | không |
| Phù hợp | **rất cao**: âm cứng (ngân hàng hỏi thông tin tài khoản hợp lệ) | **rất cao**: cuộc gọi tổng đài thật, có cả gọi ra (outbound) | **cao**: ngân hàng/tài chính | cao cho test | trung bình | thấp–trung bình (chat, không phải gọi điện) |

### Đã xem và **loại**
| Dataset | Lý do |
|---|---|
| jencyyy/fraudcall (MIT, 113k) | tiếng Bengal, không phải tiếng Anh |
| Malikawan512/scam-calls-8class | tiếng Urdu viết Latin; không có card/license |
| menaattia/phone-scam-dataset (4.000) | tiếng Anh, nhưng **không có license, không có card** → UNKNOWN |
| yichenw3/real-life-scam-reachout | 16 tin nhắn, nhiều ngôn ngữ, không phải cuộc gọi |
| Shouninger/ScamBench | gated, CC BY-NC 4.0, chưa xem được nội dung — có thể xét sau nếu user muốn xin quyền |
| AmSpotNot1221/scam-call, DevangDalvi/fraud-call-dataset | gated, không có license |
| fadhilr/scam_call_gemma3, 436-4/*, Lyr1k/*, thananos/* | bản sao / bản định dạng lại của BothBosu |
| BaekRok/vishing_data_3, KorCCVi | tiếng Hàn |
| sumitkant/scam-nonscam-youtube-calls | audio tar.gz, không có license/card |
| SparkyPilot/scam-detection-data, FredZhang7/all-scam-spam | email/SMS, sai domain |
| Wood & Kepkowski scam-baiting (341 transcript) | không tìm thấy bản phát hành công khai |
| Switchboard, Fisher | LDC trả phí |

## 3. Đề xuất sử dụng

**TRAIN (+ validation, chia theo hội thoại, khử trùng chéo trước):**
1. 3 bộ BothBosu (scam-dialogue, single-agent, multi-agent) — dùng cả train và test split của họ, rồi tự chia lại sau khi khử trùng.
2. shakeleoatmeal/phone-scam-detection-synthetic.
3. Lớp NORMAL thật/nhập vai: Harper Valley (theo cuộc), NatCS/DSTC11, AIxBlock CallCenterEN (một phần, chọn theo file/ngành).

**CHỈ TEST (không bao giờ vào train):**
4. BothBosu/youtube-scam-conversations (20 cuộc thật).
5. Robocall Audio Dataset — sau khi Claude gán nhãn lại từng cuộc (scam / telemarketing / khác), gán nhãn ghi `annotator: claude`.
6. CallHome English (TalkBank) — NORMAL thật.
7. Một phần AIxBlock và Harper Valley giữ riêng theo file/cuộc.

**Không đề xuất:** Taskmaster-1, ABCD (xa domain gọi điện); BothBosu/Scammer-Conversation (không có mô tả, nhãn chưa rõ) — có thể thêm nếu user muốn.

**Rủi ro chính**
- Lớp SCAM để train **toàn bộ là synthetic** (≈6.600 mẫu, LLM sinh, kịch bản lặp, kiểu lừa đảo Mỹ). Số đo trên test synthetic sẽ đẹp hơn thực tế; kết luận cuối phải dựa trên test thật (mục 4–6), vốn rất ít scam (20 hội thoại + robocall độc thoại).
- Model có thể học "synthetic = scam, thật = normal" vì NORMAL có nhiều dữ liệu thật hơn. Cần đưa cả NORMAL synthetic (BothBosu label 0) vào train và kiểm tra lỗi theo nguồn.
- Nội dung trùng với dữ liệu tiếng Việt (adamtc, translated_calls): không rò rỉ cho model tiếng Anh riêng, nhưng **không được** dùng số đo trên các tập này để so sánh chéo hai ngôn ngữ.
- AIxBlock và CallHome là phi thương mại; dự án là phi thương mại (user xác nhận 2026-12-08). Robocall là CC BY-ND: chỉ dùng nội bộ, không phát hành lại bản đã sửa.
