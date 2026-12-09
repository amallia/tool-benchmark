#!/usr/bin/env python3
"""Blind LLM relevance judging.

For each query, the union of unique top-k URLs across ALL providers is pooled, shuffled and judged in one
call, so the judge never sees provider names and the same URL gets the same grade everywhere.

usage: judge.py --run RUN [--backend anthropic|openai] [--model M] [--base-url URL] [--k 10]
  Fully local judging: --backend openai --base-url http://localhost:11434/v1 --model qwen3:32b
                [--concurrency 4] [--limit N]
Grades: 3 = directly answers / is the ideal source, 2 = highly relevant, 1 = marginal, 0 = irrelevant.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import random
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import append_jsonl, norm_url, read_jsonl  # noqa: E402

PROMPT = """You are grading web search results for relevance to a query, as a careful human rater would.

Query: {query}
{gold}
For each numbered result decide:
- grade: 3 = directly answers the query or is the ideal source; 2 = highly relevant, useful; 1 = marginally relevant; 0 = irrelevant, spam, or broken
- supports_answer: true if the title/snippet itself contains the information needed to answer the query

Judge only from the title, URL and snippet shown. Do not reward a well-known domain on its own.

Results:
{items}

Reply with JSON only: {{"grades": [{{"i": 1, "grade": 0, "supports_answer": false}}, ...]}}"""

ANSWER_PROMPT = """Query: {query}
Reference answer(s): {gold}
Candidate answer: {answer}
Is the candidate answer correct and consistent with the reference? Reply JSON only: {{"correct": true|false}}"""

PROMPT_HASH = hashlib.sha256((PROMPT + ANSWER_PROMPT).encode()).hexdigest()[:10]


RUN_DIR = None


def store_exchange(backend, model, prompt, text):
    """Judge prompts and raw replies are evidence too: anyone can check grades were parsed, not invented."""
    body = json.dumps({"backend": backend, "model": model, "prompt": prompt, "response": text},
                      ensure_ascii=False, sort_keys=True).encode()
    sha = hashlib.sha256(body).hexdigest()
    d = os.path.join(RUN_DIR, "evidence", "judge")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, sha + ".json"), "wb") as f:
        f.write(body)
    return sha


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0))


def llm(backend, model, prompt):
    text = llm_text(backend, model, prompt)
    return parse_json(text), store_exchange(backend, model, prompt, text)


BASE_URL = None


def llm_text(backend, model, prompt):
    if backend == "anthropic":
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps({"model": model, "max_tokens": 2000, "temperature": 0,
                             "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                     "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read())
        text = "".join(b.get("text", "") for b in out["content"])
    else:
        # any OpenAI-compatible endpoint: OpenAI, or a LOCAL model via Ollama / llama.cpp / vLLM / LM Studio
        req = urllib.request.Request(
            (BASE_URL or "https://api.openai.com/v1").rstrip("/") + "/chat/completions",
            data=json.dumps({"model": model, "temperature": 0,
                             "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"Authorization": "Bearer " + os.environ.get("OPENAI_API_KEY", "local"),
                     "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read())
        text = out["choices"][0]["message"]["content"]
    return text


def judge_query(backend, model, row, pool):
    items = "\n".join(
        f"[{i + 1}] {r.get('title') or ''}\n    {r.get('url') or ''}\n    {(r.get('snippet') or '')[:600]}"
        for i, r in enumerate(pool))
    gold = f"Reference answer (for your context): {', '.join(row['answers'])}\n" if row.get("answers") else ""
    out, ev = llm(backend, model, PROMPT.format(query=row["query"], gold=gold, items=items))
    recs = []
    by_i = {g["i"]: g for g in out.get("grades", [])}
    for i, r in enumerate(pool):
        g = by_i.get(i + 1, {})
        recs.append({"type": "result", "query_id": row["id"], "url_norm": norm_url(r.get("url")),
                     "grade": int(g.get("grade", 0)), "supports_answer": bool(g.get("supports_answer", False)),
                     "evidence_sha256": ev, "item_index": i + 1})
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--dataset")
    ap.add_argument("--backend", default="anthropic", choices=["anthropic", "openai"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--base-url", help="OpenAI-compatible endpoint, e.g. http://localhost:11434/v1 for a local model")
    args = ap.parse_args()
    global RUN_DIR, BASE_URL
    RUN_DIR, BASE_URL = args.run, args.base_url
    model = args.model or ("claude-sonnet-4-5" if args.backend == "anthropic" else "gpt-4.1")
    data = {r["id"]: r for r in read_jsonl(args.dataset or os.path.join(args.run, "dataset.jsonl"))}
    results = [r for r in read_jsonl(os.path.join(args.run, "results.jsonl")) if r["ok"]]
    jpath = os.path.join(args.run, "judgments.jsonl")
    have = {(j["query_id"], j["url_norm"]) for j in read_jsonl(jpath) if j["type"] == "result"}
    have_ans = {(j["query_id"], j["provider"]) for j in read_jsonl(jpath) if j["type"] == "answer"}

    pools = {}
    for r in results:
        for res in r["results"][: args.k]:
            u = norm_url(res.get("url"))
            if u and (r["query_id"], u) not in have:
                pools.setdefault(r["query_id"], {}).setdefault(u, res)
    qids = list(pools)[: args.limit] if args.limit else list(pools)
    print(f"judging {sum(len(pools[q]) for q in qids)} unique results over {len(qids)} queries with {model}")

    def work(qid):
        pool = list(pools[qid].values())
        random.Random(qid).shuffle(pool)
        recs = []
        for i in range(0, len(pool), 25):  # chunk big pools
            recs += judge_query(args.backend, model, data[qid], pool[i:i + 25])
        return recs

    with cf.ThreadPoolExecutor(args.concurrency) as ex:
        for n, fut in enumerate(cf.as_completed([ex.submit(work, q) for q in qids]), 1):
            try:
                for rec in fut.result():
                    rec.update({"judge_model": model, "prompt_hash": PROMPT_HASH})
                    append_jsonl(jpath, rec)
            except Exception as e:
                print("  judge error:", e)
            if n % 20 == 0:
                print(f"  {n}/{len(qids)}")

    # generated answers (answer-engine APIs)
    for r in results:
        row = data.get(r["query_id"], {})
        if r.get("answer") and row.get("answers") and (r["query_id"], r["provider"]) not in have_ans:
            try:
                out, ev = llm(args.backend, model, ANSWER_PROMPT.format(
                    query=row["query"], gold=" | ".join(row["answers"]), answer=str(r["answer"])[:3000]))
                append_jsonl(jpath, {"type": "answer", "query_id": r["query_id"], "provider": r["provider"],
                                     "correct": bool(out.get("correct")), "judge_model": model, "evidence_sha256": ev,
                                     "prompt_hash": PROMPT_HASH})
            except Exception as e:
                print("  answer judge error:", e)
    print(f"wrote {jpath}")


if __name__ == "__main__":
    main()
