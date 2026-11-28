"""Optional free local language model (Ollama). If it is not running, RegiTrace
falls back to a rule-based explanation, so the project works fully offline."""
import json
import os
import time
import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("REGITRACE_MODEL", "llama3.2")
MODE = os.environ.get("REGITRACE_LLM", "auto")  # auto | off
_cache = {"t": 0.0, "ok": False}


def available():
    if MODE == "off":
        return False
    if time.time() - _cache["t"] < 30:
        return _cache["ok"]
    try:
        urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=1).read()
        _cache.update(t=time.time(), ok=True)
    except Exception:
        _cache.update(t=time.time(), ok=False)
    return _cache["ok"]


def generate(prompt):
    """Return generated text, or None on any problem."""
    if not available():
        return None
    try:
        body = json.dumps({"model": MODEL, "prompt": prompt, "stream": False,
                           "options": {"temperature": 0.2}}).encode()
        req = urllib.request.Request(OLLAMA_URL + "/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        out = json.loads(urllib.request.urlopen(req, timeout=60).read())
        text = (out.get("response") or "").strip()
        return text or None
    except Exception:
        return None
