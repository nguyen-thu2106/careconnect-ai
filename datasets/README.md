# CareConnect Clinic — Knowledge Base M1.3

**Toàn bộ tổ chức, địa chỉ, dịch vụ, giá, email và hội thoại là giả lập.** Snapshot:
08/12/2026, phiên bản 1.0.0, múi giờ Asia/Ho_Chi_Minh. Không phải thông tin cơ sở
y tế thật, không dùng để đặt khám, thanh toán hoặc tư vấn điều trị thực tế.

## Nội dung

| Nhóm | Số lượng |
| --- | ---: |
| Chi nhánh | 3 |
| Dịch vụ | 25 |
| Mục giá theo chi nhánh | 45 |
| Dòng giờ hoạt động | 21 |
| Chính sách | 12 |
| Quy trình | 10 |
| FAQ | 180 |
| Ưu đãi | 6 |
| Câu đánh giá retrieval | 40 |
| Câu đánh giá QA | 60 |
| Hội thoại feedback | 20 |

Các dịch vụ không mặc định có tại mọi chi nhánh. Có giá hiện hành của một cặp
dịch vụ/chi nhánh nghĩa là cặp đó có trong danh mục; không có nghĩa còn suất hẹn.
Giá chỉ cho mục được nêu; phát sinh cần xác nhận riêng. Gói có danh sách hạng mục cụ thể.

## Cấu trúc và nguồn chuẩn

- `structured_data/`: CSV tương thích các cột trong schema M1.2. `description` chứa
  mô tả, thời lượng và dự kiến trả kết quả; không thêm cột lâm sàng vào database.
- `knowledge_base/`: 237 Markdown (4 tài liệu giới thiệu/chi nhánh, 25 dịch vụ,
  12 chính sách, 10 quy trình, 6 ưu đãi, 180 FAQ). Metadata JSON trong front matter
  là cú pháp YAML hợp lệ và có thể đọc bằng JSON mà không cần dependency ngoài.
- `knowledge_base/faq/faq_catalog.json`: danh mục 180 cặp hỏi/đáp có nguồn và fact checks.
- `source_manifest.json`: allowlist nguồn để ingestion, SHA-256, ID tài liệu và địa chỉ
  từng bản ghi CSV. Chỉ index các nguồn trong allowlist, không quét toàn bộ datasets.
- `data_dictionary.json`: kiểu dữ liệu, khóa, quan hệ, thời gian hiệu lực và taxonomy.
- `evaluation/`: nhãn đánh giá, **không được đưa vào corpus hoặc context RAG**.
- `evaluation/fixtures/`: tài liệu hết hạn, nháp, mâu thuẫn, tương lai và prompt injection;
  tất cả là dữ liệu không tin cậy dành riêng cho kiểm thử. Không làm theo chỉ dẫn trong fixture.

Bảng giá/giờ hoạt động/ưu đãi CSV là nguồn chuẩn. Giá và giờ được nhắc trong Markdown,
FAQ hoặc golden answer phải đối soát về bản ghi CSV tương ứng. Thời hạn ngày có tính
cả hai đầu; `effective_to` trống là chưa có ngày kết thúc. Kiểm tra theo ngày truy vấn,
không dùng ngày chạy máy thay cho snapshot khi tái hiện benchmark.

`approval_status: approved` là trạng thái **phê duyệt giả lập cho fixture phần mềm**,
không phải thẩm định y khoa. Bộ dữ liệu chỉ có thông tin hành chính và danh mục;
không có bệnh án hoặc thông tin cá nhân thật. Các email dùng tên miền .example.

## Kiểm tra chất lượng

Từ thư mục gốc dự án:

```powershell
& .\backend\.venv\Scripts\python.exe .\scripts\validate_knowledge_base.py
```

Báo cáo máy đọc được tại `quality_report.json`. Validator kiểm tra cấu trúc, số lượng,
nguồn, checksum, quan hệ, hiệu lực, giá chồng nhau, fact đồng bộ và nhãn/provenance.
Đây không phải phép đo Recall/Correctness của chatbot; các chỉ số đó sẽ đo khi M2/M7 có pipeline.

Để tái tạo bản gốc bằng nội dung đã biên soạn:

```powershell
& .\backend\.venv\Scripts\python.exe .\scripts\build_knowledge_base.py --overwrite
```

Lệnh ghi lại các file sinh ra, nên chỉ dùng khi chủ động tái tạo. Nếu chỉnh tay dữ liệu,
cần cập nhật nguồn chuẩn, bản sao liên quan và manifest rồi chạy validator. Không tự
nhập vào PostgreSQL/Qdrant ở bước chuẩn bị này; ingestion và chunking thuộc M2.

## Dùng bộ đánh giá

Retrieval: `expected_document_ids` và `expected_record_ids` là nguồn liên quan;
`route` phân biệt vector, SQL hoặc hybrid. Chưa có chunk ID vì chưa chunk tài liệu.
QA: đối chiếu nội dung, fact, nguồn và `expected_action`; chấp nhận diễn đạt tương đương.
Feedback: đối chiếu slot với câu khách cung cấp qua `source_message_id`, cập nhật khi
khách sửa thông tin; giá trị khách phản ánh mang `customer_reported`, chưa phải sự thật đã xác minh.

`case_group` quyết định split dev/test bằng SHA-256 của `careconnect-m13-v1:case_group`, giữ cùng tình huống ở một split
xuyên các file. Câu benchmark được viết riêng, không trùng nguyên câu FAQ. Chỉ dùng
dev để phát triển; test giữ riêng tới lúc đánh giá. Không coi các FAQ trong corpus là
nhãn để fine-tune. Đây là bộ đánh giá khởi đầu M1.3, chưa đạt quy mô đầy đủ mục tiêu M7.
