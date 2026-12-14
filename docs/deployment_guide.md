# Native Windows deployment

This replaces roadmap M8.2.01–03 Docker requirements following the user's explicit instruction. Frontend, backend, PostgreSQL and Qdrant run as separate native processes. Loopback deployment is supported and tested; public hosting/TLS/domain configuration has not been performed.

## Requirements and configuration

- Windows, PowerShell, Python 3.12 and Node/npm compatible with the lockfile (tested local versions are recorded in the release report).
- PostgreSQL 17 binaries and Qdrant as described in [database-setup.md](database-setup.md).
- Copy `.env.example` to `.env` only when missing. Never overwrite an existing environment file. Set DB URLs, Qdrant key and `GEMINI_API_KEY` privately. No `VITE_*` secret variables.
- Create `backend/.venv`, install `backend/requirements.txt`, `requirements-ingestion.txt`, `requirements-embedding.txt`; evaluation plotting dependencies are optional. Run `npm.cmd ci` in frontend. Model download/setup is separate: [embedding-setup.md](embedding-setup.md).
- `SCM_STORAGE=postgres`, configured pinned BKAI space, `RAG_ENGINE=feedback_decision_v1`. Keep `KNOWLEDGE_WORKER_ENABLED=true` for publication; use a process-only false override during tests. `EMPLOYEE_COOKIE_SECURE=false` is for loopback HTTP only.

## Start independently or together

From project root on a configured machine:

```powershell
& .\scripts\start-databases.ps1
& .\scripts\start-native.ps1 -Build -Migrate
& .\backend\.venv\Scripts\python.exe .\scripts\check_deployment.py
```

The start script refuses an occupied frontend port. `stop-native.ps1` stops only recognized project app processes and retains databases. Never kill unknown listeners to free ports. Existing services can instead be started in separate terminals:

```powershell
# Backend terminal, cwd backend
& .\.venv\Scripts\python.exe -m uvicorn app.admin.application:app --host 127.0.0.1 --port 8000
# Frontend terminal, cwd project root; build first
node scripts/serve-frontend.cjs
```

For frontend development use `npm.cmd run dev` in frontend instead of the production static server. Both use port 5173, so stop one before starting the other. Backend is 8000, PostgreSQL 5433, Qdrant 6333. The API is proxied through 5173; no CORS wildcard is needed.

## Migration and seed

`alembic upgrade head` runs only forward migrations. Never downgrade the application DB as a recovery shortcut. Full upgrade/downgrade tests use `careconnect_test` only. Migration alone does not seed the corpus. Follow [knowledge_base.md](knowledge_base.md) to generate a verified artifact, index an empty deployment, and adopt/update its snapshot. `seed-knowledge.ps1` defaults to planning; `-Apply` is explicit. Existing corpus was only checked/planned in M8, not reseeded.

Create staff with `scripts/create_employee.py` (interactive private password prompt). Grant admin explicitly with `scripts/set_employee_role.py --email EMAIL --role admin`; role changes are audited. No demo password or admin elevation is bundled.

## Verification, operation and recovery

Open `/`, `#/employee`, `#/knowledge`, `#/admin`. `/health` proves process liveness; `/health/ready` checks DB schema and Qdrant without a Gemini call. The deployment check verifies proxy, no-store auth failures, secret-file denial and warm catalogue timings. Gemini quota still determines whether live generation succeeds.

App logs live under ignored `.run/`; database/index/model files under ignored `.local/`. Keep backups of PostgreSQL, Qdrant storage/snapshots, artifacts referenced by corpus journals and private configuration. For consistent backups pause the publisher and application writes before coordinated DB/index snapshots. Restore matching corpus versions; do not pair arbitrary SQL/index snapshots. Backup/restore instructions have not been validated as a disaster-recovery drill in this release.

Rollback app code/build to a known compatible revision after stopping app processes; retain DB and model files. A schema rollback requires a separately reviewed data migration. If publication is interrupted, resume the same verified artifact and journal; don't discard the journal or overwrite corpus state manually.

This local server does not implement public TLS, external identity management, background service installation or HA. Choose a target and configure a proper ingress, restricted origins, secure cookies and managed secrets before exposing real data publicly.
