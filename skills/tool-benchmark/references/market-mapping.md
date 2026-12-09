# Market mapping: `landscape.json` schema

```json
{
  "meta": {
    "category": "web-search",
    "scope": "Web search APIs usable by LLM agents (SERP or LLM-ready results)",
    "mapped_on": "2026-12-09",
    "author": "",
    "disclosure": "Author is affiliated with <vendor>. Settings for all providers are listed in the appendix."
  },
  "providers": [
    {
      "id": "exa",                      // short slug, also used in providers.json
      "name": "Exa",
      "website": "https://exa.ai",
      "docs": "https://docs.exa.ai",
      "pricing_url": "",
      "segment": "llm-native",          // e.g. serp-scraper | llm-native | first-party-index | metasearch | answer-engine
      "index": "own",                   // own | reseller | mixed | unknown  (whose index/model is it really?)
      "offerings": ["search", "contents", "answer"],
      "price_per_1k_usd": null,         // for the tier you will benchmark; note tier in pricing_notes
      "pricing_notes": "",
      "free_tier": "",
      "rate_limits": "",
      "features": ["full-text", "date filters", "domain filters"],
      "funding_or_owner": "",
      "testable": true,
      "not_testable_reason": "",
      "source_urls": [],
      "checked_on": "2026-12-09"
    }
  ],
  "public_benchmarks": [
    {
      "name": "SimpleQA",
      "url": "",
      "publisher": "OpenAI",
      "publisher_is_vendor": false,
      "what_it_measures": "short factual QA accuracy when answers are grounded in search",
      "claims": [{"provider": "x", "score": "..", "source": ".."}]
    }
  ]
}
```

## How to search well

- Start from the leaders' "vs" or "alternatives" pages; vendors list the competitors they actually lose deals to.
- Search package registries (`pypi <category>`, `npm <category> api`) and MCP server directories. New entrants
  often ship an SDK or MCP server before they get press coverage.
- Look for wrappers: when two providers return identical results, one probably resells the other. Note it under `index`.
- Check for deprecations and acquisitions (an API that was shut down in the last 12 months must not appear as available).
- Go for breadth first, then verify. A list of 15 to 30 candidates that you narrow down is normal.
