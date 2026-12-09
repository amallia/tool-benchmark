# Category: <name>

## Seed providers (verify all)
- <segment>: provider, provider, ...

## Segments to use
## Public datasets / benchmarks (table: dataset | gold label | good for)
## Metrics (primary, secondary, ops, diagnostics)
## Comparability settings to pin

Examples of other categories this skill handles: web fetch/scraping APIs (success rate on a URL set,
content fidelity vs. reference text, JS rendering), embedding APIs (BEIR/MTEB subsets, nDCG@10, $/1M tokens),
rerankers (nDCG uplift over BM25 top-100), OCR/document parsing (text F1 / table accuracy), STT (WER), TTS (MOS via judge).
If a category needs a metric that `score.py` lacks, add it there and keep the output keys stable.
