# SCM — REST API, session và PostgreSQL (M1.2)

SCM là module bên trong FastAPI, không cần nền tảng hội thoại bên thứ ba,
webhook, tunnel, WebSocket, Redis hoặc hàng đợi.
React gửi tin bằng POST và lấy tin mới qua GET mỗi 2,5 giây khi chat đang mở.

## API

| Method | Đường dẫn | Chức năng |
| --- | --- | --- |
| POST | `/api/v1/conversations` | Tạo hội thoại, trả session token một lần. |
| GET | `/api/v1/conversations/{id}/state` | Trạng thái, hạn phiên và ID tin cuối. |
| POST | `/api/v1/conversations/{id}/messages` | Gửi tin với `client_message_id` UUID và `content`. |
| GET | `/api/v1/conversations/{id}/messages?after_id=0&limit=100` | Lấy tin mới, cursor tiếp theo và `has_more`. |

Ba API theo ID yêu cầu header `Authorization: Bearer <session_token>`.
Khách không được tự chỉ định sender, state hoặc trường nội bộ.
ID hội thoại là UUID; ID tin tăng dần trong từng hội thoại.

## Thử bằng PowerShell

```powershell
$base = 'http://127.0.0.1:8080'
$session = Invoke-RestMethod -Method Post -Uri "$base/api/v1/conversations"
$headers = @{ Authorization = "Bearer $($session.session_token)" }
$conversationId = $session.conversation_id
$body = @{ client_message_id = [guid]::NewGuid().ToString(); content = 'Xin chào' } | ConvertTo-Json
$sent = Invoke-RestMethod -Method Post -Uri "$base/api/v1/conversations/$conversationId/messages" -Headers $headers -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
$poll = Invoke-RestMethod -Uri "$base/api/v1/conversations/$conversationId/messages?after_id=0" -Headers $headers
$poll.messages | Select-Object id,sender,content
```

Lưu `$body` và gửi lại nguyên request để thử idempotency: `duplicate: true`,
không tạo thêm tin hay câu trả lời. Dùng cùng UUID nhưng đổi nội dung trả `409`.
Lần polling tiếp theo dùng `next_after_id` từ kết quả trước. Nếu `has_more=true`,
đọc tiếp ngay; không tăng cursor tới ID tin cuối khi còn trang chưa đọc.
Token không nằm trong query string. Không chụp/in biến `$session` hay `$headers` vào log.

## Xác thực và giới hạn

- Token ngẫu nhiên 32 byte; backend lưu SHA-256, so sánh constant-time.
- TTL mặc định một giờ; `SCM_SESSION_TTL_SECONDS` nhận 60–86400, đọc khi backend khởi động.
- Thiếu token trả `401`; token của hội thoại khác trả `403`; hết hạn trả `410`;
  không tìm thấy hội thoại (bao gồm sau restart) trả `404`.
- Nội dung 1–2000 ký tự sau kiểm tra; body API tối đa 16 KiB.
- Tối đa 10 phiên mới/phút/địa chỉ kết nối, 30 tin mới/phút/phiên;
  request trùng đã xử lý không tiêu thụ lượt gửi mới. `429` có `Retry-After: 60`.
- Tối đa 1000 phiên, 1000 tin/phiên (bao gồm câu trả lời thử); mỗi trang tối đa 100 tin.
- Qua Nginx, backend thấy địa chỉ proxy nên giới hạn tạo phiên được chia sẻ trong bản thử local.
  Không tin cậy header IP do khách tự gửi; phân loại IP proxy sẽ hoàn thiện khi triển khai thật.
- API dùng `Cache-Control: no-store`; trình duyệt chỉ giữ token trong sessionStorage của tab.

## Hành vi trình duyệt

Nhấn **Tạo phiên**, gửi tin và chờ polling cập nhật lịch sử. Đóng chat/ẩn trang sẽ
tạm dừng polling; mở lại sẽ đọc tiếp từ cursor hiện tại. Khi mất mạng, chu kỳ thử lại
tăng dần và tối đa 15 giây, không tạo request polling chồng nhau.

Nếu mất phản hồi sau POST, nút **Gửi lại** giữ nguyên `client_message_id` và nội dung;
backend trả cùng kết quả. Reload cùng tab phục hồi phiên nếu còn hạn. Backend/database
restart vẫn giữ phiên và tin đã lưu trong PostgreSQL. Phiên hết hạn yêu cầu tạo phiên mới.
**Phiên mới** xóa lịch sử hiển thị của phiên cũ, không xóa dữ liệu PostgreSQL.

## Phạm vi milestones

- **M1.1.09:** luồng thử REST/session/polling, câu trả lời cố định ghi rõ là phản hồi thử.
- **M1.2.07:** đã thay bộ nhớ tạm bằng PostgreSQL và migration phù hợp.
- **M2:** nối với chatbot RAG thật.
- **M6.1–M6.4:** website/widget hoàn chỉnh, xác thực nhân viên, dashboard và handoff nguyên tử.

Bản M1.2 lưu dữ liệu/chống trùng trong PostgreSQL, khóa hàng hội thoại trong transaction.
Nếu trạng thái không phải `AI_HANDLING`, không tạo phản hồi thử; `RESOLVED` từ chối tin mới.
Chưa có endpoint nghiệp vụ tiếp quản/giải quyết hội thoại hoặc dashboard nhân viên (thuộc M6).
Chỉ sử dụng dữ liệu giả lập trong giai đoạn này.
