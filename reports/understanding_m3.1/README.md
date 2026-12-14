# M3.1 — Kết quả Query Understanding

**Hoàn thành ngày 09/12/2026, đủ 5 mục M3.1.01–05.** Chat mặc định đã có intent, lịch sử đúng phiên, viết lại câu hỏi nối tiếp, tách câu hỏi và chọn chiến lược. Giữ nguyên BKAI/Gemini/corpus; không có Docker hoặc migration mới.

## Bằng chứng thực thi

| Kiểm tra | Kết quả |
| --- | --- |
| Backend | **80/80 tests đạt**, 0 lỗi, 0 skip. 19 planner/semantic/context + 8 engine + 16 native adaptive + 9 native baseline + 11 generation + 17 SCM. |
| Bộ query-plan | **30 tình huống / 36 lượt đạt**. Dev: 18 tình huống, 22/22 lượt; test: 12 tình huống, 14/14 lượt. Strategy/action và các trường entity/subquery được yêu cầu đều khớp nhãn. |
| HTTP thật | **10 ca đạt**, gửi lại cùng ID phát lại cùng run, polling và nguồn bị chặn khi dùng token phiên khác. |
| Trình duyệt thật | **6 nhóm đạt**, không có browser error, có ảnh desktop/mobile đã xem. |
| Frontend | Build và lint đạt. |
| Dữ liệu | Giữ 100 records / 337 documents / 1.114 chunks / 1.014 dense points, không re-index; head 0002_m218, 25 bảng. |

Các con số query-plan chỉ áp dụng cho bộ nhỏ đã biên soạn. Test được giữ nhãn nhưng đã chạy lại sau sửa lỗi live để kiểm tương thích; không phải một holdout mới độc lập và không chứng minh độ chính xác thực tế 100%. Bộ này không cần gọi Gemini vì rules xử lý đủ 36 lượt. Semantic classifier có một ca gọi thật riêng, chưa có benchmark độ chính xác classifier trên tập lớn.

## Các ca HTTP thật

| Câu/lượt | Hành vi quan sát |
| --- | --- |
| Giá khám tổng quát tại Trung Tâm | 180.000 đồng, source SQL hiện hành. |
| “Còn ở Ven Sông?” | Kế thừa SVC001, đổi BR002, trả 190.000 đồng. |
| “Không phải Ven Sông, đổi sang Trung Tâm…” | Chọn BR001, trả 180.000 đồng; không tách nhầm hai chi nhánh. |
| Giá và giờ Chủ nhật tại Trung Tâm | Hai subqueries, một lần sinh đáp án, có bằng chứng giá và HOURS-BR001-6. |
| Yêu cầu gặp người hỗ trợ | HUMAN_HANDOFF trực tiếp; không gọi generation và không xác nhận đã có nhân viên tiếp quản. |
| Yêu cầu kê thuốc riêng | OUT_OF_SCOPE trực tiếp; không sinh tư vấn điều trị. |
| Phiên mới chỉ hỏi “Giá bao nhiêu?” | ASK_FOLLOW_UP dịch vụ; không kế thừa entity từ phiên trước. |
| Hỏi giá dịch vụ nhưng chưa chọn cơ sở | Hỏi branch; đáp “Ven Sông” hoàn tất câu hỏi và trả đúng giá. |
| “Tốn cỡ nào cho lần tư vấn dinh dưỡng tại Trung Tâm nhỉ?” | Một call classifier nhận PRICE, server xác thực entity rồi lấy bằng chứng và trả 280.000 đồng. |

Suite cuối gồm **6 generation logic calls + 1 semantic classification call**, bốn phản hồi trực tiếp không gọi generation. Gemini trả modelVersion `gemini-3.5-flash-lite`. Usage quan sát trong suite HTTP cuối là **17.588 total tokens** (generation + semantic); không bao gồm các lượt thử lỗi trước đó hoặc browser smoke, không phải số tiền tính phí.

Planner sau khi đọc catalog mất khoảng **4–17 ms** ở các ca rules; ca semantic thật mất **1.392 ms**, engine tổng ca đó **10.853 ms**. Ca API đầu engine tổng 18.147 ms có thể bao gồm lazy initialization. Các số này lấy từ 10 ca smoke, không phải SLA, p95 ổn định hoặc phép so sánh tốc độ công bằng với M2.3.

## Sửa lỗi từ kiểm tra thật

Các ca đầu đã phát hiện rewrite dạng nhãn dài lặp lại khiến dense ranking lấy nhầm nguồn giá dịch vụ khác. Sau khi đổi sang câu tự nhiên, lượt đổi sang Ven Sông vẫn thiếu bản ghi giá vì query dense quá phụ thuộc từ hỏi giá. Đã sửa fallback cho PRICE để tìm đúng chủ đề dịch vụ canonical, dùng references đã được ContextBuilder kiểm chứng để lấy giá của đúng branch; không thêm SQL Retriever độc lập.

Giữ [lỗi live đầu](../understanding_initial_live_m3.1.json) và [lỗi follow-up](../understanding_partial_live_m3.1.json). Không ghi đè hai ca này thành đạt. Sau sửa, suite HTTP 10 ca và browser 6 nhóm đạt; bộ plan được chạy lại dưới [manifest release](release/manifest.json). Các manifest/lượt đánh giá trước release vẫn được giữ để nhận biết phiên bản.

## Cách hoạt động và giới hạn

- Entity chỉ lấy từ khách/catalog, có source message ID; không coi lời AI là giá/giờ đã xác nhận. Snapshot tối đa 10 messages/6.000 ký tự của đúng phiên; state được lưu cùng đáp án trong PostgreSQL.
- Retry giữ snapshot/plan; không nhân đôi tin nhắn hoặc gọi lại classifier khi plan vẫn dùng được. Lượt cũ sau tin khách mới bị chặn stale_turn để không ghi đè state.
- Hỏi thiếu dữ kiện, nhiều cặp dịch vụ/chi nhánh mơ hồ hoặc hơn 3 câu con sẽ yêu cầu làm rõ. Phạm vi alias, diễn đạt nối tiếp và lịch sử vẫn có giới hạn; không có long-history summary nâng cao.
- **SQL/HYBRID là chiến lược được chọn, chưa có executor M3.2.** Trace ghi fallback `DENSE_WITH_SQL_CONTEXT`. Chưa có BM25, RRF, reranking hoặc vòng corrective M3.3; chưa khẳng định giải quyết toàn bộ lỗi M2.3.
- Handoff là quyết định cần người hỗ trợ; chưa đổi sang trạng thái có nhân viên tiếp quản, chưa thực hiện chuyển phiên nghiệp vụ.
- Các quy tắc, formatter và enum không đảm bảo mọi diễn đạt đều đúng; một semantic probe không đại diện classifier. Chưa chạy lại full 60 QA để đo mức cải thiện; không gán điểm M2.3 cho engine mới.

## Tệp bàn giao

- [Kết quả 36 lượt plan](release/evaluation.json), [bộ nhãn](../../evaluation/query_understanding_m3.1.json).
- [80 tests JSON](../understanding_tests_m3.1.json), [log tests](../understanding_tests_m3.1.txt).
- [10 ca API thật](../understanding_smoke_m3.1.json), [6 nhóm browser](../understanding_e2e_m3.1.json).
- [Đối soát cuối](verification.json).
- [Setup, API, retry và cách chạy lại](../../docs/m3.1-setup.md), [checklist](../../docs/m3.1-checklist.md).
- [Baseline V1 source snapshot](../baseline_m2.3/source_snapshot_v1.zip), [đối soát baseline cũ](../baseline_m2.3/verification_current.json). Điểm và báo cáo M2.3 giữ nguyên.

Frontend http://127.0.0.1:5173 và backend http://127.0.0.1:8000 chạy riêng. **M3.2 là phần tiếp theo cần lên kế hoạch và duyệt, chưa thực hiện trong M3.1.**
