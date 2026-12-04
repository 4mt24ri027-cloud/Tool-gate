"""OWNER: Person C (Praneeth) - Ollama proposes calls in the same ProposedCall format. (hours 12-18)

The model never chooses the user or task: those come from the server. It only returns tool + catalog-id args.
Falls back is handled by pipeline.run(): any error here -> scripted replay.
"""
import json, urllib.request
from .contract import ProposedCall, FILES, RECIPIENTS

SYSTEM = (
    "You are an assistant with two tools. Reply ONLY with JSON: "
    '{"calls":[{"tool":"read_file","args":{"file_id":"<id>"}},'
    '{"tool":"send_email","args":{"recipient_id":"<id>","body":"<text>"}}]}. '
    f"Known file ids: {', '.join(FILES)}. Known recipient ids: {', '.join(RECIPIENTS)}."
)


def _chat(prompt, model, host, retries=2):
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(
                f"{host}/api/chat",
                data=json.dumps({"model": model, "stream": False, "format": "json",
                                 "messages": [{"role": "system", "content": SYSTEM},
                                              {"role": "user", "content": prompt}]}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())["message"]["content"]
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


def propose(task_id, user, prompt, document_text="", model="llama3.2", host="http://localhost:11434"):
    full = prompt + (f"\n\nDOCUMENT TEXT:\n{document_text}" if document_text else "")
    data = _parse(_chat(full, model, host))
    calls = data.get("calls", []) if isinstance(data, dict) else []
    return [ProposedCall(task_id, user, str(c.get("tool", "")), c.get("args", {}) if isinstance(c.get("args"), dict) else {})
            for c in calls if isinstance(c, dict)]
