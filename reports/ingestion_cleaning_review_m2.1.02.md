# M2.1.02 — Mẫu trước và sau Data Cleaning

Các mẫu dưới đây lấy từ lần chạy thực tế trên bộ M1.3; dùng JSON string để nhìn thấy rõ `\n`, `\t` và khoảng trắng. Giá trị trong dấu ngoặc kép là nội dung, không phải chỉ dẫn thực thi.

Kết quả: 242 nguồn, 337 block, 100 bản ghi CSV giữ nguyên; 0 lỗi. Chỉ bỏ dòng trống ngoài cùng/terminal separator trong Markdown của corpus hiện tại.

## CSV-BRANCHES

Nguồn: `structured_data/branches.csv`; vị trí: `{"record_number": 1, "physical_line_end": 2}`.

Trước:

```json
"{\"branch_id\": \"BR001\", \"name\": \"Trung Tâm\", \"address\": \"Lô mô phỏng A1, khu Trung Tâm, thành phố giả lập An Minh\", \"phone\": \"\"}"
```

Sau:

```json
"{\"branch_id\": \"BR001\", \"name\": \"Trung Tâm\", \"address\": \"Lô mô phỏng A1, khu Trung Tâm, thành phố giả lập An Minh\", \"phone\": \"\"}"
```

## CSV-SERVICE_PRICES

Nguồn: `structured_data/service_prices.csv`; vị trí: `{"record_number": 1, "physical_line_end": 2}`.

Trước:

```json
"{\"price_id\": \"PRI001\", \"service_id\": \"SVC001\", \"branch_id\": \"BR001\", \"price\": \"180000\", \"currency\": \"VND\", \"effective_from\": \"2026-12-01\", \"effective_to\": \"\"}"
```

Sau:

```json
"{\"price_id\": \"PRI001\", \"service_id\": \"SVC001\", \"branch_id\": \"BR001\", \"price\": \"180000\", \"currency\": \"VND\", \"effective_from\": \"2026-12-01\", \"effective_to\": \"\"}"
```

## DOC-POL-001

Nguồn: `knowledge_base/policies/pol001.md`; vị trí: `{"line_start": 19, "line_end": 42}`.

Trước:

```json
"\n# Đặt lịch\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.\n\n## Phạm vi\n\nYêu cầu đặt lịch cho toàn bộ dịch vụ và chi nhánh trong danh mục. Chính sách chỉ áp dụng trong bộ dữ liệu giả lập, từ ngày 01/12/2026.\n\n## confirmation — Gửi yêu cầu qua chat có nghĩa là lịch đã được xác nhận chưa?\n\nChưa. Chat hoặc email chỉ ghi nhận yêu cầu. Lịch chỉ được xác nhận khi nhân viên gửi mã hẹn, chi nhánh, dịch vụ và thời gian cụ thể; không suy ra xác nhận từ phản hồi tự động.\n\n## required_fields — Tôi cần cung cấp gì để nhờ đặt lịch?\n\nCung cấp tên gọi, dịch vụ, chi nhánh và thời gian mong muốn. Kênh liên hệ bổ sung là tự nguyện khi cần trao đổi ngoài phiên chat. Không yêu cầu ảnh giấy tờ hoặc bệnh án để ghi nhận yêu cầu hành chính.\n\n## channels — CareConnect Clinic nhận yêu cầu đặt lịch bằng cách nào?\n\nDùng cửa sổ chat hoặc email chi nhánh trên tên miền careconnect.example. Đây là kênh mô phỏng, không gửi được yêu cầu khám thật; không có số điện thoại hay tài khoản mạng xã hội đặt lịch trong bộ dữ liệu.\n\n## Truy vết xử lý\n\nKhi chuyển nhân viên, giữ nội dung khách đã cung cấp, thông tin còn thiếu và lý do chuyển. Không ghi thông tin chưa được xác minh thành kết luận thực tế.\n"
```

Sau:

```json
"# Đặt lịch\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.\n\n## Phạm vi\n\nYêu cầu đặt lịch cho toàn bộ dịch vụ và chi nhánh trong danh mục. Chính sách chỉ áp dụng trong bộ dữ liệu giả lập, từ ngày 01/12/2026.\n\n## confirmation — Gửi yêu cầu qua chat có nghĩa là lịch đã được xác nhận chưa?\n\nChưa. Chat hoặc email chỉ ghi nhận yêu cầu. Lịch chỉ được xác nhận khi nhân viên gửi mã hẹn, chi nhánh, dịch vụ và thời gian cụ thể; không suy ra xác nhận từ phản hồi tự động.\n\n## required_fields — Tôi cần cung cấp gì để nhờ đặt lịch?\n\nCung cấp tên gọi, dịch vụ, chi nhánh và thời gian mong muốn. Kênh liên hệ bổ sung là tự nguyện khi cần trao đổi ngoài phiên chat. Không yêu cầu ảnh giấy tờ hoặc bệnh án để ghi nhận yêu cầu hành chính.\n\n## channels — CareConnect Clinic nhận yêu cầu đặt lịch bằng cách nào?\n\nDùng cửa sổ chat hoặc email chi nhánh trên tên miền careconnect.example. Đây là kênh mô phỏng, không gửi được yêu cầu khám thật; không có số điện thoại hay tài khoản mạng xã hội đặt lịch trong bộ dữ liệu.\n\n## Truy vết xử lý\n\nKhi chuyển nhân viên, giữ nội dung khách đã cung cấp, thông tin còn thiếu và lý do chuyển. Không ghi thông tin chưa được xác minh thành kết luận thực tế."
```

## DOC-SVC001

Nguồn: `knowledge_base/services/svc001.md`; vị trí: `{"line_start": 41, "line_end": 65}`.

Trước:

```json
"\n# Khám tổng quát ban đầu\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.\n\n## Dịch vụ\n\nBuổi tiếp nhận nhu cầu và trao đổi thông tin sức khỏe tổng quát theo lịch hẹn. Thời lượng dự kiến: 30 phút. Trao đổi trong buổi hẹn; thông tin phát sinh được nhân viên xác nhận.\n\n## Bảng giá có hiệu lực\n\nGiá theo VND, áp dụng từ 01/12/2026; không mặc định mọi dịch vụ đều có ở mọi chi nhánh.\n\n| Mã giá | Chi nhánh | Giá |\n| --- | --- | --- |\n| PRI001 | Trung Tâm | 180.000 đồng |\n| PRI002 | Ven Sông | 190.000 đồng |\n\n## Đặt lịch và thông tin phát sinh\n\nYêu cầu gửi qua chat/email chưa phải lịch đã xác nhận. Mức giá áp dụng cho đúng dịch vụ trong danh mục; dịch vụ ngoài gói hoặc phát sinh phải được nhân viên báo và xác nhận riêng.\n\n## Phạm vi hỗ trợ\n\nChatbot không đưa ra chỉ định, hướng dẫn chuẩn bị chuyên môn, chẩn đoán hoặc diễn giải kết quả cá nhân. Khi cần thông tin chuyên môn, nhờ nhân viên phù hợp xác nhận.\n"
```

Sau:

```json
"# Khám tổng quát ban đầu\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.\n\n## Dịch vụ\n\nBuổi tiếp nhận nhu cầu và trao đổi thông tin sức khỏe tổng quát theo lịch hẹn. Thời lượng dự kiến: 30 phút. Trao đổi trong buổi hẹn; thông tin phát sinh được nhân viên xác nhận.\n\n## Bảng giá có hiệu lực\n\nGiá theo VND, áp dụng từ 01/12/2026; không mặc định mọi dịch vụ đều có ở mọi chi nhánh.\n\n| Mã giá | Chi nhánh | Giá |\n| --- | --- | --- |\n| PRI001 | Trung Tâm | 180.000 đồng |\n| PRI002 | Ven Sông | 190.000 đồng |\n\n## Đặt lịch và thông tin phát sinh\n\nYêu cầu gửi qua chat/email chưa phải lịch đã xác nhận. Mức giá áp dụng cho đúng dịch vụ trong danh mục; dịch vụ ngoài gói hoặc phát sinh phải được nhân viên báo và xác nhận riêng.\n\n## Phạm vi hỗ trợ\n\nChatbot không đưa ra chỉ định, hướng dẫn chuẩn bị chuyên môn, chẩn đoán hoặc diễn giải kết quả cá nhân. Khi cần thông tin chuyên môn, nhờ nhân viên phù hợp xác nhận."
```

Không đổi giá, giờ, điều kiện, danh sách, heading, bảng hoặc thông báo dữ liệu giả lập. Không Unicode normalization/PyVi, embedding hoặc ghi database ở bước này.
