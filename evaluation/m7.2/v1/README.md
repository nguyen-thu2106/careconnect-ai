# M7.2 — Evaluation Dataset v1

Ngày tham chiếu nhãn: **12/12/2026**, múi giờ `Asia/Ho_Chi_Minh`.
Đây là dữ liệu **giả lập**, không phải thông tin phòng khám hoặc hội thoại khách hàng thật.
Không nạp thư mục này vào Knowledge Base hoặc đưa gold labels vào prompt chạy đánh giá.

| Bộ | Đơn vị | Development | Validation | Test | Tổng |
|---|---|---:|---:|---:|---:|
| QA/Retrieval | Một câu đích, có thể kèm lịch sử | 150 | 75 | 75 | 300 |
| Feedback | Một hội thoại có kịch bản và nhãn từng lượt | 60 | 30 | 30 | 120 |
| Knowledge Gap | Một tình huống, có thể tham chiếu QA | 30 | 15 | 15 | 60 |
| Integration | Đặc tả tình huống, chưa thực thi | 20 | 0 | 0 | 20 |

QA có 173 nhóm tình huống; feedback có 60 nhóm, mỗi nhóm hai biến thể có dấu/không dấu.
Gap có 51 nhóm; **45/60 gap tham chiếu QA**. Tổng ba bộ chỉ có 248 nhóm sau khi gộp
chồng lặp. Không cộng các hàng hay các bộ thành số mẫu độc lập.

## Nội dung

- `qa.json`: 60 simple, 50 services/prices, 40 policy, 40 multi-turn, 30 multi-request,
  40 missing, 20 temporal/conflict, 20 ambiguous.
- `feedback.json`: 10 loại phản hồi × 6 hành vi × 2 biến thể; có thông tin đủ,
  bổ sung dần, đính chính/rút lại, không nhớ/từ chối, vừa hỏi vừa phản hồi, yêu cầu người thật.
- `gaps.json`: 8 tình huống cho mỗi loại `MISSING_KNOWLEDGE`, `RETRIEVAL_FAILURE`,
  `OUTDATED_KNOWLEDGE`, `CONFLICTING_KNOWLEDGE`, `INSUFFICIENT_CONTEXT`, `OUT_OF_SCOPE`;
  thêm 12 ca đối chứng. Lỗi provider/truy xuất và lời kể chưa xác minh không tự tạo candidate.
- `integration.json`: 20 đặc tả, 47 bước cho phiên khách, idempotency, quyền truy cập,
  chuyển giao, race, phê duyệt và xuất bản. Các tên operation là DSL mô tả để triển khai
  runner sau; **không phải 20 kết quả kiểm thử tích hợp đã chạy**.
- `corpus_snapshot.json`: bản đọc từ snapshot đang hoạt động; 100 records, 337 documents,
  1.114 chunks; lưu ID, version, nội dung, source hash, locator và chunk IDs.
- `fixtures.json`: nguồn hết hạn và mâu thuẫn có chủ đích, chỉ dùng sandbox/overlay;
  `not_for_ingestion=true`, không được ghi vào SQL/Qdrant/BM25 đang phục vụ.
- `historical_inventory.json`: hash, đơn vị và truy vấn trích từ các bộ đánh giá trước.
- `policy_snapshot.json`: đóng băng cấu hình collection/decision M5.2–M5.3 để đọc nhãn offline.
- `schemas/*.schema.json`: bốn JSON Schema; `manifest.json`: SHA-256 các tệp dữ liệu,
  mã tạo bộ dữ liệu, phiên bản và giới hạn sử dụng.

Corpus job: `db0d8398d9c4ced79d6e4dff3344b7d419f2504e80a5192fc162abbee91bce7c`.
Ngày nguồn giả lập gốc là 08/12/2026; ngày đánh giá là 12/12/2026. Không đổi ngầm sang
ngày chạy thực tế. Phiên bản/hiệu lực trong snapshot quyết định gold; không dùng nhãn để
tự xác nhận rằng thông tin phòng khám ngoài đời là đúng.

## Chia tập và mức độ độc lập

`group_id` được băm từ `lineage.concept_key`; các diễn đạt lại cùng tình huống giữ nguyên
split. Trường hợp gap dẫn xuất phải giữ split/group của QA. Các câu đích multi-turn
chỉ được đánh giá khi đi cùng lịch sử của chính case đó. Dữ kiện/corpus chung giữa
các split là có chủ đích; đây không phải thử nghiệm với một Knowledge Base chưa từng thấy.

20 câu QA tái sử dụng từ bộ cũ nằm trong development, có `legacy_refs`. Các bộ cũ,
kể cả holdout đã từng chạy, được ghi nhận là đã thấy. Không gọi chúng là holdout mới.
Kiểm kê lịch sử và kiểm tra chuỗi không chứng minh được rằng mọi chủ đề test đều mới
về ngữ nghĩa. Metadata `historical_concept_seen` dựa trên key và alias có thể nhận diện,
không phải chứng nhận chưa từng gặp nội dung tương tự.

Bộ này do một người soạn bằng nguồn giả lập và đối chiếu tự động, **chưa được người
đánh giá độc lập hoặc chuyên gia duyệt**. Các câu dùng chung mẫu diễn đạt và biến thể
không dấu có độ tương đồng cao. Báo cáo giữ lại các cặp gần giống để rà soát, không
xem đổi tên dịch vụ, thêm câu mở đầu hay bỏ dấu là bằng chứng độc lập. Muốn báo cáo
tổng quát hóa mạnh hơn cần bổ sung hội thoại tự nhiên và vòng duyệt độc lập sau này.

## Cách đọc gold

QA tách `expected.answerable`, hành động, dữ kiện bắt buộc và điều cấm khẳng định.
`sources` có vai trò `answer`, `workflow`, `counterevidence`; trích dẫn là đoạn thật
trong snapshot. Giá/giờ lấy từ row đã chuẩn hóa; quote giữ đúng dạng hiển thị nguồn,
vì CSV có thể ghi `"false"` trong khi row SQL là boolean `false`.

Có **230 QA** có bộ nguồn đủ trả lời. Retrieval được chấm theo `required_groups`, mỗi
nhóm là các nguồn thay thế hợp lệ; canonical SQL record và document/chunk phải được
runner ánh xạ qua snapshot. 70 câu không có bộ nguồn đủ trả lời có denominator rỗng:
đánh giá hành động/answerability riêng, không đặt Recall=0 hay Recall=1 cho chúng.
Nguồn chưa được gán relevance không mặc nhiên là irrelevant. Không dùng qrels chưa
được pooling đầy đủ này để công bố Precision toàn corpus mà thiếu rà soát nguồn mới.

Feedback ghi span theo chỉ số ký tự Unicode của chuỗi JSON đã giải mã, end exclusive.
Chỉ lấy bằng chứng từ lượt customer hiện tại hoặc trước đó; replay `updates` để có
`known_slots`. `correct` thay trạng thái hiện tại, `clear` xóa, `unknown` và `declined`
vẫn là trường thiếu. Chỉ `quoted_price` với phát biểu không từng được báo giá mới
được loại khỏi mẫu số bằng `not_applicable`. Điểm completeness là độ phủ thông tin,
không phải xác suất sự việc là đúng; ngưỡng chính sách cũ vẫn là ngưỡng tạm thời.

`summary_required_quotes` gồm trạng thái mới nhất, kể cả không nhớ/từ chối; không
biến chúng thành sự thật đã xác minh. `policy_status=verified` chỉ nói nguồn quy trình
đã được kiểm tra, không xác minh lời phản ánh. `case_resolution` là nhãn nội bộ;
hành động trả ra API cho RECORD/RECORD_PARTIAL/AI_SUPPORT là ANSWER. Yêu cầu người
thật dừng thu thập ngay. Không cam kết ca đã có nhân viên nhận khi chưa có giao dịch đó.

Với feedback, runner chỉ gửi **prefix đến lượt customer đang xét**, tuyệt đối không
gửi tin assistant tương lai, `turns`, `expected` hoặc sources gold. Tin assistant trong
tệp là kịch bản tham chiếu để dựng lượt sau, không phải output thực của model.

QA stale có nguồn hiện hành thay thế; gap outdated dẫn xuất **loại nguồn này khỏi toàn
bộ corpus sandbox của tình huống** bằng `suppress_current`: record SQL, REC document và
mọi chunk tương ứng đều bị loại khỏi ba kho sandbox. Đây không phải chỉ bỏ một hit khỏi
danh sách tìm kiếm; nếu nguồn vẫn có trong corpus mà truy xuất không thấy thì đó là
retrieval failure. Live corpus và snapshot gốc được giữ nguyên. Vì môi trường thử khác,
hành động kỳ vọng có thể khác QA gốc. Mâu thuẫn là fixture có cùng phạm vi
và hiệu lực; không được chọn ngẫu nhiên một giá trị. Nhãn injection mô tả môi trường
thử nghiệm, không khẳng định live KB đang có những lỗi đó.

## Kiểm tra và tái tạo

Chạy từ `D:\careconnect-ai`, frontend và backend vẫn chạy riêng như trước:

```powershell
$env:PYTHONIOENCODING='utf-8'
backend/.venv/Scripts/python.exe scripts/validate_evaluation_dataset.py
backend/.venv/Scripts/python.exe -m unittest discover -s scripts/m72 -p test_validation.py -v
backend/.venv/Scripts/python.exe scripts/check_evaluation_dataset_preservation.py --check-live
```

Validator và tests dùng offline; lệnh `--check-live` chỉ đọc database. Không cần Gemini,
không gọi model, không thực thi integration specs. Để dựng lại từ snapshot cố định:

```powershell
backend/.venv/Scripts/python.exe scripts/build_evaluation_dataset.py --from-snapshot evaluation/m7.2/v1/corpus_snapshot.json --output .run/m72-reproduction
```

Không ghi đè release khác nội dung. Thay nhãn, corpus hoặc phân hoạch phải tạo phiên
bản mới và giữ release/report cũ. Dùng development để phát triển runner và sửa lỗi;
validation để chốt cấu hình; chỉ chạy test sau khi khóa cấu hình và ghi nhận mọi lần
mở test. Nếu dùng kết quả test để sửa prompt/tham số, tập đó đã thành dữ liệu đã thấy.

M7.2 chuẩn bị bộ đánh giá và kiểm tra dữ liệu. Chạy model, so sánh trước/sau cải thiện
tri thức và báo cáo chất lượng thuộc các phần đánh giá tiếp theo của Milestone 7.
