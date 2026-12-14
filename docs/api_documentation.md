# API documentation

The generated [OpenAPI snapshot](api_openapi.json) documents 43 paths, input schemas and responses. With the backend running, open http://127.0.0.1:8000/docs. Snapshot generated from `app.admin.application:app` for this release.

| Area | Base path | Identity |
|---|---|---|
| Public service catalogue | `/api/v1/public/catalog` | None |
| Customer conversations/messages/handoff | `/api/v1/conversations` | Conversation bearer for protected resources |
| Employee login/me/logout/inbox/actions | `/api/v1/employees` | HttpOnly employee cookie; CSRF on writes |
| Knowledge workflow | `/api/v1/knowledge` | Staff/admin cookie; mutation-specific authorization |
| Admin dashboard | `/api/v1/admin` | Current active admin cookie; read-only endpoints |
| Liveness/readiness | `/health`, `/health/ready` | None on loopback |

Consult OpenAPI for exact route shapes rather than constructing customer tokens or guessing internal payloads. Login requires `X-Requested-With: CareConnect`. Staff mutations send the session's `X-CSRF-Token`. Customer bearer plus an employee cookie retains customer privileges on conversation routes; admin routes reject bearer ambiguity.

Responses use a structured `detail` with code/message for operational failures. Handle 401 by clearing private UI, 403 by checking authorization, 409 by refreshing state/revision, 422 by fixing input, 429 by respecting provider/login limits, and 503 by distinguishing unavailable dependencies from missing knowledge. API responses are `no-store`.

`POST /api/v1/integrations/gemini/check` consumes Gemini quota. Deployment smoke does not call it. Health metadata is not proof of successful generation. Lists are paginated; admin `limit` is 1–50. No arbitrary filesystem or experiment execution endpoint is exposed by the admin API.
