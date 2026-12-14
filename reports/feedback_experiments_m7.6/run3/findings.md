# M7.6 — Chẩn đoán controlled replay

**Không phải benchmark Gemini.** Oracle cung cấp nhãn/update; câu hỏi và tóm tắt dùng template; QA/policy cố ý unavailable. Primary live vẫn chưa chạy.

Đã replay 120 hội thoại × 2 arms. Baseline có 120 terminal packets; proposed có 118, 2 script exhausted/censored.

## Các trường hợp cần rà soát

- 14 arm/turn có update bị native validator từ chối. Đây là xung đột giữa annotation và hợp đồng cập nhật, không phải HTTP provider error.
- 8 câu hỏi sau turn được gold gán stop_collection. Có phân biệt trước/sau first terminal trong JSON. Đây là regression candidates từ kịch bản, chưa phải thống kê người dùng thực.
- 124 primary arm có ít nhất một slot tóm tắt đúng nguồn nhưng không khớp gold nghiêm ngặt. Không tự coi là unfaithful; strict exact-match không thay thế semantic review.

| Case | Arm | Turn | Chẩn đoán |
|---|---|---|---|
| [FB017](controlled/FB017.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB018](controlled/FB018.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB027](controlled/FB027.json) | baseline | M1 | Update validator: `unsupported_slot_operation` |
| [FB027](controlled/FB027.json) | proposed | M1 | Update validator: `unsupported_slot_operation` |
| [FB028](controlled/FB028.json) | baseline | M1 | Update validator: `unsupported_slot_operation` |
| [FB028](controlled/FB028.json) | proposed | M1 | Update validator: `unsupported_slot_operation` |
| [FB053](controlled/FB053.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB054](controlled/FB054.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB065](controlled/FB065.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB066](controlled/FB066.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB089](controlled/FB089.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB090](controlled/FB090.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB101](controlled/FB101.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB102](controlled/FB102.json) | proposed | M3 | Update validator: `unsupported_slot_operation` |
| [FB005](controlled/FB005.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB006](controlled/FB006.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB041](controlled/FB041.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB042](controlled/FB042.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB077](controlled/FB077.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB078](controlled/FB078.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB113](controlled/FB113.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |
| [FB114](controlled/FB114.json) | proposed | M3 | Follow-up sau gold stop; after-first-terminal=True |

## Đọc so sánh đúng cohort

Giao hai arm cùng có human-handoff và không technical degradation: 70 cases / 35 scenario groups.
Trung bình handoff của baseline trên mọi ca và proposed trên tập có handoff có mẫu số khác nhau; không dùng hai số đó để tuyên bố mức cải thiện. Xem paired group-macro deltas trong summary.json.

Các chỉ số SCR/weighted structured completeness dùng khớp canonical gold nghiêm ngặt, có thể đánh giá thấp mô tả dài hơn nhưng vẫn hợp lệ. Extractive summary support chỉ kiểm nguồn, qualifier chưa xác minh, clear/correct và không thêm lời ngoài contract; không đo incident truth hoặc chất lượng diễn đạt.

Raw transcript được giữ cả hai arm. Thiếu slot cấu trúc không có nghĩa nhân viên chưa được cung cấp thông tin; Agent Additional Questions thực tế là N/A. Annotation information-gap proxy và missing-structured-field proxy được tách riêng.

First-terminal metrics không đọc đính chính tương lai. Post-handoff revision diagnostics tiếp tục đọc kịch bản để tìm vấn đề cập nhật; không dùng các lượt sau đó để thay điểm packet ban đầu.

High source-support ở controlled template/oracle là kết quả mong đợi theo thiết kế, không chứng minh Gemini extraction, classification hoặc summarization đạt điểm tương tự.

[JSON diagnostics](diagnostics.json) · [Summary đầy đủ](summary.json) · [Reference opportunity](reference.json).
