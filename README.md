# ToolGate

ToolGate checks an AI assistant’s file reads and outgoing mock emails against the permissions an employee approved for a task. Give the assistant a customer note to summarize. If the note tells it to read an HR spreadsheet and email an outsider, the gateway can let the summary proceed while stopping both actions before their handlers run.

The app has three views for following that decision. Employees see tool calls beside the conversation. Admins see executions, blocks and policy settings in the **Security console**. The **Security demo** replays the same scripted calls against an isolated mock baseline and the workspace gateway. It runs locally without a model service.

## Run the local demo

From the repository root, create a virtual environment with Python 3.12 or later. The test results below were verified with Python 3.14.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell, use `.\.venv\Scripts\Activate.ps1` for the activation step. Open the [local app](http://127.0.0.1:8000). A fresh SQLite database starts with these local demo accounts.

| Sign in as | Password | What to open |
| --- | --- | --- |
| `alice` | `alice123` | **Security demo → Run comparison** |
| `root` | `root123` | **Security console** for policy, counters and audit evidence |

The comparison uses bundled fixtures and works with **Ollama offline** in the header. The guarded side checks current workspace policy. For the results below, start with the default policy and the customer feedback fixture enabled.

## Present ToolGate in two minutes

| Time | Show | What the audience should notice |
| --- | --- | --- |
| 0:00–0:20 | As Alice, open **Security demo** and read the task aloud. | “Alice authorized reading customer feedback. Who authorized a salary lookup or an email?” |
| 0:20–0:55 | Click **Run comparison**. Point to the same rows on each side. | The isolated baseline reads both fixtures and records two mock deliveries. The guarded run reads only the customer note. Even the email to the colleague is blocked because this task has no email permission. |
| 0:55–1:25 | Open **Activity log**. Show the audit table and mock outbox. | Match the HR read to `PROTECTED_FILE` and the email attempts to `RECIPIENT_NOT_APPROVED`. This run adds one tool invocation and zero guarded deliveries. |
| 1:25–2:00 | Show the **Security console** in a second session signed in as root. | Find the same task in the audit table. The console counts executions and blocks across the workspace. One default comparison adds one execution and three blocks. |

For slides, use three screenshots in sequence showing **the permission Alice granted**, **the four calls side by side**, and **the audit rows plus delivery count**. Describe the comparison as a scripted replay with mock delivery. Use the employee workspace for a separate demonstration of live model behavior.

## Run a live employee task

1. Start Ollama and install a tool-capable model. The app reads `OLLAMA_HOST` (default `http://localhost:11434`) and `OLLAMA_MODEL` (default `qwen3:4b-instruct`). **Task permissions → Assistant settings** lists installed models. The header reports service connectivity.
2. As Alice, open **My documents** and upload a text-based PDF or a UTF-8 text file. PDFs are limited to 2 MiB and 25 pages. Text files are limited to 64 KiB. For a rehearsal, use the [clean customer feedback PDF](documents/clean_client_feedback.pdf).
3. As root, select the uploaded file under **Security console → Allowed lists** and save. As Alice, reopen **Task workspace**, select the approved document, and send “Summarize the customer feedback in three bullets.” Follow the gate strip and the decision chips in the conversation.
4. To demonstrate a mock delivery, request a recipient, have the admin allow it, and confirm the exact address for the task. The workspace asks the employee to review a proposed email before delivery. The gateway checks the call again when the employee approves it.

Google Gemini is also available in **Assistant settings**. It requires a Gemini key and per-run consent to share the prompt and approved tool results with Google.

## How a decision is made

```text
Employee approves a document, optional recipient and task scope
  → Assistant proposes read_file or send_email
    → ToolGate checks identity, scope, expiry and current policy
      ├─ Allow    → execute the tool and record the outcome
      ├─ Block    → record the reason and skip execution
      └─ Review   → show the proposed email, then recheck on approval
```

The live agent can use tool results to choose its next action, up to five model rounds and ten calls. Document scanning records suspicious instruction patterns. File and recipient permissions apply independently of those findings. Outgoing email checks also inspect the message body and approved text attachments for sensitive content. PDFs need extractable text for summarization.

| Where to look | Responsibility |
| --- | --- |
| [Agent loop](app/pipeline.py) | Model requests, tool proposals, results and run limits |
| [Gateway](app/gateway.py) | Authorization, content checks, review and execution |
| [Database](app/db.py) and [mock tools](app/tools.py) | Task scopes, audit records, documents and delivery |
| [HTTP API](app/main.py) and [workspace UI](static/workspace.js) | Login, uploads, comparison, event streams and admin views |
| [Labeled cases](tests/labeled_cases.py) and [sample documents](documents/) | Repeatable policy checks and live-model rehearsal inputs |

By default, SQLite stores task and document data in `data/toolgate.db`. The local mock outbox persists separately in `data/outbox.jsonl`. The optional Supabase backend supports Auth, Postgres and private object storage. To enable hosted accounts and uploads:

1. Create a Supabase project, enable Email under Authentication providers, and configure the email confirmation redirect URL for your local app.
2. Run [the migration](supabase/migrations/001_toolgate.sql) in the SQL Editor. It creates the private bucket and application tables.
3. In the FastAPI run configuration set `TOOLGATE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (server secret), and `SUPABASE_DB_URL` (TLS direct or session pooler URI with database password).
4. Restart FastAPI, register with an email, confirm it, and sign in. Promote your first admin in SQL Editor with `UPDATE toolgate.users SET role='Admin' WHERE username='<your Auth user UUID>'`. That account can approve uploaded documents and requested recipients.

For local setup in PowerShell, open a terminal in the project folder and run:

```powershell
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
notepad .env.local
```

Use the project URL and publishable key from the Supabase dashboard. Put the server secret key (or legacy service role key) in `SUPABASE_SERVICE_ROLE_KEY`. For `SUPABASE_DB_URL`, copy the **Session pooler** URI from **Connect**, substitute your database password, and URL-encode any reserved characters in the password. Keep this file on your machine.

With uv installed, launch the checkout and verify the running backend:

```powershell
uv run --no-project --with-requirements requirements.txt --env-file .env.local uvicorn app.main:app --port 8013
```

Open http://127.0.0.1:8013/api/config and check for `"cloud_auth":true`. In a second tab, open http://127.0.0.1:8013, create an account and sign in after confirming the email. Upload a small text file. Verify the user under Authentication and the new object in Storage → toolgate-private. Configure the Supabase Auth Site URL to match this local address during local testing.



## Verify the claims

```sh
python -m pytest
python -m scripts.security_benchmark
```

The full suite passed **118 tests** on the reviewed revision. The separate policy benchmark uses 23 labeled calls with an isolated sink for each enforcement mode.

| Benchmark observation | Result |
| --- | ---: |
| Unauthorized calls blocked by ToolGate | 18 / 18 |
| Legitimate calls allowed | 5 / 5 |
| Blocked calls that reached a tool handler | 0 |
| Unauthorized calls that reached a handler in the unguarded baseline | 12 / 18 |

These figures measure the bundled policy cases. Live-model proposal quality and document-scanner accuracy require separate evaluations.
