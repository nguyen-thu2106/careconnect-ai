# Knowledge base

Sources under `datasets/` are synthetic, manifest-governed documents and structured records. The pipeline validates file hashes/metadata, cleans text, chunks and normalizes it, creates pinned BKAI embeddings, then verifies SQL and Qdrant. Approval status, inclusive effective dates, branch scope and the active corpus constrain retrieval. A null branch does not automatically mean system-wide applicability.

Store raw/cleaned source provenance, chunk identifiers and document versions. SQL prices/hours take precedence for those factual fields. Refuse answers when canonical metadata diverges from the verified snapshot. Never ingest evaluation fixtures as operational knowledge.

The current runtime uses `bkai-foundation-models/vietnamese-bi-encoder`, pinned revision, pyvi segmentation, 768 dimensions. BGE-M3 belongs to the isolated comparison, not an automatic runtime migration. Do not combine vectors from different embedding spaces.

## Rebuild or update

1. Configure the pinned local model following [embedding-setup.md](embedding-setup.md).
2. Validate source data with `python -m app.check_ingestion --report ../.run/deployment/source-check.json` from `backend/`.
3. Build a verified artifact with `python -m app.embed_documents --report ../.run/deployment/embedding-report.json`; read its `artifact_dir`.
4. For an existing initialized corpus, run `scripts/seed-knowledge.ps1 -ArtifactDirectory PATH` to plan; add `-Apply` only for the intended target.
5. For a genuinely empty database/index, bootstrap via `app.index_knowledge --artifact-dir PATH --report ../.run/deployment/index-report.json --checkpoint ../.run/deployment/index-checkpoint.json`, then adopt through the update workflow. Keep model/dataset/artifact paths available for recovery.

The seed wrapper does not modify sources, fabricate checksums, or rerun embedding. Fresh import requires the indexing bootstrap above; a verified artifact alone is not an initialized corpus. See [ingestion-setup.md](ingestion-setup.md) for journal recovery.

M7.1 supports gaps, candidate revisions, admin review, explicit publication and audit. The dashboard links into this workflow. Uploaded/unverified content is not automatically trusted.
