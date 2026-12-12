#!/usr/bin/env python3
"""Make the zip for ContentDB: only the game, as it is in the last commit."""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAME = "games/smolrunner"


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=ROOT / "dist/smolrunner.zip", help="default: %(default)s")
    output = ap.parse_args().output.resolve()
    changes = git("status", "--porcelain", "--untracked-files=all", "--", GAME)
    if changes:
        sys.exit(f"These changes are not committed, so they would be missing:\n{changes}")
    output.parent.mkdir(parents=True, exist_ok=True)
    git("archive", "--format=zip", f"--output={output}", f"HEAD:{GAME}")
    print(output)


if __name__ == "__main__":
    main()
