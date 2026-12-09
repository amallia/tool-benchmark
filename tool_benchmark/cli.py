"""`tool-benchmark` command: one entry point for the scripts, plus install-skill and selftest."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# installed wheel: tool_benchmark/skill ; source checkout: <repo>/skills/tool-benchmark
SKILL = next(p for p in (os.path.join(HERE, "skill"), os.path.join(os.path.dirname(HERE), "skills", "tool-benchmark"))
             if os.path.isdir(p))
SCRIPTS = os.path.join(SKILL, "scripts")

COMMANDS = {  # cli verb -> (script, args prefix)
    "run": ("bench.py", ["run"]), "check": ("bench.py", ["check"]), "dataset": ("datasets.py", []),
    "judge": ("judge.py", []), "score": ("score.py", []), "report": ("report.py", []),
    "seal": ("seal.py", ["seal"]), "export": ("seal.py", ["export"]), "verify": ("verify.py", []),
    "replicate": ("replicate.py", []),
}

USAGE = """tool-benchmark <command> [args]   (each command takes --help)

  run | check | dataset | judge | score | report | seal | export | verify | replicate
  mcp                     start the local MCP server (stdio)
  install-skill [--claude] [--codex] [--dest DIR]   copy the agent skill into your agent's skills folder
  selftest                run the whole pipeline on mock providers and verify it (no keys, ~20s)
  path                    print where the skill and scripts live
"""


def install_skill(args):
    dests = []
    if "--dest" in args:
        dests.append(args[args.index("--dest") + 1])
    if "--claude" in args or not dests and "--codex" not in args:
        dests.append(os.path.expanduser("~/.claude/skills/tool-benchmark"))
    if "--codex" in args:
        dests.append(os.path.expanduser("~/.codex/skills/tool-benchmark"))
    for d in dests:
        if os.path.exists(d):
            shutil.rmtree(d)
        shutil.copytree(SKILL, d, ignore=shutil.ignore_patterns("__pycache__"))
        print(f"installed skill -> {d}")


def selftest():
    tmp = tempfile.mkdtemp(prefix="tb-selftest-")
    run = os.path.join(tmp, "RUN")
    py = sys.executable
    steps = [
        ["bench.py", "run", "--providers", os.path.join(SKILL, "templates/mock/providers.json"),
         "--dataset", os.path.join(SKILL, "examples/mock_dataset.jsonl"), "--out", run, "--limit", "60", "--concurrency", "8"],
        ["score.py", "--run", run],
        ["report.py", "--run", run, "--landscape", os.path.join(SKILL, "examples/landscape.example.json"), "--title", "selftest"],
        ["seal.py", "seal", "--run", run, "--unsigned"],
        ["verify.py", run],
    ]
    for s in steps:
        r = subprocess.run([py, os.path.join(SCRIPTS, s[0])] + s[1:], capture_output=True, text=True)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            sys.exit(f"selftest failed at {s[0]}")
        if s[0] == "verify.py":
            print(r.stdout)
    print(f"selftest OK (unsigned bundle at {run}; real runs are signed with your SSH key)")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "mcp":
        from tool_benchmark import mcp_server  # noqa: F401  (installed) or fall back to source
        mcp_server.main()
    elif cmd == "install-skill":
        install_skill(rest)
    elif cmd == "selftest":
        selftest()
    elif cmd == "path":
        print(f"skill:   {SKILL}\nscripts: {SCRIPTS}")
    elif cmd in COMMANDS:
        script, prefix = COMMANDS[cmd]
        sys.exit(subprocess.call([sys.executable, os.path.join(SCRIPTS, script)] + prefix + rest))
    else:
        print(USAGE)
        sys.exit(f"unknown command: {cmd}")


if __name__ == "__main__":
    main()
