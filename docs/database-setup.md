# Database Initialization — M1.2

## Cách triển khai

Chạy riêng frontend, backend, PostgreSQL và Qdrant trên Windows. Không dùng Docker/WSL.
PostgreSQL dùng binaries đã cài, nhưng instance riêng tại `.local/postgres`, bind
`127.0.0.1:5433`. Không sửa dịch vụ `postgresql-x64-17` đang có tại cổng 5432.

Qdrant Windows release 1.20.3 tại `.local/qdrant/qdrant.exe`, cổng HTTP 6333 và
gRPC 6334, đều bind `127.0.0.1`. Cấu hình YAML, API key và storage riêng trong `.local/`.
Telemetry được tắt. Binary được tải từ release GitHub chính thức, kiểm tra digest:

```text
209ccb4f18e78d3b04f8b180658a6b9977261f4745a0f2bafc1425fe400c99b5
```

Nguồn release: <https://github.com/qdrant/qdrant/releases/tag/v1.20.3>.
Qdrant hỗ trợ chạy binary cho môi trường phát triển:
<https://qdrant.tech/documentation/installation/>.

## Các lệnh sử dụng

Từ thư mục gốc:

```powershell
& .\scripts\start-databases.ps1
& .\scripts\stop-databases.ps1
```

`start-databases.ps1` khởi tạo nếu chưa có, giữ mật khẩu cũ nếu đã có, khởi động hai
database, chạy migration rồi kiểm tra readiness. Dữ liệu đã tồn tại được giữ nguyên.
Nếu cổng bị tiến trình khác chiếm, script không tự dừng tiến trình đó.

## Cấu hình trong .env

| Biến | Mục đích |
| --- | --- |
| `POSTGRES_BIN_DIR` | Thư mục PostgreSQL chứa initdb.exe, pg_ctl.exe, psql.exe. |
| `DATABASE_URL` | URL `postgresql+psycopg` của ứng dụng; database `careconnect`, role `careconnect_app`. |
| `TEST_DATABASE_URL` | URL database riêng `careconnect_test` cho kiểm thử migration và integration. |
| `DATABASE_ADMIN_URL` | Role bootstrap `careconnect_admin`; chỉ dùng quản lý instance của dự án. |
| `SCM_STORAGE` | `postgres` cho lưu trữ bền vững; `memory` chỉ phục vụ thử nghiệm cũ. |
| `QDRANT_URL`, `QDRANT_API_KEY` | URL loopback và key Qdrant. |
| `QDRANT_COLLECTION` | `clinic_knowledge`: M2.1.07 đã import 1.014 dense point ready. |
| `EMBEDDING_DIMENSION` | 768, đã xác nhận với BKAI ở M1.4. |

Script tự tạo mật khẩu/key ngẫu nhiên. Role ứng dụng không phải superuser,
không có quyền tạo database/role; sở hữu hai database riêng phục vụ dự án/kiểm thử.
`DATABASE_ADMIN_URL` không được dùng khi xử lý request FastAPI.
Không lưu mật khẩu trong Alembic ini hoặc frontend. `.env` và `.local/` đều bị Git bỏ qua.
Nếu sao lưu/phục hồi, cần giữ cả `.env` và dữ liệu; không xóa `.local` để xử lý lỗi kết nối.

## Migration

SQLAlchemy 2.0.59, psycopg 3.3.9, Alembic 1.20.1 và qdrant-client 1.20.0
được pin trong `backend/requirements.txt`.

Từ `backend`:

```powershell
& .\.venv\Scripts\python.exe -m alembic upgrade head
& .\.venv\Scripts\python.exe -m alembic current
& .\.venv\Scripts\python.exe -m alembic check
```

Schema head `0002_m218` có 25 bảng ứng dụng và `alembic_version` (23 bảng M1.2 + 2 bảng lifecycle M2.1.08).
Không tự gọi create_all khi backend
khởi động. Đổi schema qua migration mới. Việc thử downgrade chỉ chạy trên database
kiểm thử đã chỉ định, không thực hiện trên dữ liệu ứng dụng.

## Kiểm tra kết nối và lưu trữ

```powershell
& .\.venv\Scripts\python.exe -m app.check_databases --smoke
```

Kết quả thành công gồm PostgreSQL revision `0002_m218`, `tables: 25`, Qdrant `status: ok`
và `vector_smoke_test: true`. `/health/ready` chỉ đọc; không tạo collection thử.
`--smoke` tạo collection mang tên probe duy nhất, ghi/truy vấn rồi xóa nó.

Ở M1.2 chỉ tạo collection probe. M1.4 đã tạo `clinic_knowledge` với dense 768/Cosine,
sparse bm25 IDF và metadata BKAI. M2.1.07 đã import 1.014 point;
xem [ingestion setup](ingestion-setup.md) và [embedding setup](embedding-setup.md).

Log native: `.local/postgres.log`, `.local/qdrant/qdrant.log`.
Nếu database lỗi, API trả `503 database_unavailable`; frontend giữ mã tin để có thể thử lại.
Sau khi database hoạt động, cùng mã tin đã lưu sẽ được nhận diện là trùng.

## Phạm vi dữ liệu

SCM hiện ghi hội thoại, tin nhắn, trạng thái nội bộ và kết quả chống trùng vào PostgreSQL.
Các bảng phòng khám, logging/evaluation và handoff đã có schema nhưng chưa seed dữ liệu
hay xây nghiệp vụ tương ứng. Chỉ dùng nội dung thử nghiệm giả lập ở giai đoạn này.
Các phiên RAM từ M1.1 không được nhập tự động; tạo phiên mới sau khi chuyển sang PostgreSQL.

Hội thoại PostgreSQL, token hash và chống trùng được giữ sau restart, trong thời hạn token.
Hết hạn chỉ từ chối truy cập; chưa có tác vụ tự xóa hội thoại. Giới hạn 1000 phiên tính theo
phiên còn hiệu lực; chính sách lưu/xóa dữ liệu dài hạn sẽ được bổ sung khi phát triển sản phẩm.
