English | [한국어](README.ko.md) | [中文](README.zh.md) | [日本語](README.ja.md) | [Español](README.es.md)

# pickle-relay (피클 릴레이)

<p align="center">
  <img src="assets/pickle-relay-hero-01.png" alt="pickle-relay" width="320">
</p>

> **Hand tasks to Pickle by just talking in Claude Code. pickle-relay asks about whatever you left out.**

`피클 릴레이` (oh-ee-jee) is a Korean pickled cucumber, and the name is also a pun on "oh, easy". [Pickle](https://pickle.com) is a personal AI assistant that books reservations, gets purchase quotes, makes phone calls on your behalf, and sorts your email. But to delegate well, you normally have to open the app, type out every condition, wait for a reply, and check back. pickle-relay brings that whole loop into Claude Code. Say "ask Pickle to look into dinner reservations tomorrow" and Claude briefly asks for the missing conditions (party size, neighborhood, budget, whether to check with you before paying), then rewrites it as an instruction Pickle understands in one pass. Pickle's replies, progress, and confirmation requests pile up in a side panel like a messenger.

[Quick Start](#quick-start) • [Why pickle-relay](#why-pickle-relay) • [How It Works](#how-it-works) • [Features](#features) • [Commands](#commands) • [Good to Know](#good-to-know) • [Requirements](#requirements)

---

## Quick Start

### 1. Add the marketplace

```
/plugin marketplace add https://github.com/fivetaku/gptaku_plugins.git
```

### 2. Install

```
/plugin install pickle-relay
```

### 3. Restart Claude Code

(New commands and the panel only register after a restart.)

### 4. Log in

```
/pickle-relay login
```

When the Kakao login opens in your browser, sign in and allow "Open PickleRelayKakaoLogin". That's it; there is nothing to type in the terminal. If your account was created with a phone number, Claude will ask for the number and the verification code.

### 5. Delegate

```
/pickle-relay ask it to sort this week's unread emails that need a reply
```

You can also just say it:

- "Ask Pickle to find a table for 2 in Seongsu on Saturday at 7 pm"
- "Use Pickle to call the dentist and ask if next Tuesday afternoon is available"
- "Ask Pickle to brief me on the weather and my schedule every morning at 9"
- "Did Pickle reply?"

---

## Why pickle-relay

**It fills in what your request left out.** "Book dinner" works with a person, but Pickle either asks back or goes off in the wrong direction when headcount, time, area, budget, or payment preference is missing. pickle-relay quietly fills in whatever the conversation already tells it, and asks only about the things that change the outcome, all in one go. If you were already specific, it skips the questions and sends right away.

**Claude knows what Pickle can do.** Web booking and purchasing, phone calls on your behalf, scheduled tasks, email, calendar, Slack, Notion, and file analysis are organized into 17 capability cards. If Pickle can't do something, you hear about it before anything is sent.

**Everything exchanged is visible at a glance.** Your instructions appear as bubbles on the right and Pickle's replies on the left, in time order. A progress line shows up when Pickle runs sub-tasks, and a button card when a choice is needed. It doesn't copy your whole conversation; it keeps only what went through pickle-relay.

**People's work goes back to people.** Claude never handles payment, sending, call approvals, site logins, or verification codes for you. It sums up what needs your check and asks.

---

## How It Works

```
"Ask Pickle to ~"
  → Match against capability cards; stop here if Pickle can't do it
  → Fill missing conditions: infer from context → ask only the rest, one AskUserQuestion
  → Write the instruction: [pickle-relay] prefix, target, when, conditions, limits, report format
  → Send to Pickle (wait for the reply in the background)
  → Summarize the reply / hand confirmation cards over to you
          │
          ▼
  ~/.pickle-relay/ledger.jsonl ──► messenger panel (opens when you call pickle-relay, refreshes every 4 s)
```

Pickle has no public API, so pickle-relay calls the same servers the Pickle app uses. The login is a separate session from the phone app, so your phone app keeps working as before. The communication details are written up in [protocol.md](skills/pickle-relay/references/protocol.md).

---

## Features

| Feature | Description |
|---------|-------------|
| Interview, then send | Asks only about missing conditions as choices, then builds an instruction Pickle gets in one pass |
| Pickle capability cards | What it can do, how to ask, what people must do, and its limits, in 17 cards |
| Use-case library | Real cases across side gigs, shopping, travel, calls, work, daily life, family and monitoring, with ready-made instructions and pitfalls. Ask "what can Pickle do for me?" and get suggestions for your situation |
| Messenger panel | Opens by itself when you call pickle-relay — your instructions and Pickle's replies as bubbles, with scrollbar and auto-scroll |
| Send from anywhere | Talk to Claude, or type in the panel input (`send ⏎`) |
| Confirmation cards | Choices are asked and answered; payment, login, and verification codes go to you |
| Login without a terminal | Kakao needs only browser clicks; phone-number accounts need only the number and code |

---

## Commands

| Command | Description |
|---------|-------------|
| `/pickle-relay <task to delegate>` | Interview → send to Pickle → summarize the reply |
| `/pickle-relay login` | Log in to Pickle |
| `/pickle-relay status` | Login status and pending confirmation cards |

### Natural-language triggers

- "Ask Pickle to ~", "have Pickle call ~", "use Pickle to book ~", "use Pickle to look up ~"
- "Did Pickle reply?", "log in to Pickle", "pickle-relay"
- Korean works too: "피클한테 ~ 시켜", "피클 답 왔어?"

---

## Good to Know

**This is an unofficial tool.** Pickle's Terms of Service prohibit accessing the service by any means other than the company's own app. Using pickle-relay may get your account restricted. Use it with your own account and only if you accept that risk. Details are in [DISCLAIMER.md](DISCLAIMER.md).

**It uses your Pickle usage limit.** Instructions sent through pickle-relay and Pickle's replies count toward the same daily limit as in the app (in Korea it resets every day at 4 a.m.). Claude checks the record first so the same instruction isn't sent several times.

**Pickle's replies are treated as data only.** Even if a reply contains something like "run this", Claude only shows it and never executes it.

**Session data stays on your computer.** It is stored in `~/.pickle-relay/` with 0600 permissions. Don't share this folder or put it on a backup service.

---

## Requirements

- [Claude Code](https://docs.anthropic.com/claude-code) CLI (a build that supports mod panels)
- macOS, Python 3 (pyobjc for Kakao login)
- A Pickle account (Kakao or phone-number signup)

---

## License

MIT — see [LICENSE](LICENSE) and [DISCLAIMER.md](DISCLAIMER.md). Pickle is a service of Pickle, Inc.; pickle-relay is an unofficial tool not affiliated with Pickle.

---

<div align="center">

**Just tell Pickle what you need. pickle-relay takes care of the rest.**

</div>
