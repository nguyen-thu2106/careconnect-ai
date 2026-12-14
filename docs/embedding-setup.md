# Embedding BKAI — M1.4

Hoàn tất ngày 08/12/2026 theo lựa chọn của người dùng: **bkai-foundation-models/vietnamese-bi-encoder**.
Chạy local CPU, không cần Gemini API key, không dùng Docker. Frontend/backend vẫn chạy riêng.

## Cấu hình đã xác nhận

- Revision cố định: `84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0`.
- Vector **768 chiều**, mean pooling, chuẩn hóa L2, so sánh Cosine.
- Tối đa **256 token gồm 2 token đặc biệt**; còn 254 token nội dung theo tokenizer của model.
- Chuẩn hóa Unicode NFC/khoảng trắng và tách từ **PyVi 0.1.1** cho cả query/document, không thêm prefix.
- CPU, 2 threads, batch 2 cho máy hiện tại. Model chỉ tải khi cần; mỗi process có instance cache riêng.
- Service từ chối đầu vào quá dài, không âm thầm cắt mất nội dung.

[Model card BKAI](https://huggingface.co/bkai-foundation-models/vietnamese-bi-encoder)
yêu cầu tách từ trước khi embedding. Metadata BKAI ghi Apache-2.0, trong khi
[backbone PhoBERT-base-v2](https://huggingface.co/vinai/phobert-base-v2) ghi AGPL-3.0.
Đã ghi cả hai trong `config/embedding_model.json`; đây chưa phải kết luận về quyền phân phối
hoặc sử dụng thương mại của toàn bộ chuỗi model. [PyVi](https://github.com/trungtv/pyvi) dùng MIT.

## Cài đặt và chạy lại

Đã thực hiện trên máy này. Khi cài lại, chạy từ thư mục gốc:

```powershell
Set-Location D:\careconnect-ai
& .\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements-embedding.txt
& .\backend\.venv\Scripts\python.exe .\scripts\setup_embedding.py
& .\scripts\start-databases.ps1
Set-Location backend
& .\.venv\Scripts\python.exe -m app.check_embedding --ensure-collection --report ../reports/embedding_smoke.json
```

Setup tải các file allowlist của đúng revision từ Hugging Face, kiểm tra checksum từng file,
chỉ dùng weights safetensors; SHA-256 weights:
`e681accadaec87e79901db0c3f68e33d996cba334633b6dd0b2483dba4f398e0` (540015464 byte).
Model nằm trong `.local/models/`, không đưa vào Git. Runtime tải từ đĩa với
`local_files_only=True`, `trust_remote_code=False`, không tự tải model khác.

Setup điền các biến `EMBEDDING_*` vào `.env`, giữ các khóa hiện có. Cấu hình mẫu ở `.env.example`;
không cần paste embedding API key vì đây là model local. Đổi `EMBEDDING_MODEL_PATH` nếu chuyển nơi lưu.
Runtime embedding cài riêng để backend web có thể cài nhẹ khi chưa cần RAG.

## Dùng trong backend

```python
from app.embeddings.service import get_embedding_service

embedding = get_embedding_service()
queries = embedding.embed_queries(["Chi nhánh mở cửa lúc mấy giờ?"])
documents = embedding.embed_documents(["Chi nhánh phục vụ từ thứ Hai đến thứ Bảy."])
```

Kết quả là NumPy float32 `(số_text, 768)`. Bắt `InputTooLong` và chia chunk theo tokenizer trước
khi embedding tài liệu dài. `evaluation_windows` chỉ dùng cho phép đo M1.4; loader/chunking
production thuộc M2. `EmbeddingProvider` tạo ranh giới thay adapter; model mới vẫn cần kiểm tra
tokenizer, tiền xử lý và metadata, rồi tạo collection khác/re-index nếu thay embedding space.

## Qdrant

`clinic_knowledge` đã tạo với `dense`: 768/Cosine, sparse `bm25`: IDF và metadata model/revision/
preprocessing. Có index document_id, category, branch_id, approval_status, version,
effective_from/effective_to. Ở M1.4 collection còn rỗng; **M2.1.07 đã import 1.014 dense point ready**.
Chat đã dùng Baseline RAG ở [M2.2](rag-setup.md); xem thêm [ingestion setup](ingestion-setup.md).
Sparse vector mới được khai báo; thuật toán sinh BM25 thuộc M2.

Lệnh setup collection chạy lại được, từ chối cấu hình/provenance không tương thích,
không xóa collection đang có. M2 cần chuyển ngày hiệu lực sang RFC3339 cho index DATETIME.
Smoke test dùng collection tạm để ghi/truy vấn vector thật, rồi dọn collection tạm.

## Kết quả đo thực tế

Chi tiết: [smoke JSON](../reports/embedding_smoke.json), [pilot JSON](../reports/embedding_bkai_m1.4.json).
13 kiểm thử contract đạt; smoke xác nhận vector, chuẩn hóa, giới hạn token, thứ tự tương đồng và Qdrant.

Pilot dùng 57 tài liệu Markdown chính, 60 cửa sổ; loại FAQ bản sao, CSV, nhãn và fixture khỏi corpus.
Đánh giá 29 câu vector; 11 câu route SQL được loại có lý do trong báo cáo.
Gộp điểm theo tài liệu bằng cosine cao nhất của các cửa sổ.

| Split | Câu | Recall@5 | MRR@10 | NDCG@10 |
| --- | ---: | ---: | ---: | ---: |
| Dev | 24 | 0.958333 | 0.789583 | 0.832174 |
| Test | 5 | 0.800000 | 0.700000 | 0.771241 |

CPU máy hiện tại: load model 9.939 giây; encode corpus 27.872 giây (~2.153 cửa sổ/giây);
query warm p50 87.902 ms, p95 205.048 ms; peak RSS process lấy mẫu mỗi 100 ms: 747.75 MiB.
Smoke process riêng mất 17.815 giây cho load và 3 mẫu, không phải warm query latency.
Đây là pilot trên dữ liệu giả lập nhỏ, chưa đại diện dữ liệu thực hoặc chất lượng chatbot.
Không điều chỉnh theo nhãn test, không khẳng định thắng model khác.

Chạy lại pilot từ thư mục gốc:

```powershell
& .\backend\.venv\Scripts\python.exe .\scripts\benchmark_embeddings.py
```

M2.1.01–07 đã có pipeline, vector artifacts, SQL import và Qdrant indexing;
xem [tiến độ ingestion](ingestion-setup.md). Baseline RAG đã tích hợp ở [M2.2](rag-setup.md).
So sánh thêm BGE-M3 và mở rộng benchmark
để M7; M1.4 hiện chốt BKAI theo yêu cầu, chưa thực hiện phép so sánh nhiều model.
