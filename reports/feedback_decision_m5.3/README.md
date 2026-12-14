# M5.3 — Feedback Decision & Summarization

Đã triển khai đủ bảy công việc M5.3: ICS, required validation, policy retrieval, quyết định, tóm tắt, report cấu trúc và lưu hồ sơ. Engine mặc định `feedback_decision_v1`; migration `0004_m53`, 25 bảng nghiệp vụ. Frontend/backend chạy riêng native.

| Bằng chứng | Kết quả |
| --- | --- |
| Backend acceptance và hồi quy | 496 tests, gồm 436 tests M1–M5.2 và 60 M5.3; xem trạng thái cuối trong tests.json |
| ICS/decision/summary có kiểm soát | 40/40 đạt, không gọi Gemini; không phải accuracy trên khách thật |
| HTTP thật | 11 tình huống: 10 trả 200 và qua assertions; một QA thuần trả 503 gemini_quota, được giữ nguyên, không gửi lại để thay kết quả |
| Hồ sơ trong HTTP | Bốn lượt có report đã lưu; đối chiếu DB, idempotency, quyền truy cập và polling; có một hồ sơ website đủ slot nhưng policy chưa kiểm chứng được nên cần nhân viên |
| Browser | 6/6, xem hồ sơ sở hữu, giữ nút sau reload, tách phiên, human priority, greeting không tạo case và mobile |
| Frontend | Build/lint đạt; ảnh đã mở kiểm tra |
| Pilot summary Gemini | Ba HTTP, cả ba 429; fallback theo mẫu giữ đủ slot refs/giá trị, không tính là ba thành công của Gemini |

**Giới hạn thực nghiệm:** Gemini quota vẫn hạn chế luồng extraction/QA/summary. Trong HTTP, nhiều lượt chỉ giữ draft vì extraction chưa cập nhật được; không gán những lượt đó thành hồ sơ hoàn chỉnh. Hướng dẫn chính sách được phép qua M4.2 đã có unit test cho nguồn hợp lệ/không hợp lệ và lỗi provider; lượt policy thực tế trong smoke bị chặn kiểm chứng nên không công bố hướng dẫn chắc chắn. Chưa có bằng chứng đủ cho chất lượng production hoặc hiệu quả giảm số câu nhân viên hỏi thêm.

Summary là trích xuất có nguồn: Gemini chỉ sắp xếp mệnh đề/slot đã có, backend dựng văn bản. Kiểm tra độ bao phủ mệnh đề và giá trị có thể xác định trực tiếp; kết quả này không chứng minh khả năng tóm tắt diễn giải tự do. ICS đo độ đầy đủ, không xác minh phản ánh đúng. Ngưỡng ICS 0,85 là thử nghiệm; threshold M4.2 0,85/0,65 giữ nguyên, không hiệu chỉnh/calibrate.

Lượt hồi quy đầu phát hiện hai test refund-conflict cũ vô tình gọi Gemini khi câu không khớp intent rules. Đã thay riêng dependency phân loại ý định bằng fixture POLICY trong hai test đó, giữ assertions về thẩm quyền và giữ nguyên code corrective. Báo cáo đầu giữ tại `first_attempt_tests.json/.txt`; dòng gemini_calls=0 kế thừa từ runner ở lượt đó không đúng, xem [ghi chú hiệu chỉnh](first_attempt_test_correction.json). Chỉ lượt cuối có source ổn định và không dùng hai cuộc gọi ngoài dự kiến này làm acceptance offline.

Lượt HTTP đầu được giữ tại `first_attempt_http.json`. Báo cáo cuối bổ sung lỗi QA 503 đã quan sát và kiểm tra human-only còn lại trong phiên mới; không chạy lại các lượt thành công hoặc thay lượt lỗi bằng kết quả khác. Một lần khởi động smoke trước khi backend nghe cổng bị connection-refused, chưa gửi API/model request; sau khi health sẵn sàng mới bắt đầu các tình huống lưu trong báo cáo.

Bằng chứng: [tests](tests.json), [controlled metrics](controlled/metrics.json), [controlled rows](controlled/rows.jsonl), [HTTP](http.json), [browser](browser.json), [summary live metrics](live_summary/metrics.json), [summary live rows](live_summary/rows.jsonl), [verification](verification.json), [hygiene](hygiene.json), [desktop](desktop.png), [mobile](mobile.png).

Nguồn trước M5.3: `source_before_m5.3.zip/.json`. Mỗi lượt evaluation có manifest/source_snapshot.zip riêng. Nguồn bàn giao: `release_manifest.json`, `release_source.zip`. Core confidence/decision/corrective, các module M5.1–M5.2, corpus và index được đối chiếu giữ nguyên; models và file tích hợp thay đổi theo M5.3. Bản summary/report cũ có audit trong ConfidenceScore từng run; FeedbackCase chứa phiên bản mới nhất.

Hồ sơ và slot được lưu nguyên tử, mã tin trùng không tạo bản thứ hai, sửa thông tin cập nhật revision và message FK đúng. API report dùng bearer token và kiểm tra sở hữu phiên; report không phải assessment/prompt nội bộ. Khách dừng, cần nhân viên hoặc khẩn cấp không đợi model summary/policy; tin chưa extraction được giữ nguyên trong report để người xử lý đọc.

Đã có chức năng đáp ứng tám tiêu chí DoD M5. Việc tạo HandoffRequest, nhân viên thực sự tiếp quản, dashboard và ngừng AI theo quyền tiếp quản thuộc M6, chưa được xác nhận đã xảy ra. Không tự hoàn tiền, đổi lịch, kết luận sự việc hoặc đánh dấu đã xử lý xong.

Xem [setup](../../docs/m5.3-setup.md), [checklist](../../docs/m5.3-checklist.md). Mở [ứng dụng local](http://127.0.0.1:5173), gửi **“Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay”**, rồi chọn **Xem hồ sơ phản hồi** để thử nhánh không cần chờ Gemini.
