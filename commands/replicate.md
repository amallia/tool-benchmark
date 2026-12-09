---
description: Independently replicate someone's benchmark with your own keys and sign a verdict
argument-hint: <bundle dir or .tar.gz> [sample size]
---
Replicate this benchmark with the benchmark_replicate tool: $ARGUMENTS
First run benchmark_check on the bundle's providers.json to see which providers I have keys for; replicate only
those (copy providers.json, keep only the ready ones, pass it as `providers`). Default n=50. When it finishes,
report the verdict per provider and tell me how to send attestation.json(.sig) back to the author.
