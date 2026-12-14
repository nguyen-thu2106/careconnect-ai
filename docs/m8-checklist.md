# Milestone 8 — Deployment & Documentation

Phạm vi bàn giao: **native Windows local**, frontend/backend riêng, theo yêu cầu không Docker. Các mục Docker trong roadmap được thay thế có chủ đích; không tuyên bố đã triển khai Docker hoặc public cloud.

## M8.1 — Testing & Optimization

| ID | Kết quả |
|---|---|
| 01 Unit | Bộ chạy có chặn mạng ngoài: 440 test chạy đạt, 301 native test bỏ qua có chủ đích; tổng discovery 741 |
| 02 Integration | Lượt native 739 test: 733 đạt, 6 lỗi ở bộ database cũ; sau sửa, kiểm lại toàn bộ 11 test database đạt. Các native suite còn lại đạt trong lượt đầu |
| 03 E2E | Admin 13 nhóm, customer transport 7 nhóm và employee transport 11 nhóm đạt trên production frontend; HTTP triển khai 11/11 đạt |
| 04 Prompt injection | Kiểm tra tách dữ liệu/chỉ dẫn, schema/action/source guard, 2 test mới chứa 9 payload đối kháng; không phải live-model ASR |
| 05 Authentication/authorization | Cookie/bearer, CSRF/origin, role downgrade, cross-conversation, session expiry trong native suites |
| 06 Conversation state | Lease, duplicate/conflict, late AI, human handoff, staff assignment, resolution trong native suites |
| 07 Latency | Production build, minification và immutable hashed-asset caching; đo warm catalog p50/p95, báo latency RAG lịch sử riêng; chưa có paired RAG optimization claim |
| 08 Cost | Tổng hợp token/HTTP có và thiếu usage, công thức chi phí với rate do người vận hành cung cấp; USD N/A khi chưa có giá xác minh |

Lượt test đầu đã dùng nhầm engine cấu hình trong vài test database lỗi thời. Bộ đó được sửa để dùng fake engine xác định và schema rỗng riêng; runner mới chặn kết nối ngoài loopback. Log lượt đầu được giữ nguyên; không ghi đè thành pass. 741 là tổng số trường hợp trong code hiện tại, không phải một lượt native 741/741 đã chạy xanh.

## M8.2 — Deployment

| ID roadmap | Native thay thế / kiểm chứng |
|---|---|
| 01 Backend Dockerfile | Entry point `app.admin.application:app`; requirements được pin; process riêng loopback 8000 |
| 02 Frontend Dockerfile | Build React + `serve-frontend.cjs`, proxy cùng origin, chỉ phục vụ build assets |
| 03 Compose | `start-native.ps1`, `stop-native.ps1`; đã dừng/khởi động lại thành công; database giữ riêng |
| 04 Environment | `.env.example` + hướng dẫn bí mật; giữ nguyên `.env` hiện có; không key frontend |
| 05 Migration | `0006_m71`; upgrade/downgrade/upgrade được kiểm trong schema test rỗng riêng |
| 06 Seed | Wrapper mặc định plan; corpus hiện tại plan no-op: 337 tài liệu, 1.014 vector không đổi; fresh bootstrap bằng indexer đã có |
| 07 Deployment test | HTTP qua production proxy, auth/no-store, chặn file bí mật, restart cycle đạt; chưa thử máy thứ hai |
| 08 Health | Liveness và readiness native PostgreSQL/Qdrant đạt; không đồng nghĩa quota Gemini khả dụng |

## M8.3 — Technical Documentation

Đã có 11 tài liệu roadmap: proposal, system_architecture, database_design (cập nhật 30 bảng), knowledge_base, rag_pipeline, confidence_estimation, feedback_pipeline, conversation_management, api_documentation, evaluation_report, deployment_guide. Thêm OpenAPI snapshot 43 paths, M7.7 setup/checklist và các tài liệu từng milestone trước.

## M8.4 — Portfolio

- [x] README tiếng Anh; giữ lịch sử tiếng Việt ở `README.vi.md`.
- [x] Mermaid architecture, RAG và feedback diagrams.
- [x] Ảnh website khách, đăng nhập nhân viên và sáu trang admin, có nhãn dữ liệu minh họa khi dùng fixture.
- [x] Video WebM tour UI; không tuyên bố là hội thoại Gemini trực tiếp.
- [x] Bảng kết quả thực nghiệm, giữ trạng thái blocked/partial và mẫu số.
- [x] Nội dung CV và câu hỏi/trả lời phỏng vấn.

## Giới hạn bàn giao

Không công bố internet, cấu hình domain/TLS hoặc chọn nhà cung cấp cloud vì chưa có đích triển khai. Chưa kiểm một máy sạch thứ hai hay diễn tập khôi phục backup. Tài khoản admin cần người vận hành chỉ định; không tự nâng quyền nhân viên. M7.4–M7.6 vẫn thiếu phép đo live; local release và portfolio không làm các benchmark đó tự hoàn thành.

Xem [báo cáo kiểm chứng](../reports/deployment_m8/README.md) và [hướng dẫn triển khai](deployment_guide.md).
