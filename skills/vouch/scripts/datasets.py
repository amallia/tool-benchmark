#!/usr/bin/env python3
"""Build dataset.jsonl from public benchmarks or your own files.

Every output row: {"id", "query", "answers": [...], "relevant_urls": [...], "tags": [...], "source"}

usage:
  datasets.py preset simpleqa --n 200 --out simpleqa.jsonl [--seed 7]
  datasets.py preset frames   --n 200 --out frames.jsonl
  datasets.py preset hotpotqa --n 200 --out hotpot.jsonl
  datasets.py hf --dataset ORG/NAME --config default --split test --query-field question \
                 --answer-field answer [--url-field links] --n 200 --out x.jsonl --tag mytag
  datasets.py file my_queries.csv|.jsonl|.txt --out mine.jsonl --tag custom
      (csv/jsonl columns: query, answers (| separated), relevant_urls (| separated), tags (| separated))
  datasets.py merge a.jsonl b.jsonl --out dataset.jsonl
  datasets.py stats dataset.jsonl

Presets pull from the Hugging Face datasets-server API (no install needed). Check each dataset's
license before you publish results built on it.
"""
import argparse
import ast
import csv
import hashlib
import json
import os
import random
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_jsonl  # noqa: E402

PRESETS = {
    # field names checked against the HF dataset viewer on 2026-12-09; re-check if a preset breaks
    "simpleqa": dict(dataset="basicv8vc/SimpleQA", config="default", split="test",
                     query_field="problem", answer_field="answer", url_field="metadata", tag="factual"),
    "frames": dict(dataset="google/frames-benchmark", config="default", split="test",
                   query_field="Prompt", answer_field="Answer", url_field="wiki_links", tag="multi-hop"),
    "hotpotqa": dict(dataset="hotpotqa/hotpot_qa", config="distractor", split="validation",
                     query_field="question", answer_field="answer", url_field="supporting_facts", tag="multi-hop"),
}


def hf_rows(dataset, config, split, need, seed):
    base = "https://datasets-server.huggingface.co"
    q = urllib.parse.urlencode({"dataset": dataset, "config": config, "split": split})
    with urllib.request.urlopen(f"{base}/size?dataset={urllib.parse.quote(dataset)}", timeout=60) as r:
        size = json.loads(r.read())
    total = None
    for s in size.get("size", {}).get("splits", []):
        if s["config"] == config and s["split"] == split:
            total = s["num_rows"]
    total = total or need
    rnd = random.Random(seed)
    # sample pages randomly so we don't just take the head of the file
    offsets = sorted(rnd.sample(range(0, max(total, 1), 100), k=min(len(range(0, max(total, 1), 100)),
                                                                     max(1, need // 25 + 1))))
    rows = []
    for off in offsets:
        with urllib.request.urlopen(f"{base}/rows?{q}&offset={off}&length=100", timeout=60) as r:
            rows += [x["row"] for x in json.loads(r.read())["rows"]]
    rnd.shuffle(rows)
    return rows[:need]


def to_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x) for x in v if x]
    if isinstance(v, dict) and "title" in v and "sent_id" in v:  # HotpotQA supporting_facts
        return ["https://en.wikipedia.org/wiki/" + urllib.parse.quote(t.replace(" ", "_"))
                for t in dict.fromkeys(v["title"])]
    if isinstance(v, dict):
        urls = v.get("urls") or v.get("url") or []
        return to_list(urls)
    s = str(v).strip()
    if s.startswith("[") or s.startswith("{"):
        try:
            return to_list(ast.literal_eval(s))
        except Exception:
            pass
    return [x.strip() for x in s.split("|") if x.strip()]


def write(rows, out):
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} rows to {out}")


def convert(raw, qf, af, uf, tag, source):
    out = []
    for r in raw:
        q = str(r.get(qf) or "").strip()
        if not q:
            continue
        rid = source.split("/")[-1] + "-" + hashlib.md5(q.encode()).hexdigest()[:8]
        out.append({"id": rid, "query": q, "answers": to_list(r.get(af)) if af else [],
                    "relevant_urls": [u for u in to_list(r.get(uf)) if u.startswith("http")] if uf else [],
                    "tags": [tag] if tag else [], "source": source})
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preset")
    p.add_argument("name", choices=PRESETS)
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", required=True)
    h = sub.add_parser("hf")
    for a in ("dataset", "config", "split", "query-field", "answer-field", "url-field", "tag", "out"):
        h.add_argument("--" + a, required=a in ("dataset", "query-field", "out"))
    h.add_argument("--n", type=int, default=200)
    h.add_argument("--seed", type=int, default=7)
    fl = sub.add_parser("file")
    fl.add_argument("path")
    fl.add_argument("--out", required=True)
    fl.add_argument("--tag")
    m = sub.add_parser("merge")
    m.add_argument("paths", nargs="+")
    m.add_argument("--out", required=True)
    st = sub.add_parser("stats")
    st.add_argument("path")
    a = ap.parse_args()

    if a.cmd == "preset":
        c = PRESETS[a.name]
        raw = hf_rows(c["dataset"], c["config"], c["split"], a.n, a.seed)
        write(convert(raw, c["query_field"], c["answer_field"], c["url_field"], c["tag"], c["dataset"]), a.out)
    elif a.cmd == "hf":
        raw = hf_rows(a.dataset, a.config or "default", a.split or "test", a.n, a.seed)
        write(convert(raw, a.query_field, a.answer_field, a.url_field, a.tag, a.dataset), a.out)
    elif a.cmd == "file":
        ext = os.path.splitext(a.path)[1].lower()
        if ext == ".txt":
            raw = [{"query": line.strip()} for line in open(a.path, encoding="utf-8") if line.strip()]
        elif ext == ".csv":
            raw = list(csv.DictReader(open(a.path, encoding="utf-8")))
        else:
            raw = read_jsonl(a.path)
        rows = convert(raw, "query", "answers", "relevant_urls", a.tag, os.path.basename(a.path))
        for r, src in zip(rows, raw):
            r["tags"] += to_list(src.get("tags"))
        write(rows, a.out)
    elif a.cmd == "merge":
        seen, rows = set(), []
        for pth in a.paths:
            for r in read_jsonl(pth):
                if r["id"] not in seen:
                    seen.add(r["id"])
                    rows.append(r)
        write(rows, a.out)
    elif a.cmd == "stats":
        rows = read_jsonl(a.path)
        tags = {}
        for r in rows:
            for t in r.get("tags", []):
                tags[t] = tags.get(t, 0) + 1
        print(f"{len(rows)} queries; with answers: {sum(bool(r.get('answers')) for r in rows)}; "
              f"with gold urls: {sum(bool(r.get('relevant_urls')) for r in rows)}; tags: {tags}")


if __name__ == "__main__":
    main()
