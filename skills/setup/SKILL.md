---
name: setup
description: Turn on earlier auto-compaction for Claude Code, or undo it.
argument-hint: "[off]"
disable-model-invocation: true
---

The user typed: $ARGUMENTS

1. If they asked for `off`, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup.py" off`, tell them their old setting is back, and stop.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup.py" status` and `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/stats.py"`.
3. Tell them in two or three plain sentences what is set now and what the estimate says. If the API cost estimate is zero or above, tell them the change isn't worth it for how they work, and stop there unless they still want it.
4. Say what will change: Claude Code will summarize a conversation at about 200,000 tokens. The trade-off is that a summary loses detail. Ask for a yes.
5. After a yes, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup.py" on`. Repeat any note or warning it prints. If a model has its own size, give them the line to type: `/autocompact 200k`.
6. Tell them `/cache-check:setup off` undoes it.

Never edit the settings file yourself. Only the script does that.
