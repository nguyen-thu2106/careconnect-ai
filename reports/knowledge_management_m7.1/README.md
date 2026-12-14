# M7.1 — Knowledge Gap Management

Hoàn tất bảy công việc M7.1.01–07. Giao diện: http://127.0.0.1:5173/#/knowledge, truy cập sau đăng nhập nhân viên. [Hướng dẫn, phân quyền và vận hành](../../docs/m7.1-setup.md) · [Checklist](../../docs/m7.1-checklist.md).

Bằng chứng nghiệm thu:

- [Acceptance](acceptance.json): 585 bài backend được kiểm tra; 584 qua lượt đầu, một timeout tạo collection Qdrant đã qua khi chạy riêng với cùng source.
- [Full run nguyên trạng](tests.json), [chi tiết](tests.txt), [targeted retry](retry_tests.json), [log retry](retry_tests.txt). Full run không có assertion failure hoặc bài skip; giữ nguyên lỗi hạ tầng ban đầu.
- [Native browser](browser.json): chín nhóm, cookie thật và hai vai trò; phân loại, xác minh, tạo/sửa bản nháp, phê duyệt, chống click trùng, snapshot publication, mobile và quyền truy cập.
- [Post-update regression dùng BKAI thật](post_update_regression.json): xuất bản nguồn mới, truy xuất được nguồn mới, giá/chi nhánh và giờ đóng cửa giữ đúng, FAQ cũ tiếp tục được tìm thấy trên BM25 mới. Một đầu vào mới được encode và 895 đầu vào dùng lại ở lượt chạy này; không gọi Gemini.
- Hai bài native publication trong full suite dùng pipeline thật/PostgreSQL/dense/BM25 và embedding thay thế trong cache riêng: xuất bản và phục hồi sau lỗi sau activation. Không ghi vector thay thế vào cache production.
- [Migration schema riêng](migrations.json), [migration native](native_migration.json): 0005_m634 → 0006_m71, 30 bảng nghiệp vụ; giá trị các cột cũ trước–sau giữ nguyên, bao gồm tài khoản đang có.
- [Build/lint](frontend_checks.json), [dọn browser fixture](browser_cleanup.json), [dọn collection tạo muộn sau timeout](test_cleanup.json), [xác minh cuối](verification.json), [kiểm tra secret/link](hygiene.json).
- [Snapshot source trước triển khai](source_before.json), [manifest source bàn giao](release_manifest.json).

Các phát hiện trong quá trình phát triển được giữ tại [native findings](initial_native_findings.json) và [browser failure ban đầu](browser-failure.json). Sparse staging cần có metadata tài liệu của corpus; cleanup dùng contextlib.closing vì QdrantClient không có context manager. Selector biểu mẫu sau khi có nội dung được sửa bằng nhãn truy cập rõ ràng. Những lỗi này đã được sửa trước lượt nghiệm thu cuối.

Browser test giữ advisory lock xuất bản trong suốt phiên và xóa job queued, candidate, gap, hội thoại, tài khoản thử trước khi thả lock. Vì vậy không có tri thức thử được xuất bản vào corpus chính. Native publication và post-update regression dùng schema/collection UUID riêng, được dọn sau khi chạy. Corpus chính giữ job và số lượng ban đầu.

Tài khoản nhân viên hiện có không tự được nâng quyền. Người vận hành gán admin bằng CLI trong hướng dẫn; giao diện và API kiểm tra quyền riêng. Candidate cần kết quả đã xác minh, nguồn hợp lệ và phê duyệt đúng revision. Chỉnh sửa làm mất phê duyệt cũ; snapshot job đã được xếp không bị chỉnh theo bản nháp mới.

Phạm vi nội dung là FAQ/quy trình hành chính. Giá/giờ/ưu đãi định lượng đi qua nguồn cấu trúc đã kiểm tra ở pipeline M2.1. Không huấn luyện lại model, không tự đưa toàn bộ câu trả lời nhân viên vào KB. Bộ lọc thông tin riêng hỗ trợ rà soát nhưng không thay thế trách nhiệm kiểm tra của người duyệt. Đây là nghiệm thu chức năng M7.1, không phải bộ đánh giá quy mô lớn của M7.2–M7.3.
