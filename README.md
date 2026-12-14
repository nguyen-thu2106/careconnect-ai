# CareConnect AI

**Trợ lý chăm sóc khách hàng tiếng Việt cho phòng khám giả lập**, kết hợp tìm kiếm thông tin có dẫn nguồn, tiếp nhận phản hồi và chuyển hội thoại cho nhân viên.

Dự án mô phỏng quy trình từ website khách hàng đến hộp thư nhân viên và trang quản trị. Phạm vi tập trung vào thông tin hành chính; hệ thống không chẩn đoán bệnh hay xác nhận đặt lịch/hoàn tiền thực tế.

[Video demo giao diện](reports/deployment_m8/portfolio/careconnect-admin-tour.webm) · [Hướng dẫn chạy](SETUP.md) · [Kiến trúc](docs/system_architecture.md) · [Báo cáo đánh giá](docs/evaluation_report.md) · [Tài liệu portfolio](docs/portfolio.md)

![Giao diện quản trị CareConnect AI với dữ liệu minh họa](reports/deployment_m8/portfolio/admin-overview.png)

*Ảnh và video sử dụng số liệu vận hành giả lập có nhãn; video không gọi Gemini.*

## Các chức năng chính

- **Khách hàng:** xem dịch vụ, giá, FAQ và trò chuyện để tìm thông tin từ nguồn được duyệt.
- **RAG có kiểm soát:** kết hợp dữ liệu nghiệp vụ có cấu trúc với tìm kiếm dense/BM25, xếp hạng lại và truy xuất bổ sung có giới hạn; câu trả lời hiển thị nguồn tham chiếu.
- **Phản hồi và chuyển nhân viên:** thu thập thông tin qua nhiều lượt, tạo hồ sơ phản hồi và hỗ trợ nhân viên tiếp nhận, trả lời, kết thúc hội thoại.
- **Quản trị tri thức:** theo dõi khoảng trống thông tin, duyệt và xuất bản nội dung với lịch sử kiểm toán; phân quyền cho nhân viên và quản trị viên.
- **Lưu hội thoại:** PostgreSQL lưu phiên và trạng thái; cơ chế chuyển tiếp hạn chế câu trả lời AI xuất hiện sau khi nhân viên tiếp nhận.

## Kiến trúc và công nghệ

| Thành phần | Công nghệ / vai trò |
| --- | --- |
| Giao diện | React, TypeScript, Vite |
| API | Python, FastAPI |
| Dữ liệu | PostgreSQL cho hội thoại và nghiệp vụ; Qdrant cho chỉ mục truy xuất |
| AI và tìm kiếm | BKAI embedding chạy local, BM25, reranker và Gemini API |

Luồng trả lời: **câu hỏi → hiểu ngữ cảnh → truy xuất SQL và dense/BM25 → xếp hạng lại → kiểm tra bằng chứng / truy xuất bổ sung → Gemini → câu trả lời kèm nguồn**. Khi cần hỗ trợ, khách có thể yêu cầu nhân viên tiếp nhận. Xem [sơ đồ kiến trúc](docs/system_architecture.md) và [RAG pipeline](docs/rag_pipeline.md) để biết chi tiết.

## Chạy và trải nghiệm

Môi trường đã kiểm tra là Windows với Python 3.12, Node/npm, PostgreSQL 17 và Qdrant native. Cần Gemini API key để dùng các luồng AI; model embedding và kho tri thức cần được chuẩn bị khi cài mới. Xem [hướng dẫn cài đặt và vận hành](SETUP.md) để cấu hình, nạp dữ liệu, tạo tài khoản và khởi động từng dịch vụ.

Sau khi chạy, mở:

- Website và chat: [127.0.0.1:5173](http://127.0.0.1:5173/)
- Hộp thư nhân viên: [127.0.0.1:5173/#/employee](http://127.0.0.1:5173/#/employee)
- Quản lý tri thức: [127.0.0.1:5173/#/knowledge](http://127.0.0.1:5173/#/knowledge)
- Trang quản trị: [127.0.0.1:5173/#/admin](http://127.0.0.1:5173/#/admin) — cần quyền admin
- API docs: [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

## Kiểm thử và giới hạn

Bản kiểm tra native ngày **14/12/2026** ghi nhận 741/741 bài kiểm thử backend đạt; frontend build và lint đạt. Kiểm thử dùng provider giả lập không chứng minh chất lượng Gemini thực tế. Trong demo live, luồng phản hồi còn lỗi hỏi sai thông tin ở lượt tiếp theo; chi tiết trong [báo cáo demo](reports/demo_live_2026_12_14/README.md).

| Đánh giá | Trạng thái và phạm vi |
| --- | --- |
| RAG M7.4 | 345/1.500 lượt đã thử, 330 đầu ra, 43 lượt được review; dữ liệu còn thiếu do giới hạn provider, chưa chọn được mô hình thắng cuộc. |
| Confidence M7.5 | 52 bản nháp, 6 bản có nhãn; chưa đủ dữ liệu để khẳng định xác suất đã được hiệu chỉnh. |
| Feedback M7.6 | 120/120 lượt replay có kiểm soát; 0/120 lượt Gemini live. Replay không đo chất lượng mô hình live. |

[Báo cáo đánh giá](docs/evaluation_report.md) lưu phương pháp, mẫu số và các trường hợp lỗi; [kế hoạch tiếp tục thí nghiệm](docs/m7-quota-recovery.md) mô tả cách xử lý giới hạn quota. Dự án mới được kiểm tra triển khai local, chưa xác nhận hiệu quả lâm sàng hay triển khai cho bệnh nhân.

## Tài liệu

[Thiết kế database](docs/database_design.md) · [API](docs/api_documentation.md) · [Quản lý hội thoại](docs/conversation_management.md) · [Quy trình feedback](docs/feedback_pipeline.md) · [Triển khai](docs/deployment_guide.md) · [Lịch sử milestone](README.vi.md)
