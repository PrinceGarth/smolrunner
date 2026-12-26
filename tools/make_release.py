#!/usr/bin/env python3
"""Make the zip for ContentDB: only the game, as it is in the last commit."""
import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAME = [".cdb.json", "CREDITS.md", "LICENSE", "LICENSE-Apache-2.0.txt", "game.conf", "menu", "minetest.conf", "mods",
        "screenshot.png", "settingtypes.txt"]
# The main README is about the launcher and the helper, which are not in the package.
README = "docs/README-contentdb.md"


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=ROOT / "dist/smolrunner.zip", help="default: %(default)s")
    output = ap.parse_args().output.resolve()
    changes = git("status", "--porcelain", "--untracked-files=all", "--", *GAME, README)
    if changes:
        sys.exit(f"These changes are not committed, so they would be missing:\n{changes}")
    output.parent.mkdir(parents=True, exist_ok=True)
    git("archive", "--format=zip", f"--output={output}", "HEAD", "--", *GAME)
    with zipfile.ZipFile(output, "a", zipfile.ZIP_DEFLATED) as package:
        package.writestr("README.md", git("show", f"HEAD:{README}"))
    print(output)


if __name__ == "__main__":
    main()
