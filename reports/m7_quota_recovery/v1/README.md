# M7 compact quota recovery

Execution checkpoint: **paused safely after three HTTP 503 failures on QA223 review; no active Gemini worker**. The `ready` value below describes the quota ledger after cooldown, not permission to restart this stopped provider incident. Read [the execution report](RUN_PROGRESS.md) and [checkpoint](execution_checkpoint.json) first.

Status: **ready**. New live calls are blocked until a current-Pacific-day usage confirmation is recorded. Daily budget is min(300 minus ledger charges, 500 minus confirmed usage minus subsequent ledger charges minus 100 reserve).

| Study | Registered | Attempted / available |
|---|---:|---|
| M7.4 | 60 QA × 5 architectures | 150 outputs attempted; 150 completed; 95 reviewed |
| M7.5 | 60 fixed-draft cases | 19 drafts; 15 labels |
| M7.6 | 40 dialogues × 2 arms | 1 live pairs; 40 controlled pairs |

Five HTTP requests per rolling 65 seconds, >=12 seconds spacing, conservative input-byte/token reservation <=100,000 per window. Model limit from user screenshots: 15 RPM / 250,000 TPM / 500 RPD, Free tier. The displayed 497/500 was a 28-day peak, not proof of current-day use.

Checkpoint response tapes are operation-specific, integrity checked and reused only to resume the same operation. Every dispatched/uncertain request is charged conservatively. Unknown dashboard usage, provider daily block, insufficient unit budget or concurrent worker means zero new calls. No automatic billing changes, key rotation or new projects.

Quota waits are excluded from the worker's active algorithm clock; replayed network duration is restored to preserve deadlines. Real HTTP timings, total wall time and quota waits are separate; this is not a real-time latency SLA or a direct latency comparison with legacy runs. Same-family judge bias and previously exposed synthetic test data remain limitations. Employee additional questions remain N/A until real observations.

Original M7.4 run3, M7.5 run2 and M7.6 run5 are immutable; this compact study does not complete their full 300/120-case protocols. No production KB writes, model/threshold promotion or customer output publication occurs.

See [protocol](protocol.json), [status](status.json), [instructions](../../../docs/m7-quota-recovery.md).
