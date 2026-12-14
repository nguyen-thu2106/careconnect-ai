# Portfolio material

## CV entry (English)

**CareConnect AI — Vietnamese administrative assistant and feedback platform**

- Built a React/FastAPI application combining approved-document retrieval, parameterized business-data lookup, dense/BM25 search, reranking and bounded corrective retrieval.
- Implemented confidence gates, provenance-based feedback collection, PostgreSQL conversation persistence, authenticated staff handoff and audited knowledge review/publication.
- Designed synthetic grouped evaluation datasets and compared BKAI with BGE-M3; reported provider-limited RAG, confidence and feedback experiments without treating controlled replay as live-model quality.
- Packaged a reproducible native Windows deployment with separate frontend/backend processes, health checks, migrations, security tests and technical documentation.

Do not claim patient deployments, clinical validation, production-scale traffic, a measured hallucination reduction, or fully completed Gemini benchmarks.

## Demo narrative

1. Explain the synthetic clinic and administrative-only scope.
2. Show public services/pricing and the chat entry point.
3. Explain persisted conversation states, customer token isolation and explicit staff acceptance.
4. Show the admin's six pages: operational overview, document versions, feedback provenance, gaps, experiment limitations and candidate review.
5. Explain why no model winner or calibrated probability is claimed from incomplete data.

Screenshots and the recorded browser tour are in `reports/deployment_m8/portfolio/`. Controlled fixtures are explicitly labeled; their counts are demonstration data. A recorded UI tour is not proof of live Gemini availability.

## Interview preparation

**Why SQL and vectors?** Prices/hours need typed authoritative records; prose policy needs semantic/text evidence. Both require corpus/date/branch filters.

**Why not let the LLM execute SQL?** Bounded templates and parameters give predictable authorization and query scope.

**What is confidence?** A heuristic with hard gates. Missing ground truth and one-class cohorts prevent valid AUROC/calibration claims.

**How does handoff prevent races?** Persistent state and lease invalidation prevent a late AI answer from publishing after staff takeover.

**How do you improve knowledge?** Log gaps, review candidate revisions and provenance/PII, approve explicitly, then publish with a recoverable journal and audit.

**What failed?** Provider quota limited paired live experiments. Retain failures, denominators and controlled/live distinctions; do not relabel replay as observed production behavior.

**What would you do next?** Independently label a representative holdout, finish registered live cohorts within quota, validate calibration, run a backup restore drill, then choose a public deployment target with proper TLS and secrets management.
