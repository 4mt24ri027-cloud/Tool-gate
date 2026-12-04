"""OWNER: Rakshan. Gateway overhead (NOT Ollama latency). Run: python3 scripts/benchmark.py
Reports two numbers: policy-check latency, and check + audit write (the real per-call overhead), on a file-backed SQLite DB."""
import sys, os, time, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import db, gateway
from app.contract import ProposedCall

N = 2000
fd, path = tempfile.mkstemp(suffix=".db"); os.close(fd)
con = db.connect(path); db.seed(con)
tid = db.create_task(con, "alice", "client_feedback", "colleague")
call = ProposedCall(tid, "alice", "read_file", {"file_id": "client_feedback"})


def p95(xs):
    xs = sorted(xs); return xs[int(0.95 * len(xs)) - 1]


check_ms, full_ms = [], []
for _ in range(N):
    t = time.perf_counter(); dec = gateway.check(con, call); a = time.perf_counter()
    db.log_audit(con, tid, call.tool, dec.target, dec.allowed, dec.reason); b = time.perf_counter()
    check_ms.append((a - t) * 1000); full_ms.append((b - t) * 1000)
con.close(); os.remove(path)
print(f"n={N}")
print(f"p95 policy-check latency:        {p95(check_ms):.3f} ms")
print(f"p95 check + audit write latency: {p95(full_ms):.3f} ms   (target < 50 ms)")
