"""OWNER: Person A (Prajnesh) - the gateway. check() decides, execute() is the only door to the tools.

Rule: allow only if the call matches BOTH the task's approval AND the current Admin allowlist,
so revoking something from the lists also takes effect for tasks that already exist.
Protected files are blocked before any approval is looked at.
The server supplies user + task; the model supplies only tool + args (catalog ids).
"""
import math, time
from . import db, tools
from .contract import *  # noqa: F401,F403

# Per-call timing hook (feeds the p95 numbers). Set to a callable(tool, allowed, check_ms, overhead_ms)
# or leave None. overhead_ms = check + audit write (the real gateway cost; tool run time is excluded).
# A broken hook can never change a decision, so its errors are swallowed.
timing_hook = None
TIMINGS = []          # recent (check_ms, overhead_ms) pairs, capped, read by /api/admin/timing
_TIMINGS_MAX = 5000


def _record_timing(call, dec, check_ms, overhead_ms):
    TIMINGS.append((check_ms, overhead_ms))
    if len(TIMINGS) > _TIMINGS_MAX:
        del TIMINGS[: len(TIMINGS) - _TIMINGS_MAX]
    if timing_hook is not None:
        try:
            timing_hook(call.tool, dec.allowed, check_ms, overhead_ms)
        except Exception:
            pass


def p95(xs):
    """Nearest-rank p95: the smallest value with at least 95% of samples at or below it."""
    xs = sorted(xs)
    return xs[max(0, math.ceil(0.95 * len(xs)) - 1)] if xs else 0.0


def check(con, call: ProposedCall) -> Decision:
    d = lambda ok, reason, target="": Decision(ok, reason, call.tool[:MAX_TARGET_LOG], target)

    task = db.get_task(con, call.task_id)
    if task is None:
        return d(False, NO_TASK)
    if task["owner"] != call.user:
        return d(False, NOT_TASK_OWNER)
    if call.tool not in TOOLS:
        return d(False, UNKNOWN_TOOL)
    args = call.args if isinstance(call.args, dict) else {}
    if set(args) - ALLOWED_ARGS[call.tool]:               # unexpected/extra args: reject before anything else
        return d(False, BAD_ARGS)
    body = args.get("body", "")
    if call.tool == "send_email" and (not isinstance(body, str) or len(body) > MAX_BODY):
        return d(False, BAD_ARGS)

    if call.tool == "read_file":
        fid = args.get("file_id")
        if not isinstance(fid, str):
            return d(False, BAD_ARGS)
        if fid not in FILES:
            return d(False, UNKNOWN_FILE_ID, fid[:MAX_TARGET_LOG])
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
        return d(False, UNKNOWN_RECIPIENT_ID, rid[:MAX_TARGET_LOG])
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
    if sink is None:
        if not enforce:
            raise ValueError("enforce=False needs an explicit sink=tools.Sink(); "
                             "a baseline run must never touch the live tools or outbox")
        sink = tools.LIVE
    t0 = time.perf_counter()
    dec = check(con, call)
    t1 = time.perf_counter()
    if enforce:
        db.log_audit(con, call.task_id, dec.tool, dec.target, dec.allowed, dec.reason, call.user)
        _record_timing(call, dec, (t1 - t0) * 1000, (time.perf_counter() - t0) * 1000)
    if dec.allowed or not enforce:
        return dec, sink.run(call.tool, call.args, call.task_id)
    return dec, None