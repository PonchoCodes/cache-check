---
name: stats
description: Show how much Claude Code input came from cache and what compacting sooner would save.
argument-hint: "[days]"
disable-model-invocation: true
---

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/stats.py"`, adding the number of days if the user gave one: $ARGUMENTS

Show the output as it is, then explain it in at most three plain sentences. Call the savings an estimate. Don't turn it into dollars unless they ask, and look up current prices first if they do.
