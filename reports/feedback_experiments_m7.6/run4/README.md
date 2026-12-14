# M7.6 — Feedback Experiments

Trạng thái: **incomplete_live_benchmark**. Planned: 120 dialogues × 2 arms.

Baseline chuyển nhân viên sau khi trích thông tin đầu vào sẵn có, không hỏi bổ sung. Proposed dùng native M5.1–M5.3. Conversation/case chỉ ở bộ nhớ; không lưu database hoặc công bố phản hồi dry-run.

**Controlled regression dùng oracle nhãn/update, template summaries, QA/policy unavailable. Không coi điểm controlled là chất lượng Gemini hoặc bằng chứng đề xuất tốt hơn.**

| Mode | Arm | Terminal scored | Technically degraded | SCR micro (operational payload) | Summary clause support | Mean observed collection questions | Handoff coverage |
|---|---|---:|---:|---:|---:|---:|---:|
| controlled | baseline | 120 | 2 | 0.6243 | 1.0000 | 0.0000 | 0.5451 (n=120) |
| controlled | proposed | 118 | 0 | 0.6467 | 1.0000 | 0.3729 | 0.6964 (n=70) |
| live | baseline | 0 | 0 | N/A | N/A | N/A | N/A (n=0) |
| live | proposed | 0 | 0 | N/A | N/A | N/A | N/A (n=0) |

Agent Additional Questions thực tế: **chưa đo (N/A)**. Missing-fields proxy đếm trường có cấu trúc thiếu/sai; raw transcript có thể đã chứa thông tin. Annotation-based information gaps được báo riêng. Không suy ra số câu hỏi nhân viên hoặc quyền hỏi lại trường khách đã từ chối/rút lại. Không khẳng định giảm workload hoặc tiết kiệm hội thoại từ replay kịch bản cố định.

Live pairs attempted: **0/120**. Không gán 0 điểm chất lượng cho case chưa chạy.

First-terminal metrics dùng gold ở prefix mỗi arm thực sự đã thấy; không dùng đính chính tương lai để trừ điểm baseline. Full-script opportunity và post-handoff revisions là diagnostics riêng.

Handoff completeness là metric gold-weighted ở HUMAN_REVIEW; native ICS giữ riêng và không phải xác suất/độ đúng sự việc. Record-only controls được tách qua mẫu số handoff.

[Protocol](protocol.json), [chi tiết metric](summary.json), [controlled rows](controlled/), [reference opportunity](reference.json), [hướng dẫn](../../../docs/m7.6-setup.md).

Gemini chưa được gọi cho M7.6: known daily quota, new HTTP requests = 0. RetryInfo kế thừa: `2026-12-13T14:59:57.525084+07:00` (ước tính, không bảo đảm).
