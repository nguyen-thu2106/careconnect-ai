# M2.1.06 — Kết quả Document Embedding

BKAI local CPU, snapshot 08/12/2026. 1.014 chunk đủ điều kiện → matrix float32 (1014, 768); 895 text khác nhau, 100 SQL record chunks không encode. Không ghi PostgreSQL/Qdrant.

Lần hoàn tất dùng lại 160 vector đã lưu và encode thêm 735. Chạy lại thật dùng lại toàn bộ 895 unique, encode mới 0 và không nạp model embedding. Hash binary và metadata giống nhau.

Artifact directory: `D:\careconnect-ai\.run\ingestion\embeddings\db0d8398d9c4ced79d6e4dff3344b7d419f2504e80a5192fc162abbee91bce7c`.

Vector SHA-256: `20a219b6c7134447205acb2fca426fee590c41799df8b5905097f707249bf9ee`.

Metadata SHA-256: `7686061b78640718ca8e9e340271163998c9e92d9330a06756af31de19557936`.

Các dòng mẫu dưới đây chỉ hiển thị 8/768 thành phần để kiểm tra mapping, không diễn giải chúng thành nhãn hoặc chất lượng retrieval.

## Hàng 0

```json
{
  "chunk_id": "e1b13abe-3b0a-5968-baf9-4aa2c4a77b1f",
  "document_id": "DOC-POL-001",
  "source": "knowledge_base/policies/pol001.md",
  "token_count": 23,
  "norm": 1.0000001192092896,
  "first_8_values": [
    0.004243673291057348,
    0.005224534776061773,
    0.019481191411614418,
    0.01425404567271471,
    -0.003756142919883132,
    0.028866950422525406,
    0.04021192714571953,
    -0.03542156517505646
  ]
}
```

## Hàng 1

```json
{
  "chunk_id": "2cd8075f-9294-5a5d-8958-4ebe4e6f096a",
  "document_id": "DOC-POL-001",
  "source": "knowledge_base/policies/pol001.md",
  "token_count": 33,
  "norm": 1.0,
  "first_8_values": [
    -0.005202944856137037,
    -0.0261750016361475,
    0.016663705930113792,
    -0.010328155010938644,
    -0.008254708722233772,
    -0.0035207464825361967,
    0.0808243602514267,
    -0.04242876172065735
  ]
}
```

## Hàng 2

```json
{
  "chunk_id": "9ca82879-31ff-51b9-80d6-f8cf7881307d",
  "document_id": "DOC-POL-001",
  "source": "knowledge_base/policies/pol001.md",
  "token_count": 54,
  "norm": 0.9999999403953552,
  "first_8_values": [
    0.02256144769489765,
    0.017438028007745743,
    0.02709754928946495,
    -0.08121851086616516,
    0.01116971019655466,
    0.06270819157361984,
    0.006373546551913023,
    -0.03568423539400101
  ]
}
```

15 kiểm thử job/cache + 13 kiểm thử embedding regression đạt. Binary đã kiểm tra độc lập về shape, dtype, finite/L2, mapping UUID và checksum. Đây chưa phải đánh giá chatbot; Qdrant Indexing thuộc bước M2.1.07 chờ duyệt.
