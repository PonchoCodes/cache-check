#!/usr/bin/env python3
"""PostToolUse hook: shorten long output from tests, builds and installs.

Keeps the start, the end and every line that looks like an error. The full
output is saved to a file, and Claude is told where. Other commands are never touched.
"""
import json
import os
import re
import sys
import tempfile

LIMIT = 6_000
HEAD, TAIL, MIDDLE = 1_000, 3_000, 1_500
NOISY = re.compile(
    r"(?:^|&&|;|\|\||\n)\s*(?:\w+=\S+\s+)*(?:sudo\s+)?(?:"
    r"(?:npm|pnpm|yarn|bun)\s+(?:ci|i|install|add|test|run\s+(?:test|build|lint)\S*|build)\b"
    r"|(?:npx\s+)?(?:jest|vitest|tsc|eslint|playwright\s+test)\b"
    r"|(?:python3?\s+-m\s+)?(?:pytest|unittest)\b|pip3?\s+install\b|(?:uv|poetry)\s+(?:sync|install|add)\b"
    r"|cargo\s+(?:build|test|check|clippy)\b|go\s+(?:test|build)\b|make\b|mvn\b|(?:\./)?gradlew?\b"
    r"|docker\s+(?:build|compose\s+build)\b|brew\s+install\b|apt(?:-get)?\s+install\b|xcodebuild\b)")
ERROR = re.compile(r"error|fail|exception|traceback|assert|panic|warn", re.I)


def trim(text, saved):
    head, tail, middle = text[:HEAD], text[-TAIL:], text[HEAD:-TAIL]
    found, used = [], 0
    for line in middle.splitlines():
        if ERROR.search(line):
            line = line[:300]
            if used + len(line) > MIDDLE:
                found.append("(more in the full output)")
                break
            found.append(line)
            used += len(line) + 1
    note = f"[cache-check cut {len(middle):,} characters here. Full output: {saved}]"
    if found:
        note += "\n[error and warning lines from the cut part]\n" + "\n".join(found)
    return f"{head}\n\n{note}\n\n{tail}"


def handle(data):
    result = data.get("tool_response")
    command = (data.get("tool_input") or {}).get("command") or ""
    if not isinstance(result, dict) or result.get("isImage") or not NOISY.search(command):
        return None
    new = dict(result)
    for key in ("stdout", "stderr"):
        text = result.get(key)
        if isinstance(text, str) and len(text) > LIMIT:
            fd, name = tempfile.mkstemp(prefix="cache-check-", suffix=".log")
            with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
                f.write(text)
            new[key] = trim(text, name)
    if new == result:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": new}}


if __name__ == "__main__":
    try:
        out = handle(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
    except Exception:
        pass
    sys.exit(0)
