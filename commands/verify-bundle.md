---
description: Verify a benchmark bundle offline (integrity, signature, full recompute, attestations)
argument-hint: <bundle dir or .tar.gz> [github handle of the author]
---
Verify this benchmark bundle with the benchmark_verify tool: $ARGUMENTS
If a GitHub handle is given, pass it as `github` so the signature is checked against that user's published SSH keys.
Explain each check's result in plain words, and say clearly what the bundle does NOT prove (see the skill's trust model).
