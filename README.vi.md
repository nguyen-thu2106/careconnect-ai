# CareConnect AI

Nền tảng CSKH tiếng Việt. Đã hoàn thành M1.1–M1.4 (M1.4 chọn BKAI theo yêu cầu): SCM qua REST API/session/polling,
lưu hội thoại bằng PostgreSQL, bộ Knowledge Base giả lập và embedding BKAI local đã kiểm tra.
Chat dùng Query Understanding → SQL + BKAI dense + BM25 → RRF → cross-encoder → kiểm tra bằng chứng/tìm bổ sung có giới hạn → Gemini, trả lời kèm nguồn.

**M2.1 Knowledge Ingestion đã hoàn thành cả 8 bước**: 100 bản ghi chuẩn, 337 tài liệu/
1.114 chunk và 1.014 vector BKAI; có cập nhật phiên bản, rút nguồn và phục hồi re-index.
**M2.2 Baseline RAG Engine đã hoàn thành cả 9 phần**, tích hợp API, lưu hội thoại và frontend xem nguồn.
Xem [checklist M2.2](docs/m2.2-checklist.md) và [hướng dẫn RAG/API](docs/rag-setup.md).

**M2.3 Baseline Evaluation hoàn thành ngày 09/12/2026**: 40 câu retrieval, 60 câu QA và báo cáo
đủ 5 chỉ số. Recall@5 strict 0,517; Correctness trung bình lượt đầu 0,867/1 theo rubric của trợ lý.
Xem [báo cáo và hạn chế](reports/baseline_m2.3/README.md), [checklist M2.3/DoD M2](docs/m2.3-checklist.md).
Đã đủ 6/6 tiêu chí bàn giao Milestone 2; baseline còn lỗi retrieval/context, điều kiện ưu đãi và action.

**M3.1 Query Understanding đã hoàn thành**: hiểu câu nối tiếp, sửa chi nhánh, lịch sử có giới hạn,
viết lại/tách câu hỏi và chọn chiến lược. Engine `query_understanding_v1` được giữ để kiểm tra lại phiên bản này.
Xem [hướng dẫn M3.1](docs/m3.1-setup.md), [checklist](docs/m3.1-checklist.md), [kết quả](reports/understanding_m3.1/README.md).

**M3.2 Multi-source Retrieval đã hoàn thành**: engine `multisource_rag_v1` có đủ 7 thành phần của roadmap và được giữ để đối chiếu.
BM25 dùng collection riêng, reranker BGE chạy CPU local với fallback RRF có ghi trace.
138 backend tests, HTTP 8/8 và browser 7/7 đạt; đã đo 64 retrieval và 60 QA, giữ cả lỗi và recovery riêng.
Xem [cài đặt và vận hành](docs/m3.2-setup.md), [checklist](docs/m3.2-checklist.md),
[kết quả kiểm tra và giới hạn](reports/multisource_m3.2/README.md).

**M3.3 Corrective Retrieval V4 đã hoàn thành**: engine đối chiếu `corrective_rag_v1`, có đủ 8 thành phần đánh giá relevance/coverage/validity/conflict,
refine, retry, loop control và preliminary knowledge gap. Tối đa2 vòng retrieval/40 giây cooperative; ghi gap đúng run/session, không tự cập nhật KB.
207 backend tests, HTTP10/10 và browser7/7 đạt. Đã đánh giá72 QA, correctness/faithfulness0,993 theo rubric trợ lý; còn lỗi generation tự thêm quy tắc ngày lễ.
Xem [hướng dẫn](docs/m3.3-setup.md), [checklist](docs/m3.3-checklist.md), [báo cáo và giới hạn](reports/corrective_m3.3/README.md).
M4.1 bổ sung engine đối chiếu `confidence_estimation_v1`: đo R/C/G/S/F, kiểm chứng toàn bộ claims trước khi công bố và lưu assessment theo run. Xem [checklist M4.1](docs/m4.1-checklist.md), [vận hành](docs/m4.1-setup.md), [bằng chứng và giới hạn](reports/confidence_m4.1/README.md). M4.2 bổ sung engine đối chiếu `decision_engine_v1`: quyết định theo evidence, confidence và điều kiện bắt buộc; dùng ngưỡng tạm0,85/0,65 và chung ngân sách2 vòng retrieval. Xem [checklist M4.2](docs/m4.2-checklist.md), [vận hành](docs/m4.2-setup.md), [báo cáo](reports/decision_m4.2/README.md). M4.3 đã hoàn thành6/6 công việc đánh giá P0:180 câu/90 nhóm, selection trước test và18 lượt sensitivity. Test factual tự trả lời6/40 (15%), escalation F1=0,593 trên các lượt completed; lỗi provider và lỗi định tuyến còn làm giảm coverage. Chưa đủ bằng chứng đổi ngưỡng0,85/0,65; calibration/logistic regression P1 chưa triển khai. Xem [checklist M4.3](docs/m4.3-checklist.md), [kết quả và giới hạn](reports/confidence_m4.3/README.md).

**M5.1 Feedback Classification đã hoàn thành 5/5 công việc**: engine đối chiếu `feedback_router_v1`, 10 loại phản hồi, phân loại nhiều nhãn, validation và router QA/feedback/hỗn hợp/human. 383 backend tests, HTTP14/14 và browser6/6 đạt. Test synthetic lần đầu 38/40 đúng; hai lỗi cùng nhóm đã sửa bằng regression, chưa có holdout mới sau sửa. Chưa tạo FeedbackCase (M5.3). Xem [checklist M5.1](docs/m5.1-checklist.md), [vận hành](docs/m5.1-setup.md), [kết quả và giới hạn](reports/feedback_m5.1/README.md).

**M5.2 Information Collection hoàn thành 8/8 công việc**: engine đối chiếu `information_collection_v1`, trích xuất và thu thập đa lượt, sửa thông tin, không hỏi lặp, tối đa 4 lượt hỏi mỗi tình huống. 436 backend tests, HTTP12/12 và browser6/6 đạt. Benchmark Gemini có nhiều HTTP429 nên chưa kết luận chất lượng production. Xem [checklist](docs/m5.2-checklist.md), [vận hành](docs/m5.2-setup.md), [báo cáo và giới hạn](reports/collection_m5.2/README.md). M5.3 được bổ sung bên dưới.

**M5.3 Feedback Decision & Summarization hoàn thành 7/7 công việc**: engine mặc định `feedback_decision_v1`, ICS + hard required slots, policy RAG, quyết định, tóm tắt trích xuất có nguồn, report và lưu case/slot nguyên tử. Có API/viewer theo phiên, migration `0004_m53`. 496 backend tests và 40 controlled cases; HTTP thật có một lỗi QA quota được giữ nguyên, summary pilot ba HTTP429 có fallback. Xem [checklist](docs/m5.3-checklist.md), [vận hành](docs/m5.3-setup.md), [kết quả và giới hạn](reports/feedback_decision_m5.3/README.md). Chưa triển khai tiếp quản thực tế của M6.

**M6.1 Customer Website hoàn thành 3/3 công việc**: Home/Services/Pricing/About/Contact/FAQ, widget nổi xuyên trang, nút yêu cầu nhân viên và polling2,5 giây. Dữ liệu dịch vụ/giá/chi nhánh từ nguồn đã duyệt, HTTP khách không trả report nội bộ. Backend510 bài được xác nhận (một timeout Qdrant kiểm lại riêng), browser17+7 nhóm đạt; QA thật còn lỗi quota được giữ nguyên. Xem [checklist](docs/m6.1-checklist.md), [vận hành](docs/m6.1-setup.md), [báo cáo](reports/customer_website_m6.1/README.md). Chưa triển khai workflow nhân viên M6.2–M6.4.

## Chạy local trên Windows

### 1. Khởi động database

```powershell
Set-Location D:\careconnect-ai
& .\scripts\start-databases.ps1
```

Script dùng PostgreSQL 17 đã cài tại `D:\PostgreSQL\17\bin`, tạo instance riêng của
dự án tại cổng **5433**; giữ nguyên PostgreSQL hiện có tại 5432.
Qdrant **1.20.3** chạy native Windows tại cổng **6333**, chỉ bind loopback và yêu cầu API key.
Mật khẩu được tạo ngẫu nhiên và lưu trong `.env`; dữ liệu tại `.local/`. Cả hai được Git bỏ qua.

Lần cài mới: tạo `backend/.venv`, cài `backend/requirements.txt`, sao chép `.env.example`
thành `.env` nếu chưa có, cấu hình `POSTGRES_BIN_DIR` đúng đường dẫn đã cài, rồi chạy script.
Qdrant được tải từ GitHub chính thức và kiểm tra SHA-256 trước khi chạy.

### 2. Backend — terminal riêng

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m uvicorn app.admin.application:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend — terminal riêng

```powershell
Set-Location D:\careconnect-ai\frontend
npm.cmd run dev
```

Lần cài mới chạy `npm.cmd ci` trước. Mở <http://127.0.0.1:5173> → **Tạo phiên** → **Gửi**.
Swagger: <http://127.0.0.1:8000/docs>.
Health ứng dụng: <http://127.0.0.1:8000/health>.
Readiness PostgreSQL/Qdrant/schema: <http://127.0.0.1:8000/health/ready>.
Vite proxy chuyển `/api` và `/health` tới backend; không đưa khóa bí mật ra frontend.

Nhấn `Ctrl+C` trong từng terminal để dừng frontend/backend.
Khi cần dừng database riêng của dự án:

```powershell
Set-Location D:\careconnect-ai
& .\scripts\stop-databases.ps1
```

## Migration và kiểm tra database

Script khởi động đã chạy `alembic upgrade head`. Có thể kiểm tra thủ công:

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m alembic current
& .\.venv\Scripts\python.exe -m alembic check
& .\.venv\Scripts\python.exe -m app.check_databases --smoke
```

Migration đầu tiên `0001_m12` có **23 bảng**; head hiện tại `0002_m218` có **25 bảng**,
thêm trạng thái corpus và nhật ký cập nhật. Vector smoke test tạo collection riêng,
ghi/đọc một vector 3 chiều rồi xóa collection thử. Collection `clinic_knowledge`
đã tạo ở M1.4 với dense 768/Cosine và sparse bm25 IDF; M2.1.07 đã ghi **1.014 dense vector ready**.
Sparse placeholder trong collection baseline giữ nguyên; M3.2 có 1.014 sparse vector ở collection BM25 riêng theo phiên bản corpus.

## Embedding BKAI local

Đã tải và kiểm tra `bkai-foundation-models/vietnamese-bi-encoder`, 768 chiều, 256 token,
tách từ PyVi. Không cần embedding API key. Runtime CPU cài riêng, không dùng Docker.
Xem [hướng dẫn cài/chạy lại và kết quả đo](docs/embedding-setup.md),
[checklist M1.4](docs/m1.4-checklist.md). Metadata giấy phép BKAI/backbone khác nhau được ghi trong hướng dẫn.

## Gemini

Mở `.env` ở thư mục gốc và điền:

```dotenv
GEMINI_API_KEY=PASTE_YOUR_KEY_HERE
GEMINI_MODEL=gemini-flash-lite-latest
SCM_STORAGE=postgres
SCM_SESSION_TTL_SECONDS=3600
```

Các URL/mật khẩu PostgreSQL và Qdrant key được script setup tạo sẵn.
Không chép mật khẩu thật vào `.env.example`, source code hoặc chat.
Lấy Gemini key tại <https://aistudio.google.com/apikey>, kiểm tra bằng:

```powershell
Set-Location D:\careconnect-ai\backend
& .\.venv\Scripts\python.exe -m app.check_gemini
```

Lệnh kiểm tra và chat RAG đều gọi Gemini thật, sử dụng quota API. Key chỉ dùng phía backend.

## Kiểm thử

Kiểm tra bộ dữ liệu M1.3 từ thư mục gốc, không cần database:

```powershell
& .\backend\.venv\Scripts\python.exe .\scripts\validate_knowledge_base.py
& .\backend\.venv\Scripts\python.exe -m unittest discover -s scripts -p test_knowledge_base.py -v
```

Kiểm tra ứng dụng và PostgreSQL:

```powershell
Set-Location D:\careconnect-ai\backend
$env:RUN_DATABASE_TESTS='1'
$env:RUN_RAG_TESTS='1'
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
& .\.venv\Scripts\python.exe -m pip check
Set-Location ..\frontend
npm.cmd run build
npm.cmd run lint
npm.cmd run test:e2e
```

Kiểm thử PostgreSQL dùng riêng `careconnect_test`, bao gồm rollback/re-upgrade migration;
không downgrade database ứng dụng `careconnect`. Bỏ `RUN_DATABASE_TESTS` thì bỏ qua kiểm thử DB thật.
E2E mặc định kiểm tra RAG bằng Chrome trên Windows, gọi Gemini thật và sử dụng quota; cần chạy database/backend/frontend trước.
48 tests liên quan M2.2 đã đạt; lệnh discover toàn bộ còn chứa các nhóm milestone khác có cờ chạy riêng.
Ảnh desktop/mobile tại `frontend/test-results/` được Git bỏ qua.

Để kiểm tra dữ liệu giữ lại sau restart thật (script sẽ tạm dừng/khởi động lại hai database của dự án):

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe .\scripts\verify_persistence.py
```

## Tài liệu

- [M3.1 Query Understanding: setup/API](docs/m3.1-setup.md)
- [Checklist M3.1](docs/m3.1-checklist.md)
- [Báo cáo kiểm thử M3.1](reports/understanding_m3.1/README.md)
- [Báo cáo đánh giá Baseline RAG M2.3](reports/baseline_m2.3/README.md)
- [Checklist M2.3 và DoD Milestone 2](docs/m2.3-checklist.md)
- [Chạy lại đánh giá và quy tắc chấm](docs/m2.3-setup.md)
- [Checklist M2.2 hoàn tất](docs/m2.2-checklist.md)
- [RAG setup, API và giới hạn](docs/rag-setup.md)
- [Checklist M2.1 hoàn tất](docs/m2.1-checklist.md)
- [M2.1.01–08 Ingestion và cập nhật Knowledge Base](docs/ingestion-setup.md)
- [Embedding BKAI và kết quả M1.4](docs/embedding-setup.md)
- [Knowledge Base giả lập và dữ liệu đánh giá](datasets/README.md)
- [Checklist M1.3 và kiểm tra chất lượng](docs/m1.3-checklist.md)
- [Thiết kế ERD và data dictionary](docs/database_design.md)
- [Thiết lập PostgreSQL/Qdrant native](docs/database-setup.md)
- [Checklist M1.2 và kết quả kiểm tra](docs/m1.2-checklist.md)
- [SCM API](docs/scm-setup.md)
- [Checklist M1.1 — lịch sử nền tảng](docs/m1.1-checklist.md)

Môi trường hiện tại chạy native Windows. Các file Docker M1.1 được giữ làm cấu hình
tham khảo; chúng chưa được cấu hình để kết nối các database native ở M1.2.

- [M7.1 Quản lý Knowledge Gap và xuất bản tri thức](docs/m7.1-setup.md)
- [Checklist M7.1](docs/m7.1-checklist.md)
- [M7.2 Evaluation Dataset v1: dữ liệu, schema và cách chạy validator](evaluation/m7.2/v1/README.md)
- [Checklist M7.2](docs/m7.2-checklist.md)
- [M7.3 BKAI và BGE-M3: cấu hình và cách chạy lại](docs/m7.3-setup.md)
- [Báo cáo Embedding Experiments M7.3](reports/embedding_experiments_m7.3/README.md)
- [M7.4 RAG Experiments: setup, quota và cách tiếp tục](docs/m7.4-setup.md)
- [Checklist M7.4](docs/m7.4-checklist.md)
- [Tiến độ và kết quả pilot M7.4](reports/rag_experiments_m7.4/README.md)
- [M7.5 Confidence Experiments: phương pháp và chạy tiếp từ checkpoint](docs/m7.5-setup.md)
- [Checklist M7.5](docs/m7.5-checklist.md)
- [Tiến độ Confidence Experiments M7.5](reports/confidence_experiments_m7.5/README.md)
- [M7.6 Feedback Experiments: phương pháp và cách chạy](docs/m7.6-setup.md)
- [Checklist M7.6](docs/m7.6-checklist.md)
- [Controlled replay và trạng thái live M7.6](reports/feedback_experiments_m7.6/README.md)
- [Báo cáo kiểm tra và bản bàn giao M7.2](reports/evaluation_dataset_m7.2/README.md)
- [M6.3–M6.4 Dashboard nhân viên và Human Handoff](docs/m6.3-m6.4-setup.md)
- [Checklist M6.3–M6.4](docs/m6.3-m6.4-checklist.md)
- [M6.2 Conversation Backend: API, trạng thái và retry](docs/m6.2-setup.md)
- [Checklist M6.2](docs/m6.2-checklist.md)


**M7.7 Admin Dashboard (P1)**: sáu trang quản trị tại `#/admin`, cookie nội bộ và RBAC admin. Xem [vận hành](docs/m7.7-setup.md), [checklist](docs/m7.7-checklist.md), [kiểm chứng](reports/admin_dashboard_m7.7/README.md). Benchmark live Gemini còn thiếu được hiển thị trung thực.
