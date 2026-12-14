# CareConnect AI — project scope

CareConnect AI is a Vietnamese administrative assistant for a synthetic clinic. It answers questions from approved documents and structured service/price/branch records, collects feedback, and transfers conversations to staff. It does not diagnose, prescribe, confirm bookings, execute refunds, or establish real clinical facts.

The implementation follows M1–M8 in the supplied project proposal and development roadmap. Native Windows processes replace the Docker deliverables in M8.2.01–03 at the user's explicit request. Frontend and backend remain independently runnable. No Chatwoot account or integration is required.

The core research questions concern multi-source retrieval, corrective retrieval, confidence gates, and information collection. Experiments use synthetic grouped datasets. BKAI remains the configured embedding runtime; M7.3 compared BKAI and BGE-M3 only. A validation preference in an experiment does not change production configuration.

Delivered surfaces: customer website/chat, employee inbox, M7.1 knowledge workflow, M7.7 admin workspace. Staff verify incident details before taking action; admin publication requires revision checks, provenance/PII review and audit.

Provider quota limited RAG, confidence and feedback experiments. These limitations are retained in [evaluation_report.md](evaluation_report.md). This is a portfolio/development system on loopback; public hosting, domain/TLS and independent live validation remain separate operational work.
