# cache-check

A Claude Code plugin that cuts the tokens you spend on re-reading.

Claude Code sends your whole conversation again with every message. Caching makes those re-reads cheap, but a long conversation still pays for them hundreds of times. In 35 days of my own usage, 97% of 3.9 billion tokens were re-reads.

## Install

In Claude Code:

```
/plugin marketplace add PonchoCodes/cache-check
/plugin install cache-check@cache-check
/reload-plugins
/cache-check:setup
```

You need Python 3, available as `python3`.

## What it does

**Compacts sooner.** Current models with a 1M context window normally compact near 400K tokens. Setup changes that to 200K, after showing you an estimate from your own logs and asking first.

**Trims test, build and install output.** A long `npm test` log stays in the conversation and gets re-read with every message after it. The plugin keeps the start, the end and the error lines, saves the full log to a file and tells Claude where it is. It leaves other commands alone, so `cat` and `git diff` come through whole.

**Catches the moment you switch tasks.** The best time to `/clear` is when you finish one thing and start another, and it's the easiest moment to forget. Claude Code suggests it after you've been idle for 75 minutes. This plugin checks every message while you work, once a conversation is over 60K tokens:
- Clearly a new task: your message is stopped once, before anything is sent. Type `/clear` and paste it, or send it again to carry on.
- Probably a new task: you see a note, and the message goes through.
- Same task: nothing, even if you come back after a long break.

It decides from your own words, on your computer: phrases like "new task" or "moving on", how much the message shares with what you were just doing, and whether the last task ended in a "thanks" or a commit. It will sometimes be wrong, which is why sending twice always works. Plugins can't run `/clear`, so you type it.

## How much it saves

It depends on how long your sessions run. These numbers come from simulated sessions, compacting at 200K compared with the default:

| Requests in a session | Tokens processed | API cost, Opus 5 | API cost, Opus 5.6 | API cost, Fable 5.2 |
| - | - | - | - | - |
| 60 | no change | no change | no change | no change |
| 150 | -33% | -22% | -15% | -7% |
| 400 | -45% | -32% | -24% | -14% |

The simulation adds 1,500 tokens per request and counts the cost of each summary. It leaves out the savings from trimming and `/clear`. Newer models save less because their cached re-reads are already cheaper.

To get an estimate for your own sessions, run:

```
/cache-check:stats
```

## What you give up

A summary drops detail. If Claude forgets something it needed, tell it what to keep before it compacts: `/compact keep the API decisions and file names`. If you often need more than 200K tokens at once, skip the setup step and keep the rest.

## Privacy

The scripts read the Claude Code logs on your computer and send nothing anywhere. Trimmed logs go in your system's temp folder.

## Undo

```
/cache-check:setup off
/plugin uninstall cache-check@cache-check
```

Run them in that order. The first one puts your old setting back.

## Tests

```
python3 tests/test_all.py
```

MIT license. Made by [Alfonso Gonzalez-Cano](https://github.com/PonchoCodes). Not affiliated with Anthropic.
