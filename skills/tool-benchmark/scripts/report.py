#!/usr/bin/env python3
"""Render the standard benchmark report (Markdown + self-contained HTML) from a scored run.

usage: report.py --run RUN [--landscape landscape.json] [--title T] [--notes notes.md]
notes.md (optional) may contain sections '## Executive summary', '## Qualitative observations',
'## Limitations' that replace the auto-drafted text in those sections.
"""
import argparse
import datetime as dt
import html
import json
import os
import shutil
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import VERSION, load_json  # noqa: E402


# ------------------------------------------------------------ block model
class Doc:
    def __init__(self):
        self.blocks = []

    def h(self, level, text):
        self.blocks.append(("h", level, text))

    def p(self, text):
        self.blocks.append(("p", text))

    def ul(self, items):
        self.blocks.append(("ul", items))

    def table(self, header, rows):
        self.blocks.append(("table", header, rows))

    def svg(self, svg):
        self.blocks.append(("svg", svg))

    def raw_md(self, md):
        self.blocks.append(("md", md))

    def to_md(self):
        out = []
        for b in self.blocks:
            if b[0] == "h":
                out.append("#" * b[1] + " " + b[2])
            elif b[0] == "p":
                out.append(b[1])
            elif b[0] == "ul":
                out.append("\n".join("- " + i for i in b[1]))
            elif b[0] == "table":
                out.append("| " + " | ".join(b[1]) + " |\n|" + "---|" * len(b[1]) + "\n" +
                           "\n".join("| " + " | ".join(str(c) for c in r) + " |" for r in b[2]))
            elif b[0] == "svg":
                out.append("_(chart in HTML version)_")
            elif b[0] == "md":
                out.append(b[1])
        return "\n\n".join(out) + "\n"

    def to_html(self, title):
        def inline(t):
            t = html.escape(t)
            t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
            t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
            t = re.sub(r"_\((.+?)\)_", r"<i>(\1)</i>", t)
            return t

        parts = []
        for b in self.blocks:
            if b[0] == "h":
                parts.append(f"<h{b[1]}>{inline(b[2])}</h{b[1]}>")
            elif b[0] == "p":
                if not b[1].startswith("<!--"):
                    parts.append(f"<p>{inline(b[1])}</p>")
            elif b[0] == "ul":
                parts.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in b[1]) + "</ul>")
            elif b[0] == "table":
                th = "".join(f"<th>{inline(c)}</th>" for c in b[1])
                trs = "".join("<tr>" + "".join(f"<td>{inline(str(c))}</td>" for c in r) + "</tr>" for r in b[2])
                parts.append(f"<div class='tw'><table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>")
            elif b[0] == "svg":
                parts.append(f"<figure>{b[1]}</figure>")
            elif b[0] == "md":
                for para in b[1].strip().split("\n\n"):
                    if para.strip().startswith("<!--"):
                        continue
                    if para.strip().startswith("```"):
                        parts.append("<pre><code>" + html.escape(para.strip().strip("`").strip()) + "</code></pre>")
                        continue
                    lines = para.strip().splitlines()
                    if lines and all(line.lstrip().startswith(("- ", "* ")) for line in lines):
                        parts.append("<ul>" + "".join(f"<li>{inline(line.lstrip()[2:])}</li>" for line in lines) + "</ul>")
                    elif para.strip():
                        parts.append(f"<p>{inline(para.strip())}</p>")
        css = """body{font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Inter,sans-serif;max-width:1040px;margin:40px auto;padding:0 24px;color:#1a1a1a}
h1{font-size:28px;margin-bottom:4px}h2{font-size:20px;margin-top:40px;border-bottom:1px solid #e5e5e5;padding-bottom:6px}
table{border-collapse:collapse;font-size:13px;width:100%}th,td{padding:6px 10px;border-bottom:1px solid #eee;text-align:left;white-space:nowrap}
th{background:#fafafa;font-weight:600}.tw{overflow-x:auto}code{background:#f4f4f4;padding:1px 4px;border-radius:3px}
figure{margin:16px 0}pre{background:#f4f4f4;padding:12px;border-radius:6px;overflow-x:auto}@media(prefers-color-scheme:dark){body{background:#141414;color:#e8e8e8}th{background:#1e1e1e}th,td{border-color:#2a2a2a}code{background:#222}h2{border-color:#2a2a2a}}"""
        return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
                f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{css}</style></head>"
                f"<body>{''.join(parts)}</body></html>")


# ------------------------------------------------------------ formatting
def f3(x):
    return "–" if x is None else f"{x:.3f}"


def fms(x):
    return "–" if x is None else f"{x:,.0f}"


def fusd(x):
    return "–" if x is None else f"${x:,.2f}"


def fpct(x):
    return "–" if x is None else f"{x:.1%}"


def metric_cell(m):
    if not m:
        return "–"
    lo, hi = m["ci95"]
    return f"{m['mean']:.3f} [{lo:.3f}–{hi:.3f}]"


def scatter_svg(points, xlab, ylab, frontier):
    """points: [(label, x, y)]  — simple log-x scatter."""
    import math
    pts = [p for p in points if p[1] and p[2] is not None and p[1] > 0]
    if len(pts) < 2:
        return None
    W, H, L, B, T, R = 720, 380, 70, 50, 20, 30
    xs = [math.log10(p[1]) for p in pts]
    ys = [p[2] for p in pts]
    x0, x1 = min(xs) - 0.15, max(xs) + 0.15
    y0, y1 = max(0, min(ys) - 0.05), min(1.0, max(ys) + 0.05) if max(ys) <= 1 else max(ys) * 1.05
    sx = lambda v: L + (v - x0) / (x1 - x0 or 1) * (W - L - R)  # noqa: E731
    sy = lambda v: H - B - (v - y0) / (y1 - y0 or 1) * (H - B - T)  # noqa: E731
    g = [f"<svg viewBox='0 0 {W} {H}' width='100%' role='img' aria-label='quality vs cost' "
         f"style='font:12px sans-serif;max-width:{W}px'>"]
    g.append(f"<line x1='{L}' y1='{H - B}' x2='{W - R}' y2='{H - B}' stroke='currentColor' opacity='.3'/>")
    g.append(f"<line x1='{L}' y1='{T}' x2='{L}' y2='{H - B}' stroke='currentColor' opacity='.3'/>")
    for e in range(math.floor(x0), math.ceil(x1) + 1):
        for mlt in (1, 2, 5):
            v = math.log10(mlt * 10 ** e)
            if x0 <= v <= x1:
                g.append(f"<text x='{sx(v):.0f}' y='{H - B + 16}' text-anchor='middle' fill='currentColor' "
                         f"opacity='.6'>${mlt * 10 ** e:g}</text>")
    for i in range(5):
        v = y0 + (y1 - y0) * i / 4
        g.append(f"<text x='{L - 8}' y='{sy(v) + 4:.0f}' text-anchor='end' fill='currentColor' opacity='.6'>{v:.2f}</text>")
        g.append(f"<line x1='{L}' y1='{sy(v):.0f}' x2='{W - R}' y2='{sy(v):.0f}' stroke='currentColor' opacity='.08'/>")
    g.append(f"<text x='{(L + W - R) / 2}' y='{H - 8}' text-anchor='middle' fill='currentColor'>{html.escape(xlab)}</text>")
    g.append(f"<text transform='translate(16 {(T + H - B) / 2}) rotate(-90)' text-anchor='middle' "
             f"fill='currentColor'>{html.escape(ylab)}</text>")
    fr = sorted([p for p in pts if p[0] in frontier], key=lambda p: p[1])
    if len(fr) > 1:
        d = " ".join(f"{'M' if i == 0 else 'L'}{sx(math.log10(p[1])):.1f},{sy(p[2]):.1f}" for i, p in enumerate(fr))
        g.append(f"<path d='{d}' fill='none' stroke='#2a78d6' stroke-dasharray='4 3' opacity='.7'/>")
    for lab, x, y in pts:
        on = lab in frontier
        g.append(f"<circle cx='{sx(math.log10(x)):.1f}' cy='{sy(y):.1f}' r='6' fill='{'#2a78d6' if on else '#9aa0a6'}'/>")
        g.append(f"<text x='{sx(math.log10(x)) + 9:.1f}' y='{sy(y) + 4:.1f}' fill='currentColor'>{html.escape(lab)}</text>")
    g.append("</svg>")
    return "".join(g)


def parse_notes(path):
    if not path or not os.path.exists(path):
        return {}
    secs, cur = {}, None
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^##\s+(.+)", line)
        if m:
            cur = m.group(1).strip().lower()
            secs[cur] = ""
        elif cur:
            secs[cur] += line
    return {k: v.strip() for k, v in secs.items()}


# ------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--landscape")
    ap.add_argument("--title")
    ap.add_argument("--notes")
    ap.add_argument("--as-of", help="date printed as report date (verify.py passes the sealed one)")
    ap.add_argument("--out-dir", help="where to write the report (default: RUN). verify.py uses a temp dir")
    args = ap.parse_args()
    run = args.run
    out_dir = args.out_dir or run
    as_of = args.as_of or dt.date.today().isoformat()
    # freeze report inputs inside the run so the report is re-renderable by verifiers
    if args.landscape and os.path.abspath(args.landscape) != os.path.abspath(os.path.join(run, "landscape.json")) \
            and not args.out_dir:
        shutil.copyfile(args.landscape, os.path.join(run, "landscape.json"))
    if args.notes and os.path.abspath(args.notes) != os.path.abspath(os.path.join(run, "notes.md")) and not args.out_dir:
        shutil.copyfile(args.notes, os.path.join(run, "notes.md"))
    args.landscape = os.path.join(run, "landscape.json") if os.path.exists(os.path.join(run, "landscape.json")) else None
    args.notes = os.path.join(run, "notes.md")
    if not args.out_dir:
        rm = os.path.join(run, "report_meta.json")
        with open(rm, "w") as f:
            json.dump({"title": args.title, "as_of": as_of}, f, indent=2, sort_keys=True)
    meta = load_json(os.path.join(run, "run_meta.json"))
    sc = load_json(os.path.join(run, "scores.json"))
    land = load_json(args.landscape) if args.landscape and os.path.exists(args.landscape) else {}
    lmeta = land.get("meta", {})
    notes = parse_notes(args.notes)
    P = sc["providers"]
    prim = sc.get("primary_metric")
    info = sc["metric_info"]
    ranking = sc.get("ranking", list(P))
    k = sc["k"]
    category = lmeta.get("category") or meta.get("category") or "tools"
    title = args.title or f"{category} benchmark"
    sessions = meta.get("sessions", [])
    window = f"{sessions[0]['started']} → {sessions[-1]['ended']}" if sessions else "n/a"

    d = Doc()
    # 1. title block
    d.h(1, title)
    d.p(f"Run window: {window} · Queries: {sc['n_queries']} · k={k} · Providers tested: {len(P)} · "
        f"Report generated {as_of} by tool-benchmark v{VERSION}")
    d.p("**Disclosure:** " + (lmeta.get("disclosure") or "none declared"))

    # 2. executive summary
    d.h(2, "1. Executive summary")
    if "executive summary" in notes:
        d.raw_md(notes["executive summary"])
    else:
        bullets = []
        if prim and ranking:
            best = ranking[0]
            pm = P[best]["metrics"].get(prim)
            comps = sc.get("vs_best", {}).get("comparisons", {})
            tied = [p for p, c in comps.items() if not c["separated"]]
            sep = "statistically separated from all others" if not tied else \
                f"not statistically separated from {', '.join(P[t]['name'] for t in tied)}"
            bullets.append(f"**Best {info[prim][0]}:** {P[best]['name']} at {metric_cell(pm)}, {sep} (paired bootstrap, 95%).")
        fast = min((p for p in P if P[p]["latency_p50_ms"]), key=lambda p: P[p]["latency_p50_ms"], default=None)
        if fast:
            bullets.append(f"**Fastest (p50):** {P[fast]['name']} at {fms(P[fast]['latency_p50_ms'])} ms.")
        if sc.get("pareto"):
            bullets.append("**Quality-per-dollar frontier:** " + ", ".join(P[p]["name"] for p in sc["pareto"]) + ".")
        rel = min(P, key=lambda p: P[p]["success_rate"])
        if P[rel]["success_rate"] < 0.99:
            bullets.append(f"**Reliability flag:** {P[rel]['name']} succeeded on {fpct(P[rel]['success_rate'])} of calls.")
        d.ul(bullets)
        d.p("<!-- AGENT: rewrite into 3–5 decision-oriented bullets; keep every number traceable to the tables below -->")

    # 3. market map
    d.h(2, "2. Market map")
    lp = land.get("providers", [])
    if lp:
        d.p(f"{len(lp)} providers identified ({sum(1 for x in lp if x.get('testable'))} testable). "
            f"Mapped on {lmeta.get('mapped_on', 'n/a')}. Scope: {lmeta.get('scope', 'n/a')}")
        d.table(["Provider", "Segment", "Index", "$/1k (list)", "Free tier", "Tested", "Note"],
                [[x.get("name"), x.get("segment", "–"), x.get("index", "–"),
                  fusd(x.get("price_per_1k_usd")), x.get("free_tier") or "–",
                  "yes" if x.get("id") in P else "no",
                  (x.get("not_testable_reason") or meta.get("skipped", {}).get(x.get("id"), "") or "")[:80]]
                 for x in sorted(lp, key=lambda x: (x.get("segment", ""), x.get("name", "")))])
    else:
        d.p("_(no landscape.json supplied)_")

    # 4. methodology
    d.h(2, "3. Methodology")
    d.ul([f"Dataset: `{meta.get('dataset_source', 'dataset.jsonl')}` ({sc['n_queries']} queries, sha256 {meta['dataset_hash']}).",
          f"Each query was sent to every provider in the same time window, with provider order shuffled for each query; "
          f"concurrency {meta.get('concurrency')}; repeats {meta.get('repeats')}.",
          f"Top-k = {k}. Failed or timed-out calls count as zero quality (they are not dropped).",
          "Confidence intervals: 95% bootstrap over queries (1,000 resamples); 'separated' = paired bootstrap CI of the difference excludes 0.",
          ("LLM judge: " + ", ".join(sc["judge"]["models"]) + f" (prompt {', '.join(sc['judge']['prompt_hashes'])}); "
           "pooled, de-duplicated URLs, provider names hidden, order shuffled.") if sc["judge"]["used"]
          else "No LLM judge was used; quality comes from gold labels only."])
    d.table(["Metric", "Definition"], [[info[m][0], info[m][1]] for m in sc["available_metrics"]])
    d.table(["Provider", "Adapter verified", "Settings", "Pricing basis"],
            [[P[p]["name"], "yes" if P[p]["verified"] else "**no**", P[p]["settings_note"] or "default",
              str(meta.get("provider_settings", {}).get(p, {}).get("pricing", {}) or "–")] for p in ranking])

    # 5. headline
    d.h(2, "4. Headline results")
    mets = [m for m in sc["available_metrics"] if m in ("judge_ndcg", "answer_hit", "url_recall", "answer_accuracy", "judge_support")]
    hdr = ["#", "Provider"] + [info[m][0] for m in mets] + ["Success", "p50 ms", "p95 ms", "$/1k queries"]
    rows = []
    for i, p in enumerate(ranking, 1):
        s = P[p]
        rows.append([i, ("**" + s["name"] + "**") if i == 1 else s["name"]] +
                    [metric_cell(s["metrics"].get(m)) for m in mets] +
                    [fpct(s["success_rate"]), fms(s["latency_p50_ms"]), fms(s["latency_p95_ms"]), fusd(s["cost_per_1k_usd"])])
    d.table(hdr, rows)
    if prim:
        d.p(f"Sorted by primary metric: **{info[prim][0]}**. Values: mean [95% CI].")
        comps = sc.get("vs_best", {}).get("comparisons", {})
        if comps:
            d.table([f"vs {P[sc['vs_best']['best']]['name']}", "Δ 95% CI", "Separated?"],
                    [[P[p]["name"], f"{c['diff_ci95'][0]:+.3f} … {c['diff_ci95'][1]:+.3f}", "yes" if c["separated"] else "no"]
                     for p, c in comps.items()])

    # 6. quality vs cost
    d.h(2, "5. Quality vs cost")
    if prim:
        svg = scatter_svg([(P[p]["name"], P[p]["cost_per_1k_usd"], P[p]["metrics"].get(prim, {}).get("mean")) for p in P],
                          "Cost per 1k queries (USD, log scale)", info[prim][0], [P[p]["name"] for p in sc.get("pareto", [])])
        if svg:
            d.svg(svg)
        d.p("Pareto frontier (no other provider is both cheaper and better): " +
            (", ".join(P[p]["name"] for p in sc.get("pareto", [])) or "n/a"))
        d.table(["Provider", f"{info[prim][0]} per $1"],
                [[P[p]["name"], f3(P[p]["metrics"].get(prim, {}).get("mean", 0) / (P[p]["cost_per_1k_usd"] / 1000))
                  if P[p]["cost_per_1k_usd"] else "–"] for p in ranking])

    # 7. latency & reliability
    d.h(2, "6. Latency and reliability")
    d.table(["Provider", "p50 ms", "p95 ms", "p99 ms", "Success rate", "Empty-result rate", "Mean results", "Unique domains"],
            [[P[p]["name"], fms(P[p]["latency_p50_ms"]), fms(P[p]["latency_p95_ms"]), fms(P[p]["latency_p99_ms"]),
              fpct(P[p]["success_rate"]), fpct(P[p]["empty_rate"]), f"{P[p]['mean_results']:.1f}", P[p]["unique_domains"]]
             for p in sorted(P, key=lambda p: P[p]["latency_p50_ms"] or 1e12)])

    # 8. slices
    d.h(2, "7. Slice breakdown")
    sl = sc.get("slices", {})
    if sl:
        d.table(["Slice (n)"] + [P[p]["name"] for p in ranking],
                [[f"{t} ({max(v['n'] for v in sl[t].values())})"] + [f3(sl[t].get(p, {}).get("mean")) for p in ranking]
                 for t in sl if sl[t]])
        d.p(f"Metric: {info[prim][0]}. Slices with fewer than 30 queries are indicative only.")
    else:
        d.p("_(no tags in dataset)_")

    # 9. overlap
    d.h(2, "8. Result overlap")
    ov = sc.get("overlap_jaccard", {})
    if ov:
        names = ranking
        grid = []
        for a in names:
            row = [P[a]["name"]]
            for b in names:
                if a == b:
                    row.append("–")
                else:
                    v = ov.get(f"{a}|{b}", ov.get(f"{b}|{a}"))
                    row.append(f"{v:.2f}" if v is not None else "–")
            grid.append(row)
        d.table(["Top-k Jaccard"] + [P[p]["name"] for p in names], grid)
        high = [(pair, v) for pair, v in ov.items() if v >= 0.5]
        d.p("High overlap (≥0.5) suggests a shared underlying index: " +
            (", ".join(f"{P[x.split('|')[0]]['name']}–{P[x.split('|')[1]]['name']} ({v:.2f})" for x, v in high) or "none"))

    # 10. qualitative
    d.h(2, "9. Qualitative observations")
    d.raw_md(notes.get("qualitative observations",
                       "<!-- AGENT: read 10–20 raw results per provider in results.jsonl (incl. worst-scoring queries) "
                       "and describe failure modes with example queries -->"))

    # 11. public benchmarks
    d.h(2, "10. Public benchmarks and vendor claims")
    pb = land.get("public_benchmarks", [])
    if pb:
        d.table(["Benchmark", "Publisher", "Publisher is vendor?", "Measures"],
                [[b.get("name"), b.get("publisher", "–"), "yes" if b.get("publisher_is_vendor") else "no",
                  b.get("what_it_measures", "")] for b in pb])
    else:
        d.p("_(none recorded)_")

    # 12. limitations
    d.h(2, "11. Limitations and threats to validity")
    lim = [
        "Results reflect a single time window; search APIs change their indexes and ranking frequently.",
        "Answer-string matching under-counts paraphrased answers; LLM judges have known biases (length, domain authority).",
        "Providers were called on the settings listed in Methodology; other tiers or modes may behave differently.",
    ]
    unver = [P[p]["name"] for p in P if not P[p]["verified"]]
    if unver:
        lim.append("Adapters not marked verified: " + ", ".join(unver) + ".")
    if meta.get("skipped"):
        lim.append("Skipped providers: " + "; ".join(f"{k_}: {v}" for k_, v in meta["skipped"].items()) + ".")
    d.ul(lim)
    if "limitations" in notes:
        d.raw_md(notes["limitations"])

    # 13. trust
    d.h(2, "12. Evidence and verification")
    lv = {p: meta.get("provider_settings", {}).get(p, {}).get("evidence_level", "?") for p in ranking}
    d.p("Every response was recorded verbatim (API keys removed) under `evidence/raw/` and every number in this "
        "report is recomputed from it by `verify.py`. The bundle's `manifest.json` lists the SHA-256 of every file "
        "and is signed with the author's SSH key.")
    d.table(["Provider", "Evidence level", "Meaning"],
            [[P[p]["name"], lv[p], {"raw-http": "raw HTTP response bodies, re-parsed by the verifier",
                                    "raw-mcp": "raw MCP tool results, re-parsed by the verifier",
                                    "adapter-output": "output of a custom adapter, not the wire response (weaker)"}
              .get(lv[p], "")] for p in ranking])
    d.raw_md("```\npython3 scripts/verify.py BUNDLE --github <author-handle>   # integrity + signature + full recompute\n"
             "python3 scripts/replicate.py --bundle BUNDLE --n 50 --out MY_REPLICATION   # rerun a sample with your own keys\n```")

    # 14. repro
    d.h(2, "13. Reproducibility")
    d.ul([f"tool-benchmark v{meta.get('skill_version')}; providers config sha256 {meta.get('providers_hash')}; "
          f"dataset sha256 {meta.get('dataset_hash')}.",
          "Sessions: " + "; ".join(f"{s['started']}→{s['ended']} ({s['calls']} calls, {s['failed']} failed)" for s in sessions)])
    d.raw_md("```\npython3 scripts/bench.py run --providers RUN/providers.json --dataset RUN/dataset.jsonl --out NEW_RUN "
             f"--k {k}\npython3 scripts/judge.py --run RUN\npython3 scripts/score.py --run RUN\n"
             "python3 scripts/report.py --run RUN --landscape landscape.json\n```")

    md, ht = d.to_md(), d.to_html(title)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(md)
    with open(os.path.join(out_dir, "report.html"), "w", encoding="utf-8") as f:
        f.write(ht)
    print(f"wrote {out_dir}/report.md and {out_dir}/report.html")


if __name__ == "__main__":
    main()
