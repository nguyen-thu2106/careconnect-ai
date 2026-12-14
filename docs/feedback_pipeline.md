# Feedback pipeline

```mermaid
flowchart TD
  Message[Customer message] --> Classify[Multi-label feedback classification]
  Classify --> QA[Administrative QA route when appropriate]
  Classify --> Extract[Extract quoted slot values with provenance]
  Extract --> Merge[Validate and merge current draft; corrections preserved]
  Merge --> Complete[Information Completeness Score and hard required slots]
  Complete -->|Missing and budget remains| Ask[Ask one relevant follow-up]
  Ask --> Message
  Complete --> Decide[Feedback decision, stop/human/limit handling]
  Decide --> Policy[Verified general policy retrieval when allowed]
  Policy --> Summary[Grounded extractive summary with slot references]
  Summary --> Case[Atomic case, slots, messages and state]
  Case --> Staff[Explicit staff request and inbox]
```

M5.1 classifies ten feedback types and supports multiple labels. M5.2 collects bounded information with quote/source offsets and allows corrections, refusal, stopping and explicit human requests. It does not silently fill missing facts. M5.3 computes ICS over applicable required slots and produces a summary from validated values.

ICS measures information coverage, not truth, diagnosis or issue resolution. Case content is customer-reported and unverified. General policy support does not prove a specific incident or refund eligibility. A request for handoff is not proof that a staff member accepted the conversation.

M7.6 run5 includes 120 controlled pairs and no completed live Gemini pairs. Oracle/template replay measures deterministic workflow behavior; it does not establish provider quality. Agent additional questions are unobserved and remain N/A. Handoff means require matching denominators and cohorts.

See [conversation management](conversation_management.md), [evaluation](evaluation_report.md), [M5.3 setup](m5.3-setup.md).
