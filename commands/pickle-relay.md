---
name: pickle-relay
description: "Claude Code로 피클을 더욱 쉽게 - 피클 릴레이"
argument-hint: "[피클에게 맡길 일 | login | status | pane]"
allowed-tools:
  - Bash
  - Read
---

# /pickle-relay Command

Hand a task to the user's Pickle assistant from Claude Code. Follow the workflow in
`${CLAUDE_PLUGIN_ROOT}/skills/pickle-relay/SKILL.md` — it is the instruction sheet for this command,
not reference material.

## Parse Arguments

| Argument | Action |
|----------|--------|
| (none) | Run `status`. If logged out, log in (SKILL.md §1). Then ask what to hand to Pickle. |
| `login` | Log in (SKILL.md §1) — never ask the user to run a terminal command. |
| `status` | `bin/pickle-relay status`, then report login state and open approval cards in one line. |
| `pane` | Run `bin/pickle-relay status` — calling the CLI opens the messenger pane by itself. |
| anything else | The task for Pickle → interview (SKILL.md §2) → send (§3) → approval cards (§4). |

`$ARGUMENTS` holds the raw input.

## Interview with AskUserQuestion

When SKILL.md §2 leaves slots that change the result, call the **AskUserQuestion tool** once
(up to 4 questions, 2–4 options each, the likeliest guess first marked "(추천)"). Do not ask
in plain chat text. Skip the interview when the request is already specific or the user said
to just send it.
