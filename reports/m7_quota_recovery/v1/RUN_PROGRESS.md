# M7 — checkpoint đợt chạy tiết kiệm quota

Cập nhật ngày 14/12/2026, giờ Việt Nam. **Job đã dừng an toàn do lỗi provider, M7 chưa hoàn tất.** Không còn worker Gemini của đợt này chạy nền.

## Kết quả thực tế

| Phần | Đã thực hiện | Còn thiếu |
|---|---|---|
| M7.4 RAG | Development: 30 câu × 5 kiến trúc = 150/150 output hoàn tất xử lý; 95/150 output có hậu kiểm hợp lệ | Hậu kiểm 11 câu development; tạo và hậu kiểm 30 câu validation/test × 5 kiến trúc |
| M7.5 Confidence | Thu 19 bản nháp từ 30 ca development; tái sử dụng 15 nhãn khớp chính xác từ M7.4; có 19 weighted score, 6 cosine và 6 reranker score | LLM self-estimate, nhãn còn thiếu, validation/test và so sánh đủ bốn phương pháp |
| M7.6 Feedback | 40/40 cặp kiểm thử controlled; 1/40 cặp Gemini live từ pilot | 39 cặp live; quan sát nhân viên thực tế vẫn N/A |

11/30 ca development M7.5 không có bản nháp trả lời. Trong 19 bản nháp, 13 ca structured/SQL không có cosine/reranker văn bản áp dụng; không điền 0 thay cho N/A. Chưa có ca đủ cả bốn phương pháp, chưa fit logistic, chọn ngưỡng hay mở test. Số output hoàn tất xử lý không phải số câu trả lời đúng.

Đây là nghiên cứu bổ sung thu gọn: 60 QA và 40 hội thoại, giữ nguyên nhóm và split. Các run đầy đủ M7.4 run3, M7.5 run2, M7.6 run5 vẫn nguyên vẹn và không được đánh dấu hoàn thành bằng kết quả mẫu nhỏ.

## Quota và lý do dừng

- Ngày quota Pacific: 13/12/2026, dù Việt Nam đã sang 14/12.
- 215/300 request trong ngân sách nội bộ: **204 HTTP 200, 11 HTTP 503, 0 HTTP 429**. Còn 85 request theo grant hiện tại; chưa dùng hết ngân sách.
- Cùng operation `m74/review_http/QA223:attempt-0` nhận ba HTTP 503. Supervisor dừng tại giới hạn phục hồi đã đặt, không tiếp tục gửi vô hạn.
- 5 request trên cửa sổ 65 giây, cách nhau ít nhất 12 giây; dự phòng token đầu vào 100.000/cửa sổ; trần 300/ngày và giữ 100 RPD dự phòng. Chưa biết usage ngày mới thì không mở HTTP.
- AI Studio Usage trước khi chạy hiển thị 4 request trong cửa sổ một ngày bao phủ ngày quota hiện tại; dùng 4 làm cận trên bảo thủ. Ảnh 497/500 trước đó là mức đỉnh 28 ngày.

Không tự chạy lại supervisor chỉ vì cooldown hết hoặc ledger trở về `ready`: đó là trạng thái quota, không phải bằng chứng sự cố đã hết. Việc mở lại cần một phiên xử lý sự cố có ghi nhận giới hạn retry mới; không xóa lịch sử cũ. Không đổi key/model/project hoặc billing để né giới hạn.

## Tiết kiệm và kiểm tra

12 phản hồi review dạng mảng đã được chuẩn hóa bằng công cụ có sẵn, kiểm tra binding/ID/trích dẫn và giữ raw JSON, không thêm HTTP. 15 nhãn M7.5 được tái sử dụng theo quy tắc có sẵn sau khi kiểm tra hash bản nháp, câu trả lời/action/source IDs và binding review; tiết kiệm 15 lượt judge riêng. Không chọn ca tái sử dụng dựa trên điểm; nhãn critical của câu sai sẽ giữ unknown khi chưa có bằng chứng.

19 kiểm thử quota/recovery, 6 kiểm thử supervisor và 82 kiểm thử hồi quy offline đã đạt. Kiểm tra lại 5.652 tệp được bảo vệ: không có thay đổi; protocol đóng băng vẫn hợp lệ. Khóa worker đã được kiểm tra sau khi dừng. `.env`, cấu hình production, corpus và báo cáo gốc vẫn nguyên vẹn.

Các kết quả cuối sau recovery phản ánh khả năng hoàn tất sau nhiều lần thử; không phải first-attempt availability. Thời gian chờ quota được tách khỏi đồng hồ thuật toán; thời gian HTTP và wall time lưu riêng, không dùng như SLA trực tiếp hoặc so latency với run cũ. Judge cùng họ Gemini không phải người đánh giá độc lập. Bộ test tổng hợp đã từng được dùng trước đây, không phải holdout mới hoàn toàn.

## Thứ tự tiếp tục

1. Xử lý sự cố 503 của QA223 và ghi nhận phiên recovery kế tiếp; giữ nguyên tập mẫu, nguồn, rubric và lịch sử HTTP.
2. Hoàn tất hậu kiểm development, tái sử dụng thêm nhãn chính xác nếu đủ điều kiện; chạy self-estimate và judge còn thiếu của M7.5.
3. Hoàn tất feedback live development; thực hiện validation của cả ba phần.
4. Khóa selection trước khi mở test, hoàn tất test và tổng hợp với denominator/availability rõ ràng.
5. Qua ngày quota mới phải xác nhận lại usage thực tế. Quan sát nhân viên chỉ được bổ sung bằng thử nghiệm thực, không thay bằng proxy.

Đối chiếu: [checkpoint](execution_checkpoint.json), [quota/status](status.json), [supervisor](supervisor_state.json), [normalization](review_normalization_batch_1.json), [nhãn tái sử dụng](exact_review_reuse_result.json), [hướng dẫn](../../../docs/m7-quota-recovery.md).
