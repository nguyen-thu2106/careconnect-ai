# Kiểm tra demo và hướng dẫn chạy — 14/12/2026

Hướng dẫn vận hành đã được mở rộng trong [README chính](../../README.md): cài mới, cấu hình Gemini, database/migration, model/corpus, chạy riêng frontend/backend, bản build, tạo nhân viên, tạo/cấp/thu hồi quyền admin, reset mật khẩu, trình tự demo và xử lý lỗi.

Đã thao tác trực tiếp trên Brave với frontend/backend native và dữ liệu thật trong môi trường phòng khám giả lập. [Ma trận kết quả UI](demo-summary.json) ghi các luồng đã quan sát và phần chưa thử trực tiếp. Không xuất bản tri thức demo vào corpus đang dùng, không tạo/đặt lại mật khẩu tài khoản chỉ để thử CLI.

## Kết quả live

- Website: trang chủ, tìm dịch vụ, lọc bảng giá, nguồn câu trả lời giá 260.000 VND tại Ven Sông, FAQ mở rộng, chi nhánh/giờ và giới thiệu đã kiểm tra.
- Nhân viên: đăng nhập, tiếp nhận ca, tin hai chiều, kết thúc và khóa gửi từ phía khách đã quan sát; lịch sử giữ sau tải lại. Ca demo dùng prefix 8306e405.
- Admin: cả sáu trang đọc dữ liệu thành công; tìm đổi lịch trả tài liệu quy trình; hàng đợi duyệt hiện trống. Tài khoản demo đã được trả từ admin về employee, kiểm tra UI chặn quyền và đăng xuất.
- **Vấn đề chưa đạt:** phản hồi về chờ 45 phút được ghi nhận nhưng câu hỏi tiếp theo lại hỏi giá dịch vụ. Chưa xác định nguyên nhân; không coi đây là luồng feedback live thành công toàn bộ. Không thay engine đã khóa chỉ để che lỗi demo.
- Phiên chat từ đợt trước đã hết hạn; UI thông báo và tạo phiên mới được, không mất kiểm soát khi token hết hạn.

## Kiểm thử tự động

Build frontend và lint đạt. Bộ backend native chạy qua scripts/run_release_tests.py --native, chặn kết nối Internet, dùng schema/collection test riêng. Xem kết quả cuối trong [backend-tests.log](backend-tests.log); các provider giả lập trong tests không chứng minh chất lượng Gemini live. **Kết quả cuối: 741/741 kiểm thử backend đạt (962,038 giây), không có bài skip.** Trạng thái tổng hợp trong [demo-summary.json](demo-summary.json).

Các API khởi động/proxy/readiness và chặn truy cập chưa đăng nhập: [startup_checks.json](startup_checks.json). Kết quả này không chứng minh quota Gemini còn đủ.
