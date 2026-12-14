# Database Design — M1.2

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

## ERD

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

## Data dictionary

JSON/UUID/date được dùng đúng kiểu PostgreSQL; thời gian sự kiện là TIMESTAMPTZ. Các cột null được đánh dấu.

### branches

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| branch_id | VARCHAR(32) | Không | PK |
| name | VARCHAR(200) | Không |  |
| address | TEXT | Không |  |
| phone | VARCHAR(40) | Có |  |

### employees

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| employee_id | UUID | Không | PK |
| full_name | VARCHAR(160) | Không |  |
| email | VARCHAR(254) | Không |  |
| password_hash | TEXT | Không |  |
| active | BOOLEAN | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

### evaluation_runs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| evaluation_id | UUID | Không | PK |
| configuration | JSONB | Không |  |
| metrics | JSONB | Không |  |
| status | VARCHAR(20) | Không |  |
| completed_at | TIMESTAMPTZ | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

### services

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| service_id | VARCHAR(32) | Không | PK |
| name | VARCHAR(200) | Không |  |
| description | TEXT | Không |  |
| category | VARCHAR(80) | Không |  |
| active | BOOLEAN | Không |  |

### conversations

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

### documents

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

### promotions

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| promotion_id | VARCHAR(40) | Không | PK |
| title | VARCHAR(200) | Không |  |
| conditions | TEXT | Không |  |
| branch_id | VARCHAR(32) | Có | FK → branches.branch_id |
| start_date | DATE | Không |  |
| end_date | DATE | Không |  |

### service_prices

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| price_id | VARCHAR(40) | Không | PK |
| service_id | VARCHAR(32) | Không | FK → services.service_id |
| branch_id | VARCHAR(32) | Không | FK → branches.branch_id |
| price | NUMERIC(12, 0) | Không |  |
| currency | VARCHAR(3) | Không |  |
| effective_from | DATE | Không |  |
| effective_to | DATE | Có |  |

### working_hours

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| branch_id | VARCHAR(32) | Không | PK; FK → branches.branch_id |
| day_of_week | INTEGER | Không | PK |
| closed | BOOLEAN | Không |  |
| open_time | TIME | Có |  |
| close_time | TIME | Có |  |

### conversation_states

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| conversation_id | UUID | Không | PK; FK → conversations.conversation_id |
| mode | VARCHAR(40) | Không |  |
| state | JSONB | Không |  |
| updated_at | TIMESTAMPTZ | Không |  |

### customer_ratings

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| rating_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| score | INTEGER | Không |  |
| comment | TEXT | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

### document_chunks

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| chunk_id | VARCHAR(100) | Không | PK |
| document_id | VARCHAR(64) | Không | FK → documents.document_id |
| document_version | INTEGER | Không | FK → documents.version |
| vector_id | UUID | Có |  |
| chunk_index | INTEGER | Không |  |
| content | TEXT | Không |  |
| embedding_model_version | VARCHAR(160) | Có |  |

### feedback_cases

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| feedback_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| category | VARCHAR(80) | Không |  |
| summary | TEXT | Có |  |
| status | VARCHAR(20) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

### handoff_requests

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

### messages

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

### rag_runs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| run_id | UUID | Không | PK |
| conversation_id | UUID | Có | FK → conversations.conversation_id |
| query | TEXT | Không |  |
| answer | TEXT | Có |  |
| latency_ms | INTEGER | Có |  |
| created_at | TIMESTAMPTZ | Không |  |

### confidence_scores

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| run_id | UUID | Không | PK; FK → rag_runs.run_id |
| relevance | FLOAT | Không |  |
| coverage | FLOAT | Không |  |
| grounding | FLOAT | Không |  |
| reliability | FLOAT | Không |  |
| freshness | FLOAT | Không |  |
| overall | FLOAT | Không |  |

### feedback_slots

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| slot_id | UUID | Không | PK |
| feedback_id | UUID | Không | FK → feedback_cases.feedback_id |
| slot_name | VARCHAR(80) | Không |  |
| slot_value | JSONB | Không |  |
| source_message_id | BIGINT | Có | FK → messages.message_id |

### handoff_logs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| handoff_id | UUID | Không | PK |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| request_id | UUID | Có | FK → handoff_requests.handoff_id |
| reason | TEXT | Không |  |
| status | VARCHAR(30) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

### knowledge_gaps

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| gap_id | UUID | Không | PK |
| run_id | UUID | Có | FK → rag_runs.run_id |
| conversation_id | UUID | Có | FK → conversations.conversation_id |
| question | TEXT | Không |  |
| gap_type | VARCHAR(40) | Không |  |
| status | VARCHAR(20) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

### processed_messages

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| message_id | BIGINT | Không | PK; FK → messages.message_id |
| conversation_id | UUID | Không | FK → conversations.conversation_id |
| client_message_id | UUID | Không |  |
| processing_status | VARCHAR(20) | Không |  |
| content_hash | VARCHAR(64) | Không |  |
| response | JSONB | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

### retrieval_logs

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| retrieval_id | UUID | Không | PK |
| run_id | UUID | Không | FK → rag_runs.run_id |
| source | VARCHAR(80) | Không |  |
| document_id | VARCHAR(64) | Có | FK → documents.document_id |
| document_version | INTEGER | Có | FK → documents.version |
| rank | INTEGER | Không |  |
| score | FLOAT | Không |  |

### knowledge_candidates

| Cột | Kiểu | Null | Ghi chú |
| --- | --- | --- | --- |
| candidate_id | UUID | Không | PK |
| gap_id | UUID | Không | FK → knowledge_gaps.gap_id |
| proposed_content | TEXT | Không |  |
| approval_status | VARCHAR(20) | Không |  |
| created_at | TIMESTAMPTZ | Không |  |

## Quyết định thiết kế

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

## Release M8 — schema hiện hành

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
