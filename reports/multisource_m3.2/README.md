# M3.2 — Multi-source Retrieval

Ngày 09/12/2026, Windows native, frontend/backend chạy riêng. Engine `multisource_rag_v1` gồm SQL, BM25, metadata filtering, hybrid retrieval, RRF, cross-encoder và evidence aggregation.

## Bằng chứng triển khai

- [138 kiểm thử backend](../multisource_tests_m3.2.json): unit, orchestration, PostgreSQL/Qdrant thật, transport và engine cũ; không gọi Gemini, không skip.
- [Model và SHA-256](../reranker_setup_m3.2.json), [pilot CPU thật](../reranker_pilot_m3.2.json): BGE reranker v2 m3 pinned revision, CPU int8 Linear. Pilot 4 cặp khoảng 3,9s; worker RSS quan sát khoảng 2.471 MiB. `load_ms` chỉ là pha nạp/lượng tử hóa, không bao gồm Python imports.
- Corpus giữ 100 structured records, 337 documents, 1.114 chunks, 1.014 dense vectors. Sparse BM25 riêng có 1.014 points; không đổi dense collection hoặc nhãn đánh giá. PostgreSQL head `0002_m218`, 25 bảng.

## Đánh giá phiên bản hiện tại

Kết quả ghi vào `validated/`, cấu hình đã cố định: BKAI 768D, BM25 PyVi, RRF k=60, rerank 8 cặp/lượt, context 5 text documents, SQL ưu tiên, không quá 12 nguồn/12.000 ký tự.

| Retrieval lượt đầu | Bộ M3.2 mới | Bộ M1.3 hồi quy |
|---|---:|---:|
| Tổng câu | 24 | 40 |
| Câu có nhãn document | 14 | 29 |
| Recall@1 | 0,571 | 0,172 |
| Recall@3 | 1,000 | 0,828 |
| Recall@5 | 1,000 | 0,828 |
| MRR@5 | 0,857 | 0,443 |
| Recall@5 trước rerank, RRF ablation | 0,821 | 0,690 |
| Câu có nhãn SQL | 18 | 11 |
| SQL context coverage | 1,000 | 1,000 |
| Latency p50 / p95 | 10,83 / 17,32 giây | 12,74 / 18,86 giây |
| Lỗi thực thi | 0 | 1 Gemini classification |

Đếm cả lỗi bằng 0 khi có nhãn. Reranker thực thi ở 15 câu con bộ mới và 29 câu con hồi quy. Các trace `no_candidates_or_budget` gồm kênh chỉ SQL không cần rerank, không đồng nghĩa model bị lỗi. Đây là phép đo warmed engine trực tiếp, chưa gồm HTTP/persistence. Startup QA riêng quan sát BKAI 8,32s, reranker worker tổng 20,04s (gồm imports); không nằm trong latency case.

QA lượt đầu có 58/60 phản hồi được chấp nhận, 47/60 câu đạt correctness=1. Correctness trung bình **0,875/1**, faithfulness **0,991/1 trên 58 câu có phản hồi**, action accuracy **56/60**. Latency các phản hồi thành công p50/p95 = **10,55/19,80 giây**, gồm cả các action trực tiếp không gọi model. Hai lượt lỗi gồm một lỗi Gemini unavailable sau hai HTTP 503 và một phản hồi không qua validation. Lượt đầu là kết quả chính; recovery kỹ thuật lưu riêng, không thay tệp thất bại.

Điểm do trợ lý chấm theo rubric M2.3, có rationale và hash answer/context. Các lỗi nội dung gồm: bỏ điều kiện ưu đãi; câu so sánh chi nhánh trả lời chưa dứt khoát; handoff chung chung thiếu lý do; action `ANSWER` cho ưu đãi tương lai/mâu thuẫn hoàn tiền; một câu tự thêm quy tắc ngày lễ. Không retry các câu sai nội dung để chọn đáp án tốt hơn.

Nguồn kiểm tra: [manifest](validated/manifest.json), [source snapshot](validated/source_snapshot.zip), [summary](validated/summary.json), [reviews](validated/reviews.json), [bảng điểm QA](validated/qa_scores.csv).

Recovery chỉ chạy một lần cho 2 QA lỗi kỹ thuật và 1 retrieval lỗi phân loại; cả ba có phản hồi thành công. Sau recovery QA có 60/60 phản hồi, 48 câu correctness=1, correctness trung bình **0,900**, faithfulness **0,992**, action accuracy **58/60**. QA045 vẫn thiếu điều kiện ưu đãi nên chỉ đạt 0,5, không retry tiếp. Retrieval hồi quy sau recovery Recall@5=0,862, MRR@5=0,477; bộ mới không cần recovery.

62 engine attempts QA ghi nhận 68 HTTP generation attempts: 56 HTTP 200 và 12 HTTP 503 (bao gồm retry nội bộ). Model alias cấu hình `gemini-flash-lite-latest`, phiên bản phản hồi quan sát `gemini-3.5-flash-lite`. Tổng token generation quan sát 154.822; semantic usage quan sát riêng 249 token, có thể thiếu các lỗi gọi và không phải ước tính hóa đơn. Các cuộc gọi pilot/smoke/browser không nằm trong tổng QA này.

## Chạy ứng dụng thật

[HTTP smoke](../multisource_smoke_m3.2.json) đạt **8/8**: giá SQL, follow-up đổi branch, câu ghép SQL, ưu đãi SQL+dense+BM25, chính sách dense+BM25 có rerank thật, handoff, out-of-scope và phiên khác hỏi lại. Kiểm cả idempotency, polling và nguồn phiên khác trả 403. Không có lỗi HTTP cần retry trong smoke này.

Ưu đãi đầu dùng RRF với lý do `warming`; ca chính sách sau đó thực sự chấm 8 cặp bằng cross-encoder (~7,56s inference). Tổng ca chính sách HTTP ~36,78s cho thấy số đo engine warmed không phải SLA chat; có cả hiểu câu hỏi và generation. Worker ready CPU int8, RSS ~2,47 GiB.

[Browser thật](../multisource_e2e_m3.2.json) đạt **7/7** nhóm, không lỗi JavaScript: SQL price, follow-up sau reload, hybrid parent evidence mở xem, handoff, hai tab tách phiên, nguồn/action lưu bền và mobile không tràn ngang. Frontend build/lint đạt. Ảnh kiểm tra ở `frontend/test-results/multisource-desktop.png` và `multisource-mobile.png` (Git ignored).

[Kiểm chứng cuối cùng đạt](validated/verification.json): `scripts/verify_multisource.py` đã đối chiếu source snapshot, nhãn/corpus, model SHA, ownership/weights sparse index, bộ kiểm thử và các báo cáo; không gọi Gemini hoặc sửa corpus. Không còn namespace test. [Hygiene check](hygiene.json) không thấy configured key trong mã nguồn/build/báo cáo hoặc snapshot và không có liên kết local bị thiếu. Backend 8000/frontend 5173 chạy riêng, không Docker.

## Các phiên bản được giữ lại

Thư mục gốc chứa pilot 12 cặp, dừng sau đo CPU dev. `release/` là lượt thử đầu, có lỗi Gemini 503/timeout và lỗi phân loại cụm “lịch mô phỏng”. `final/` là lượt trung gian dừng trong quá trình sửa. Các lượt này **không được gộp** vào số đo phiên bản `validated/`.

Sau sửa lỗi từ dev/regression, 138 tests đạt rồi mới bắt đầu `validated/`. Nhãn mới 12 dev/12 test giữ nguyên; các lượt lặp không phải holdout mới độc lập. [Phương pháp/rubric](../../docs/m3.2-evaluation-methodology.md) giải thích mẫu số, giới hạn so sánh baseline và chấm định tính.

## Vận hành và giới hạn

Xem [setup](../../docs/m3.2-setup.md), [checklist 7 mục](../../docs/m3.2-checklist.md). Giá/giờ SQL không nạp model. Text đầu tiên có thể dùng RRF khi worker đang nạp. Cross-encoder tối đa 8 cặp/20s/lượt; timeout/busy dùng RRF và ghi lý do. Không coi điểm reranker là confidence.

Đây là corpus hành chính giả lập và bộ đánh giá nhỏ; điểm do trợ lý chấm không thay đánh giá chuyên gia độc lập. Gemini còn có thể bỏ điều kiện ưu đãi hoặc chọn action chưa phù hợp dù context đã đủ. M3.3 đánh giá đủ bằng chứng/xung đột/corrective retrieval chưa thực hiện. Handoff hiện chưa chuyển tới nhân viên thật.

M2.3 và M3.1 có source snapshot/verification riêng, giữ nguyên số đo lịch sử; verification của các phiên bản đó không phải đánh giá chất lượng M3.2.
