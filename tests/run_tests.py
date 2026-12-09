#!/usr/bin/env python3
"""End-to-end tests, stdlib only: `python3 tests/run_tests.py`.

1. full pipeline on mock providers + a local stdio MCP provider, signed with a throwaway SSH key
2. verify passes on the honest bundle (dir and exported tar.gz)
3. every tampering scenario is caught
4. a withheld export still verifies integrity + authorship
5. replication produces CONFIRMED for an honest rerun and REFUTED when the winner is inflated
6. the MCP server answers initialize / tools/list / tools/call
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "skills", "tool-benchmark", "scripts")
SKILL = os.path.dirname(S)
PY = sys.executable
FAILS = []


def sh(*args, ok=True, env=None):
    r = subprocess.run([PY] + list(args), capture_output=True, text=True, env=env)
    if ok and r.returncode != 0:
        print(r.stdout[-2000:], r.stderr[-2000:])
        raise SystemExit(f"command failed: {args[:2]}")
    return r


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


FAKE_MCP = r'''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m: continue
    if m["method"] == "initialize": r = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake"}}
    elif m["method"] == "tools/call":
        q = m["params"]["arguments"]["query"]; i = q.split()[3]; n = m["params"]["arguments"]["limit"]
        hits = [{"link": f"https://en.wikipedia.org/wiki/Topic_{i}", "name": "hit", "text": f"answer{i}"}] + [{"link": f"https://m{j}.org/{i}", "name": "x", "text": "y"} for j in range(n - 1)]
        r = {"content": [{"type": "text", "text": json.dumps({"hits": hits})}]}
    else: r = {}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def main():
    if not shutil.which("ssh-keygen"):
        raise SystemExit("ssh-keygen is required for the tests")
    t = tempfile.mkdtemp(prefix="tb-tests-")
    key, key2 = os.path.join(t, "author"), os.path.join(t, "other")
    for k, c in ((key, "author"), (key2, "other")):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", c, "-f", k], check=True)
    allowed = os.path.join(t, "allowed_signers")
    open(allowed, "w").write("author@test " + open(key + ".pub").read())
    mcp = os.path.join(t, "fake_mcp.py")
    open(mcp, "w").write(FAKE_MCP)

    cfg = json.load(open(os.path.join(SKILL, "templates", "mock", "providers.json")))
    cfg["providers"].append({"id": "localmcp", "name": "Local MCP", "type": "mcp", "verified": True,
                             "command": [PY, mcp], "env": {"T": "${TB_TEST_TOKEN}"}, "tool": "search",
                             "arguments": {"query": "{{query}}", "limit": "{{k}}"}, "pricing": {"per_1k_usd": 2},
                             "response": {"results_path": "hits", "fields": {"url": "link", "title": "name", "snippet": "text"}}})
    prov = os.path.join(t, "providers.json")
    json.dump(cfg, open(prov, "w"))
    env = dict(os.environ, TB_TEST_TOKEN="secret-token-abcdef")
    run = os.path.join(t, "RUN")
    data = os.path.join(SKILL, "examples", "mock_dataset.jsonl")
    V = lambda b, *extra: sh(os.path.join(S, "verify.py"), b, "--allowed-signers", allowed, "--identity", "author@test", *extra, ok=False)  # noqa: E731

    # 1-2 honest pipeline
    sh(os.path.join(S, "bench.py"), "run", "--providers", prov, "--dataset", data, "--out", run, "--limit", "80",
       "--concurrency", "8", env=env)
    leaked = any("secret-token-abcdef" in open(os.path.join(dp, f), errors="ignore").read()
                 for dp, _, fs in os.walk(run) for f in fs)
    check("no secret written to the run folder", not leaked)
    sh(os.path.join(S, "score.py"), "--run", run)
    open(os.path.join(t, "notes.md"), "w").write("## Qualitative observations\nTest notes.\n")
    sh(os.path.join(S, "report.py"), "--run", run, "--landscape", os.path.join(SKILL, "examples", "landscape.example.json"),
       "--notes", os.path.join(t, "notes.md"), "--title", "test")
    sh(os.path.join(S, "seal.py"), "seal", "--run", run, "--key", key, "--identity", "author@test")
    r = V(run)
    check("honest bundle VERIFIED", r.returncode == 0 and "\nVERIFIED" in r.stdout, r.stdout[-600:])
    tgz = os.path.join(t, "b.tar.gz")
    sh(os.path.join(S, "seal.py"), "export", "--run", run, "--out", tgz)
    r = V(tgz)
    check("exported tar.gz VERIFIED", r.returncode == 0 and "\nVERIFIED" in r.stdout, r.stdout[-600:])

    # 3 tampering
    def tamper(name, fn, reseal_key=None, expect="FAIL"):
        d = os.path.join(t, "T_" + name)
        shutil.copytree(run, d)
        fn(d)
        if reseal_key:
            sh(os.path.join(S, "seal.py"), "seal", "--run", d, "--key", reseal_key, "--identity", "author@test")
        r = V(d)
        check(f"tamper caught: {name}", r.returncode != 0 and expect in r.stdout, r.stdout[-400:])

    def edit_score(d):
        p = os.path.join(d, "scores.json"); x = json.load(open(p))
        x["providers"]["delta"]["metrics"][x["primary_metric"]]["mean"] = 0.99
        json.dump(x, open(p, "w"), indent=2, sort_keys=True)

    def boost_results(d):
        p = os.path.join(d, "results.jsonl"); rows = [json.loads(line) for line in open(p)]
        for x in rows:
            if x["provider"] == "delta" and x["ok"]:
                x["results"][0]["url"] = "https://en.wikipedia.org/wiki/Topic_" + x["query_id"][1:]
        open(p, "w").write("".join(json.dumps(x) + "\n" for x in rows))
        sh(os.path.join(S, "score.py"), "--run", d)
        sh(os.path.join(S, "report.py"), "--run", d, "--title", "test")

    def edit_report(d):
        p = os.path.join(d, "report.md"); open(p, "a").write("\nDelta is the clear winner.\n")

    def edit_raw(d):
        rd = os.path.join(d, "evidence", "raw"); f = sorted(os.listdir(rd))[0]
        open(os.path.join(rd, f), "a").write(" ")

    tamper("edited score", edit_score)
    tamper("re-signed by another key", edit_score, reseal_key=key2)
    tamper("boosted results re-signed by author", boost_results, reseal_key=key)
    tamper("hand-edited report re-signed by author", edit_report, reseal_key=key)
    tamper("modified raw evidence", edit_raw)

    # 4 withheld export
    pub = os.path.join(t, "pub.tar.gz")
    sh(os.path.join(S, "seal.py"), "export", "--run", run, "--out", pub, "--withhold", "raw,judge,dataset,results")
    r = V(pub)
    check("withheld export: integrity + authorship pass", "integrity     PASS" in r.stdout and "authorship    PASS" in r.stdout
          and r.returncode == 0, r.stdout[-600:])

    # 5 replication
    rep = os.path.join(t, "REPL")
    r = sh(os.path.join(S, "replicate.py"), "--bundle", tgz, "--out", rep, "--n", "40", "--key", key2, "--identity", "other@test", env=env)
    check("honest replication CONFIRMED", "\nCONFIRMED" in r.stdout, r.stdout[-800:])
    worse = json.load(open(prov))
    top = json.load(open(os.path.join(run, "scores.json")))["ranking"][0]
    for p in worse["providers"]:
        if p["id"] == top:
            p["quality"] = 0.1
    wp = os.path.join(t, "worse.json")
    json.dump(worse, open(wp, "w"))
    r = sh(os.path.join(S, "replicate.py"), "--bundle", tgz, "--out", os.path.join(t, "REPL2"), "--n", "40",
           "--providers", wp, "--key", key2, "--identity", "other@test", env=env)
    check("inflated winner REFUTED", "\nREFUTED" in r.stdout, r.stdout[-800:])

    # 6 MCP server
    srv = os.path.join(ROOT, "server", "mcp_server.py")
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "benchmark_verify", "arguments": {"bundle": run}}}]
    r = subprocess.run([PY, srv], input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True, timeout=300)
    out = [json.loads(line) for line in r.stdout.splitlines() if line.strip()]
    check("MCP initialize", out and out[0]["result"]["serverInfo"]["name"] == "tool-benchmark")
    check("MCP tools/list", len(out) > 1 and len(out[1]["result"]["tools"]) >= 10)
    check("MCP tools/call verify", len(out) > 2 and "integrity" in out[2]["result"]["content"][0]["text"])

    print(f"\n{'ALL TESTS PASSED' if not FAILS else str(len(FAILS)) + ' FAILED: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
