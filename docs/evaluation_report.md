# Evaluation report — release snapshot 2026-12-13

All datasets are synthetic. Grouped splits, frozen protocols, actual denominators and failed/provider-limited cases must remain visible. This release does not rerun paid/quota-consuming experiments or promote a model based on test data.

| Milestone | Evidence | Conclusion and limit |
|---|---|---|
| M7.2 | QA 300, feedback 120, gaps 60, integration 20 specifications | Prepared evaluation material; integration specifications are not executed tests |
| M7.3 | BKAI vs BGE-M3; development/validation/test on common corpus | Both measured; BGE-M3 selected by validation within the experiment; configured runtime remains BKAI |
| M7.4 run3 | 345/1,500 attempts; 330 completed outputs; 15 errors; 43 reviewed outputs | Partial development results, provider-blocked; no final architecture winner |
| M7.5 run2 | 52/300 canonical drafts; six labeled; zero common cases across all four methods | Insufficient calibration/ranking evidence; AUROC N/A where one class or missing |
| M7.6 run5 | Controlled 120/120 pairs; live 0/120 | Deterministic workflow evidence only; no claim of Gemini quality improvement |

The machine-readable projection and exact metrics/denominators are in [measurement-analysis.json](../reports/deployment_m8/measurement-analysis.json) and the Admin Evaluation page. Original run reports remain the authority. Do not aggregate incomparable cohorts or turn missing measurements into zero quality.

## Latency and cost

Historical RAG summary includes p50/p95 per variant and split on completed outputs. Quota, warmup, retries and review overhead prevent treating it as a full production SLA. Native deployment smoke measures warm catalogue transport only. Production frontend assets are minified and hashed with immutable caching; index HTML remains revalidated.

M7.4 observed 1,463,349 input and 64,687 candidate tokens over 458 HTTP records with usage; another 36 records lack usage. Preflight, diagnostic and aborted traffic are excluded. This is an incomplete usage ledger, not a bill or cost per conversation. `scripts/analyze_release.py` accepts explicit verified per-million token prices; without rates it reports USD as N/A. Confirm model/tier/date and caching/thinking rules before interpreting an estimate.

Controlled prompt/schema/citation tests and transport authorization tests validate guards; they are not a measured live-model attack success rate. Broader adversarial/live-provider evaluation remains a separate experiment.
