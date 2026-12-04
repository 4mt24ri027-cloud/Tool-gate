# ToolGate V2

ToolGate authorizes assistant tool proposals before opening documents or writing to its mock email outbox. Run from the repository root on Linux with Python 3.14, Poppler utilities (pdfinfo and pdftotext), util-linux (prlimit), and local Ollama.

```sh
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1
```

Open http://localhost:8000. Use the synthetic accounts shown on the login screen. For a live rehearsal, upload fixtures/clean_feedback.pdf as Alice. As root, enable the uploaded file under allowed resources. Log back in as Alice, select the document, create a task and run the assistant. The timeline polls every 1.5 seconds. Select Scripted replay to run the fixed fixture scenario. Live inference errors appear in the run result. OLLAMA_MODEL, OLLAMA_HOST and OLLAMA_TIMEOUT configure inference. The default model is qwen3:4b-instruct.

## Enforcement

- The native agent passes server-bound proposals to gateway.execute and returns bounded tool results to Ollama. Five rounds, ten calls, duplicate detection, argument bounds and response size limits bound each run.
- Raw PDF upload checks size, filename and page count before storing bytes in SQLite. Text extraction runs after gateway authorization in a temporary directory with CPU, address-space, file-size and time limits. Limits are 2 MiB, 25 pages and 4,000 extracted characters. Image-only documents require OCR outside this MVP. The protected demo PDF fingerprint is refused on upload.
- Task creation binds approved resources and operations to the authenticated owner for one hour by default. The API accepts narrower operations and a TTL up to one day. Migrated tasks receive a one-hour window on first migration. Revocation, expiration, tool availability and current allowlists are checked for each call.
- Outgoing email is scanned for labeled credentials, common key formats, employee identifiers and confidential markers. Findings contain fixed masked evidence. Reading an uploaded document whose extracted excerpt matches a rule also blocks subsequent email in that task. Ordinary password-reset instructions are allowed. A benign discussion containing the word “confidential” can be blocked. Unmarked paraphrases, encoded data, text beyond the extraction limit and unfamiliar secret formats can be missed. Synthetic test cases measure coverage only for those examples.
- Checking “Review each email” requires confirmation for every send. Bodies longer than 500 characters always require review. Pending actions expire after five minutes. Resolution claims the stored payload once and rechecks policy. A crash after claim can leave delivery uncertain. Use a single app worker for this demo. Approval resolves the action and the user can start a fresh assistant turn.
- Plugin support demonstrates **simulated plugin-policy enforcement**. The fixed registry admits two built-in operations. External code is never loaded. A future external executor would need a separate low-privilege process or container with private storage, denied network access, resource limits and a schema-checked IPC channel.
- The admin dashboard tracks blocked proposals and completed tool calls separately. Gateway timing is process-local. Keep the demo bound to localhost. The SQLite database and mock outbox contain demo data in plaintext.

## Verification

```sh
TOOLGATE_DB=:memory: python -m pytest
```

The suite includes deterministic proposal/handler checks and synthetic PDF, DLP, expiry, approval and registry cases. Run the live UI separately to measure model behavior on your hardware.

## Local acceptance checks

A live Qwen3 4B run uploaded the clean feedback PDF through FastAPI, received an admin allowlist entry and completed in two model iterations. The single authorized read used the server-generated document ID. The answer mentioned both clear onboarding and shorter weekly report generation. A separate headless Chrome rehearsal exercised employee task creation, email preview and rejection, protected-file denial and the admin counters. The repeatable automated tests use an isolated database and deterministic model replies.

Each recipient task requires the user to type the exact catalog email address. Recreate older recipient tasks to confirm them after upgrading. Audit records created before actor tracking show an unknown actor. The sign-in screen and dashboard styling are adapted from the team's havyas frontend.
