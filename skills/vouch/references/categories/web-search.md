# Category: Web Search APIs

The names below are a **starting list from memory, not verified**. Phase 1 must still check every one of them
(existence, pricing, endpoints) and search for new entrants. This market changes every quarter.

## Seed providers (verify all)
- LLM-native / agent search: Exa, Tavily, Parallel, Linkup, Perplexity (Search API), You.com, Valyu, Seltz, Jina (s.jina.ai), Firecrawl (search endpoint)
- Own web index with a classic SERP API: Brave Search API, Mojeek, Kagi
- SERP scrapers or resellers of Google/Bing: Serper, SerpAPI, SearchAPI.io, DataForSEO, Bright Data SERP, ScrapingDog
- Legacy or deprecated (check their status): Bing Web Search API (retired 2025), Google Custom Search JSON API (restricted)

## Segments to use
`first-party-index`, `llm-native`, `serp-scraper`, `metasearch`, `answer-engine`.
Comparisons are fairest **within** a segment; you can still report everything, but label each provider's segment.

## Public datasets (pick a mix)
| Dataset | Gold label | Good for |
|---|---|---|
| SimpleQA | short answers | factual recall; `answer_hit@k`, and judge-graded answer support |
| FRAMES | answers + wiki links | multi-hop retrieval; `url_recall@k` |
| HotpotQA (dev, distractor-free) | answers + supporting Wikipedia titles | multi-hop |
| Natural Questions / MS MARCO | answers / passages | head queries |
| FreshQA (or a self-built recent-events set) | answers with dates | freshness |
| BrowseComp | hard answers | agentic, deep research (expensive; sample it) |
| Custom: the user's own query log | judge only | realism, which matters most for a buyer |

Use `scripts/datasets.py` to convert these into `dataset.jsonl`. Always sample with a fixed seed.

## Metrics
- Primary: **judge nDCG@10** (0–3 graded relevance from the LLM judge), **answer_hit@10** (gold answer string found in the top-10 title/snippet)
- When there are gold URLs: **url_recall@10**, **MRR**
- For answer-engine APIs: the **answer accuracy** that the judge grades
- Ops: success rate, empty-result rate, latency p50/p95/p99, **cost per 1k queries**
- Diagnostics: top-10 URL overlap (Jaccard) between providers, domain diversity, snippet length

## Comparability settings to pin
k=10; language en and region us unless the study is about locale; no date or domain filters; for "depth"
modes, either compare them tier by tier or list each mode as its own provider; turn content fetching off unless
the snippets themselves are what you are evaluating (and if so, record the snippet length).
