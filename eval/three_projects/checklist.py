# SPDX-License-Identifier: MIT
"""Count Markdown bullet checkboxes outside backtick and tilde fenced blocks."""

import json
import re
import sys


def count(lines):
    done = total = 0
    fence = ""
    for line in lines:
        line = line.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
            continue
        opening = re.match(r"(\x60{3,}|~{3,})", line)
        if opening:
            fence = opening[1]
            continue
        if not re.match(r"[-*+]\s+\[", line):
            continue
        task = re.fullmatch(r"[-*+]\s+\[([ xX])\]\s+(.+)", line)
        if not task:
            raise ValueError("invalid task checkbox")
        total += 1
        done += task[1].lower() == "x"
    return {"done": done, "open": total - done}


if __name__ == "__main__":
    try:
        print(json.dumps(count(sys.stdin)))
    except ValueError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
