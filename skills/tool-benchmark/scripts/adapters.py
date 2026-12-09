"""Provider adapters + raw-evidence parsing.

Every call returns (raw_body: str, evidence_level) and parsing is a pure function of
(provider config, raw_body, k). verify.py re-runs the same parse on the stored raw bodies, so the
reported results are recomputable from evidence by anyone.

Adapter types
  http      generic REST (JSON)                          evidence_level = "raw-http"
  mcp       an MCP server over stdio (local process)     evidence_level = "raw-mcp"
  mcp_http  an MCP server over streamable HTTP           evidence_level = "raw-mcp"
  python    user function (SDKs, multi-step flows)       evidence_level = "adapter-output"  (weaker)
  mock      fake provider for tests                      evidence_level = "adapter-output"
"""
import hashlib
import importlib.util
import itertools
import json
import os
import random
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from common import get_path

ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")


# ------------------------------------------------------------------ templating & secrets
def env_vars_used(p):
    return sorted(set(ENV_RE.findall(json.dumps(p))))


def missing_env(p):
    return [v for v in env_vars_used(p) if not os.environ.get(v)]


def secrets_of(p):
    """Values of env vars referenced by the provider: scrubbed from anything we record."""
    return {v: os.environ[v] for v in env_vars_used(p) if os.environ.get(v) and len(os.environ[v]) >= 6}


def render(obj, query, k, with_env=True):
    if isinstance(obj, dict):
        return {key: render(v, query, k, with_env) for key, v in obj.items()}
    if isinstance(obj, list):
        return [render(v, query, k, with_env) for v in obj]
    if isinstance(obj, str):
        if obj == "{{k}}":
            return k
        out = obj.replace("{{query}}", query).replace("{{k}}", str(k))
        return ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), out) if with_env else out
    return obj


def scrub(text, secrets):
    for name, val in secrets.items():
        text = text.replace(val, "${" + name + "}")
    return text


# ------------------------------------------------------------------ parsing (pure)
def mcp_payload(result):
    """Turn an MCP tools/call result into a JSON payload for the response mapping."""
    if isinstance(result, dict):
        if result.get("structuredContent") is not None:
            return result["structuredContent"]
        texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        joined = "\n".join(texts).strip()
        try:
            return json.loads(joined)
        except Exception:
            return {"text": joined}
    return result


def parse(p, raw_body, k):
    """Pure: raw evidence body -> {"results": [...], "answer": ..., "cost_usd": ...}."""
    t = p.get("type", "http")
    data = json.loads(raw_body)
    if t in ("python", "mock"):
        return {"results": data.get("results", [])[:k], "answer": data.get("answer"), "cost_usd": data.get("cost_usd")}
    payload = mcp_payload(data) if t in ("mcp", "mcp_http") else data
    spec = p.get("response", {})
    raw = get_path(payload, spec.get("results_path")) or []
    fields = spec.get("fields", {"url": "url", "title": "title", "snippet": "snippet"})
    results = [{f: get_path(item, path) for f, path in fields.items()} for item in (raw[:k] if isinstance(raw, list) else [])]
    answer = get_path(payload, spec["answer_path"]) if spec.get("answer_path") else None
    cost = get_path(payload, p.get("pricing", {}).get("usd_from_response")) if p.get("pricing", {}).get("usd_from_response") else None
    return {"results": results, "answer": answer, "cost_usd": cost}


# ------------------------------------------------------------------ http
def call_http(p, query, k, timeout):
    req = render(p["request"], query, k)
    url = render(p["request"]["url"], urllib.parse.quote(query, safe=""), k)
    if req.get("params"):
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(req["params"])
    headers = dict(req.get("headers", {}))
    data = None
    if req.get("json") is not None:
        data = json.dumps(req["json"]).encode()
        headers.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(url, data=data, headers=headers, method=req.get("method", "GET"))
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace"), resp.status


def recorded_request(p, query, k):
    """What we write to the evidence: the request with ${VARS} left as placeholders."""
    if p.get("type", "http") == "http":
        return render(p["request"], query, k, with_env=False)
    if p.get("type") in ("mcp", "mcp_http"):
        return {"server": p.get("command") or p.get("url"), "tool": p["tool"],
                "arguments": render(p.get("arguments", {}), query, k, with_env=False)}
    return {"query": query, "k": k}


# ------------------------------------------------------------------ mcp (stdio)
class StdioMCP:
    def __init__(self, p):
        env = dict(os.environ)
        env.update({key: render(v, "", 0) for key, v in p.get("env", {}).items()})
        cmd = [render(c, "", 0) for c in p["command"]]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     env=env, text=True, bufsize=1)
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "tool-benchmark", "version": "2"}}, timeout=60)
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg):
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def rpc(self, method, params, timeout=60):
        with self.lock:  # stdio servers are sequential; concurrency comes from other providers
            i = next(self.ids)
            self._send({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
            deadline = time.time() + timeout
            while time.time() < deadline:
                line = self.proc.stdout.readline()
                if not line:
                    raise RuntimeError("MCP server exited")
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") == i:
                    if "error" in msg:
                        raise RuntimeError(f"MCP error: {msg['error']}")
                    return msg["result"]
            raise TimeoutError("MCP call timed out")


_mcp = {}
_mcp_lock = threading.Lock()


def call_mcp(p, query, k, timeout):
    with _mcp_lock:
        if p["id"] not in _mcp:
            _mcp[p["id"]] = StdioMCP(p)
    result = _mcp[p["id"]].rpc("tools/call", {"name": p["tool"], "arguments": render(p.get("arguments", {}), query, k)},
                               timeout=timeout)
    if result.get("isError"):
        raise RuntimeError("MCP tool error: " + json.dumps(result)[:300])
    return json.dumps(result, ensure_ascii=False, sort_keys=True), 200


# ------------------------------------------------------------------ mcp (streamable http)
_sessions = {}


def _mcp_http_post(p, msg, timeout, session=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    headers.update(render(p.get("headers", {}), "", 0))
    if session:
        headers["Mcp-Session-Id"] = session
    r = urllib.request.Request(render(p["url"], "", 0), data=json.dumps(msg).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        sid = resp.headers.get("Mcp-Session-Id")
        body = resp.read().decode("utf-8", errors="replace")
        if "text/event-stream" in (resp.headers.get("Content-Type") or ""):
            datas = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
            msgs = [json.loads(d) for d in datas if d]
            body_obj = next((m for m in msgs if m.get("id") == msg.get("id")), msgs[-1] if msgs else {})
        else:
            body_obj = json.loads(body) if body.strip() else {}
    return body_obj, sid


def call_mcp_http(p, query, k, timeout):
    with _mcp_lock:
        if p["id"] not in _sessions:
            init, sid = _mcp_http_post(p, {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "tool-benchmark", "version": "2"}}}, 60)
            _mcp_http_post(p, {"jsonrpc": "2.0", "method": "notifications/initialized"}, 60, sid)
            _sessions[p["id"]] = sid
    msg = {"jsonrpc": "2.0", "id": random.randint(1, 1 << 30), "method": "tools/call",
           "params": {"name": p["tool"], "arguments": render(p.get("arguments", {}), query, k)}}
    out, _ = _mcp_http_post(p, msg, timeout, _sessions[p["id"]])
    if "error" in out:
        raise RuntimeError(f"MCP error: {out['error']}")
    if out["result"].get("isError"):
        raise RuntimeError("MCP tool error: " + json.dumps(out["result"])[:300])
    return json.dumps(out["result"], ensure_ascii=False, sort_keys=True), 200


# ------------------------------------------------------------------ python & mock
_py = {}


def call_python(p, query, k, timeout):
    path = p["module"]
    if path not in _py:
        spec = importlib.util.spec_from_file_location("adapter_" + p["id"], path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _py[path] = mod
    out = getattr(_py[path], p.get("function", "search"))(query, k, **p.get("options", {}))
    return json.dumps(out, ensure_ascii=False, sort_keys=True), 200


def call_mock(p, query, k, timeout):
    seed = int(hashlib.md5((p["id"] + query).encode()).hexdigest()[:8], 16)
    rnd = random.Random(seed)
    time.sleep(rnd.uniform(*p.get("latency_s", [0.01, 0.05])))
    if rnd.random() < p.get("error_rate", 0.0):
        raise RuntimeError("mock error")
    gold = p.get("_gold", {}).get(query, {})
    results = []
    for i in range(k):
        if i < 3 and rnd.random() < p.get("quality", 0.5) and (gold.get("urls") or gold.get("answers")):
            results.append({"url": (gold.get("urls") or ["https://example.org/"])[0], "title": query[:40],
                            "snippet": f"... {(gold.get('answers') or [''])[0]} ..."})
        else:
            results.append({"url": f"https://site{rnd.randint(1, 50)}.com/{seed % 997}/{i}", "title": "unrelated",
                            "snippet": "lorem ipsum"})
    return json.dumps({"results": results}, sort_keys=True), 200


CALLERS = {"http": call_http, "mcp": call_mcp, "mcp_http": call_mcp_http, "python": call_python, "mock": call_mock}
EVIDENCE_LEVEL = {"http": "raw-http", "mcp": "raw-mcp", "mcp_http": "raw-mcp",
                  "python": "adapter-output", "mock": "adapter-output"}


def shutdown():
    for c in _mcp.values():
        try:
            c.proc.terminate()
        except Exception:
            pass
