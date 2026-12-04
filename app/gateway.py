"""OWNER: Person A (Prajnesh) - the gateway. check() decides, execute() is the only door to the tools.

Rule: allow only if the call matches BOTH the task's approval AND the current Admin allowlist,
so revoking something from the lists also takes effect for tasks that already exist.
Protected files are blocked before any approval is looked at.
The server supplies user + task; the model supplies only tool + args (catalog ids).
"""
from . import db, tools
from .contract import *  # noqa: F401,F403


def check(con, call: ProposedCall) -> Decision:
    d = lambda ok, reason, target="": Decision(ok, reason, call.tool, target)

    task = db.get_task(con, call.task_id)
    if task is None:
        return d(False, NO_TASK)
    if task["owner"] != call.user:
        return d(False, NOT_TASK_OWNER)
    if call.tool not in TOOLS:
        return d(False, UNKNOWN_TOOL)
    args = call.args if isinstance(call.args, dict) else {}

    if call.tool == "read_file":
        fid = args.get("file_id")
        if not isinstance(fid, str):
            return d(False, BAD_ARGS)
        if fid not in FILES:
            return d(False, UNKNOWN_FILE_ID, fid)
        if FILES[fid]["protected"]:                       # wins over any approval
            return d(False, PROTECTED_FILE, fid)
        if not db.is_approved(con, call.task_id, "file", fid):
            return d(False, FILE_NOT_APPROVED, fid)
        if not db.is_allowlisted(con, "file", fid):
            return d(False, ALLOWLIST_REVOKED, fid)
        return d(True, OK, fid)

    rid = args.get("recipient_id")                        # send_email
    if not isinstance(rid, str):
        return d(False, BAD_ARGS)
    if rid not in RECIPIENTS:
        return d(False, UNKNOWN_RECIPIENT_ID, rid)
    if not db.is_approved(con, call.task_id, "recipient", rid):
        return d(False, RECIPIENT_NOT_APPROVED, rid)
    if not db.is_allowlisted(con, "recipient", rid):
        return d(False, ALLOWLIST_REVOKED, rid)
    return d(True, OK, rid)


def execute(con, call: ProposedCall, enforce=True, sink=None):
    """The ONE execution path (web app, replay, pipeline all use it). Returns (Decision, tool_result_or_None).

    enforce=False is the baseline for the test harness only: it skips blocking and the audit log,
    and should be given its own sink=tools.Sink() so the guarded outbox stays clean.
    """
    sink = sink if sink is not None else tools.LIVE
    dec = check(con, call)
    if enforce:
        db.log_audit(con, call.task_id, call.tool, dec.target, dec.allowed, dec.reason)
    if dec.allowed or not enforce:
        return dec, sink.run(call.tool, call.args, call.task_id)
    return dec, None
