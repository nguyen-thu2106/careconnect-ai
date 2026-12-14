# M8 release evidence — 2026-12-13, Asia/Saigon

Native local deployment and documentation/portfolio delivered. Docker tasks explicitly replaced by native Windows startup, separate app processes and a production static server. Public deployment is not claimed.

## Verification

| Artifact | Result and scope |
|---|---|
| `backend-tests.log` | Initial native discovery: 739 executions, 733 passed, six obsolete database-test failures. Preserved original log |
| `database-recheck.log` | All 11 database tests passed after isolating migration schema, using a deterministic engine and updating head/lease expectations |
| `unit-guarded.log` | Current discovery: 741 total, 440 executed and passed, 301 native cases intentionally skipped. External socket access blocked |
| `deployment-smoke.json` | 11 HTTP/proxy/auth/file-denial checks passed; 20 warm catalogue timing samples |
| `measurement-analysis.json` | Curated M7 metrics and incomplete historical token ledger; USD N/A without explicit verified rates |
| `secret-scan.json` | Git-visible working tree and reachable text history scan, no detected current API keys/common key patterns; binary/large blobs and unknown formats excluded |
| `portfolio/manifest.json` | Labeled synthetic admin tour, stored partial evaluation metrics; no Gemini calls |
| `../admin_dashboard_m7.7/browser.json` | 13 UI groups passed against production frontend; no browser exceptions |
| `customer-transport.json` | Seven customer transport groups passed after updating the old fixture to current message/handoff routes; no Gemini |

The first database suite assumed an old schema and mock-era automatic chat replies; it unintentionally invoked the configured engine. Updated tests never use a provider and migrate only a generated empty schema in `careconnect_test`. The guarded runner prevents future outbound network use. No application schema downgrade or corpus reseed was performed.

New adversarial contracts contain six query/source injection payloads plus three invalid tool/schema/citation payloads. Passing means request separation and output guards worked under controlled responses; it is not a live-model attack success rate.

The original customer transport harness still mocked the old `/chat` route and old handoff labels. It failed against the current UI; the fixture now mocks the actual conversation message/handoff APIs and passes. Its new report is stored here, leaving historical M6.1 evidence untouched. Employee transport's 11 groups also passed against the production server.

Build/lint passed. Node static-server test passed, including CSP, host/method checks, traversal/secret-file denial, hashed-asset caching and unauthorized proxy response. Start/stop/start cycle passed. Source seed plan showed zero changes to 337 documents and 1,014 vectors; no apply was run.

## Performance and cost limits

Catalogue p50/p95 in the smoke report measures local warm transport while other work may share CPU; it is not RAG latency or a before/after improvement. Current RAG runtime/policies/model selection were preserved. Frontend uses the production build and cache headers.

Historical M7.4 run3 token ledger: 1,463,349 prompt tokens, 64,687 candidate tokens; 458 HTTP records with usage and 36 without usage. Diagnostic/preflight/aborted traffic is excluded. This is not a complete bill or production cost-per-conversation. Rates can be supplied explicitly to `scripts/analyze_release.py` after verifying the exact model/tier/date and cache/thinking rules.

## Reproduce

```powershell
# Root; full native run requires local careconnect_test and Qdrant
& .\backend\.venv\Scripts\python.exe scripts/run_release_tests.py --native
# Units with native tests skipped
& .\backend\.venv\Scripts\python.exe scripts/run_release_tests.py
node --test scripts/test_frontend_server.cjs
& .\backend\.venv\Scripts\python.exe scripts/check_deployment.py
& .\backend\.venv\Scripts\python.exe scripts/check_release_secrets.py
```

Frontend build/lint and `node scripts/admin-dashboard-e2e.cjs` run from `frontend/`. To recreate portfolio video install Playwright's recorder with `npx playwright install ffmpeg`, then run `node scripts/portfolio-demo.cjs`; screenshots of native public pages use `capture-public-portfolio.cjs`.

Open the [setup guide](../../docs/deployment_guide.md), [checklist](../../docs/m8-checklist.md), [evaluation report](../../docs/evaluation_report.md) and [CV/interview material](../../docs/portfolio.md). Runtime: Python 3.12.10, Node 24.14.1; configured databases native loopback PostgreSQL 5433 and Qdrant 6333. No public host, second-machine install or backup-restore drill was validated. Admin role assignment remains an explicit operator action.
