#!/usr/bin/env python3
"""Build clean, pre-built (no Node.js required) Windows & macOS release zips."""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUDE_EXACT = {"ENV.md", "DEPLOY.md", "docs/control-panel.png"}
EXCLUDE_PREFIXES = ("data/", "scripts/windows/", "scripts/macos/", ".git/", "venv/", "__pycache__/")
LEAK_REGEXES = (
    re.compile(r"gh[po]_[A-Za-z0-9]{16,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+\\Desktop"),
    re.compile(r"SCT[0-9]{5,}T[A-Za-z0-9]{10,}"),
)
EXEC_EXTS = (".command", ".sh")


def _tracked_files():
    res = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    out = []
    for rel in res.stdout.splitlines():
        rel = rel.replace("\\", "/")
        if rel in EXCLUDE_EXACT or any(rel.startswith(p) for p in EXCLUDE_PREFIXES):
            continue
        if os.path.isfile(os.path.join(ROOT, rel)):
            out.append(rel)
    return out


def _dist_files():
    dist_root = os.path.join(ROOT, "frontend", "dist")
    if not os.path.isfile(os.path.join(dist_root, "index.html")):
        raise FileNotFoundError(f"Missing prebuilt frontend/dist/index.html at {dist_root}")
    out = []
    for dp, _, fns in os.walk(dist_root):
        for fn in sorted(fns):
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, ROOT).replace("\\", "/")
            out.append(rel)
    return out


def _read_bytes(path, force_lf=False, force_crlf=False):
    raw = open(path, "rb").read()
    if force_lf:
        raw = raw.replace(b"\r\n", b"\n")
    elif force_crlf:
        raw = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return raw


def _audit_no_leaks(entries):
    leaks = []
    for arcname, data in entries:
        try:
            txt = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for rx in LEAK_REGEXES:
            if rx.search(txt):
                leaks.append((arcname, rx.pattern))
    if leaks:
        raise RuntimeError(f"Privacy/leak check failed: {leaks}")


def _write_zip(zip_path, root_dir_name, entries):
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, data, is_exec in entries:
            full_arc = f"{root_dir_name}/{arcname}"
            zi = zipfile.ZipInfo(full_arc, date_time=(2026, 12, 14, 12, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3  # Unix permissions respected by macOS/Linux unzip
            zi.external_attr = (0o100755 if is_exec else 0o100644) << 16
            zf.writestr(zi, data)


def build_all(version, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    base_files = _tracked_files()
    dist_files = _dist_files()
    all_common = sorted(set(base_files) | set(dist_files))

    artifacts = []
    for platform_name, launcher_dir in (("windows", "scripts/windows"), ("macos", "scripts/macos")):
        entries = []
        audit_pairs = []
        for rel in all_common:
            # Skip Unix-only helper scripts in Windows zip and vice versa where redundant
            full = os.path.join(ROOT, rel)
            is_unix_script = rel.endswith(EXEC_EXTS)
            data = _read_bytes(full, force_lf=is_unix_script)
            entries.append((rel, data, is_unix_script))
            audit_pairs.append((rel, data))

        # Place platform launchers directly at archive root
        ldir_abs = os.path.join(ROOT, launcher_dir)
        for fn in sorted(os.listdir(ldir_abs)):
            full = os.path.join(ldir_abs, fn)
            if not os.path.isfile(full):
                continue
            is_bat = fn.endswith(".bat")
            is_exec = fn.endswith(EXEC_EXTS)
            data = _read_bytes(full, force_lf=is_exec, force_crlf=is_bat)
            entries.append((fn, data, is_exec))
            audit_pairs.append((fn, data))

        _audit_no_leaks(audit_pairs)

        pkg_name = f"douyin-chat-turbo-{version}-{platform_name}"
        zip_name = f"{pkg_name}.zip"
        zip_path = os.path.join(out_dir, zip_name)
        _write_zip(zip_path, pkg_name, entries)
        sha = hashlib.sha256(open(zip_path, "rb").read()).hexdigest()
        size_kb = os.path.getsize(zip_path) / 1024
        artifacts.append((zip_name, sha, size_kb, len(entries)))
        print(f"[BUILD] {zip_name}: {len(entries)} files, {size_kb:.1f} KB, sha256={sha}")

    sums_path = os.path.join(out_dir, "SHA256SUMS.txt")
    with open(sums_path, "w", encoding="utf-8", newline="\n") as f:
        for name, sha, _, _ in artifacts:
            f.write(f"{sha}  {name}\n")
    print(f"[BUILD] Wrote {sums_path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v3.0.0")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    build_all(args.version, args.out)
