---
name: tool-benchmark
description: Local-first, verifiable benchmarking of a category of APIs/tools (web search, fetch/scraping, embeddings, rerankers, any MCP server). Maps the market, runs head-to-head comparisons with raw-evidence capture, writes a standard report, and seals it into a signed bundle that anyone can verify or replicate offline. Use when asked to compare providers, benchmark APIs or MCP servers, map a tool market, or verify/replicate someone's benchmark.
---

# Tool Benchmark (local, verifiable)

**Principle: the agent orchestrates, the scripts measure.** You (the agent) never type a result, score or
report number. Every number comes from `scripts/` and is recomputable from raw evidence. Your words go only
into `landscape.json` (market facts with sources) and `notes.md` (commentary). That separation is what makes
the output trustworthy. Read `references/trust-model.md` once.

Everything runs on this machine. Prefer the **tool-benchmark MCP tools** (`benchmark_*`) when they are available;
otherwise call the scripts directly (`python3 SKILL_DIR/scripts/<name>.py`, stdlib only, Python 3.9+).
API keys live in the environment or `~/.config/tool-benchmark/.env`; never ask the user to paste a key into chat,
and never print one.

```
1 MAP     landscape.json                 (you, with web search + sources)
2 RUN     RUN/results.jsonl + evidence/  (benchmark_run)          
3 JUDGE   RUN/judgments.jsonl + evidence (benchmark_judge, optional)
4 REPORT  RUN/scores.json, report.md/html(benchmark_score, benchmark_report; commentary in notes.md)
5 SEAL    RUN/manifest.json + .sig       (benchmark_seal)  -> benchmark_verify -> benchmark_export
```

## 1. Map the market
Read `references/categories/<category>.md` (or start from `_template.md`) and `references/market-mapping.md`.
Run at least 8 searches from different angles; check each provider against its **own** docs and pricing page; record
`source_urls` and `checked_on`; flag resellers (`index: reseller`) and dead or deprecated APIs. Fill in
`meta.disclosure` (does the user work for or own a vendor in this market? Say so). Show the table and **ask once**: which
providers to include, and which keys or MCP servers the user has. This is the only mandatory checkpoint.

## 2. Configure and run
- `providers.json` (format in `references/adapters.md`): start from `templates/<category>/providers.json`.
  Prefer `http` or `mcp` adapters (raw evidence) over `python` (weaker evidence). **The user's own MCP servers are first-class
  providers**: `type: "mcp"` launches a local stdio server, `type: "mcp_http"` talks to a URL. Use them to benchmark MCP
  tools directly, or to reach APIs through MCPs the user already has configured.
- `benchmark_check` confirms which providers have keys. Smoke-test with `limit: 3`, look at the results, fix the adapters, and set
  `verified: true` only after a live success.
- Dataset: use `benchmark_dataset` (presets `simpleqa`, `frames`, `hotpotqa`, any HF dataset, or the user's own CSV/TXT,
  which stays local). Aim for at least 200 queries with tags for slices.
- `benchmark_run` (it runs in the background, so poll `benchmark_status`). It is resumable, providers are interleaved per query, and each
  response is stored verbatim with keys scrubbed. The run folder freezes `providers.json` and `dataset.jsonl`.

## 3. Judge (optional)
`benchmark_judge`: a blind, pooled LLM grader. If the data is sensitive, offer a **local judge** (`backend: openai`,
`base_url: http://localhost:11434/v1`, with a local model). Every prompt and reply is stored as evidence.

## 4. Score and report
`benchmark_score`, then read 10–20 raw results per provider (look at the worst-scoring queries too) and write
`notes.md` with sections `## Executive summary`, `## Qualitative observations`, `## Limitations`. Then run
`benchmark_report` with `landscape`, `title` and `notes`. **Never edit report.md by hand**: verification re-renders it
byte for byte. Do not call a winner when the CIs overlap; the report shows paired-bootstrap separation.

## 5. Seal, verify, share
`benchmark_seal` (`identity: "github:<handle>"` if the user has SSH keys on GitHub, so anyone can check the signature),
then `benchmark_verify` and show the user the result. `benchmark_export` produces a `.tar.gz`; with `withhold:
"raw,judge,dataset,results"` the private material stays local but remains committed by hash. Suggest publishing the
bundle wherever the user likes (a GitHub repo, a release asset, a Hugging Face dataset) together with `report.html`.

## Verifying or replicating someone else's benchmark
- `benchmark_verify` with `github: <author>` runs the 8 checks offline. Explain what PASS means, and what a bundle cannot prove
  (fabricated raw responses → only replication catches that).
- `benchmark_replicate` reruns a root-hash-seeded sample with the user's own keys and MCPs, and produces a signed
  `attestation.json` (CONFIRMED / PARTIAL / REFUTED). The author adds it under `attestations/` in their bundle.

## Ground rules
Same queries, k, region, time window and retry policy for every provider; failures count as zero; record any
setting that differs in `settings_note`; respect ToS and rate limits (stop and tell the user if terms forbid
benchmarking or publishing results); date-stamp everything.
