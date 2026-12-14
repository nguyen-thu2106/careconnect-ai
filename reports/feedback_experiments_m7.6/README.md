# M7.6 — Feedback Experiments

Lượt hiện tại: **[run5](run5/README.md)**, protocol m76-v5.
**Công cụ và controlled replay đã chạy; live benchmark chưa chạy vì quota Gemini.**

Các số bên dưới là snapshot controlled lúc bàn giao. Sau khi chạy controller,
xem [tiến độ live tự cập nhật](run5/README.md) và summary của run5.

- 120 hội thoại × baseline/proposed = **240 controlled replay arms**.
- Baseline: 120 terminal packets; proposed: 118 terminal, 2 script-exhausted/censored.
- **28 tests đạt**. Không tạo hồ sơ/hội thoại trong database, không thay backend,
  prompt hoặc policy production, không dùng Docker.
- Primary live: **0/120 pairs, 0 HTTP requests mới**. Không dùng controlled oracle /
  template scores để tuyên bố chất lượng Gemini hoặc phương án thắng.
- Agent Additional Questions thực tế: **chưa đo**. Có proxy trường cấu trúc thiếu
  và annotation information gaps riêng; raw transcript có thể đã chứa dữ kiện.

![Controlled and live coverage](run5/coverage.png)

[Chẩn đoán controlled replay](run5/findings.md) có 14 update-contract rejections
trên toàn bộ traces, gồm secondary revisions (chỉ 2 ở baseline first packets), cùng
8 câu hỏi sau turn có gold stop cần rà soát. Đây là regression candidates, không
phải lỗi Gemini được quan sát hoặc kết luận lỗi thuộc phòng khám.

Mẫu số handoff khác nhau giữa các arm nên không so hai mean riêng để tuyên bố
cải thiện. Giao cả hai arm cùng handoff, không technical degradation: 70 cases /
35 groups; xem group-macro contrasts trong [summary](run5/summary.json). Ngay cả
contrast này cũng là controlled replay, không phải bằng chứng giảm workload thực.

Run1 được giữ làm lịch sử authoring: scorer cũ nhầm strict-gold text equality với
source faithfulness. Run2 sửa metric; các bản sau harden adapter lỗi/misroute trước
mọi live request, không sửa nhãn hoặc native pipeline.
[Revision](run5/metric_revision.json) và [hashes các bản authoring](run5/prior_authoring_runs_sha256.json)
ghi lại lịch sử. Không gộp điểm của các phiên bản metric khác nhau.

Quota Gemini kế thừa từ M7.4: 500 requests/ngày/model/project; RetryInfo ước tính
khoảng **15:00 ngày 13/12/2026, giờ Việt Nam**. Không tự thử lại khi quota còn bị
chặn. Chưa đánh dấu hoàn tất M7.6.

[Cách chạy tiếp và phương pháp](../../docs/m7.6-setup.md) ·
[Checklist](../../docs/m7.6-checklist.md) ·
[Gate provider](run5/provider_gate.json) · [Kết quả kiểm chứng](run5/verification.json).
