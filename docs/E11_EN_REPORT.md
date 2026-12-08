# E11 — Mobile + Admin: ngôn ngữ cuộc gọi (2026-12-08)

Trạng thái: **XONG** (user duyệt 2026-12-08).

## Mobile (ivpds-user-app)
| File | Nội dung |
|---|---|
| `src/api/types.ts` | `CallLanguage` (vi/en/auto), `AnalysedLanguage`, `LanguageSource`; `Call.language`, `HistoryItem.language`, `Analysis.languageSource/languageConfirmationRequired`, `AnalysisSummary.language/languageConfirmationRequired`, `HistoryQuery.language` |
| `src/constants/languages.ts` (mới) | Nhãn, mặc định vi, `displayLanguage()` |
| `src/settings/callLanguageStore.ts` (mới) | Zustand: ngôn ngữ chọn gần nhất (chỉ trong bộ nhớ, mở lại app thì về vi) |
| `src/api/calls.ts` | `uploadCall` gửi form field `language` |
| `src/features/analyze/AnalyzeScreen.tsx` | Thẻ "Ngôn ngữ cuộc gọi": Tiếng Việt / English / Tự nhận |
| `src/features/result/sections.tsx` | Dòng "Ngôn ngữ" ("Tiếng Anh (tự nhận)"...); cảnh báo khi AI không chắc ngôn ngữ |
| `src/features/history/CallRow.tsx` | Ghi "Tiếng Anh" cho cuộc gọi tiếng Anh (tiếng Việt là mặc định nên không ghi) |

**Live:** ứng dụng mobile **chưa có màn hình cuộc gọi trực tiếp** (không có code gọi `/api/v1/live-calls`), nên phần "chọn ngôn ngữ khi bắt đầu live" là **NOT IMPLEMENTED** ở mobile. Backend đã nhận `language` cho live từ E10.

## Admin (ivpds-admin-web)
| File | Nội dung |
|---|---|
| `src/api/types.ts` | `AdminCall.language`, `AnalysisSummary.language/languageConfirmationRequired`, `CallListParams.language` |
| `src/lib/labels.ts` | `CALL_LANGUAGES`, `CALL_LANGUAGE_LABELS`, `callLanguageLabel()` |
| `src/components/StatusTags.tsx` | `LanguageTag` (tiếng Anh màu xanh; AI không chắc thì Tag cam kèm Tooltip) |
| `src/components/CallsTable.tsx` | Cột "Ngôn ngữ" |
| `src/features/calls/CallsPage.tsx` | Bộ lọc ngôn ngữ (lưu trên URL `?language=`) |
| `src/components/CallDetailView.tsx` | Dòng "Ngôn ngữ"; model STT/NLP/Rule/Risk đã có sẵn trong "Chi tiết kỹ thuật" |

## Test
| Lệnh | Kết quả |
|---|---|
| mobile `npx tsc --noEmit` | 0 lỗi |
| mobile `npx jest --forceExit` | **15 suites, 279 tests pass**. Lần chạy đầu (song song với lint) có 6 test đầu file bị timeout; chạy riêng thì pass hết |
| mobile `npx expo lint` | không báo lỗi |
| admin `npm run typecheck` | 0 lỗi |
| admin `npx vitest run` | **4 files, 20 tests pass** (mới: `labels.test.ts` 3 test) |
| admin `npm run lint` | không báo lỗi |
| admin `npm run build` | build OK (cảnh báo chunk > 500 kB có từ trước) |

Test mới ở mobile: mặc định vi; chọn English gửi `language=en` và lần sau vẫn là English; Tự nhận gửi `auto` và có giải thích; kết quả hiện "Tiếng Việt", "Tiếng Anh (tự nhận)", cảnh báo khi AI không chắc; lịch sử ghi "Tiếng Anh". Các test này dùng API giả lập (jest.mock), như các test có sẵn.

## Kiểm tra với backend thật
- API mà mobile dùng, với người dùng thử của E10: `GET /api/v1/history` trả 3 cuộc gọi; `?language=en` trả 2 (en, auto→en); `?language=vi` trả 1; `?language=auto` trả 0 (cuộc gọi auto đã có kết quả tiếng Anh). Khớp với kiểu dữ liệu mới.
- `/api/v1/admin/calls?language=en` với tài khoản người dùng thường: 403 (đúng phân quyền).
- **Admin, tài khoản admin do user cung cấp** (2026-12-08), gọi qua proxy của Vite dev server (`npx vite`, đúng đường mà trang admin dùng):
  - không lọc: 11 cuộc gọi; `?language=en`: 2 (en->en, auto->en); `?language=vi`: 9 (toàn vi); `?language=auto`: 0; `?language=fr`: 400 INVALID_LANGUAGE.
  - Chi tiết cuộc gọi auto: `language: auto`, `analysis.language: en`, STT `faster-distil-whisper-large-v3`, NLP `2026.12.08-distilroberta-en-all`, rules `2026.12.3-en`, risk `2026.12.1-en` -> trang chi tiết hiện "Tiếng Anh (tự nhận)" và đủ model.
  - Trang `/calls?language=en` trả 200 từ dev server.

## Mobile trên emulator với backend thật (2026-12-08)
Emulator Android (`sdk_gphone64_x86_64`), Expo Go, metro do user chạy, backend + AI service thật, tài khoản của user. Thao tác bằng `adb shell input`; 2 file được chép vào Download bằng `adb push`.
| Bước | Kết quả | Ảnh |
|---|---|---|
| Màn hình Phân tích | Thẻ "Ngôn ngữ cuộc gọi", mặc định Tiếng Việt | `e11_analyze_language.png` |
| Chọn English + `en_robocall.wav` (robocall thật, tập tune) | Gửi được; khi đang phân tích, "Ngôn ngữ: Tiếng Anh" | `e11_en_selected.png` |
| Kết quả EN | **96 Nguy cơ cao**: Dọa khóa tài khoản, Chuyển máy, Thúc giục; transcript tiếng Anh | `e11_result_en.png` |
| Quay lại Phân tích | Vẫn chọn English (Zustand nhớ) | `e11_language_remembered.png` |
| Chọn Tiếng Việt + `vi_bank_otp.wav` | **100 Nguy cơ cao**: Dọa khóa tài khoản, Tự xưng ngân hàng, Đòi mã OTP, Thúc giục | `e11_result_vi.png` |
| Lịch sử | Dòng EN ghi "· Tiếng Anh", dòng VI không ghi | `e11_history.png` |

DB: `2026-12-08 14:41:02.720194+00|en|en|USER|96|HIGH|2026.12.1-en | 2026-12-08 14:42:14.294199+00|vi|vi|USER|100|HIGH|2026.10.2`

Ảnh ở thư mục scratchpad của phiên: `C:\Users\skybl\AppData\Local\Temp\claude\s\382114778444\scratchpad\`.
Nhận xét: câu giải thích "Chuyển máy" ("cho một 'cán bộ' khác") viết theo kịch bản lừa đảo VN, hơi lạ với cuộc gọi tiếng Anh (thuộc phạm vi D4 bản địa hóa).

## Chưa xác minh
- **NOT VERIFIED**: giao diện admin được vẽ ra trong trình duyệt (chưa chụp màn hình; phiên làm việc này không điều khiển được trình duyệt). Dữ liệu và bộ lọc mà giao diện dùng đã kiểm tra với backend thật ở trên.
- **NOT IMPLEMENTED**: chọn ngôn ngữ cho cuộc gọi live trên mobile (mobile chưa có tính năng live).
- Lựa chọn ngôn ngữ chỉ nhớ trong lúc app chạy, không lưu xuống máy.
