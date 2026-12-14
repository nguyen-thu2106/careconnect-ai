# System architecture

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

Customer bearer tokens and employee HttpOnly cookies are distinct identities. Employee writes require CSRF. Admin roles are rechecked from the DB. Native tooling is restricted to the local operator. [Database design](database_design.md), [deployment guide](deployment_guide.md), [API reference](api_documentation.md).
