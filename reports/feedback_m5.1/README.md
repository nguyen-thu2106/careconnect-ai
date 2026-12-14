# M5.1 — Feedback Classification

Đã triển khai năm công việc M5.1, engine mặc định `feedback_router_v1`, dùng taxonomy 10 nhóm và Gemini hiện có. Phản hồi thuần được xác nhận nhận trong hội thoại; câu hỏi thông tin vẫn qua RAG và cổng kiểm chứng M4.2. Tin hỗn hợp nhận một câu trả lời gồm cả hai phần. Tất cả ý kiến khách là customer_reported/unverified.

| Kiểm tra | Kết quả |
| --- | --- |
| Backend unit/native integration và hồi quy | 383 passed, 0 failure/error/skip; 318 tests cũ +65 M5.1 |
| API thật | 14/14, đủ 10 nhãn, mixed, uncertain, human và ngoài phạm vi; cùng mã tin dùng lại kết quả |
| Trình duyệt | 6/6, reload, tách phiên, nhận ý kiến, mixed QA, human và mobile; không browser error |
| Frontend | Build và lint đạt |
| Đánh giá development | 60/60 exact match và route |
| Test lần đầu trước sửa | 38/40 exact match và route; micro-F1 0,9677; macro-F1 0,9667 |
| Provider unavailable trong đánh giá chính | 0/100; sáu HTTP phân loại Gemini |

Đây là đánh giá 100 ví dụ synthetic/50 nhóm gần nhau, không phải đo chất lượng khách hàng thật. Test có hai lỗi cùng nhóm phản ánh “Quy trình tiếp nhận rối rắm” bị hiểu thành hỏi thủ tục. Bản cuối đã sửa và kiểm thử hồi quy/HTTP; **chưa đánh giá trên holdout độc lập mới sau sửa**. Kết quả chính đầu tiên giữ nguyên, không gọi kết quả sau sửa là 100% độc lập. Pilot semantic-only 10 development trước sửa đạt 7/10 nhãn/8/10 route, có hai đầu ra invalid; xem [phương pháp](../../docs/m5.1-evaluation.md).

Bằng chứng: [backend tests](tests.json), [HTTP](http.json), [browser](browser.json), [metrics đầu tiên](validated/metrics.json), [rows nguyên trạng](validated/rows.jsonl), [manifest lượt đánh giá](validated/manifest.json), [pilot](pilot/metrics.json), [verification bản cuối](verification.json), [hygiene](hygiene.json). Ảnh [desktop](desktop.png) và [mobile](mobile.png) đã được mở kiểm tra.

Nguồn trước M5.1 ở `source_before_m5.1.zip/.json`. Nguồn lượt benchmark đầu tiên ở `validated/source_snapshot.zip` đối chiếu manifest; bản bàn giao ở `release_source.zip` và `release_manifest.json`. Policy M4.2 và các lớp cốt lõi confidence/decision/corrective không đổi. Corpus 100 bản ghi/337 tài liệu/1.114 chunk, dense và BM25 1.014 vector mỗi collection; schema 25 bảng nghiệp vụ, head `0003_m41`. Báo cáo M4.3 vẫn có nguồn lưu trữ riêng; việc đổi file tích hợp không làm kết quả cũ trở thành kết quả của router mới.

Chưa thực hiện M5.2/M5.3: không thu slot, tạo hồ sơ FeedbackCase, kết luận phản ánh đúng, xử lý hoàn tiền hoặc xác nhận người tiếp quản. Không đổi ngưỡng tạm M4.2 0,85/0,65, không gọi confidence là xác suất.

Vận hành và ví dụ: [M5.1 setup](../../docs/m5.1-setup.md), [checklist](../../docs/m5.1-checklist.md). Frontend [127.0.0.1:5173](http://127.0.0.1:5173), backend [health](http://127.0.0.1:8000/health/feedback); chạy riêng, không Docker.
