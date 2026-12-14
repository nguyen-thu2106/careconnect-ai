# M2.1.08 — Bàn giao Update & Re-indexing

M2.1 Knowledge Ingestion đã hoàn tất cả 8 bước. Ứng dụng giữ 337 logical documents, 1.114 chunks, 1.014 ready vector và 100 records hiện hành. Không sửa datasets gốc hoặc nối chat với Gemini/RAG trong bước này.

## Áp dụng thực tế

```json
{
  "stage": "M2.1.08",
  "status": "passed",
  "result": {
    "status": "passed",
    "mode": "no_changes",
    "summary": {
      "added_documents": [],
      "updated_documents": [],
      "removed_documents": [],
      "unchanged_documents": 337,
      "new_vectors": 0,
      "retired_vectors": 0,
      "unchanged_vectors": 1014,
      "active_vectors": 1014,
      "withdrawn_records": 0,
      "changed_records": 0,
      "suppressed_reference_chunks": 0
    },
    "sql_changes": 0,
    "qdrant_upserts": 0,
    "qdrant_deletes": 0
  },
  "verification": {
    "status": "passed",
    "active_documents": 337,
    "active_chunks": 1114,
    "active_vectors": 1014,
    "active_structured_records": 100,
    "withdrawn_records": 0,
    "unfinished_runs": 0
  },
  "schema_revision": "0002_m218",
  "target_job_id": "db0d8398d9c4ced79d6e4dff3344b7d419f2504e80a5192fc162abbee91bce7c",
  "corpus_embedding_calls": 0
}
```

Lần chạy lại cũng no_changes, 0 upsert/delete vector và 0 thay đổi rows corpus. Migration/registry là phần riêng: head 0002_m218 có 25 bảng, bootstrap 1 corpus state; không cần update journal do không có thay đổi nội dung.

## Kiểm thử

36 kiểm thử liên quan đạt: 10 lifecycle native cases, 15 chunking tests, 11 PostgreSQL regression/migration tests. Các ca lifecycle chạy trên schema/collection UUID riêng; fixture text mới encode bằng BKAI thật.

- test_add_update_remove_history_and_repeat
- test_expiry_retires_points_and_dependent_references
- test_failure_before_commit_restores_old_and_resumes
- test_failure_after_commit_resumes_cleanup_without_duplicates
- test_foreign_point_and_manual_sql_edits_are_not_overwritten
- test_plan_only_noop_and_active_record_registry
- test_csv_withdrawal_retains_history_but_excludes_active_registry
- test_manual_sql_edit_is_not_overwritten
- test_changed_existing_document_without_version_bump_is_rejected
- test_untracked_chunk_under_owned_document_is_not_modified

## Quy tắc sử dụng

Tăng version khi sửa nội dung/metadata; chuẩn bị full snapshot và artifact embedding mới. Lệnh update_knowledge mặc định lập plan, --apply mới publish. Dữ liệu không đổi giữ nguyên point; lỗi trước/sau commit được resume từ journal.

Nguồn bị rút được archive khỏi corpus/index nhưng lịch sử SQL vẫn giữ. Bản ghi CSV đã rút phải bị loại bằng active_record_filter khi truy vấn SQL. Không hard-delete business/document/chunk rows, không dọn point ngoài ownership.

Tiếp theo: lên kế hoạch M2.2 Baseline RAG Engine để người dùng duyệt trước.
