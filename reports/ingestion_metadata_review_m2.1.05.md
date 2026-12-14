# M2.1.05 — Mẫu Metadata

Lần chạy trên snapshot 08/12/2026: 1.114 chunk, 337 logical document, 100 structured record; 1.014 vector candidates và 100 SQL record chunks. Đây là kế hoạch metadata, chưa tạo vector hoặc ghi database.

Bản ghi CSV có logical document ID REC-<record_id>, vẫn giữ source ID và record ID gốc. Những record không có cột ngày dùng envelope snapshot_only, không khẳng định hiệu lực lịch sử. Branch null là chưa khai báo, không tự mang nghĩa mọi chi nhánh. Ngày cuối bao gồm toàn bộ ngày theo UTC+07:00.

## REC-BR001

```json
{
  "document_id": "REC-BR001",
  "version": 1,
  "chunk_id": "a091a5f8-fba5-59cd-8d01-1839edcc23ef",
  "chunk_index": 0,
  "category": "branch",
  "branch_id": "BR001",
  "branch_scope": "declared",
  "record_id": "BR001",
  "record_table": "branches",
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "structured_record_and_manifest",
  "approval_basis": "source_manifest",
  "effective_from": "2026-12-08T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "dataset_snapshot_only",
  "last_verified_precision": "date",
  "last_verified_basis": "dataset_snapshot",
  "source_id": "CSV-BRANCHES",
  "source": "structured_data/branches.csv",
  "source_sha256": "07ff2d34734a31bdf86ea5298baec2c369ed5db2449f437bc8860ac419bd10da",
  "retrieval_route": "sql",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": false,
  "eligibility_reasons": [
    "structured_sql_record"
  ],
  "referenced_record_ids": [
    "BR001"
  ],
  "requires_structured_lookup": false,
  "locator": {
    "record_number": 1,
    "physical_line_end": 2,
    "display_char_start": 0,
    "display_char_end": 127,
    "raw_block_line_start": 1,
    "raw_block_line_end": 1
  }
}
```

## REC-HOURS-BR001-0

```json
{
  "document_id": "REC-HOURS-BR001-0",
  "version": 1,
  "chunk_id": "531e32ed-4d50-52d8-927b-a27af951fa7b",
  "chunk_index": 0,
  "category": "branch",
  "branch_id": "BR001",
  "branch_scope": "declared",
  "record_id": "HOURS-BR001-0",
  "record_table": "working_hours",
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "structured_record_and_manifest",
  "approval_basis": "source_manifest",
  "effective_from": "2026-12-08T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "dataset_snapshot_only",
  "last_verified_precision": "date",
  "last_verified_basis": "dataset_snapshot",
  "source_id": "CSV-WORKING_HOURS",
  "source": "structured_data/working_hours.csv",
  "source_sha256": "2b6a8d75a54dbce94e3efe487e3fea4eedc58e076f72fc4fcb6458c5c7fc43a1",
  "retrieval_route": "sql",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": false,
  "eligibility_reasons": [
    "structured_sql_record"
  ],
  "referenced_record_ids": [
    "HOURS-BR001-0"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "record_number": 1,
    "physical_line_end": 2,
    "display_char_start": 0,
    "display_char_end": 106,
    "raw_block_line_start": 1,
    "raw_block_line_end": 1
  }
}
```

## REC-SVC001

```json
{
  "document_id": "REC-SVC001",
  "version": 1,
  "chunk_id": "293c1cb7-3364-5ec2-b36c-6fb85a0d790d",
  "chunk_index": 0,
  "category": "service",
  "branch_id": null,
  "branch_scope": "unspecified",
  "record_id": "SVC001",
  "record_table": "services",
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "structured_record_and_manifest",
  "approval_basis": "source_manifest",
  "effective_from": "2026-12-08T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "dataset_snapshot_only",
  "last_verified_precision": "date",
  "last_verified_basis": "dataset_snapshot",
  "source_id": "CSV-SERVICES",
  "source": "structured_data/services.csv",
  "source_sha256": "23be2cfc6d914d6439ec5423659866dec77e689d3f6d99314d982bf47f78998b",
  "retrieval_route": "sql",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": false,
  "eligibility_reasons": [
    "structured_sql_record"
  ],
  "referenced_record_ids": [
    "SVC001"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "record_number": 1,
    "physical_line_end": 2,
    "display_char_start": 0,
    "display_char_end": 300,
    "raw_block_line_start": 1,
    "raw_block_line_end": 1
  }
}
```

## REC-PRI001

```json
{
  "document_id": "REC-PRI001",
  "version": 1,
  "chunk_id": "6400132e-06c6-5a63-bea4-a2a9a5170bfb",
  "chunk_index": 0,
  "category": "service",
  "branch_id": "BR001",
  "branch_scope": "declared",
  "record_id": "PRI001",
  "record_table": "service_prices",
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "structured_record_and_manifest",
  "approval_basis": "source_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "structured_record",
  "last_verified_precision": "date",
  "last_verified_basis": "dataset_snapshot",
  "source_id": "CSV-SERVICE_PRICES",
  "source": "structured_data/service_prices.csv",
  "source_sha256": "de42ef3bfd5d40bf06b863648dc41e22d59f7f0a9a86d8987e6c84be7c5aef67",
  "retrieval_route": "sql",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": false,
  "eligibility_reasons": [
    "structured_sql_record"
  ],
  "referenced_record_ids": [
    "PRI001"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "record_number": 1,
    "physical_line_end": 2,
    "display_char_start": 0,
    "display_char_end": 158,
    "raw_block_line_start": 1,
    "raw_block_line_end": 1
  }
}
```

## DOC-POL-001

```json
{
  "document_id": "DOC-POL-001",
  "version": 1,
  "chunk_id": "e1b13abe-3b0a-5968-baf9-4aa2c4a77b1f",
  "chunk_index": 0,
  "category": "policy",
  "branch_id": null,
  "branch_scope": "unspecified",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-POL-001",
  "source": "knowledge_base/policies/pol001.md",
  "source_sha256": "6f69ea7b7eebec997047cf4508b5cea9c5225fc4b25fd6a4223e3a344be3e096",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [],
  "requires_structured_lookup": false,
  "locator": {
    "line_start": 19,
    "line_end": 42,
    "display_char_start": 0,
    "display_char_end": 96,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 20,
    "source_line_end": 22
  }
}
```

## DOC-PROC-001

```json
{
  "document_id": "DOC-PROC-001",
  "version": 1,
  "chunk_id": "6a9092a0-aecc-5115-90a4-48802ecde4ec",
  "chunk_index": 0,
  "category": "procedure",
  "branch_id": null,
  "branch_scope": "unspecified",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-PROC-001",
  "source": "knowledge_base/procedures/proc001.md",
  "source_sha256": "5f3065bce0bee3bd27f298ec46308799d335305295045d06fcccd7a1003c4056",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [],
  "requires_structured_lookup": false,
  "locator": {
    "line_start": 22,
    "line_end": 44,
    "display_char_start": 0,
    "display_char_end": 114,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 23,
    "source_line_end": 25
  }
}
```

## DOC-BR001

```json
{
  "document_id": "DOC-BR001",
  "version": 1,
  "chunk_id": "a475b52a-1b51-50a3-86b5-7394336eeded",
  "chunk_index": 0,
  "category": "branch",
  "branch_id": "BR001",
  "branch_scope": "declared",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-BR001",
  "source": "knowledge_base/clinic_information/br001.md",
  "source_sha256": "468a3a8655a2357c5878952a34ead88d633a95b94851c4952d114a071b382fc5",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [
    "BR001",
    "HOURS-BR001-0",
    "HOURS-BR001-1",
    "HOURS-BR001-2",
    "HOURS-BR001-3",
    "HOURS-BR001-4",
    "HOURS-BR001-5",
    "HOURS-BR001-6"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "line_start": 29,
    "line_end": 64,
    "display_char_start": 0,
    "display_char_end": 107,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 30,
    "source_line_end": 32
  }
}
```

## DOC-SVC001

```json
{
  "document_id": "DOC-SVC001",
  "version": 1,
  "chunk_id": "5e6983bc-2d79-5de0-858e-73162603737d",
  "chunk_index": 0,
  "category": "service",
  "branch_id": null,
  "branch_scope": "unspecified",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-SVC001",
  "source": "knowledge_base/services/svc001.md",
  "source_sha256": "7192b4516074fc5db462c2e222f9f531e6b10a1d7f694ad5f4beb5b538c56d77",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [
    "PRI001",
    "PRI002",
    "SVC001"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "line_start": 41,
    "line_end": 65,
    "display_char_start": 0,
    "display_char_end": 110,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 42,
    "source_line_end": 44
  }
}
```

## REC-PRO001

```json
{
  "document_id": "REC-PRO001",
  "version": 1,
  "chunk_id": "afd7353b-9358-5173-845d-5e22edf7b8c7",
  "chunk_index": 0,
  "category": "promotion",
  "branch_id": "BR001",
  "branch_scope": "declared",
  "record_id": "PRO001",
  "record_table": "promotions",
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "structured_record_and_manifest",
  "approval_basis": "source_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": "2026-12-31T23:59:59.999999+07:00",
  "validity_basis": "structured_record",
  "last_verified_precision": "date",
  "last_verified_basis": "dataset_snapshot",
  "source_id": "CSV-PROMOTIONS",
  "source": "structured_data/promotions.csv",
  "source_sha256": "f42ab840d7f9729d5d124ed5e4de4c7ebb80ba38d03fe56714125e32bf953019",
  "retrieval_route": "sql",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": false,
  "eligibility_reasons": [
    "structured_sql_record"
  ],
  "referenced_record_ids": [
    "PRO001"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "record_number": 1,
    "physical_line_end": 2,
    "display_char_start": 0,
    "display_char_end": 298,
    "raw_block_line_start": 1,
    "raw_block_line_end": 1
  }
}
```

## DOC-PRO-001

```json
{
  "document_id": "DOC-PRO-001",
  "version": 1,
  "chunk_id": "9a0303f5-5db4-5f7b-9f1e-22b9b1ba3654",
  "chunk_index": 0,
  "category": "promotion",
  "branch_id": "BR001",
  "branch_scope": "declared",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": "2026-12-31T23:59:59.999999+07:00",
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-PRO-001",
  "source": "knowledge_base/promotions/pro001.md",
  "source_sha256": "7a6be7f9a363faca73770bfbe24b29a41c12c90438ecd52a6d8b5d47806b9165",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [
    "PRI001",
    "PRO001"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "line_start": 33,
    "line_end": 50,
    "display_char_start": 0,
    "display_char_end": 107,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 34,
    "source_line_end": 36
  }
}
```

## DOC-CLINIC

```json
{
  "document_id": "DOC-CLINIC",
  "version": 1,
  "chunk_id": "f8ebc38b-d482-5392-a190-fe03c18c9247",
  "chunk_index": 0,
  "category": "clinic",
  "branch_id": null,
  "branch_scope": "unspecified",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-CLINIC",
  "source": "knowledge_base/clinic_information/overview.md",
  "source_sha256": "0ece3d9a7773252ab000d8e530ec1578368c98338d5ddbbb35751529a8ad90ba",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [
    "BR001",
    "BR002",
    "BR003"
  ],
  "requires_structured_lookup": false,
  "locator": {
    "line_start": 26,
    "line_end": 45,
    "display_char_start": 0,
    "display_char_end": 117,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 27,
    "source_line_end": 29
  }
}
```

## DOC-FAQ-001

```json
{
  "document_id": "DOC-FAQ-001",
  "version": 1,
  "chunk_id": "9a86d691-f965-5140-a178-c6d043defada",
  "chunk_index": 0,
  "category": "faq",
  "branch_id": null,
  "branch_scope": "unspecified",
  "record_id": null,
  "record_table": null,
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "metadata_origin": "front_matter",
  "approval_basis": "document_metadata_and_manifest",
  "effective_from": "2026-12-01T00:00:00+07:00",
  "effective_to": null,
  "validity_basis": "document_metadata",
  "last_verified_precision": "date",
  "last_verified_basis": "document_metadata",
  "source_id": "DOC-FAQ-001",
  "source": "knowledge_base/faq/faq001.md",
  "source_sha256": "26ff2c43b2482b148dda11e52f09e779619b30b7f72a685abef4fb488825f333",
  "retrieval_route": "vector",
  "eligibility_as_of": "2026-12-08",
  "index_eligible": true,
  "eligibility_reasons": [],
  "referenced_record_ids": [
    "PRI001",
    "PRI002",
    "SVC001"
  ],
  "requires_structured_lookup": true,
  "locator": {
    "line_start": 22,
    "line_end": 37,
    "display_char_start": 0,
    "display_char_end": 148,
    "raw_block_line_start": 2,
    "raw_block_line_end": 4,
    "source_line_start": 23,
    "source_line_end": 25
  }
}
```

Kiểm tra schema offline theo SQLAlchemy và kiểu payload Qdrant; chưa kiểm tra DB thật. Các flag eligibility là theo ngày snapshot; bước retrieval cần đánh giá lại hiệu lực/status và dùng SQL cho thông tin có cấu trúc.
