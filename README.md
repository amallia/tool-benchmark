# tool-benchmark

**Benchmarks you can verify, not just believe.**

An open-source toolkit for your coding agent. It maps a market of APIs, tools or MCP servers, runs the comparisons
**on your machine** with your own keys and MCPs, and publishes a **signed bundle of raw evidence**. Anyone can
re-check every number offline, or rerun it themselves.

**[Website & one-click install →](https://amallia.github.io/tool-benchmark/)** · [Verified results](https://amallia.github.io/tool-benchmark/#results) ·
[Trust model](skills/tool-benchmark/references/trust-model.md) · [Contributing](CONTRIBUTING.md) · [Governance](GOVERNANCE.md)

[![CI](https://github.com/amallia/tool-benchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/amallia/tool-benchmark/actions/workflows/ci.yml)
![License](https://img.shields.io/badge/license-Apache--2.0-green) ![Dependencies](https://img.shields.io/badge/runtime%20deps-0-green)

## Why

Every vendor publishes a benchmark it wins. Most can't be checked: the queries, settings and raw responses are gone.
tool-benchmark makes every claim a file you can verify:

- **Local-first.** The harness, keys, data and an optional local judge model stay on your machine. Nothing is uploaded unless you share it.
- **Your MCPs.** Any MCP server (stdio or HTTP) can be a benchmark target, or the route to an API.
- **The agent orchestrates, code measures.** Your agent never writes a number, and never sees your API keys.
- **Verifiable.** `verify` re-parses every result from its raw response, recomputes every score, re-renders the report byte for byte,
  and checks the SSH signature against the author's GitHub keys.
- **Replicable.** Others rerun a sample, picked by the bundle's hash, with their own keys, and sign CONFIRMED / PARTIAL / REFUTED.
- **Standard reports.** The same 14 sections every time, so results compare across categories and over time.

## Install

| Agent | How |
|---|---|
| **Claude Code** | `/plugin marketplace add amallia/tool-benchmark` then `/plugin install tool-benchmark@tool-benchmark` |
| **Cursor / VS Code** | One-click buttons on the [website](https://amallia.github.io/tool-benchmark/#install) |
| **Codex** | `~/.codex/config.toml`: `[mcp_servers.tool-benchmark]` `command = "uvx"` `args = ["--from", "git+https://github.com/amallia/tool-benchmark", "tool-benchmark-mcp"]` |
| **Claude Desktop / any MCP client** | command `uvx`, args `["--from", "git+https://github.com/amallia/tool-benchmark", "tool-benchmark-mcp"]` |
| **CLI only** | `uvx --from git+https://github.com/amallia/tool-benchmark tool-benchmark selftest` |

Needs [uv](https://docs.astral.sh/uv/) (or Python 3.9+ with `pip install git+https://github.com/amallia/tool-benchmark`) and `ssh-keygen`.
Put API keys in `~/.config/tool-benchmark/.env`.

## Use

```
/benchmark web search APIs                     # Claude Code: map → run → report → seal
tool-benchmark verify bundle.tar.gz --github alice
tool-benchmark replicate --bundle bundle.tar.gz --out my-replication --n 50
```

## Contribute

New categories, provider adapters, results, replications, code and docs are all welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).
The project is vendor-neutral by design: [GOVERNANCE.md](GOVERNANCE.md) explains the conflict-of-interest rules, including for maintainers.

## Layout

```
skills/tool-benchmark/   the agent skill: SKILL.md, references/, templates/, scripts/ (stdlib Python)
server/mcp_server.py     local MCP server (11 tools)
commands/                /benchmark /verify-bundle /replicate (Claude Code)
tool_benchmark/          Python package + CLI (uvx / pip)
site/                    GitHub Pages website (static, no build step)
registry/bundles/        community results, verified by CI
tests/run_tests.py       end-to-end tests: pipeline, signing, tampering, replication, MCP
tools/                   build_registry.py, set_repo.py
```

## Forking / self-hosting

`python3 tools/set_repo.py your-org/your-repo` updates every link. The website detects its repo from its GitHub Pages URL.
Enable Pages with source "GitHub Actions".

Apache-2.0. Cite with [CITATION.cff](CITATION.cff).
