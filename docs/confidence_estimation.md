# Confidence estimation and decisions

M4.1 combines available signals including evidence relevance, agreement/coverage and grounded claim checks. M4.2 applies hard gates and provisional 0.85 answer / 0.65 strategy-switch thresholds. Unknown, unavailable and not-applicable signals remain distinct from zero. A high score cannot override missing required facts, price mismatch, conflict, unsupported claims or stale corpus state.

These scores are heuristics, not calibrated probabilities or medical confidence. No validation-selected logistic calibration is installed. Persisted private assessments are not returned through customer polling.

M7.5 compares cosine, reranker, LLM self-evaluation and weighted methods on common canonical drafts. The latest curated run2 is incomplete: 52/300 canonical drafts, six labeled drafts and zero cases shared by all four methods. One-class or insufficient AUROC remains N/A. Different cohorts must not be compared as a fair ranking.

See `config/` policy files and [M4.1 setup](m4.1-setup.md), [M4.2 setup](m4.2-setup.md), [M7.5 run2 summary](../reports/confidence_experiments_m7.5/run2/summary.json). The M8 release does not change thresholds or model selection.
