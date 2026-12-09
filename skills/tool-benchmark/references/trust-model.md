# Trust model

Goal: a reader who does not trust the author, the agent, or any server can check a benchmark claim themselves,
offline, and rerun it. Everything runs on the author's machine; nothing is uploaded unless they choose to share
the bundle.

## Who is trusted for what

| Actor | Trusted to | Not trusted to |
|---|---|---|
| The agent (Claude, Codex, ...) | orchestrate, write adapters, write commentary in notes.md | produce any number. Numbers come only from scripts, and the agent never sees API keys (the MCP server loads them from `~/.config/tool-benchmark/.env`) |
| The scripts (this plugin) | call providers, record, score, render, sign | the code is open and small; verifiers run their own copy |
| The author | run the benchmark honestly | edit results: every edit is caught (see below) |
| Providers | return what they return | nothing; their raw responses are kept as evidence |

## Layers of verification (`verify.py`)

1. **Integrity**: every file's SHA-256 is in `manifest.json`, and the root hash covers all of them.
2. **Authorship**: `manifest.json.sig` is an OpenSSH signature (`ssh-keygen -Y sign`, namespace `tool-benchmark`).
   Verifiers check it against keys *they* trust: `--github <handle>` uses `github.com/<handle>.keys`. No PKI or accounts are needed.
3. **Evidence**: every row of results is re-parsed from the raw response body stored under `evidence/raw/<sha256>.json`.
   An edited result row no longer matches its body.
4. **Judge**: every LLM grade is re-parsed from the stored prompt and reply under `evidence/judge/`.
5. **Scores**: metrics, CIs (fixed-seed bootstrap), paired tests and ranking are recomputed and compared exactly.
6. **Report**: `report.md` is re-rendered from the sealed inputs and compared byte for byte. Commentary goes in `notes.md`, which is sealed too.
7. **Timeline**: call timestamps fall inside the recorded sessions, before sealing.
8. **Replication**: independent people rerun a sample with their own keys, and sign CONFIRMED / PARTIAL / REFUTED attestations.

## What this does NOT prove, and how to close each gap

- **Fabricated raw responses.** An author who forges response bodies, re-scores and re-signs passes checks 1–7.
  Only replication (8) catches this. The sample is seeded by the bundle's root hash, so the author cannot know in advance which
  queries will be rechecked, and the replicator cannot cherry-pick them. A claim with several independent CONFIRMED attestations is strong;
  a claim with none is the author's word plus a consistent paper trail.
- **Time.** Timestamps are self-reported. To prove a bundle existed by a date, timestamp the root externally, e.g.
  OpenTimestamps (`ots stamp manifest.json`) or a signed git tag pushed to a public repo.
- **Custom adapters** (`evidence_level: adapter-output`) record the adapter's output, not the response as it came off the wire.
  Prefer `http` or `mcp` adapters; the report labels each provider's evidence level.
- **Drift.** APIs change. A replication months later can legitimately differ; attestations record both dates.
- **Benchmark design bias** (query choice, k, settings). Integrity checks cannot catch this. Disclosure, frozen configs and the fixed
  report structure make it visible so that readers can judge it.

## Privacy

- API keys: never written. Values of every `${VAR}` used by a provider are scrubbed from requests, responses and errors.
- Private queries or data: `seal.py export --withhold raw,judge,dataset,results` shares the signed manifest, scores and report,
  while the withheld files stay local and committed by hash. Show them later to an auditor; they will match byte for byte.
- Judging: `--backend openai --base-url http://localhost:11434/v1` uses a local model (Ollama, llama.cpp, vLLM, LM Studio),
  so no query or result leaves the machine except the calls to the providers under test.
- The agent's own model may run in the cloud. It sees what it reads (configs, summaries, the results it inspects for
  commentary), but never keys, and it never handles the raw measurement path.
