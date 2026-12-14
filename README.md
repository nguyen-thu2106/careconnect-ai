# CareConnect AI

**Trợ lý chăm sóc khách hàng tiếng Việt cho phòng khám giả lập**, kết hợp tìm kiếm thông tin có dẫn nguồn, tiếp nhận phản hồi và chuyển hội thoại cho nhân viên.

Dự án mô phỏng quy trình từ website khách hàng đến hộp thư nhân viên và trang quản trị. Phạm vi tập trung vào thông tin hành chính; hệ thống không chẩn đoán bệnh hay xác nhận đặt lịch/hoàn tiền thực tế.

[Hướng dẫn chạy](#run-natively-on-windows) · [Kiến trúc](#system-architecture)

## Các chức năng chính

- **Khách hàng:** xem dịch vụ, giá, FAQ và trò chuyện để tìm thông tin từ nguồn được duyệt.
- **RAG có kiểm soát:** kết hợp dữ liệu nghiệp vụ có cấu trúc với tìm kiếm dense/BM25, xếp hạng lại và truy xuất bổ sung có giới hạn; câu trả lời hiển thị nguồn tham chiếu.
- **Phản hồi và chuyển nhân viên:** thu thập thông tin qua nhiều lượt, tạo hồ sơ phản hồi và hỗ trợ nhân viên tiếp nhận, trả lời, kết thúc hội thoại.
- **Quản trị tri thức:** theo dõi khoảng trống thông tin, duyệt và xuất bản nội dung với lịch sử kiểm toán; phân quyền cho nhân viên và quản trị viên.
- **Lưu hội thoại:** PostgreSQL lưu phiên và trạng thái; cơ chế chuyển tiếp hạn chế câu trả lời AI xuất hiện sau khi nhân viên tiếp nhận.

## Kiến trúc và công nghệ

| Thành phần | Công nghệ / vai trò |
| --- | --- |
| Giao diện | React, TypeScript, Vite |
| API | Python, FastAPI |
| Dữ liệu | PostgreSQL cho hội thoại và nghiệp vụ; Qdrant cho chỉ mục truy xuất |
| AI và tìm kiếm | BKAI embedding chạy local, BM25, reranker và Gemini API |

Luồng trả lời: **câu hỏi → hiểu ngữ cảnh → truy xuất SQL và dense/BM25 → xếp hạng lại → kiểm tra bằng chứng / truy xuất bổ sung → Gemini → câu trả lời kèm nguồn**. Khi cần hỗ trợ, khách có thể yêu cầu nhân viên tiếp nhận. Xem [sơ đồ kiến trúc](#system-architecture) và [RAG pipeline](#rag-pipeline) để biết chi tiết.

## Chạy và trải nghiệm

Môi trường đã kiểm tra là Windows với Python 3.12, Node/npm, PostgreSQL 17 và Qdrant native. Cần Gemini API key để dùng các luồng AI; model embedding và kho tri thức cần được chuẩn bị khi cài mới. Xem [hướng dẫn cài đặt và vận hành](#run-natively-on-windows) để cấu hình, nạp dữ liệu, tạo tài khoản và khởi động từng dịch vụ.

Sau khi chạy, mở:

- Website và chat: [127.0.0.1:5173](http://127.0.0.1:5173/)
- Hộp thư nhân viên: [127.0.0.1:5173/#/employee](http://127.0.0.1:5173/#/employee)
- Quản lý tri thức: [127.0.0.1:5173/#/knowledge](http://127.0.0.1:5173/#/knowledge)
- Trang quản trị: [127.0.0.1:5173/#/admin](http://127.0.0.1:5173/#/admin) — cần quyền admin
- API docs: [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

## Kiểm thử và giới hạn

Bản kiểm tra native ngày **14/12/2026** ghi nhận 741/741 bài kiểm thử backend đạt; frontend build và lint đạt. Kiểm thử dùng provider giả lập không chứng minh chất lượng Gemini thực tế. Trong demo live, luồng phản hồi còn lỗi hỏi sai thông tin ở lượt tiếp theo; cần tiếp tục khắc phục.

| Đánh giá | Trạng thái và phạm vi |
| --- | --- |
| RAG M7.4 | 345/1.500 lượt đã thử, 330 đầu ra, 43 lượt được review; dữ liệu còn thiếu do giới hạn provider, chưa chọn được mô hình thắng cuộc. |
| Confidence M7.5 | 52 bản nháp, 6 bản có nhãn; chưa đủ dữ liệu để khẳng định xác suất đã được hiệu chỉnh. |
| Feedback M7.6 | 120/120 lượt replay có kiểm soát; 0/120 lượt Gemini live. Replay không đo chất lượng mô hình live. |

Dự án mới được kiểm tra triển khai local, chưa xác nhận hiệu quả lâm sàng hay triển khai cho bệnh nhân.



## Run natively on Windows

Frontend, backend, PostgreSQL và Qdrant chạy **riêng, không Docker**. Các lệnh dưới dùng PowerShell, thư mục dự án trên máy hiện tại là `D:\careconnect-ai`; đổi đường dẫn nếu cài ở nơi khác. Môi trường đã kiểm tra: Python 3.12.10, Node 24.14.1, PostgreSQL 17 và Qdrant native.

### 1. Cài đặt lần đầu

Cần Python 3.12, Node/npm và PostgreSQL 17 binaries có sẵn. Xem cài database nếu máy chưa có PostgreSQL. Không chạy lại bước tạo môi trường nếu máy đã cài đầy đủ.

```powershell
Set-Location D:\careconnect-ai
py -3.12 -m venv backend/.venv
& .\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt -r .\backend\requirements-ingestion.txt -r .\backend\requirements-embedding.txt
Push-Location frontend
npm.cmd ci
Pop-Location
if (!(Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

Mở `.env` tại thư mục gốc bằng trình soạn thảo. **Paste Gemini API key vào sau `GEMINI_API_KEY=` trong `.env`**, không sửa `.env.example` để lưu key thật. Giữ model đang cấu hình cho project; các thí nghiệm còn kiểm tra hash môi trường. Không đưa key/mật khẩu vào README hoặc biến `VITE_*`.

| Biến | Cách thiết lập |
|---|---|
| `POSTGRES_BIN_DIR` | Đường dẫn PostgreSQL binaries, ví dụ `D:/PostgreSQL/17/bin` |
| `DATABASE_URL`, `TEST_DATABASE_URL`, `DATABASE_ADMIN_URL`, `QDRANT_API_KEY` | Bootstrap database tạo/cập nhật cấu hình local; giữ giá trị hiện có trên máy đã cài |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Key riêng và model được cấp quyền trong project Google AI Studio |
| `SCM_STORAGE` | `postgres` để lưu hội thoại |
| `RAG_ENGINE` | `feedback_decision_v1` cho luồng RAG, feedback và handoff hiện tại |
| `EMBEDDING_MODEL_PATH` | Đường dẫn model BKAI local do setup embedding tạo |
| `EMPLOYEE_COOKIE_SECURE` | `false` với HTTP loopback; chỉ dùng `true` khi phục vụ HTTPS |
| `KNOWLEDGE_WORKER_ENABLED` | `true` khi dùng quy trình xuất bản tri thức |

Khởi tạo/chạy database và migration:

```powershell
Set-Location D:\careconnect-ai
& .\scripts\start-databases.ps1
```

Script dùng cluster riêng dưới `.local`, khởi động PostgreSQL ở `5433`, Qdrant ở `6333`, rồi chạy migration và kiểm tra database. Lần đầu có thể tải Qdrant đã ghim phiên bản/checksum. Giữ `.env` và `.local` của môi trường đang dùng; không chép cấu hình mẫu đè lên chúng.

### 2. Chuẩn bị model và kho tri thức khi cài máy mới

Máy hiện tại đã có model và corpus; có thể chuyển thẳng sang bước 3. Migration chỉ tạo schema, không tự nạp dữ liệu nghiệp vụ.

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe .\scripts\setup_embedding.py
New-Item -ItemType Directory -Force -Path .run/deployment | Out-Null
Push-Location backend
& .\.venv\Scripts\python.exe -m app.check_embedding --ensure-collection --report ../.run/deployment/embedding-check.json
& .\.venv\Scripts\python.exe -m app.check_ingestion --report ../.run/deployment/source-check.json
& .\.venv\Scripts\python.exe -m app.embed_documents --report ../.run/deployment/embedding-report.json
Pop-Location
```

Đọc trường `artifact_dir` trong báo cáo embedding và dùng đúng artifact đã được xác minh. Thay đường dẫn minh họa dưới đây bằng thư mục đó; không chạy bootstrap lên corpus đang có:

```powershell
# Chỉ cho database/index thực sự rỗng; thực hiện từ backend
Push-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m app.index_knowledge --artifact-dir 'DUONG_DAN_ARTIFACT_DA_XAC_MINH' --report ../.run/deployment/index-report.json --checkpoint ../.run/deployment/index-checkpoint.json
Pop-Location

# Lập kế hoạch adopt/update snapshot trước; chưa thay corpus
Set-Location D:\careconnect-ai
& .\scripts\seed-knowledge.ps1 -ArtifactDirectory 'DUONG_DAN_ARTIFACT_DA_XAC_MINH'
# Sau khi kiểm tra kế hoạch và đúng môi trường đích, áp dụng:
& .\scripts\seed-knowledge.ps1 -ArtifactDirectory 'DUONG_DAN_ARTIFACT_DA_XAC_MINH' -Apply
```

BKAI là embedding production hiện tại; BGE-M3 thuộc thí nghiệm riêng. Hướng dẫn đầy đủ và phục hồi checkpoint: embedding, knowledge base, ingestion.

### 3. Chạy hằng ngày bằng hai cửa sổ PowerShell

Khởi động database trước bằng `scripts/start-databases.ps1`. Sau đó mở hai terminal riêng:

```powershell
# Terminal 1 — backend, giữ terminal này mở
Set-Location D:\careconnect-ai\backend
$env:PYTHONIOENCODING='utf-8'
& .\.venv\Scripts\python.exe -m uvicorn app.admin.application:app --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2 — frontend development, giữ terminal này mở
Set-Location D:\careconnect-ai\frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Dùng `app.admin.application:app` để có cả các API Admin. Frontend `5173` proxy API sang backend `8000`. Mở địa chỉ `http://127.0.0.1:5173/` xuyên suốt buổi demo, tránh đổi qua `localhost` giữa chừng vì cookie và phiên khách thuộc origin khác.

### 4. Chạy bản build để demo

Đây là lựa chọn thay cho frontend Vite ở bước 3. Hai chế độ cùng dùng cổng `5173`, nên dừng chế độ cũ trước. Script dưới khởi động frontend và backend thành hai process riêng chạy nền:

```powershell
Set-Location D:\careconnect-ai
& .\scripts\start-databases.ps1
& .\scripts\start-native.ps1 -Build -Migrate
& .\backend\.venv\Scripts\python.exe .\scripts\check_deployment.py
```

`-Build` tạo `frontend/dist`; `-Migrate` cập nhật schema. Với máy đã sẵn sàng và build không đổi có thể dùng `scripts/start-native.ps1`. Script từ chối cổng frontend đang bận và không thay process lạ. Log app ở `.run/rag-backend.stdout.log`, `.run/rag-backend.stderr.log`, `.run/native-frontend.stdout.log`, `.run/native-frontend.stderr.log`.

Muốn chạy bản build bằng hai terminal hiển thị log, dùng lệnh backend của bước 3; ở terminal frontend:

```powershell
Set-Location D:\careconnect-ai\frontend
npm.cmd run build
Set-Location D:\careconnect-ai
node scripts/serve-frontend.cjs
```

### 5. Tạo tài khoản nhân viên

Database phải đang chạy và migration đã hoàn tất. Mở terminal thứ ba, không cần dừng frontend/backend:

```powershell
Set-Location D:\careconnect-ai
$env:PYTHONIOENCODING='utf-8'
& .\backend\.venv\Scripts\python.exe .\scripts\create_employee.py --email nhanvien@careconnect.local --name "Nhân viên hỗ trợ"
```

Nhập mật khẩu **12–128 ký tự** hai lần khi được hỏi; ký tự không hiện trên terminal là bình thường. Không truyền mật khẩu qua command line. Tài khoản mới có quyền `employee`, không có tài khoản/mật khẩu mặc định và không có tự đăng ký công khai.

Đăng nhập tại `http://127.0.0.1:5173/#/employee`. Nhân viên xem hàng chờ, tiếp nhận ca, trả lời, kết thúc hội thoại và đề xuất tri thức trong phạm vi được giao. Chỉ tạo tài khoản khi cần; email đã tồn tại sẽ bị từ chối thay vì ghi đè.

### 6. Tạo tài khoản admin và quản lý quyền

Admin dùng cùng cơ chế tài khoản nội bộ. Tạo tài khoản trước, sau đó người vận hành chủ động cấp role `admin`:

```powershell
Set-Location D:\careconnect-ai
$env:PYTHONIOENCODING='utf-8'
& .\backend\.venv\Scripts\python.exe .\scripts\create_employee.py --email admin@careconnect.local --name "Quản trị viên"
# Nhập mật khẩu riêng hai lần; sau khi tạo thành công:
& .\backend\.venv\Scripts\python.exe .\scripts\set_employee_role.py --email admin@careconnect.local --role admin
```

Nếu tài khoản đã tồn tại, bỏ lệnh tạo, chỉ chạy lệnh cấp quyền với đúng email. Đăng xuất rồi đăng nhập lại để cập nhật giao diện. Mở `http://127.0.0.1:5173/#/admin`; quản trị viên xem tổng quan, kho tri thức, phản hồi, khoảng trống, báo cáo đánh giá và hàng đợi duyệt. Duyệt/xuất bản chi tiết ở `#/knowledge`. Thay đổi quyền được ghi audit, không đổi mật khẩu.

Trả tài khoản về quyền nhân viên khi kết thúc việc cấp quyền tạm:

```powershell
& .\backend\.venv\Scripts\python.exe .\scripts\set_employee_role.py --email admin@careconnect.local --role employee
```

Quyền truy cập được backend kiểm tra lại ở request tiếp theo. Không ghi mật khẩu thật vào tài liệu hoặc tự nâng quyền trong script khởi động.

### 7. Đặt lại mật khẩu tài khoản nội bộ

Người vận hành chạy lệnh dưới rồi nhập mật khẩu mới hai lần trực tiếp trên máy. Lệnh thu hồi các phiên đăng nhập cũ; người dùng cần đăng nhập lại. Với tài khoản đã tồn tại, `--name` không đổi tên đang lưu.

```powershell
Set-Location D:\careconnect-ai
$env:PYTHONIOENCODING='utf-8'
& .\backend\.venv\Scripts\python.exe .\scripts\create_employee.py --email nhanvien@careconnect.local --name "Nhân viên hỗ trợ" --reset-password
```

### 8. Trình tự demo và kiểm tra

1. Mở `/`: tìm dịch vụ, lọc bảng giá theo chi nhánh, xem FAQ và giờ hoạt động.
2. Mở chat → **Tạo phiên** → hỏi giá tư vấn da liễu ở Ven Sông → mở nguồn `[S1]` để đối chiếu. Giá tham chiếu theo dữ liệu giả lập hiện tại là 260.000 VND; đối chiếu ngày hiệu lực hiển thị khi demo.
3. Hỏi chính sách đổi lịch, câu chưa rõ ngữ cảnh và gửi phản hồi bằng dữ liệu giả lập để xem bước hỏi bổ sung/tóm tắt. Phần AI dùng Gemini thật, cần key và quota.
4. Bấm **Yêu cầu gặp nhân viên**. Ở thẻ khác mở `#/employee`, đăng nhập, chọn ca trong **Chờ tiếp nhận** → **Tiếp nhận** → gửi tin hai chiều → **Kết thúc hội thoại**. Nút handoff vẫn dùng được khi Gemini lỗi.
5. Với admin, mở sáu trang quản trị và `#/knowledge` để xem vấn đề/đề xuất. Chỉ xuất bản nội dung đã được xác minh và duyệt vì thao tác này cập nhật corpus thật.
6. Tải lại trang để kiểm tra lịch sử/phiên được phục hồi; đăng xuất khi kết thúc. Trả lại role `employee` nếu đã nâng quyền tạm.

Kiểm tra nhanh không tốn Gemini:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

`/health/ready` xác minh các dependency, không chứng minh Gemini còn quota. `scripts/check_deployment.py` kiểm tra thêm proxy và chặn tệp bí mật, đồng thời cập nhật báo cáo `.run/deployment/deployment-smoke.json`.

Trong lần demo trực tiếp ngày 14/12/2026, luồng feedback còn lỗi hỏi sai thông tin ở lượt tiếp theo.

### 9. Dừng và khắc phục lỗi thường gặp

Nếu chạy bằng terminal riêng, nhấn `Ctrl+C` ở từng terminal app. Nếu chạy nền bằng script:

```powershell
Set-Location D:\careconnect-ai
& .\scripts\stop-native.ps1
# Chỉ khi muốn dừng cả PostgreSQL và Qdrant local:
& .\scripts\stop-databases.ps1
```

| Hiện tượng | Cách xử lý |
|---|---|
| Cổng `5173`/`8000` đang bận | Dừng process CareConnect cũ bằng Ctrl+C hoặc `stop-native.ps1`; không tắt process lạ |
| Không kết nối DB hoặc readiness không đạt | Chạy database trước, kiểm tra `POSTGRES_BIN_DIR`, migration và báo cáo lỗi; model/corpus mới cần bước 2 |
| Admin trả 403 | Kiểm tra đúng email đã có role admin, đăng xuất/đăng nhập lại; không dùng customer bearer cho API nội bộ |
| Login 401 | Kiểm tra email/mật khẩu; dùng CLI reset nếu cần, không tạo tài khoản trùng |
| HTTP 429 từ Gemini | Kiểm tra usage/quota của đúng project/model trên AI Studio, nghỉ theo giới hạn; đổi key cùng project không làm mới quota |
| HTTP 503 từ Gemini | Dịch vụ mô hình tạm lỗi; dùng handoff và thử lại có giới hạn, không gửi lặp liên tục |
| `UnicodeEncodeError` trên PowerShell | Đặt `$env:PYTHONIOENCODING='utf-8'` trước lệnh Python; nếu lệnh ghi DB đã chạy, kiểm tra trạng thái trước khi chạy lại |

Các lệnh trên phục vụ loopback trên máy, chưa cấu hình public hosting/TLS/domain.


## Verification and portfolio

```powershell
# Backend, cwd backend: configure isolated careconnect_test before opt-in tests
$env:RUN_ADMIN_TESTS='1'
& .\.venv\Scripts\python.exe -m unittest tests.test_admin_dashboard tests.test_release_guards -v
# Frontend, cwd frontend
npm.cmd run build
npm.cmd run lint
node scripts/admin-dashboard-e2e.cjs
# Native static server, cwd project root, with backend running
node --test scripts/test_frontend_server.cjs
```

Release tests cover isolated DB/index lifecycle, authorization, conversation-state races, injection/schema/citation contracts and UI transport faults. Contract tests do not measure live-model attack success.


Local deployment is tested. Public hosting/TLS/domain, a second-machine installation, a backup restore drill and completion of quota-blocked experiments remain separate work.




## System architecture

```mermaid
flowchart LR
  Customer[Customer website and chat] --> Frontend[React production build :5173]
  Staff[Employee and Admin workspaces] --> Frontend
  Frontend --> Proxy[Native Node static server and same-origin proxy]
  Proxy --> API[FastAPI :8000 app.admin.application]
  API --> Sessions[Conversation and employee authorization]
  Sessions --> RAG[Adaptive corrective RAG]
  Sessions --> Feedback[Feedback collection and decision]
  API --> PG[(PostgreSQL :5433)]
  RAG --> PG
  RAG --> Vectors[(Qdrant :6333 dense and BM25)]
  RAG --> Local[Local BKAI embedding and reranker]
  RAG --> Gemini[Gemini API]
  Feedback --> Gemini
  API --> Workflow[Knowledge review and publication worker]
  Workflow --> PG
  Workflow --> Vectors
  API --> Reports[Curated evaluation reports, read only]
```

All native services bind loopback. API credentials are loaded server side from ignored `.env`. The production frontend server serves only build assets; it proxies `/api/` and `/health` to FastAPI without exposing the workspace. Vite provides the development alternative.

PostgreSQL is authoritative for sessions, messages, cases, corpus state and publication journals. Qdrant indexes evidence; reads must match the active corpus, dates and approved metadata. Publication is recoverable across stores, not a distributed transaction. Single backend process is the supported native release topology; do not add multiple publishers without a separate concurrency review.

Customer bearer tokens and employee HttpOnly cookies are distinct identities. Employee writes require CSRF. Admin roles are rechecked from the DB. Native tooling is restricted to the local operator.


## RAG pipeline

```mermaid
flowchart TD
  Q[Customer query and bounded history] --> U[Query understanding: intent, entities, subquestions]
  U --> Guard{Clarify, out of scope, or human request?}
  Guard -->|Direct routing| Direct[Ask clarification or create handoff request]
  Guard -->|Retrieve| Sources[Parameterized SQL + dense + BM25]
  Sources --> Filters[Active corpus, approval, validity, branch filters]
  Filters --> Rank[Evidence aggregation and reranking]
  Rank --> Coverage[Coverage and conflict assessment]
  Coverage -->|Bounded correction| Sources
  Coverage --> Draft[Gemini structured draft with source IDs]
  Draft --> Ground[Validate citations, facts and confidence components]
  Ground --> Decision{Decision gates and provisional thresholds}
  Decision --> Answer[Publish supported answer]
  Decision --> Escalate[Clarify or request staff]
  Answer --> Persist[Atomic messages, diagnostics and state commit]
  Escalate --> Persist
```

The configured engine is `feedback_decision_v1`, which routes QA into the adaptive RAG chain. Business-specific price/hours retrieval uses parameterized SQL templates, not model-generated executable SQL. Provider output uses schemas, citation validation and bounded context. Untrusted source/customer text is separated from system instructions.

Corrective retrieval shares a finite budget and validates missing evidence before generation. A provider failure does not become a knowledge gap automatically. If corpus identity changes during generation, the stale answer cannot be committed. Idempotency keys and expiring leases prevent duplicate messages/replies.

Latency controls already present: bounded retrieval rounds/context, finite provider timeouts, bounded reranking, embedding reuse, early direct routes and same-ID retry recovery. M8 optimizes frontend delivery with a production build and immutable hashed-asset caching. No claim of an improved RAG p95 is made without a paired before/after experiment. Confidence, evaluation.


## Confidence estimation and decisions

M4.1 combines available signals including evidence relevance, agreement/coverage and grounded claim checks. M4.2 applies hard gates and provisional 0.85 answer / 0.65 strategy-switch thresholds. Unknown, unavailable and not-applicable signals remain distinct from zero. A high score cannot override missing required facts, price mismatch, conflict, unsupported claims or stale corpus state.

These scores are heuristics, not calibrated probabilities or medical confidence. No validation-selected logistic calibration is installed. Persisted private assessments are not returned through customer polling.

M7.5 compares cosine, reranker, LLM self-evaluation and weighted methods on common canonical drafts. The latest curated run2 is incomplete: 52/300 canonical drafts, six labeled drafts and zero cases shared by all four methods. One-class or insufficient AUROC remains N/A. Different cohorts must not be compared as a fair ranking.

See `config/` policy files and M7.5 run2 summary. The M8 release does not change thresholds or model selection.


## Feedback pipeline

```mermaid
flowchart TD
  Message[Customer message] --> Classify[Multi-label feedback classification]
  Classify --> QA[Administrative QA route when appropriate]
  Classify --> Extract[Extract quoted slot values with provenance]
  Extract --> Merge[Validate and merge current draft; corrections preserved]
  Merge --> Complete[Information Completeness Score and hard required slots]
  Complete -->|Missing and budget remains| Ask[Ask one relevant follow-up]
  Ask --> Message
  Complete --> Decide[Feedback decision, stop/human/limit handling]
  Decide --> Policy[Verified general policy retrieval when allowed]
  Policy --> Summary[Grounded extractive summary with slot references]
  Summary --> Case[Atomic case, slots, messages and state]
  Case --> Staff[Explicit staff request and inbox]
```

M5.1 classifies ten feedback types and supports multiple labels. M5.2 collects bounded information with quote/source offsets and allows corrections, refusal, stopping and explicit human requests. It does not silently fill missing facts. M5.3 computes ICS over applicable required slots and produces a summary from validated values.

ICS measures information coverage, not truth, diagnosis or issue resolution. Case content is customer-reported and unverified. General policy support does not prove a specific incident or refund eligibility. A request for handoff is not proof that a staff member accepted the conversation.

M7.6 run5 includes 120 controlled pairs and no completed live Gemini pairs. Oracle/template replay measures deterministic workflow behavior; it does not establish provider quality. Agent additional questions are unobserved and remain N/A. Handoff means require matching denominators and cohorts.

See the conversation management section below.


## Conversation management and human handoff

The supported state machine is `AI_HANDLING → WAITING_FOR_AGENT → HUMAN_HANDLING → RESOLVED`. Requests, staff acceptance and resolution are separate actions with server-side guards. Customer bearer credentials authorize only their conversation; staff authenticate with server sessions. Assigned-case access rules apply even if a user guesses another UUID.

Messages persist in PostgreSQL. Idempotency keys distinguish customer/employee senders, return completed receipts and reject incompatible replay. An expiring AI lease reserves a turn without keeping a DB connection open during provider work. A manual handoff invalidates an in-flight AI publication; a stale reply cannot overwrite staff handling.

Customer polling contains public conversation messages and safe citations, excluding internal case assessments and diagnostic payloads. Employee writes require CSRF, current active session and assignment checks. Login is rate limited and passwords use salted PBKDF2. Logout revokes the server session. Admin data routes require the current DB role on every request.

UI: `#/home` for customers, `#/employee` for staff, `#/knowledge/{gap_id}` for knowledge work, `#/admin` for administration. Staff and admin credentials are not the same as customer session tokens. No account is elevated automatically during deployment.

Native release uses loopback HTTP with `EMPLOYEE_COOKIE_SECURE=false`; a future HTTPS deployment must set it true and correctly restrict origin/proxy configuration. The included server is a local portfolio deployment, not an internet ingress or a multi-tenant SaaS authentication solution.


## Knowledge base

Sources under `datasets/` are synthetic, manifest-governed documents and structured records. The pipeline validates file hashes/metadata, cleans text, chunks and normalizes it, creates pinned BKAI embeddings, then verifies SQL and Qdrant. Approval status, inclusive effective dates, branch scope and the active corpus constrain retrieval. A null branch does not automatically mean system-wide applicability.

Store raw/cleaned source provenance, chunk identifiers and document versions. SQL prices/hours take precedence for those factual fields. Refuse answers when canonical metadata diverges from the verified snapshot. Never ingest evaluation fixtures as operational knowledge.

The current runtime uses `bkai-foundation-models/vietnamese-bi-encoder`, pinned revision, pyvi segmentation, 768 dimensions. BGE-M3 belongs to the isolated comparison, not an automatic runtime migration. Do not combine vectors from different embedding spaces.

### Rebuild or update

1. Configure the pinned local model using the setup commands above.
2. Validate source data with `python -m app.check_ingestion --report ../.run/deployment/source-check.json` from `backend/`.
3. Build a verified artifact with `python -m app.embed_documents --report ../.run/deployment/embedding-report.json`; read its `artifact_dir`.
4. For an existing initialized corpus, run `scripts/seed-knowledge.ps1 -ArtifactDirectory PATH` to plan; add `-Apply` only for the intended target.
5. For a genuinely empty database/index, bootstrap via `app.index_knowledge --artifact-dir PATH --report ../.run/deployment/index-report.json --checkpoint ../.run/deployment/index-checkpoint.json`, then adopt through the update workflow. Keep model/dataset/artifact paths available for recovery.

The seed wrapper does not modify sources, fabricate checksums, or rerun embedding. Fresh import requires the indexing bootstrap above; a verified artifact alone is not an initialized corpus.

M7.1 supports gaps, candidate revisions, admin review, explicit publication and audit. The dashboard links into this workflow. Uploaded/unverified content is not automatically trusted.


## Database Design — M1.2

Ngày thiết kế: 08/12/2026. PostgreSQL là nguồn lưu dữ liệu có cấu trúc và hội thoại; Qdrant lưu vector.

ERD phía dưới là 23 bảng M1.2. Migration M2.1.08 `0002_m218` bổ sung:

| Bảng | Khóa và dữ liệu | Vai trò |
| --- | --- | --- |
| knowledge_ingestion_state | owner PK, active_job_id, snapshot JSONB, updated_at | Snapshot corpus hiện hành, nguồn/record đang hoạt động, lịch sử version và ownership payload. |
| knowledge_ingestion_runs | run_id PK, owner index, target_job_id, phase, plan JSONB, updated_at | Journal prepared → sql_committed → completed, đủ dữ liệu để phục hồi. |

Head M2.1.08 (`0002_m218`) có 25 bảng. Owner liên kết logic hai bảng; không thêm FK tới hội thoại. Xem phần cập nhật release M8 bên dưới cho schema hiện hành.
Tài liệu/chunk lịch sử vẫn ở documents/document_chunks, version cũ archived và vector_id được gỡ
khi rút khỏi index. Bản ghi CSV đã rút được giữ vật lý để bảo toàn lịch sử/FK;
truy vấn nguồn hiện hành phải dùng predicate từ registry (`active_record_filter`).

### ERD

```mermaid
erDiagram
    BRANCHES {
        string branch_id PK
        string name
        string address
        string phone
    }
    EMPLOYEES {
        uuid employee_id PK
        string full_name
        string email
        string password_hash
        string active
        string created_at
    }
    EVALUATION_RUNS {
        uuid evaluation_id PK
        json configuration
        json metrics
        string status
        string completed_at
        string created_at
    }
    SERVICES {
        string service_id PK
        string name
        string description
        string category
        string active
    }
    CONVERSATIONS {
        uuid conversation_id PK
        string customer_name
        string session_token_hash
        string session_expires_at
        string creation_key_hash
        uuid employee_id FK
        string status
        number last_message_seq
        string updated_at
        string created_at
    }
    DOCUMENTS {
        string document_id PK
        number version PK
        string title
        string category
        string source
        string approval_status
        string branch_id FK
        string effective_from
        string effective_to
        string last_verified_at
    }
    PROMOTIONS {
        string promotion_id PK
        string title
        string conditions
        string branch_id FK
        string start_date
        string end_date
    }
    SERVICE_PRICES {
        string price_id PK
        string service_id FK
        string branch_id FK
        number price
        string currency
        string effective_from
        string effective_to
    }
    WORKING_HOURS {
        string branch_id PK
        number day_of_week PK
        string closed
        string open_time
        string close_time
    }
    CONVERSATION_STATES {
        uuid conversation_id PK
        string mode
        json state
        string updated_at
    }
    CUSTOMER_RATINGS {
        uuid rating_id PK
        uuid conversation_id FK
        number score
        string comment
        string created_at
    }
    DOCUMENT_CHUNKS {
        string chunk_id PK
        string document_id FK
        number document_version FK
        uuid vector_id
        number chunk_index
        string content
        string embedding_model_version
    }
    FEEDBACK_CASES {
        uuid feedback_id PK
        uuid conversation_id FK
        string category
        string summary
        string status
        string created_at
    }
    HANDOFF_REQUESTS {
        uuid handoff_id PK
        uuid conversation_id FK
        string reason
        number confidence_score
        string summary
        json collected_information
        json missing_information
        json relevant_sources
        string accepted_at
        uuid accepted_by FK
        string created_at
    }
    MESSAGES {
        number message_id PK
        uuid conversation_id FK
        number sequence
        string sender_type
        uuid employee_id FK
        string content
        uuid client_message_id
        string created_at
    }
    RAG_RUNS {
        uuid run_id PK
        uuid conversation_id FK
        string query
        string answer
        number latency_ms
        string created_at
    }
    CONFIDENCE_SCORES {
        uuid run_id PK
        number relevance
        number coverage
        number grounding
        number reliability
        number freshness
        number overall
    }
    FEEDBACK_SLOTS {
        uuid slot_id PK
        uuid feedback_id FK
        string slot_name
        json slot_value
        number source_message_id FK
    }
    HANDOFF_LOGS {
        uuid handoff_id PK
        uuid conversation_id FK
        uuid request_id FK
        string reason
        string status
        string created_at
    }
    KNOWLEDGE_GAPS {
        uuid gap_id PK
        uuid run_id FK
        uuid conversation_id FK
        string question
        string gap_type
        string status
        string created_at
    }
    PROCESSED_MESSAGES {
        number message_id PK
        uuid conversation_id FK
        uuid client_message_id
        string processing_status
        string content_hash
        json response
        string created_at
    }
    RETRIEVAL_LOGS {
        uuid retrieval_id PK
        uuid run_id FK
        string source
        string document_id FK
        number document_version FK
        number rank
        number score
    }
    KNOWLEDGE_CANDIDATES {
        uuid candidate_id PK
        uuid gap_id FK
        string proposed_content
        string approval_status
        string created_at
    }
    EMPLOYEES ||--o{ CONVERSATIONS : references
    BRANCHES ||--o{ DOCUMENTS : references
    BRANCHES ||--o{ PROMOTIONS : references
    BRANCHES ||--o{ SERVICE_PRICES : references
    SERVICES ||--o{ SERVICE_PRICES : references
    BRANCHES ||--o{ WORKING_HOURS : references
    CONVERSATIONS ||--o{ CONVERSATION_STATES : references
    CONVERSATIONS ||--o{ CUSTOMER_RATINGS : references
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : references
    CONVERSATIONS ||--o{ FEEDBACK_CASES : references
    EMPLOYEES ||--o{ HANDOFF_REQUESTS : references
    CONVERSATIONS ||--o{ HANDOFF_REQUESTS : references
    EMPLOYEES ||--o{ MESSAGES : references
    CONVERSATIONS ||--o{ MESSAGES : references
    CONVERSATIONS ||--o{ RAG_RUNS : references
    RAG_RUNS ||--o{ CONFIDENCE_SCORES : references
    FEEDBACK_CASES ||--o{ FEEDBACK_SLOTS : references
    MESSAGES ||--o{ FEEDBACK_SLOTS : references
    CONVERSATIONS ||--o{ HANDOFF_LOGS : references
    HANDOFF_REQUESTS ||--o{ HANDOFF_LOGS : references
    RAG_RUNS ||--o{ KNOWLEDGE_GAPS : references
    CONVERSATIONS ||--o{ KNOWLEDGE_GAPS : references
    MESSAGES ||--o{ PROCESSED_MESSAGES : references
    CONVERSATIONS ||--o{ PROCESSED_MESSAGES : references
    DOCUMENTS ||--o{ RETRIEVAL_LOGS : references
    RAG_RUNS ||--o{ RETRIEVAL_LOGS : references
    KNOWLEDGE_GAPS ||--o{ KNOWLEDGE_CANDIDATES : references
```

### Data dictionary

JSON/UUID/date được dùng đúng kiểu PostgreSQL; thời gian sự kiện là TIMESTAMPTZ. Các cột null được đánh dấu.

#### branches

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| branch_id | VARCHAR(32) | Không | PK |
| name | VARCHAR(200) | Không |  |
| address | TEXT | Không |  |
| phone | VARCHAR(40) | Có |  |

#### employees

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| employee_id | UUID | Không | PK |
| full_name | VARCHAR(160) | Không |  |
| email | VARCHAR(254) | Không |  |
| password_hash | TEXT | Không |  |
| active | BOOLEAN | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

#### evaluation_runs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| evaluation_id | UUID | Không | PK |
| configuration | JSONB | Không |  |
| metrics | JSONB | Không |  |
| status | VARCHAR(20) | Không |  |
| completed_at | TIMESTAMPTZ | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

#### services

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| service_id | VARCHAR(32) | Không | PK |
| name | VARCHAR(200) | Không |  |
| description | TEXT | Không |  |
| category | VARCHAR(80) | Không |  |
| active | BOOLEAN | Không |  |

#### conversations

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| conversation_id | UUID | Không | PK |
| customer_name | VARCHAR(160) | Có |  |
| session_token_hash | VARCHAR(64) | Không |  |
| session_expires_at | TIMESTAMPTZ | Không |  |
| creation_key_hash | VARCHAR(64) | Không |  |
| employee_id | UUID | Có | FK → employees.employee_id |
| status | VARCHAR(30) | Không |  |
| last_message_seq | INTEGER | Không |  |
| updated_at | TIMESTAMPTZ | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

#### documents

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| document_id | VARCHAR(64) | Không | PK |
| version | INTEGER | Không | PK |
| title | VARCHAR(250) | Không |  |
| category | VARCHAR(80) | Không |  |
| source | TEXT | Không |  |
| approval_status | VARCHAR(20) | Không |  |
| branch_id | VARCHAR(32) | Có | FK → branches.branch_id |
| effective_from | DATE | Không |  |
| effective_to | DATE | Có |  |
| last_verified_at | TIMESTAMPTZ | Có |  |

#### promotions

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| promotion_id | VARCHAR(40) | Không | PK |
| title | VARCHAR(200) | Không |  |
| conditions | TEXT | Không |  |
| branch_id | VARCHAR(32) | Có | FK → branches.branch_id |
| start_date | DATE | Không |  |
| end_date | DATE | Không |  |

#### service_prices

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| price_id | VARCHAR(40) | Không | PK |
| service_id | VARCHAR(32) | Không | FK → services.service_id |
| branch_id | VARCHAR(32) | Không | FK → branches.branch_id |
| price | NUMERIC(12, 0) | Không |  |
| currency | VARCHAR(3) | Không |  |
| effective_from | DATE | Không |  |
| effective_to | DATE | Có |  |

#### working_hours

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| branch_id | VARCHAR(32) | Không | PK; FK → branches.branch_id |
| day_of_week | INTEGER | Không | PK |
| closed | BOOLEAN | Không |  |
| open_time | TIME | Có |  |
| close_time | TIME | Có |  |

#### conversation_states

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| conversation_id | UUID | Không | PK; FK → conversations.conversation_id |
| mode | VARCHAR(40) | Không |  |
| state | JSONB | Không |  |
| updated_at | TIMESTAMPTZ | Không |  |

#### customer_ratings

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| rating_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| score | INTEGER | Không |  |
| comment | TEXT | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

#### document_chunks

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| chunk_id | VARCHAR(100) | Không | PK |
| document_id | VARCHAR(64) | Không | FK → documents.document_id |
| document_version | INTEGER | Không | FK → documents.version |
| vector_id | UUID | Có |  |
| chunk_index | INTEGER | Không |  |
| content | TEXT | Không |  |
| embedding_model_version | VARCHAR(160) | Có |  |

#### feedback_cases

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| feedback_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| category | VARCHAR(80) | Không |  |
| summary | TEXT | Có |  |
| status | VARCHAR(20) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

#### handoff_requests

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| handoff_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| reason | TEXT | Không |  |
| confidence_score | FLOAT | Có |  |
| summary | TEXT | Không |  |
| collected_information | JSONB | Không |  |
| missing_information | JSONB | Không |  |
| relevant_sources | JSONB | Không |  |
| accepted_at | TIMESTAMPTZ | Có |  |
| accepted_by | UUID | Có | FK → employees.employee_id |
| created_at | TIMESTAMPTZ | Không |  |

#### messages

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| message_id | BIGINT | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| sequence | INTEGER | Không |  |
| sender_type | VARCHAR(12) | Không |  |
| employee_id | UUID | Có | FK → employees.employee_id |
| content | TEXT | Không |  |
| client_message_id | UUID | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

#### rag_runs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| run_id | UUID | Không | PK |
| conversation_id | UUID | Có | FK → conversations.conversation_id |
| query | TEXT | Không |  |
| answer | TEXT | Có |  |
| latency_ms | INTEGER | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

#### confidence_scores

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| run_id | UUID | Không | PK; FK → rag_runs.run_id |
| relevance | FLOAT | Không |  |
| coverage | FLOAT | Không |  |
| grounding | FLOAT | Không |  |
| reliability | FLOAT | Không |  |
| freshness | FLOAT | Không |  |
| overall | FLOAT | Không |  |

#### feedback_slots

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| slot_id | UUID | Không | PK |
| feedback_id | UUID | Không | FK → feedback_cases.feedback_id |
| slot_name | VARCHAR(80) | Không |  |
| slot_value | JSONB | Không |  |
| source_message_id | BIGINT | Có | FK → messages.message_id |

#### handoff_logs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| handoff_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| request_id | UUID | Có | FK → handoff_requests.handoff_id |
| reason | TEXT | Không |  |
| status | VARCHAR(30) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

#### knowledge_gaps

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| gap_id | UUID | Không | PK |
| run_id | UUID | Có | FK → rag_runs.run_id |
| conversation_id | UUID | Có | FK → conversations.conversation_id |
| question | TEXT | Không |  |
| gap_type | VARCHAR(40) | Không |  |
| status | VARCHAR(20) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

#### processed_messages

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| message_id | BIGINT | Không | PK; FK → messages.message_id |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| client_message_id | UUID | Không |  |
| processing_status | VARCHAR(20) | Không |  |
| content_hash | VARCHAR(64) | Không |  |
| response | JSONB | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

#### retrieval_logs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| retrieval_id | UUID | Không | PK |
| run_id | UUID | Không | FK → rag_runs.run_id |
| source | VARCHAR(80) | Không |  |
| document_id | VARCHAR(64) | Có | FK → documents.document_id |
| document_version | INTEGER | Có | FK → documents.version |
| rank | INTEGER | Không |  |
| score | FLOAT | Không |  |

#### knowledge_candidates

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| candidate_id | UUID | Không | PK |
| gap_id | UUID | Không | FK → knowledge_gaps.gap_id |
| proposed_content | TEXT | Không |  |
| approval_status | VARCHAR(20) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

### Quyết định thiết kế

- 7 bảng phòng khám, 10 bảng hội thoại/feedback/handoff, 6 bảng AI/logging/evaluation.
- `documents` dùng khóa ghép `(document_id, version)`; chunk và retrieval log tham chiếu đúng phiên bản.
- `service_prices` dùng số nguyên VND, giá không âm và khoảng ngày hợp lệ. Việc kiểm tra các khoảng giá chồng nhau sẽ nằm trong validator/import dữ liệu ở M1.3/M2.
- `conversations.status` là trạng thái công khai duy nhất; `conversation_states.state` chỉ lưu ngữ cảnh nội bộ.
- Session token chỉ lưu SHA-256; thông tin handoff nội bộ ở bảng riêng, không trả trong API tin nhắn.
- `messages.message_id` là khóa BIGINT toàn cục; API polling dùng `sequence` tăng dần trong từng hội thoại để giữ tương thích M1.1.
- Khóa unique chống trùng theo `(conversation_id, client_message_id)`; gửi tin khóa hàng hội thoại và ghi tin/processed_messages trong cùng transaction.
- Tài khoản ứng dụng không có quyền superuser/createdb/createrole; chỉ sở hữu database của dự án và database kiểm thử.
- Chỉ tạo schema ở M1.2; không tạo tài khoản nhân viên mặc định, không seed Knowledge Base trước M1.3.
- Migration `0001_m12` là snapshot tĩnh, không gọi `metadata.create_all()` khi chạy ứng dụng.

### Release M8 — schema hiện hành

Migration head `0006_m71` có **30 bảng ứng dụng**, không tính `alembic_version`. Các phần mô tả M1.2/M2 ở trên là lịch sử thiết kế. M4.1 mở rộng assessment giữ NULL cho unknown/not-applicable; M5.3 mở rộng feedback case/slots và revision; M6 thêm employee authentication; M7.1 bổ sung vòng đời tri thức.

```mermaid
erDiagram
  EMPLOYEES ||--o{ EMPLOYEE_SESSIONS : authenticates
  EMPLOYEES ||--o{ CONVERSATIONS : handles
  CONVERSATIONS ||--o{ MESSAGES : contains
  CONVERSATIONS ||--o{ PROCESSED_MESSAGES : deduplicates
  CONVERSATIONS ||--o{ HANDOFF_REQUESTS : requests
  CONVERSATIONS ||--o{ FEEDBACK_CASES : collects
  FEEDBACK_CASES ||--o{ FEEDBACK_SLOTS : contains
  CONVERSATIONS ||--o{ RAG_RUNS : evaluates
  RAG_RUNS ||--o{ RETRIEVAL_LOGS : retrieves
  RAG_RUNS ||--o{ CONFIDENCE_SCORES : assesses
  KNOWLEDGE_GAPS ||--o{ KNOWLEDGE_CANDIDATES : proposes
  KNOWLEDGE_CANDIDATES ||--o{ KNOWLEDGE_PUBLICATIONS : publishes
  DOCUMENTS ||--o{ DOCUMENT_CHUNKS : versions
```

Cookie tokens được băm trong `employee_sessions`, có hạn dùng/revocation; role lấy từ employee hiện hành. `employee_login_attempts` giới hạn đăng nhập. `knowledge_audits` lưu sự kiện review/publication/role change; `verified_resolutions` giữ evidence xác minh. Unique candidate/revision bảo vệ publication khỏi double-click; gate hoạt động và journal giữ khả năng resume. Các FK tùy chọn/provenance chi tiết xem `backend/app/db/models.py` và migrations; sơ đồ chỉ biểu diễn các quan hệ chính.

M7.7 không thêm bảng. Kiểm thử migration M8 tạo schema rỗng riêng trong `careconnect_test`, upgrade → downgrade → upgrade và đối chiếu head hiện tại; không downgrade schema ứng dụng hoặc schema thử đã có dữ liệu.


## API documentation

The live OpenAPI documentation describes input schemas and responses. With the backend running, open http://127.0.0.1:8000/docs.

| Area | Base path | Identity |
|---|---|---|
| Public service catalogue | `/api/v1/public/catalog` | None |
| Customer conversations/messages/handoff | `/api/v1/conversations` | Conversation bearer for protected resources |
| Employee login/me/logout/inbox/actions | `/api/v1/employees` | HttpOnly employee cookie; CSRF on writes |
| Knowledge workflow | `/api/v1/knowledge` | Staff/admin cookie; mutation-specific authorization |
| Admin dashboard | `/api/v1/admin` | Current active admin cookie; read-only endpoints |
| Liveness/readiness | `/health`, `/health/ready` | None on loopback |

Consult OpenAPI for exact route shapes rather than constructing customer tokens or guessing internal payloads. Login requires `X-Requested-With: CareConnect`. Staff mutations send the session's `X-CSRF-Token`. Customer bearer plus an employee cookie retains customer privileges on conversation routes; admin routes reject bearer ambiguity.

Responses use a structured `detail` with code/message for operational failures. Handle 401 by clearing private UI, 403 by checking authorization, 409 by refreshing state/revision, 422 by fixing input, 429 by respecting provider/login limits, and 503 by distinguishing unavailable dependencies from missing knowledge. API responses are `no-store`.

`POST /api/v1/integrations/gemini/check` consumes Gemini quota. Deployment smoke does not call it. Health metadata is not proof of successful generation. Lists are paginated; admin `limit` is 1–50. No arbitrary filesystem or experiment execution endpoint is exposed by the admin API.
