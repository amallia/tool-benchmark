# Contributing

Thanks for helping. tool-benchmark only works if it's built in the open by people with different interests:
researchers, builders, buyers, and vendors. Every kind of contribution counts.

## Ways to contribute

| You want to… | Do this |
|---|---|
| Benchmark something new | Open a **[new category](../../issues/new?template=new-category.yml)** issue, then a PR adding `skills/tool-benchmark/references/categories/<category>.md` (+ `templates/<category>/providers.json`). Start from `_template.md`. |
| Add or fix a provider adapter | Open a **[provider adapter](../../issues/new?template=provider-adapter.yml)** issue or send a PR to `templates/<category>/providers.json`. New adapters land as `"verified": false`. |
| Mark an adapter verified | Run it live (`tool-benchmark check` + a 3-query smoke run) and comment on the PR with the output. If you don't work for that vendor, a maintainer flips `verified` to true. |
| Publish a result | See [registry/README.md](registry/README.md): one JSON file per bundle, verified by CI. |
| Replicate someone's result | `tool-benchmark replicate --bundle <url> --out MY_RUN`, then open a **[replication](../../issues/new?template=replication.yml)** issue with your signed `attestation.json(.sig)`. |
| Improve the code | Small focused PRs. Run `python3 tests/run_tests.py` first. |
| Improve the docs or site | `site/` is plain HTML/CSS/JS with no build step. Open `site/index.html` locally. |

## Ground rules for code

- **Stdlib only.** No runtime dependencies, so anyone can audit what runs on their machine.
- **Determinism.** Anything that feeds a number in the report must be reproducible bit-for-bit from the bundle
  (fixed seeds, sorted keys). `verify.py` enforces this. If you change scoring, the tests will tell you.
- **Scoring changes change the code fingerprint.** That's intended: bundles record which code produced them.
  Note scoring changes in `CHANGELOG.md`.
- **Never weaken a verification check without a design discussion** in GitHub Discussions first.

## Vendor contributions

Vendors are welcome and encouraged to contribute adapters for their own APIs and to submit results. To keep
things credible (see [GOVERNANCE.md](GOVERNANCE.md)):
- disclose your affiliation in the PR description and in any bundle's `landscape.json → meta.disclosure`;
- your adapters are verified, and your registry entries and changes to your own category pack are reviewed,
  by someone outside your company.

## Development

```
python3 tests/run_tests.py            # full end-to-end suite (~20s, needs ssh-keygen)
python3 -m tool_benchmark.cli selftest
python3 tools/build_registry.py       # verify all registry entries locally
```

By contributing you agree your contributions are licensed under Apache-2.0 and that you follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
