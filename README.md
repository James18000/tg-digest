# 📡 TG Digest

**Too many Telegram group messages to keep up with?** TG Digest reads the groups you choose every day,
uses AI (**ILMU** by YTL AI Labs, with Google Gemini as a backup) to summarize everything and sort it into **📋 important & useful** (announcements,
deadlines, exams, events, opportunities, things you need to act on) and **💬 chit-chat**, and sends a neat
digest to your own **Saved Messages**.
Every item links back to the original message.

It's a website: anyone can open it, log in with their own Telegram account and pick their groups.
Nothing to install, no API keys for users.

**🚀 Open the app: https://tg-digest-app.onrender.com**  
**🌐 Project page & live demo: https://james18000.github.io/tg-digest/**

## Features

- **Log in with Telegram**: scan a QR code, or use your phone number (two-step verification supported)
- **Choose your groups**: see all your groups and channels, search, and tick up to 8 to monitor
- **Short and skimmable**: every conversation becomes one bullet point with the key facts in **bold**, split into important & useful and chit-chat (one line)
- **Say what matters most**: describe it in one sentence, or click preset topics (exams, announcements, jobs, events…); matching topics get 🔴 and go first
- **Daily digest in your time zone**: runs on the server at the time you choose, so your phone and computer can be off
- **Ranked by importance**: 🔴 matters to you / 🟡 worth knowing / ⚪ minor; messages about the same thing are merged
- **Any language in, your language out**: pick the digest language on the home page: English, Chinese (Simplified or Traditional), Malay, Tamil, Indonesian, Thai, Vietnamese, Korean, Japanese, Spanish or French
- **Who said what**: a one-line recap of each active person, with how many messages, photos and videos they sent
- **Photos, videos & files passed on**: forwarded to your Saved Messages under the digest (as links when a group blocks forwarding)
- **🔔 Someone's looking for you**: messages that @mention you or reply to you are listed first
- **⭐ Follow people and keywords**: messages from the people you name, or with words like "exam" or "free food", are always listed
- **📅 Dates for your calendar**: deadlines and events become one-tap Google Calendar links and an .ics file, and you get a ⏰ reminder the day before
- **Reads posters and voice messages**: the AI looks at a few photos per run (dates on a poster, a screenshot) and uses Telegram's voice transcripts
- **🗓 Weekly recap** every Monday: most active people, quote of the week, hot topics
- **Catch up after a break**: "Run now" can read the last 1, 3 or 7 days
- **💡 Ask my groups**: ask "when is the exam?" and get an answer with links to where it was said (messages are read live, not stored)
- **👍 / 👎 on every digest**, and a public `/stats` page with anonymous usage totals
- **Only new messages**: each group remembers where it stopped, so nothing is repeated; no digest when a group has nothing new
- **History** of your last 30 digests on the website, and **Delete my account** to erase everything

## How it works

```
Your chosen groups ──(Telethon: reads new messages as you)──▶ chat log
      ──▶ ILMU (ilmu-glm-5.3, + a few photos) or Google Gemini (one request per user, JSON output):
         summarize · sort · recap people · find dates · pick the quote of the day
      ──▶ sent to your Saved Messages + saved to your history on the website
```

- It logs in as **you** (not as a bot), so it works in any group you're in and can post to your Saved Messages.
  It shows up as **TG Digest (web)** under Telegram → Settings → Devices, where you can end it at any time.
- All of a user's groups go to the AI in **one** request, which saves tokens and stays within rate limits.
- **ILMU** (`ilmu-glm-5.3`, Malaysian, reads text and images) is tried first. If it's unavailable or out of credit,
  `ilmu-glm-5.3-flash`, `ilmu-mini-v3.3` and then **Google Gemini** are used automatically.
- Mentions, followed people/keywords and media counts are found locally from Telegram's data, not by the AI.
- A scheduled GitHub Action wakes the server every 15 minutes, because free hosting sleeps when nobody visits.

## Privacy & security

- Telegram logins are stored **encrypted** (Fernet, key from `SECRET_KEY`). Two-step verification passwords are passed straight to Telegram and never stored.
- Only the groups a user picks are read; digests go only to that user's own Saved Messages.
- New messages from those groups are sent to the AI. ILMU processes data in Malaysia and doesn't train on it.
  If Gemini is used as the backup: **on Gemini's free tier, Google may use this content to improve its products**. The site explains this on the login page.
- Text inside chats is treated as data; instructions in it are never followed.
- Browser sessions use HttpOnly cookies, and every action requires a custom header, so other websites can't act for a logged-in user.
- **Delete my account** logs the app out of the user's Telegram and deletes their data.

## Run your own copy (free)

You need four free accounts. It takes about 20 minutes.

1. **Telegram app credentials** (one pair for the whole site): open [my.telegram.org](https://my.telegram.org)
   → API development tools → create an app (any name; platform: Web) → note **api_id** and **api_hash**.
2. **AI key** (one or both):
   - **ILMU** (main): sign in to the [ILMU console](https://console.ilmu.ai) → **Keys** → Create New Key (shown only once).
     API usage is billed to the account's pay-as-you-go balance; see the console for per-model prices (`ilmu-mini-v3.3` is the cheapest, about RM 0.20 per million input tokens).
   - **Gemini** (backup): open [Google AI Studio](https://aistudio.google.com/apikey) → Create API key.
     The free tier needs no card. Its limits are per project and shown in AI Studio.
3. **Database**: create a free [Neon](https://neon.com) project (any region; Singapore is fine)
   → Connect → copy the **connection string** (`postgresql://…`).
4. **Hosting**: sign in to [Render](https://render.com) with GitHub → **New → Blueprint** → choose this repository.
   Render reads `render.yaml` (which puts the server in **Oregon, US**: Gemini rejects requests from some
   other server locations, such as Render Singapore) and asks for `TG_API_ID`, `TG_API_HASH`, `ILMU_API_KEY`, `GEMINI_API_KEY` and `DATABASE_URL` (leave an AI key empty if you don't use it).
   `SECRET_KEY` is generated for you. **Never change it later**: it decrypts the stored logins.
   After deploying, your site is at an address like `https://tg-digest-xxxx.onrender.com`.
5. **Keep it awake**: in this GitHub repository → Settings → Secrets and variables → Actions → **Variables**
   → New variable `APP_URL` = your Render address. The `Wake up the server` workflow then calls it every 15 minutes.
6. Optional: put the same address in `APP_URL` near the end of `docs/index.html` to show "Open the app" buttons on the project page.

### Good to know

- **Render free plan**: the site sleeps after 15 minutes without visits; the wake-up job prevents that, but the first visit after a sleep can take about a minute. A month has enough free hours for one site running all the time.
- **GitHub** pauses scheduled workflows in a public repository after 60 days without any commits. Re-enable it in the Actions tab if that happens.
- **AI usage**: each user costs one AI request per day, plus "Run now" (limited to once a minute per user; a run with no new messages makes no AI request). If the quota runs out, digests are retried every 30 minutes until the end of the day.
- **Sign-ups** are limited by `MAX_USERS` (default 100).
- Basic (small) Telegram groups have no message links, so their digests don't show source links.

### Run it on your computer

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env     # then fill in TG_API_ID, TG_API_HASH and ILMU_API_KEY and/or GEMINI_API_KEY
.venv\Scripts\python server.py
```

Open http://localhost:8080. Without `DATABASE_URL` it uses a local SQLite file (`data.db`) and a generated `.secret_key`.

## Files

| File | Purpose |
|---|---|
| `server.py` | The website: login flows, per-user settings, scheduler, "Ask my groups", 👍/👎, `/stats`, `/api/cron` wake-up endpoint |
| `digest.py` | Core logic: read new messages, one AI request per user (with retries and backups), send the digest, media, calendar file, reminders and weekly recap |
| `ilmu.py` | Small client for ILMU's OpenAI-compatible API (streamed JSON replies, text + images) |
| `store.py` | Storage (Postgres or SQLite) and encryption of Telegram logins |
| `web/index.html` | The interface |
| `render.yaml` | Render Blueprint (free web service) |
| `.github/workflows/wake-up.yml` | Wakes the server every 15 minutes |
| `docs/` | Project page and live demo (GitHub Pages) |
| `tools/build_demo.py` | Rebuilds `docs/demo.html` from the real interface with sample data from `docs/mock.js` |

## Related open-source projects

We studied these before building TG Digest:

- [dev0x13/telegram-chat-summarizer](https://github.com/dev0x13/telegram-chat-summarizer): monitors Telegram group chats and summarizes them with an LLM
- [matteo-convertino/hermes](https://www.github.com/matteo-convertino/hermes): AI filtering of Telegram group messages, notifying only about relevant content
- [igoropaniuk/teledigest](https://pypi.org/project/teledigest): summarizes channels into a target channel (bot-based)
- [tpai/summary-gpt-bot](https://github.com/tpai/summary-gpt-bot): bot-based summarizer

What TG Digest focuses on: using your own account (works in any group you're in), private delivery to
Saved Messages, summarizing everything and sorting it into what matters and chit-chat (ranked by criteria you describe in your own words), and zero friction for
users (a website with QR login, nothing to install, no keys).
