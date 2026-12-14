# M6.2 — Conversation Backend

Phạm vi: hoàn tất bốn công việc M6.2.01–M6.2.04. Xem [checklist](../../docs/m6.2-checklist.md) và [API/setup](../../docs/m6.2-setup.md).

Bằng chứng được tách khỏi các báo cáo milestone trước:

- [Backend regression](tests.json), [chi tiết từng bài](tests.txt): RAG, feedback, transaction, lease, session và idempotency xuyên API; fake provider trong database kiểm thử riêng.
- [HTTP native](http.json): sáu nhóm kiểm tra, API gửi tin chính và phát lại qua API tương thích; không chạy QA Gemini.
- [Trình duyệt native](browser.json): sáu trang, widget, nguồn, receipt, reload, mất ACK, responsive và điều hướng bàn phím.
- [Transport có kiểm soát](transport.json): mười nhóm; bổ sung chờ nhân viên bị mất ACK, tải lại lịch sử và khóa nhập khi RESOLVED.
- [Build/lint](frontend_checks.json), [xác minh schema/corpus/archive](verification.json), [kiểm tra bí mật và liên kết](hygiene.json).
- [Snapshot trước triển khai](source_before_m6.2.json), [source bàn giao](release_manifest.json).

Lượt trình duyệt native đầu gặp timeout tải bảng giá; [lỗi ban đầu](browser-failure.json) và ảnh browser-failure.png được giữ nguyên. Kết quả chạy lại được ghi riêng trong browser.json. Không thay nội dung lỗi thành kết quả thành công.

Các bài này xác minh chức năng backend và transport, không đo chất lượng AI hoặc chứng minh Gemini đã hết lỗi hạn mức. Tham số confidence .85/.65, ICS .85, model embedding và corpus vẫn giữ nguyên. Không Docker. Hàng đợi handoff, xác thực và tiếp quản của nhân viên thuộc M6.3–M6.4.
