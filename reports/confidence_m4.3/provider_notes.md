# Ghi chú provider

Các attempts của study ghi trực tiếp HTTP status/latency/usage quan sát, không lưu API key, request headers hoặc thông điệp lỗi có thể chứa thông tin nhạy cảm. Có HTTP503 ở cả generation và kiểm chứng. Đây là kết quả khả dụng của API, không phải nhãn draft sai hoặc một Confidence Score bằng0.

Tài liệu [Gemini troubleshooting](https://aistudio.google.com/docs/troubleshooting#retry-strategy) mô tả retry có giới hạn với exponential backoff/jitter cho lỗi transient như503. Bảng [API errors](https://aistudio.google.com/docs/api-errors#api-error-codes) mô tả503 là dịch vụ tạm quá tải/không sẵn sàng; khác các mã authentication/quota. Các tài liệu này không xác nhận nguyên nhân cụ thể hoặc sự cố toàn nền tảng ở thời điểm study.

Không thay model, key, budget hoặc retry policy giữa lần đo để cải thiện kết quả. First attempt vẫn là số liệu chính; giữ nguyên các failure và completed unknown. Khuyến nghị vận hành/backoff thêm là công việc tiếp theo cần đánh giá với ngân sách độ trễ/quota, không được trộn vào phép chọn threshold đang đóng băng. Usage thiếu trên HTTP failure không có nghĩa provider tính phí bằng0.
