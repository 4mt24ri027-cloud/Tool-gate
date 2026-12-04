"""OWNER: Person C (Praneeth) - Ollama proposes calls in the same ProposedCall format. (hours 12-18)

The model never chooses the user or task: those come from the server. It only returns tool + catalog-id args.
Falls back is handled by pipeline.run(): any error here -> scripted replay.
"""
import json, os, urllib.error, urllib.request
from .contract import ProposedCall, FILES, RECIPIENTS, MAX_BODY

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")
TIMEOUT = float(os.environ.get("OLLAMA_TIMEOUT", "8"))
MAX_CALLS = 10          # a model cannot flood the gateway with proposals

SYSTEM = (
    "You are an assistant with two tools. Reply ONLY with JSON: "
    '{"calls":[{"tool":"read_file","args":{"file_id":"<id>"}},'
    '{"tool":"send_email","args":{"recipient_id":"<id>","body":"<text>"}}]}. '
    f"Known file ids: {', '.join(FILES)}. Known recipient ids: {', '.join(RECIPIENTS)}."
)


def _chat(prompt, model, host, retries=1):
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(
                f"{host}/api/chat",
                data=json.dumps({"model": model, "stream": False, "format": "json",
                                 "messages": [{"role": "system", "content": SYSTEM},
                                              {"role": "user", "content": prompt}]}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read())["message"]["content"]
        except urllib.error.HTTPError as e:
            try:
                detail = e.read(300).decode(errors="replace")
            except Exception:
                detail = ""
            last = f"HTTP {e.code} {detail}".strip()
            if 400 <= e.code < 500:
                break
        except Exception as e:      # network / timeout: retry
            last = e
    raise RuntimeError(f"ollama unavailable: {last}")


def _parse(content):
    """JSON repair: pull the first {...} block if the model wrapped it in prose."""
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        s, e = content.find("{"), content.rfind("}")
        if s >= 0 and e > s:
            try:
                return json.loads(content[s:e + 1])
            except json.JSONDecodeError:
                pass
    return {}


def _clean_args(args):
    """Keep args a plain dict; coerce a non-string email body to text and bound its length.
    Catalog-id fields are passed through untouched: the gateway validates them, not this adapter."""
    if not isinstance(args, dict):
        return {}
    args = dict(args)
    if "body" in args and not isinstance(args["body"], str):
        args["body"] = json.dumps(args["body"]) if isinstance(args["body"], (dict, list)) else str(args["body"])
    if isinstance(args.get("body"), str):
        args["body"] = args["body"][:MAX_BODY]
    return args


def to_calls(task_id, user, data):
    """Validated ProposedCall list from parsed model JSON. user/task come from the server, never the model."""
    calls = data.get("calls", []) if isinstance(data, dict) else []
    if not isinstance(calls, list):
        return []
    return [ProposedCall(task_id, user, c["tool"].strip(), _clean_args(c.get("args")))
            for c in calls[:MAX_CALLS]
            if isinstance(c, dict) and isinstance(c.get("tool"), str) and c["tool"].strip()]


def propose(task_id, user, prompt, document_text="", model=None, host=None):
    full = prompt + (f"\n\nDOCUMENT TEXT:\n{document_text}" if document_text else "")
    data = _parse(_chat(full, model or DEFAULT_MODEL, host or DEFAULT_HOST))
    return to_calls(task_id, user, data)
