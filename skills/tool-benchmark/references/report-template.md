# Standard report structure

`report.py` always produces these sections in this order. The goal is that a reader who has seen one
report can find anything in the next one, whatever the category.

1. **Title block**: category, date of run, author, disclosure (conflicts of interest), and the version of this skill.
2. **Executive summary**: 3 to 5 bullets. The best result for each headline metric, with the CI, and whether it is
   statistically separated from the second; the best value (quality per dollar); the fastest. Auto-drafted, then edited by the agent.
3. **Market map**: a table of every provider found (testable or not): segment, own index or reseller, price per 1k, free tier, tested yes or no and why.
4. **Methodology**: datasets (source, size, slices), query sampling, k, settings per provider, run window,
   retry/timeout policy, metrics definitions, judge model and prompt hash (if used).
5. **Headline results**: one table, one row per provider: main quality metrics with 95% CI, success rate,
   p50/p95 latency, cost per 1k queries. Sorted by the primary metric.
6. **Quality vs cost**: a scatter plot (HTML) plus the providers on the Pareto frontier.
7. **Latency and reliability**: p50/p95/p99, error and timeout rate, empty-result rate.
8. **Slice breakdown**: the primary metric per tag (freshness, multi-hop, ...) for each provider.
9. **Result overlap**: pairwise Jaccard of top-k URLs. This shows which providers likely share an index.
10. **Qualitative observations**: written by the agent from raw results; failure modes, with example queries.
11. **Public benchmarks and vendor claims**: what others have published, and how it compares with this run.
12. **Limitations and threats to validity**.
13. **Evidence and verification**: the evidence level of each provider, and the commands to verify and replicate.
14. **Reproducibility appendix**: config hash, dataset hash, run timestamps, script version, commands to rerun.

The signed `manifest.json` (root hash, signer fingerprint) sits next to the report in the bundle. The report cannot
contain its own hash, so always share the report together with its bundle, or quote the root hash beside it.
