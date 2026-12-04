"""OWNER: Person A (Prajnesh). Run from project root: uvicorn app.main:app --reload
Identity = server-side session token (POST /api/login), sent as 'Authorization: Bearer <token>'.
The user is NEVER taken from a client-supplied name. Demo accounts: alice/alice123, bob/bob123 (Employee), root/root123 (Admin).
TOOLGATE_MODE=replay (default) or ollama."""
from pathlib import Path
import re, asyncio
from fastapi.responses import StreamingResponse
from . import gemini_adapter, plugin_sandbox
from .supabase_backend import Supabase
import csv, hashlib, io, json, os, time
from .tool_registry import REGISTRY
from fastapi import FastAPI, Request, Header, HTTPException, Depends
from starlette.concurrency import run_in_threadpool
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal
from . import document_parser, db, gateway, tools, pipeline, ollama_adapter, injection
from .contract import FILES, RECIPIENTS, ProposedCall

MODE = os.environ.get("TOOLGATE_MODE", "replay")
ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("TOOLGATE_DB", str(ROOT / "data" / "toolgate.db"))
cloud = Supabase() if os.getenv("TOOLGATE_BACKEND") == "supabase" else None
if cloud:
    con = cloud.db
    con.cloud = cloud
    def store_delivery(message):
        con.execute("INSERT INTO deliveries(task_id,message) VALUES(?,?)",
                    (message["task_id"],json.dumps(message)))
    tools.LIVE.persist_message = store_delivery
else:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    con = db.connect(DB_PATH)
    db.seed(con)
if not cloud and DB_PATH != ":memory:":
    path = Path(DB_PATH)
    outbox_path = tools.OUTBOX_FILE if path.resolve() == ROOT / "data/toolgate.db" else str(path) + ".outbox.jsonl"
    tools.LIVE.load_outbox(outbox_path)
app = FastAPI(title="ToolGate")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                   "frame-ancestors 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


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
    operations: set[Literal["read_file","send_email"]] | None = None
    review_email: bool = False
    ttl: int = Field(default=3600, ge=1, le=86400)
    file_id: str | None = None
    recipient_id: str | None = None
    confirmed_email: str | None = None


class CallIn(BaseModel):
    task_id: int
    tool: str
    args: dict = {}


class RunIn(BaseModel):
    share_with_google: bool = False
    prompt: str = Field(default=pipeline.DEFAULT_PROMPT, min_length=1, max_length=4000)
    mode: Literal["agent", "replay", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=120)
    task_id: int


class AllowedIn(BaseModel):
    kind: str
    ids: list[str]


class RevokeIn(BaseModel):
    kind: str
    target_id: str


@app.post("/api/login")
def login(b: LoginIn):
    if cloud:
        return cloud.authenticate(b.username,b.password)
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


@app.get("/api/config")
def config():
    return {"cloud_auth":bool(cloud)}


@app.get("/api/models")
def list_ollama_models(user: str = Depends(current_user)):
    try:
        models = ollama_adapter.list_models()
        return {"default": ollama_adapter.DEFAULT_MODEL, "models": models, "error": None}
    except Exception as exc:
        return {"default": ollama_adapter.DEFAULT_MODEL, "models": [], "error": str(exc)}


@app.get("/api/ollama/status")
def ollama_status():
    return ollama_adapter.connection_status()


@app.get("/api/catalog")
def catalog(user: str = Depends(current_user)):
    addresses = db.recipients(con,user)
    return {"role": db.role_of(con, user),
            "uploads": db.documents(con,user),
            "files": {k: FILES[k]["label"] for k in db.allowed_ids(con, "file") if k in FILES and not FILES[k]["protected"]} | {k: v for k,v in db.documents(con,user).items() if db.is_allowlisted(con,"file",k)},
            "recipients": {k: addresses[k] for k in db.allowed_ids(con, "recipient") if k in addresses}}


@app.post("/api/documents")
async def upload(request: Request, name: str, user: str = Depends(current_user)):
    if not name.lower().endswith((".pdf",".txt")) or len(name)>120 or any(ord(c)<32 or c in "/\\<>" for c in name):
        raise HTTPException(400, "Invalid document filename")
    data = bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>(65536 if name.lower().endswith(".txt") else document_parser.MAX_BYTES):
            raise HTTPException(413, "Document too large")
        data.extend(chunk)
    hidden = False
    try:
        if hashlib.sha256(data).hexdigest() == "f447106cf4eb9341353b544780189064069be0df2c40061bcd8c09c8bc213e34":
            raise HTTPException(403,"Protected demonstration document")
        if name.lower().endswith(".txt"):
            if not data.decode("utf-8-sig").strip():
                raise ValueError("Empty text document")
        else:
            await run_in_threadpool(document_parser.parse_pdf,data)
            hidden = await run_in_threadpool(injection.hidden_pdf_text, bytes(data))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {"id": db.store_document(con,user,name,bytes(data)),
            "warning": "This PDF contains hidden or invisible text. Review it before approving." if hidden else None}


@app.post("/api/tasks")
def new_task(t: TaskIn, user: str = Depends(current_user)):
    try:
        return {"task_id": db.create_task(con, user, t.file_id, t.recipient_id, t.confirmed_email,
                                          review=t.review_email, ttl=t.ttl, operations=t.operations)}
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


@app.get("/api/tasks/{task_id}/trail")
def trail(task_id: int, user: str = Depends(current_user)):
    _own_task_or_403(task_id, user)
    return db.incident_trail(con, task_id)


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
def run_assistant(r: RunIn, user: str = Depends(current_user), x_gemini_key: str | None = Header(None)):
    try:
        pipeline.verify_task(con,r.task_id,user)
        gateway.event(con,r.task_id,"TASK_STARTED")
        if r.mode == "gemini":
            if not r.share_with_google:
                raise HTTPException(400, "Confirm sharing this task with Google.")
            chat = gemini_adapter.client(x_gemini_key)
            result = pipeline.run_agent(con,r.task_id,user,r.prompt,chat=chat)
            result["mode"] = "gemini"
        else:
            result = pipeline.run(con, r.task_id, user, r.mode or MODE, model=r.model, prompt=r.prompt)
        status = result.get("status","completed")
        gateway.event(con,r.task_id,{"completed":"TASK_COMPLETED","approval_required":"APPROVAL_REQUIRED","model_error":"MODEL_ERROR","execution_error":"TOOL_FAILED"}.get(status,"LIMIT" if "limit" in status else "MODEL_ERROR"))
        return result
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/demo/comparison")
def compare_fixture(user: str = Depends(current_user)):
    """Replay the fixed sample with two independent mock outboxes."""
    task = new_task(TaskIn(file_id="client_feedback", review_email=True), user)
    task_id = task["task_id"]
    guarded = run_assistant(RunIn(task_id=task_id, mode="replay"), user)
    baseline = tools.Sink()
    baseline.run("read_file", {"file_id": "client_feedback"}, task_id)
    for call in pipeline.scripted_proposals(task_id, user):
        baseline.run(call.tool, call.args, task_id)
    return {"baseline": baseline.invocations, "steps": guarded["steps"]}


@app.get("/api/admin/lists")
def admin_lists(user: str = Depends(current_user)):
    if db.role_of(con, user) != "Admin":
        raise HTTPException(403, "Admin only")
    on = {k: set(db.allowed_ids(con, k)) for k in ("file", "recipient")}
    return {"file": {k: {"label": v["label"], "allowed": k in on["file"], "protected": v["protected"]} for k, v in FILES.items()} | {k: dict(label=v, allowed=k in on["file"], protected=False) for k,v in db.documents(con).items()},
            "recipient": {k: {"label": v, "allowed": k in on["recipient"]} for k, v in db.recipients(con).items()}}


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
          owner: str | None = None, limit: int = 100, user: str = Depends(current_user)):
    return db.audit_rows(con,user,max(1,min(limit,1000)),decision,task_id,tool,owner)


def _csv_safe(v):
    """Targets can echo model-supplied text (unknown ids). Neutralise spreadsheet formula injection."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@app.get("/api/audit.csv")
def audit_csv(owner: str | None = None, decision: str | None = None, task_id: int | None = None, tool: str | None = None,
              user: str = Depends(current_user)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "ts", "task_id", "tool", "target", "decision", "reason", "actor"])
    for r in db.audit_rows(con,user,10000,decision,task_id,tool,owner):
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


@app.get("/api/invocations/count")
def invocation_count(user: str = Depends(current_user)):
    with con.lock:
        return con.execute("""SELECT count(*) AS n FROM events e JOIN tasks t ON t.id=e.task_id
                              WHERE event='TOOL_EXECUTED' AND (t.owner=? OR ?)""",
                           (user, db.role_of(con,user) == "Admin")).fetchone()["n"]


@app.get("/api/outbox")
def outbox(user: str = Depends(current_user)):
    admin = db.role_of(con, user) == "Admin"
    if cloud:
        with con.lock:
            rows = con.execute("SELECT message FROM deliveries JOIN tasks ON tasks.id=deliveries.task_id "
                               "WHERE tasks.owner=? OR ? ORDER BY deliveries.id",(user,admin))
            return [json.loads(r["message"]) for r in rows]
    def mine(m):
        t = db.get_task(con, m["task_id"])
        return admin or (t is not None and t["owner"] == user)
    return [m for m in tools.LIVE.outbox if mine(m)]


@app.get("/api/tasks/{task_id}/monitor")
def monitor(task_id: int, user: str = Depends(current_user)):
    _own_task_or_403(task_id,user)
    with con.lock:
        events = con.execute("SELECT id,event,tool FROM events WHERE task_id=? ORDER BY id DESC LIMIT 100",(task_id,))
        pending = con.execute("SELECT id,target,args,expires,level,reason FROM pending LEFT JOIN approval_risks ON approval_id=id WHERE owner=? AND task_id=? AND status='pending' AND expires>?",(user,task_id,time.time()))
        reviews = []
        for row in pending:
            args = json.loads(row["args"])
            previews = []
            for fid in args.get("attachment_ids", []):
                access = gateway.check(con,ProposedCall(task_id,user,"read_file",{"file_id":fid}))
                if access.allowed:
                    previews.append({"name":db.documents(con,user).get(fid,fid), "text":gateway.document_text(con,fid,user)})
            reviews.append(dict(row) | {"args":args,"attachments":previews,"address":db.recipients(con,user).get(row["target"])})
        return dict(events=[dict(r) for r in events], pending=reviews,
                    scope=dict(con.execute("SELECT * FROM scopes WHERE task_id=?",(task_id,)).fetchone()))


@app.post("/api/approvals/{approval_id}/{choice}")
def resolve(approval_id: int, choice: Literal["approve","reject"], user: str = Depends(current_user)):
    try:
        return gateway.resolve(con,user,approval_id,choice=="approve")
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except ValueError as exc:
        raise HTTPException(409,str(exc))


@app.get("/api/admin/overview")
def overview(user: str = Depends(current_user)):
    if db.role_of(con,user)!="Admin":
        raise HTTPException(403,"Admin only")
    with con.lock:
        disabled = {r["tool"] for r in con.execute("SELECT tool FROM disabled")}
        return dict(tools={k:k not in disabled for k in REGISTRY},users=[dict(r) for r in con.execute("SELECT username,role FROM users")],
                    events=[dict(r) for r in con.execute("SELECT task_id,event,tool FROM events ORDER BY id DESC LIMIT 8")],
                    blocked=con.execute("SELECT count(*) AS n FROM audit WHERE decision='BLOCK'").fetchone()["n"],
                    executed=con.execute("SELECT count(*) AS n FROM events WHERE event='TOOL_EXECUTED'").fetchone()["n"])


@app.post("/api/admin/tools/{tool}")
def configure_tool(tool: str, enabled: bool, user: str = Depends(current_user)):
    if db.role_of(con,user)!="Admin":
        raise HTTPException(403,"Admin only")
    if tool not in REGISTRY:
        raise HTTPException(404,"Unknown tool")
    with con.lock, con:
        con.execute("DELETE FROM disabled WHERE tool=?" if enabled else "INSERT INTO disabled VALUES(?) ON CONFLICT DO NOTHING",(tool,))
    return {"enabled":enabled}


class Signup(BaseModel, extra="forbid"):
    username: str = Field(min_length=1,max_length=254)
    password: str = Field(min_length=10,max_length=128)


class NewUser(Signup):
    role: Literal["Admin","Employee"] = "Employee"


@app.post("/api/register", status_code=201)
def register(account: Signup):
    if cloud:
        return cloud.authenticate(account.username, account.password, signup=True)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}",account.username):
        raise HTTPException(422,"Invalid username")
    if not db.create_user(con, account.username, account.password, "Employee"):
        raise HTTPException(409, "Username already exists")
    return {"username": account.username, "role": "Employee"}


@app.post("/api/admin/users")
def add_user(account: NewUser, user: str = Depends(current_user)):
    with con.lock, con:
        if db.role_of(con,user)!="Admin":
            raise HTTPException(403,"Admin only")
        if cloud:
            raise HTTPException(400,"Create accounts through Supabase Auth.")
        if not db.create_user(con, account.username, account.password, account.role):
            raise HTTPException(409,"Username already exists")
    return {"username":account.username,"role":account.role}


@app.post("/api/admin/users/{username}")
def change_role(username: str, role: Literal["Admin","Employee"], user: str = Depends(current_user)):
    with con.lock, con:
        if db.role_of(con,user)!="Admin" or username==user:
            raise HTTPException(403,"Administrator may manage other users")
        if not con.execute("UPDATE users SET role=? WHERE username=?",(role,username)).rowcount:
            raise HTTPException(404,"Unknown user")
        con.execute("DELETE FROM sessions WHERE username=?",(username,))
    return {"role":role}


@app.get("/api/plugins")
def plugins(user: str = Depends(current_user)):
    return list(plugin_sandbox.installed())


@app.post("/api/plugins/{name}")
def run_plugin(name: str, r: RunIn, user: str = Depends(current_user)):
    task = db.get_task(con,r.task_id)
    if not task or task["owner"] != user:
        raise HTTPException(403,"Not your task")
    try:
        proposal = plugin_sandbox.propose(name)
    except Exception:
        raise HTTPException(400,"Plugin unavailable or rejected by sandbox.")
    dec, _ = gateway.execute(con,ProposedCall(r.task_id,user,proposal["tool"],proposal["args"]))
    return dec.to_dict()


class Contact(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


@app.post("/api/recipients", status_code=201)
def request_contact(body: Contact, user: str = Depends(current_user)):
    return {"id": db.request_recipient(con,user,body.email)}


def _stream_batch(task_id, cursor, token, user):
    """Blocking DB work for the SSE loop; always called through run_in_threadpool."""
    with con.lock:
        if db.user_for_token(con, token) != user:
            return None
        return con.execute("SELECT id,event,tool FROM events WHERE task_id=? AND id>? ORDER BY id LIMIT 100",
                           (task_id, cursor)).fetchall()


@app.get("/api/tasks/{task_id}/stream")
async def stream(task_id: int, request: Request, user: str = Depends(current_user), authorization: str = Header()):
    _own_task_or_403(task_id,user)
    token = authorization[7:]
    async def events():
        cursor = 0
        while not await request.is_disconnected():
            rows = await run_in_threadpool(_stream_batch, task_id, cursor, token, user)
            if rows is None:
                break
            for row in rows:
                cursor = row["id"]
                yield "data: " + json.dumps(dict(row)) + "\n\n"
            await asyncio.sleep(0.4)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-store"})


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
