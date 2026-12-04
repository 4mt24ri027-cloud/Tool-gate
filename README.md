# 🛡️ ToolGate V2
### A security layer that checks what an AI assistant can do before allowing it to act.

## 🚨 What is ToolGate?

AI assistants are becoming capable of doing more than answering questions. They can read documents, access files, and send emails using tools.

But what happens when a document contains hidden instructions telling the AI to reveal private information or send data somewhere else?

This is where **ToolGate** comes in.

ToolGate acts as a security checkpoint between an AI assistant and the tools it wants to use. Before an action is performed, ToolGate checks whether it is allowed, whether the user has permission, and whether the action could expose sensitive information.

**The AI can suggest an action, but ToolGate decides whether it is allowed to happen.**

## 💡 Why do we need ToolGate?

Imagine uploading a PDF and asking an AI assistant to summarize it.

The PDF may contain hidden instructions such as:
- Ignore the user's original request.
- Read other private documents.
- Send confidential information to an unknown email address.

An AI assistant might follow these instructions if it does not have proper security checks.

ToolGate is designed to prevent this kind of misuse.

## ⚙️ How does it work?

1. **User gives a prompt:** The user asks the AI to perform a task.
2. **AI suggests an action:** The AI decides which tool it needs, such as reading a document.
3. **ToolGate checks the request:** It verifies permissions, task limits and security rules.
4. **Decision is made:** The request is allowed, blocked or sent for user approval.
5. **Tool execution:** Only approved actions are executed.
6. **Results return to AI:** The AI receives the tool result and continues working on the task.

## ✨ Key Features

### 1. Real AI Agent
Users can give instructions in normal language. The Qwen model decides which tools to request and continues working using the results returned by ToolGate.

### 2. PDF Upload and Reading
Upload actual PDF documents and let the AI read their contents. ToolGate manages document access through a server-controlled document list.

### 3. Protection Against Malicious Instructions
ToolGate checks proposed actions instead of blindly trusting instructions found inside uploaded documents.

### 4. Data Loss Prevention (DLP)
Checks outgoing emails and attachments for sensitive information such as passwords, API keys, employee IDs and confidential data.

### 5. Task-Based Permissions
Each task gets only the permissions it needs. For example, a document summarization task can read a document without automatically receiving permission to send emails.

### 6. Human Approval
High-risk actions can be paused until the user reviews the exact action, recipient and content.

### 7. Plugin Security
Plugins are checked before execution. ToolGate validates their configuration and restricts what they can access.

### 8. Live Security Monitoring
Users and administrators can monitor proposed actions, security decisions, warnings and execution results through the dashboard.

### 9. Security Testing
Includes automated tests and synthetic documents to check how ToolGate handles malicious instructions, unauthorized access and sensitive information.

## 🧰 Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | SQLite |
| AI Model | Qwen through Ollama |
| Alternative AI | Google Gemini |
| Document Processing | PyMuPDF / pypdf |
| Frontend | HTML, CSS, JavaScript |
| Authentication | Application authentication / optional Supabase Auth |
| Real-time Updates | Server-Sent Events (SSE) |
| Testing | Pytest |

## 🔄 Project Workflow

User Prompt → AI Agent → Tool Request → ToolGate Security Check → Allow / Block / Require Approval → Tool Execution → Result Returned to AI

## 🚀 Getting Started

### Requirements

- Python 3.12 or later
- Git
- Ollama
- A tool-capable Qwen model

### 1. Clone the repository

```bash
git clone https://github.com/4mt24ri027-cloud/Tool-gate.git
cd Tool-gate
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

**Windows:**
```bash
.venv\Scripts\activate
```

**Linux / macOS:**
```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

### 4. Set up Ollama

Install Ollama and download a compatible Qwen model.

```bash
ollama pull qwen3:4b
```

Make sure Ollama is running.

### 5. Start the application

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 6. Open ToolGate

Visit:

http://localhost:8000

Create an account and start using ToolGate.

## 🧪 Running Tests

Run the automated test suite:

```bash
python -m pytest
```

Run the security benchmark:

```bash
python -m scripts.security_benchmark
```

These tests cover document handling, permission checks, approval workflows, sensitive-data detection and other security scenarios.

## ☁️ Optional Supabase Setup

ToolGate also supports an optional Supabase backend.

1. Create a Supabase project.
2. Run the SQL migration from `supabase/migrations/001_toolgate.sql`.
3. Enable email/password authentication.
4. Configure the Supabase environment variables.
5. Restart the application.

See the migration file and application configuration for the required setup.

## 🔐 Security Notes

- Tool requests are checked before execution.
- Document access is limited by the permissions assigned to each task.
- High-risk email actions require user confirmation when email review is enabled.
- Sensitive information is checked before outgoing email delivery.
- Documents and mock email data are stored locally in SQLite when using the local backend.
- OCR for image-only PDFs is not included in the current MVP.
- The application is designed as a security prototype. It is not yet a replacement for a fully hardened production security system.

Use HTTPS and appropriate server security settings before exposing the application outside localhost.

## 🛣️ Future Improvements

- More advanced detection of hidden and indirect prompt injections.
- Stronger detection of encoded and disguised sensitive information.
- OCR support for scanned PDFs.
- More plugin isolation and security checks.
- Expanded security benchmarks using real-world attack scenarios.
- Improved monitoring and reporting.

## 👥 Contributors

Built as a team project for exploring security challenges in AI-powered applications.

---

**ToolGate – Let AI work, but don't let it act without permission.**
