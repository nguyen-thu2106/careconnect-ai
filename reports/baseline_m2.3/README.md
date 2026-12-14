# M2.3 — Kết quả đánh giá Baseline RAG V1

**Hoàn thành ngày 09/12/2026.** Đã chạy 40 câu retrieval và 60 câu QA của bộ giả lập M1.3, giữ nguyên pipeline M2.2 và tách dev/test. Hai lượt engine lỗi provider ban đầu được giữ lại; chỉ thử phục hồi một lần mỗi câu. Không sửa model/prompt/threshold/corpus theo kết quả test.

Điểm Correctness trung bình lượt đầu là **0,867/1 trên 60 câu**; Recall@5 strict theo nhãn tài liệu là **0,517 trên 29 câu dense**. Baseline tìm bản ghi giá/giờ tốt trên bộ này, nhưng còn yếu ở chọn đoạn có đáp án, điều kiện ưu đãi và action. Hoàn thành đánh giá không đồng nghĩa đã đạt chất lượng triển khai thực tế.

## Cấu hình và phạm vi

- BKAI `bkai-foundation-models/vietnamese-bi-encoder`, revision `84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0`, 768 chiều/Cosine, NFC/PyVi, CPU 2 threads.
- Gemini alias `gemini-flash-lite-latest`; cả 60 phản hồi HTTP 200 được quan sát đều báo modelVersion **`gemini-3.5-flash-lite`**. Prompt `baseline-rag-v1`, temperature 0,1, output tối đa 1.536 token.
- K=5 chunk, ngưỡng 0,25, tối đa 2 chunk/document, context 12.000 ký tự/12 nguồn. SQL context mở rộng từ references của hit, chưa phải SQL router độc lập/hybrid M3.
- Corpus giữ nguyên: **100 records, 337 documents, 1.114 chunks, 1.014 dense vectors**. Head `0002_m218`, 25 bảng. Ngày as_of từng câu là **08/12/2026**, dù ngày chạy là 09/12.
- Benchmark chạy engine trực tiếp, không tính app HTTP, transaction lưu chat, UI/polling. QA tối đa 2 workers, chia sẻ BKAI; cold initialization đo riêng. Có metadata branch_id từ bộ câu hỏi, không phải nhãn route được truyền vào model.
- Thời điểm tạo manifest 01:19:54 và kết thúc QA/retry 01:28:26 ngày 09/12/2026, giờ Việt Nam; thời điểm trong JSON lưu UTC. [Manifest/hash](manifest.json), [rubric chốt trước khi chạy](../../docs/m2.3-methodology.md).

## Retrieval: đủ mẫu số và tách SQL

Document được gộp theo thứ tự từ top 5 chunk; không bù thêm hit sau khử trùng. Dense metric chỉ dùng câu có nhãn document; 11 câu SQL không được trộn vào MRR dense.

| Chỉ số | Toàn bộ | Dev | Test |
| --- | ---: | ---: | ---: |
| Số câu retrieval | 40 | 34 | 6 |
| Số câu có nhãn dense document | 29 | 24 | 5 |
| Recall@1 | 0,207 | 0,250 | 0,000 |
| Recall@3 | 0,483 | 0,500 | 0,400 |
| Recall@5 | **0,517** | 0,542 | 0,400 |
| MRR@5 | **0,330** | 0,365 | 0,167 |
| Số câu SQL | 11 | 10 | 1 |
| SQL context record coverage | 1,000 | 1,000 | 1,000 |

Không có lỗi thực thi trong 40 lượt retrieval. Cả 11 câu SQL có đủ records mong đợi trong context. Các nhãn document hiện không bao quát mọi FAQ tương đương, nên strict miss không tự động là không có đáp án. Ví dụ RET001 không lấy DOC-SVC001 nhưng context vẫn có mô tả từ REC-SVC001. **Không sửa nhãn hoặc tự nâng điểm** để bù trường hợp này.

Đồng thời có lỗi nguồn thật: RET006 lấy dịch vụ khác; RET024 chỉ lấy câu hỏi về kết quả chậm, không có đoạn quy trình cần tìm. RET028/RET032 có đoạn FAQ mô tả cơ sở khác lọt qua vì metadata branch chưa khai báo rõ. [Phân tích 14 ca miss](retrieval_review.json), [CSV retrieval](retrieval_scores.csv).

## QA: lượt đầu là kết quả chính

Correctness/Faithfulness do trợ lý đọc và chấm theo rubric **0 / 0,5 / 1**, có lý do và hash câu trả lời/context cho từng attempt. Đây không phải đánh giá của chuyên gia độc lập hoặc một judge model bổ sung. Điểm trung bình không phải tỷ lệ câu hoàn toàn đúng.

| Chỉ số lượt đầu | Toàn bộ | Dev | Test |
| --- | ---: | ---: | ---: |
| Số câu | 60 | 47 | 13 |
| Có phản hồi thành công | 58/60 | 45/47 | 13/13 |
| Correctness trung bình, tính lỗi bằng 0 | **0,867** | 0,872 | 0,846 |
| Câu đạt trọn điểm 1 | 46/60 | 37/47 | 9/13 |
| Câu đạt 0,5 | 12 | 8 | 4 |
| Câu đạt 0 | 2 | 2 | 0 |
| Faithfulness trung bình trên câu có phản hồi | **1,000 (n=58)** | 1,000 (n=45) | 1,000 (n=13) |
| Action khớp nhãn, tính lỗi là không khớp | 52/60 | 40/47 | 12/13 |

Faithfulness cao phản ánh các phát biểu quan sát được trong bộ câu hỏi nhỏ này có nguồn hỗ trợ; **không chứng minh không bao giờ bịa hoặc luôn trả lời đủ**. Câu bỏ sót điều kiện có thể bám nguồn nhưng không đầy đủ. Câu không có phản hồi có faithfulness=null, không được tính vào n=58.

| Nhóm câu QA theo nhãn | n | Correctness lượt đầu |
| --- | ---: | ---: |
| SQL | 27 | 1,000 |
| Vector | 20 | 0,900 |
| Hybrid | 6 | 0,500 |
| Decision | 7 | 0,571 |

`hybrid` ở đây là loại câu trong bộ đánh giá, không phải khẳng định đã có hybrid retrieval. Kiểm hiện diện fact tìm thấy đủ 29 giá trị giá/giờ gắn nhãn trên 25 câu; đây chỉ là chẩn đoán phụ, không thay thế chấm ngữ nghĩa. Cả 58 câu trả lời đầu có ID nguồn hợp lệ khi có citation; cú pháp ID hợp lệ không bảo đảm source hỗ trợ mọi claim. Nguồn/câu trả lời đã được đọc riêng khi chấm.

## Lỗi và kết quả phục hồi

| Ca | Quan sát | Hướng xử lý sau baseline |
| --- | --- | --- |
| QA039, QA040 | Lượt đầu đều lỗi Gemini 503 sau retry HTTP nội bộ; correctness=0, faithfulness=null. | Giữ báo cáo lỗi; chỉ retry engine một lần mỗi câu. |
| QA039 attempt 2 | Trả lời đúng giới hạn mã Bắc An không áp dụng Trung Tâm; correctness=1. | Không ghi đè lỗi lượt đầu. |
| QA040 attempt 2 | HTTP thành công nhưng ASK_FOLLOW_UP, không có giờ hỗ trợ hành chính; correctness=0, faithfulness=1. | Lấy đoạn trả lời/parent section đúng; hạn chế SQL không liên quan chiếm context. |
| QA041–QA046 | Đúng dịch vụ, tiền giảm và hạn; thiếu điều kiện quan trọng như lịch xác nhận, không cộng dồn, duyệt áp dụng. Mỗi câu 0,5. | Đảm bảo coverage điều kiện ưu đãi trong câu trả lời. |
| QA054–QA058, QA060 | Nội dung có phần phù hợp nhưng 6 action không khớp HUMAN_HANDOFF/OUT_OF_SCOPE; không có công cụ thực hiện chuyển phiên trong baseline. | M3.1 intent/routing; nối hành động nghiệp vụ ở milestone tương ứng. |

Sau hai lượt phục hồi, **60/60 có phản hồi**, Correctness trung bình **0,883** (dev 0,894; test 0,846), 47/60 trọn điểm và faithfulness=1,000 trên 60 phản hồi. Đây là góc nhìn phục hồi, **không thay thế baseline 0,867**. Không gọi lại các câu trả lời thiếu/sai action để chọn kết quả đẹp hơn.

[CSV điểm từng câu](qa_scores.csv), [62 quyết định chấm](review_decisions.json), [review gắn hash](reviews.json), [chi tiết chẩn đoán](case_scores.json). Kết quả từng lượt được giữ tại `qa/QAxxx/attempt-1.json` và `attempt-2.json`.

## Response Latency và API usage

Số đo dưới đây là warm engine, lượt đầu thành công n=58, đơn vị giây. Retrieval tổng đã bao gồm embedding; không cộng trùng hai dòng này. Phân vị dùng nội suy tuyến tính.

| Công đoạn | p50 | p95 |
| --- | ---: | ---: |
| Embedding | 0,098 | 0,833 |
| Retrieval tổng, gồm embedding | 1,086 | 2,926 |
| Retrieval trừ embedding | 0,996 | 2,098 |
| Context | 1,391 | 2,743 |
| Generation, gồm retry/parse/validate | 6,216 | 19,832 |
| **Engine tổng** | **11,261** | **22,111** |

Hai lượt lỗi ban đầu có tổng p50=12,808 giây, p95=13,059 giây (n=2, mẫu rất nhỏ). 40 lượt retrieval/context riêng có p50=3,456 giây, p95=4,423 giây. Cold model initialization ở process retrieval=21,293 giây và QA=23,261 giây, cộng warmup encode khoảng 0,31 giây; không trộn vào warm percentile. Các phase chạy trên cùng máy, một phần thời gian QA đầu trùng với retrieval; đây là số đo thực tế dưới tải nhẹ, không phải benchmark cô lập hoặc SLA.

Toàn bộ QA và phục hồi: **62 engine attempts, 71 HTTP attempts**, trong đó 9 retry HTTP nội bộ. Provider trả **60 lần HTTP 200, 11 lần HTTP 503**; không quan sát timeout/quota trong lượt M2.3 này. Thu được usage của 60 phản hồi: **194.155 prompt tokens + 5.243 candidate tokens = 199.398 total tokens**. Không có lượt gọi judge riêng. Usage lỗi 503 không được provider trả đầy đủ, nên số token này không thay thế hóa đơn và không ước tính tiền.

## Kiểm tra và bàn giao

**12 kiểm thử evaluator/metric + 20 RAG regression đạt**. Đã kiểm tra chống trùng document, mẫu số rỗng, cutoff MRR, tách SQL, percentile, gắn review đúng attempt, không truyền golden vào engine, audit không ghi header/body bí mật, resume cấu hình và giữ kết quả first/retry riêng.

[Đối soát cuối](verification.json) xác nhận hash pipeline/dataset/config không đổi, tính lại summary khớp hoàn toàn, corpus/vector nguyên vẹn, không còn schema RAG test, backend 8000 và frontend 5173 trả HTTP 200. Không thay `.env`, prompt/model đang dùng, schema hay nội dung corpus. Không cần Docker.

M2.3 đã có đủ 5 chỉ số theo roadmap; [checklist M2.3 và 6/6 DoD M2](../../docs/m2.3-checklist.md). [Hướng dẫn chạy lại](../../docs/m2.3-setup.md). Chưa triển khai M3 hoặc benchmark mở rộng M7. Test chỉ có 5 câu dense và 13 câu QA; kết quả test còn dao động lớn, không đại diện dữ liệu phòng khám thực.

Ưu tiên đề xuất cho kế hoạch M3: chọn đoạn có đáp án/parent context và routing → lọc metadata chi nhánh → hybrid/BM25 và rerank → kiểm đủ evidence/điều kiện trước trả lời. Đây là đề xuất từ lỗi quan sát được, chưa có phép đo cải thiện.
