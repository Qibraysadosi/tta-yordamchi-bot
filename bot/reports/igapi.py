"""Mini App «Instagram» bo'limi uchun JSON API (/api/ig/..., v1.21) — faqat bot egasiga (webapp.py middleware).

Ma'lumot va amallar Instagram botining o'zida (bot/instabot.py → bot/reports/instagram.py): bu yerda faqat tekshirish
va o'tkazish. Mijozga yozilgan xabar Instagram boti orqali ketadi (bot shu suhbatda bir necha soat jim turadi)."""
from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from aiohttp import web

from ..instabot import InstabotError

if TYPE_CHECKING:
    from .instagram import InstagramService
    from .service import ReportService

log = logging.getLogger(__name__)

TEXT_MAX = 2000  # mijozga yoki savolga javob (Instagram boti uzun matnni bo'laklab yuboradi)
IG_ID_RE = re.compile(r"[0-9A-Za-z_.-]{1,64}")


def _json(data: Any, status: int = 200) -> web.Response:
    return web.Response(text=json.dumps(data, ensure_ascii=False), status=status, content_type="application/json",
                        charset="utf-8")


def _error(message: str, status: int = 400, code: str = "error") -> web.Response:
    return _json({"error": code, "message": message}, status)


def _bad(message: str, cls: type[web.HTTPException] = web.HTTPBadRequest) -> web.HTTPException:
    """So'rovdagi xato — JSON javob bilan (Mini App xabarni ko'rsatadi)."""
    return cls(text=json.dumps({"error": "error", "message": message}, ensure_ascii=False),
               content_type="application/json")


class InstagramAPI:
    def __init__(self, service: "ReportService") -> None:
        self.service = service

    @property
    def ig(self) -> "InstagramService":
        return self.service.instagram

    def routes(self, add) -> None:
        add("GET", "/api/ig/overview", self.overview)
        add("GET", "/api/ig/chats", self.chats)
        add("GET", "/api/ig/chats/{ig_id}", self.chat)
        add("POST", "/api/ig/chats/{ig_id}/send", self.send)
        add("POST", "/api/ig/chats/{ig_id}/resume", self.resume)
        add("GET", "/api/ig/questions", self.questions)
        add("POST", "/api/ig/questions/{qid}/{action}", self.question_action)
        add("GET", "/api/ig/leads", self.leads)
        add("POST", "/api/ig/leads/{lead_id}/status", self.lead_status)
        add("POST", "/api/ig/pause", self.pause)

    async def _run(self, build: Callable[[], Awaitable[Any]]) -> web.Response:
        if not self.ig.connected:
            return _error(self.ig.not_connected(), 409, "not_connected")
        try:
            return _json(await build())
        except InstabotError as exc:
            return _error(str(exc), 502 if exc.retryable or exc.auth else 400, "instagram")
        except web.HTTPException:
            raise
        except Exception:  # noqa: BLE001 — kutilmagan javob shakli: Mini App tushunarli xabar ko'rsatsin
            log.exception("Instagram bo'limi so'rovida xato")
            return _error("Instagram boti ma'lumotini o'qib bo'lmadi — birozdan keyin qayta oching", 502, "instagram")

    @staticmethod
    async def _body(request: web.Request) -> dict:
        try:
            data = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise _bad("JSON kutilgan edi")
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _ig_id(request: web.Request) -> str:
        ig_id = request.match_info.get("ig_id", "")
        if not IG_ID_RE.fullmatch(ig_id):
            raise _bad("Suhbat ID noto'g'ri")
        return ig_id

    @staticmethod
    def _number(request: web.Request, name: str) -> int:
        raw = request.match_info.get(name, "")
        if not raw.isdigit() or len(raw) > 12:
            raise _bad("ID noto'g'ri")
        return int(raw)

    @staticmethod
    def _text(body: dict) -> str | None:
        text = str(body.get("text") or "").strip()
        return text if 0 < len(text) <= TEXT_MAX else None

    # ------------------------------------------------------------------ o'qish
    async def overview(self, request: web.Request) -> web.Response:
        return await self._run(lambda: self.ig.web_overview(self.service.now()))

    async def chats(self, request: web.Request) -> web.Response:
        kind = "all" if request.query.get("kind") == "all" else "waiting"
        return await self._run(lambda: self.ig.web_chats(kind, self.service.now()))

    async def chat(self, request: web.Request) -> web.Response:
        ig_id = self._ig_id(request)
        return await self._run(lambda: self.ig.web_chat(ig_id, self.service.now()))

    async def questions(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_questions)

    async def leads(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_leads)

    # ------------------------------------------------------------------ amallar
    async def send(self, request: web.Request) -> web.Response:
        ig_id = self._ig_id(request)
        text = self._text(await self._body(request))
        if text is None:
            return _error(f"Xabar matni bo'sh yoki juda uzun ({TEXT_MAX} belgigacha)")

        async def build() -> dict:
            message = await self.ig.act(lambda c: c.send(ig_id, text))
            log.info("Instagram: egasi Mini App'dan mijozga yozdi (%s belgi)", len(text))
            return {"ok": True, "message": message or "Yuborildi"}
        return await self._run(build)

    async def resume(self, request: web.Request) -> web.Response:
        ig_id = self._ig_id(request)

        async def build() -> dict:
            return {"ok": True, "message": await self.ig.act(lambda c: c.resume(ig_id)) or "Bot qaytdi"}
        return await self._run(build)

    async def question_action(self, request: web.Request) -> web.Response:
        qid = self._number(request, "qid")
        action = request.match_info.get("action", "")
        if action not in ("answer", "handoff", "dismiss"):
            raise _bad("Bunday amal yo'q", web.HTTPNotFound)
        text = ""
        if action == "answer":
            found = self._text(await self._body(request))
            if found is None:
                return _error(f"Javob matni bo'sh yoki juda uzun ({TEXT_MAX} belgigacha)")
            text = found

        async def build() -> dict:
            if action == "answer":
                message = await self.ig.act(lambda c: c.answer(qid, text))
            elif action == "handoff":
                message = await self.ig.act(lambda c: c.handoff(qid))
            else:
                message = await self.ig.act(lambda c: c.dismiss(qid))
            return {"ok": True, "message": message or "Bajarildi"}
        return await self._run(build)

    async def lead_status(self, request: web.Request) -> web.Response:
        lead_id = self._number(request, "lead_id")
        status = str((await self._body(request)).get("status") or "")
        if not re.fullmatch(r"[a-z_]{2,20}", status):
            return _error("Holat noto'g'ri")

        async def build() -> dict:
            return {"ok": True, "message": await self.ig.act(lambda c: c.set_lead_status(lead_id, status)) or "Saqlandi"}
        return await self._run(build)

    async def pause(self, request: web.Request) -> web.Response:
        body = await self._body(request)
        if not isinstance(body.get("paused"), bool):
            return _error("paused: true yoki false")
        paused = body["paused"]

        async def build() -> dict:
            data = await self.ig.act(lambda c: c.pause(paused))
            log.info("Instagram: egasi avto-javobni %s", "to'xtatdi" if paused else "yoqdi")
            return {"ok": True, "paused": bool(data.get("paused", paused)), "waiting": int(data.get("waiting") or 0),
                    "message": data.get("message") or ("⏸ To'xtatildi" if paused else "▶️ Yoqildi")}
        return await self._run(build)
