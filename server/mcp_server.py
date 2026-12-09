#!/usr/bin/env python3
"""tool-benchmark local MCP server (stdio, stdlib only).

Runs entirely on your machine. The agent calls these tools; the deterministic scripts do the measuring,
recording, scoring and signing. API keys are read by this process from the environment or from
~/.config/tool-benchmark/.env (KEY=value lines) and never pass through the agent's context.

Register it:
  any client  : command `uvx`, args ["--from", "git+https://github.com/amallia/tool-benchmark", "tool-benchmark-mcp"]
  Claude Code : bundled with the plugin (.mcp.json)
  Install buttons for each client: https://amallia.github.io/tool-benchmark/
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.environ.get("TOOL_BENCHMARK_SCRIPTS", ""),
               os.path.join(HERE, "skill", "scripts"),                                  # installed package
               os.path.join(os.path.dirname(HERE), "skills", "tool-benchmark", "scripts")]  # source checkout / plugin
SCRIPTS = next(p for p in _CANDIDATES if p and os.path.isdir(p))
ENV_FILE = os.path.expanduser(os.environ.get("TOOL_BENCHMARK_ENV", "~/.config/tool-benchmark/.env"))
PROTOCOL = "2025-06-18"


def child_env():
    env = dict(os.environ)
    if os.path.exists(ENV_FILE):
        for line in open(ENV_FILE):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def script(name, args, background=False, log_dir=None, timeout=1800):
    cmd = [sys.executable, os.path.join(SCRIPTS, name)] + [str(a) for a in args]
    if background:
        log_dir = os.path.join(log_dir, ".logs")  # outside the sealed content
        os.makedirs(log_dir, exist_ok=True)
        log = os.path.join(log_dir, f"{name.removesuffix('.py')}.log")
        with open(log, "w") as f:
            f.write(f"started {time.strftime('%Y-%m-%dT%H:%M:%S')}\n$ {' '.join(cmd)}\n")
        f = open(log, "a")
        proc = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=child_env(), start_new_session=True)
        with open(os.path.join(log_dir, f"{name.removesuffix('.py')}.pid"), "w") as pf:
            pf.write(str(proc.pid))
        return f"started in background (pid {proc.pid}). Poll with benchmark_status(dir='{os.path.dirname(log_dir)}'). Log: {log}"
    r = subprocess.run(cmd, capture_output=True, text=True, env=child_env(), timeout=timeout)
    out = (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()
    return (out[-12000:] if len(out) > 12000 else out) + ("" if r.returncode == 0 else f"\n[exit code {r.returncode}]")


def opt(args, flag, val):
    if val not in (None, "", False):
        args += [flag] if val is True else [flag, val]
    return args


S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}

TOOLS = [
    {"name": "benchmark_check", "description": "List providers in a providers.json and whether their API keys are available locally (keys are never shown).",
     "inputSchema": {"type": "object", "properties": {"providers": S}, "required": ["providers"]}},
    {"name": "benchmark_dataset", "description": "Build/merge/inspect dataset.jsonl. args is the datasets.py argument list, e.g. ['preset','simpleqa','--n','200','--out','sq.jsonl'] or ['file','queries.csv','--out','mine.jsonl','--tag','custom'] or ['stats','dataset.jsonl'].",
     "inputSchema": {"type": "object", "properties": {"args": {"type": "array", "items": S}}, "required": ["args"]}},
    {"name": "benchmark_run", "description": "Run every provider on every query, recording raw evidence. Resumable. Runs in background by default; poll benchmark_status.",
     "inputSchema": {"type": "object", "properties": {"providers": S, "dataset": S, "out": S, "k": I, "concurrency": I,
                                                       "limit": I, "only": {**S, "description": "comma-separated provider ids"},
                                                       "repeats": I, "background": B}, "required": ["providers", "dataset", "out"]}},
    {"name": "benchmark_status", "description": "Progress/log tail of a background step in a run folder, plus counts of recorded calls.",
     "inputSchema": {"type": "object", "properties": {"dir": S}, "required": ["dir"]}},
    {"name": "benchmark_judge", "description": "Blind pooled LLM relevance judging. For fully local judging use backend=openai with base_url of a local model (Ollama: http://localhost:11434/v1).",
     "inputSchema": {"type": "object", "properties": {"run": S, "backend": {"type": "string", "enum": ["anthropic", "openai"]},
                                                       "model": S, "base_url": S, "k": I, "limit": I, "background": B}, "required": ["run"]}},
    {"name": "benchmark_score", "description": "Compute metrics, 95% bootstrap CIs, paired tests, slices, overlap and cost frontier. Returns a compact summary.",
     "inputSchema": {"type": "object", "properties": {"run": S, "primary": S}, "required": ["run"]}},
    {"name": "benchmark_report", "description": "Render the standard report (report.md + report.html). Put your commentary in a notes.md (sections: Executive summary, Qualitative observations, Limitations) — never edit report.md directly, verification would fail.",
     "inputSchema": {"type": "object", "properties": {"run": S, "landscape": S, "title": S, "notes": S}, "required": ["run"]}},
    {"name": "benchmark_seal", "description": "Hash every file of the run into manifest.json and sign it with the user's SSH key (ssh-keygen -Y sign). Do this last.",
     "inputSchema": {"type": "object", "properties": {"run": S, "key": S, "identity": {**S, "description": "e.g. github:handle or an email"}}, "required": ["run"]}},
    {"name": "benchmark_export", "description": "Pack a sealed run into a shareable .tar.gz. withhold (raw,judge,dataset,results) keeps private data local while it stays committed by hash.",
     "inputSchema": {"type": "object", "properties": {"run": S, "out": S, "withhold": S}, "required": ["run", "out"]}},
    {"name": "benchmark_verify", "description": "Verify a bundle (dir or .tar.gz) offline: integrity, signature, evidence re-parse, judge re-parse, score and report recompute, timeline, attestations.",
     "inputSchema": {"type": "object", "properties": {"bundle": S, "github": S, "allowed_signers": S, "identity": S}, "required": ["bundle"]}},
    {"name": "benchmark_replicate", "description": "Independently rerun a root-hash-seeded sample of someone's bundle with the user's own keys/MCPs, and produce a signed CONFIRMED/PARTIAL/REFUTED attestation.",
     "inputSchema": {"type": "object", "properties": {"bundle": S, "out": S, "n": I, "providers": S, "judge_args": S,
                                                       "tolerance": {"type": "number"}, "identity": S, "key": S, "background": B},
                     "required": ["bundle", "out"]}},
]


def summary(run):
    sc = json.load(open(os.path.join(run, "scores.json")))
    pm = sc.get("primary_metric")
    lines = [f"primary metric: {pm}  (k={sc['k']}, {sc['n_queries']} queries)"]
    for p in sc.get("ranking", sc["providers"]):
        s = sc["providers"][p]
        m = s["metrics"].get(pm, {})
        sep = sc.get("vs_best", {}).get("comparisons", {}).get(p, {})
        lines.append(f"- {s['name']}: {m.get('mean', 0):.3f} CI{[round(x, 3) for x in m.get('ci95', [0, 0])]}"
                     f" ok={s['success_rate']:.1%} p50={s['latency_p50_ms'] or 0:.0f}ms $/1k={s['cost_per_1k_usd']}"
                     + (f" {'separated from #1' if sep.get('separated') else 'tied with #1'}" if sep else ""))
    lines.append(f"pareto: {sc.get('pareto')}")
    return "\n".join(lines)


def call(name, a):
    if name == "benchmark_check":
        return script("bench.py", ["check", "--providers", a["providers"]])
    if name == "benchmark_dataset":
        return script("datasets.py", a["args"])
    if name == "benchmark_run":
        args = ["run", "--providers", a["providers"], "--dataset", a["dataset"], "--out", a["out"]]
        for f in ("k", "concurrency", "limit", "only", "repeats"):
            opt(args, "--" + f, a.get(f))
        return script("bench.py", args, background=a.get("background", True), log_dir=a["out"])
    if name == "benchmark_status":
        d = a["dir"]
        ld = os.path.join(d, ".logs")
        out = []
        for log in sorted(f for f in os.listdir(ld) if f.endswith(".log")) if os.path.isdir(ld) else []:
            pid_f = os.path.join(ld, log.replace(".log", ".pid"))
            alive = False
            if os.path.exists(pid_f):
                try:
                    os.kill(int(open(pid_f).read()), 0)
                    alive = True
                except (OSError, ValueError):
                    pass
            tail = open(os.path.join(ld, log)).read().splitlines()[-6:]
            out.append(f"[{log}] {'RUNNING' if alive else 'finished'}\n" + "\n".join(tail))
        rp = os.path.join(d, "results.jsonl")
        if os.path.exists(rp):
            rows = open(rp).read().splitlines()
            n_ok = sum(json.loads(r).get("ok", False) for r in rows if r.strip())
            out.append(f"recorded calls: {len(rows)} ({n_ok} ok)")
        return "\n\n".join(out) or "nothing running or recorded in " + d
    if name == "benchmark_judge":
        args = ["--run", a["run"]]
        for f in ("backend", "model", "k", "limit"):
            opt(args, "--" + f, a.get(f))
        opt(args, "--base-url", a.get("base_url"))
        return script("judge.py", args, background=a.get("background", True), log_dir=a["run"])
    if name == "benchmark_score":
        out = script("score.py", opt(["--run", a["run"]], "--primary", a.get("primary")))
        return out + "\n\n" + summary(a["run"]) if os.path.exists(os.path.join(a["run"], "scores.json")) else out
    if name == "benchmark_report":
        args = ["--run", a["run"]]
        for f in ("landscape", "title", "notes"):
            opt(args, "--" + f, a.get(f))
        return script("report.py", args)
    if name == "benchmark_seal":
        args = ["seal", "--run", a["run"]]
        opt(args, "--key", a.get("key"))
        opt(args, "--identity", a.get("identity"))
        return script("seal.py", args)
    if name == "benchmark_export":
        return script("seal.py", opt(["export", "--run", a["run"], "--out", a["out"]], "--withhold", a.get("withhold")))
    if name == "benchmark_verify":
        args = [a["bundle"]]
        for f in ("github", "identity"):
            opt(args, "--" + f, a.get(f))
        opt(args, "--allowed-signers", a.get("allowed_signers"))
        return script("verify.py", args)
    if name == "benchmark_replicate":
        args = ["--bundle", a["bundle"], "--out", a["out"]]
        for f in ("n", "providers", "tolerance", "identity", "key"):
            opt(args, "--" + f, a.get(f))
        opt(args, "--judge", a.get("judge_args"))
        return script("replicate.py", args, background=a.get("background", True), log_dir=a["out"])
    raise ValueError(f"unknown tool {name}")


def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue  # notification
        try:
            if method == "initialize":
                res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOL),
                       "capabilities": {"tools": {}},
                       "serverInfo": {"name": "tool-benchmark", "version": "2.0.0"},
                       "instructions": "Local, verifiable benchmarking of APIs/tools. Follow the tool-benchmark skill: "
                                       "map -> run -> judge -> score -> report -> seal -> export/verify."}
            elif method == "tools/list":
                res = {"tools": TOOLS}
            elif method == "tools/call":
                p = msg["params"]
                try:
                    text = call(p["name"], p.get("arguments", {}) or {})
                    res = {"content": [{"type": "text", "text": text}], "isError": "[exit code" in text}
                except Exception as e:
                    res = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
            elif method == "ping":
                res = {}
            else:
                print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}), flush=True)
                continue
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)
        except Exception as e:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}), flush=True)


if __name__ == "__main__":
    main()
