# M4.1 — Confidence Estimation

Engine mặc định `confidence_estimation_v1` kiểm chứng dự thảo trước khi trả ra chat. Đã bổ sung relevance, coverage, grounding, reliability, freshness và tổng hợp có version policy; assessment gắn run được lưu trong PostgreSQL. Chỉ bản tóm tắt được trả qua API.

Bằng chứng cuối được tập hợp trong [verification](validated/verification.json):269 backend tests không gọi Gemini,12 fixture dùng nguồn thật,9 ca pipeline Gemini,8 HTTP và7 nhóm browser. `npm run build`/`npm run lint` đạt. Bộ9 ca pipeline có5 câu trả lời đã kiểm chứng,3 trường hợp not_applicable và1 unknown do thiếu nguồn ưu đãi tương lai; không tự gán điểm khi thiếu dữ liệu.

Các fixture gồm giá sai, sai chi nhánh, citation không tồn tại, quy tắc ngày lễ không có nguồn, hoàn tiền chưa được duyệt và điều kiện cộng dồn sai. Không sửa expected labels để khớp kết quả. [Nhãn và thời điểm đóng băng](labels_manifest.json) mô tả rõ đây là bộ chấp nhận được thiết kế trong phát triển, không phải unseen benchmark.

Mã/config/nhãn của lần đo nằm ở [manifest](validated/manifest.json), [source snapshot](validated/source_snapshot.zip). Các pilot tại `pilot/` và `engine_pilot/` là thử nghiệm phát triển, không tính vào kết quả release. Snapshot V4 trước thay đổi được giữ tại [archive](../corrective_m3.3/source_snapshot_v4_m41.zip); kiểm chứng archive và V4 core không thay đổi nằm trong verifier M4.1. Không chạy lại báo cáo cũ để ghi đè bằng engine mới.

Điểm là heuristic, không phải xác suất đúng. Trọng số 0,25/0,30/0,30/0,10/0,05 chưa được calibration. Gate bảo thủ chặn claim chưa xác thực, kể cả khi tổng điểm cao; lỗi provider dẫn đến unknown/handoff. Chưa chọn numeric threshold hoặc hoàn thành M4.2/M4.3. S/F thường bằng1 ở corpus đã duyệt; nguồn lỗi/hết hạn được kiểm riêng. Gemini sinh và kiểm chứng có thể mắc lỗi tương quan; kiểm quote tồn tại không tự đảm bảo semantic entailment.

Xem [checklist](../../docs/m4.1-checklist.md), [cách chạy](../../docs/m4.1-setup.md), [phương pháp và giới hạn](../../docs/m4.1-evaluation-methodology.md), [backend tests](../confidence_tests_m4.1.json), [HTTP](../confidence_smoke_m4.1.json), [browser](../confidence_e2e_m4.1.json).
