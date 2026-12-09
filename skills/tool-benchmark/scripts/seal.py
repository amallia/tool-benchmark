#!/usr/bin/env python3
"""Seal a run into a signed, content-addressed bundle, and export it for sharing.

  seal.py seal   --run RUN [--key ~/.ssh/id_ed25519] [--identity you@example.com | --identity github:handle]
  seal.py export --run RUN --out bundle.tar.gz [--withhold raw,judge,dataset,results]

seal: hashes every file in RUN (raw evidence, results, config, dataset, scores, report), writes
manifest.json with a root hash, and signs it with your SSH key -> manifest.json.sig.
Any later change to any file breaks the root; any change to the manifest breaks the signature.

export --withhold: share publicly without revealing private queries or raw responses. Withheld
files stay listed (path + sha256) in the signed manifest, so you can later hand them to an auditor
and they will match exactly (a commitment).
"""
import argparse
import json
import os
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import VERSION, load_json  # noqa: E402
from trust import (FORMAT, code_hash, compute_root, default_key, fingerprint, have_ssh_keygen, list_files,  # noqa: E402
                   pubkey_of, sha256_file, sign, utcnow, write_json)

WITHHOLD_GROUPS = {
    "raw": ("evidence/raw/",),
    "judge": ("evidence/judge/",),
    "dataset": ("dataset.jsonl",),
    "results": ("results.jsonl", "judgments.jsonl"),
}


def cmd_seal(a):
    run = a.run
    for need in ("results.jsonl", "providers.json", "dataset.jsonl", "run_meta.json"):
        if not os.path.exists(os.path.join(run, need)):
            sys.exit(f"missing {need} in {run}: run bench.py first")
    if not os.path.exists(os.path.join(run, "scores.json")):
        print("warning: no scores.json yet (run score.py + report.py before sealing for a complete bundle)")
    files = [{"path": p, "sha256": sha256_file(os.path.join(run, p)), "bytes": os.path.getsize(os.path.join(run, p))}
             for p in list_files(run)]
    meta = load_json(os.path.join(run, "run_meta.json"))
    scores = load_json(os.path.join(run, "scores.json")) if os.path.exists(os.path.join(run, "scores.json")) else {}
    signer = None
    key = a.key or default_key()
    if not a.unsigned and key and have_ssh_keygen():
        pub = pubkey_of(key)
        signer = {"identity": a.identity or "unspecified", "public_key": pub, "fingerprint": fingerprint(pub)}
    manifest = {
        "format": FORMAT, "tool_version": VERSION, "tool_code_sha256": code_hash(), "sealed_at": utcnow(),
        "root": compute_root(files), "files": files,
        "signer": signer,
        "run": {k: meta.get(k) for k in ("category", "k", "n_queries", "repeats", "sessions", "runner",
                                         "providers_hash", "dataset_hash", "dataset_source", "skipped")},
        "evidence_levels": {p: s.get("evidence_level") for p, s in meta.get("provider_settings", {}).items()},
        "summary": {"primary_metric": scores.get("primary_metric"), "ranking": scores.get("ranking"),
                    "primary_means": {p: s["metrics"].get(scores.get("primary_metric"), {}).get("mean")
                                      for p, s in scores.get("providers", {}).items()}} if scores else None,
    }
    mpath = os.path.join(run, "manifest.json")
    write_json(mpath, manifest)
    if signer:
        sign(mpath, key)
        print(f"signed with {signer['fingerprint']} ({signer['identity']})")
    else:
        print("warning: UNSIGNED bundle (no ssh key / ssh-keygen found, or --unsigned). Integrity is checkable, authorship is not.")
    print(f"sealed {len(files)} files, root {manifest['root']}")


def cmd_export(a):
    run = a.run
    m = load_json(os.path.join(run, "manifest.json"))
    groups = [g.strip() for g in (a.withhold or "").split(",") if g.strip()]
    prefixes = tuple(p for g in groups for p in WITHHOLD_GROUPS[g])
    name = os.path.basename(os.path.normpath(run))
    n = 0
    with tarfile.open(a.out, "w:gz") as tar:
        extra = ["manifest.json", "manifest.json.sig"] + [
            os.path.join("attestations", f) for f in sorted(os.listdir(os.path.join(run, "attestations")))
        ] if os.path.isdir(os.path.join(run, "attestations")) else ["manifest.json", "manifest.json.sig"]
        for rel in [f["path"] for f in m["files"]] + extra:
            if rel.startswith(prefixes) or not os.path.exists(os.path.join(run, rel)):
                continue
            tar.add(os.path.join(run, rel), arcname=f"{name}/{rel}")
            n += 1
    print(f"wrote {a.out}: {n} files" + (f", withheld: {', '.join(groups)} (still committed in the manifest)" if groups else ""))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seal")
    s.add_argument("--run", required=True)
    s.add_argument("--key")
    s.add_argument("--identity", help="how verifiers should know you: email, or github:<handle>")
    s.add_argument("--unsigned", action="store_true")
    e = sub.add_parser("export")
    e.add_argument("--run", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--withhold", help="comma list of: " + ",".join(WITHHOLD_GROUPS))
    a = ap.parse_args()
    {"seal": cmd_seal, "export": cmd_export}[a.cmd](a)


if __name__ == "__main__":
    main()
