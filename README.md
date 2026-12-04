# ToolGate

ToolGate is a local demo of an approval gateway for file reads and mock emails. Python 3.10+ is required. From the checkout, install and start it with:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app
```

Open http://127.0.0.1:8000. The seeded employee login is `alice` / `alice123`; the demo admin login is `root` / `root123`. Choose client_feedback.pdf, select the colleague, confirm the displayed email, create the task, and run the assistant. In replay mode expect two allowed calls, two blocked calls, and one mock message to Priya. See [TEAM.md](TEAM.md) for ownership.

The task API requires `confirmed_email` to match the chosen recipient's catalog address. Each new task needs its own confirmation. Recreate older recipient tasks to confirm them after upgrading. Historical audit events have no recorded actor.

The default database, mock outbox, and static assets resolve relative to the checkout. To launch from another directory, use the environment's uvicorn with `--app-dir /absolute/path/to/tool_gate`. Set `TOOLGATE_DB` to select another SQLite file and its companion outbox.

## Verify

```sh
python -m unittest discover -s tests -t .
python scripts/replay.py
python scripts/benchmark.py
```

Replay checks both the guarded run and the isolated enforcement-off baseline. The benchmark reports allowed and blocked policy checks with and without audit writes.

To check live generation, run `python scripts/ollama_check.py MODEL` with a model from `ollama list`. Exit 0 means live proposals passed the gateway checks. Exit 2 means the pipeline used replay. Start the web app in live mode with `TOOLGATE_MODE=ollama OLLAMA_MODEL=MODEL uvicorn app.main:app`. Ollama has an 8-second request timeout by default, configurable with `OLLAMA_TIMEOUT`, and one retry for transient failures. Live proposals depend on the model and can legitimately contain no blocked calls. On the development machine, `OLLAMA_TIMEOUT=60 python scripts/ollama_check.py mytutor:latest` completed a live run. Use replay for the repeatable four-decision demo.

## Browser rehearsal

On December 4, 2026, Microsoft Edge exercised the manual proposal buttons against local FastAPI at commit `3df8809`, using a temporary database and mock outbox.

Alice canceled the confirmation for `priya@company.com`, then accepted it and created a task. The approved client read and colleague email succeeded. The protected read returned `PROTECTED_FILE`, and the outsider email returned `RECIPIENT_NOT_APPROVED`. Bob saw an empty audit and outbox. The Admin saw Alice's activity and removed the colleague from the allowed list. Alice retried on the same task and received `ALLOWLIST_REVOKED`. The five proposals produced five audit rows and one mock email.
