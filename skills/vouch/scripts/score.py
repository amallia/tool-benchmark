#!/usr/bin/env python3
"""Compute metrics with bootstrap CIs, paired comparisons, slices, overlap and the cost frontier.

usage: score.py --run RUN [--dataset dataset.jsonl] [--k 10] [--primary METRIC] [--boot 1000]
Writes RUN/scores.json. Failed/missing calls count as 0 for quality metrics (no silent dropping).
"""
import argparse
import json
import math
import os
import random
import sys
from itertools import combinations

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import domain, load_json, norm_text, norm_url, percentile, read_jsonl  # noqa: E402

METRIC_INFO = {
    "judge_ndcg": ("Judge nDCG@k", "graded 0-3 LLM relevance, pooled ideal ranking"),
    "judge_p_at_k": ("Judge P@k", "share of top-k results graded >= 2"),
    "judge_support": ("Answer support@k", "query has >=1 top-k snippet the judge says contains the answer"),
    "answer_hit": ("Answer hit@k", "a gold answer string appears in a top-k title/snippet"),
    "url_recall": ("URL recall@k", "share of gold URLs found in top-k"),
    "mrr": ("MRR", "reciprocal rank of first gold URL"),
    "answer_accuracy": ("Answer accuracy", "judge says the generated answer matches the reference"),
}
PRIMARY_ORDER = ["judge_ndcg", "answer_hit", "url_recall", "answer_accuracy"]


def dcg(gains):
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def boot_ci(vals, B, seed=0):
    if not vals:
        return None, None
    rnd = random.Random(seed)
    n = len(vals)
    means = sorted(sum(vals[rnd.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return means[int(0.025 * B)], means[int(0.975 * B) - 1]


def paired_diff_ci(a, b, B, seed=1):
    rnd = random.Random(seed)
    n = len(a)
    diffs = sorted(sum(a[j] - b[j] for j in (rnd.randrange(n) for _ in range(n))) / n for _ in range(B))
    return diffs[int(0.025 * B)], diffs[int(0.975 * B) - 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--dataset")
    ap.add_argument("--k", type=int)
    ap.add_argument("--primary")
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--subset", help="score only these query ids (one per line)")
    ap.add_argument("--out", help="output path (default RUN/scores.json)")
    args = ap.parse_args()

    meta = load_json(os.path.join(args.run, "run_meta.json"))
    k = args.k or meta.get("k", 10)
    data = read_jsonl(args.dataset or os.path.join(args.run, "dataset.jsonl"))
    if args.subset:
        keep = {line.strip() for line in open(args.subset) if line.strip()}
        data = [r for r in data if r["id"] in keep]
    qids = [r["id"] for r in data]
    rows = {r["id"]: r for r in data}
    results = read_jsonl(os.path.join(args.run, "results.jsonl"))
    judg = read_jsonl(os.path.join(args.run, "judgments.jsonl"))
    grades = {(j["query_id"], j["url_norm"]): j for j in judg if j["type"] == "result"}
    ans_j = {(j["query_id"], j["provider"]): j["correct"] for j in judg if j["type"] == "answer"}
    providers = sorted({r["provider"] for r in results})

    # one record per (provider, query): take repeat 0 for quality, all repeats for latency
    rec = {}
    lat = {p: [] for p in providers}
    for r in results:
        if r["ok"]:
            lat[r["provider"]].append(r["latency_ms"])
        if r.get("repeat", 0) == 0:
            rec[(r["provider"], r["query_id"])] = r

    # ideal gains per query from the judged pool
    ideal = {}
    for (q, _), j in grades.items():
        ideal.setdefault(q, []).append(j["grade"])
    ideal = {q: dcg(sorted(g, reverse=True)[:k]) for q, g in ideal.items()}
    has_judge = bool(grades)
    has_answers = any(r.get("answers") for r in data)
    has_urls = any(r.get("relevant_urls") for r in data)
    has_ans_j = bool(ans_j)

    answer_providers = {pp for (_, pp) in ans_j}
    per_query = {p: {} for p in providers}  # metric -> list aligned with applicable qids
    out = {"k": k, "n_queries": len(qids), "providers": {}, "metric_info": METRIC_INFO}

    for p in providers:
        m = {key: [] for key in METRIC_INFO}
        n_ok = n_empty = 0
        costs, nres, domains = [], [], set()
        for q in qids:
            r = rec.get((p, q))
            ok = bool(r and r["ok"])
            res = (r["results"] if ok else [])[:k]
            n_ok += ok
            n_empty += ok and not res
            if ok:
                nres.append(len(res))
                if r.get("cost_usd") is not None:
                    costs.append(r["cost_usd"])
                domains.update(domain(x.get("url")) for x in res if x.get("url"))
            urls, seen_u = [], set()
            for x in res:  # duplicates within one ranked list earn nothing
                u = norm_url(x.get("url"))
                urls.append(u if u not in seen_u else "")
                seen_u.add(u)
            gold = rows[q]
            if has_judge and q in ideal:
                g = [grades.get((q, u), {}).get("grade", 0) if u else 0 for u in urls]
                m["judge_ndcg"].append(dcg(g) / ideal[q] if ideal[q] > 0 else 0.0)
                m["judge_p_at_k"].append(sum(x >= 2 for x in g) / k)
                m["judge_support"].append(float(any(grades.get((q, u), {}).get("supports_answer") for u in urls if u)))
            if gold.get("answers"):
                text = " ".join(norm_text(f"{x.get('title') or ''} {x.get('snippet') or ''}") for x in res)
                hit = any(norm_text(a) and f" {norm_text(a)} " in f" {text} " for a in gold["answers"])
                m["answer_hit"].append(float(hit))
            if gold.get("relevant_urls"):
                g_urls = {norm_url(u) for u in gold["relevant_urls"]}
                m["url_recall"].append(len(g_urls & set(urls)) / len(g_urls))
                rr = next((1 / (i + 1) for i, u in enumerate(urls) if u in g_urls), 0.0)
                m["mrr"].append(rr)
            if p in answer_providers and gold.get("answers"):
                m["answer_accuracy"].append(float(ans_j.get((p, q), False)))
        per_query[p] = m
        settings = meta.get("provider_settings", {}).get(p, {})
        stats = {
            "name": settings.get("name", p),
            "settings_note": settings.get("settings_note", ""),
            "verified": settings.get("verified", False),
            "success_rate": n_ok / len(qids) if qids else 0,
            "empty_rate": n_empty / max(n_ok, 1),
            "latency_p50_ms": percentile(lat[p], 0.5),
            "latency_p95_ms": percentile(lat[p], 0.95),
            "latency_p99_ms": percentile(lat[p], 0.99),
            "cost_per_1k_usd": (sum(costs) / len(costs) * 1000) if costs else None,
            "mean_results": sum(nres) / len(nres) if nres else 0,
            "unique_domains": len(domains),
            "metrics": {},
        }
        for key, vals in m.items():
            if vals:
                lo, hi = boot_ci(vals, args.boot)
                stats["metrics"][key] = {"mean": sum(vals) / len(vals), "ci95": [lo, hi], "n": len(vals)}
        out["providers"][p] = stats

    available = [x for x in PRIMARY_ORDER if any(x in s["metrics"] for s in out["providers"].values())]
    primary = args.primary or (available[0] if available else None)
    out["primary_metric"] = primary
    out["available_metrics"] = [x for x in METRIC_INFO if any(x in s["metrics"] for s in out["providers"].values())]

    if primary:
        ranked = sorted(providers, key=lambda p: -out["providers"][p]["metrics"].get(primary, {}).get("mean", -1))
        out["ranking"] = ranked
        best = ranked[0]
        comps = {}
        for p in ranked[1:]:
            a, b = per_query[best][primary], per_query[p][primary]
            if a and len(a) == len(b):
                lo, hi = paired_diff_ci(a, b, args.boot)
                comps[p] = {"diff_ci95": [lo, hi], "separated": lo > 0}
        out["vs_best"] = {"best": best, "comparisons": comps}

        # slices by tag
        tags = sorted({t for r in data for t in r.get("tags", [])})
        slices = {}
        idx_by_metric_q = {}
        for p in providers:
            # rebuild index of applicable qids for the primary metric
            qs = [q for q in qids if (primary.startswith("judge") and q in ideal)
                  or (primary == "answer_hit" and rows[q].get("answers"))
                  or (primary in ("url_recall", "mrr") and rows[q].get("relevant_urls"))
                  or (primary == "answer_accuracy" and rows[q].get("answers"))]
            idx_by_metric_q[p] = dict(zip(qs, per_query[p][primary]))
        for t in tags:
            slices[t] = {}
            for p in providers:
                vals = [v for q, v in idx_by_metric_q[p].items() if t in rows[q].get("tags", [])]
                if vals:
                    slices[t][p] = {"mean": sum(vals) / len(vals), "n": len(vals)}
        out["slices"] = slices

        # Pareto frontier (lower cost, higher quality)
        pts = [(p, out["providers"][p]["cost_per_1k_usd"], out["providers"][p]["metrics"].get(primary, {}).get("mean"))
               for p in providers]
        pts = [x for x in pts if x[1] is not None and x[2] is not None]
        out["pareto"] = [p for p, c, q in pts if not any(c2 <= c and q2 >= q and (c2 < c or q2 > q) for _, c2, q2 in pts)]

    # overlap
    overlap = {}
    for a, b in combinations(providers, 2):
        js = []
        for q in qids:
            ra, rb = rec.get((a, q)), rec.get((b, q))
            if ra and rb and ra["ok"] and rb["ok"]:
                sa = {norm_url(x.get("url")) for x in ra["results"][:k]} - {""}
                sb = {norm_url(x.get("url")) for x in rb["results"][:k]} - {""}
                if sa or sb:
                    js.append(len(sa & sb) / len(sa | sb))
        if js:
            overlap[f"{a}|{b}"] = sum(js) / len(js)
    out["overlap_jaccard"] = overlap
    out["judge"] = {"used": has_judge or has_ans_j,
                    "models": sorted({j.get("judge_model") for j in judg if j.get("judge_model")}),
                    "prompt_hashes": sorted({j.get("prompt_hash") for j in judg if j.get("prompt_hash")})}

    path = args.out or os.path.join(args.run, "scores.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2, sort_keys=True)
    print(f"primary metric: {primary}")
    for p in out.get("ranking", providers):
        s = out["providers"][p]
        pm = s["metrics"].get(primary, {})
        print(f"  {p:<20} {primary}={pm.get('mean', float('nan')):.3f}  ok={s['success_rate']:.2%}  "
              f"p50={s['latency_p50_ms'] or 0:.0f}ms  $/1k={s['cost_per_1k_usd']}")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
