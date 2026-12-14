# Conversation management and human handoff

The supported state machine is `AI_HANDLING → WAITING_FOR_AGENT → HUMAN_HANDLING → RESOLVED`. Requests, staff acceptance and resolution are separate actions with server-side guards. Customer bearer credentials authorize only their conversation; staff authenticate with server sessions. Assigned-case access rules apply even if a user guesses another UUID.

Messages persist in PostgreSQL. Idempotency keys distinguish customer/employee senders, return completed receipts and reject incompatible replay. An expiring AI lease reserves a turn without keeping a DB connection open during provider work. A manual handoff invalidates an in-flight AI publication; a stale reply cannot overwrite staff handling.

Customer polling contains public conversation messages and safe citations, excluding internal case assessments and diagnostic payloads. Employee writes require CSRF, current active session and assignment checks. Login is rate limited and passwords use salted PBKDF2. Logout revokes the server session. Admin data routes require the current DB role on every request.

UI: `#/home` for customers, `#/employee` for staff, `#/knowledge/{gap_id}` for knowledge work, `#/admin` for administration. Staff and admin credentials are not the same as customer session tokens. No account is elevated automatically during deployment.

Native release uses loopback HTTP with `EMPLOYEE_COOKIE_SECURE=false`; a future HTTPS deployment must set it true and correctly restrict origin/proxy configuration. The included server is a local portfolio deployment, not an internet ingress or a multi-tenant SaaS authentication solution.
