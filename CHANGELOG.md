# Changelog

Scoring or verification changes are marked **[scoring]**: they change the code fingerprint recorded in bundles.

## 2.0.0
- Local-first plugin: skill, local MCP server (11 tools), and the `/benchmark`, `/verify-bundle` and `/replicate` commands.
- Raw evidence capture with secret scrubbing; providers can be `http`, `mcp`, `mcp_http`, `python` or `mock`.
- Signed bundles (OpenSSH signatures), `verify.py` with 9 checks, root-hash-seeded replication with signed attestations.
- Withheld exports for private data; local LLM judge via any OpenAI-compatible endpoint.
- Python package with `uvx` support, GitHub Pages site with one-click installs, community results registry verified in CI.
