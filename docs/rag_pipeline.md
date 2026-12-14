# RAG pipeline

```mermaid
flowchart TD
  Q[Customer query and bounded history] --> U[Query understanding: intent, entities, subquestions]
  U --> Guard{Clarify, out of scope, or human request?}
  Guard -->|Direct routing| Direct[Ask clarification or create handoff request]
  Guard -->|Retrieve| Sources[Parameterized SQL + dense + BM25]
  Sources --> Filters[Active corpus, approval, validity, branch filters]
  Filters --> Rank[Evidence aggregation and reranking]
  Rank --> Coverage[Coverage and conflict assessment]
  Coverage -->|Bounded correction| Sources
  Coverage --> Draft[Gemini structured draft with source IDs]
  Draft --> Ground[Validate citations, facts and confidence components]
  Ground --> Decision{Decision gates and provisional thresholds}
  Decision --> Answer[Publish supported answer]
  Decision --> Escalate[Clarify or request staff]
  Answer --> Persist[Atomic messages, diagnostics and state commit]
  Escalate --> Persist
```

The configured engine is `feedback_decision_v1`, which routes QA into the adaptive RAG chain. Business-specific price/hours retrieval uses parameterized SQL templates, not model-generated executable SQL. Provider output uses schemas, citation validation and bounded context. Untrusted source/customer text is separated from system instructions.

Corrective retrieval shares a finite budget and validates missing evidence before generation. A provider failure does not become a knowledge gap automatically. If corpus identity changes during generation, the stale answer cannot be committed. Idempotency keys and expiring leases prevent duplicate messages/replies.

Latency controls already present: bounded retrieval rounds/context, finite provider timeouts, bounded reranking, embedding reuse, early direct routes and same-ID retry recovery. M8 optimizes frontend delivery with a production build and immutable hashed-asset caching. No claim of an improved RAG p95 is made without a paired before/after experiment. [Confidence](confidence_estimation.md), [evaluation](evaluation_report.md).
