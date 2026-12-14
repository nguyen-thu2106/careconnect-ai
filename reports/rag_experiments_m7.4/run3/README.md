# M7.4 — RAG Experiments

Trạng thái: **blocked_provider**. Lượt đo: `reports/rag_experiments_m7.4/run3`.

Đã có 345/1.500 attempts; 330 outputs hoàn tất, 15 lỗi; 43 outputs đã được hậu kiểm.

| Phiên bản | Attempts | Completed | Errors | HTTP pipeline |
|---|---:|---:|---:|---:|
| V1 | 69 | 67 | 2 | 71 |
| V2 | 69 | 66 | 3 | 75 |
| V3 | 69 | 68 | 1 | 73 |
| V4 | 69 | 65 | 4 | 112 |
| V5 | 69 | 64 | 5 | 141 |

Provider đã dừng lượt gửi mới: `http_429` tại `QA118`. Các case chưa chạy không có điểm chất lượng.

Gemini trả quota ID `GenerateRequestsPerDayPerProjectPerModel-FreeTier`, giới hạn **500 request/ngày/model/project**. Dự kiến được thử lại lúc `2026-12-13T14:59:57.525084+07:00` theo RetryInfo tại thời điểm dừng. Chưa gửi thêm request sau daily quota block.
Chi tiết: [daily quota](daily_quota_block.json), [phản hồi quota đã lọc thông tin nhạy cảm](quota_detail_pipeline_development_2.json).

**Chưa hoàn tất M7.4; chưa kết luận kiến trúc thắng.** Không lấy số case còn thiếu hoặc provider errors làm điểm correctness/faithfulness bằng 0.

## Kết quả theo split

Điểm dựa trên outputs đã hậu kiểm; mẫu số chất lượng và vận hành tách riêng.

| Split | Variant | Completed / Scheduled | Reviewed | Recall@5 | Correctness | Faithfulness | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| development | V1 | 67/150 | 9 | 0.3750 | 0.7778 | 0.8333 | 2675.4400 |
| development | V2 | 66/150 | 9 | 0.3810 | 0.8889 | 0.8889 | 3670.6135 |
| development | V3 | 68/150 | 9 | 0.6615 | 0.7778 | 0.8333 | 3177.7686 |
| development | V4 | 65/150 | 9 | 0.6774 | 0.7778 | 0.8333 | 5583.2008 |
| development | V5 | 64/150 | 7 | 0.6721 | 0.5714 | 0.7500 | 6736.6357 |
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
- Requests qua wrapper masking dùng mã fixture trung tính trên wire, nội dung facts không đổi. Xem test logs và actual request journals để kiểm toán; các development fixtures của lượt cũ dùng ID có tên loại tình huống chỉ là diagnostics, không được gọi là blind.
- Primary artifacts giữ first attempt. Hai pilot lỗi adapter và lượt key cũ được giữ riêng, không cộng vào bảng chính.
- [Protocol](protocol.json), [progress](progress.json), [HTTP journals](http/), [kết quả từng case](cases/).
- Hướng dẫn: [docs/m7.4-setup.md](/D:/careconnect-ai/docs/m7.4-setup.md).

[Quan sát định tính trên development](qualitative_findings.md). Không dùng để sửa pipeline hoặc chọn lại từ test.

## Coverage tại lần xuất biểu đồ gần nhất

![Measurement and review coverage](coverage.png)

[Số liệu nguồn của biểu đồ](coverage_counts.json). Đây là số lượng case, không phải điểm chất lượng; đối chiếu progress mới nhất ở đầu báo cáo.
