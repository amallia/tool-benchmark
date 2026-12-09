# Governance

## Principles
1. **Neutrality.** The tool, the methodology and the site favor no vendor. That includes vendors whose people maintain it.
2. **Evidence over authority.** A result is credible because anyone can verify and replicate it, not because of who published it.
3. **Open decisions.** Methodology and roadmap are discussed in public (GitHub Discussions); decisions and their reasons are written down.

## Roles
- **Contributors:** anyone who opens an issue, PR, replication or result.
- **Maintainers:** review and merge. They're listed in `MAINTAINERS.md` with their affiliations.
  New maintainers are nominated by an existing maintainer after sustained contributions, and accepted by lazy consensus (7 days, no objection).
- **Steering group** (once there are 5+ maintainers): at most 2 people from any one company. It resolves disputes and owns the methodology.

## Conflict-of-interest rules
- Maintainers declare their employer and any vendor in a benchmarked category they work for, advise or hold equity in.
- **No one merges a PR that touches their own company's adapter, category entry or registry result.** The review must come
  from someone unaffiliated with that company.
- Changes to scoring, metrics or verification (`score.py`, `verify.py`, `judge.py`, `trust.py`) need approval from two
  maintainers from different companies.
- The project's own example bundles never use real vendors unless they are reproduced by an unaffiliated replicator.

## Decisions
- Day-to-day: lazy consensus on PRs.
- Methodology changes: an RFC in GitHub Discussions (category "RFC"), open for at least 14 days, summarized when decided.
- If consensus fails: a vote of maintainers (later the steering group), simple majority, recorded in the discussion.

## Registry policy
- Listed results must pass `tools/build_registry.py`: the hash matches, the signature verifies against the author's GitHub keys, and
  every check that can run passes. The site rebuilds weekly, and results that stop verifying are unlisted automatically.
- A result is never removed for being unfavorable to anyone. It's removed only if it fails verification, violates a provider's
  terms (on the provider's request, with evidence), or violates the Code of Conduct.
- REFUTED attestations are shown next to the result, never hidden.
