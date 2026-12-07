"""
TG Digest — graphical app.

Double-click the desktop shortcut to open it (a local page at http://127.0.0.1:8787).
The app keeps running in the background and, every day at the time you choose,
digests the groups you picked and sends the useful information to your Saved Messages.

    python app.py               start and open the browser (if already running, just open the browser)
    python app.py --background  for start-up at login: run in the background without opening the browser
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import socket
import sys
import webbrowser
from collections import deque
from datetime import datetime, timedelta

import anthropic
from aiohttp import web
from dotenv import load_dotenv, set_key
import qrcode
import qrcode.image.svg
from telethon import TelegramClient
from telethon.errors import (
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    SessionPasswordNeededError,
)

import tg_digest as core

HOST, PORT = "127.0.0.1", 8787
URL = f"http://{HOST}:{PORT}/"
ENV_FILE = core.BASE / ".env"
APP_STATE = core.BASE / "app_state.json"
WEB_DIR = core.BASE / "web"
RETRY_MINUTES = 30
LANGUAGES = ["English", "Chinese (Simplified)", "Malay", "Indonesian", "Spanish", "Japanese"]

DEFAULT_CONFIG = {
    "groups": [],
    "interests": core.DEFAULT_INTERESTS,
    "daily_time": "09:00",
    "enabled": True,
    "lookback_hours": 24,
    "summary_language": core.DEFAULT_LANGUAGE,
}


def qr_svg(data: str) -> str:
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return img.to_string(encoding="unicode")


def friendly(e: Exception) -> str:
    t = str(e)
    if "api_id/api_hash" in t or "API_ID_INVALID" in t:
        return "API ID / API hash is wrong. Enter it again in step 1 above."
    if "FLOOD_WAIT" in t or "wait of" in t.lower():
        return "Too many attempts. Telegram asks you to wait a while and try again."
    return t


def mask(s: str | None) -> str | None:
    if not s:
        return None
    return s[:7] + "…" + s[-4:] if len(s) > 14 else "set"


class DigestApp:
    def __init__(self) -> None:
        self.client: TelegramClient | None = None
        self.me = None
        self.login: dict = {"stage": "idle"}   # idle | qr_loading | qr | code_sent | need_password
        self.qr_task: asyncio.Task | None = None
        self.phone = None
        self.phone_code_hash = None
        self.run_lock = asyncio.Lock()
        self.running = False
        self.logs: deque[str] = deque(maxlen=400)
        self.tg_error: str | None = None

    # ---------- helpers ----------

    def log(self, line: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"[{stamp}] {line}")
        print(f"[{stamp}] {line}", flush=True)

    def config(self) -> dict:
        return {**DEFAULT_CONFIG, **core.load_json(core.CONFIG_FILE, {})}

    def app_state(self) -> dict:
        return core.load_json(APP_STATE, {})

    def scheduled_today(self) -> datetime:
        hh, mm = map(int, self.config()["daily_time"].split(":"))
        return datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)

    def next_run(self) -> datetime:
        today_at = self.scheduled_today()
        last = self.app_state().get("last_success")
        if last and datetime.fromisoformat(last) >= today_at:
            return today_at + timedelta(days=1)
        return today_at  # may already have passed → runs right away

    # ---------- Telegram connection ----------

    async def ensure_client(self) -> None:
        if self.client is not None:
            return
        api_id, api_hash = os.getenv("TG_API_ID"), os.getenv("TG_API_HASH")
        if not api_id or not api_hash:
            return
        try:
            client = TelegramClient(core.SESSION, int(api_id), api_hash)
            await client.connect()
            self.client = client
            self.tg_error = None
            if await client.is_user_authorized():
                self.me = await client.get_me()
                self.log(f"Logged in to Telegram as {self.me.first_name}")
        except Exception as e:
            self.tg_error = f"Couldn't connect to Telegram: {e}"
            self.log(self.tg_error)

    async def reset_client(self) -> None:
        if self.qr_task:
            self.qr_task.cancel()
        if self.client:
            await self.client.disconnect()
        self.client, self.me = None, None
        self.login = {"stage": "idle"}
        await self.ensure_client()

    async def on_logged_in(self) -> None:
        self.me = await self.client.get_me()
        self.login = {"stage": "idle"}
        self.log(f"Logged in as {self.me.first_name}")

    async def qr_loop(self) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 300   # wait up to 5 minutes
        try:
            qr = await self.client.qr_login()
            while True:
                self.login = {"stage": "qr", "svg": qr_svg(qr.url)}
                remaining = (qr.expires - datetime.now(qr.expires.tzinfo)).total_seconds()
                try:
                    await qr.wait(timeout=max(5, remaining - 1))
                    break
                except asyncio.TimeoutError:
                    if loop.time() > deadline:
                        self.login = {"stage": "idle", "error": "The QR code expired. Generate a new one."}
                        return
                    await qr.recreate()   # QR codes expire after ~30 s; refresh automatically
            await self.on_logged_in()
        except SessionPasswordNeededError:
            self.login = {"stage": "need_password"}
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.login = {"stage": "idle", "error": f"QR login failed: {friendly(e)}"}

    # ---------- digest runs ----------

    async def do_run(self, reason: str) -> None:
        if self.run_lock.locked():
            return
        async with self.run_lock:
            self.running = True
            st = self.app_state()
            st["last_attempt"] = datetime.now().isoformat(timespec="seconds")
            core.save_json(APP_STATE, st)
            self.log(f"===== Digest started ({reason}) =====")
            ok = False
            try:
                n = await core.run_once(self.client, core.make_ai_client(),
                                        self.config()["lookback_hours"], self.log)
                self.log(f"===== Done: {n} useful item(s) sent to Saved Messages =====")
                ok = True
            except core.DigestError as e:
                self.log(f"✗ {e}")
            except Exception as e:
                self.log(f"✗ Error: {e!r}")
            finally:
                self.running = False
                st = self.app_state()
                st["last_result"] = "ok" if ok else "error"
                if ok:
                    st["last_success"] = datetime.now().isoformat(timespec="seconds")
                core.save_json(APP_STATE, st)

    async def scheduler(self) -> None:
        while True:
            await asyncio.sleep(20)
            try:
                cfg = self.config()
                if not (cfg["enabled"] and cfg["groups"] and self.me and not self.running):
                    continue
                now = datetime.now()
                today_at = self.scheduled_today()
                st = self.app_state()
                last_ok = st.get("last_success")
                last_try = st.get("last_attempt")
                if now < today_at:
                    continue
                if last_ok and datetime.fromisoformat(last_ok) >= today_at:
                    continue
                if last_try and datetime.fromisoformat(last_try) >= today_at and \
                        now - datetime.fromisoformat(last_try) < timedelta(minutes=RETRY_MINUTES):
                    continue   # failed earlier today; retry every 30 minutes
                await self.do_run("daily schedule")
            except Exception as e:
                self.log(f"Scheduler error: {e!r}")


# ---------- HTTP API ----------

A = DigestApp()
routes = web.RouteTableDef()


@web.middleware
async def guard(request: web.Request, handler):
    # Local access only, and a custom header on POSTs so other websites can't call this API.
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        return web.Response(status=403, text="forbidden")
    if request.method == "POST" and request.headers.get("X-TGD") != "1":
        return web.Response(status=403, text="forbidden")
    return await handler(request)


def err(msg: str, status: int = 400):
    return web.json_response({"ok": False, "error": msg}, status=status)


@routes.get("/")
async def index(_):
    return web.FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})


@routes.get("/api/ping")
async def ping(_):
    return web.json_response({"app": "tg-digest"})


@routes.get("/api/status")
async def status(_):
    cfg = A.config()
    st = A.app_state()
    nr = A.next_run()
    return web.json_response({
        "tg_api": bool(os.getenv("TG_API_ID") and os.getenv("TG_API_HASH")),
        "tg_api_id": os.getenv("TG_API_ID"),
        "claude_key": mask(os.getenv("ANTHROPIC_API_KEY")),
        "tg_error": A.tg_error,
        "me": {"name": " ".join(x for x in [A.me.first_name, A.me.last_name] if x),
               "username": A.me.username} if A.me else None,
        "login": A.login,
        "running": A.running,
        "logs": list(A.logs)[-150:],
        "groups": len(cfg["groups"]),
        "enabled": cfg["enabled"],
        "daily_time": cfg["daily_time"],
        "next_run": nr.isoformat(timespec="minutes"),
        "next_run_overdue": nr <= datetime.now(),
        "last_success": st.get("last_success"),
        "last_result": st.get("last_result"),
    })


@routes.post("/api/credentials")
async def credentials(request):
    data = await request.json()
    ENV_FILE.touch(exist_ok=True)
    changed_tg = False
    api_id = str(data.get("api_id", "")).strip()
    api_hash = str(data.get("api_hash", "")).strip()
    claude = str(data.get("claude_key", "")).strip()
    if api_id or api_hash:
        if not api_id.isdigit():
            return err("The API ID should be a number")
        if not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
            return err("The API hash should be 32 letters and digits")
        set_key(str(ENV_FILE), "TG_API_ID", api_id)
        set_key(str(ENV_FILE), "TG_API_HASH", api_hash)
        os.environ["TG_API_ID"], os.environ["TG_API_HASH"] = api_id, api_hash
        changed_tg = True
    if claude:
        if not claude.startswith("sk-ant-"):
            return err("A Claude API key starts with sk-ant-")
        try:
            await anthropic.AsyncAnthropic(api_key=claude).models.list(limit=1)
        except anthropic.AuthenticationError:
            return err("This Claude API key is invalid. Check that you copied all of it.")
        except Exception as e:
            return err(f"Couldn't verify the Claude API key right now: {e}")
        set_key(str(ENV_FILE), "ANTHROPIC_API_KEY", claude)
        os.environ["ANTHROPIC_API_KEY"] = claude
    if changed_tg:
        await A.reset_client()
        if A.tg_error:
            return err(A.tg_error)
    return web.json_response({"ok": True})


@routes.post("/api/login/qr")
async def login_qr(_):
    await A.ensure_client()
    if not A.client:
        return err("Enter your Telegram API ID and API hash first")
    if A.qr_task and not A.qr_task.done():
        A.qr_task.cancel()
    A.login = {"stage": "qr_loading"}
    A.qr_task = asyncio.create_task(A.qr_loop())
    return web.json_response({"ok": True})


@routes.post("/api/login/phone")
async def login_phone(request):
    await A.ensure_client()
    if not A.client:
        return err("Enter your Telegram API ID and API hash first")
    phone = re.sub(r"[\s\-()]", "", (await request.json()).get("phone", ""))
    if not re.fullmatch(r"\+\d{6,15}", phone):
        return err("Include your country code, e.g. +60123456789")
    try:
        r = await A.client.send_code_request(phone)
    except PhoneNumberInvalidError:
        return err("That phone number is invalid")
    except Exception as e:
        return err(f"Couldn't send the login code: {friendly(e)}")
    A.phone, A.phone_code_hash = phone, r.phone_code_hash
    A.login = {"stage": "code_sent"}
    return web.json_response({"ok": True})


@routes.post("/api/login/code")
async def login_code(request):
    code = re.sub(r"\D", "", (await request.json()).get("code", ""))
    try:
        await A.client.sign_in(phone=A.phone, code=code, phone_code_hash=A.phone_code_hash)
    except SessionPasswordNeededError:
        A.login = {"stage": "need_password"}
        return web.json_response({"ok": True})
    except (PhoneCodeInvalidError, PhoneCodeExpiredError):
        return err("The code is wrong or has expired")
    except Exception as e:
        return err(f"Login failed: {friendly(e)}")
    await A.on_logged_in()
    return web.json_response({"ok": True})


@routes.post("/api/login/password")
async def login_password(request):
    pw = (await request.json()).get("password", "")
    try:
        await A.client.sign_in(password=pw)
    except PasswordHashInvalidError:
        return err("Wrong two-step verification password")
    except Exception as e:
        return err(f"Login failed: {friendly(e)}")
    await A.on_logged_in()
    return web.json_response({"ok": True})


@routes.post("/api/login/cancel")
async def login_cancel(_):
    if A.qr_task:
        A.qr_task.cancel()
    A.login = {"stage": "idle"}
    return web.json_response({"ok": True})


@routes.post("/api/logout")
async def logout(_):
    if A.client and A.me:
        await A.client.log_out()
    A.client, A.me = None, None
    await A.ensure_client()
    return web.json_response({"ok": True})


@routes.get("/api/dialogs")
async def dialogs(_):
    if not (A.client and A.me):
        return err("Log in to Telegram first")
    selected = {g["id"] for g in A.config()["groups"]}
    out = []
    async for d in A.client.iter_dialogs():
        if d.is_group or (d.is_channel and not d.is_user):
            out.append({
                "id": d.id,
                "title": d.name,
                "kind": "Channel" if (d.is_channel and not d.is_group) else "Group",
                "unread": d.unread_count,
                "selected": d.id in selected,
            })
    return web.json_response({"ok": True, "dialogs": out})


@routes.get("/api/config")
async def get_config(_):
    return web.json_response({**A.config(), "languages": LANGUAGES})


@routes.post("/api/config")
async def save_config(request):
    data = await request.json()
    cfg = A.config()
    if "groups" in data:
        cfg["groups"] = [{"id": int(g["id"]), "title": str(g["title"])} for g in data["groups"]]
    if "interests" in data:
        cfg["interests"] = str(data["interests"]).strip() or core.DEFAULT_INTERESTS
    if "daily_time" in data:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", data["daily_time"]):
            return err("Time must be in HH:MM format")
        cfg["daily_time"] = data["daily_time"]
    if "enabled" in data:
        cfg["enabled"] = bool(data["enabled"])
    if "lookback_hours" in data:
        cfg["lookback_hours"] = max(1, min(168, int(data["lookback_hours"])))
    if "summary_language" in data:
        if data["summary_language"] not in LANGUAGES:
            return err("Unsupported language")
        cfg["summary_language"] = data["summary_language"]
    core.save_json(core.CONFIG_FILE, cfg)
    return web.json_response({"ok": True})


@routes.post("/api/run")
async def run_now(_):
    if not (A.client and A.me):
        return err("Log in to Telegram first")
    if not A.config()["groups"]:
        return err("Pick the groups to monitor under Groups first")
    if A.running:
        return err("A digest is already running, please wait")
    asyncio.create_task(A.do_run("manual"))
    return web.json_response({"ok": True})


@routes.get("/api/history")
async def history(_):
    return web.json_response(core.load_json(core.HISTORY_FILE, [])[:50])


# ---------- start-up ----------

def already_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


async def serve(open_browser: bool) -> None:
    await A.ensure_client()
    app = web.Application(middlewares=[guard])
    app.add_routes(routes)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, HOST, PORT).start()
    A.log(f"TG Digest is running at {URL}")
    if open_browser:
        webbrowser.open(URL)
    await A.scheduler()


def main() -> None:
    load_dotenv(ENV_FILE)
    p = argparse.ArgumentParser()
    p.add_argument("--background", action="store_true", help="don't open the browser (for start-up at login)")
    args = p.parse_args()

    if sys.stdout is None or sys.stderr is None:   # pythonw has no console: write output to app.log
        log = open(core.BASE / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    else:
        for s in (sys.stdout, sys.stderr):
            s.reconfigure(encoding="utf-8")

    if already_running():
        if not args.background:
            webbrowser.open(URL)
        return
    try:
        asyncio.run(serve(open_browser=not args.background))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
