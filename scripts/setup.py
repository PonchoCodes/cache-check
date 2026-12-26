#!/usr/bin/env python3
"""Turn earlier auto-compaction on or off in the user's Claude Code settings.

Usage: python3 setup.py status | on [tokens] | off
"""
import json
import os
import shutil
import sys
from pathlib import Path

KEY = "autoCompactWindow"
DEFAULT = 200_000


def main(args):
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    path, undo = base / "settings.json", base / "cache-check-previous.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        assert isinstance(data, dict)
    except (ValueError, AssertionError):
        sys.exit(f"{path} is not valid JSON. Nothing was changed.")
    action = args[0] if args else "status"
    if action == "on":
        size = int(args[1]) if len(args) > 1 else DEFAULT
        if not 100_000 <= size <= 1_000_000:
            sys.exit("Pick a size from 100000 to 1000000.")
        base.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, base / "settings.json.cache-check-backup")
        if not undo.exists():
            undo.write_text(json.dumps({KEY: data.get(KEY)}))
        data[KEY] = size
    elif action == "off":
        if not undo.exists():
            print("cache-check has not changed your settings.")
            return
        old = json.loads(undo.read_text()).get(KEY)
        data.pop(KEY, None)
        if old is not None:
            data[KEY] = old
    elif action != "status":
        sys.exit(__doc__)
    if action in ("on", "off"):
        tmp = path.with_name("settings.json.cache-check-tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path.resolve())
        if action == "off":
            undo.unlink()
    print(f"{KEY}: {data.get(KEY, 'not set (Claude Code decides)')}")
    if data.get("autoCompactEnabled") is False:
        print("Warning: autoCompactEnabled is false, so nothing compacts automatically.")
    for name, own in (data.get("modelSettings") or {}).items():
        if isinstance(own, dict) and KEY in own:
            print(f"Note: {name} has its own size ({own[KEY]}), which wins over this one.")
    if os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"):
        print("Note: CLAUDE_CODE_AUTO_COMPACT_WINDOW is set and wins over this setting.")


if __name__ == "__main__":
    main(sys.argv[1:])
