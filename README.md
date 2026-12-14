# CareConnect AI

Vietnamese administrative assistance, feedback collection and human handoff for a **synthetic clinic**. React + FastAPI + PostgreSQL + Qdrant + local BKAI embeddings + Gemini.

Approved documents and typed business records support bounded corrective retrieval, confidence gates, quoted feedback slots, persistent conversations and audited knowledge publication. The system does not provide clinical diagnosis or confirm real bookings/refunds.

## Product

- Customer website/chat: `http://127.0.0.1:5173/`
- Employee inbox: `http://127.0.0.1:5173/#/employee`
- Knowledge workflow: `http://127.0.0.1:5173/#/knowledge`
- Admin workspace: `http://127.0.0.1:5173/#/admin` (admin role required)

![Admin workspace with labeled demonstration data](reports/deployment_m8/portfolio/admin-overview.png)

[Recorded UI tour](reports/deployment_m8/portfolio/careconnect-admin-tour.webm) uses labeled synthetic operational counts and actual stored partial evaluation summaries; no Gemini calls.

## Run natively on Windows

Frontend, backend, PostgreSQL và Qdrant chạy **riêng, không Docker**. Các lệnh dưới dùng PowerShell, thư mục dự án trên máy hiện tại là `D:\careconnect-ai`; đổi đường dẫn nếu cài ở nơi khác. Môi trường đã kiểm tra: Python 3.12.10, Node 24.14.1, PostgreSQL 17 và Qdrant native.

### 1. Cài đặt lần đầu

Cần Python 3.12, Node/npm và PostgreSQL 17 binaries có sẵn. Xem [cài database](docs/database-setup.md) nếu máy chưa có PostgreSQL. Không chạy lại bước tạo môi trường nếu máy đã cài đầy đủ.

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

BKAI là embedding production hiện tại; BGE-M3 thuộc thí nghiệm riêng. Hướng dẫn đầy đủ và phục hồi checkpoint: [embedding](docs/embedding-setup.md), [knowledge base](docs/knowledge_base.md), [ingestion](docs/ingestion-setup.md).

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

Quyền truy cập được backend kiểm tra lại ở request tiếp theo. Không ghi mật khẩu thật vào tài liệu hoặc tự nâng quyền trong script khởi động. Xem thêm [nhân viên/handoff](docs/m6.3-m6.4-setup.md), [Admin](docs/m7.7-setup.md), [duyệt tri thức](docs/m7.1-setup.md).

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

`/health/ready` xác minh các dependency, không chứng minh Gemini còn quota. `scripts/check_deployment.py` kiểm tra thêm proxy và chặn tệp bí mật, đồng thời cập nhật báo cáo `reports/deployment_m8/deployment-smoke.json`. Video/ảnh portfolio phía trên dùng fixture có nhãn, không thay cho kiểm thử live.

Kết quả kiểm tra trực tiếp trên máy ngày 14/12/2026 được lưu trong [báo cáo demo](reports/demo_live_2026_12_14/README.md), gồm phạm vi đã thử và vấn đề feedback live còn cần xử lý.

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

Chi tiết vận hành: [deployment guide](docs/deployment_guide.md). Các lệnh trên phục vụ loopback trên máy, chưa cấu hình public hosting/TLS/domain.

## Architecture and technical documentation

[Architecture diagram](docs/system_architecture.md) · [Database design](docs/database_design.md) · [RAG diagram](docs/rag_pipeline.md) · [Confidence](docs/confidence_estimation.md) · [Feedback diagram](docs/feedback_pipeline.md) · [Conversations](docs/conversation_management.md) · [API reference](docs/api_documentation.md) · [Project scope](docs/proposal.md).

Swagger: `http://127.0.0.1:8000/docs`. `/health` checks liveness; `/health/ready` checks DB/schema/index dependencies. Neither proves Gemini quota is available.

## Evaluation status

| Experiment | Evidence | Interpretation |
|---|---|---|
| Dataset M7.2 | QA 300, feedback 120, gaps 60, integration 20 specifications | Synthetic grouped evaluation material |
| Embedding M7.3 | BKAI vs BGE-M3 on common corpus | Validation selection within experiment; configured runtime remains BKAI |
| RAG M7.4 run3 | 345/1,500 attempted; 330 outputs; 43 reviewed | Provider-limited development data; no final winner |
| Confidence M7.5 run2 | 52 drafts; six labeled; zero shared four-method cases | Incomplete; no calibrated-probability claim |
| Feedback M7.6 run5 | Controlled 120/120; live Gemini 0/120 | Oracle/template replay is not Gemini quality |

[Evaluation report](docs/evaluation_report.md) preserves failures, denominators and N/A values. [Release evidence](reports/deployment_m8/README.md) separates software tests from live experiments. No patient deployment, clinical effectiveness, production SLA or complete bill is claimed.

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

Release tests cover isolated DB/index lifecycle, authorization, conversation-state races, injection/schema/citation contracts and UI transport faults. Contract tests do not measure live-model attack success. [M8 checklist](docs/m8-checklist.md) records checks and limits.

[CV/interview material](docs/portfolio.md) · [Vietnamese history and milestone links](README.vi.md).

Local deployment is tested. Public hosting/TLS/domain, a second-machine installation, a backup restore drill and completion of quota-blocked experiments remain separate work.

## M7 compact quota recovery

A separate 60-QA / 40-feedback study now uses a shared project/model ledger, 5 RPM pacing, a 300-request daily study cap, current-day usage confirmation and operation-specific resume tapes. Original full-size runs stay unchanged. See the [recovery guide](docs/m7-quota-recovery.md) and [current execution checkpoint](reports/m7_quota_recovery/v1/RUN_PROGRESS.md). Controlled replay, eventual recovered outputs and first-request availability are reported separately; incomplete live work is not labeled complete.
