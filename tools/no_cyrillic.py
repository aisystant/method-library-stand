"""Fail when Cyrillic letters appear in file names or text files under the given paths.

The stand is English-only: code, prompts, scenarios and run records. Used by the
no-Cyrillic gate on every push and by the run workflow before it commits records.

Usage: python3 tools/no_cyrillic.py [path ...]   (default: the repository root)
"""
import re
import sys
from pathlib import Path

CYRILLIC = re.compile("[" + chr(0x0400) + "-" + chr(0x052F) + "]")
SKIP_DIRS = {".git"}


def files(root):
    if root.is_file():
        yield root
        return
    for path in sorted(root.rglob("*")):
        if path.is_file() and not SKIP_DIRS.intersection(path.parts):
            yield path


def findings(root):
    for path in files(root):
        if CYRILLIC.search(str(path.relative_to(root) if root.is_dir() else path.name)):
            yield f"{path}: Cyrillic in the file or folder name"
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary file: only its name is checked
        for number, line in enumerate(text.splitlines(), start=1):
            if CYRILLIC.search(line):
                yield f"{path}:{number}: {line.strip()[:120]}"
                break


def main():
    roots = [Path(p) for p in sys.argv[1:]] or [Path(__file__).resolve().parent.parent]
    found = [f for root in roots for f in findings(root)]
    for line in found:
        print(line)
    if found:
        sys.exit(f"{len(found)} file(s) contain Cyrillic; this repository is English-only.")
    print("No Cyrillic found.")


if __name__ == "__main__":
    main()
