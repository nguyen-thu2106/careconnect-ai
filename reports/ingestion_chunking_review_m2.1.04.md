# M2.1.04 — Mẫu Recursive Chunking

Mẫu thực tế từ bộ dữ liệu giả lập M1.3. 242 nguồn, 337 block, 1.114 chunk; token min/median/max: 10/32/151, đã gồm 2 special tokens. 100 record có cấu trúc giữ nguyên. Không tạo vector hoặc ghi database.

Mọi mục của corpus hiện tại đều ngắn nên overlap thực tế = 0. Cấu hình overlap tối đa 32 token được kiểm thử bằng đoạn dài và tokenizer BKAI thật. Heading path chỉ là metadata, chưa được thêm prefix vào embedding text.

## CSV-BRANCHES

Chunk ID: `a091a5f8-fba5-59cd-8d01-1839edcc23ef`.

Nguồn: `structured_data/branches.csv`; vị trí: `{"record_number": 1, "physical_line_end": 2, "display_char_start": 0, "display_char_end": 127, "raw_block_line_start": 1, "raw_block_line_end": 1}`.

Heading path: ``; token count: **50**; overlap: **0**.

Nội dung để hiển thị/trích dẫn:

```text
{"branch_id": "BR001", "name": "Trung Tâm", "address": "Lô mô phỏng A1, khu Trung Tâm, thành phố giả lập An Minh", "phone": ""}
```

Nội dung đã tách từ để encode sau:

```text
{ " branch_id " : " BR001 " , " name " : " Trung_Tâm " , " address " : " Lô mô_phỏng A1 , khu Trung_Tâm , thành_phố giả lập An_Minh " , " phone " : " " }
```

## CSV-SERVICE_PRICES

Chunk ID: `6400132e-06c6-5a63-bea4-a2a9a5170bfb`.

Nguồn: `structured_data/service_prices.csv`; vị trí: `{"record_number": 1, "physical_line_end": 2, "display_char_start": 0, "display_char_end": 158, "raw_block_line_start": 1, "raw_block_line_end": 1}`.

Heading path: ``; token count: **86**; overlap: **0**.

Nội dung để hiển thị/trích dẫn:

```text
{"price_id": "PRI001", "service_id": "SVC001", "branch_id": "BR001", "price": "180000", "currency": "VND", "effective_from": "2026-12-01", "effective_to": ""}
```

Nội dung đã tách từ để encode sau:

```text
{ " price_id " : " PRI001 " , " service_id " : " SVC001 " , " branch_id " : " BR001 " , " price " : " 180000 " , " currency " : " VND " , " effective_from " : " 2026 - 12 - 01 " , " effective_to " : " " }
```

## DOC-POL-001

Chunk ID: `e1b13abe-3b0a-5968-baf9-4aa2c4a77b1f`.

Nguồn: `knowledge_base/policies/pol001.md`; vị trí: `{"line_start": 19, "line_end": 42, "display_char_start": 0, "display_char_end": 96, "raw_block_line_start": 2, "raw_block_line_end": 4, "source_line_start": 20, "source_line_end": 22}`.

Heading path: `Đặt lịch`; token count: **23**; overlap: **0**.

Nội dung để hiển thị/trích dẫn:

```text
# Đặt lịch

> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.
```

Nội dung đã tách từ để encode sau:

```text
# Đặt lịch > Dữ_liệu hoàn_toàn giả lập của CareConnect Clinic , chỉ dùng phát_triển và đánh_giá .
```

## DOC-SVC001

Chunk ID: `5e6983bc-2d79-5de0-858e-73162603737d`.

Nguồn: `knowledge_base/services/svc001.md`; vị trí: `{"line_start": 41, "line_end": 65, "display_char_start": 0, "display_char_end": 110, "raw_block_line_start": 2, "raw_block_line_end": 4, "source_line_start": 42, "source_line_end": 44}`.

Heading path: `Khám tổng quát ban đầu`; token count: **24**; overlap: **0**.

Nội dung để hiển thị/trích dẫn:

```text
# Khám tổng quát ban đầu

> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.
```

Nội dung đã tách từ để encode sau:

```text
# Khám tổng_quát ban_đầu > Dữ_liệu hoàn_toàn giả lập của CareConnect Clinic , chỉ dùng phát_triển và đánh_giá .
```

Bản xuất đầy đủ: `.run/ingestion/chunks.jsonl`. Không đưa chuỗi đã tách từ qua API dành cho raw text lần nữa. Ngày hiệu lực/approval/version sẽ được hoàn thiện ở M2.1.05.
