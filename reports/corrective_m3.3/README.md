# M3.3 — Corrective Retrieval V4

Ngày 09/12/2026, Windows native, frontend/backend chạy riêng, không Docker. Engine `corrective_rag_v1` có đủ 8 thành phần: relevance, coverage, validity, conflict, refinement, retry, loop control và preliminary knowledge gap.

## Kiểm chứng triển khai

[207 backend tests](../corrective_tests_m3.3.json) đạt, không lỗi/skip và không gọi Gemini. Có PostgreSQL/Qdrant thật, source tamper/drift/expiry/approval/scope, conflict, missing-part, deadline/no-progress, transaction/idempotency và hồi quy M3.2/M3.1/V1/SCM.

Ca Qdrant native kiểm có chủ ý lượt đầu thiếu nguồn: truy vấn bổ sung tìm được chính sách đúng, merge/dedup và đánh giá lại đủ rồi dừng. Đây là fault injection có kiểm soát, không phải tỷ lệ cải thiện trên khách thật. 24 scenario IDs được đóng băng ở [labels manifest](labels_manifest.json); các acceptance scenarios không phải benchmark ngữ nghĩa độc lập chưa từng thấy.

Corpus giữ nguyên 100 structured records, 337 documents, 1.114 chunks, 1.014 dense vectors và 1.014 sparse BM25 points. Không dùng nhãn QA làm tri thức. Không có migration mới; PostgreSQL head `0002_m218`, 25 bảng. KnowledgeGap tận dụng bảng hiện có và chỉ được ghi sau request hoàn tất, không tự thay KB.

## Đánh giá chính thức

Thư mục `validated/` có 60 QA regression và 12 QA kiểm tra mục tiêu (gồm diễn đạt lại và câu lặp từ bộ trước), với [manifest phép đo](validated/manifest.json) và [source snapshot phép đo](validated/source_snapshot.zip). Không có lỗi engine cần recovery; giữ nguyên72 attempts đầu, không chọn lại câu trả lời sai.

| Chỉ số lượt đầu | Regression60 | Bộ mục tiêu12 | Tổng72 |
|---|---:|---:|---:|
| Phản hồi hợp lệ | 60/60 | 12/12 | 72/72 |
| Correctness trung bình | 1,000 | 0,958 | 0,993 |
| Faithfulness trung bình | 1,000 | 0,958 | 0,993 |
| Action đúng | 60/60 | 12/12 | 72/72 |
| Câu correctness=1 | 60 | 11 | 71 |
| Latency p50/p95 | 5,33/22,32s | 14,65/20,04s | 6,54/21,60s |

Điểm do trợ lý chấm theo rubric0/0,5/1, không phải đánh giá chuyên gia độc lập hay độ chính xác sản xuất. `CQ011` vẫn tự thêm “không tính ngày lễ” dù nguồn chỉ nói chưa mô phỏng lịch nghỉ lễ: correctness/faithfulness đều0,5. Bằng chứng đủ không bảo đảm generation luôn đúng; không gọi lại để chọn câu tốt hơn. Cùng câu hỏi ở QA035 trả đúng trong lượt khác, cho thấy biến thiên của generation.

[Summary](validated/summary.json), [reviews có rationale và hashes](validated/reviews.json), [CSV](validated/qa_scores.csv). So với M3.2 cùng60 câu regression, correctness lượt đầu trước là0,875 và sau recovery0,900; M3.3 đạt1,000 trong lượt này. Đây là so sánh mô tả trên bộ đã biết, có thay đổi prompt/SQL conditions/action và API randomness, không chứng minh riêng corrective retrieval tạo ra toàn bộ mức tăng.

## Hành vi vòng corrective và API

61 câu đủ ngay vòng đầu, 8 câu action trực tiếp không retrieval. Có3 câu chạy vòng bổ sung: QA039 tìm được nguồn phạm vi ưu đãi rồi sufficient; QA055/CQ004 cùng câu hỏi ưu đãi tháng01/2027 dừng sau2 vòng và gắn nhãn missing knowledge. Offline evaluation không ghi KnowledgeGap vào database; native/HTTP kiểm transaction riêng.

Ví dụ QA039: vòng1 thiếu `promotion_scope`; vòng2 tìm `DOC-FAQ-149` rồi trả lời đúng quy tắc chi nhánh. Trace lưu riêng source IDs/document/version theo vòng. Một ca native khác chứng minh retry dùng Qdrant thật từ nguồn thiếu có kiểm soát. Không coi mọi lần retry là cải thiện thành công.

Quan sát72 engine attempts: generation64 HTTP (62 thành công, 2 HTTP503 được adapter retry nội bộ), evaluation29 HTTP200, classification2 HTTP200. Token quan sát lần lượt180.488/134.406/492, tổng315.386; không phải hóa đơn và chưa gồm pilot/smoke/browser. Alias `gemini-flash-lite-latest`, phiên bản phản hồi `gemini-3.5-flash-lite`. Các API evaluation thêm chi phí và latency; p50 chung có cả SQL và direct actions, không đại diện riêng câu chính sách.

## Patch ngày và khả năng tái hiện

Sau lượt đo phát hiện regex tháng có thể nhận phần MM/YYYY bên trong DD/MM/YYYY. Bản phát hành chỉ đổi một regex, thêm kiểm thử ngày20/12/2026 và ưu đãi PRO006 đã hết hạn ngày15/12. [Chứng minh tương đương72 input đã đo](validated/date_patch_compatibility.json) xác nhận nhánh parser của các câu đã đo không đổi và toàn bộ code khác giữ nguyên. [Release manifest](validated/release_manifest.json), [release source/tests snapshot](validated/release_source_snapshot.zip) phản ánh đúng mã bàn giao; không ghi đè snapshot phép đo gốc hoặc mô tả patch như một benchmark mới.

MM/YYYY hiện neo vào ngày đầu tháng, chưa phải truy vấn khoảng ngày tổng quát. Vì vậy không suy ra đầy đủ mọi chương trình trong cả tháng từ một ngày neo; knowledge gaps chỉ là đề nghị con người kiểm tra, không tự cập nhật KB. Dùng run-dir mới để chạy lại mã phát hành; xem methodology.

Pilot riêng `pilot/` đã chạy 6 dev cases nhưng không dùng làm báo cáo phát hành: guard deadline được chỉnh trong giai đoạn pilot và kiểm identity cuối lượt từ chối công bố. Toàn bộ attempts và status giữ nguyên. Không gộp pilot với validated.

## Chạy ứng dụng thật

[HTTP smoke](../corrective_smoke_m3.3.json) đạt10/10 ca: SQL, follow-up, compound, ưu đãi đủ điều kiện, semantic policy có cross-encoder thật, future-month retry/stop/gap, refund/human/out-of-scope/clarification. Kiểm cả idempotency, polling, source403 giữa phiên và đúng1 KnowledgeGap cho run hoàn tất. Ca6 gặp một HTTP503 evaluator, thử lại cùng client ID rồi thành công; lỗi kỹ thuật ban đầu không tạo gap.

Frontend build/lint đạt. [Browser7/7 đạt](../corrective_e2e_m3.3.json), không lỗi JavaScript, có reload/nguồn mở xem, session isolation và mobile không tràn ngang. [Lịch sử chạy browser](../corrective_browser_attempts_m3.3.json) giữ cả lượt đầu bị từ chối kết nối do Vite chưa chạy và lượt kiểm tra chờ nhầm empty-state heading sau reload; đã sửa test và kiểm lại đủ7 nhóm. Không đổi UI để né kiểm tra. Ảnh desktop/mobile ở `frontend/test-results/corrective-desktop.png` và `corrective-mobile.png` (Git ignored).

[Verification cuối đạt](validated/verification.json): hash snapshot phép đo/release, patch ngày, model, corpus/index ownership/weights, schema25 bảng, zero test namespaces, gap idempotency và health. [Hygiene check](hygiene.json) kiểm configured keys/database URLs, report credentials và liên kết tài liệu; không in secret values. Backend8000/frontend5173 đang chạy riêng, không Docker.

## Ngân sách và giới hạn

Tối đa 2 vòng retrieval, 40 giây cooperative giữa các stage; tổng8 cặp/20s rerank, tối đa1 HTTP evaluator mỗi vòng/2 tổng, timeout8s hoặc thời gian còn lại. Không-progress dừng trước call evaluator lần hai. Nguồn đủ không tìm lại; kênh lỗi/timeout/missing slot/context overflow không được ghi nhầm thành KB thiếu.

Gemini evaluator trả schema và citation theo từng requirement. SQL chính xác có thể được kiểm bằng quy tắc; chính sách/mô tả dùng semantic evaluation khi cần. Nhãn sufficient/insufficient/conflict không phải Confidence Score. Evaluator vẫn có thể sai; schema/citation checks không thay đánh giá ngữ nghĩa độc lập.

Điều kiện ưu đãi SQL được giữ kèm citation trong câu trả lời để tránh bỏ điều kiện đã truy xuất. Chưa có bộ grounding tổng quát, confidence calibration hoặc Decision Engine M4. Handoff hiện là action nhờ nhân viên kiểm tra, chưa có thao tác tiếp quản thật.

[Setup](../../docs/m3.3-setup.md), [checklist](../../docs/m3.3-checklist.md), [phương pháp/rubric](../../docs/m3.3-evaluation-methodology.md). QA nhỏ, giả lập, do trợ lý chấm; không khẳng định chất lượng sản xuất hoặc SLA. Các snapshot/số đo M2.3, M3.1 và M3.2 được giữ để đối chiếu.
