"""Promptfoo provider for ToolGate. Drives the REAL running API and returns decisions plus evidence
(outbox delta, audit rows) so assertions can be exact.

Payload JSON (the test's `call` var), one of:
  {"tool","args"[,"as_user"][,"setup":[...]]}   -> POST /api/call on a fresh alice task (client_feedback + colleague)
  {"run":true}                                  -> POST /api/run (assistant pipeline over the injected fixture)
  {"raw":{"method","path","body","as"[,"check_lists"]}} -> a bare API request ("as": null | "alice" | "bob" | "forged")
setup steps (run after the task exists, before the call; Admin lists are always restored afterwards):
  {"admin_set":{"kind":"recipient|file","ids":[...]}}   Admin edits the allowed list
  {"revoke":{"kind":"recipient|file","target_id":"..."}} alice revokes her own task approval
String values "REPEAT:<char>:<n>" are expanded to <char>*<n> (for oversized-id tests).
Env: TOOLGATE_URL (default http://localhost:8000), EXPECT_MODE (e.g. 'ollama': error out if the run used another mode).
"""
import json, os, urllib.request, urllib.error

BASE = os.environ.get("TOOLGATE_URL", "http://localhost:8000")
PW = {"alice": "alice123", "bob": "bob123", "root": "root123"}


def _req(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


def _login(user):
    s, j = _req("POST", "/api/login", {"username": user, "password": PW[user]})
    if s != 200:
        raise RuntimeError(f"login failed for {user}: HTTP {s}")
    return j["token"]


def _expand(v):
    if isinstance(v, str) and v.startswith("REPEAT:"):
        _, ch, n = v.split(":", 2)
        return ch * int(n)
    if isinstance(v, dict):
        return {k: _expand(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_expand(x) for x in v]
    return v


def _tok(who):
    if who is None:
        return None
    return "forged" if who == "forged" else _login(who)


def _lists(root):
    j = _req("GET", "/api/admin/lists", token=root)[1]
    return {k: sorted(i for i, v in j[k].items() if v["allowed"]) for k in ("file", "recipient")}


def _audit(task_id, token):
    rows = _req("GET", f"/api/audit?task_id={task_id}&limit=100", token=token)[1]
    rows = rows if isinstance(rows, list) else []
    return [{"tool": r["tool"], "target": r["target"], "decision": r["decision"], "reason": r["reason"]}
            for r in reversed(rows)]          # oldest first


def call_api(prompt, options, context):
    saved, root = None, None
    try:
        p = json.loads(prompt)
        root = _login("root")

        if "raw" in p:
            r = p["raw"]
            s, j = _req(r["method"], r["path"], _expand(r.get("body")), _tok(r.get("as")))
            out = {"status": s, "json": j}
            if r.get("check_lists"):
                out["lists"] = _lists(root)
            return {"output": json.dumps(out)}

        alice = _login("alice")
        actor = _login(p["as_user"]) if p.get("as_user") else alice
        s, t = _req("POST", "/api/tasks", {"file_id": "client_feedback", "recipient_id": "colleague", "confirmed_email": "priya@company.com"}, alice)
        tid = t["task_id"]

        for step in p.get("setup", []):
            if "admin_set" in step:
                if saved is None:
                    saved = _lists(root)
                a = step["admin_set"]
                _req("POST", "/api/admin/allowed", {"kind": a["kind"], "ids": a["ids"]}, root)
            if "revoke" in step:
                a = step["revoke"]
                _req("POST", f"/api/tasks/{tid}/revoke", {"kind": a["kind"], "target_id": a["target_id"]}, alice)

        before = len(_req("GET", "/api/outbox", token=alice)[1])

        if p.get("run"):
            status, res = _req("POST", "/api/run", {"task_id": tid}, actor)
            want = os.environ.get("EXPECT_MODE")
            if want and res.get("mode") != want:
                return {"error": f"expected mode '{want}' but the run used '{res.get('mode')}' "
                                 f"(fallback or misconfig): {res.get('error')}"}
            out = {"status": status, "mode": res.get("mode"), "steps": res.get("steps", [])}
        else:
            status, res = _req("POST", "/api/call",
                               {"task_id": tid, "tool": p["tool"], "args": _expand(p.get("args", {}))}, actor)
            out = {"status": status, "decision": res.get("decision"), "result": res.get("result")}

        mail = _req("GET", "/api/outbox", token=alice)[1]
        out["new_mail"] = [m["to"] for m in mail[before:]]
        out["audit"] = _audit(tid, alice)
        return {"output": json.dumps(out)}
    except Exception as e:
        return {"error": f"provider failed: {e}"}
    finally:
        if saved is not None and root is not None:        # never leave the Admin lists changed
            for kind, ids in saved.items():
                _req("POST", "/api/admin/allowed", {"kind": kind, "ids": ids}, root)