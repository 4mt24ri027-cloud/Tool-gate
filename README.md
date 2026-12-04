# ToolGate V2

ToolGate authorizes assistant tool proposals before opening documents or writing to its mock email outbox. Run from the repository root with Python 3.12 or later. The local backend uses SQLite. Install Ollama and pull a tool-capable Qwen model for local inference. On Linux, ToolGate uses Poppler with prlimit when available. Windows uses pypdf.

```sh
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1
```

Open http://localhost:8000 and choose **Create account**. From **My documents**, upload your own PDF or text file. A workspace Admin enables the upload under **Admin policies**. Return to the workspace, enter a prompt, select your document, and approve the task. Email is optional. Request a recipient using their actual address, have the Admin enable it, then select and confirm it on the task. The separate **Security demo** loads example resources on demand.

Choose **Local Ollama** to use an installed model. Configure inference with `OLLAMA_MODEL`, `OLLAMA_HOST` and `OLLAMA_TIMEOUT`. For Google Gemini, paste a key in the masked field or set `GEMINI_API_KEY` on the server. Confirm sharing the prompt and approved tool results for each run. The browser holds the pasted key in memory and sends it only with that run. Set `GEMINI_MODEL` to override the server default. Deploy behind HTTPS when accessing the app beyond localhost.

## Optional Supabase backend

Run [the migration](supabase/migrations/001_toolgate.sql) in a fresh Supabase project's SQL editor. Enable email/password sign-in in Supabase Auth. Set these variables in the FastAPI server environment or PyCharm run configuration, then restart the app with one worker.

| Variable | Value |
| --- | --- |
| `TOOLGATE_BACKEND` | `supabase` |
| `SUPABASE_URL` | Your HTTPS project URL |
| `SUPABASE_PUBLISHABLE_KEY` | Project publishable key |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only secret or service role key for private Storage |
| `SUPABASE_DB_URL` | TLS Postgres direct or session-pooler connection string |

Sign up with an email, confirm it if prompted, and sign in once. To bootstrap an Admin, run `UPDATE toolgate.users SET role='Admin' WHERE username='<Supabase Auth user UUID>'` in the SQL editor. Documents go into the private `toolgate-private` bucket. Task scope, sessions, pending approvals, audit events and mock deliveries live in Postgres. Local accounts and documents remain in SQLite when switching backends.

## Enforcement

- The native agent passes server-bound proposals to gateway.execute and returns bounded tool results to Ollama. Five rounds, ten calls, duplicate detection, argument bounds and response size limits bound each run.
- Raw PDF upload checks size, filename and page count before storing bytes in SQLite. Text extraction runs after gateway authorization in a temporary directory with CPU, address-space, file-size and time limits. Limits are 2 MiB, 25 pages and 4,000 characters returned to a model. Image-only documents require OCR outside this MVP. The protected demo PDF fingerprint is refused on upload.
- Task creation binds approved resources and operations to the authenticated owner for one hour by default. The API accepts narrower operations and a TTL up to one day. Migrated tasks receive a one-hour window on first migration. Revocation, expiration, tool availability and current allowlists are checked for each call.
- Outgoing email is scanned for labeled credentials, common key formats, employee identifiers and confidential markers. Findings contain fixed masked evidence. Reading an uploaded document whose extracted text matches a rule also blocks subsequent email in that task. Ordinary password-reset instructions are allowed. A benign discussion containing the word “confidential” can be blocked. Unmarked paraphrases, encoded data, and unfamiliar secret formats can be missed. Synthetic test cases measure coverage only for those examples.
- Enabling email review requires confirmation for every send. Bodies longer than 500 characters and all attachments require review. Attachments are plain-text extracts of approved documents. ToolGate scans the entire extract before preview and again on confirmation. Empty and oversized extracts are blocked. Pending actions expire after five minutes. Resolution claims the stored payload once and rechecks policy. A crash after claim can leave delivery uncertain. Use a single app worker for this demo. Approval resolves the action and the user can start a fresh assistant turn.
- Optional proposal plugins use a server-configured `TOOLGATE_PLUGIN_MANIFEST` JSON object mapping names to `{"file":"plugin.wasm","sha256":"..."}`. Modules have no host imports, filesystem, network or credentials. ToolGate verifies their digest and enforces memory and fuel limits. The exported `propose()` returns the byte length of one JSON proposal at offset zero in exported memory. The authenticated plugins endpoint submits it to the same gateway.
- The workspace receives task event notifications over an authenticated SSE connection. The review panel shows the exact address, body and text attachments before sending to the mock outbox.
- The admin dashboard tracks blocked proposals and completed tool calls separately. Gateway timing is process-local. Keep the demo bound to localhost. The SQLite database and mock outbox contain demo data in plaintext.

## Verification

```sh
python -m pytest
python -m scripts.security_benchmark
```

The suite includes deterministic proposal/handler checks and synthetic PDF, DLP, expiry, approval and registry cases. Run the live UI separately to measure model behavior on your hardware.

## Local acceptance checks

A live Qwen3 4B run uploaded the clean feedback PDF through FastAPI, received an admin allowlist entry and completed in two model iterations. The single authorized read used the server-generated document ID. The answer mentioned both clear onboarding and shorter weekly report generation. A separate headless Chrome rehearsal exercised employee task creation, email preview and rejection, protected-file denial and the admin counters. The repeatable automated tests use an isolated database and deterministic model replies.

Each recipient task requires the user to type the exact catalog email address. Recreate older recipient tasks to confirm them after upgrading. Audit records created before actor tracking show an unknown actor. The sign-in screen and dashboard styling are adapted from the team's havyas frontend.
