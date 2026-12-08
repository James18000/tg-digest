"""
TG Digest: public web app for many users.

Anyone can open the site, log in with their own Telegram account and pick their groups. Every day at the
time they choose, everything in those groups is summarized by the AI (ILMU, with Google Gemini as a backup)
and sent to their own Saved Messages.

Settings come from environment variables (see README and .env.example):
  TG_API_ID, TG_API_HASH   Telegram app credentials from my.telegram.org (one pair for the whole site)
  ILMU_API_KEY             ILMU (YTL AI Labs) key from console.ilmu.ai, shared by all users. Used first when set.
  ILMU_MODEL               optional, default ilmu-mini-v3.3
  ILMU_FALLBACK_MODELS     optional, comma-separated ILMU backups, default ilmu-glm-5.3-flash
  GEMINI_API_KEY           Google AI Studio key, shared by all users. Used when ILMU isn't set or fails.
  GEMINI_MODEL             optional, default gemini-3.8-flash
  GEMINI_FALLBACK_MODELS   optional, comma-separated backups when the main model is busy
  (At least one of ILMU_API_KEY and GEMINI_API_KEY is needed.)
  DATABASE_URL             Postgres, e.g. a free Neon database. Without it a local SQLite file is used.
  SECRET_KEY               encrypts stored Telegram sessions. Required with DATABASE_URL. Never change it.
  MAX_USERS                optional sign-up limit, default 100
  PORT                     optional, default 8080

    python server.py
"""

from __future__ import annotations

import asyncio
import functools
import os
import re
import secrets
import sys
import time
import traceback
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path

import qrcode
import qrcode.image.svg
from aiohttp import web
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberBannedError,
    PhoneNumberInvalidError,
    SessionExpiredError,
    SessionPasswordNeededError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
)
from telethon.sessions import StringSession

import digest
from store import Crypto, Store

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

API_ID = os.getenv("TG_API_ID", "").strip()
API_HASH = os.getenv("TG_API_HASH", "").strip()


def model_list(main_var: str, main_default: str, backups_var: str, backups_default: str) -> list[str]:
    """The main model followed by its backups (used in order when a model is busy or out of quota)."""
    main = os.getenv(main_var, "").strip() or main_default
    backups = [m.strip() for m in (os.getenv(backups_var) or backups_default).split(",")]
    return [main] + [m for m in dict.fromkeys(backups) if m and m != main]


ILMU_KEY = os.getenv("ILMU_API_KEY", "").strip()
ILMU_BASE_URL = os.getenv("ILMU_BASE_URL", "").strip()
ILMU_MODELS = model_list("ILMU_MODEL", "ilmu-glm-5.3", "ILMU_FALLBACK_MODELS", "ilmu-glm-5.3-flash,ilmu-mini-v3.3")
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
# Used in order when the main model is busy or out of free quota.
GEMINI_FALLBACKS = [m.strip() for m in (os.getenv("GEMINI_FALLBACK_MODELS")
                    or "gemini-3.6-flash,gemini-3.5-flash-lite").split(",") if m.strip() and m.strip() != GEMINI_MODEL]
MAX_USERS = int(os.getenv("MAX_USERS", "100"))
PORT = int(os.getenv("PORT", "8080"))

SESSION_COOKIE, LOGIN_COOKIE = "tgd_session", "tgd_login"
RETRY_MINUTES = 30            # a failed daily run is retried this often (until the day ends)
MANUAL_COOLDOWN = 60          # seconds between "Run now" clicks (each run is one AI request)
ASK_COOLDOWN = 60             # seconds between questions to "Ask my groups"
CATCHUP_CHOICES = (1, 3, 7)   # days a user can catch up on with "Run now"
MAX_WATCH = 20                # people / keywords a user can follow
TOGGLES = ("forward_media", "read_images", "transcribe_voice", "weekly_recap")
LOGIN_TTL = 10 * 60           # an unfinished login is dropped after this many seconds
MAX_PENDING_LOGINS = 40
MAX_PENDING_PER_IP = 3
SESSION_ENDED = (AuthKeyUnregisteredError, SessionRevokedError, SessionExpiredError,
                 UserDeactivatedError, UserDeactivatedBanError, AuthKeyDuplicatedError)


class NotLoggedIn(Exception):
    pass


class LoginRefused(Exception):
    pass


# ---------- small helpers ----------

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def default_config(tz: str = "UTC", language: str = "English") -> dict:
    return {
        "groups": [],
        "interests": digest.DEFAULT_INTERESTS,
        "daily_time": "09:00",
        "enabled": True,
        "lookback_hours": 24,
        "summary_language": language if language in digest.LANGUAGES else "English",
        "timezone": digest.valid_tz(tz),
        "forward_media": True,      # forward the photos, videos and files people shared
        "read_images": True,        # let the AI look at a few photos (posters, screenshots)
        "transcribe_voice": True,   # use Telegram's voice-message transcripts
        "weekly_recap": True,
        "watch_people": [],
        "watch_keywords": [],
    }


def next_due(user: dict) -> datetime | None:
    """When this user's next daily digest should run (None = not scheduled)."""
    cfg = user["config"]
    if user.get("status") != "active" or not cfg.get("enabled") or not cfg.get("groups"):
        return None
    tz = digest.user_tz(cfg)
    hh, mm = map(int, cfg["daily_time"].split(":"))
    local_now = now_utc().astimezone(tz)
    today_at = datetime.combine(local_now.date(), dtime(hh, mm), tzinfo=tz)
    tomorrow_at = datetime.combine(local_now.date() + timedelta(days=1), dtime(hh, mm), tzinfo=tz)
    last_ok, last_try = parse_iso(user.get("last_success")), parse_iso(user.get("last_attempt"))
    created = parse_iso(user.get("created_at"))
    if (last_ok and last_ok >= today_at) or (created and created > today_at and not last_try):
        return tomorrow_at        # done today (or signed up after today's time: start tomorrow)
    if last_try and last_try >= today_at:
        return max(today_at, last_try + timedelta(minutes=RETRY_MINUTES))   # failed today: retry later
    return today_at


def qr_svg(data: str) -> str:
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return img.to_string(encoding="unicode")


def friendly(e: Exception) -> str:
    t = str(e)
    if "api_id/api_hash" in t or "API_ID_INVALID" in t:
        return "The site's Telegram API ID/hash is wrong (site owner: check TG_API_ID and TG_API_HASH)."
    if isinstance(e, FloodWaitError) or "FLOOD_WAIT" in t or "wait of" in t.lower():
        return "Too many attempts. Telegram asks you to wait a while and try again."
    if isinstance(e, PhoneNumberBannedError):
        return "Telegram says this phone number is banned."
    return t


def code_note(r, phone: str) -> tuple[str, str]:
    """Where Telegram says it sent a login code, and the label for asking it another way ("" = no other way)."""
    t = getattr(r, "type", None)
    kind = type(t).__name__
    if kind == "SentCodeTypeApp":
        where = ("Telegram sent the code inside your Telegram app, not by SMS: open the chat called "
                 "“Telegram” (blue tick) on your phone or computer.")
    elif kind in ("SentCodeTypeSms", "SentCodeTypeFirebaseSms"):
        where = f"Telegram sent the code by SMS to {phone}."
    elif kind in ("SentCodeTypeSmsWord", "SentCodeTypeSmsPhrase"):
        where = f"Telegram sent a code word by SMS to {phone}."
    elif kind == "SentCodeTypeCall":
        where = f"Telegram is calling {phone} to read out the code."
    elif kind in ("SentCodeTypeFlashCall", "SentCodeTypeMissedCall"):
        where = f"Telegram will give {phone} a missed call: the code is the last digits of the number that calls."
    elif kind == "SentCodeTypeEmailCode":
        where = f"Telegram sent the code to your login email ({getattr(t, 'email_pattern', '') or 'check your inbox'})."
    elif kind == "SentCodeTypeFragmentSms":
        where = "Telegram sent the code to your anonymous number on fragment.com."
    else:
        where = "Telegram sent a login code to your Telegram app (not by SMS)."
    resend = {"CodeTypeSms": "Send it by SMS instead", "CodeTypeCall": "Get a phone call instead",
              "CodeTypeFlashCall": "Get a missed call instead", "CodeTypeMissedCall": "Get a missed call instead",
              "CodeTypeFragmentSms": "Send it to Fragment instead"}.get(type(getattr(r, "next_type", None)).__name__, "")
    return where, resend


NEEDS_EMAIL = ("Telegram wants this account to add a login email before it sends a code to a new app, which only "
               "the official Telegram app can do. Please log in with the QR code instead.")
NO_OTHER_WAY = "Telegram has no other way to send the code. Please log in with the QR code instead."


def make_client(session: str = "", updates: bool = True) -> TelegramClient:
    # The device name is what users see under Telegram > Settings > Devices.
    return TelegramClient(StringSession(session), int(API_ID), API_HASH,
                          device_model="TG Digest (web)", system_version="Server", app_version="2.0",
                          receive_updates=updates)   # QR login needs updates; digest runs don't


class Pending:
    """A login that is in progress in someone's browser."""

    def __init__(self, token: str, ip: str, tz: str, lang: str = "") -> None:
        self.token, self.ip, self.tz = token, ip, digest.valid_tz(tz)
        self.language = digest.language_from_browser(lang)
        self.client = make_client()
        self.stage = "idle"     # idle | qr_loading | qr | code_sent | need_password | done
        self.svg = self.error = self.phone = self.phone_code_hash = None
        self.code_via = self.resend = ""   # where Telegram sent the login code, and how to ask again
        self.task: asyncio.Task | None = None
        self.user_id: int | None = None
        self.created = time.monotonic()

    def fail(self, msg: str) -> None:
        self.stage, self.svg, self.error = "idle", None, msg

    def view(self) -> dict:
        code = self.stage == "code_sent"
        return {"stage": self.stage, "svg": self.svg if self.stage == "qr" else None, "error": self.error,
                "code_via": self.code_via if code else "", "resend": self.resend if code else ""}

    async def close(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
        try:
            await self.client.disconnect()
        except Exception:
            pass


# ---------- the app ----------

class App:
    def __init__(self) -> None:
        self.store = Store()
        self.crypto: Crypto | None = None
        self.ai = None      # Google Gemini client
        self.ilmu = None    # ILMU client
        if GEMINI_KEY:
            from google import genai
            self.ai = genai.Client(api_key=GEMINI_KEY)
        if ILMU_KEY:
            self.ilmu = digest.IlmuClient(ILMU_KEY, ILMU_BASE_URL)
        self.pending: dict[str, Pending] = {}
        self.locks: dict[int, asyncio.Lock] = {}       # guards read-modify-write of a user's data
        self.tg_locks: dict[int, asyncio.Lock] = {}    # one Telegram connection per user at a time
        self.logs: dict[int, deque] = {}
        self.running: set[int] = set()
        self.due: dict[int, float] = {}                # user id -> timestamp of the next daily run
        self.run_slots = asyncio.Semaphore(2)
        self.cycle_lock = asyncio.Lock()
        self.tasks: list[asyncio.Task] = []

    def engines(self) -> list[tuple]:
        """(client, model) pairs in the order they're tried: ILMU first, then Gemini as a backup."""
        out = [(self.ilmu, m) for m in ILMU_MODELS] if self.ilmu else []
        return out + ([(self.ai, m) for m in [GEMINI_MODEL, *GEMINI_FALLBACKS]] if self.ai else [])

    def ai_note(self) -> str:
        """What the privacy notes on the website say about where messages go."""
        gemini = "On Gemini's free tier Google may use this content to improve its products."
        if self.ilmu:
            note = (f"New messages from the groups you pick are sent to ILMU by YTL AI Labs ({ILMU_MODELS[0]}) to be "
                    "summarized. ILMU processes data in Malaysia and doesn't use it to train its models.")
            return note + (f" If ILMU is unavailable, Google Gemini is used instead. {gemini}" if self.ai else "")
        if self.ai:
            return (f"New messages from the groups you pick are sent to Google Gemini ({GEMINI_MODEL}) "
                    f"to be summarized. {gemini}")
        return "New messages from the groups you pick are sent to an AI service to be summarized."

    @property
    def telegram_ready(self) -> bool:
        return bool(API_ID.isdigit() and API_HASH)

    def lock(self, uid: int) -> asyncio.Lock:
        return self.locks.setdefault(uid, asyncio.Lock())

    def tg_lock(self, uid: int) -> asyncio.Lock:
        return self.tg_locks.setdefault(uid, asyncio.Lock())

    async def update_user(self, uid: int, fn) -> dict | None:
        async with self.lock(uid):
            user = await self.store.get_user(uid)
            if user is None:
                return None
            fn(user)
            await self.store.save_user(user)
        self.reschedule(user)
        return user

    def reschedule(self, user: dict) -> None:
        nd = next_due(user)
        if nd:
            self.due[user["id"]] = nd.timestamp()
        else:
            self.due.pop(user["id"], None)

    def logger(self, uid: int, tz):
        buf = self.logs.setdefault(uid, deque(maxlen=200))

        def log(line: str) -> None:
            buf.append(f"[{datetime.now(tz).strftime('%H:%M:%S')}] {line}")
        return log

    # --- Telegram access for a logged-in user ---

    @asynccontextmanager
    async def telegram(self, user: dict):
        session = self.crypto.decrypt(user["session_enc"]) if user.get("session_enc") else None
        if not session:
            raise NotLoggedIn
        async with self.tg_lock(user["id"]):
            client = make_client(session, updates=False)
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    raise NotLoggedIn
                yield client
            except SESSION_ENDED:
                raise NotLoggedIn
            finally:
                await client.disconnect()

    async def mark_logged_out(self, user: dict) -> None:
        def fn(u):
            if u.get("session_enc") == user.get("session_enc"):   # not if they have logged in again since
                u.update(status="logged_out", last_result="error",
                         last_message="Your Telegram login has ended. Log in again to keep getting digests.")
        await self.update_user(user["id"], fn)

    # --- logins ---

    async def complete_login(self, p: Pending) -> None:
        me = await p.client.get_me()
        session = p.client.session.save()
        uid = me.id
        old_session = None
        async with self.lock(uid):
            user = await self.store.get_user(uid)
            if user is None:
                if await self.store.count_users() >= MAX_USERS:
                    await p.client.log_out()
                    raise LoginRefused("Sorry, this service is full right now. Please try again later.")
                user = {"id": uid, "config": default_config(p.tz, p.language), "state": {}, "history": [],
                        "created_at": iso(now_utc())}
            elif user.get("session_enc"):
                old_session = self.crypto.decrypt(user["session_enc"])
            user.update(
                name=" ".join(x for x in [me.first_name, me.last_name] if x) or me.username or "Telegram user",
                username=me.username, session_enc=self.crypto.encrypt(session), status="active",
            )
            await self.store.save_user(user)
        self.reschedule(user)
        p.stage, p.user_id, p.svg, p.error = "done", uid, None, None
        await p.client.disconnect()
        print(f"[login] user {uid} logged in", flush=True)
        if old_session and old_session != session:
            self.tasks.append(asyncio.create_task(self.retire_session(old_session)))

    async def retire_session(self, session: str) -> None:
        """Log out the user's previous TG Digest session so it doesn't linger in their device list."""
        client = make_client(session, updates=False)
        try:
            await asyncio.wait_for(self._log_out(client), 30)
        except Exception:
            pass
        finally:
            await client.disconnect()

    @staticmethod
    async def _log_out(client: TelegramClient) -> None:
        await client.connect()
        if await client.is_user_authorized():
            await client.log_out()

    async def qr_loop(self, p: Pending) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 300   # keep showing fresh QR codes for up to 5 minutes
        try:
            qr = await p.client.qr_login()
            while True:
                p.stage, p.svg, p.error = "qr", qr_svg(qr.url), None
                remaining = (qr.expires - datetime.now(qr.expires.tzinfo)).total_seconds()
                try:
                    await qr.wait(timeout=max(5, remaining - 1))
                    break
                except asyncio.TimeoutError:
                    if loop.time() > deadline:
                        p.fail("The QR code expired. Generate a new one.")
                        return
                    await qr.recreate()   # a QR code is only valid for ~30 s
            await self.complete_login(p)
        except SessionPasswordNeededError:
            p.stage, p.svg = "need_password", None
        except LoginRefused as e:
            p.fail(str(e))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            p.fail(f"QR login failed: {friendly(e)}")

    # --- digest runs ---

    async def run_user(self, uid: int, reason: str, days: int = 0) -> None:
        if uid in self.running:
            return
        self.running.add(uid)
        try:
            async with self.run_slots:
                user = await self.store.get_user(uid)
                if not user or user.get("status") != "active":
                    return
                log = self.logger(uid, digest.user_tz(user["config"]))
                await self.update_user(uid, lambda u: u.update(last_attempt=iso(now_utc())))
                log(f"===== Digest started ({reason}) =====")
                ok, message = False, ""
                try:
                    async with self.telegram(user) as client:
                        n = await digest.run_for_user(client, self.engines(), user, log, days)
                    ok, message = True, f"{n} topic(s) sent to your Saved Messages"
                    log(f"===== Done: {message} =====")
                except NotLoggedIn:
                    log("✗ Your Telegram login has ended. Log in again.")
                    await self.mark_logged_out(user)
                    print(f"[run] user {uid}: session ended", flush=True)
                    return
                except digest.DigestError as e:
                    message = str(e)
                    log(f"✗ {message}")
                except FloodWaitError as e:
                    message = f"Telegram asked us to slow down (wait {e.seconds} s). It will be retried later."
                    log(f"✗ {message}")
                except Exception as e:
                    message = "Something went wrong. It will be retried later."
                    log(f"✗ Error: {e!r}")
                    traceback.print_exc()

                def save(u):
                    # Keep progress even after an error: only groups that were really sent are marked as read.
                    u["state"] = user.get("state", {})
                    votes = {h.get("id"): h.get("vote") for h in u.get("history", []) if h.get("vote")}
                    for h in user.get("history", []):    # keep 👍/👎 given while the digest was running
                        if h.get("id") in votes:
                            h["vote"] = votes[h["id"]]
                    u["history"] = user.get("history", [])
                    for key in ("events", "weekly"):
                        if key in user:
                            u[key] = user[key]
                    st = u.setdefault("stats", {})
                    for k, v in user.get("stats", {}).items():
                        if k not in ("up", "down"):        # feedback counts are updated by /api/feedback
                            st[k] = v
                    u["last_result"] = "ok" if ok else "error"
                    u["last_message"] = message
                    if ok:
                        u["last_success"] = iso(now_utc())
                await self.update_user(uid, save)
                print(f"[run] user {uid}: {'ok' if ok else 'error'} ({reason})", flush=True)
        except Exception:
            traceback.print_exc()
            self.due[uid] = time.time() + RETRY_MINUTES * 60
        finally:
            self.running.discard(uid)

    async def load_schedule(self) -> None:
        for uid in await self.store.user_ids():
            user = await self.store.get_user(uid)
            if user:
                self.reschedule(user)
        print(f"[schedule] {len(self.due)} user(s) scheduled", flush=True)

    async def cycle(self) -> None:
        """Run every digest that is due. Safe to call often."""
        if self.cycle_lock.locked():
            return
        async with self.cycle_lock:
            for uid, t in sorted(self.due.items(), key=lambda kv: kv[1]):
                if t <= time.time() and uid not in self.running:
                    await self.run_user(uid, "daily schedule")

    async def scheduler(self) -> None:
        while True:
            try:
                await self.cycle()
            except Exception:
                traceback.print_exc()
            await asyncio.sleep(30)

    async def janitor(self) -> None:
        last_sessions_cleanup = 0.0
        while True:
            await asyncio.sleep(60)
            try:
                for token, p in list(self.pending.items()):
                    if time.monotonic() - p.created > LOGIN_TTL:
                        self.pending.pop(token, None)
                        await p.close()
                self.tasks[:] = [t for t in self.tasks if not t.done()]
                if time.time() - last_sessions_cleanup > 3600:
                    await self.store.delete_expired_sessions()
                    last_sessions_cleanup = time.time()
            except Exception:
                traceback.print_exc()

    # --- view of a user for the browser ---

    def user_view(self, u: dict) -> dict:
        cfg = u["config"]
        nd = next_due(u)
        last_manual = u.get("last_manual") or 0
        return {
            "name": u.get("name"),
            "username": u.get("username"),
            "status": u.get("status"),
            "running": u["id"] in self.running,
            "logs": list(self.logs.get(u["id"], []))[-150:],
            "groups": len(cfg["groups"]),
            "enabled": cfg["enabled"],
            "daily_time": cfg["daily_time"],
            "timezone": cfg["timezone"],
            "summary_language": cfg.get("summary_language", "English"),
            "next_run": iso(nd) if nd else None,
            "last_success": u.get("last_success"),
            "last_result": u.get("last_result"),
            "last_message": u.get("last_message"),
            "run_wait": max(0, int(last_manual + MANUAL_COOLDOWN - time.time())),
            "catchup_choices": list(CATCHUP_CHOICES),
            "upcoming": [e for e in u.get("events", [])][:10],
        }


A = App()
routes = web.RouteTableDef()


# ---------- HTTP plumbing ----------

def is_https(request: web.Request) -> bool:
    return request.secure or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https"


def client_ip(request: web.Request) -> str:
    fwd = request.headers.get("X-Forwarded-For", "")
    return fwd.split(",")[0].strip() if fwd else (request.remote or "?")


def set_cookie(request, resp, name: str, value: str, max_age: int) -> None:
    resp.set_cookie(name, value, max_age=max_age, path="/", httponly=True, samesite="Lax", secure=is_https(request))


def err(msg: str, status: int = 400):
    return web.json_response({"ok": False, "error": msg}, status=status)


def ok(**kw):
    return web.json_response({"ok": True, **kw})


async def body(request) -> dict:
    try:
        data = await request.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                               "style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'",
}


@web.middleware
async def guard(request: web.Request, handler):
    # A custom header on every POST: other websites can't send it, so they can't act for a logged-in visitor.
    if request.method == "POST" and request.headers.get("X-TGD") != "1":
        return web.Response(status=403, text="forbidden")
    try:
        resp = await handler(request)
    except web.HTTPException:
        raise
    except Exception:
        traceback.print_exc()
        resp = err("Server error, please try again.", 500)
    resp.headers.update(SECURITY_HEADERS)
    return resp


async def current_user(request) -> dict | None:
    uid = await A.store.session_user(request.cookies.get(SESSION_COOKIE))
    return await A.store.get_user(uid) if uid else None


def need_user(handler):
    @functools.wraps(handler)
    async def wrapper(request):
        user = await current_user(request)
        if not user:
            return err("Please log in again.", 401)
        return await handler(request, user)
    return wrapper


async def finish_login(request, resp, p: Pending) -> None:
    """Turn a finished Telegram login into a browser session."""
    if p.stage != "done" or p.user_id is None:
        return
    token = await A.store.create_session(p.user_id)
    set_cookie(request, resp, SESSION_COOKIE, token, 30 * 86400)
    resp.del_cookie(LOGIN_COOKIE, path="/")
    A.pending.pop(p.token, None)


def get_pending(request) -> Pending | None:
    return A.pending.get(request.cookies.get(LOGIN_COOKIE, ""))


async def start_pending(request, tz: str, lang: str = "") -> Pending | str:
    """Reuse this browser's login in progress, or start a new one. Returns an error message on failure."""
    p = get_pending(request)
    if p and p.stage != "done" and p.client.is_connected():
        return p
    if p:
        A.pending.pop(p.token, None)
        await p.close()
    if not A.telegram_ready:
        return "This site isn't set up yet (site owner: set TG_API_ID and TG_API_HASH)."
    ip = client_ip(request)
    if len(A.pending) >= MAX_PENDING_LOGINS:
        return "Too many people are logging in right now. Please try again in a few minutes."
    if sum(1 for x in A.pending.values() if x.ip == ip) >= MAX_PENDING_PER_IP:
        return "Too many login attempts from your network. Please wait a few minutes."
    p = Pending(secrets.token_urlsafe(24), ip, tz, lang)
    try:
        await p.client.connect()
    except Exception as e:
        await p.close()
        return f"Couldn't connect to Telegram: {friendly(e)}"
    A.pending[p.token] = p
    return p


def with_login_cookie(request, p: Pending, **kw):
    resp = ok(**kw)
    set_cookie(request, resp, LOGIN_COOKIE, p.token, LOGIN_TTL)
    return resp


# ---------- pages ----------

@routes.get("/")
async def index(_):
    return web.FileResponse(BASE / "web" / "index.html", headers={"Cache-Control": "no-store"})


@routes.get("/healthz")
async def healthz(_):
    return web.Response(text="ok")


@routes.get("/api/cron")
async def cron(_):
    # Called by a scheduled GitHub Action to wake the server and run any digests that are due.
    A.tasks.append(asyncio.create_task(A.cycle()))
    A.tasks[:] = [t for t in A.tasks if not t.done()]
    return ok()


# ---------- status and login ----------

@routes.get("/api/status")
async def status(request):
    user = await current_user(request)
    p = get_pending(request)
    finished = p if (p and p.stage == "done") else None
    if finished:
        user, p = await A.store.get_user(finished.user_id), None
    engines = A.engines()
    resp = ok(site={"telegram": A.telegram_ready, "ai": bool(engines), "model": engines[0][1] if engines else None,
                    "languages": digest.LANGUAGES,
                    "ai_note": A.ai_note()},
              user=A.user_view(user) if user else None,
              login=p.view() if p else {"stage": "idle", "svg": None, "error": None})
    if finished:
        await finish_login(request, resp, finished)
    return resp


@routes.post("/api/login/qr")
async def login_qr(request):
    data = await body(request)
    p = await start_pending(request, data.get("timezone", "UTC"), str(data.get("language", "")))
    if isinstance(p, str):
        return err(p)
    if p.task and not p.task.done():
        p.task.cancel()
    p.stage, p.svg, p.error = "qr_loading", None, None
    p.task = asyncio.create_task(A.qr_loop(p))
    return with_login_cookie(request, p)


@routes.post("/api/login/phone")
async def login_phone(request):
    data = await body(request)
    phone = re.sub(r"[\s\-()]", "", str(data.get("phone", "")))
    if not re.fullmatch(r"\+\d{6,15}", phone):
        return err("Include your country code, e.g. +60123456789")
    p = await start_pending(request, data.get("timezone", "UTC"), str(data.get("language", "")))
    if isinstance(p, str):
        return err(p)
    if p.task and not p.task.done():
        p.task.cancel()
    try:
        r = await p.client.send_code_request(phone)
    except PhoneNumberInvalidError:
        return err("That phone number is invalid")
    except Exception as e:
        return err(f"Couldn't send the login code: {friendly(e)}")
    kind = type(getattr(r, "type", None)).__name__
    print(f"[login] code requested: {kind}, next {type(getattr(r, 'next_type', None)).__name__}", flush=True)
    if kind == "SentCodeTypeSetUpEmailRequired":
        return err(NEEDS_EMAIL)
    p.phone, p.phone_code_hash = phone, r.phone_code_hash
    p.code_via, p.resend = code_note(r, phone)
    p.stage, p.svg, p.error = "code_sent", None, None
    return with_login_cookie(request, p)


@routes.post("/api/login/resend")
async def login_resend(request):
    p = get_pending(request)
    if not p or p.stage != "code_sent":
        return err("This login has expired. Please start again.")
    if not p.resend:
        return err(NO_OTHER_WAY)
    try:
        r = await p.client.send_code_request(p.phone)   # asking again for the same number makes Telegram resend it
    except Exception as e:
        t = str(e)
        if "SEND_CODE_UNAVAILABLE" in t:
            p.resend = ""
            return err(NO_OTHER_WAY)
        if "PHONE_CODE_EXPIRED" in t:
            return err("The code has expired. Press Back and start again.")
        return err(f"Couldn't send the code again: {friendly(e)}")
    print(f"[login] code resent: {type(getattr(r, 'type', None)).__name__}", flush=True)
    p.phone_code_hash = getattr(r, "phone_code_hash", "") or p.phone_code_hash
    p.code_via, p.resend = code_note(r, p.phone)
    return ok()


@routes.post("/api/login/code")
async def login_code(request):
    p = get_pending(request)
    if not p or p.stage != "code_sent":
        return err("This login has expired. Please start again.")
    code = str((await body(request)).get("code", "")).strip()
    if re.fullmatch(r"[\d\s-]+", code):   # "12 345" -> "12345"; a code word sent by SMS is kept as it is
        code = re.sub(r"\D", "", code)
    try:
        await p.client.sign_in(phone=p.phone, code=code, phone_code_hash=p.phone_code_hash)
        await A.complete_login(p)
    except SessionPasswordNeededError:
        p.stage = "need_password"
        return ok()
    except (PhoneCodeInvalidError, PhoneCodeExpiredError):
        return err("The code is wrong or has expired")
    except LoginRefused as e:
        p.fail(str(e))
        return err(str(e))
    except Exception as e:
        return err(f"Login failed: {friendly(e)}")
    resp = ok(done=True)
    await finish_login(request, resp, p)
    return resp


@routes.post("/api/login/password")
async def login_password(request):
    p = get_pending(request)
    if not p or p.stage != "need_password":
        return err("This login has expired. Please start again.")
    password = str((await body(request)).get("password", ""))
    try:
        await p.client.sign_in(password=password)
        await A.complete_login(p)
    except PasswordHashInvalidError:
        return err("Wrong two-step verification password")
    except LoginRefused as e:
        p.fail(str(e))
        return err(str(e))
    except Exception as e:
        return err(f"Login failed: {friendly(e)}")
    resp = ok(done=True)
    await finish_login(request, resp, p)
    return resp


@routes.post("/api/login/cancel")
async def login_cancel(request):
    p = get_pending(request)
    if p:
        A.pending.pop(p.token, None)
        await p.close()
    resp = ok()
    resp.del_cookie(LOGIN_COOKIE, path="/")
    return resp


@routes.post("/api/logout")
async def logout(request):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await A.store.delete_session(token)
    resp = ok()
    resp.del_cookie(SESSION_COOKIE, path="/")
    return resp


@routes.post("/api/account/delete")
@need_user
async def delete_account(request, user):
    uid = user["id"]
    if uid in A.running:
        return err("A digest is running right now. Try again in a minute.")
    session = A.crypto.decrypt(user["session_enc"]) if user.get("session_enc") else None
    if session:
        await A.retire_session(session)   # removes "TG Digest (web)" from the user's Telegram devices
    async with A.lock(uid):
        await A.store.delete_user(uid)
    A.due.pop(uid, None)
    A.logs.pop(uid, None)
    print(f"[account] user {uid} deleted their account", flush=True)
    resp = ok()
    resp.del_cookie(SESSION_COOKIE, path="/")
    return resp


# ---------- groups, preferences, runs, history ----------

@routes.get("/api/dialogs")
@need_user
async def dialogs(request, user):
    if user["id"] in A.running:
        return err("A digest is running right now. Try again in a minute.")
    selected = {g["id"] for g in user["config"]["groups"]}
    out = []
    try:
        async with A.telegram(user) as client:
            async for d in client.iter_dialogs():
                if d.is_group or (d.is_channel and not d.is_user):
                    out.append({
                        "id": d.id,
                        "title": d.name,
                        "kind": "Channel" if (d.is_channel and not d.is_group) else "Group",
                        "unread": d.unread_count,
                        "selected": d.id in selected,
                    })
    except NotLoggedIn:
        await A.mark_logged_out(user)
        return err("Your Telegram login has ended. Log in again.", 401)
    except Exception as e:
        return err(f"Couldn't load your groups: {friendly(e)}")
    return ok(dialogs=out, max_groups=digest.MAX_GROUPS)


@routes.get("/api/config")
@need_user
async def get_config(request, user):
    return ok(config=user["config"], languages=digest.LANGUAGES, max_groups=digest.MAX_GROUPS,
              default_interests=digest.DEFAULT_INTERESTS)


@routes.post("/api/config")
@need_user
async def save_config(request, user):
    data = await body(request)
    changes: dict = {}
    if "groups" in data:
        groups, seen = [], set()
        try:
            for g in data["groups"]:
                gid = int(g["id"])
                if gid not in seen:
                    seen.add(gid)
                    groups.append({"id": gid, "title": str(g.get("title", ""))[:128] or str(gid)})
        except (TypeError, ValueError, KeyError):
            return err("Invalid group list")
        if len(groups) > digest.MAX_GROUPS:
            return err(f"You can pick up to {digest.MAX_GROUPS} groups")
        changes["groups"] = groups
    if "interests" in data:
        text = str(data["interests"]).strip()
        if len(text) > 1500:
            return err("Please keep \"what counts as useful\" under 1500 characters")
        changes["interests"] = text or digest.DEFAULT_INTERESTS
    if "daily_time" in data:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(data["daily_time"])):
            return err("Time must be in HH:MM format")
        changes["daily_time"] = data["daily_time"]
    if "enabled" in data:
        changes["enabled"] = bool(data["enabled"])
    if "lookback_hours" in data:
        try:
            changes["lookback_hours"] = max(1, min(72, int(data["lookback_hours"])))
        except (TypeError, ValueError):
            return err("Invalid number of hours")
    if "summary_language" in data:
        if data["summary_language"] not in digest.LANGUAGES:
            return err("Unsupported language")
        changes["summary_language"] = data["summary_language"]
    if "timezone" in data:
        if digest.valid_tz(data["timezone"]) != data["timezone"]:
            return err("Unknown time zone")
        changes["timezone"] = data["timezone"]

    for key in TOGGLES:
        if key in data:
            changes[key] = bool(data[key])
    for key, label in (("watch_people", "people"), ("watch_keywords", "keywords")):
        if key in data:
            raw = data[key]
            items = raw.split(",") if isinstance(raw, str) else raw if isinstance(raw, list) else None
            if items is None:
                return err(f"Invalid list of {label}")
            items = list(dict.fromkeys(str(x).strip()[:40] for x in items if str(x).strip()))
            if len(items) > MAX_WATCH:
                return err(f"You can follow up to {MAX_WATCH} {label}")
            changes[key] = items

    def fn(u):
        u["config"].update(changes)
        if "groups" in changes:   # forget progress for groups that were removed
            keep = {str(g["id"]) for g in changes["groups"]}
            u["state"] = {k: v for k, v in u.get("state", {}).items() if k in keep}
    await A.update_user(user["id"], fn)
    return ok()


@routes.post("/api/run")
@need_user
async def run_now(request, user):
    uid = user["id"]
    data = await body(request)
    try:
        days = int(data.get("days") or 0)
    except (TypeError, ValueError):
        days = -1
    if days and days not in CATCHUP_CHOICES:
        return err("Invalid number of days")
    if user.get("status") != "active":
        return err("Your Telegram login has ended. Log in again first.")
    if not user["config"]["groups"]:
        return err("Pick the groups to monitor under Groups first")
    if not A.engines():
        return err("The site has no AI API key yet (site owner: set ILMU_API_KEY or GEMINI_API_KEY)")
    if uid in A.running:
        return err("A digest is already running, please wait")
    wait = int((user.get("last_manual") or 0) + MANUAL_COOLDOWN - time.time())
    if wait > 0:
        return err(f"Please wait {wait} s before running again.")
    await A.update_user(uid, lambda u: u.update(last_manual=time.time()))
    reason = f"catching up on {days} day(s)" if days else "manual"
    A.tasks.append(asyncio.create_task(A.run_user(uid, reason, days)))
    return ok()


@routes.get("/api/history")
@need_user
async def history(request, user):
    return ok(history=user.get("history", []))


@routes.post("/api/feedback")
@need_user
async def feedback(request, user):
    """👍 / 👎 on one digest in the history (vote "" takes it back)."""
    data = await body(request)
    entry, vote = str(data.get("id", "")), str(data.get("vote", ""))
    if vote not in ("up", "down", ""):
        return err("Invalid vote")
    found = []

    def fn(u):
        for h in u.get("history", []):
            if h.get("id") == entry:
                st = u.setdefault("stats", {})
                old = h.get("vote") or ""
                if old:
                    st[old] = max(0, st.get(old, 0) - 1)
                if vote:
                    st[vote] = st.get(vote, 0) + 1
                h["vote"] = vote or None
                found.append(1)
                return
    await A.update_user(user["id"], fn)
    return ok() if found else err("That digest is no longer in your history")


@routes.post("/api/ask")
@need_user
async def ask(request, user):
    """Answer a question from the last few days of the user's groups. The messages are read live and not stored."""
    data = await body(request)
    question = " ".join(str(data.get("question", "")).split())
    if not 3 <= len(question) <= 300:
        return err("Please type a question (up to 300 characters)")
    try:
        days = max(1, min(digest.MAX_CATCHUP_DAYS, int(data.get("days") or 3)))
    except (TypeError, ValueError):
        return err("Invalid number of days")
    if user.get("status") != "active":
        return err("Your Telegram login has ended. Log in again first.")
    if not user["config"]["groups"]:
        return err("Pick the groups to monitor under Groups first")
    if not A.engines():
        return err("The site has no AI API key yet")
    wait = int((user.get("last_ask") or 0) + ASK_COOLDOWN - time.time())
    if wait > 0:
        return err(f"Please wait {wait} s before asking again.")
    await A.update_user(user["id"], lambda u: u.update(last_ask=time.time()))
    log = A.logger(user["id"], digest.user_tz(user["config"]))
    log(f"Asking your groups: {question[:80]}")
    try:
        async with A.telegram(user) as client:
            result = await digest.answer_question(client, A.engines(), user["config"], question, days, log)
    except NotLoggedIn:
        await A.mark_logged_out(user)
        return err("Your Telegram login has ended. Log in again.")
    except digest.DigestError as e:
        return err(str(e))
    except FloodWaitError as e:
        return err(f"Telegram asked us to slow down (wait {e.seconds} s).")
    await A.update_user(user["id"], lambda u: u.setdefault("stats", {}).update(
        asks=u.get("stats", {}).get("asks", 0) + 1))
    return ok(**result)


STATS_CACHE: dict = {}


async def site_stats() -> dict:
    """Totals across all users (no names or content), cached for a minute."""
    if STATS_CACHE.get("at", 0) > time.time() - 60:
        return STATS_CACHE["data"]
    totals = {"users": 0, "active": 0}
    for uid in await A.store.user_ids():
        u = await A.store.get_user(uid)
        if not u:
            continue
        totals["users"] += 1
        totals["active"] += u.get("status") == "active" and bool(u["config"].get("groups"))
        for k, v in (u.get("stats") or {}).items():
            if isinstance(v, (int, float)):
                totals[k] = totals.get(k, 0) + v
    STATS_CACHE.update(at=time.time(), data=totals)
    return totals


@routes.get("/api/stats")
async def stats_api(_):
    return ok(stats=await site_stats())


@routes.get("/stats")
async def stats_page(_):
    t = await site_stats()
    rated = t.get("up", 0) + t.get("down", 0)
    rows = [("Users", t["users"]), ("Users with a daily digest", t["active"]), ("Digest runs", t.get("runs", 0)),
            ("Group digests sent", t.get("digests", 0)), ("Topics summarized", t.get("topics", 0)),
            ("People recapped", t.get("people", 0)), ("Photos, videos & files passed on", t.get("media", 0)),
            ("Mentions caught", t.get("mentions", 0)), ("Calendar events found", t.get("events", 0)),
            ("Questions asked", t.get("asks", 0)), ("👍 Helpful", t.get("up", 0)), ("👎 Not helpful", t.get("down", 0)),
            ("Rated helpful", f"{round(100 * t.get('up', 0) / rated)}%" if rated else "–")]
    trs = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows)
    page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>TG Digest · usage</title><style>body{font:16px system-ui,sans-serif;max-width:520px;margin:40px auto;"
            "padding:0 16px;color:#1d2433}h1{font-size:22px}table{width:100%;border-collapse:collapse}"
            "td{padding:9px 4px;border-bottom:1px solid #e3e7ee}td+td{text-align:right;font-weight:600}"
            "p{color:#667085;font-size:14px}</style><h1>TG Digest usage</h1>"
            f"<table>{trs}</table><p>Totals across all users, updated every minute. No names or messages are shown."
            " <a href=/>Back to TG Digest</a></p>")
    return web.Response(text=page, content_type="text/html")


# ---------- start-up ----------

async def on_startup(app) -> None:
    A.crypto = Crypto()
    await A.store.open()
    await A.load_schedule()
    A.tasks += [asyncio.create_task(A.scheduler()), asyncio.create_task(A.janitor())]
    print(f"[start] TG Digest on port {PORT} | database: {A.store.kind} | Telegram app: "
          f"{'ok' if A.telegram_ready else 'MISSING'} | AI: {' > '.join(m for _, m in A.engines()) or 'MISSING key'}",
          flush=True)


async def on_cleanup(app) -> None:
    for t in A.tasks:
        t.cancel()
    for p in list(A.pending.values()):
        await p.close()
    await A.store.close()


def make_app() -> web.Application:
    app = web.Application(middlewares=[guard], client_max_size=256 * 1024)
    app.add_routes(routes)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


if __name__ == "__main__":
    if os.getenv("DATABASE_URL") and not os.getenv("SECRET_KEY"):
        sys.exit("SECRET_KEY must be set when DATABASE_URL is used (it encrypts the stored Telegram logins).")
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    web.run_app(make_app(), host="0.0.0.0", port=PORT, access_log=None, print=None)
