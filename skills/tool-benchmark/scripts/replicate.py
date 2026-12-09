#!/usr/bin/env python3
"""Independently replicate someone's benchmark on your own machine, with your own keys, and sign a verdict.

usage:
  replicate.py --bundle BUNDLE --out MY_RUN [--n 50] [--providers my_providers.json] [--tolerance 0.05]
               [--judge "--backend openai --base-url http://localhost:11434/v1 --model qwen3:32b"]
               [--key ~/.ssh/id_ed25519] [--identity github:you]

The sample of queries is derived from the bundle's root hash, so neither side can cherry-pick it.
Output: MY_RUN (a full, sealed run of your own) + MY_RUN/attestation.json(.sig) with verdict
CONFIRMED / PARTIAL / REFUTED. Send the attestation to the author (or open a PR to their repo);
they add it under attestations/ in their bundle and verify.py checks it.

Results drift over time (indexes change), so a REFUTED verdict on an old bundle is a signal, not proof
of misconduct: the attestation records both run dates.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import load_json, read_jsonl  # noqa: E402
from trust import default_key, fingerprint, have_ssh_keygen, pubkey_of, sign, utcnow, write_json  # noqa: E402
from verify import open_bundle  # noqa: E402

PREFERENCE = ["judge_ndcg", "answer_hit", "url_recall", "mrr", "answer_accuracy"]


def kendall_tau(a, b):
    common = [x for x in a if x in b]
    pos_b = {x: i for i, x in enumerate(b)}
    conc = disc = 0
    for i in range(len(common)):
        for j in range(i + 1, len(common)):
            s = pos_b[common[i]] - pos_b[common[j]]
            conc += s < 0
            disc += s > 0
    n = conc + disc
    return (conc - disc) / n if n else 1.0


def run(cmd):
    print("$", " ".join(cmd))
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        sys.exit(f"step failed: {cmd[1]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--providers", help="your adapter file (default: the bundle's, using your env keys)")
    ap.add_argument("--tolerance", type=float, default=0.05, help="absolute slack on top of the CI")
    ap.add_argument("--judge", help="extra args for judge.py; omit to compare gold-label metrics only")
    ap.add_argument("--key")
    ap.add_argument("--identity")
    ap.add_argument("--concurrency", type=int, default=4)
    a = ap.parse_args()

    orig = open_bundle(a.bundle)
    m = load_json(os.path.join(orig, "manifest.json"))
    print("verifying the original bundle first…")
    subprocess.run([sys.executable, os.path.join(HERE, "verify.py"), orig], text=True)
    if not os.path.exists(os.path.join(orig, "dataset.jsonl")):
        sys.exit("the bundle withholds its dataset: ask the author for dataset.jsonl (its hash is in the manifest)")
    ids = [r["id"] for r in read_jsonl(os.path.join(orig, "dataset.jsonl"))]
    rnd = random.Random(int(m["root"][:16], 16))
    sample = sorted(rnd.sample(ids, min(a.n, len(ids))))
    os.makedirs(a.out, exist_ok=True)
    ids_path = os.path.join(a.out, "replication_ids.txt")
    open(ids_path, "w").write("\n".join(sample) + "\n")

    providers = a.providers or os.path.join(orig, "providers.json")
    run([sys.executable, os.path.join(HERE, "bench.py"), "run", "--providers", providers, "--dataset",
         os.path.join(orig, "dataset.jsonl"), "--ids", ids_path, "--out", a.out, "--k", str(m["run"]["k"]),
         "--concurrency", str(a.concurrency)])
    if a.judge:
        run([sys.executable, os.path.join(HERE, "judge.py"), "--run", a.out] + a.judge.split())
    run([sys.executable, os.path.join(HERE, "score.py"), "--run", a.out])
    tmp = tempfile.mkdtemp()
    orig_sub = os.path.join(tmp, "orig_subset_scores.json")
    run([sys.executable, os.path.join(HERE, "score.py"), "--run", orig, "--subset", ids_path, "--out", orig_sub])

    so, sr = load_json(orig_sub), load_json(os.path.join(a.out, "scores.json"))
    both = [p for p in so["providers"] if p in sr["providers"]]
    metric = next((x for x in PREFERENCE if all(x in so["providers"][p]["metrics"] and x in sr["providers"][p]["metrics"]
                                                for p in both)), None)
    if not metric:
        sys.exit("no metric available in both runs (did the original rely on an LLM judge? pass --judge)")
    rows, within = {}, 0
    for p in both:
        o, r = so["providers"][p]["metrics"][metric], sr["providers"][p]["metrics"][metric]
        lo, hi = o["ci95"]
        ok = (lo - a.tolerance) <= r["mean"] <= (hi + a.tolerance)
        within += ok
        rows[p] = {"original": o["mean"], "original_ci95": o["ci95"], "replicated": r["mean"],
                   "replicated_ci95": r["ci95"], "within_tolerance": ok,
                   "original_success": so["providers"][p]["success_rate"], "replicated_success": sr["providers"][p]["success_rate"]}
    rank_o = sorted(both, key=lambda p: -rows[p]["original"])
    rank_r = sorted(both, key=lambda p: -rows[p]["replicated"])
    tau = kendall_tau(rank_o, rank_r)
    winner_holds = rank_o[0] == rank_r[0] and rows[rank_o[0]]["within_tolerance"]
    if within == len(both) and tau >= 0.6:
        verdict = "CONFIRMED"
    elif winner_holds and tau >= 0.3:
        verdict = "PARTIAL"  # headline claim holds, some other numbers drifted
    else:
        verdict = "REFUTED"  # the claimed winner did not reproduce, or the ranking broke

    key = a.key or default_key()
    signed = bool(key and have_ssh_keygen())
    att = {
        "format": "tool-benchmark-attestation/1", "original_root": m["root"],
        "original_sealed_at": m["sealed_at"], "original_signer": (m.get("signer") or {}).get("fingerprint"),
        "replicated_at": utcnow(), "metric": metric, "n_queries": len(sample), "sample_seed": "root[:16]",
        "tolerance": a.tolerance, "kendall_tau": tau, "winner_holds": winner_holds,
        "not_reproduced": [p for p in both if not rows[p]["within_tolerance"]], "providers": rows, "verdict": verdict,
        "providers_config": "original" if not a.providers else "replicator-supplied",
        "replicator": {"identity": a.identity or "unspecified", "public_key": pubkey_of(key) if signed else None,
                       "fingerprint": fingerprint(pubkey_of(key)) if signed else None},
    }
    # seal our own run too: the replication is itself a verifiable bundle
    run([sys.executable, os.path.join(HERE, "report.py"), "--run", a.out, "--title", f"Replication of {m['root'][:12]}"])
    seal = [sys.executable, os.path.join(HERE, "seal.py"), "seal", "--run", a.out]
    if a.identity:
        seal += ["--identity", a.identity]
    if a.key:
        seal += ["--key", a.key]
    run(seal)
    att["replication_root"] = load_json(os.path.join(a.out, "manifest.json"))["root"]
    apath = os.path.join(a.out, "attestation.json")
    write_json(apath, att)
    if signed:
        sign(apath, key)
    print(f"\n{verdict}: {within}/{len(both)} providers within tolerance on {metric}, ranking tau={tau:.2f}")
    for p in rank_o:
        x = rows[p]
        print(f"  {p:<20} original {x['original']:.3f} {x['original_ci95']}  replicated {x['replicated']:.3f}  "
              f"{'ok' if x['within_tolerance'] else 'OUT'}")
    print(f"attestation: {apath}" + (" (+ .sig)" if signed else " (UNSIGNED)"))
    print("send attestation.json(.sig) to the author: they copy both into their bundle under attestations/")


if __name__ == "__main__":
    main()
