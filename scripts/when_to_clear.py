#!/usr/bin/env python3
"""UserPromptSubmit hook: catch the moment you start a new task, so you can /clear.

It scores each message on whether it starts something new: words like "new task",
how much it shares with what you and Claude were just talking about, and whether
the last task looks finished. Follow-ups ("also", "still", "undo that") count against it.

Clearly a new task: the message is stopped once, before anything is sent.
Probably a new task: a note, and the message goes through.
Same task: nothing, even after a long break.

Any error means the message goes through untouched.
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

MIN_CONTEXT = 60_000
TAIL_BYTES = 2_000_000
RECENT = 12              # how many of your messages count as "what we were just doing"
STOP = set(
    "this that with from have what when where which would could should about there their "
    "they them then than your into just like make made need want also some more most only "
    "over very will does done dont didnt cant please thanks using used here been being were "
    "file files code change update add fix create write read look check test tests run "
    "build work start next task thing things lets great perfect good nice okay "
    "para como este esta esto pero todo ahora quiero hacer tiene puede sobre cuando".split()
)
NEW = re.compile(
    r"\b(?:(?:new|next|another|different|separate|unrelated) (?:task|thing|topic|project|feature|bug|issue)"
    r"|next up|moving on|move on to|unrelated|switch(?:ing)? (?:to|gears)|let'?s (?:start|begin) (?:on|with|a)"
    r"|on to the next|nueva tarea|otra cosa|siguiente tarea)\b", re.I)
FOLLOW = re.compile(
    r"^\W*(?:and|also|but|it|its|it's|that|that's|this|those|yes|yeah|yep|no|nope|why|wait|actually|still|again"
    r"|undo|revert|instead|same|try|continue|go on|keep)\b"
    r"|\b(?:also|too|you just|same (?:thing|error|bug|issue)|still (?:broken|failing|not|doesn'?t)|again|as before|go back to|continue with)\b", re.I)
FINISHED = re.compile(r"^\W*(?:thanks|thank you|perfect|great|awesome|nice|works|it works|looks good|lgtm|done|all good|gracias|listo)\b", re.I)
SHIPPED = re.compile(r"\bgit (?:commit|push|merge)\b|\bgh pr (?:create|merge)\b")


def words(text):
    """Content words, cut to a rough stem so 'validate' and 'validation' match."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return {w[:5] for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in STOP}


def tail_rows(path):
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        for line in f.read().decode("utf-8", "replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and not row.get("isSidechain") and not row.get("isMeta"):
                yield row


def inspect(path):
    """Return (context tokens, last reply time, cache lifetime, turns).

    A turn is [your message, what was said and touched, did it end in a commit].
    Tool output is left out: it holds so many words that everything looks related.
    """
    context, last, ttl, turns = 0, None, 3600, []
    for row in tail_rows(path):
        if row.get("subtype") == "compact_boundary":
            context, turns = 0, []
            continue
        msg = row.get("message")
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        blocks = [b for b in blocks if isinstance(b, dict)] if isinstance(blocks, list) else []
        said = " ".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")
        if row.get("type") == "user":
            if said.strip() and said.strip()[0] != "<":
                turns.append([said, "", False])
            continue
        if row.get("type") != "assistant":
            continue
        if not turns:
            turns.append(["", "", False])
        for b in blocks:
            if b.get("type") == "tool_use":
                given = b.get("input") or {}
                said += " " + " ".join(str(given.get(k) or "") for k in ("file_path", "description", "pattern"))
                if SHIPPED.search(str(given.get("command") or "")):
                    turns[-1][2] = True
        turns[-1][1] += " " + said
        use = msg.get("usage")
        if not isinstance(use, dict):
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
    return context, last, ttl, turns[-RECENT:]


def score(prompt, turns):
    """How much this message looks like a new task. 3 or more: clearly. 2: probably."""
    points = 0
    if NEW.search(prompt[:200]):
        points += 2
    if FOLLOW.search(prompt[:200]):
        points -= 2
    asked = words(prompt)
    if len(asked) >= 3 and turns:
        shared = len(asked & words(" ".join(t[0] + " " + t[1] for t in turns))) / len(asked)
        points += 2 if shared <= 0.2 else 1 if shared <= 0.35 else -1 if shared >= 0.6 else 0
    if turns and (turns[-1][2] or FINISHED.search(turns[-1][0]) or FINISHED.search(prompt)):
        points += 1
    return points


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
    context, last, ttl, turns = inspect(data["transcript_path"])
    if context < MIN_CONTEXT:
        return None
    points = score(prompt, turns)
    cold = bool(last and now - last > ttl)
    if points < 2 or not once(data.get("session_id"), "clear", hashlib.sha256(prompt.encode()).hexdigest()):
        return None
    size = f"{context // 1000}K"
    if points >= 3 or cold:
        price = " at full price, because the cache has expired" if cold else ""
        return {"decision": "block", "reason": (
            f"cache-check: this looks like a new task. Sending it here re-reads {size} tokens of the old one{price}.\n"
            "New task? Type /clear, then paste your message.\n"
            "Same task? Send it again and it goes through.\n\n"
            f"Your message:\n{prompt[:4000]}")}
    return {"systemMessage": (
        f"cache-check: is this a new task? This chat still carries {size} tokens of the old one. "
        "If you don't need them, type /clear before you go on.")}


if __name__ == "__main__":
    try:
        out = decide(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
    except Exception:
        pass
    sys.exit(0)
