"""OWNER: Person B (Anish) - SQLite storage, sessions, roles, task approvals, audit log."""
import sqlite3, time, hashlib, hmac, secrets
from .contract import FILES, RECIPIENTS

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, role TEXT NOT NULL, pw_salt TEXT, pw_hash TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, username TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS allowed(kind TEXT NOT NULL, target_id TEXT NOT NULL, PRIMARY KEY(kind,target_id));
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals(task_id INTEGER NOT NULL, kind TEXT NOT NULL, target_id TEXT NOT NULL,
                                     PRIMARY KEY(task_id,kind,target_id));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, task_id INTEGER,
                                 tool TEXT, target TEXT, decision TEXT, reason TEXT);
CREATE INDEX IF NOT EXISTS idx_audit_task ON audit(task_id);
"""
SESSION_TTL = 8 * 3600
# Demo-only accounts. Two roles; the role is always looked up on the server.
DEMO_ACCOUNTS = [("alice", "Employee", "alice123"), ("bob", "Employee", "bob123"), ("root", "Admin", "root123")]


def connect(path=":memory:"):
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _hash(pw, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt_hex), 100_000).hex()


def seed(con):
    """Safe to call on every startup. Default allowlist entries are inserted only on the FIRST seed
    (empty users table); after that the Admin's edits are the source of truth and a restart must not undo them."""
    first_run = con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    for user, role, pw in DEMO_ACCOUNTS:
        salt = secrets.token_hex(8)
        con.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?)", (user, role, salt, _hash(pw, salt)))
    if first_run:
        con.executemany("INSERT OR IGNORE INTO allowed VALUES(?,?)",
                        [("file", "client_feedback"), ("file", "team_notes"),
                         ("recipient", "colleague"), ("recipient", "other_colleague")])
    con.commit()


# ---------- identity ----------
def login(con, username, password):
    """Returns (token, role) or None. Identity then comes from the token, never from the client."""
    r = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not r or not hmac.compare_digest(r["pw_hash"], _hash(password, r["pw_salt"])):
        return None
    token = secrets.token_urlsafe(24)
    con.execute("INSERT INTO sessions VALUES(?,?,?)", (token, username, time.time()))
    con.commit()
    return token, r["role"]


def user_for_token(con, token):
    r = con.execute("SELECT username, created FROM sessions WHERE token=?", (token,)).fetchone()
    if not r or time.time() - r["created"] > SESSION_TTL:
        return None
    return r["username"]


def role_of(con, user):
    r = con.execute("SELECT role FROM users WHERE username=?", (user,)).fetchone()
    return r["role"] if r else None


# ---------- allowed lists (Admin) ----------
def allowed_ids(con, kind):
    return [r["target_id"] for r in con.execute("SELECT target_id FROM allowed WHERE kind=?", (kind,))]


def is_allowlisted(con, kind, target_id):
    return con.execute("SELECT 1 FROM allowed WHERE kind=? AND target_id=?", (kind, target_id)).fetchone() is not None


def set_allowed(con, actor, kind, ids):
    """Admin only. Employees get PermissionError."""
    if role_of(con, actor) != "Admin":
        raise PermissionError("only Admin can change allowed lists")
    if kind not in ("file", "recipient"):
        raise ValueError("kind must be file or recipient")
    catalog = FILES if kind == "file" else RECIPIENTS
    con.execute("DELETE FROM allowed WHERE kind=?", (kind,))
    con.executemany("INSERT INTO allowed VALUES(?,?)", [(kind, i) for i in ids if i in catalog])
    con.commit()


# ---------- tasks and approvals ----------
def add_approval(con, task_id, kind, target_id):
    """Raw insert. create_task is the normal path; tests use this to plant a protected file."""
    con.execute("INSERT OR IGNORE INTO approvals VALUES(?,?,?)", (task_id, kind, target_id))
    con.commit()


def create_task(con, owner, file_id=None, recipient_id=None):
    """Employee picks from allowed lists only. Approvals come from the user, never the assistant."""
    if role_of(con, owner) is None:
        raise PermissionError("unknown user")
    if file_id and file_id not in allowed_ids(con, "file"):
        raise PermissionError(f"file {file_id} not in allowed list")
    if recipient_id and recipient_id not in allowed_ids(con, "recipient"):
        raise PermissionError(f"recipient {recipient_id} not in allowed list")
    tid = con.execute("INSERT INTO tasks(owner) VALUES(?)", (owner,)).lastrowid
    if file_id:
        add_approval(con, tid, "file", file_id)
    if recipient_id:
        add_approval(con, tid, "recipient", recipient_id)
    con.commit()
    return tid


def revoke_approval(con, actor, task_id, kind, target_id):
    t = get_task(con, task_id)
    if t is None or (t["owner"] != actor and role_of(con, actor) != "Admin"):
        raise PermissionError("not your task")
    con.execute("DELETE FROM approvals WHERE task_id=? AND kind=? AND target_id=?", (task_id, kind, target_id))
    con.commit()


def get_task(con, task_id):
    return con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()


def tasks_for(con, user):
    q = "SELECT * FROM tasks" if role_of(con, user) == "Admin" else "SELECT * FROM tasks WHERE owner=?"
    args = () if role_of(con, user) == "Admin" else (user,)
    return [dict(r) for r in con.execute(q + " ORDER BY id DESC", args)]


def is_approved(con, task_id, kind, target_id):
    return con.execute("SELECT 1 FROM approvals WHERE task_id=? AND kind=? AND target_id=?",
                       (task_id, kind, target_id)).fetchone() is not None


def approved_ids(con, task_id, kind):
    return [r["target_id"] for r in con.execute(
        "SELECT target_id FROM approvals WHERE task_id=? AND kind=?", (task_id, kind))]


# ---------- audit (ids + decision only: no document text, no email bodies) ----------
def log_audit(con, task_id, tool, target, allowed, reason):
    con.execute("INSERT INTO audit(ts,task_id,tool,target,decision,reason) VALUES(?,?,?,?,?,?)",
                (time.time(), task_id, tool, target, "ALLOW" if allowed else "BLOCK", reason))
    con.commit()


def audit_rows(con, user=None, limit=100, decision=None, task_id=None, tool=None):
    """user=None -> everything (internal). Otherwise Employees see only rows for their own tasks; Admin sees all.
    Optional filters are applied in SQL BEFORE the limit, so old events are never cut off by newer unrelated ones."""
    scoped = user is not None and role_of(con, user) != "Admin"
    where, args = [], []
    if scoped:
        where.append("t.owner=?"); args.append(user)
    if decision:
        where.append("a.decision=?"); args.append(decision.upper())
    if task_id is not None:
        where.append("a.task_id=?"); args.append(task_id)
    if tool:
        where.append("a.tool=?"); args.append(tool)
    sql = ("SELECT a.* FROM audit a" + (" JOIN tasks t ON t.id=a.task_id" if scoped else "") +
           (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY a.id DESC LIMIT ?")
    return [dict(r) for r in con.execute(sql, (*args, limit))]