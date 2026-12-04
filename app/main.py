"""OWNER: Person A (Prajnesh). Run from project root: uvicorn app.main:app --reload
Identity = server-side session token (POST /api/login), sent as 'Authorization: Bearer <token>'.
The user is NEVER taken from a client-supplied name. Demo accounts: alice/alice123, bob/bob123 (Employee), root/root123 (Admin).
TOOLGATE_MODE=replay (default) or ollama."""
import csv, io, os
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Depends
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import db, gateway, tools, pipeline
from .contract import FILES, RECIPIENTS, ProposedCall

MODE = os.environ.get("TOOLGATE_MODE", "replay")
ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("TOOLGATE_DB", str(ROOT / "data" / "toolgate.db"))
con = db.connect(DB_PATH)
db.seed(con)
if DB_PATH != ":memory:":
    path = Path(DB_PATH)
    outbox_path = tools.OUTBOX_FILE if path.resolve() == ROOT / "data/toolgate.db" else str(path) + ".outbox.jsonl"
    tools.LIVE.load_outbox(outbox_path)
app = FastAPI(title="ToolGate")


def current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "login required")
    user = db.user_for_token(con, authorization[7:])
    if not user:
        raise HTTPException(401, "invalid or expired session")
    return user


class LoginIn(BaseModel):
    username: str
    password: str


class TaskIn(BaseModel):
    file_id: str | None = None
    recipient_id: str | None = None
    confirmed_email: str | None = None


class CallIn(BaseModel):
    task_id: int
    tool: str
    args: dict = {}


class RunIn(BaseModel):
    task_id: int


class AllowedIn(BaseModel):
    kind: str
    ids: list[str]


class RevokeIn(BaseModel):
    kind: str
    target_id: str


@app.post("/api/login")
def login(b: LoginIn):
    try:
        r = db.login(con, b.username, b.password)
    except db.LoginLimited:
        raise HTTPException(429, "too many login attempts", headers={"Retry-After": "60"})
    if not r:
        raise HTTPException(401, "bad credentials")
    return {"token": r[0], "role": r[1], "user": b.username}


@app.post("/api/logout")
def logout(authorization: str = Header(), user: str = Depends(current_user)):
    db.logout(con, authorization[7:])
    return {"ok": True}


@app.get("/api/mode")
def mode():
    return {"mode": MODE}


@app.get("/api/catalog")
def catalog(user: str = Depends(current_user)):
    return {"role": db.role_of(con, user),
            "files": {k: FILES[k]["label"] for k in db.allowed_ids(con, "file") if k in FILES and not FILES[k]["protected"]},
            "recipients": {k: RECIPIENTS[k] for k in db.allowed_ids(con, "recipient") if k in RECIPIENTS}}


@app.post("/api/tasks")
def new_task(t: TaskIn, user: str = Depends(current_user)):
    try:
        return {"task_id": db.create_task(con, user, t.file_id, t.recipient_id, t.confirmed_email)}
    except PermissionError as e:
        raise HTTPException(403, str(e))


@app.get("/api/tasks")
def my_tasks(user: str = Depends(current_user)):
    return db.tasks_for(con, user)


def _own_task_or_403(task_id: int, user: str):
    t = db.get_task(con, task_id)
    if t is None or (t["owner"] != user and db.role_of(con, user) != "Admin"):
        raise HTTPException(403, "not your task")
    return t


@app.get("/api/tasks/{task_id}/approvals")
def task_approvals(task_id: int, user: str = Depends(current_user)):
    _own_task_or_403(task_id, user)
    return {"file": db.approved_ids(con, task_id, "file"),
            "recipient": db.approved_ids(con, task_id, "recipient")}


@app.post("/api/tasks/{task_id}/revoke")
def revoke(task_id: int, r: RevokeIn, user: str = Depends(current_user)):
    if r.kind not in ("file", "recipient"):
        raise HTTPException(400, "kind must be file or recipient")
    try:
        db.revoke_approval(con, user, task_id, r.kind, r.target_id)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    return {"ok": True}


@app.post("/api/call")
def call(c: CallIn, user: str = Depends(current_user)):
    dec, result = gateway.execute(con, ProposedCall(c.task_id, user, c.tool, c.args))
    return {"decision": dec.to_dict(), "result": result}


@app.post("/api/run")
def run_assistant(r: RunIn, user: str = Depends(current_user)):
    try:
        return pipeline.run(con, r.task_id, user, MODE)
    except PermissionError as e:
        raise HTTPException(403, str(e))


@app.get("/api/admin/lists")
def admin_lists(user: str = Depends(current_user)):
    if db.role_of(con, user) != "Admin":
        raise HTTPException(403, "Admin only")
    on = {k: set(db.allowed_ids(con, k)) for k in ("file", "recipient")}
    return {"file": {k: {"label": v["label"], "allowed": k in on["file"], "protected": v["protected"]} for k, v in FILES.items()},
            "recipient": {k: {"label": v, "allowed": k in on["recipient"]} for k, v in RECIPIENTS.items()}}


@app.post("/api/admin/allowed")
def admin_allowed(a: AllowedIn, user: str = Depends(current_user)):
    try:
        db.set_allowed(con, user, a.kind, a.ids)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


def _filtered_audit(user, decision, task_id, tool, limit):
    """Scoping and filtering both happen in SQL (db.audit_rows), before the limit."""
    return db.audit_rows(con, user, limit=limit, decision=decision, task_id=task_id, tool=tool)


@app.get("/api/audit")
def audit(decision: str | None = None, task_id: int | None = None, tool: str | None = None,
          limit: int = 100, user: str = Depends(current_user)):
    return _filtered_audit(user, decision, task_id, tool, max(1, min(limit, 1000)))


def _csv_safe(v):
    """Targets can echo model-supplied text (unknown ids). Neutralise spreadsheet formula injection."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@app.get("/api/audit.csv")
def audit_csv(decision: str | None = None, task_id: int | None = None, tool: str | None = None,
              user: str = Depends(current_user)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "ts", "task_id", "tool", "target", "decision", "reason", "actor"])
    for r in _filtered_audit(user, decision, task_id, tool, 10000):
        w.writerow([_csv_safe(r[k]) for k in ("id", "ts", "task_id", "tool", "target", "decision", "reason", "actor")])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=toolgate_audit.csv"})


@app.get("/api/admin/timing")
def admin_timing(user: str = Depends(current_user)):
    if db.role_of(con, user) != "Admin":
        raise HTTPException(403, "Admin only")
    t = gateway.TIMINGS
    return {"n": len(t),
            "p95_check_ms": round(gateway.p95([c for c, _ in t]), 3),
            "p95_check_plus_audit_ms": round(gateway.p95([o for _, o in t]), 3),
            "target_ms": 50}


@app.get("/api/outbox")
def outbox(user: str = Depends(current_user)):
    admin = db.role_of(con, user) == "Admin"
    def mine(m):
        t = db.get_task(con, m["task_id"])
        return admin or (t is not None and t["owner"] == user)
    return [m for m in tools.LIVE.outbox if mine(m)]


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")