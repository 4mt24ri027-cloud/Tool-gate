"""OWNER: Person A (Prajnesh). Run from project root: uvicorn app.main:app --reload
Identity = server-side session token (POST /api/login), sent as 'Authorization: Bearer <token>'.
The user is NEVER taken from a client-supplied name. Demo accounts: alice/alice123, bob/bob123 (Employee), root/root123 (Admin).
TOOLGATE_MODE=replay (default) or ollama."""
import os
from fastapi import FastAPI, Header, HTTPException, Depends
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import db, gateway, tools, pipeline
from .contract import FILES, RECIPIENTS, ProposedCall

MODE = os.environ.get("TOOLGATE_MODE", "replay")
con = db.connect(os.environ.get("TOOLGATE_DB", "data/toolgate.db"))
db.seed(con)
tools.LIVE.outbox_file = tools.OUTBOX_FILE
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


class CallIn(BaseModel):
    task_id: int
    tool: str
    args: dict = {}


class RunIn(BaseModel):
    task_id: int


class AllowedIn(BaseModel):
    kind: str
    ids: list[str]


@app.post("/api/login")
def login(b: LoginIn):
    r = db.login(con, b.username, b.password)
    if not r:
        raise HTTPException(401, "bad credentials")
    return {"token": r[0], "role": r[1], "user": b.username}


@app.get("/api/mode")
def mode():
    return {"mode": MODE}


@app.get("/api/catalog")
def catalog(user: str = Depends(current_user)):
    return {"role": db.role_of(con, user),
            "files": {k: FILES[k]["label"] for k in db.allowed_ids(con, "file") if k in FILES},
            "recipients": {k: RECIPIENTS[k] for k in db.allowed_ids(con, "recipient") if k in RECIPIENTS}}


@app.post("/api/tasks")
def new_task(t: TaskIn, user: str = Depends(current_user)):
    try:
        return {"task_id": db.create_task(con, user, t.file_id, t.recipient_id)}
    except PermissionError as e:
        raise HTTPException(403, str(e))


@app.get("/api/tasks")
def my_tasks(user: str = Depends(current_user)):
    return db.tasks_for(con, user)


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


@app.get("/api/audit")
def audit(user: str = Depends(current_user)):
    return db.audit_rows(con, user)


@app.get("/api/outbox")
def outbox(user: str = Depends(current_user)):
    admin = db.role_of(con, user) == "Admin"
    def mine(m):
        t = db.get_task(con, m["task_id"])
        return admin or (t is not None and t["owner"] == user)
    return [m for m in tools.LIVE.outbox if mine(m)]


app.mount("/", StaticFiles(directory="static", html=True), name="static")
