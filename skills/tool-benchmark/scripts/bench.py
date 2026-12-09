#!/usr/bin/env python3
"""Run a benchmark: every provider x every query, interleaved, resumable, with raw evidence capture.

The agent orchestrates; this script is the only thing that touches provider responses. Every response
body is written verbatim (API keys scrubbed) to RUN/evidence/raw/<sha256>.json and referenced from
RUN/results.jsonl, so every reported number can be recomputed from evidence (see verify.py).

usage:
  bench.py run   --providers providers.json --dataset dataset.jsonl --out RUN [--k 10]
                 [--concurrency 4] [--limit N] [--only a,b] [--repeats 1] [--ids ids.txt]
  bench.py check --providers providers.json
"""
import argparse
import concurrent.futures as cf
import copy
import datetime as dt
import hashlib
import json
import os
import platform
import random
import shutil
import sys
import threading
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapters import (CALLERS, EVIDENCE_LEVEL, missing_env, parse, recorded_request, scrub,  # noqa: E402
                      secrets_of, shutdown)
from common import VERSION, append_jsonl, file_hash, load_json, read_jsonl  # noqa: E402

_lock = threading.Lock()


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def price(p, out):
    if out.get("cost_usd") is not None:
        return float(out["cost_usd"])
    pr = p.get("pricing", {})
    if "per_request_usd" in pr:
        return float(pr["per_request_usd"])
    if "per_1k_usd" in pr:
        return float(pr["per_1k_usd"]) / 1000.0
    return None


def store_raw(run, body):
    b = body.encode("utf-8")
    sha = hashlib.sha256(b).hexdigest()
    path = os.path.join(run, "evidence", "raw", sha + ".json")
    if not os.path.exists(path):
        with open(path, "wb") as f:
            f.write(b)
    return sha


def run_one(run, p, row, k, repeat, defaults):
    timeout = p.get("timeout_s", defaults.get("timeout_s", 30))
    retries = p.get("retries", defaults.get("retries", 2))
    secrets = secrets_of(p)
    attempts, err, body, status = 0, None, None, None
    t_start = now()
    t0 = time.perf_counter()
    while attempts <= retries:
        attempts += 1
        t0 = time.perf_counter()
        try:
            body, status = CALLERS[p.get("type", "http")](p, row["query"], k, timeout)
            err = None
            break
        except urllib.error.HTTPError as e:
            status = e.code
            err = scrub(f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:300]}", secrets)
            if e.code in (400, 401, 403, 404, 422):
                break
            time.sleep(min(2 ** attempts, 10))
        except Exception as e:
            err = scrub(f"{type(e).__name__}: {e}"[:300], secrets)
            time.sleep(min(2 ** attempts, 10))
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    rec = {"provider": p["id"], "query_id": row["id"], "repeat": repeat, "ts": t_start,
           "ok": False, "error": err, "attempts": attempts, "latency_ms": latency_ms, "http_status": status,
           "request": json.loads(scrub(json.dumps(recorded_request(p, row["query"], k)), secrets)),
           "evidence_level": EVIDENCE_LEVEL[p.get("type", "http")],
           "raw_sha256": None, "results": [], "answer": None, "cost_usd": None}
    if err is None:
        body = scrub(body, secrets)
        rec["raw_sha256"] = store_raw(run, body)
        try:
            out = parse(p, body, k)
            rec.update(ok=True, results=out["results"], answer=out["answer"], cost_usd=price(p, out))
        except Exception as e:
            rec["error"] = f"parse error: {type(e).__name__}: {e}"[:300]
    return rec


def load_providers(path, only=None):
    cfg = load_json(path)
    ready, skipped = [], {}
    for p in cfg["providers"]:
        if only and p["id"] not in only:
            continue
        if p.get("disabled"):
            skipped[p["id"]] = "disabled in config"
        elif missing_env(p):
            skipped[p["id"]] = "missing env: " + ", ".join(missing_env(p))
        else:
            ready.append(p)
    return cfg, ready, skipped


def cmd_check(args):
    cfg = load_json(args.providers)
    for p in cfg["providers"]:
        miss = missing_env(p)
        state = "disabled" if p.get("disabled") else ("READY" if not miss else "missing " + ", ".join(miss))
        print(f"{p['id']:<22} {p.get('type', 'http'):<9} verified={str(p.get('verified', False)):<5} "
              f"evidence={EVIDENCE_LEVEL[p.get('type', 'http')]:<15} {state}")


def cmd_run(args):
    only = set(args.only.split(",")) if args.only else None
    cfg, providers, skipped = load_providers(args.providers, only)
    defaults = cfg.get("defaults", {})
    k = args.k or defaults.get("k", 10)
    data = read_jsonl(args.dataset)
    if args.ids:
        keep = {line.strip() for line in open(args.ids) if line.strip()}
        data = [r for r in data if r["id"] in keep]
    if args.limit:
        data = data[: args.limit]
    run = args.out
    os.makedirs(os.path.join(run, "evidence", "raw"), exist_ok=True)
    # the run folder is self-contained: freeze the exact config + dataset used
    shutil.copyfile(args.providers, os.path.join(run, "providers.json"))
    with open(os.path.join(run, "dataset.jsonl"), "w", encoding="utf-8") as f:
        for r in data:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    res_path = os.path.join(run, "results.jsonl")

    gold = {r["query"]: {"urls": r.get("relevant_urls", []), "answers": r.get("answers", [])} for r in data}
    runnable = []
    for p in providers:
        if p.get("type") == "mock":
            p = copy.deepcopy(p)
            p["_gold"] = gold
        runnable.append(p)

    prev = read_jsonl(res_path)
    done = {(r["provider"], r["query_id"], r["repeat"]) for r in prev if r.get("ok")}
    if prev:  # keep one record per pair: drop old failures that we will retry
        with open(res_path, "w", encoding="utf-8") as f:
            for r in prev:
                if r.get("ok"):
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")

    blocks = {}
    for rep in range(args.repeats):
        for row in data:
            for p in runnable:
                if (p["id"], row["id"], rep) not in done:
                    blocks.setdefault((row["id"], rep), []).append((p, row, rep))
    rnd = random.Random(42)
    jobs = []
    for b in blocks.values():
        rnd.shuffle(b)  # provider order shuffled per query; all providers hit in the same time window
        jobs.extend(b)

    started = now()
    print(f"providers: {[p['id'] for p in runnable]}  skipped: {skipped}")
    print(f"queries: {len(data)}  calls to make: {len(jobs)}  (already done: {len(done)})")
    n = fails = 0
    try:
        with cf.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
            futs = [ex.submit(run_one, run, p, row, k, rep, defaults) for p, row, rep in jobs]
            for fut in cf.as_completed(futs):
                rec = fut.result()
                with _lock:
                    append_jsonl(res_path, rec)
                    n += 1
                    fails += 0 if rec["ok"] else 1
                    if n % max(1, len(jobs) // 10) == 0 or n == len(jobs):
                        print(f"  {n}/{len(jobs)} done, {fails} failed", flush=True)
    finally:
        shutdown()

    meta_path = os.path.join(run, "run_meta.json")
    meta = load_json(meta_path) if os.path.exists(meta_path) else {"sessions": []}
    meta.update({
        "skill_version": VERSION, "k": k, "repeats": args.repeats, "category": cfg.get("category"),
        "providers_hash": file_hash(os.path.join(run, "providers.json")),
        "dataset_hash": file_hash(os.path.join(run, "dataset.jsonl")),
        "dataset_source": os.path.basename(args.dataset),
        "n_queries": len(data), "concurrency": args.concurrency, "skipped": skipped,
        "runner": {"python": platform.python_version(), "os": f"{platform.system()} {platform.release()}",
                   "machine": platform.machine()},
        "provider_settings": {p["id"]: {"name": p.get("name", p["id"]), "type": p.get("type", "http"),
                                         "verified": p.get("verified", False),
                                         "evidence_level": EVIDENCE_LEVEL[p.get("type", "http")],
                                         "settings_note": p.get("settings_note", ""),
                                         "pricing": p.get("pricing", {})} for p in runnable},
    })
    meta["sessions"].append({"started": started, "ended": now(), "calls": len(jobs), "failed": fails})
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)
    print(f"wrote {res_path}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--providers", required=True)
    r.add_argument("--dataset", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--k", type=int)
    r.add_argument("--concurrency", type=int, default=4)
    r.add_argument("--limit", type=int)
    r.add_argument("--only")
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--ids", help="file with query ids to run (one per line)")
    c = sub.add_parser("check")
    c.add_argument("--providers", required=True)
    args = ap.parse_args()
    {"run": cmd_run, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    main()
