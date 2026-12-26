#!/usr/bin/env python3
"""UserPromptSubmit hook: say when /clear would save tokens.

1. The cache has expired and the conversation is big: stop the prompt once, so
   the user can /clear or /compact before paying to process it all again.
   Sending the prompt a second time goes through.
2. The prompt shares almost no words with the recent conversation: show a note.
   The prompt still goes through.

Any error means the prompt goes through untouched.
"""
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

COLD_MIN_CONTEXT = 100_000
TOPIC_MIN_CONTEXT = 60_000
TAIL_BYTES = 400_000
STOP = set(
    "this that with from have what when where which would could should about there their "
    "they them then than your into just like make made need want also some more most only "
    "over very will does done dont didnt cant please thanks using used here been being were "
    "file files code change update add fix create write read look check test tests run".split()
)


def words(text):
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}


def tail_rows(path):
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        for line in f.read().decode("utf-8", "replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and not row.get("isSidechain"):
                yield row


def inspect(path):
    """Return (context tokens, last reply time, cache lifetime, recent text)."""
    context, last, ttl, text = 0, None, 3600, []
    for row in tail_rows(path):
        if row.get("subtype") == "compact_boundary":
            context, text = 0, []
            continue
        msg = row.get("message")
        if not isinstance(msg, dict):
            continue
        text.append(json.dumps(msg.get("content"), ensure_ascii=False))
        use = msg.get("usage")
        if row.get("type") != "assistant" or not isinstance(use, dict):
            continue
        size = sum(use.get(k) or 0 for k in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        if not size:
            continue
        context = size + (use.get("output_tokens") or 0)
        made = use.get("cache_creation") or {}
        if made.get("ephemeral_1h_input_tokens"):
            ttl = 3600
        elif made.get("ephemeral_5m_input_tokens"):
            ttl = 300
        try:
            last = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            pass
    return context, last, ttl, " ".join(text)


def once(session, kind, stamp):
    """True the first time this warning comes up for this point in the session."""
    safe = re.sub(r"[^A-Za-z0-9-]", "", str(session))[:64] or "none"
    folder = Path(tempfile.gettempdir()) / f"cache-check-{os.getuid() if hasattr(os, 'getuid') else 'user'}"
    folder.mkdir(mode=0o700, exist_ok=True)
    note = folder / f"{safe}-{kind}"
    if note.exists() and note.read_text() == str(stamp):
        return False
    note.write_text(str(stamp))
    return True


def decide(data, now=None):
    now = now or time.time()
    prompt = (data.get("prompt") or "").strip()
    if not prompt or prompt[0] in "/<!#" or os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return None
    context, last, ttl, text = inspect(data["transcript_path"])
    size = f"{context // 1000}K"
    session = data.get("session_id")

    if last and now - last > ttl and context >= COLD_MIN_CONTEXT and once(session, "cold", int(last)):
        return {"decision": "block", "reason": (
            f"cache-check: the cache has expired, so this message would process {size} tokens again at full price.\n"
            "New task? Type /clear first, then paste your message.\n"
            "Same task? Send it again and it goes through.")}

    asked = words(prompt)
    if context >= TOPIC_MIN_CONTEXT and len(asked) >= 5:
        seen = words(text)
        if len(asked & seen) / len(asked) <= 0.2 and once(session, "topic", context // 50_000):
            return {"systemMessage": (
                f"cache-check: this looks like a new task, and every message still carries {size} tokens of the old one. "
                "If you don't need it, press Esc, type /clear and send this again.")}
    return None


if __name__ == "__main__":
    try:
        out = decide(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
    except Exception:
        pass
    sys.exit(0)
