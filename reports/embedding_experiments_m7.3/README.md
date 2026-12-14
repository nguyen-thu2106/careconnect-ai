# M7.3 — Embedding Experiments

Hoàn tất ngày 12/12/2026. Chỉ so sánh **BKAI và BGE-M3** theo kế hoạch đã duyệt.
Model được chọn theo validation: **BGE-M3**. Đây là lựa chọn cho benchmark; ứng dụng vẫn dùng BKAI như trước.

## Kết quả chính

Các giá trị dưới đây là query-macro, theo document gold đã khóa trong M7.2. Latency là warm query gồm chuẩn hóa, encode, exact search, lọc và gộp document.

| Model | Split | Câu / nhóm | Recall@5 | MRR@10 | NDCG@10 | p50 / p95 tổng (ms) |
|---|---|---:|---:|---:|---:|---:|
| BKAI | development | 50 / 25 | 0.7200 | 0.6103 | 0.6738 | 110.3 / 178.0 |
| BGE-M3 | development | 50 / 25 | 0.6600 | 0.5623 | 0.6004 | 436.6 / 554.1 |
| BKAI | validation | 25 / 10 | 0.6800 | 0.5358 | 0.5805 | 130.4 / 204.9 |
| BGE-M3 | validation | 25 / 10 | 0.7200 | 0.6467 | 0.6652 | 441.8 / 520.4 |
| BKAI | test | 25 / 10 | 0.6000 | 0.4467 | 0.5042 | 115.0 / 188.2 |
| BGE-M3 | test | 25 / 10 | 0.6800 | 0.6100 | 0.6277 | 446.9 / 651.5 |

## Quyết định và cách diễn giải

Quy tắc chọn đã khóa trước test: group-macro Recall@5, tiếp theo MRR@10, NDCG@10 trên validation; nếu ngang nhau thì ưu tiên p95 latency thấp hơn. Các biến thể cùng tình huống không được coi là mẫu độc lập.

| Model | Validation group Recall@5 | Group MRR@10 | Group NDCG@10 |
|---|---:|---:|---:|
| BKAI | 0.6667 | 0.5123 | 0.5579 |
| BGE-M3 | 0.7000 | 0.6306 | 0.6482 |

Không chọn lại hoặc chỉnh cấu hình theo test. Cả kết quả thuận lợi và bất lợi đều được giữ. Khuyến nghị chỉ áp dụng cho corpus giả lập và điều kiện CPU này; việc đổi model ứng dụng cần xem cả chất lượng, RAM, latency và yêu cầu vận hành.
BGE-M3 có Recall@5 test cao hơn 8 điểm phần trăm trong lượt này, tương ứng chênh lệch ròng 2/25 câu; p95 tổng query khoảng 3.46 lần BKAI. Development lại nghiêng về BKAI. Vì vậy, BGE-M3 là ứng viên chất lượng cho thí nghiệm RAG tiếp theo, còn BKAI tiếp tục là cấu hình ứng dụng hiện tại với ưu thế tốc độ trên CPU. Chưa đủ bằng chứng để tự chuyển model triển khai.

## Chi phí chạy

| Model | Load model (s) | Encode 1.014 chunks (s) | Peak RSS process (MiB) | Vector artifact (MiB) | Tokens chunk lớn nhất |
|---|---:|---:|---:|---:|---:|
| BKAI | 0.59 | 114.31 | 742.1 | 2.97 | 151 |
| BGE-M3 | 1.57 | 456.59 | 1810.5 | 3.96 | 174 |

Load là khởi tạo SentenceTransformer sau khi import thư viện, không phải thời gian khởi động toàn bộ process hay cold disk-cache. Encode corpus không gồm bước chuẩn hóa/token audit. Peak RSS lấy mẫu 100 ms trong process development/validation, không phải toàn máy. Test dùng lại vector corpus đã xác minh checksum.

## Phân tích lỗi và giới hạn

- Corpus giữ nguyên 1.014 chunks và cùng document IDs; BKAI dùng PyVi, BGE-M3 dùng văn bản không tách từ. CPU float32, 2 threads, batch document 2/query 1, ba warm-up và ba lần đo mỗi query.
- 100 câu thuộc 45 nhóm; test chỉ có 25 câu/10 nhóm. Đây là dữ liệu giả lập một tác giả, nhiều mẫu diễn đạt tương tự, chưa được đánh giá độc lập. Không suy rộng thành model thắng trên mọi dữ liệu tiếng Việt.
- Qrels M7.2 chưa pooling toàn corpus: nguồn chưa gán nhãn không được cộng gain trong phép đo, nhưng không tự kết luận nguồn đó sai. Một số nguồn cha hoặc FAQ khác có thể cung cấp thông tin hợp lệ.
- `failure_audit.json` giữ các trường hợp top-1 không phải gold cùng excerpt và kiểm tra trùng dữ kiện nguyên văn. Chúng cần rà soát nguồn; không tự sửa gold hoặc tăng điểm. `paired_comparison.json` giữ chênh lệch từng case.
- Giữ ranh giới chunk hiện tại vốn được xây cho BKAI. Chưa đánh giá chunk dài, sparse/multi-vector BGE-M3, BM25, reranker hoặc chất lượng câu trả lời RAG.
- Chạy model lần lượt, không đồng thời, nhưng CPU/cache vẫn chịu tải nền của hệ điều hành. Không tuyên bố ưu thế thống kê từ phép đo nhỏ này.

## Artifact và xác minh

- [Protocol và phần cứng](protocol.json), [quyết định validation trước test](validation_decision.json), [summary](summary.json).
- [BKAI development/validation](bkai_validation.json), [BGE-M3 development/validation](bge_m3_validation.json), [BKAI test](bkai_test.json), [BGE-M3 test](bge_m3_test.json).
- [12 tests metric/corpus](metric_tests.txt), [kiểm tra bảo toàn](preservation.json), [live snapshot sau thí nghiệm](live_snapshot_check_after.json).
- [Nguồn gốc weights BGE](bge_model_provenance.json), [SHA-256 các artifact và mã chạy](artifact_sha256.json).
- [Hướng dẫn cài đặt và chạy lại](../../docs/m7.3-setup.md). Model/vector local được Git ignore; report giữ checksum để đối chiếu.

Không gọi Gemini, không đổi cấu hình ứng dụng, không ghi live SQL/Qdrant/BM25 và không sửa dữ liệu/report các milestone trước.
