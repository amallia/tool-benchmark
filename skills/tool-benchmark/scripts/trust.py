"""Hashing, manifests and SSH signatures (stdlib + the ssh-keygen that ships with macOS/Linux/Windows).

Why SSH signatures: everyone already has a key, GitHub publishes public keys at
https://github.com/<user>.keys, and `ssh-keygen -Y verify` works offline. No accounts, no cloud.
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request

FORMAT = "tool-benchmark-bundle/1"
NAMESPACE = "tool-benchmark"
# files that live next to the manifest but are not covered by its root
UNSEALED = {"manifest.json", "manifest.json.sig", "verification.json"}
UNSEALED_DIRS = ("attestations/", ".logs/")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_files(run):
    out = []
    for root, _, files in os.walk(run):
        for fn in files:
            rel = os.path.relpath(os.path.join(root, fn), run).replace(os.sep, "/")
            if rel in UNSEALED or rel.startswith(UNSEALED_DIRS) or "__pycache__" in rel:
                continue
            out.append(rel)
    return sorted(out)


def compute_root(entries):
    """entries: [{"path","sha256"}] -> root hash over the sorted list (order-independent, tamper-evident)."""
    h = hashlib.sha256()
    for e in sorted(entries, key=lambda e: e["path"]):
        h.update(f"{e['path']}\0{e['sha256']}\n".encode())
    return h.hexdigest()


def code_hash():
    """Fingerprint of the measuring/scoring code itself, so verifiers know which version produced a bundle."""
    d = os.path.dirname(os.path.abspath(__file__))
    h = hashlib.sha256()
    for fn in sorted(f for f in os.listdir(d) if f.endswith(".py")):
        h.update(fn.encode() + b"\0")
        with open(os.path.join(d, fn), "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def utcnow():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ ssh signatures
def have_ssh_keygen():
    return shutil.which("ssh-keygen") is not None


def default_key():
    for name in ("id_ed25519", "id_ecdsa", "id_rsa"):
        p = os.path.expanduser(f"~/.ssh/{name}")
        if os.path.exists(p) and os.path.exists(p + ".pub"):
            return p
    return None


def pubkey_of(key):
    with open(key + ".pub") as f:
        return f.read().strip()


def fingerprint(pub):
    with tempfile.NamedTemporaryFile("w", suffix=".pub", delete=False) as t:
        t.write(pub + "\n")
    try:
        out = subprocess.run(["ssh-keygen", "-lf", t.name], capture_output=True, text=True)
        return out.stdout.split()[1] if out.returncode == 0 else None
    finally:
        os.unlink(t.name)


def sign(path, key):
    """Writes <path>.sig. Requires the private key (may prompt for its passphrase / use ssh-agent)."""
    sig = path + ".sig"
    if os.path.exists(sig):
        os.unlink(sig)
    r = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", key, "-n", NAMESPACE, path], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ssh-keygen sign failed: " + r.stderr.strip())
    return sig


def github_keys(user):
    with urllib.request.urlopen(f"https://github.com/{user}.keys", timeout=20) as r:
        return [line.strip() for line in r.read().decode().splitlines() if line.strip()]


def verify_sig(path, identity, pubkeys):
    """True if <path>.sig was made by one of pubkeys. identity is the label written in allowed_signers."""
    with tempfile.NamedTemporaryFile("w", delete=False) as t:
        for k in pubkeys:
            t.write(f'{identity} namespaces="{NAMESPACE}" {k}\n')
    try:
        with open(path, "rb") as f:
            r = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", t.name, "-I", identity, "-n", NAMESPACE,
                                "-s", path + ".sig"], stdin=f, capture_output=True, text=True)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    finally:
        os.unlink(t.name)


def load_allowed_signers(path):
    """Standard OpenSSH allowed_signers file -> {identity: [pubkey,...]}."""
    out = {}
    for line in open(path):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        ident = parts[0]
        key = " ".join(p for p in parts[1:] if not p.startswith("namespaces="))
        out.setdefault(ident, []).append(key)
    return out


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")
