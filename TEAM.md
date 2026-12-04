# ToolGate - 5-person split (30 / 30 / 13 / 13 / 13 + 1 rounding)

| % | Person | Part | Files they own | Extras they must add |
|---|---|---|---|---|
| 30 | Prajnesh (lead) | Gateway + integration + hour-18 Ollama decision | app/gateway.py, app/main.py, app/contract.py | reject unexpected/extra args; per-call timing hook (feeds p95); `enforce` toggle for test harness; wire all endpoints; final integration |
| 30 | Anish R | SQLite, roles, audit | app/db.py (+ login/token in main.py auth part) | simple login/token per user; revoke approval; audit filter + CSV export; indexes; Admin-only list edit with tests; "new recipient needs new confirmation" |
| 13 | Mohammed Aayan | UI | static/index.html | exact-email confirm dialog; red block alert (tool, target, reason); audit table; Admin panel to edit lists; hide admin controls for Employee |
| 13 | Praneeth G Shetty | Mock tools, replay, Ollama | app/tools.py, app/ollama_adapter.py, scripts/replay.py | outbox viewer data; Ollama timeout/retry + JSON repair; injected-document sample for demo; automatic fallback to scripted replay |
| 14 | Rakshan R Adapa | Tests, metrics, pitch | tests/, scripts/benchmark.py, tests/labeled_cases.py | 20+ labeled calls; enforcement-off comparison; p95 overhead vs 50 ms target; slide 6 numbers; backup demo recording; rehearsal |

Rule: only change app/contract.py together. Tools are reachable only through gateway.execute().

## Changes applied from design review
1. Server-side sessions: POST /api/login -> Bearer token; user never taken from client. Employees see only their own audit/outbox rows. (db.py, main.py)
2. Gateway needs BOTH task approval AND current Admin allowlist (ALLOWLIST_REVOKED). Protected files always blocked. (gateway.py)
3. Enforcement-off baseline runs in its own tools.Sink(), skips audit; one execution path = gateway.execute(). (tools.py, replay.py)
4. app/pipeline.py: approved read -> text -> model/replay proposals -> gateway. Text comes from fixtures/*.txt (paired text fixture, no PDF dependency). UI shows REPLAY MODE / LIVE MODEL.
5. tests/labeled_runner.py: 23 labeled calls + counts; benchmark reports policy-check p95 AND check+audit-write p95.
Deck wording: say "catalog-ID matching" (not path/email normalization) on slide 4.
Claim for the demo: ToolGate blocked the protected-file read and the unapproved recipient; tool counters are the evidence.
