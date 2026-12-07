# 📡 TG Digest

**Too many Telegram group messages to keep up with?** TG Digest reads the groups you choose every day,
uses AI (Claude) to pick out what actually matters to you (announcements, deadlines, exams, events,
opportunities, things you need to act on) and sends a neat digest to your own **Saved Messages**.
Every item links back to the original message.

**🌐 Website & live demo: https://james18000.github.io/tg-digest/**

## Features

- **Point-and-click interface**: set everything up in your browser, no commands to type
- **QR code login**: scan once with Telegram on your phone (phone number + code and two-step verification also supported)
- **Choose your groups**: see all your groups and channels, search, and tick the ones to monitor
- **Your own definition of "useful"**: describe it in one sentence, or click preset topics (exams, announcements, jobs, events…)
- **Daily digest**: delivered at the time you choose (default 09:00); if your computer was off, it catches up when it's back on
- **Ranked by importance**: 🔴 act soon / 🟡 worth knowing / ⚪ nice to know; messages about the same thing are merged
- **Any language in, your language out**: digests are written in the language you pick (English by default)
- **Only new messages**: each group remembers where it stopped, so nothing is repeated; no digest when there's nothing useful
- **History**: browse recent digests in the app

## Install (Windows)

1. Install [Python 3.10+](https://www.python.org/downloads/) (tick **Add python.exe to PATH** during setup)
2. Download this repository (**Code → Download ZIP**) and unzip it
3. Double-click **`install.bat`**

The installer sets up the dependencies, adds a **TG Digest** shortcut to your desktop, starts the app in the
background when you log in, and opens the setup page.

## First-time setup (about 5 minutes)

The setup page walks you through four steps:

| Step | Where | What to do |
|---|---|---|
| ① Telegram API credentials | Account | Get them free at [my.telegram.org](https://my.telegram.org) → API development tools; copy api_id and api_hash |
| ② Claude API key | Account | Create one at [platform.claude.com/settings/keys](https://platform.claude.com/settings/keys) (needs a small amount of credit) |
| ③ Log in to Telegram | Account | Telegram on your phone → Settings → Devices → Link Desktop Device, then scan the QR code |
| ④ Choose groups | Groups | Tick the groups to monitor and click Save |

Then go back to **Overview** and click **▶ Run now**. Your first digest arrives in Saved Messages within a minute.

## How it works

```
Your chosen groups ──(Telethon: reads new messages as you)──▶ chat log
      ──▶ Claude (claude-opus-5-5, structured output) filters, merges and ranks by your criteria
      ──▶ sent to Saved Messages + saved to the app's history
```

- It logs in as **you** (not as a bot), so it can read the history of any group you're in and post to your Saved Messages
- The app runs only on your computer (`127.0.0.1:8787`) and only accepts local connections
- Claude's server-side fallback is enabled: if a batch is declined by a safety filter, the request is retried on another model automatically

## Files

| File | Purpose |
|---|---|
| `app.py` | The app: local web interface + daily scheduler |
| `web/index.html` | The interface |
| `tg_digest.py` | Core logic: read messages, call Claude, send the digest (also usable as a command-line tool) |
| `install.bat` / `install.ps1` | One-click installer |
| `uninstall.ps1` | Removes the shortcuts and start-up entry |
| `docs/` | Project website and live demo (GitHub Pages) |
| `tools/build_demo.py` | Rebuilds `docs/demo.html` from the real interface |
| `.env` | Your API credentials (created by the app; **never share it**) |
| `tg_digest.session` | Your Telegram login (**equivalent to your account login; never share it**) |
| `config.json` / `history.json` | Your settings and past digests |

## Notes

- Group messages are sent to the Claude API for processing and billed by usage to your Claude Console account. More groups and more messages cost more.
- Basic (small) Telegram groups have no message links, so their digests don't show "source" links.
- Don't run `tg_digest.py` from the command line while the app is running (both use the same login file).
- To uninstall, run `uninstall.ps1`, then delete the folder.

## Related open-source projects

We studied these before building TG Digest:

- [dev0x13/telegram-chat-summarizer](https://github.com/dev0x13/telegram-chat-summarizer): monitors Telegram group chats and summarizes them with an LLM
- [matteo-convertino/hermes](https://www.github.com/matteo-convertino/hermes): AI filtering of Telegram group messages, notifying only about relevant content
- [igoropaniuk/teledigest](https://pypi.org/project/teledigest): summarizes channels into a target channel (bot-based)
- [tpai/summary-gpt-bot](https://github.com/tpai/summary-gpt-bot): bot-based summarizer

What TG Digest focuses on: using your own account (works in any group you're in, including history),
private delivery to Saved Messages, filtering and ranking by criteria you describe in your own words,
and a zero-friction setup (graphical interface, QR login, one-click install, runs at start-up).
