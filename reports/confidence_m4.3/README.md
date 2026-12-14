# M4.3 — Confidence Evaluation

Nghiên cứu P0 gồm180 câu/90 nhóm, chia60 development,60 validation và60 test. Mỗi tập có40 factual cân bằng answerable/unanswerable và20 workflow. Dữ liệu giả lập; mỗi nhóm có2 biến thể và không đi qua nhiều tập. Xem [dataset manifest](dataset_manifest.json), [protocol](protocol.json), [phương pháp](../../docs/m4.3-evaluation-methodology.md).

**Đã hoàn thành6/6 công việc P0**, nghiệm thu ngày10/12/2026; dữ liệu được đo ngày09/12/2026 với anchor cố định09/12. Verifier đạt,180 case và18 lượt sensitivity được giữ đủ, selection khóa trước test.14 tests đánh giá đạt;318 tests ứng dụng từ M4.2 có source hashes còn khớp, không trình bày như được chạy lại.

| Chỉ số test, first attempt | Kết quả và mẫu số |
|---|---|
| Factual tự trả lời |6/40 =15% coverage;6/20 câu answerable được giải quyết đúng =30% |
| Lỗi trong câu factual đã trả lời |0/6 quan sát; cỡ mẫu quá nhỏ để suy ra rủi ro thực bằng0 |
| Upstream failure |15/40 factual; verification technical unknown thêm6/40 |
| Escalation precision/recall/F1 |57,1% /61,5% /59,3%, trên25 factual completed;15 upstream failures báo riêng |
| Confusion matrix, positive=needs human |TP8 /FP6 /FN5 /TN6 |
| Workflow đúng action |16/20 =80%; các phản hồi từ chối đúng nội dung nhưng sai action vẫn tính lỗi action |
| Paired weighted/cosine |17 câu có dense score; cả hai nhận3/17, không có lỗi quan sát; chưa chứng minh weighted vượt cosine |

CS có giá trị trên factual test đều bằng1,0;34/40 câu không có điểm tổng. Các gate/evidence review hiện có tính rời rạc và đã loại nhiều trường hợp trước khi có CS, nên chỉ đổi cutoff chưa giải quyết được các lỗi quan sát. Giữ policy0,85/0,65 tạm thời; không gọi đó là ngưỡng đã tối ưu hoặc xác suất đã hiệu chỉnh. Trước khi dùng kết quả để cải thiện hệ thống cần xử lý lỗi provider và lỗi router, rồi đánh giá lại với holdout mới; bộ này có thể dùng làm regression.

Runner shadow dùng engine M4.2 và cùng nguồn/model, không ghi kết quả vào hội thoại/KB. Không bỏ hard constraints để thu thập draft. First attempt là phép đo chính, giữ cả upstream failure và verification unknown; recovery báo riêng. Source correctness do Codex đối chiếu, không lấy verdict của Gemini verifier làm gold. Review gắn hashes; không phải chấm độc lập bởi chuyên gia.

Validation đã khóa ngưỡng trước test: giữ weighted0,85, cosine0,25 và strategy0,65. Weighted score đủ điều kiện tập trung ở1,0 nên chưa xác định được ranh giới risk hữu ích. Paired cosine có quá ít câu đủ điều kiện theo protocol để chọn ngưỡng mới. Đây là kết quả đánh giá ban đầu, không có nghĩa đã tối ưu hoặc calibrated. [Selection](validated/selection.json) và [sensitivity0,4/0,65/0,9](validated/strategy_summary.json) lưu toàn bộ provenance;0,9 là counterfactual evaluator-only, không cài vào policy0,85 hiện tại.

Kết quả cuối đọc tại [summary](validated/summary.json), [verification](validated/verification.json), [findings](validated/findings.json), [risk–coverage PNG](validated/risk_coverage.png), [SVG](validated/risk_coverage.svg), [plot data](validated/test_risk_coverage.json). Không xem verification passed là180 câu đều đúng; verification xác nhận đầy đủ dữ liệu, hashes, phương pháp và budgets. Lỗi provider/định tuyến và draft sai vẫn nằm trong kết quả.

So sánh weighted/cosine chỉ trên cùng cohort có dense score và cùng hard constraints. SQL/direct/missing score là N/A, không phải0. Đây là so sánh cutoff cuối của pipeline chung đã có grounding; không chứng minh hơn một cosine-only system không kiểm chứng.50% factual cases được thiết kế thiếu căn cứ, nên precision/coverage không đại diện lưu lượng thực. Các khoảng bất định nhị thức/nhóm chỉ mang tính minh họa trên tập tổng hợp có chủ đích.

[Tests](../answerability_tests_m4.3.json) ghi rõ số tests mới và318 application regression trước đó có source hashes còn khớp; không gọi318 là được chạy lại trong M4.3. [API integration](../answerability_live_m4.3.json) và [browser](../answerability_e2e_m4.3.json) kiểm runtime/persistence/unchanged policy với workflow không gọi Gemini. Các phép đo factual Gemini nằm trong study180 câu. Build/source UI và core ứng dụng không thay đổi.

Snapshot và hashes release tại [release manifest](validated/release_manifest.json), [source snapshot](validated/source_snapshot.zip), [hygiene](hygiene.json). Giữ nguyên report/snapshot M4.1/M4.2. Chưa thực hiện logistic regression, weight fitting hoặc probability calibration P1. Không tự đổi model, live thresholds, schema, corpus hay frontend/backend native deployment trong nghiên cứu này.

Toàn study ghi335 HTTP attempts:278 ở base và57 ở sensitivity;124 HTTP failures,615.669 token usage quan sát. Usage không được provider báo trên lỗi không được coi là không tính phí. Xem [provider notes](provider_notes.md) và [runtime summary](validated/runtime_summary.json). Báo cáo này đo cả các hạn chế, không phải tuyên bố180/180 câu đạt.
