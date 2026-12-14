# M5.2 — Information Collection

Hoàn thành tám công việc M5.2: schema, extraction, missing slots, câu hỏi động, trạng thái đa lượt, đính chính, tránh hỏi lặp và giới hạn lượt. Engine mặc định `information_collection_v1`, frontend/backend chạy riêng native.

| Kiểm tra | Kết quả |
| --- | --- |
| Backend unit/native và hồi quy | 436 passed, không failure/error/skip; 383 tests cũ và 53 M5.2 |
| HTTP native | 12/12; các lượt cần extraction đều valid; kiểm tra hỏi chi nhánh, câu trả lời ngắn, sửa ngày, QA, mixed, dừng, nhân viên và khẩn cấp |
| Browser | 6/6; có nhánh hỏi chi nhánh và trả lời ngắn sau reload, tách phiên, dừng thu thập, desktop/mobile |
| Frontend | Build/lint đạt; ảnh đã mở kiểm tra |
| Benchmark đầu | 28 hội thoại/48 lượt, chia 14 development/14 test; 24 lượt extraction bị HTTP429, không retry để thay kết quả |
| Tập release mới | 10 hội thoại một lượt, 10 loại; ba extraction thành công, bảy HTTP429 dù có giãn nhịp; không ghi đè benchmark đầu |

**Giới hạn đánh giá:** Gemini API đang có lỗi quota HTTP429 không ổn định. Lượt benchmark đầu có exact match về tập slot hiện diện 75% development và 62,5% test; các con số này gồm ảnh hưởng lỗi dịch vụ và thiếu trạng thái lan sang lượt sau. Tập release mới đạt 3/10 exact match toàn tập; ba lượt dịch vụ thành công đều khớp tập slot kỳ vọng. Đây **không phải bằng chứng chất lượng đạt production**, cũng chưa đo đầy đủ độ đúng ngữ nghĩa của mọi giá trị slot. Không dùng độ chính xác slot hiện diện để khẳng định độ chính xác toàn bộ thông tin. “Pending accuracy 100%” trên tập một lượt đầy đủ phần lớn chỉ phản ánh không sinh câu hỏi khi dịch vụ thất bại, không phải 100% chất lượng thu thập.

Trong các lượt benchmark, không có câu hỏi lặp cùng slot; do nhiều lượt bị quota, không được diễn giải số câu hỏi trung bình thấp là thu thập hiệu quả. Cơ chế bốn lượt, sửa thông tin, từ chối, pause và không trộn QA đã có kiểm thử unit/native. API/browser thực tế riêng đã đi được luồng nhiều lượt; không dùng các lượt smoke sau đó để thay kết quả benchmark bị lỗi. Một cuộc gọi chẩn đoán rất ngắn trả HTTP200, chưa đủ xác định quota bị chạm theo loại giới hạn nào; không đổi key/model hoặc billing.

Bằng chứng: [tests](tests.json), [HTTP](http.json), [browser](browser.json), [frontend](frontend_checks.json), [benchmark đầu](validated/metrics.json), [rows đầu](validated/rows.jsonl), [tập release](release_holdout/metrics.json), [rows release](release_holdout/rows.jsonl), [verification](verification.json), [hygiene](hygiene.json), [desktop](desktop.png), [mobile](mobile.png).

Tập benchmark tách theo toàn bộ hội thoại, route/category dùng nhãn chuẩn để cô lập M5.2, không gọi QA cho mọi ví dụ. Cả hai lần giữ nguyên dữ liệu, manifest SHA và nguồn. Tập release đóng băng sau sửa kiểu duration/amount/booking_type và ngăn trích slot từ đoạn QA; không điều chỉnh core sau khi xem kết quả tập release. Không tính ICS hoặc tạo FeedbackCase để làm điểm hồ sơ trông đầy đủ hơn.

Qua phát triển, đã sửa bộ chuẩn hóa chưa nhận “đặt lịch trước” khi quote không chứa “đã”. Lần smoke đầu được giữ trong `http_development_first.json`; lượt sau thành công không ghi đè bằng chứng này. `development_tests.json` ghi lượt chạy tất cả test không lỗi nhưng source thay đổi trong lúc chạy; không dùng thay acceptance. Lượt acceptance cuối chạy nguồn ổn định và có hash kèm theo.

Nguồn trước M5.2 ở `source_before_m5.2.zip/.json`; nguồn benchmark đầu tại `validated/source_snapshot.zip`; nguồn release ở `release_source.zip` và `release_manifest.json`. Schema vẫn `0003_m41`, corpus và core M4/M5.1 giữ nguyên; không lưu hồ sơ `FeedbackCase`/`FeedbackSlot`. Thông tin khách vẫn chưa xác minh; trạng thái cần nhân viên không xác nhận tiếp quản thực tế.

Vận hành: [setup](../../docs/m5.2-setup.md), [checklist](../../docs/m5.2-checklist.md). M5.3 — Completeness, Policy Retrieval, Decision, Summarization và lưu hồ sơ — chưa thực hiện.
