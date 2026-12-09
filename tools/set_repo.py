#!/usr/bin/env python3
"""Point every link at your fork/org: python3 tools/set_repo.py my-org/tool-benchmark"""
import os
import sys

if len(sys.argv) != 2 or "/" not in sys.argv[1]:
    sys.exit("usage: set_repo.py OWNER/REPO")
owner, repo = sys.argv[1].split("/", 1)
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
n = 0
for dp, dns, fns in os.walk(root):
    dns[:] = [d for d in dns if d not in (".git", "__pycache__")]
    for fn in fns:
        if not fn.endswith((".md", ".json", ".yml", ".toml", ".py", ".js", ".html", ".cff")) or fn == "set_repo.py":
            continue
        p = os.path.join(dp, fn)
        s = open(p, encoding="utf-8").read()
        t = s.replace("OWNER/tool-benchmark", f"{owner}/{repo}").replace("OWNER.github.io/tool-benchmark", f"{owner}.github.io/{repo}")
        if t != s:
            open(p, "w", encoding="utf-8").write(t)
            n += 1
print(f"updated {n} files -> {owner}/{repo}")
