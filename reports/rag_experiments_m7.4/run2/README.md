# M7.4 — RAG Experiments

Trạng thái: **blocked_provider**. Lượt đo: `reports/rag_experiments_m7.4/run2`.

Đã có 360/1.500 attempts; 353 outputs hoàn tất, 7 lỗi; 56 outputs đã được hậu kiểm.

| Phiên bản | Attempts | Completed | Errors | HTTP pipeline |
|---|---:|---:|---:|---:|
| V1 | 72 | 72 | 0 | 75 |
| V2 | 72 | 71 | 1 | 72 |
| V3 | 72 | 71 | 1 | 74 |
| V4 | 72 | 69 | 3 | 112 |
| V5 | 72 | 70 | 2 | 152 |

Provider đã dừng lượt gửi mới: `http_429` tại `QA121`. Các case chưa chạy không có điểm chất lượng.

Gemini trả quota ID `GenerateRequestsPerDayPerProjectPerModel-FreeTier`, giới hạn **500 request/ngày/model/project**. Dự kiến được thử lại lúc `2026-12-12T14:59:58.784097+07:00` theo RetryInfo tại thời điểm dừng. Chưa gửi thêm request sau daily quota block.
Chi tiết: [daily quota](daily_quota_block.json), [phản hồi quota đã lọc thông tin nhạy cảm](quota_detail_pipeline_development_1.json).

**Chưa hoàn tất M7.4; chưa kết luận kiến trúc thắng.** Không lấy số case còn thiếu hoặc provider errors làm điểm correctness/faithfulness bằng 0.

## Kết quả theo split

Điểm dựa trên outputs đã hậu kiểm; mẫu số chất lượng và vận hành tách riêng.

| Split | Variant | Completed / Scheduled | Reviewed | Recall@5 | Correctness | Faithfulness | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| development | V1 | 72/150 | 12 | 0.3913 | 0.6667 | 0.9545 | 2904.7642 |
| development | V2 | 71/150 | 11 | 0.3971 | 0.7273 | 0.9091 | 2646.6625 |
| development | V3 | 71/150 | 11 | 0.6471 | 0.7273 | 1.0000 | 2902.2520 |
| development | V4 | 69/150 | 11 | 0.6667 | 0.7273 | 1.0000 | 4766.2806 |
| development | V5 | 70/150 | 11 | 0.6567 | 0.7273 | 1.0000 | 5917.3798 |
| validation | V1 | 0/75 | 0 | — | — | — | — |
| validation | V2 | 0/75 | 0 | — | — | — | — |
| validation | V3 | 0/75 | 0 | — | — | — | — |
| validation | V4 | 0/75 | 0 | — | — | — | — |
| validation | V5 | 0/75 | 0 | — | — | — | — |
| test | V1 | 0/75 | 0 | — | — | — | — |
| test | V2 | 0/75 | 0 | — | — | — | — |
| test | V3 | 0/75 | 0 | — | — | — | — |
| test | V4 | 0/75 | 0 | — | — | — | — |
| test | V5 | 0/75 | 0 | — | — | — | — |

## Phạm vi và giới hạn

- V1 dense; V2 dense+BM25/RRF; V3 adaptive SQL/hybrid; V4 corrective; V5 confidence/decision. BGE-M3 và Gemini model chung, reranker tắt.
- Snapshot M7.2 cố định, 150/75/75 QA cho mỗi kiến trúc; 230 QA có gold cho Recall, 70 QA không đủ nguồn không có mẫu số Recall.
- Cần đọc panel dense 100 câu và toàn bộ 300 câu riêng; SQL lookup không có ở V1/V2. Strict source-ID gold chưa liệt kê mọi nguồn thay thế hợp lệ.
- Hậu kiểm là LLM judge cùng họ Gemini, không phải người đánh giá độc lập; không dùng confidence/verdict V5 làm ground truth. Witness được kiểm tra nguyên văn nhưng không tự chứng minh entailment.
- 300 case giả lập có nhóm/biến thể gần nhau; test đã dùng một phần ở M7.3. Không gọi là fresh blind test hay bằng chứng tổng quát hóa ngoài corpus.
- Pipeline errors gồm provider errors và output-validation rejection; không mặc định mọi lỗi là lỗi mạng. Có thể có output HUMAN_HANDOFF hợp lệ do verifier bị quota: đó là fallback an toàn có ảnh hưởng provider, không phải bằng chứng confidence thấp của kiến thức.
- Selection dùng operational full-success trên toàn validation được lên lịch; không thay lỗi provider thành lỗi tri thức.
- Validation/test dùng mã fixture trung tính trên wire, nội dung facts không đổi; [masking tests](masking_tests.txt) và actual request journals cho phép kiểm toán. Development có fixture IDs mang tên loại tình huống, chỉ dùng làm diagnostics và không tuyên bố blind.
- Primary artifacts giữ first attempt. Hai pilot lỗi adapter và lượt key cũ được giữ riêng, không cộng vào bảng chính.
- [Protocol](protocol.json), [progress](progress.json), [HTTP journals](http/), [kết quả từng case](cases/).
- Hướng dẫn: [docs/m7.4-setup.md](/D:/careconnect-ai/docs/m7.4-setup.md).
