# M6.3–M6.4 — Employee Dashboard & Human Handoff

Triển khai đủ M6.3.01–04 và M6.4.01–05. Dashboard ở http://127.0.0.1:5173/#/employee. Xem [hướng dẫn và lệnh tạo tài khoản riêng](../../docs/m6.3-m6.4-setup.md), [checklist](../../docs/m6.3-m6.4-checklist.md).

Bằng chứng nghiệm thu cuối:

- [Backend regression](tests.json), [chi tiết từng bài](tests.txt): kiểm tra engine cũ và luồng sản phẩm mới, đăng nhập/CSRF, phân quyền, tiếp nhận đồng thời, lease AI, idempotency và hồ sơ phản hồi thực tế.
- [Native browser](browser.json): 13 nhóm, một khách và hai nhân viên đăng nhập bằng cookie thật; nhận ca đồng thời, trao đổi hai chiều, mất ACK, reload, mobile, kết thúc và đăng xuất.
- [Controlled transport](transport.json): 11 nhóm, gồm chuyển giao giữa lúc AI chạy, ACK bị mất, offline, thử lại cùng mã tin, khôi phục sau reload, hết phiên và nội dung không tin cậy.
- [Native HTTP](http.json): sáu nhóm, chạy Feedback Engine thật bằng nhánh yêu cầu nhân viên trực tiếp, tạo hồ sơ/queue, tiếp nhận/trả lời và kết thúc. Không chạy câu hỏi QA phụ thuộc Gemini.
- [Migration test](migrations.json): nâng cấp, giữ hồ sơ legacy, ràng buộc metadata, bảo vệ rollback có dữ liệu và nâng cấp lại trong schema kiểm thử riêng.
- [Migration native](native_migration.json): 0004_m53 → 0005_m634, 27 bảng nghiệp vụ; hash các cột/hàng cũ trước–sau trùng nhau.
- [Build/lint](frontend_checks.json), [dọn fixture](fixture_cleanup.json), [verification](verification.json), [hygiene](hygiene.json).
- [Snapshot trước triển khai](source_before.json) và [manifest source bàn giao](release_manifest.json).

Các lượt phát triển được giữ lại:

- [Browser đầu tiên](browser-attempt-1.json) gặp HTTP502 trong lúc backend vừa khởi động; chờ health ready rồi chạy lại.
- [Backend ban đầu](tests-initial.json) và [lượt trung gian](tests-intermediate.json) không có bài lỗi nhưng source thay đổi trong lúc chạy, nên không dùng làm nghiệm thu source cuối. tests.json là lượt cuối trên backend giữ nguyên trong suốt quá trình.
- [Các lỗi phát hiện và cách sửa](development_findings.json), bao gồm ánh xạ UUID bản nháp, trường còn thiếu và bảo toàn nguồn khi retry qua API chuyển giao.

Tài khoản kiểm thử dùng credential ngẫu nhiên, chỉ tồn tại tạm thời trong .run hoặc bộ nhớ; đã xóa cùng dữ liệu hội thoại thuộc fixture. Không giữ tài khoản/mật khẩu mặc định. Người sử dụng tạo tài khoản riêng bằng CLI, nhập mật khẩu ẩn trong terminal.

Không Docker, không thêm WebSocket/Redis/hàng đợi ngoài. Không tự phân ca hoặc tự đưa câu trả lời nhân viên vào KB. Corpus, model embedding/reranker, logic confidence/feedback và ngưỡng .85/.65 được giữ; kết quả này là nghiệm thu chức năng, không phải đánh giá định lượng chất lượng AI ở Milestone 7.
