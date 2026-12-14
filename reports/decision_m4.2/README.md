# M4.2 — Decision Engine

Engine mặc định `decision_engine_v1` có đủ5 hành động ANSWER, RETRIEVE_AGAIN, ASK_CLARIFICATION, HUMAN_HANDOFF và OUT_OF_SCOPE. Giữ M4.1 và các engine cũ để đối chiếu. Frontend/backend tiếp tục chạy riêng trên Windows, không Docker.

Policy có phiên bản, dùng ngưỡng tạm0,85/0,65. Hard constraints và yêu cầu gặp nhân viên ưu tiên hơn điểm. Decision hook điều khiển chung corrective loop2 vòng/40 giây cooperative, không tạo vòng tìm kiếm hoặc generation thứ hai bên ngoài. Quyết định trước generation chỉ là provisional; final sau grounding mới quyết định công bố. RETRIEVE_AGAIN ở nội bộ, ASK_CLARIFICATION ánh xạ sang API ASK_FOLLOW_UP.

Bằng chứng release đã đạt:318 backend tests không gọi Gemini,28/28 controlled examples,11/11 HTTP/Gemini và7/7 nhóm browser. Xem [verification](validated/verification.json), [manifest](validated/manifest.json), [source snapshot](validated/source_snapshot.zip), [backend tests](../decision_tests_m4.2.json), [controlled examples](validated/controlled_summary.json), [HTTP cases](../decision_smoke_m4.2.json) và [browser](../decision_e2e_m4.2.json). Build/lint frontend và Alembic check đạt. Verifier xác nhận source hashes khớp, archive cũ còn nguyên, model/corpus không đổi và namespace test được dọn.

28 controlled examples là ca định tuyến được thiết kế trong phát triển, không phải unseen dataset hoặc kết quả threshold validation. Bao gồm sát ngưỡng, high-score nhưng vi phạm gate, unknown/not_applicable, ưu tiên HUMAN, context budget và generator muốn hỏi lại dù planner đã đủ thông tin. Các ca có tổ hợp điểm/gate cố ý không nhất quán để kiểm ưu tiên, không được dùng làm thống kê accuracy.

Decision/confidence/reply được lưu cùng transaction. Polling khôi phục bản public; raw draft/claims/witness vẫn nằm nội bộ. API gửi trùng dùng lại completed run. Upstream failure lưu unknown/error code và không giả thành đã handoff thành công. Không tạo dashboard nhân viên hay xác nhận có người tiếp quản.

[Snapshot trước M4.2](source_before_m4.2.zip) giữ127 file nguồn/config/test, loại runtime và credentials. Kết quả M4.1 cũ được giữ nguyên với snapshot riêng; verifier M4.2 xác minh archive và regression trên code mới. `development/tests_initial.*` là checkpoint317 tests trước khi siết quy tắc generator ASK_FOLLOW_UP; không phải kết quả release cuối.

Giới hạn: confidence chưa phải xác suất đúng;0,85/0,65 chưa được chọn trên validation set. Trước draft, cận trên giả định G=1 chỉ dùng chọn chiến lược; không công bố thành CS đã đo. S/F phần lớn bằng1 trong corpus đã duyệt. Gemini sinh/kiểm có thể mắc lỗi tương quan. Timeout hoặc kênh retrieval gián đoạn có thể handoff dù tồn tại một phần nguồn đúng. Một lần gọi generator vẫn có tối đa2 HTTP attempts cho lỗi5xx tạm thời, còn grounding chỉ1 attempt.40 giây không phải SLA toàn pipeline.

**M4.2 đã hoàn thành**; M4.3 và toàn bộ Milestone4/V5 chưa hoàn thành. Xem [vận hành](../../docs/m4.2-setup.md), [checklist](../../docs/m4.2-checklist.md), [phương pháp](../../docs/m4.2-evaluation-methodology.md), [kiểm tra bí mật và liên kết](hygiene.json).
