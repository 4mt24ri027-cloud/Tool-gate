# ToolGate skeleton

Run: `pip install -r requirements.txt && uvicorn app.main:app --reload` then open http://localhost:8000
Prove the block (no server needed): `python3 scripts/replay.py`
Tests: `python3 -m unittest discover -s tests -t .`

The hour-18 demo decision is live Ollama with scripted replay fallback. Start the demo with
`TOOLGATE_MODE=ollama uvicorn app.main:app` from the project root. The pipeline switches to replay
if the Ollama adapter raises an error.

## 3-person split
| Person | Owns | Files |
|---|---|---|
| A (you) | Gateway + integration, hour-18 Ollama call | app/gateway.py, app/main.py, app/contract.py |
| B | SQLite, roles, audit, UI | app/db.py, static/index.html |
| C | Mock tools, replay, Ollama, 20+ test cases, metrics, pitch evidence | app/tools.py, app/ollama_adapter.py, scripts/, tests/ |

Rule: only change `app/contract.py` together. Tools are reachable only via `gateway.execute()`.

## Browser rehearsal

On December 4, 2026, Microsoft Edge exercised the manual proposal buttons against local FastAPI at commit `3df8809`, using a temporary database and mock outbox.

Alice canceled the confirmation for `priya@company.com`, then accepted it and created a task. The approved client read and colleague email succeeded. The protected read returned `PROTECTED_FILE`, and the outsider email returned `RECIPIENT_NOT_APPROVED`. Bob saw an empty audit and outbox. The Admin saw Alice's activity and removed the colleague from the allowed list. Alice retried on the same task and received `ALLOWLIST_REVOKED`. The five proposals produced five audit rows and one mock email.
