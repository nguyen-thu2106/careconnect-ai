# M2.2 — Baseline RAG Engine

Hoàn thành ngày 08/12/2026. Chạy native Windows với frontend/backend riêng, PostgreSQL 5433 và Qdrant 6333. Dữ liệu phòng khám là giả lập.

Luồng chat mặc định đã nâng cấp ở [M3.1 Query Understanding](m3.1-setup.md) ngày 09/12/2026. Các chi tiết dưới đây mô tả baseline V1; xem M3.1 cho history, lease, frontend timeout và engine selector hiện tại.

## Chạy và sử dụng

Làm theo ba terminal trong [README](../README.md): khởi động database, backend 8000, frontend 5173. Runtime embedding cần cài theo [embedding-setup.md](embedding-setup.md). Mở http://127.0.0.1:5173, tạo phiên và hỏi một câu độc lập, chẳng hạn “Giá khám tổng quát tại chi nhánh BR001 là bao nhiêu?”. Mở phần nguồn dưới câu trả lời để xem bằng chứng.

Gemini key nằm trong **`D:\careconnect-ai\.env`, dòng `GEMINI_API_KEY=`**. Dán key sau dấu `=`, lưu rồi khởi động lại backend. Không đưa key vào frontend. Máy hiện tại đã có key và đã gọi API thành công. `GEMINI_MODEL=gemini-flash-lite-latest`; lần thử thật được provider trả về `gemini-3.5-flash-lite`. Alias có thể đổi theo provider.

`GET /health/rag` kiểm tra cấu hình mà không gọi Gemini; `loaded=false` trước truy vấn đầu tiên là bình thường vì BKAI được nạp khi cần. Có thể khởi động lại backend dự án bằng `scripts/restart-backend.ps1`.

## Chín phần đã triển khai

| Mã | Thành phần | Hành vi |
| --- | --- | --- |
| M2.2.01 | Embedding Service | Dùng lại BKAI pinned, NFC/PyVi chung với document; singleton CPU 2 threads, không nạp lại mỗi câu. |
| M2.2.02 | Dense Retriever | Qdrant dense retrieval, kiểm registry và đối soát tài liệu/chunk với SQL. |
| M2.2.03 | Cosine Similarity Search | Exact cosine, kiểm lại điểm với vector query; bỏ nguồn chưa duyệt, hết hạn hoặc không còn hiện hành. |
| M2.2.04 | Top-K Retrieval | K mặc định 5, cho phép 1–10; overfetch tối đa 100, khử trùng nội dung, tối đa 2 chunk/document. |
| M2.2.05 | Context Builder | SQL là bằng chứng giá/giờ/khuyến mãi; kiểm references, chi nhánh, tính hiện hành; tối đa 12 nguồn. |
| M2.2.06 | Prompt Template | Tiếng Việt, phạm vi hành chính; câu hỏi/tài liệu là dữ liệu không tin cậy; không tự xác nhận đặt lịch. |
| M2.2.07 | Gemini Answer Generation | REST generateContent với JSON schema, xử lý quota/timeout/5xx; thiếu bằng chứng thì hỏi lại và không gọi Gemini. |
| M2.2.08 | Source Citation | S1…S12; kiểm ID trích dẫn, bổ sung ID còn thiếu trong câu trả lời, kiểm số tiền theo nguồn SQL được trích. |
| M2.2.09 | Chat API | POST /api/v1/chat, session/token, lưu kết quả và nguồn, polling và giao diện xem nguồn. |

Ngưỡng `RAG_MIN_SCORE=0.25` là giá trị khởi đầu, **chưa hiệu chỉnh và không phải xác suất đúng**. `RAG_CONTEXT_MAX_CHARS=12000` giới hạn ký tự, không phải token Gemini. Usage token thực tế được lưu từ phản hồi API. `RAG_TOP_K=5` là mặc định.

Retriever chỉ dùng corpus ready/approved thuộc ownership dự án, kiểm ngày hiệu lực theo giờ Việt Nam và registry hiện hành. SQL dùng active-record predicate, kiểm lại giá trị với snapshot; không suy diễn bản ghi không có branch là áp dụng toàn hệ thống. Hệ thống chặn khi có cập nhật KB dang dở và kiểm lại phiên bản corpus sau sinh câu trả lời, trước khi công bố trong transaction. M2.2 không thay đổi corpus M2.1.

## API và lưu hội thoại

Tạo phiên qua SCM API hiện có, lấy `conversation_id` và `session_token`. Gửi header `Authorization: Bearer <session_token>` tới:

```http
POST /api/v1/chat
Content-Type: application/json

{
  "conversation_id": "<UUID của phiên>",
  "client_message_id": "<UUID mới cho một câu hỏi>",
  "content": "Giờ làm việc của chi nhánh BR001?",
  "top_k": 5,
  "branch_id": "BR001"
}
```

`top_k` và `branch_id` tùy chọn; nội dung 1–2.000 ký tự, vẫn phải vừa giới hạn tokenizer BKAI. Kết quả chứa `answer`, `action`, `source_ids`, `sources`, `run_id`, ID tin và diagnostics. Nguồn có nội dung, vị trí, phiên bản/ngày đối soát; nguồn SQL có record có cấu trúc. Endpoint `GET /api/v1/chat/sources/{run_id}/{source_id}` yêu cầu token của đúng phiên, chỉ đọc bằng chứng đã lưu. Không nhận đường dẫn/URL tùy ý.

UI dùng `/api/v1/chat`. Endpoint gửi tin SCM cũ được giữ cho hợp đồng transport cũ, vẫn trả lời demo cố định. Polling SCM hiện trả lại nguồn của tin AI RAG.

Các mã lỗi gồm 401 thiếu token, 403 sai phiên, 410 phiên hết hạn, 409 đang xử lý/ID xung đột/lease bị thay thế, 422 đầu vào sai hoặc query quá dài, 503 quota/công suất/corpus chưa sẵn sàng, 502 phản hồi không hợp lệ, 504 timeout. Không chuyển body lỗi provider hoặc bí mật ra client.

Một phiên chỉ xử lý một câu tại một thời điểm; toàn process tối đa hai lượt. Reservation lease 180 giây, tối đa 5 lần thử cùng ID. Lỗi có thể thử lại với **cùng client_message_id**: không nhân đôi tin khách/câu trả lời đã công bố. ID dùng lại với nội dung hoặc tùy chọn khác trả 409. Worker hết lease không được công bố kết quả muộn. Không giữ connection/transaction DB trong lúc chờ Gemini. Provider có thể đã nhận một yêu cầu bị mất phản hồi mạng; cơ chế này không đảm bảo provider chỉ tính một lượt gọi trong mọi trường hợp.

HTTP Gemini timeout 45 giây/lần, chỉ thử lại một lần sau 1 giây cho 500/502/503/504; không tự thử lại timeout/quota. Frontend chờ tối đa 120 giây, lưu ID đang chờ trong sessionStorage để reload/poll phục hồi. Token cũng nằm trong sessionStorage của tab; nguồn chỉ được đọc qua API có xác thực. Phiên mặc định 1 giờ.

Dùng các bảng hiện có `RagRun`, `RetrievalLog`, `ProcessedMessage` và JSON kết quả; không thêm migration. Head vẫn `0002_m218`, 25 bảng. RetrievalLog lưu thứ hạng dense; ProcessedMessage lưu đáp án và nguồn để phát lại kết quả. Khóa API chỉ nằm trong header gọi Google phía server.

## Kiểm tra và bằng chứng

48 backend tests đạt: 11 RAG unit, 9 RAG PostgreSQL integration, 11 database regression/migration, 17 SCM. Migration test chỉ dùng database test. Các kiểm thử dùng fake generator không chứng minh chất lượng câu trả lời thật.

Chạy riêng các nhóm từ thư mục `backend`:

```powershell
$env:RUN_RAG_TESTS='1'
$env:RUN_DATABASE_TESTS='1'
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_rag.py -v
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_rag_chat_integration.py -v
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_database_integration.py -v
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_scm.py -v
```

Từ thư mục gốc, `backend/.venv/Scripts/python.exe scripts/check_rag_retrieval.py` kiểm 6 hợp đồng readonly bằng BKAI thật, không Gemini. `scripts/smoke_rag_api.py`, `app.check_rag` và frontend `npm.cmd run test:e2e` **gọi Gemini thật và sử dụng quota**, cần dịch vụ đang chạy. Build và lint frontend đã đạt.

- [6 hợp đồng retrieval/context](../reports/rag_retrieval_contracts_m2.2.json).
- [API thật: hai câu, idempotency, polling và cô lập phiên](../reports/rag_api_smoke_m2.2.json).
- [6 nhóm browser E2E, desktop/mobile, mất mạng, mất ACK và reload](../reports/rag_e2e_m2.2.json).
- [UI phục hồi lỗi validation](../reports/rag_ui_validation_m2.2.json).
- [Một fixture prompt injection gọi thật](../reports/rag_injection_smoke_m2.2.json); đây là một ca thử, không đảm bảo chống mọi injection.
- [Lần kiểm tra trực tiếp cuối](../reports/rag_final_live_m2.2.json).

Lần smoke đầu có hai câu đạt và một câu timeout; giữ nguyên [báo cáo ban đầu](../reports/rag_smoke_m2.2.json). Câu về xóa dữ liệu đã [thử lại thành công](../reports/rag_retry_smoke_m2.2.json); hệ thống chỉ hướng dẫn quy trình, không thực hiện xóa. Đã tăng timeout và thêm retry 5xx có giới hạn sau quan sát lỗi thật.

Đây là baseline dùng câu hỏi độc lập. Chưa viết lại câu hỏi theo lịch sử, chưa hybrid/BM25/rerank/routing nâng cao. Trích dẫn hợp lệ và kiểm số tiền không chứng minh toàn bộ câu trả lời đúng ngữ nghĩa. **M2.3 đã đánh giá baseline ngày 09/12/2026**; xem [báo cáo kết quả và hạn chế](../reports/baseline_m2.3/README.md). Chưa có SLA hoặc đánh giá quy mô đầy đủ M7. Xem [checklist M2.2](m2.2-checklist.md).

Tài liệu API chính thức: [generateContent](https://ai.google.dev/api/generate-content), [structured output](https://ai.google.dev/gemini-api/docs/structured-output).
