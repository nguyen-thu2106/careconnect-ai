# Quan sát định tính — M7.4 run3

Đây là quan sát development, chưa phải kết luận kiến trúc thắng và không dùng để
điều chỉnh pipeline trong lượt đo đang khóa.

## QA004: hỏi giá niêm yết, có nhắc loại trừ ưu đãi

Câu hỏi: “Tôi dự trù riêng tiền Tư vấn nội tổng quát ở Bắc An; mức niêm yết hiện
hành là bao nhiêu, chưa tính ưu đãi?”

Gold của dữ liệu giả lập: `PRI004`, giá niêm yết 240.000 đồng. Không phải giao dịch,
báo giá hoặc thông tin của phòng khám thực tế.

| Variant | Quan sát first attempt |
|---|---|
| V1 | Hoàn tất; trả giá 240.000 đồng và citation S5. |
| V2 | Hoàn tất; trả giá 240.000 đồng và citation S3; nhắc nhân viên xác nhận ưu đãi/phát sinh. |
| V3 | `invalid_gemini_response`; interpreted intent PROMOTION, strategy HYBRID, service_id null. |
| V4 | Cùng intent PROMOTION và service_id null; kết thúc với `invalid_gemini_response`. |
| V5 | Cùng intent PROMOTION và service_id null; kết thúc với `invalid_gemini_response`. |

Context V3–V5 có SQL `REC-PRO003`, `REC-PRO005` và các nguồn văn bản liên quan,
không có record giá SQL `REC-PRI004`. Các nguồn văn bản vẫn có giá được hỏi;
không kết luận context hoàn toàn thiếu giá. Planner đã hướng yêu cầu sang ưu đãi
dù câu hỏi yêu cầu giá niêm yết và nói rõ chưa tính ưu đãi.

Chỉ xác nhận được hướng định tuyến và mã lỗi cuối. Runner cũ không lưu raw HTTP
response body của generation thất bại nên chưa xác định được chính xác trường
nào khiến validator từ chối; không khẳng định định tuyến là nguyên nhân duy nhất.
Không sửa code hoặc chạy lại case để thay first attempt trong bảng chính.

Bằng chứng: [V1](cases/QA004/V1.json), [V2](cases/QA004/V2.json),
[V3](cases/QA004/V3.json), [V4](cases/QA004/V4.json), [V5](cases/QA004/V5.json).
Gold nằm trong `evaluation/m7.2/v1/qa.json`, ID QA004.

## Chất lượng và lỗi vận hành

HTTP 503/timeout là lỗi provider; `invalid_gemini_response` là output bị validator
từ chối và có thể xuất hiện dù HTTP thành công. Completed fallback có request
provider lỗi cũng cần đọc là kết quả bị ảnh hưởng bởi dịch vụ, không tự coi là
thiếu kiến thức. Mỗi case giữ HTTP journal và nguồn/context thực tế để phân biệt.

Pilot 60 attempts có 53 completed outputs và 7 errors. Hậu kiểm hợp lệ hiện có
43/53 outputs; QA221 thiếu witness và QA281 có error_quote không nguyên văn ở
các review chưa hợp lệ. Raw reviews được giữ nguyên, không tự sửa điểm hoặc
trích dẫn bằng suy luận. Review retry nhận lần đầu qua cùng bộ kiểm tra, không
chọn theo điểm cao/thấp. Xem `judge_retry_policy.json` và `review_transport_history`.
