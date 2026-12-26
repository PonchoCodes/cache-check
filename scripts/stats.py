#!/usr/bin/env python3
"""Show how much of your Claude Code input came from cache, and estimate what
compacting sooner would have saved on the same sessions.

Reads the logs on this computer. Sends nothing anywhere.
Usage: python3 stats.py [days] [window]   (default 30 200000)
"""
import json
import os
import sys
import time
from pathlib import Path

# Assumptions for the estimate.
AFTER_COMPACT = 30_000   # context left after a compaction, instructions included
SUMMARY_OUT = 5_000      # tokens Claude writes for the summary
TRIGGER = 0.92           # compaction starts a little before the window is full
OUTPUT_PRICE = 5         # output costs 5x input on current models


def read_price(model):
    """Price of a cache read as a share of the input price (Dec 2026 price list)."""
    if any(m in model for m in ("fable-5-1", "fable-5-2")):
        return 0.025
    if any(m in model for m in ("opus-5-5", "opus-5-6", "sonnet-5-5", "sonnet-5-6")):
        return 0.05
    return 0.1


def collect(root, days):
    cutoff = time.time() - days * 86400
    seen = {}
    for path in sorted(Path(root).rglob("*.jsonl")):
        try:
            if path.stat().st_mtime < cutoff:
                continue
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                msg = row.get("message") if isinstance(row, dict) else None
                if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                    continue
                model = msg.get("model") or "unknown"
                if model.startswith("<"):
                    continue
                # One reply can be logged on several lines: keep the last one.
                key = msg.get("id") or row.get("uuid") or (str(path), len(seen))
                seen[key] = (str(path), model, bool(row.get("isSidechain")), msg["usage"])
    return seen


def parts(use):
    fresh = use.get("input_tokens") or 0
    write = use.get("cache_creation_input_tokens") or 0
    read = use.get("cache_read_input_tokens") or 0
    five = (use.get("cache_creation") or {}).get("ephemeral_5m_input_tokens") or 0
    return fresh, write, read, use.get("output_tokens") or 0, 1.25 if five else 2


def cost(model, use):
    """Cost in input-token equivalents: 1.0 is one uncached input token."""
    fresh, write, read, out, write_price = parts(use)
    return fresh + write * write_price + read * read_price(model) + out * OUTPUT_PRICE


def replay(requests, window):
    """Replay one session with an earlier compaction. Returns (tokens, cost) saved."""
    tokens = saved = 0.0
    before = small = 0
    for model, use in requests:
        fresh, write, read, _, write_price = parts(use)
        real = fresh + write + read
        if not real:
            continue
        price = read_price(model)
        if before and real < before * 0.5:
            small = min(small, real)          # it really was compacted here
        else:
            small = min(real, small + max(0, real - before))
        if small >= window * TRIGGER:
            tokens -= small + SUMMARY_OUT + AFTER_COMPACT
            saved -= small * price + SUMMARY_OUT * OUTPUT_PRICE + AFTER_COMPACT * write_price
            small = AFTER_COMPACT
        rate = price if read >= real / 2 else write_price
        tokens += real - small
        saved += (real - small) * rate
        before = real
    return tokens, saved


def main():
    try:
        days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
        window = int(sys.argv[2]) if len(sys.argv) > 2 else 200_000
    except ValueError:
        sys.exit(__doc__)
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    seen = collect(base / "projects", days)
    if not seen:
        print("No Claude Code logs found on this computer for that period.")
        return
    fresh = write = read = out = 0
    spent = 0.0
    sessions = {}
    for path, model, side, use in seen.values():
        f, w, r, o, _ = parts(use)
        fresh, write, read, out = fresh + f, write + w, read + r, out + o
        spent += cost(model, use)
        if not side:
            sessions.setdefault(path, []).append((model, use))
    total = fresh + write + read
    print(f"Logs changed in the last {days} days: {len(seen):,} replies, {len(sessions):,} sessions")
    print(f"Input tokens processed:   {total:,}")
    if total:
        print(f"  read from cache:        {read / total:.1%}")
    if out:
        print(f"  per token Claude wrote: {total / out:,.0f}")
    mixed = sum(len({m for m, _ in s}) > 1 for s in sessions.values())
    print(f"Sessions that used 2 or more models: {mixed}")
    results = [replay(s, window) for s in sessions.values()]
    if total and spent:
        print(f"\nEstimate: the same sessions compacting at {window:,}")
        print(f"  tokens processed: {-sum(t for t, _ in results) / (total + out):+.1%}")
        print(f"  API cost:         {-sum(c for _, c in results) / spent:+.1%}")
        print(f"  sessions changed: {sum(t != 0 for t, _ in results)} of {len(results)}")
        print("  It assumes the work itself would have been the same.")


if __name__ == "__main__":
    main()
