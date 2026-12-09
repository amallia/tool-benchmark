#!/usr/bin/env python3
"""Verify a benchmark bundle offline. Nothing is uploaded anywhere.

usage:
  verify.py BUNDLE_DIR_OR_TAR [--github HANDLE | --allowed-signers FILE --identity ID | --trust-embedded-key]
            [--json out.json]

Checks, in order (each PASS / FAIL / SKIP):
  1 integrity      every present file matches its SHA-256 in manifest.json; the root recomputes
  2 authorship     manifest.json.sig verifies against a key YOU trust (GitHub keys, allowed_signers)
  3 evidence       every result row re-parses identically from its raw response body
  4 judge          every LLM grade re-parses identically from the stored judge reply
  5 scores         scores.json recomputes exactly from results + judgments + dataset
  6 report         report.md re-renders identically from scores + frozen inputs
  7 timeline       call timestamps fall inside the recorded sessions, before sealing
  8 attestations   signed replications in attestations/ refer to this root (signatures checked if keys given)
  (+ tool: whether you run the same tool code that produced the bundle)
Withheld files (export --withhold) are reported as such; checks that need them are SKIPPED, not passed.
"""
import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from adapters import parse  # noqa: E402
from common import load_json, read_jsonl  # noqa: E402
from trust import (code_hash, compute_root, github_keys, have_ssh_keygen, load_allowed_signers, sha256_file,  # noqa: E402
                   verify_sig)


def open_bundle(path):
    if os.path.isdir(path):
        return path
    tmp = tempfile.mkdtemp(prefix="tb-verify-")
    with tarfile.open(path) as t:
        try:
            t.extractall(tmp, filter="data")
        except TypeError:  # Python < 3.12 without the tarfile filter backport
            for mem in t.getmembers():
                if mem.name.startswith("/") or ".." in mem.name.split("/") or mem.issym() or mem.islnk():
                    raise SystemExit(f"unsafe path in bundle: {mem.name}")
            t.extractall(tmp)
    subs = [os.path.join(tmp, d) for d in os.listdir(tmp)]
    return subs[0] if len(subs) == 1 and os.path.isdir(subs[0]) else tmp


def approx_equal(a, b, tol=1e-9):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(approx_equal(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(approx_equal(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) <= tol
        except (TypeError, ValueError):
            return False
    return a == b


def diff_paths(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                yield f"{path}.{k} missing on one side"
            else:
                yield from diff_paths(a[k], b[k], f"{path}.{k}")
    elif not approx_equal(a, b):
        yield f"{path}: sealed={json.dumps(a)[:80]} recomputed={json.dumps(b)[:80]}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("--github", help="GitHub handle whose published SSH keys must have signed the bundle")
    ap.add_argument("--allowed-signers")
    ap.add_argument("--identity")
    ap.add_argument("--trust-embedded-key", action="store_true",
                    help="accept the key embedded in the manifest (proves consistency, NOT who the author is)")
    ap.add_argument("--json")
    a = ap.parse_args()
    run = open_bundle(a.bundle)
    checks = {}

    def put(name, status, detail=""):
        checks[name] = {"status": status, "detail": detail}
        mark = {"PASS": "✔", "FAIL": "✘", "SKIP": "–", "WARN": "!"}[status]
        print(f"  {mark} {name:<13} {status:<4} {detail}")

    mpath = os.path.join(run, "manifest.json")
    if not os.path.exists(mpath):
        sys.exit("no manifest.json: this run was never sealed (seal.py seal)")
    m = load_json(mpath)
    print(f"bundle {run}\nroot   {m['root']}\nsealed {m['sealed_at']} by {(m.get('signer') or {}).get('identity', 'UNSIGNED')}\n")

    # 0 tool version: the verifier should run the same scoring code that produced the bundle
    mine, theirs = code_hash(), m.get("tool_code_sha256")
    if theirs and mine != theirs:
        put("tool", "WARN", f"bundle made with tool v{m.get('tool_version')} code {theirs[:12]}, you run {mine[:12]}: "
            "recompute checks may differ; install the matching release to be sure")
    else:
        put("tool", "PASS" if theirs else "SKIP", f"same code as the author (v{m.get('tool_version')}, {mine[:12]})" if theirs
            else "bundle predates code fingerprints")

    # 1 integrity
    present, withheld, bad = [], [], []
    for f in m["files"]:
        p = os.path.join(run, f["path"])
        if not os.path.exists(p):
            withheld.append(f["path"])
        elif sha256_file(p) != f["sha256"]:
            bad.append(f["path"])
        else:
            present.append(f["path"])
    listed = {f["path"] for f in m["files"]}
    from trust import list_files
    extra = [x for x in list_files(run) if x not in listed]
    root_ok = compute_root(m["files"]) == m["root"]
    if bad or not root_ok or extra:
        put("integrity", "FAIL", f"{len(bad)} modified, root_ok={root_ok}, {len(extra)} unlisted files "
            + ", ".join((bad + extra)[:5]))
    else:
        put("integrity", "PASS", f"{len(present)} files match" + (f", {len(withheld)} withheld (committed by hash)" if withheld else ""))

    # 2 authorship
    sig = mpath + ".sig"
    signer = m.get("signer")
    if not signer or not os.path.exists(sig):
        put("authorship", "FAIL" if signer else "WARN", "no signature" if not signer else "signature file missing")
    elif not have_ssh_keygen():
        put("authorship", "SKIP", "ssh-keygen not installed")
    else:
        keys, ident, how = None, a.identity or signer.get("identity", "author"), None
        if a.github:
            keys, ident, how = github_keys(a.github), f"github:{a.github}", f"keys published at github.com/{a.github}.keys"
        elif a.allowed_signers:
            allowed = load_allowed_signers(a.allowed_signers)
            keys = allowed.get(ident) or [k for v in allowed.values() for k in v]
            how = f"allowed_signers {a.allowed_signers}"
        elif a.trust_embedded_key:
            keys, how = [signer["public_key"]], "embedded key only (proves consistency, not identity)"
        if keys is None:
            put("authorship", "SKIP", f"signed by {signer['fingerprint']} ({signer['identity']}); pass --github or "
                "--allowed-signers to check it against a key you trust")
        else:
            ok, msg = verify_sig(mpath, ident, keys)
            put("authorship", ("PASS" if not a.trust_embedded_key else "WARN") if ok else "FAIL",
                (f"{signer['fingerprint']} via {how}" if ok else msg[:200]))

    # 3 evidence re-parse
    have = lambda rel: os.path.exists(os.path.join(run, rel))  # noqa: E731
    results = read_jsonl(os.path.join(run, "results.jsonl")) if have("results.jsonl") else None
    k = (m.get("run") or {}).get("k", 10)
    if results is None or not have("providers.json"):
        put("evidence", "SKIP", "results or providers withheld")
    else:
        provs = {p["id"]: p for p in load_json(os.path.join(run, "providers.json"))["providers"]}
        n_ok = n_missing = 0
        mism = []
        for r in results:
            if not r.get("ok"):
                continue
            rp = os.path.join(run, "evidence", "raw", (r.get("raw_sha256") or "") + ".json")
            if not os.path.exists(rp):
                n_missing += 1
                continue
            body = open(rp, encoding="utf-8").read()
            out = parse(provs[r["provider"]], body, k)
            if out["results"] != r["results"] or out["answer"] != r.get("answer"):
                mism.append(f"{r['provider']}/{r['query_id']}")
            else:
                n_ok += 1
        levels = sorted({r.get("evidence_level") for r in results if r.get("ok")})
        if mism:
            put("evidence", "FAIL", f"{len(mism)} rows differ from their raw response: {', '.join(mism[:5])}")
        elif n_missing and not n_ok:
            put("evidence", "SKIP", "raw evidence withheld")
        else:
            put("evidence", "PASS", f"{n_ok} rows re-parsed identically from raw bodies"
                + (f"; {n_missing} raw withheld" if n_missing else "") + f"; levels: {', '.join(levels)}")

    # 4 judge evidence
    judg = read_jsonl(os.path.join(run, "judgments.jsonl")) if have("judgments.jsonl") else []
    if not judg:
        put("judge", "SKIP", "judgments withheld" if "judgments.jsonl" in withheld else "no LLM judgments in this run")
    else:
        sys.path.insert(0, HERE)
        from judge import parse_json
        bad_j, missing_j, ok_j = [], 0, 0
        for j in judg:
            ev = j.get("evidence_sha256")
            jp = os.path.join(run, "evidence", "judge", f"{ev}.json")
            if not ev or not os.path.exists(jp):
                missing_j += 1
                continue
            ex = load_json(jp)
            parsed = parse_json(ex["response"])
            if j["type"] == "result":
                g = next((x for x in parsed.get("grades", []) if x.get("i") == j.get("item_index")), {})
                same = int(g.get("grade", 0)) == j["grade"] and bool(g.get("supports_answer", False)) == j["supports_answer"]
            else:
                same = bool(parsed.get("correct")) == j["correct"]
            ok_j += same
            if not same:
                bad_j.append(j["query_id"])
        if bad_j:
            put("judge", "FAIL", f"{len(bad_j)} grades differ from the stored judge replies")
        elif missing_j and not ok_j:
            put("judge", "SKIP" if any(x.startswith("evidence/judge/") for x in withheld) else "WARN",
                f"{missing_j} grades have no stored judge exchange")
        else:
            put("judge", "PASS", f"{ok_j} grades re-parsed from stored judge replies"
                + (f"; {missing_j} without evidence" if missing_j else ""))

    # 5 scores recompute
    tmp = tempfile.mkdtemp(prefix="tb-rescore-")
    if not (results is not None and have("dataset.jsonl") and have("scores.json")):
        put("scores", "SKIP", "needs results, dataset and scores (some withheld)")
    else:
        out = os.path.join(tmp, "scores.json")
        r = subprocess.run([sys.executable, os.path.join(HERE, "score.py"), "--run", run, "--out", out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            put("scores", "FAIL", "score.py failed: " + r.stderr[-200:])
        else:
            sealed, recomputed = load_json(os.path.join(run, "scores.json")), load_json(out)
            diffs = list(diff_paths(sealed, recomputed))
            put("scores", "PASS" if not diffs else "FAIL",
                "every metric, CI and ranking recomputed exactly" if not diffs else f"{len(diffs)} differences: " + "; ".join(diffs[:3]))

    # 6 report re-render
    if not (have("report.md") and have("scores.json") and have("report_meta.json")):
        put("report", "SKIP", "report or its inputs missing")
    else:
        rm = load_json(os.path.join(run, "report_meta.json"))
        cmd = [sys.executable, os.path.join(HERE, "report.py"), "--run", run, "--out-dir", tmp, "--as-of", rm["as_of"]]
        if rm.get("title"):
            cmd += ["--title", rm["title"]]
        r = subprocess.run(cmd, capture_output=True, text=True)
        same = r.returncode == 0 and open(os.path.join(tmp, "report.md"), encoding="utf-8").read() == \
            open(os.path.join(run, "report.md"), encoding="utf-8").read()
        put("report", "PASS" if same else "FAIL",
            "report.md re-renders byte-for-byte from sealed inputs" if same else "report.md was edited after rendering "
            "(put commentary in notes.md, then re-render)")

    # 7 timeline
    sessions = (m.get("run") or {}).get("sessions") or []
    if results is None or not sessions:
        put("timeline", "SKIP", "")
    else:
        lo, hi = min(s["started"] for s in sessions), max(s["ended"] for s in sessions)
        out_of = [r for r in results if not (lo <= r["ts"] <= hi)]
        late = m["sealed_at"] < hi[:19]
        put("timeline", "PASS" if not out_of and not late else "FAIL",
            f"{len(results)} calls between {lo} and {hi}" if not out_of and not late
            else f"{len(out_of)} calls outside sessions, sealed-before-end={late}")

    # 8 attestations
    adir = os.path.join(run, "attestations")
    atts = sorted(f for f in os.listdir(adir) if f.endswith(".json")) if os.path.isdir(adir) else []
    if not atts:
        put("attestations", "SKIP", "no independent replications attached yet")
    else:
        lines = []
        for fn in atts:
            at = load_json(os.path.join(adir, fn))
            ok_root = at.get("original_root") == m["root"]
            sig_state = "unsigned"
            if os.path.exists(os.path.join(adir, fn + ".sig")) and have_ssh_keygen():
                rep = at.get("replicator", {})
                handle = (rep.get("identity") or "").removeprefix("github:")
                try:
                    keys = github_keys(handle) if (rep.get("identity") or "").startswith("github:") else [rep["public_key"]]
                    ok, _ = verify_sig(os.path.join(adir, fn), rep.get("identity", "x"), keys)
                    sig_state = ("signed, github-verified" if rep.get("identity", "").startswith("github:") else
                                 "signed (embedded key)") if ok else "BAD SIGNATURE"
                except Exception as e:
                    sig_state = f"sig not checked ({e})"
            lines.append(f"{at.get('verdict')} by {at.get('replicator', {}).get('identity')} on {at.get('replicated_at', '')[:10]}"
                         f" [{sig_state}{'' if ok_root else ', WRONG ROOT'}]")
        bad_a = any("WRONG ROOT" in x or "BAD SIGNATURE" in x for x in lines)
        refuted = any(x.startswith("REFUTED") for x in lines)
        put("attestations", "FAIL" if bad_a else ("WARN" if refuted else "PASS"), "; ".join(lines))

    failed = [k_ for k_, v in checks.items() if v["status"] == "FAIL"]
    verdict = "FAILED" if failed else ("VERIFIED" if checks.get("authorship", {}).get("status") == "PASS"
                                       and checks.get("scores", {}).get("status") == "PASS" else "PARTIALLY VERIFIED")
    print(f"\n{verdict}" + (f" ({', '.join(failed)})" if failed else ""))
    rep = {"root": m["root"], "verdict": verdict, "checks": checks, "withheld": withheld}
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rep, f, indent=2)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
