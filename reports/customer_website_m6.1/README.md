# M6.1 — Customer Website

Hoàn thành 3/3 công việc: website sáu trang, React ChatWidget/nút yêu cầu nhân viên và HTTP polling. Giao diện dùng màu xanh/kem, SVG nội bộ, menu responsive; không tải ảnh/font hoặc service ngoài. Frontend/backend chạy riêng native.

| Kiểm tra | Kết quả |
| --- | --- |
| Backend | 510 bài: 509 qua lượt full đầu, một timeout tạo collection Qdrant trong vùng test; targeted rerun qua với cùng source, không skip |
| Browser native | 17 nhóm qua, gồm dữ liệu/giá/FAQ, chuyển trang, receipt, mất ACK và retry cùng ID, reload, offline, tab ẩn, đóng widget, keyboard, menu mobile và sáu trang ở 320/390/768px |
| Browser transport có kiểm soát | 7 nhóm qua: poll chậm không chồng, model lỗi vẫn yêu cầu nhân viên một lần, hết phiên, text không tin cậy, after_id, state từ backend và storage bị chặn |
| API native | 6 nhóm qua; catalog khớp nguồn, idempotency, phân trang, ownership và ranh giới dữ liệu khách/nội bộ |
| QA thật riêng | Một lần, HTTP503 gemini_quota; giữ nguyên, không retry thành câu trả lời đúng |
| Frontend | Build/lint đạt, không cảnh báo lint; ảnh desktop/mobile đã mở kiểm tra |

Nguồn hiện có công khai 25 dịch vụ, 3 chi nhánh/21 dòng giờ theo tuần, 45 mức giá còn hiệu lực và 6 FAQ đã chọn. Giá/chi nhánh không hardcode ở frontend. CorpusView và kiểm tra lại job đảm bảo dùng cùng dữ liệu đã duyệt với RAG; dữ liệu lỗi/đang thay đổi không được thay bằng thông tin giả định. Bảng giá có xung đột hiệu lực sẽ ẩn cặp dịch vụ/chi nhánh đó, không tự chọn một giá.

Polling là một request sau mỗi 2,5 giây tính từ khi request trước hoàn tất; lỗi dùng backoff. Tắt khi widget đóng, tab ẩn hoặc offline; mở/online lại nhận tin. History/cursor/draft giữ khi đổi trang. Reload khôi phục bằng sessionStorage và lấy lịch sử không trùng; nếu trình duyệt chặn storage chỉ đảm bảo trong phiên bộ nhớ. Khi mất ACK, UI phục hồi từ polling hoặc gửi lại cùng client_message_id.

Nút nhân viên hiện chỉ gửi yêu cầu rõ ràng tới router hiện có. Chưa tạo hàng chờ, nhân viên hoặc xác nhận tiếp quản. UI không tự đổi sang WAITING_FOR_AGENT; nhãn chỉ theo state backend. Sau lỗi model đã xác định, có thể chọn yêu cầu nhân viên mà vẫn giữ draft. M6.2–M6.4 sẽ nối workflow nhân viên thật.

M6.1 thay hợp đồng HTTP khách: bỏ ICS/confidence/decision reasoning/diagnostics và report xử lý nội bộ khỏi chat/polling; `/feedbacks/{id}` trả xác nhận cùng thông tin khách đã gửi. Đã giữ kiểm tra bearer và quyền sở hữu. Báo cáo M5.3 đầy đủ vẫn ở FeedbackCase/ConfidenceScore, không mất dữ liệu và chưa mở endpoint nhân viên thiếu xác thực. Test API M5.3 tương ứng được cập nhật để kiểm tra ranh giới mới; các assertions lưu trữ/ownership còn giữ.

Bằng chứng: [acceptance tổng hợp](acceptance.json), [full tests](tests.json), [retry một bài](retry_tests.json), [HTTP](http.json), [browser](browser.json), [transport](transport.json), [frontend](frontend_checks.json), [verification](verification.json), [hygiene](hygiene.json). Ảnh: [home desktop](home-desktop.png), [pricing desktop](pricing-desktop.png), [home mobile](home-mobile.png), [chat mobile](chat-mobile.png).

Giới hạn: kiểm tra chức năng, không phải benchmark chất lượng AI mới. Lượt QA thật vẫn bị quota. Lỗi Qdrant full run không bị xóa khỏi báo cáo đầu, retry chỉ chạy lại đúng bài lỗi; vì vậy không diễn giải thành full run đầu 510/510. Transport faults dùng phản hồi có kiểm soát và được tách khỏi API thật. Chưa có đăng nhập nhân viên, inbox, chuyển giao nguyên tử hay AI ngừng theo quyền tiếp quản M6.4.

Nguồn trước M6.1 ở `source_before_m6.1.zip/.json`. Nguồn bàn giao ở `release_manifest.json/release_source.zip`. Schema/corpus/core M1–M5 giữ nguyên; chỉ phần public website, projection HTTP và receipt được bổ sung/điều chỉnh. Các báo cáo/snapshot M5.3 và trước đó không ghi đè. Browser scripts lịch sử phải đối chiếu với snapshot tương ứng, không dùng làm acceptance cho bố cục mới.

Vận hành: [setup M6.1](../../docs/m6.1-setup.md), [checklist](../../docs/m6.1-checklist.md). Mở [website local](http://127.0.0.1:5173); các trang có link trực tiếp như [bảng giá](http://127.0.0.1:5173/#/pricing).
