# M2.1 — Knowledge Ingestion

Trạng thái ngày 08/12/2026: **hoàn thành M2.1.01–08 — Knowledge Ingestion** theo phê duyệt.
Xem [checklist tổng](m2.1-checklist.md). Baseline RAG Engine đã hoàn thành ở [M2.2](rag-setup.md); các ghi chú dưới đây mô tả thời điểm bàn giao từng bước M2.1.
Chạy native Windows; frontend/backend vẫn riêng, không cần Docker.

## M2.1.01 đã thực hiện

Code ở `backend/app/ingestion/loader.py`; lệnh chạy thử `backend/app/check_ingestion.py`.
Loader chỉ đọc các phần tử `sources` trong `source_manifest.json`, không tự quét thư mục.
Kiểm SHA-256 byte gốc trước khi parse; chặn đường dẫn thoát thư mục (kể cả đường dẫn
được resolve qua symlink), nguồn trùng ID/path, artifacts bị đưa lại vào sources,
và đường dẫn có thành phần evaluation/fixtures.

Nội dung tài liệu được giữ như dữ liệu, không thực thi chỉ dẫn, macro hoặc link ngoài.
Đây là bước trích xuất thô, chưa làm sạch, chuẩn hóa PyVi, chunking hay xác định eligibility
theo ngày hiệu lực. Các quyết định metadata/eligibility sẽ hoàn thiện ở bước sau.
Không kết nối PostgreSQL, Qdrant, Gemini hoặc model embedding.

| Định dạng | Nội dung đọc | Vị trí nguồn và giới hạn |
| --- | --- | --- |
| Markdown | Body nguyên văn; JSON front matter tách riêng, đối chiếu ID/path/version/status nếu có | Dòng bắt đầu/kết thúc body; chỉ hỗ trợ front matter JSON như M1.3, chưa hỗ trợ YAML tùy ý |
| CSV UTF-8 | Mỗi bản ghi là một block; giữ giá trị chuỗi, tên cột, ô nhiều dòng | Số thứ tự bản ghi (không gồm header), dòng vật lý kết thúc; từ chối cột trùng/thừa/thiếu |
| JSON UTF-8 | Object hoặc array các object, giữ cả cấu trúc lồng nhau | JSON Pointer; từ chối khóa trùng và số không hữu hạn |
| PDF | Text từng trang có lớp chữ | Số trang; trang không trích được chữ có cảnh báo; file hoàn toàn không có chữ hoặc mã hóa bị từ chối; chưa OCR |
| DOCX | Paragraph và hàng bảng trong body theo thứ tự | Body block/table row; không suy đoán số trang; header/footer/textbox/ảnh/tracked revisions/bảng lồng chưa hỗ trợ và luôn có cảnh báo |

PDF extraction có thể sai thứ tự đọc hoặc cấu trúc bảng phức tạp; cần rà soát trước khi dùng
dữ liệu PDF thực. Tham khảo [pypdf extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).
DOCX dùng [iter_inner_content](https://python-docx.readthedocs.io/en/latest/api/document.html#docx.document.Document.iter_inner_content)
để giữ thứ tự đoạn và bảng.

Giới hạn hiện tại: 20 MiB/file; PDF tối đa 500 trang và 20 MiB content stream giải nén/trang;
DOCX tối đa 2.000 ZIP members, 100 MiB tổng kích thước giải nén khai báo.
Đây là công cụ local cho nguồn được chọn, chưa phải dịch vụ upload tài liệu không tin cậy
với worker isolation/timeout. Không có thay đổi giao diện trong bước này.

## Cài và chạy lại

Đã cài trên máy hiện tại. Khi cần cài mới:

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements-ingestion.txt
```

Chạy loader với báo cáo và bản trích xuất để xem:

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m app.check_ingestion --output ../.run/ingestion/raw_documents.jsonl
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_loader.py -v
```

CLI trả exit code 0 khi đọc thành công toàn bộ allowlist, 1 khi có lỗi; cấu hình CLI sai trả 2.
Lỗi một file được đưa vào báo cáo với source ID/path/code, không ngăn chẩn đoán các file khác.
Manifest/path không an toàn bị từ chối trước khi đọc bất kỳ nguồn nào.
Chỉ xuất JSONL khi toàn bộ nguồn thành công; nếu lần chạy lỗi, bản export cũ (nếu có) không
được cập nhật. Luôn xem trạng thái báo cáo/exit code của lần chạy hiện tại.
Không cho report/export nằm trong dataset để tránh ghi đè nguồn.

Kết quả chuẩn hóa của loader là `LoadedDocument` với source ID/path/kind/checksum,
metadata manifest + front matter, danh sách `RawBlock(text, locator, record)` và warnings.
Chưa gán chunk ID hoặc ánh xạ record ID nghiệp vụ; M2.1.05 sẽ thực hiện từ manifest/schema.

## Kết quả trên bộ M1.3

- **242 nguồn**: 237 Markdown và 5 CSV; **337 raw blocks**, trong đó **100 CSV records**.
- Không đọc evaluation, fixtures, FAQ catalog hoặc artifacts ngoài sources.
- Báo cáo có **0 lỗi**, database writes = 0, embedding calls = 0.
- **16 kiểm thử đạt**, bao gồm CSV multiline/giá trị chuỗi, metadata nguồn, lỗi parsing,
  checksum, path/allowlist, PDF có chữ/mã hóa/trống, DOCX paragraph-table order,
  giới hạn file, bảo vệ dataset và không xuất corpus một phần khi có lỗi.
- JSON/PDF/DOCX được kiểm tra bằng mẫu kiểm thử; bộ M1.3 hiện chỉ có Markdown/CSV.

Báo cáo: [ingestion_loader_m2.1.01.json](../reports/ingestion_loader_m2.1.01.json).
Raw export: `.run/ingestion/raw_documents.jsonl` (Git bỏ qua); datasets gốc được giữ nguyên.

## M2.1.02 — Data Cleaning đã thực hiện

Code: `backend/app/ingestion/cleaning.py`; policy version **whitespace-v1**.
Giữ riêng `raw_text`/`cleaned_text`, `raw_record`/`record`, metadata, checksum nguồn và locator.
`raw_line_numbers` ánh xạ từng dòng nội dung đã làm sạch về dòng 1-based trong raw block.
Với Markdown, cộng `locator.line_start - 1` để ra dòng trong file gốc; PDF vẫn giữ số trang,
DOCX giữ body block, structured data giữ số bản ghi/JSON Pointer. Không dùng offset cleaned
text như offset của nguồn gốc.

Quy tắc:

- CRLF/CR chuyển thành LF; bỏ dòng trống ngoài cùng, gộp nhiều dòng trống liên tiếp còn một.
- Bỏ space/tab cuối dòng văn bản; giữ khoảng trắng bên trong câu và thụt đầu dòng.
- Markdown giữ heading/list/blockquote/link/bảng và dòng phân cách bảng, hard break hai space;
  giữ whitespace trong fenced/indented code, kể cả code fence chưa đóng.
- Không tự xóa thông báo dữ liệu giả lập, header/footer PDF, HTML, câu lặp hoặc nội dung
  trông giống chỉ dẫn. Không nối dòng PDF, sửa dấu gạch nối hoặc diễn đạt lại câu.
- CSV/JSON/hàng bảng DOCX giữ nguyên toàn bộ giá trị và kiểu dữ liệu, kể cả khoảng trắng
  trong ô. Không ép kiểu giá/ID hoặc làm sạch đệ quy giá trị bản ghi.
- Block rỗng được giữ với `is_empty=true` để truy vết, chưa dùng làm nội dung chunk.
- Ký tự điều khiển/zero-width ở giữa nội dung được giữ và cảnh báo để rà soát.
- Chưa chuẩn hóa Unicode, không PyVi, chưa chunking; các bước này thực hiện sau khi duyệt.

Mỗi block kiểm tra chuỗi ký tự ngoài ASCII whitespace và thứ tự các literal số (giá,
giờ, ngày, ID có số) giữ nguyên; record được đối chiếu nguyên giá trị. Nếu bất kỳ kiểm tra
nào thất bại, CLI trả lỗi và không xuất corpus mới. Đây là kiểm tra bảo toàn nội dung,
không phải xác minh tính đúng đắn nghiệp vụ của nguồn.

Chạy lại từ backend:

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m app.check_cleaning
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_ingestion*.py' -v
```

Không thêm dependency. CLI đọc lại allowlist và checksum bằng loader, không dùng export cũ.
Report/export phải ngoài dataset và khác nhau. Chỉ thay export khi toàn bộ quá trình đạt;
khi lỗi bản export cũ (nếu có) còn nguyên, phải xem exit code/status hiện tại trước khi dùng.
Export mới được ghi file tạm rồi replace. Không ghi PostgreSQL/Qdrant hoặc gọi model/API.

Kết quả thực tế: **242 nguồn, 337 block**, 237 Markdown block thay đổi do bỏ dòng trống đầu
body và separator cuối; 237 dòng trống bị bỏ. Các nguồn hiện tại không cần sửa CRLF hoặc
trailing whitespace. **100 bản ghi CSV giữ nguyên; 0 block rỗng, 0 lỗi**.
**15 kiểm thử cleaning đạt; cả 31 kiểm thử ingestion (loader + cleaning) đạt**,
bao gồm chạy lại không làm biến đổi tiếp nội dung, bảo toàn bảng/code/giá/giờ/điều kiện,
giữ raw/metadata và không xuất một phần khi có lỗi. Bộ M1.3 vẫn đạt validator/checksum.

Báo cáo: [ingestion_cleaning_m2.1.02.json](../reports/ingestion_cleaning_m2.1.02.json).
Mẫu trước–sau: [ingestion_cleaning_review_m2.1.02.md](../reports/ingestion_cleaning_review_m2.1.02.md).
Toàn bộ raw/cleaned export tại `.run/ingestion/cleaned_documents.jsonl` (Git bỏ qua).

## M2.1.03 — Text Normalization đã thực hiện

Code: `backend/app/ingestion/normalization.py`, CLI `backend/app/check_normalization.py`.
Quy tắc chung nằm ở `backend/app/text_preprocessing.py`, được embedding service dùng lại
cho query/document để tránh hai pipeline khác nhau. Không tải Torch hoặc embedding model
khi chạy CLI normalization; chỉ dùng PyVi 0.1.1. Policy version **nfc-pyvi-v1**.

Mỗi block giữ các bản riêng:

- `raw_text`: nguyên văn từ loader; `cleaned_text`: đầu ra cleaning đã duyệt.
- `display_text`: NFC của cleaned text; giữ xuống dòng, heading/list/bảng và dấu câu để
  hiển thị/trích dẫn. Không lowercase, bỏ dấu hoặc dùng NFKC.
- `embedding_text`: NFC, gộp Unicode whitespace thành một space và tách từ PyVi, cùng
  hàm với query. Ví dụ `khám tổng quát` có thể thành `khám tổng_quát`; `08:00` thành
  `08 : 00`. Chỉ dùng bản này làm dữ liệu đầu vào cho bước embedding phù hợp.
- `raw_record`/`record` và metadata nguồn vẫn nguyên giá trị/kiểu dữ liệu ban đầu;
  không normalize khóa chính hoặc ghi bản tách từ trở lại ô CSV/JSON.
- Locator, raw line map và checksum nguồn giữ nguyên. NFC có thể thay độ dài ký tự;
  **không dùng character offset của display/embedding text như offset raw text**.

Output gắn `embedding_text_state=word_segmented`, version PyVi và preprocessing.
Không đưa `embedding_text` đã tách từ vào API `embed_documents`/`embed_queries` dành cho raw
text để tránh tách từ hai lần. M2.1.04 sẽ chia chunk; M2.1.06 sẽ nối đường encode với trạng thái
đầu vào rõ ràng. Preview block hiện tại chưa có giới hạn token/chunk và chưa được encode.

Các kiểm tra: NFC hợp lệ, canonical equivalence giữa display và cleaned text, literal
số của display giữ nguyên, record không đổi, cleaning checks đạt. Với embedding text,
chỉ cho phép thay whitespace và chèn underscore nối từ; mọi ký tự gốc khác, kể cả
underscore vốn có, chữ số và dấu câu phải còn đúng thứ tự. Nếu PyVi làm mất/thay nội dung,
nguồn bị báo lỗi và không xuất corpus mới. Block rỗng giữ lại và bỏ qua tokenizer.

Chạy lại:

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements-normalization.txt
Set-Location backend
& .\.venv\Scripts\python.exe -m app.check_normalization
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_normalization.py -v
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_embeddings.py -v
```

CLI đọc lại manifest → loader → cleaning → normalization, không phụ thuộc file export cũ.
Chỉ thay export khi tất cả nguồn đạt; không xuất một phần khi có lỗi. Nếu đã có export cũ,
lần chạy lỗi sẽ giữ nguyên file đó: phải kiểm tra exit code/status hiện tại trước khi dùng.
Không ghi report/export trong dataset, không gọi API/vector model/database.

Kết quả trên bộ M1.3: **242 nguồn, 337 block tách từ, 100 record giữ nguyên, 0 lỗi**.
NFC changed blocks = **0** vì corpus hiện tại đã ở NFC; mẫu Unicode decomposed được kiểm
tra riêng trong unit tests. **14 kiểm thử normalization và 13 kiểm thử hồi quy embedding đạt**,
bao gồm PyVi thật, query/document dùng chung quy tắc, bảo toàn giá/giờ/record, NFC giữ layout,
chạy lại từ cleaned input cho kết quả giống nhau và từ chối normalize lại output đã tách từ.
Các cảnh báo từ loader/cleaning vẫn được giữ. Không chunking, encode, indexing hoặc dùng RAG.

Báo cáo: [ingestion_normalization_m2.1.03.json](../reports/ingestion_normalization_m2.1.03.json).
Mẫu: [ingestion_normalization_review_m2.1.03.md](../reports/ingestion_normalization_review_m2.1.03.md).
Export đầy đủ: `.run/ingestion/normalized_documents.jsonl` (Git bỏ qua).

## M2.1.04 — Recursive Chunking đã thực hiện

Code: `backend/app/ingestion/chunking.py`, CLI `backend/app/check_chunking.py`.
Policy **recursive-bkai-v1**; tokenizer của đúng BKAI revision đã chốt, chỉ tải file local,
không remote code, không download và không nạp trọng số model.

Quy tắc chia:

- Markdown chia mục theo ATX heading (`#` đến `######`), giữ `heading_path` cho mỗi chunk;
  heading trong fenced/indented code không tạo mục mới. Chưa hỗ trợ nhận diện heading Setext.
- Nếu mục dài: chia đệ quy theo đoạn → dòng (giữ hàng bảng khi vừa ngân sách) → câu →
  whitespace/từ → ranh giới ký tự khi một từ quá dài. Bước cuối tránh cắt combining sequence,
  variation selector và ZWJ sequence; đơn vị không thể chia mà vẫn vượt ngân sách sẽ báo lỗi.
- Gộp các phần liên tiếp trong cùng mục đến ngân sách core **224 token gồm special tokens**
  (256 trừ phần dự phòng overlap 32). Không gộp qua nguồn, block, mục hoặc record.
- Overlap lấy suffix của core trước, tối đa **32 token không gồm special tokens**, ưu tiên
  từ hoàn chỉnh; với core có bảng dùng nguyên dòng. Không đủ chỗ thì giảm hoặc bỏ overlap.
  Không thêm overlap qua ranh giới mục/record. Đây là cấu hình khởi đầu, chưa tối ưu bằng retrieval benchmark.
- Tách từ PyVi lại từ **display span mới**, không segment lại `embedding_text` đã có.
  Đếm chính xác toàn bộ chuỗi sau tách từ bằng tokenizer BKAI, gồm 2 special tokens;
  chunk cuối cùng luôn phải ≤ **256 token**. Không cắt token âm thầm.
- CSV/JSON/hàng bảng DOCX giữ từng record nguyên vẹn, không overlap hay gộp record. Nếu
  một record vượt 256 token thì báo lỗi, cần chiến lược chia theo trường trước khi tiếp tục.
  Cả 100 record hiện tại đều vừa ngân sách.

Mỗi chunk có display text nguyên văn của một span NFC, embedding text đã tách từ,
token count, overlap count, heading path, source/block ID, checksum, record (nếu có),
vị trí char trong display block và các dòng nguồn. `core_char_start` phân biệt phần nội dung
mới với overlap. Kiểm tra core spans phủ đủ mọi ký tự không phải whitespace, không trùng,
không mất đầu/cuối. Bản chuẩn gốc vẫn nằm ở dữ liệu/normalization export.

Heading path là metadata, **chưa tự thêm prefix heading vào embedding text**. Nếu bước sau
thêm context, phải tính lại ngân sách. Bảng quá rộng vẫn có thể cần fallback tách từ/ký tự;
không cam kết layout bảng/code vẫn nguyên khối khi chúng vượt ngân sách.
Chunk ngắn được giữ theo ranh giới mục; chưa có min-size tuning hoặc phép đo chất lượng retrieval.

Chunk ID là UUIDv5 theo source ID, block, vị trí span, hash nội dung embedding và policy
(model/revision/PyVi/giới hạn/overlap). Chạy lại cùng input/config cho cùng ID; không phụ thuộc
thời gian chạy. Thay nội dung/vị trí/config có thể đổi ID; xử lý vòng đời update/re-index thuộc
M2.1.08. UUID dùng được cho Qdrant, chưa ghi database ở bước hiện tại.

Chạy lại:

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements-chunking.txt
Set-Location backend
& .\.venv\Scripts\python.exe -m app.check_chunking
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_chunking.py -v
```

Cần model cache đã setup ở M1.4 và đúng `EMBEDDING_MODEL_PATH` trong `.env`; chỉ dùng tokenizer.
CLI chạy lại loader → cleaning → normalization → chunking từ manifest. Có lỗi thì không thay
export; export cũ nếu có vẫn còn, cần xem exit code/status mới nhất. Report/export phải ở ngoài dataset.

Kết quả: **242 nguồn, 337 block → 1.114 chunk**, đủ **100 structured record**; **0 lỗi**.
Token min/median/max: **10 / 32 / 151** (đã gồm special tokens). Thời gian dry-run **12.005 giây**
trên máy hiện tại. Do mọi mục đều ngắn, corpus này có **0 chunk overlap**; test đoạn dài xác nhận
overlap thực sự hoạt động và vẫn đúng ngân sách với tokenizer BKAI thật.
**14 kiểm thử chunking đạt**: ngân sách thật, coverage, ID/config, provenance NFC/dòng nguồn,
heading/code/table, fallback từ dài, record atomic, bảo vệ dataset và không xuất một phần.
Đã đối soát độc lập JSONL chunks với normalization export: display span, checksum, record,
ID duy nhất và core coverage của toàn bộ 337 block đều đúng.

Báo cáo: [ingestion_chunking_m2.1.04.json](../reports/ingestion_chunking_m2.1.04.json).
Mẫu: [ingestion_chunking_review_m2.1.04.md](../reports/ingestion_chunking_review_m2.1.04.md).
Export đầy đủ: `.run/ingestion/chunks.jsonl` (Git bỏ qua).
Không tạo vector, ghi PostgreSQL/Qdrant, thay giao diện hoặc bật RAG trong bước này.

## M2.1.05 — Metadata Extraction đã thực hiện

Code: `backend/app/ingestion/metadata.py`, CLI `backend/app/check_metadata.py`.
Policy **metadata-v1**. CLI chạy lại toàn bộ pipeline từ allowlist/checksum; không tin export cũ.
Chỉ xây kế hoạch dữ liệu có kiểu và payload; không tạo engine, client DB, vector hoặc gọi API.

Ánh xạ tài liệu:

- 237 Markdown giữ document ID/version/title/category/source từ front matter, đối chiếu
  manifest. Kiểm tra trạng thái duyệt, nhánh, ngày, synthetic provenance, reference ID và service ID.
- 100 CSV record khớp **đúng một** địa chỉ `path/table/key` trong `manifest.records`, gồm
  khóa ghép branch/day của working_hours; không suy đoán ID từ text. Giữ nguyên `source_record`
  và tạo riêng `row` có kiểu SQL (Date, Time, Boolean, Integer, Decimal), không dùng float cho giá.
- Mỗi record có logical document ID `REC-<record_id>` để liên kết metadata/chunk riêng;
  vẫn giữ source ID CSV và locator. Tổng **337 logical documents** gồm 237 Markdown + 100 record.
  Đây là kế hoạch, chưa tạo các hàng trong PostgreSQL.
- Giá/ưu đãi lấy ngày hiệu lực từ chính record. Branch/service/working_hours không có cột ngày:
  envelope Document dùng snapshot date để thỏa cột Date bắt buộc, gắn rõ
  `validity_basis=dataset_snapshot_only`; **không phải khẳng định hiệu lực lịch sử**.
  `last_verified_basis=dataset_snapshot` của các record chỉ nói ngày snapshot nguồn, không phải
  phát sinh một lần xác minh mới.
- PDF/DOCX/JSON cần `document_metadata` ngay trong entry manifest (cùng các trường bắt buộc
  như Markdown); không tự đoán title/approval/branch/ngày từ văn bản. Thiếu metadata sẽ báo lỗi.
  Bộ M1.3 hiện không có ba định dạng này; hợp đồng sidecar được kiểm thử riêng.

Mỗi chunk có document/version/chunk_index, category, branch, status/approval_kind, synthetic flag,
source path/checksum/locator, heading path, record ID/table, references, model/revision và version
preprocessing/chunking/metadata. Giữ nguyên chunk ID/display/embedding text từ M2.1.04.
`metadata_origin` và `approval_basis` ghi nơi lấy thông tin. `approved` trong corpus này luôn là
phê duyệt fixture giả lập, không phải phê duyệt chuyên môn y tế.

Chi nhánh và reference:

- `branch_id` chỉ là giá trị được khai báo; null có `branch_scope=unspecified`, không tự coi
  là áp dụng mọi chi nhánh. `referenced_branch_ids` là thông tin tham khảo riêng, không thay
  thế branch_id hoặc tạo giới hạn áp dụng mới.
- Reference ID phải thuộc nguồn/record allowlist; traversal có chống vòng lặp và ghi
  `referenced_record_ids` cả trực tiếp/gián tiếp. Với dịch vụ/giá/giờ/ưu đãi, gắn
  `requires_structured_lookup=true` để bước retrieval xác minh bằng nguồn SQL theo ngày truy vấn.
- Không lấy giao ngày hiệu lực của mọi reference để tự gán hiệu lực cho FAQ/tài liệu tổng hợp.
  `index_eligible` không xác nhận mọi fact trong tài liệu đều còn hiệu lực; kiểm tra nguồn chuẩn
  theo ngày/chi nhánh vẫn cần thực hiện khi truy vấn ở M2.2.

Ngày và eligibility:

- Mặc định `as_of=2026-12-08` từ snapshot, không tự dùng ngày chạy máy. Có thể truyền `--as-of`.
- PostgreSQL giữ Date như nguồn. Qdrant DATETIME dùng RFC3339 UTC+07:00: bắt đầu ngày
  `00:00:00`, ngày cuối inclusive `23:59:59.999999`; kết thúc null giữ `valid_to_unbounded=true`.
  `last_verified_at` xuất đầu ngày với `last_verified_precision=date`, không giả định biết giờ xác minh.
- Nguồn nháp/rejected/archived, chưa có hiệu lực hoặc hết hạn được gắn lý do loại; không
  tự sửa status hay xóa khỏi bản kế hoạch. Ưu đãi Markdown phải khớp ngày/nhánh của record chuẩn.
- 100 record CSV có `retrieval_route=sql`, `index_eligible=false`, lý do `structured_sql_record`.
  Giá/giờ/ưu đãi giữ SQL làm nguồn chuẩn, không tạo thêm vector cho chính record. Markdown/FAQ
  vẫn thuộc corpus vector; nếu dẫn thông tin có cấu trúc phải kiểm tra nguồn SQL khi trả lời.
- Eligibility là kết quả theo `eligibility_as_of`; index/retrieval sau này phải kiểm tra lại
  thời gian/status, không dùng cờ đã lưu như quyết định vĩnh viễn.

Kiểm tra schema **offline** theo SQLAlchemy models M1.2 và các kiểu payload index Qdrant:
column names/length/null/type, FK branch/service, primary-key record mapping, giá VND không âm,
khoảng giá không chồng nhau, ngày hợp lệ, giờ/weekday/closed, UUID và JSON payload.
Không tuyên bố đã chạy migration hoặc kiểm tra constraints trên database thật ở bước này.
Postgres chunk plan để `vector_id=null`; M2.1.07 chỉ gán sau khi chuẩn bị vector tương ứng.
Bundle JSON xuất ngày/giờ/Decimal thành chuỗi lossless; bước import phải chuyển về đúng kiểu
bằng schema, không đưa trực tiếp chuỗi JSON vào ORM như giá trị typed sẵn.

Chạy lại (dùng requirements-chunking đã cài, không thêm dependency):

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m app.check_metadata
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_metadata.py -v
```

Lệnh khác ngày phải dùng đường dẫn report/output riêng nếu muốn giữ báo cáo snapshot, ví dụ:

```powershell
& .\.venv\Scripts\python.exe -m app.check_metadata --as-of 2027-01-01 --report ../.run/metadata-2027-report.json --output ../.run/metadata-2027-bundle.json
```

Chỉ thay bundle khi tất cả bước đạt; lỗi giữ bản export cũ nếu có, cần xem status/exit code
hiện tại. Không cho report/output ghi vào dataset. Kiểm tra lại coverage của từng display span,
core, record và checksum để từ chối corpus thiếu một phần hoặc dùng chunk cũ.

Kết quả: **337 logical documents, 1.114 chunk metadata, 100 record chuẩn**;
**1.014 vector candidates và 100 SQL record chunks**, **0 lỗi**.
**19 kiểm thử metadata đạt**, gồm ngày cuối inclusive/future/expired, draft, branch null,
source/reference/record/model sai, corpus thiếu chunk, schema/type, promotion canonical,
sidecar PDF/DOCX/JSON, ID/index ổn định và bảo vệ dữ liệu gốc.

Báo cáo: [ingestion_metadata_m2.1.05.json](../reports/ingestion_metadata_m2.1.05.json).
Mẫu: [ingestion_metadata_review_m2.1.05.md](../reports/ingestion_metadata_review_m2.1.05.md).
Kế hoạch đầy đủ: `.run/ingestion/metadata_bundle.json` (Git bỏ qua).
Không ghi PostgreSQL/Qdrant, tạo embedding hoặc thay luồng chat.

## M2.1.06 — Document Embedding đã thực hiện

CLI `backend/app/embed_documents.py`; runner/cache tại `backend/app/ingestion/embedding.py`.
Policy **embedding-artifact-v1**. Dùng BKAI revision đã chốt, native CPU 2 threads, batch 2,
float32, mean pooling và chuẩn hóa L2. Chỉ tải model từ cache local, tắt remote code.
Kiểm SHA-256/size của weights trước chạy; chỉ chấp nhận Transformer + mean Pooling đã chọn.

CLI tái tạo loader → cleaning → normalization → chunking → metadata từ nguồn/checksum,
không encode trực tiếp từ JSON export cũ. Chọn **1.014 chunk vector đủ điều kiện**, bỏ qua
100 SQL record chunks. Kiểm lại approval/as_of/model/revision/PyVi/token count trước khi xử lý.
Hàm `embed_preprocessed_documents` encode chuỗi đã word-segmented, **không chạy PyVi lần nữa**;
API `embed_documents`/`embed_queries` vẫn dành cho raw text như trước.

Cache và khôi phục:

- Cache ở `.local/embeddings/<cache-space>/vectors/<key>.npz`; key bao gồm embedding text
  và fingerprint model/revision/weights, runtime files, preprocessing/PyVi, pooling/L2,
  dtype/dimension/token limit, CPU settings và phiên bản package.
- Cùng embedding text trong nhiều chunk chỉ encode một lần, vẫn giữ riêng mọi chunk ID/
  nguồn/metadata. Corpus này có **895 input khác nhau** cho **1.014 chunk**, không xóa chunk trùng text.
- Cache read dùng `allow_pickle=False`, kiểm key/checksum binary, shape/dtype, finite và L2.
  Cache hỏng được ghi nhận và tính lại; không trả vector hỏng. Thay text/embedding space sẽ
  không tái sử dụng entry cũ; đổi metadata đơn thuần vẫn dùng được vector của text không đổi.
- Lưu cache nguyên tử theo vector, checkpoint mỗi batch. Checkpoint là trạng thái quan sát,
  **không phải bằng chứng để bỏ qua tính toán**: lần chạy mới vẫn xác minh cache thực tế.
- OS file lock ngăn hai job cùng cache chạy đồng thời, tự nhả nếu process dừng. Windows có
  bounded retry khi antivirus/indexer tạm khóa file replace; hết retry giữ file cũ và báo lỗi.
- Đã gặp file checkpoint bị khóa tạm trên máy thật, bổ sung retry và tiếp tục thành công:
  lần hoàn tất dùng lại **160** vector đã lưu, encode thêm **735**, cache hỏng = **0**.
  Unit test riêng kiểm tra interruption giữa batch và resume không mất phần đã commit.

Artifact hoàn tất ở `.run/ingestion/embeddings/<job-id>/`:

- `vectors.npz`: matrix **(1014, 768)**, chunk_ids cùng thứ tự hàng và embedding_keys.
- `metadata_bundle.json`: bản metadata đầy đủ đã xác minh, gồm cả SQL record plans.
- `artifact_manifest.json`: commit marker sau khi đủ vector và đọc kiểm tra lại binary;
  có checksum files, shape/dtype, source manifest hash, canonical metadata hash và cache space.

Job ID theo input metadata/source manifest/embedding space và danh sách chunk, không theo
thời gian chạy. M2.1.07 cần kiểm commit marker + file hashes + ID mapping và hiệu lực/status
trước khi import. Khi job lỗi, cache hợp lệ vẫn dùng được; phải xem report/status mới nhất,
không coi artifact cũ là kết quả của lần chạy lỗi. Không ghi output/cache/report vào dataset.

Cài thêm nếu môi trường mới chưa có runtime:

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements-chunking.txt -r .\backend\requirements-embedding.txt
Set-Location backend
& .\.venv\Scripts\python.exe -m app.embed_documents
```

Nếu bị gián đoạn, chạy lại **cùng lệnh** để dùng cache đã xác minh. Có thể xem
`.run/ingestion/embedding_checkpoint.json`. Để giữ report lần hoàn tất và kiểm tra cache riêng:

```powershell
& .\.venv\Scripts\python.exe -m app.embed_documents --report ../reports/ingestion_embedding_resume_m2.1.06.json --checkpoint ../.run/ingestion/embedding_resume_checkpoint.json
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_embedding.py -v
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_embeddings.py -v
```

Kết quả thực tế:

- **1.014 × 768 float32**, finite, L2 norm min/max **0.9999998808 / 1.0000001192**.
- Lần hoàn tất sau khôi phục: 160 reused + 735 encoded unique; CLI **112.612 giây**,
  riêng pha job **95.751 giây**. Đây không phải thời gian full cold run từ cache rỗng.
- Chạy lại thật: **895/895 unique dùng lại, encode mới 0**, `model_loaded_this_run=false`;
  matrix và metadata file hashes giống nhau. CLI **22.564 giây**, gồm xác minh weights,
  tokenizer và tái tạo pipeline; riêng pha đọc cache/đóng gói **8.812 giây**.
- **15 kiểm thử job/cache và 13 kiểm thử embedding regression đạt**. Các unit tests dùng
  fake encoder để kiểm contract; các số vector/timing ở trên lấy từ run BKAI thật.
- Đối soát binary độc lập: đúng shape/dtype/finite/L2, 1.014 UUID theo đúng metadata selection,
  895 embedding keys khác nhau, checksum vector/metadata file đúng. Dataset vẫn đạt validator.

Báo cáo [lần hoàn tất](../reports/ingestion_embedding_m2.1.06.json),
[lần dùng lại cache](../reports/ingestion_embedding_resume_m2.1.06.json),
[mẫu và kiểm tra artifact](../reports/ingestion_embedding_review_m2.1.06.md).
Các vector/cache ở `.run/` và `.local/` được Git bỏ qua.
Đây là kiểm tra tạo/lưu vector, chưa phải đánh giá retrieval hoặc chatbot.
**Chưa ghi PostgreSQL/Qdrant, chưa bật RAG.**

## M2.1.07 — Qdrant Indexing đã thực hiện

CLI `backend/app/index_knowledge.py`, runner `backend/app/ingestion/indexing.py`;
policy **indexing-v1**. Đã ghi vào hai database native của dự án theo phê duyệt, không Docker.
Tại M2.1.07 PostgreSQL vẫn revision `0001_m12`, 23 bảng. M2.1.08 sau đó thêm 2 bảng lifecycle.

Trước khi ghi:

- Yêu cầu artifact commit marker M2.1.06 thành công; kiểm checksum vector/metadata files,
  shape/dtype/finite/L2, UUID/thứ tự hàng, embedding keys, job identity và fingerprint runtime/model.
- Kiểm weights local; tái tạo nguồn → metadata để so hash với artifact. Manifest/nội dung/
  approval/metadata/config đã đổi thì dừng, cần chuẩn bị artifact tương ứng trước.
- Kiểm PostgreSQL migration head và Qdrant collection dense768/Cosine, bm25 IDF,
  metadata không gian embedding, kiểu payload indexes. Không recreate/reset collection.
- Thêm KEYWORD indexes cho ingestion_owner/status, artifact job và embedding space.

Import SQL:

- Trong một transaction, theo thứ tự FK: branches → services → working_hours → service_prices
  → promotions → documents → document_chunks. Advisory transaction lock + local OS lock
  ngăn các job import cùng dự án chạy đè nhau.
- Insert mới bằng PK ổn định; row đã tồn tại chỉ được giữ nếu toàn bộ giá trị kế hoạch khớp.
  Khác nội dung thì báo lỗi để xử lý ở M2.1.08, không tự overwrite/delete.
- 337 logical document rows, 1.114 chunk rows; 1.014 chunk có `vector_id=UUID(chunk_id)`;
  100 SQL record chunks có vector_id null. Giữ nguyên record IDs, display content, version,
  kiểu Decimal/Date/Time và metadata từ artifact đã xác minh.
- Không sửa các bảng hội thoại/SCM, employees hoặc logging/evaluation.

Ghi Qdrant và phục hồi:

1. Preflight các ID: chỉ chấp nhận point đã khớp vector/payload của cùng artifact và owner
   `careconnect-baseline-kb-v1`. ID va chạm dữ liệu khác bị từ chối; không ghi đè dữ liệu khác owner.
   Có owned point ngoài selection mới cũng dừng để dành workflow M2.1.08, không tự dọn.
2. Upsert point mới theo batch 64, dense vector và payload đầy đủ, trạng thái `pending`, `wait=True`.
   Vector có sẵn khớp thì không upsert lại. Sparse bm25 vẫn chỉ là cấu hình, chưa sinh sparse vector.
3. Commit transaction SQL sau khi toàn bộ point cần thiết đã có; sau commit mới chuyển
   point pending thành `ready`. Payload có owner/job/space, hash payload/vector và policy version.
4. Nếu lỗi trước commit, SQL rollback; các point pending đã ghi vẫn ở Qdrant và bị loại bởi
   ready filter. Nếu lỗi sau commit nhưng trước activation, row SQL giữ nguyên, point vẫn pending.
   Chạy lại cùng artifact kiểm tra rồi tiếp tục, không tạo ID mới hoặc nhân đôi rows.

Đây là **cơ chế phục hồi giữa hai hệ thống**, không phải distributed transaction nguyên tử.
Consumer phải dùng `ready_filter` (owner + ready + approved + vector route + ngày hiệu lực động),
không truy vấn mọi point không filter. Trong M2.2 còn cần xác minh fact có cấu trúc qua SQL,
đặc biệt branch_scope=unspecified và requires_structured_lookup; static index_eligible không
thay thế kiểm tra ngày/status khi trả lời.
[Qdrant filtering](https://qdrant.tech/documentation/search/filtering/) hỗ trợ kết hợp các điều kiện payload/date/null.

Kết quả native application:

| Thành phần | Số lượng sau import |
| --- | ---: |
| branches / services | 3 / 25 |
| working_hours / service_prices / promotions | 21 / 45 / 6 |
| documents / document_chunks | 337 / 1.114 |
| Qdrant ready dense points | 1.014 |

Đã đọc đối soát payload, vector và links; 3 exact-vector queries đạt; 3 truy vấn tiếng Việt
bằng BKAI thật có kết quả top-5. SQL smoke lấy giá chuẩn SVC001/BR001 = 180000 VND theo snapshot.
Các query smoke không phải benchmark held-out hoặc cam kết chất lượng chatbot.
Không encode lại corpus; chỉ encode 3 query smoke, không gọi Gemini.

Lần đầu: SQL thêm 1.551 rows thuộc 7 bảng, Qdrant thêm 1.014 points; CLI **25.787 giây**.
Chạy lại thật: **SQL inserted = 0 ở cả 7 bảng**, Qdrant inserted = **0**, unchanged = **1.014**,
counts và links giữ nguyên; CLI **21.057 giây**. Không có pending cần phục hồi trong run ứng dụng.

**9 kiểm thử đạt**, gồm **5 integration tests trên PostgreSQL/Qdrant thật** trong schema/collection
UUID riêng của `careconnect_test`: import/rerun; lỗi sau batch Qdrant (SQL rollback, 64 pending rồi
recover); lỗi sau SQL commit (1.014 pending rồi recover, không thêm SQL row); xung đột SQL;
xung đột point khác owner. Môi trường test được dọn, không downgrade schema ứng dụng.
4 unit tests kiểm ready filter, exact-row semantics và artifact path/checksum.

Chạy lại ứng dụng:

```powershell
Set-Location D:\careconnect-ai
& .\scripts\start-databases.ps1
Set-Location backend
& .\.venv\Scripts\python.exe -m app.index_knowledge
```

Artifact mặc định lấy từ report embedding thành công M2.1.06; có thể truyền `--artifact-dir`.
Để giữ report lần đầu và ghi report rerun riêng:

```powershell
& .\.venv\Scripts\python.exe -m app.index_knowledge --report ../reports/ingestion_indexing_rerun_m2.1.07.json --checkpoint ../.run/ingestion/indexing_rerun_checkpoint.json
$env:RUN_INDEXING_TESTS='1'
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_indexing.py -v
```

Tests cần database native và artifact đã chuẩn bị; nếu không bật flag thì chỉ chạy unit tests.
Kiểm tra `.run/ingestion/indexing_checkpoint.json` khi có lỗi. Khắc phục nguyên nhân rồi chạy
lại cùng artifact. Job không tự xóa rows/points hoặc thay dữ liệu đã khác nội dung.

Báo cáo: [lần import](../reports/ingestion_indexing_m2.1.07.json),
[chạy lại](../reports/ingestion_indexing_rerun_m2.1.07.json),
[đối soát đầy đủ chỉ đọc và dọn test](../reports/ingestion_indexing_verification_m2.1.07.json),
[mẫu truy vấn và kết quả](../reports/ingestion_indexing_review_m2.1.07.md).
Chat vẫn là SCM demo, **chưa nối Baseline RAG Engine/Gemini**.

## M2.1.08 — Document Update & Re-indexing đã thực hiện

CLI `backend/app/update_knowledge.py`, runner `backend/app/ingestion/updates.py`;
policy **updates-v1**. Hai bảng mới qua migration `0002_m218`:
`knowledge_ingestion_state` giữ snapshot/ownership/registry hiện hành,
`knowledge_ingestion_runs` giữ journal prepared → sql_committed → completed.
Migration additive, không thay dữ liệu trong 23 bảng cũ. Head có 25 bảng; Alembic check đạt.

Nguồn cập nhật phải là một **snapshot đầy đủ**, có allowlist/checksum/metadata và artifact embedding
đã chuẩn bị ở M2.1.06. CLI kiểm lại nguồn hiện tại bằng pipeline, model space và commit marker.
Không dùng danh sách thiếu file do parse lỗi như yêu cầu xóa corpus. Source mất/parse lỗi phải
sửa trước; chỉ nguồn thật sự rút khỏi snapshot hợp lệ mới được tính là removed.

Quy tắc phiên bản và phạm vi:

- Nội dung/metadata của một document thay đổi thì source entry và front matter phải có version
  cao hơn bản đang quản lý; không tự ghi đè cùng version. Nguồn PDF/DOCX/JSON tăng version
  trong document_metadata tương ứng. CSV dùng version của file cho các record envelopes.
- Version 1 giữ nguyên UUID M2.1.04; version > 1 đưa version vào chunk identity để lưu được
  lịch sử mà không va PK chunk. Re-add một logical ID đã archived phải dùng version cao hơn lịch sử.
- Tài liệu không đổi giữ point/vector/payload gốc; không rewrite toàn bộ collection chỉ vì job ID mới.
  Văn bản không đổi của document phiên bản mới vẫn dùng vector cache khi chuẩn bị artifact.
- Source bị rút: archive Document hiện hành, giữ lịch sử và content chunk, gỡ vector_id rồi
  dọn point khỏi active index. Không hard-delete documents/chunks hoặc hội thoại.
- Record CSV thêm/sửa được kiểm kiểu/FK và cập nhật nếu SQL cũ vẫn khớp snapshot thuộc ownership.
  Record rút khỏi nguồn **giữ row vật lý cho lịch sử/FK**, nhưng bỏ khỏi registry hiện hành.
  `active_record_filter(connection, Model)` cung cấp SQL predicate theo PK (cả working_hours
  khóa ghép); M2.2 phải dùng predicate này cùng điều kiện nghiệp vụ/ngày, không query row đã rút.
- Hết hiệu lực hoặc draft/withdrawn: bỏ point không đủ điều kiện. Document phụ thuộc vào
  reference document hết hiệu lực/chưa duyệt cũng bị suppress theo chuỗi reference cho tới khi
  được rà soát. Đây là quy tắc thận trọng; không thay fact/status của nguồn để ép nó thành eligible.
- Không trộn model space mới vào collection hiện tại; model migration cần collection tương thích
  riêng. Cơ chế này xử lý lifecycle của corpus với BKAI đã chốt.

Publish và phục hồi:

1. Plan diff theo logical document, version, source hash, chunk, record và active point IDs.
   Kiểm SQL hiện hành với snapshot, cả các chunk ngoại lai dưới document version đang quản lý;
   có chỉnh tay hoặc point/row va chạm ngoài ownership thì dừng, không tự overwrite/delete.
2. Bootstrap lần đầu chỉ nhận baseline M2.1.07 đã đối soát thành công. Sau đó registry trong
   PostgreSQL là nguồn xác định ownership, không dựa vào checkpoint file để bỏ qua kiểm tra.
3. Commit journal `prepared` trước khi stage point mới `pending`. Quarantine point cũ cần thay/
   rút thành `retiring` trước SQL switch để nó không tiếp tục trả lời sau khi nguồn đã đổi.
   Document không đổi vẫn ready; document đang thay có thể tạm thời không truy vấn được.
4. Một SQL transaction cập nhật record, archive phiên bản cũ, insert version/chunk mới,
   chuyển corpus state và journal sang `sql_committed`. Giữ advisory session lock xuyên các phase.
5. Kích hoạt point mới ready; chỉ sau đó xóa đúng point retiring có ID/payload/vector/owner
   khớp journal cũ. Chỉ dọn dữ liệu của chính ingest owner, không reset/delete collection.
6. Lỗi bị bắt trước commit: SQL rollback, cố gắng trả point cũ về ready. OS crash có thể để
   retiring tạm thời cho tới khi resume; journal vẫn đủ thông tin. Lỗi sau commit: không đưa
   version cũ trở lại; rerun hoàn tất activation/cleanup còn lại rồi đánh dấu completed.

Đây vẫn là giao thức recovery, không phải distributed transaction nguyên tử. Chưa có journal
repair/rollback tùy ý sang artifact khác: có run dang dở thì phải resume đúng target trước.
Giữ các thư mục artifact được registry/journal tham chiếu; chúng là snapshot kiểm tra lịch sử.

Chạy trên corpus hiện tại (đã thực hiện, không có thay đổi nguồn):

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m alembic upgrade head
& .\.venv\Scripts\python.exe -m app.update_knowledge --report ../reports/ingestion_updates_plan_m2.1.08.json
& .\.venv\Scripts\python.exe -m app.update_knowledge --apply
```

Khi có snapshot mới, chuẩn bị artifact vào đường dẫn/report riêng để giữ baseline lịch sử:

```powershell
& .\.venv\Scripts\python.exe -m app.embed_documents --dataset-root D:\careconnect-ai\.run\candidate-dataset --report ../.run/candidate-embedding-report.json
& .\.venv\Scripts\python.exe -m app.update_knowledge --dataset-root D:\careconnect-ai\.run\candidate-dataset --artifact-dir PATH_TO_NEW_ARTIFACT --report ../.run/candidate-update-plan.json
& .\.venv\Scripts\python.exe -m app.update_knowledge --dataset-root D:\careconnect-ai\.run\candidate-dataset --artifact-dir PATH_TO_NEW_ARTIFACT --apply --report ../.run/candidate-update-result.json
```

`PATH_TO_NEW_ARTIFACT` lấy từ artifact_dir trong candidate embedding report. Lần bootstrap đầu
nếu baseline không ở đường dẫn mặc định, truyền `--baseline-artifact-dir` đúng bản đã index.
Mặc định lệnh chỉ lập plan; `--apply` mới publish. Khi lỗi, chạy lại cùng dataset/target artifact.
CLI không tự sửa manifest, checksum, tăng version hoặc cập nhật nguồn chuẩn thay người soạn.

Kết quả ứng dụng:

- Plan: 337 document không đổi, 0 add/update/remove, 1.014 vector không đổi.
- Apply/rerun đều **no_changes**, không sửa rows business/document/chunk, 0 upsert/delete vector,
  không encode corpus. Một row registry bootstrap được tạo; không cần journal update vì không đổi.
  Trường `sql_changes=0` của kết quả no-op nói về corpus, không tính migration/registry bootstrap.
- Registry có 337 source envelopes, 1.114 chunks, 100 records hiện hành; Qdrant 1.014 ready;
  0 withdrawn record và 0 unfinished run trên ứng dụng.
- **10 native lifecycle cases đạt** trong các lượt chạy riêng: thêm/sửa/rút document, expiry/
  reference suppression, lỗi trước/sau commit, dữ liệu ngoại lai, no-op/registry, version guard,
  CSV update/withdraw và chunk ngoài ownership. Fixture text mới encode bằng BKAI thật.
- **15 chunking tests + 11 PostgreSQL regression/migration tests đạt**; tổng 36 test liên quan.
  Test migration upgrade/downgrade/re-upgrade chỉ trên careconnect_test, không downgrade app.
  Đã kiểm SQL active predicate trên đủ 5 bảng nguồn và dọn namespace/collection test.

Test lifecycle khi cần chạy lại (dùng schema/collection UUID riêng):

```powershell
$env:RUN_UPDATE_TESTS='1'
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_ingestion_updates.py -v
```

Báo cáo [plan](../reports/ingestion_updates_plan_m2.1.08.json),
[apply](../reports/ingestion_updates_m2.1.08.json),
[rerun](../reports/ingestion_updates_rerun_m2.1.08.json),
[đối soát](../reports/ingestion_updates_verification_m2.1.08.json),
[bàn giao](../reports/ingestion_updates_review_m2.1.08.md).

**M2.1 Knowledge Ingestion hoàn tất cả 8 bước.** M2.2 đã hoàn thành sau đó, nối retrieval/context/Gemini/citation vào chat; xem [checklist M2.2](m2.2-checklist.md).
