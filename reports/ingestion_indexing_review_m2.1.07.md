# M2.1.07 — Kết quả import và truy vấn thử

Database native, snapshot 08/12/2026. Đã import 100 structured records, 337 documents, 1.114 chunks vào PostgreSQL; 1.014 dense vector ready vào clinic_knowledge. Corpus embedding lấy lại từ artifact M2.1.06, không tính lại.

Lần chạy lại thật: SQL inserted=0 trên cả 7 bảng; Qdrant inserted=0, unchanged=1014. Schema vẫn 0001_m12. Không ghi đè dữ liệu khác nội dung hoặc xóa points/rows.

## Đối soát

```json
{
  "sql_counts": {
    "branches": 3,
    "services": 25,
    "service_prices": 45,
    "working_hours": 21,
    "promotions": 6,
    "documents": 337,
    "document_chunks": 1114
  },
  "ready_points": 1014,
  "verified_vectors": 1014,
  "exact_vector_queries": 3,
  "payloads_and_links": "passed"
}
```

## SQL smoke

```json
{
  "service_id": "SVC001",
  "branch_id": "BR001",
  "price": "180000",
  "currency": "VND"
}
```

## Truy vấn tiếng Việt qua BKAI và Qdrant

Đây là smoke test kết nối/truy vấn, chưa phải benchmark chất lượng RAG. Chat chưa gọi Gemini hoặc dùng các kết quả này để trả lời.

### Tôi gửi yêu cầu đặt lịch qua chat thì lịch đã được xác nhận chưa?

```json
[
  {
    "chunk_id": "cfeadd23-4bac-5661-99f6-a26bc5628f4f",
    "document_id": "DOC-FAQ-125",
    "score": 0.7321169,
    "content_preview": "## Câu hỏi\n\nGửi yêu cầu qua chat có nghĩa là lịch đã được xác nhận chưa?"
  },
  {
    "chunk_id": "9ca82879-31ff-51b9-80d6-f8cf7881307d",
    "document_id": "DOC-POL-001",
    "score": 0.7304691,
    "content_preview": "## confirmation — Gửi yêu cầu qua chat có nghĩa là lịch đã được xác nhận chưa?\n\nChưa. Chat hoặc email chỉ ghi nhận yêu cầu. Lịch chỉ được xác nhận khi nhân viên gửi mã hẹn, chi nhánh, dịch vụ và thời gian cụ thể; không suy ra xác nhận từ ph"
  },
  {
    "chunk_id": "061490c3-1b8a-5e23-aced-78f88e9576d4",
    "document_id": "DOC-FAQ-125",
    "score": 0.6253849,
    "content_preview": "## Trả lời\n\nChưa. Chat hoặc email chỉ ghi nhận yêu cầu. Lịch chỉ được xác nhận khi nhân viên gửi mã hẹn, chi nhánh, dịch vụ và thời gian cụ thể; không suy ra xác nhận từ phản hồi tự động."
  },
  {
    "chunk_id": "3c187565-a994-540c-8100-d91a9c1b1471",
    "document_id": "DOC-FAQ-125",
    "score": 0.59313357,
    "content_preview": "# Gửi yêu cầu qua chat có nghĩa là lịch đã được xác nhận chưa?\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá."
  },
  {
    "chunk_id": "4478f898-ce29-5e45-8389-510d738be708",
    "document_id": "DOC-SVC003",
    "score": 0.54304135,
    "content_preview": "## Đặt lịch và thông tin phát sinh\n\nYêu cầu gửi qua chat/email chưa phải lịch đã xác nhận. Mức giá áp dụng cho đúng dịch vụ trong danh mục; dịch vụ ngoài gói hoặc phát sinh phải được nhân viên báo và xác nhận riêng."
  }
]
```

### Tôi muốn phản ánh trải nghiệm dịch vụ.

```json
[
  {
    "chunk_id": "e687622b-2f44-5651-ba71-ffb42979f463",
    "document_id": "DOC-POL-007",
    "score": 0.5253954,
    "content_preview": "## information — Phản ánh trải nghiệm cần những thông tin nào?\n\nGhi nhận nội dung xảy ra, chi nhánh, thời điểm, ảnh hưởng và mong muốn của khách nếu khách sẵn sàng cung cấp. Không hỏi lại thông tin đã có. Thông tin phản ánh mang trạng thái "
  },
  {
    "chunk_id": "3e2b8a75-a543-5f3a-856d-a031b2401ac6",
    "document_id": "DOC-FAQ-144",
    "score": 0.49036956,
    "content_preview": "# Phản ánh trải nghiệm cần những thông tin nào?\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá."
  },
  {
    "chunk_id": "08dc3d3b-c48f-550c-afe1-6e9e0e4777c5",
    "document_id": "DOC-FAQ-144",
    "score": 0.47446376,
    "content_preview": "## Câu hỏi\n\nPhản ánh trải nghiệm cần những thông tin nào?"
  },
  {
    "chunk_id": "e793aaf9-5076-5d39-abc1-a807b5a954f3",
    "document_id": "DOC-PROC-007",
    "score": 0.3626888,
    "content_preview": "## Các bước\n\n1. Nhận diện phản hồi tiêu cực và ghi lại nội dung khách phản ánh theo ngôn ngữ trung lập.\n2. Trích xuất chi nhánh, thời điểm, sự việc, ảnh hưởng và mong muốn đã có; chỉ hỏi bổ sung phần cần thiết.\n3. Khi khách sửa thông tin, c"
  },
  {
    "chunk_id": "c13f430c-9258-5b56-a456-f176843e7d23",
    "document_id": "DOC-FAQ-141",
    "score": 0.3572964,
    "content_preview": "# Tôi đã chờ hơn 30 phút dù có lịch thì phản ánh ở đâu?\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá."
  }
]
```

### Làm thế nào để gửi yêu cầu xóa dữ liệu cá nhân?

```json
[
  {
    "chunk_id": "74809871-3f74-5b95-bcd1-00464dbc5877",
    "document_id": "DOC-FAQ-147",
    "score": 0.42693394,
    "content_preview": "## Câu hỏi\n\nTôi muốn đề nghị xóa thông tin hội thoại thì làm thế nào?"
  },
  {
    "chunk_id": "9860ef04-4dc2-5606-a4f5-731f675cb791",
    "document_id": "DOC-POL-008",
    "score": 0.38502374,
    "content_preview": "## deletion — Tôi muốn đề nghị xóa thông tin hội thoại thì làm thế nào?\n\nGửi yêu cầu trong chat; nhân viên có quyền sẽ xác minh và xử lý theo quy trình riêng tư. Chatbot không tự tuyên bố đã xóa dữ liệu khi chưa có xác nhận thao tác thành c"
  },
  {
    "chunk_id": "d3f5c07e-2afe-5f3b-809e-f2ce10001ad2",
    "document_id": "DOC-PROC-009",
    "score": 0.3136388,
    "content_preview": "## Các bước\n\n1. Ghi nhận khách muốn xem, sửa hoặc đề nghị xóa thông tin nào trong phạm vi hội thoại.\n2. Không yêu cầu ảnh giấy tờ, mật khẩu hoặc thông tin ngân hàng trong chat.\n3. Chuyển nhân viên có quyền xác minh và xử lý; không gửi ghi c"
  },
  {
    "chunk_id": "c045aa68-1c0d-5228-b24a-95d126255abb",
    "document_id": "DOC-FAQ-147",
    "score": 0.2515949,
    "content_preview": "# Tôi muốn đề nghị xóa thông tin hội thoại thì làm thế nào?\n\n> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá."
  },
  {
    "chunk_id": "7aacf302-3483-5002-83d2-24e9bde3fddd",
    "document_id": "DOC-FAQ-143",
    "score": 0.23624548,
    "content_preview": "## Câu hỏi\n\nBao lâu thì khiếu nại được phản hồi lần đầu?"
  }
]
```

## Kiểm thử và phục hồi

9 kiểm thử đạt, gồm 5 native integration tests trong namespace test riêng. Đã xác nhận SQL rollback khi lỗi sau batch Qdrant và recovery từ 64 pending; lỗi sau SQL commit cũng recover đủ 1.014 pending mà không nhân đôi SQL rows. SQL conflict và point khác owner không bị ghi đè.

Consumer cần ready_filter: owner/ready/approved/vector route và ngày hiệu lực động. M2.1.08 sẽ thực hiện vòng đời thêm/sửa/xóa và re-index; Baseline RAG Engine chưa được nối vào chat.
