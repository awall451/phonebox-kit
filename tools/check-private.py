#!/usr/bin/env python3
"""Refuse to publish if a tracked file contains something from your private list.

    check-private.py            check every file git tracks in this repository

The list is one string per line (blank lines and lines starting with # are skipped), matched without regard to
case. It lives outside this repository: in the file named by PHONEBOX_PRIVATE_PATTERNS, or else in
../phonebox-desk/private-patterns.txt. With no list there is nothing to check and the script passes.

To run it before every push:   ln -s ../../tools/check-private.py .git/hooks/pre-push

Standard library only.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
LIST = os.environ.get("PHONEBOX_PRIVATE_PATTERNS") or os.path.join(ROOT, "..", "phonebox-desk", "private-patterns.txt")


def main():
    if not os.path.isfile(LIST):
        print("check-private: no private list found; nothing checked")
        return 0
    with open(LIST, encoding="utf-8") as f:
        patterns = [l.strip().lower() for l in f if l.strip() and not l.lstrip().startswith("#")]
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
    hits = 0
    for name in filter(None, files):
        try:
            with open(os.path.join(ROOT, name), "rb") as f:
                text = f.read().decode("utf-8", "replace").lower()
        except OSError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if any(p in line for p in patterns):     # the matched string is not echoed: this output may be shared
                hits += 1
                print(f"check-private: {name}:{n} contains an entry from the private list")
    if hits:
        print(f"check-private: {hits} line(s) to clean up; not publishing")
        return 1
    print(f"check-private: clean ({len(patterns)} entries checked against {len([f for f in files if f])} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
