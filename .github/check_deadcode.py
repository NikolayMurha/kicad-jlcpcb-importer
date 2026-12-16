"""Fail CI for new findings while keeping existing diagnostics visible."""

from collections import Counter
from pathlib import Path
import re
import subprocess
import sys


def check():
    result = subprocess.run(
        ["deadcode", ".", "--no-color"], stdout=subprocess.PIPE, text=True, check=False
    )
    print(result.stdout, end="")
    if result.returncode == 0:
        return 0
    if result.returncode != 1 or not result.stdout.strip():
        return result.returncode

    baseline = Path(__file__).with_name("deadcode-baseline.txt")
    known = Counter(baseline.read_text(encoding="utf-8").splitlines())
    new = []
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"(.+?):(\d+):(\d+): (DC\d+ .+)", line)
        if not match:
            return 1  # Never silently accept unexpected scanner output.
        path, number, column, message = match.groups()
        if message.startswith("DC12 "):
            source = Path(path).read_text(encoding="utf-8").splitlines()[int(number) - 1]
            message += " " + source[int(column):].strip()
        key = f"{path}: {message}"
        if known[key]:
            known[key] -= 1
        else:
            new.append(line)
    if new:
        print("New deadcode findings", *new, sep="\n")
    return int(bool(new))


if __name__ == "__main__":
    sys.exit(check())
