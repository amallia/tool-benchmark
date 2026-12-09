#!/usr/bin/env python3
"""Verify every bundle listed in registry/bundles/*.json and build site/data/registry.json.

Used by CI on every pull request (only entries that verify can be merged) and by the Pages
deploy (the public leaderboard only shows what verifies at build time). Nothing is computed
"in the cloud" beyond what anyone can run locally: `python3 tools/build_registry.py`.

usage: build_registry.py [--only registry/bundles/x.json ...] [--out site/data/registry.json] [--strict]
"""
import argparse
import glob
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "tool-benchmark", "scripts")
REQUIRED = ("title", "category", "author", "bundle_url", "bundle_sha256", "root")


def fetch(url, dest):
    if url.startswith(("http://", "https://")):
        req = urllib.request.Request(url, headers={"User-Agent": "tool-benchmark-registry"})
        with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
            f.write(r.read())
    else:  # local path (tests, or bundles committed next to the entry)
        path = url.removeprefix("file://")
        with open(path if os.path.isabs(path) else os.path.join(ROOT, path), "rb") as s, open(dest, "wb") as f:
            f.write(s.read())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def check_entry(path):
    e = json.load(open(path))
    missing = [k for k in REQUIRED if not e.get(k)]
    if missing:
        return e, {"verdict": "INVALID", "error": f"missing fields: {missing}"}
    tmp = tempfile.mkdtemp(prefix="tb-reg-")
    tgz = os.path.join(tmp, "bundle.tar.gz")
    try:
        fetch(e["bundle_url"], tgz)
    except Exception as ex:
        return e, {"verdict": "UNREACHABLE", "error": str(ex)[:200]}
    if sha256(tgz) != e["bundle_sha256"]:
        return e, {"verdict": "INVALID", "error": "bundle_sha256 does not match the downloaded file"}
    vjson = os.path.join(tmp, "verify.json")
    cmd = [sys.executable, os.path.join(SCRIPTS, "verify.py"), tgz, "--json", vjson]
    gh = (e.get("author") or {}).get("github")
    if gh:
        cmd += ["--github", gh]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if not os.path.exists(vjson):
        return e, {"verdict": "INVALID", "error": (out.stdout + out.stderr)[-300:]}
    v = json.load(open(vjson))
    if v["root"] != e["root"]:
        return e, {"verdict": "INVALID", "error": "root in entry does not match the bundle manifest"}
    # pull display data from the (now verified) bundle itself, never from the entry
    with tarfile.open(tgz) as t:
        names = t.getnames()
        def read(suffix):
            n = next((x for x in names if x.endswith("/" + suffix) or x == suffix), None)
            return json.load(t.extractfile(n)) if n else None
        manifest, scores = read("manifest.json"), read("scores.json")
        atts = [json.load(t.extractfile(n)) for n in names if "/attestations/" in n and n.endswith(".json")]
    summary = None
    if scores:
        pm = scores.get("primary_metric")
        summary = {"primary_metric": pm, "k": scores.get("k"), "n_queries": scores.get("n_queries"),
                   "providers": [{"id": p, "name": scores["providers"][p]["name"],
                                  "score": scores["providers"][p]["metrics"].get(pm, {}).get("mean"),
                                  "ci95": scores["providers"][p]["metrics"].get(pm, {}).get("ci95"),
                                  "p50_ms": scores["providers"][p].get("latency_p50_ms"),
                                  "cost_per_1k_usd": scores["providers"][p].get("cost_per_1k_usd"),
                                  "evidence_level": (manifest.get("evidence_levels") or {}).get(p)}
                                 for p in scores.get("ranking", [])]}
    return e, {"verdict": v["verdict"], "checks": {k: c["status"] for k, c in v["checks"].items()},
               "sealed_at": manifest.get("sealed_at"), "tool_version": manifest.get("tool_version"),
               "signer_fingerprint": (manifest.get("signer") or {}).get("fingerprint"),
               "withheld": len(v.get("withheld", [])), "summary": summary,
               "attestations": [{"verdict": a.get("verdict"), "by": (a.get("replicator") or {}).get("identity"),
                                 "at": a.get("replicated_at"), "n": a.get("n_queries")} for a in atts]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "data", "registry.json"))
    ap.add_argument("--strict", action="store_true", help="exit 1 if any entry fails (CI on pull requests)")
    a = ap.parse_args()
    paths = a.only or sorted(glob.glob(os.path.join(ROOT, "registry", "bundles", "*.json")))
    entries, bad = [], []
    for p in paths:
        e, r = check_entry(p)
        signed = r.get("checks", {}).get("authorship") == "PASS" or os.environ.get("TB_REGISTRY_ALLOW_UNSIGNED") == "1"
        ok = r["verdict"] in ("VERIFIED", "PARTIALLY VERIFIED") and signed
        if r["verdict"] in ("VERIFIED", "PARTIALLY VERIFIED") and not signed:
            r = {**r, "error": "signature must verify against the author's GitHub SSH keys"}
        print(f"{'✔' if ok else '✘'} {os.path.basename(p)}: {r['verdict']} {r.get('error', '')}")
        if not ok:
            bad.append(p)
            continue
        entries.append({"id": os.path.basename(p)[:-5], **{k: e.get(k) for k in
                        ("title", "category", "author", "bundle_url", "bundle_sha256", "root", "report_url",
                         "description", "disclosure", "tags")}, "verification": r})
    entries.sort(key=lambda x: x["verification"].get("sealed_at") or "", reverse=True)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump({"generated_by": "tools/build_registry.py", "bundles": entries}, f, indent=2)
    print(f"wrote {a.out} ({len(entries)} verified, {len(bad)} rejected)")
    if a.strict and bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
