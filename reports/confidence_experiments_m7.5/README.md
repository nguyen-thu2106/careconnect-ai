# M7.5 — Confidence Experiments

Ngày 12/12/2026, active run `run2`, protocol `m75-v2`.
**Triển khai đã có, kết quả thực nghiệm còn thiếu do quota Gemini.**

Đã đăng ký 300 QA: 150 development, 75 validation, 75 test. Hiện có 52 canonical
drafts, 16 case không có answer draft, 3 collection errors và 229 case chờ thu thập.
Có 6 nhãn cũ khớp chính xác published draft; cả 6 là correct. Không đủ hai lớp
để kết luận AUROC hoặc chất lượng phân tách đúng/sai.

| Phương pháp | Draft có điểm | Trong đó có correctness label |
|---|---:|---:|
| Dense cosine | 30 | 2 |
| BGE reranker | 30 | 2 |
| Gemini self-confidence | 1 | 1 |
| Weighted confidence | 48 | 6 |

**Giao có đủ bốn điểm và nhãn: 0.** Chưa có primary comparison, threshold
selection hay kết quả test. Không xếp hạng phương pháp từ các cohort khác nhau.
Logistic Regression chưa fit vì development chưa hoàn tất.

Cosine và reranker có N/A cho SQL-only. Weighted score có thể unknown nếu không
có bound assessment. Không chuyển missing score thành 0. Một self-score thành
công chỉ chứng minh đường gọi API/parse hoạt động với case đó.

## Kết quả chạy tiếp

Request kiểm tra nhỏ thành công, nhưng collection dừng ở QA122: request planner
thành công, request tiếp theo 429. Sau một request chẩn đoán nhỏ thành công,
self-confidence QA001 thành công và QA003 trả 429.

Quota evidence: [run2/quota_detail_self_development_1.json](run2/quota_detail_self_development_1.json).
Provider báo `GenerateRequestsPerDayPerProjectPerModel-FreeTier`, limit 500,
RetryInfo khoảng 15:00 ngày 12/12/2026 (giờ Việt Nam). Không coi preflight PASS là
quota đã khôi phục cho batch. Đã dừng worker; không tự đổi model, key hoặc billing.

M7.5 mới có 4 measurement HTTP requests: 2 thành công, 2 lỗi 429;
4.495 total tokens ghi nhận trên request thành công. Số này không bao gồm
diagnostic/preflight hay chi phí M7.4 đã tái dùng. Metadata usage nằm trong
`http`; diagnostic nằm ở `provider_diagnostics` và `provider_live_recheck.json`.

## Kiểm chứng và giới hạn

- 22 tests metrics/protocol và 4 tests recovery; chạy offline.
- Audit 2.674 file có trước giữ nguyên, 124 locked sources/config/dataset;
  xác minh 52 canonical draft bindings và group/split không giao nhau.
- Không thay policy live, database, frontend/backend hoặc `.env`.
- Cùng draft đã định dạng trước publication gate; không đánh giá safe fallback
  thay cho draft nội bộ bị chặn.
- Judge cùng họ Gemini, dữ liệu giả lập và test có phần đã thấy ở M7.3. Không
  nhận là human gold hoặc fresh blind holdout.
- Reranker score/cosine/weighted là heuristic; Brier/ECE nếu có chỉ mô tả trên
  unit mapping, không chứng minh xác suất đã được calibration.

Xem [summary.json](run2/summary.json), [integrity.json](run2/integrity.json),
[hướng dẫn chạy tiếp](../../docs/m7.5-setup.md) và
[checklist](../../docs/m7.5-checklist.md).
