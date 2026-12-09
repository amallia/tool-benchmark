# Security policy

tool-benchmark runs on people's machines, handles API keys, and produces artifacts others rely on, so security reports
are very welcome.

**Report privately** via GitHub's "Report a vulnerability" (Security tab → Advisories). Please don't open public issues for vulnerabilities.

Especially in scope:
- any way to make `verify.py` report PASS for a bundle that was altered, or signed by a different key;
- any way an API key can end up in a bundle, a log or the agent's context;
- unsafe handling of downloaded bundles (path traversal, code execution);
- the registry workflow running untrusted code from pull requests.

Known, documented limits (not vulnerabilities): an author can fabricate raw responses and still produce a consistent
bundle, and timestamps are self-reported. See `skills/tool-benchmark/references/trust-model.md`.
