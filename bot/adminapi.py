"""Mini App → Admin → Server va Sozlamalar uchun JSON API (v1.23): /api/admin/server, …/logs, …/restart,
…/update/* va …/env.

Faqat bot egasiga — /api/admin/* yo'llarini bot/webapp.py dagi middleware tekshiradi. Mantiq bot/server.py (holat,
loglar, qayta ishga tushirish, yangilanishni o'rnatish) va bot/envconf.py (.env sozlamalari) da; bu yerda faqat
so'rovni tekshirish va o'tkazish. Maxfiy qiymatlar (kalit, token) javoblarga hech qachon tushmaydi.

Yangilanish va oldingi versiyaga qaytish ilovaning o'zida tasdiqlanadi (stage → apply): manba — serverdagi .env da
yozilgan GitHub repo, uni ilovadan o'zgartirib bo'lmaydi (bot/envconf.py: scope)."""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from aiogram.exceptions import TelegramAPIError
from aiohttp import web

from . import envconf, server
from .github import GitHubError
from .handlers import UpdateCancelled, send_log_file, stage_from_github, stage_restore
from .updater import UpdateError

if TYPE_CHECKING:
    from aiogram import Bot

    from .handlers import AppContext

log = logging.getLogger(__name__)

LOG_LIMIT = 300  # bitta so'rovda ko'pi bilan shuncha yozuv
QUERY_MAX = 80
CHANGES_MAX = 60


def _json(data: Any, status: int = 200) -> web.Response:
    return web.Response(text=json.dumps(data, ensure_ascii=False), status=status, content_type="application/json",
                        charset="utf-8")


def _error(message: str, status: int = 400, code: str = "error", **extra: Any) -> web.Response:
    return _json({"error": code, "message": message, **extra}, status)


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="JSON kutilgan edi") from None
    return data if isinstance(data, dict) else {}


class ServerAPI:
    def __init__(self, ctx: "AppContext", bot: "Bot", uid_key: Any) -> None:
        self.ctx = ctx
        self.bot = bot
        self.uid_key = uid_key

    def routes(self, add) -> None:
        add("GET", "/api/admin/server", self.status)
        add("POST", "/api/admin/restart", self.restart)
        add("GET", "/api/admin/logs", self.logs)
        add("POST", "/api/admin/logs/send", self.logs_send)
        add("POST", "/api/admin/update/check", self.update_check)
        add("POST", "/api/admin/update/stage", self.update_stage)
        add("POST", "/api/admin/update/apply", self.update_apply)
        add("POST", "/api/admin/update/cancel", self.update_cancel)
        add("GET", "/api/admin/env", self.env)
        add("POST", "/api/admin/env", self.env_save)

    # ------------------------------------------------------------------ holat va qayta ishga tushirish
    async def status(self, request: web.Request) -> web.Response:
        uid: int = request[self.uid_key]
        data = await server.status(self.ctx)
        staged = self.ctx.staged.get(uid)  # ilova yopilib qayta ochilsa ham tasdiq oynasi yo'qolmaydi
        data["staged"] = server.staged_payload(staged) if staged is not None else None
        return _json(data)

    async def restart(self, request: web.Request) -> web.Response:
        body = await _body(request)
        outcome = await server.restart(self.ctx, request[self.uid_key], force=bool(body.get("force")))
        if not outcome.ok:
            return _error(outcome.text, 409, outcome.code, busy=server.busy(self.ctx))
        return _json({"ok": True, "message": outcome.text, "boot": int(server.STARTED)})

    # ------------------------------------------------------------------ loglar
    async def logs(self, request: web.Request) -> web.Response:
        level = (request.query.get("level") or "all").strip().lower()
        query = (request.query.get("q") or "").strip()[:QUERY_MAX]
        try:
            limit = min(max(int(request.query.get("limit") or LOG_LIMIT), 1), LOG_LIMIT)
        except ValueError:
            limit = LOG_LIMIT
        return _json(server.logs_payload(self.ctx, level, query, limit))

    async def logs_send(self, request: web.Request) -> web.Response:
        try:
            sent = await send_log_file(self.bot, self.ctx, request[self.uid_key])
        except TelegramAPIError as exc:
            log.warning("Log fayli yuborilmadi: %s", exc)
            return _error("Telegram faylni yubormadi — birozdan keyin urinib ko'ring.", 502, "telegram")
        if not sent:
            return _error("Loglar bo'sh.", 409, "empty")
        return _json({"ok": True, "message": "Log fayli chatga yuborildi."})

    # ------------------------------------------------------------------ yangilanish
    async def update_check(self, request: web.Request) -> web.Response:
        """GitHub'da yangi versiya bormi — faqat ma'lumot, yuklamaydi."""
        ctx = self.ctx
        if ctx.github is None or ctx.updater is None:
            return _error("GitHub'dan yangilash o'chiq (.env → GITHUB_REPO)", 409, "disabled")
        try:
            return _json({"ok": True, **await server.check_update(ctx)})
        except GitHubError as exc:
            return _error(f"GitHub tekshirilmadi: {exc}", 409, "github")

    async def update_stage(self, request: web.Request) -> web.Response:
        """Yangilanishni tayyorlaydi (yuklab, tekshiradi) va tasdiq uchun xulosasini qaytaradi; o'rnatmaydi.
        source: «github» — so'nggi versiya; «restore» — oldingi versiyaga qaytish."""
        uid: int = request[self.uid_key]
        ctx = self.ctx
        body = await _body(request)
        source = str(body.get("source") or "github")
        try:
            if source == "restore":
                staged = await stage_restore(ctx, uid)
            elif source == "github":
                if ctx.github is None or ctx.updater is None:
                    return _error("GitHub'dan yangilash o'chiq (.env → GITHUB_REPO)", 409, "disabled")
                staged = await stage_from_github(ctx, uid)
            else:
                return _error("Noma'lum manba")
        except UpdateCancelled:
            return _error("Bekor qilindi. Joriy versiya o'zgarmadi.", 409, "cancelled")
        except (GitHubError, UpdateError) as exc:
            return _error(str(exc), 409, "nothing" if source == "restore" else "github")
        except Exception:  # noqa: BLE001
            log.exception("Yangilanishni tayyorlashda xato")
            return _error("Yangilanishni tayyorlab bo'lmadi — loglarni tekshiring.", 500, "failed")
        return _json({"ok": True, "staged": server.staged_payload(staged)})

    async def update_apply(self, request: web.Request) -> web.Response:
        """Tasdiqlangan yangilanishni o'rnatadi va botni qayta ishga tushiradi (javob yuborilgach)."""
        uid: int = request[self.uid_key]
        body = await _body(request)
        try:
            staged = await server.install(self.ctx, uid, str(body.get("id") or ""))
        except server.UpdateStale:
            return _error("Bu so'rov eskirgan — qaytadan tekshiring.", 409, "stale")
        except server.BotBusy:
            return _error("Hozir javob yozilmoqda — tugagach qayta urinib ko'ring.", 409, "busy")
        except Exception as exc:  # noqa: BLE001 — har qanday xatoni egasiga ko'rsatamiz
            log.exception("Yangilanishni o'rnatib bo'lmadi")
            return _error(f"O'rnatishda xato: {exc}. Joriy versiya o'zgarmadi.", 500, "failed")
        server.schedule_restart(self.ctx)
        done = "tiklandi" if staged.is_restore else "o'rnatildi"
        return _json({
            "ok": True, "version": staged.version, "restore": staged.is_restore, "boot": int(server.STARTED),
            "message": f"v{staged.version} {done} — bot qayta ishga tushmoqda. Natijasi chatga ham yoziladi.",
        })

    async def update_cancel(self, request: web.Request) -> web.Response:
        uid: int = request[self.uid_key]
        body = await _body(request)
        staged = self.ctx.staged.get(uid)
        if staged is not None and staged.id == str(body.get("id") or ""):
            self.ctx.staged.pop(uid, None)
            self.ctx.updater.discard(staged)
        return _json({"ok": True})

    # ------------------------------------------------------------------ .env sozlamalari
    async def env(self, request: web.Request) -> web.Response:
        return _json(envconf.overview(self.ctx))

    async def env_save(self, request: web.Request) -> web.Response:
        """{"changes": {NOM: qiymat | null}} — hammasi tekshiriladi; bittasi yaroqsiz bo'lsa hech narsa yozilmaydi."""
        body = await _body(request)
        changes = body.get("changes")
        if not isinstance(changes, dict) or not changes:
            return _error("O'zgartiriladigan sozlama yo'q")
        if len(changes) > CHANGES_MAX:
            return _error("Bir yo'la juda ko'p sozlama")
        result = await envconf.save(self.ctx, changes, uid=request[self.uid_key], origin=envconf.APP)
        if not result.ok:
            return _error(result.message, 400, "invalid", errors=result.errors)
        return _json({"ok": True, "message": result.message, "warnings": result.warnings, "changed": result.changed,
                      **envconf.overview(self.ctx)})
