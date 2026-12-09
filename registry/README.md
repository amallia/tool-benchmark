# Results registry

The results page lists bundles submitted here. **Nothing is computed by the website**: CI downloads each bundle, checks
its hash, verifies its signature against your GitHub SSH keys and recomputes everything that can be recomputed. The same
check runs again on every site build, weekly.

## Submit a result

1. Run your benchmark and seal it with your GitHub identity:
   `tool-benchmark seal --run RUN --identity github:<you>` (signs with `~/.ssh/id_ed25519`. The matching public key must be
   listed at `https://github.com/<you>.keys`, which it is if you use it for GitHub SSH.)
2. Export and publish the bundle anywhere with a stable HTTPS URL, such as a GitHub release asset:
   `tool-benchmark export --run RUN --out my-bench.tar.gz` (optionally `--withhold raw,judge,dataset,results`).
3. Check it the same way CI will: `tool-benchmark verify my-bench.tar.gz --github <you>`.
4. Open a pull request that adds **only** `registry/bundles/<you>-<category>-<yyyymmdd>.json`:

```json
{
  "title": "Web search APIs: SimpleQA + FRAMES, Dec 2026",
  "category": "web-search",
  "author": {"github": "your-handle", "name": "Your Name"},
  "bundle_url": "https://github.com/you/bench/releases/download/v1/my-bench.tar.gz",
  "bundle_sha256": "<sha256sum of the .tar.gz>",
  "root": "<root from manifest.json>",
  "report_url": "https://you.github.io/bench/report.html",
  "description": "One paragraph on scope and setup.",
  "disclosure": "None. / I work for X.",
  "tags": ["simpleqa", "frames"]
}
```

CI runs the verifier from the main branch (never from your PR), and rejects a PR that changes anything else.

## Attestations
To add a replication to an existing result, the bundle's author adds the attestation under `attestations/` in the
bundle, re-exports it (the root doesn't change, since attestations aren't sealed), and updates `bundle_sha256` in the entry.
