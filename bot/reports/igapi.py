"""Mini App «Instagram» bo'limi uchun JSON API (/api/ig/..., v1.21) — faqat bot egasiga (webapp.py middleware).

Ma'lumot va amallar Instagram botining o'zida (bot/instabot.py → bot/reports/instagram.py): bu yerda faqat tekshirish
va o'tkazish. Mijozga yozilgan xabar Instagram boti orqali ketadi (bot shu suhbatda bir necha soat jim turadi).

v1.25: javob navbati (davom ettirish / o'tkazib yuborish, kunlik limit), bloklash, «Bot» ekrani — o'qitish suhbati
(bo'sh joylarni to'ldirish bilan), sinov suhbati (javobni tuzatish bilan), takliflar, bilimlar bazasi (ko'rish), hisobot,
tekshiruv, Instagram botining sozlamalari, loglari va zaxira nusxasi; lidlar Excel fayli — egasining chatiga.
AI tahlil, maslahatchi va sinov savollari — fon vazifasida, natija egasining chatiga keladi."""
from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from aiogram.types import BufferedInputFile
from aiohttp import web

from ..instabot import InstabotClient, InstabotError
from .instagram import SETTING_OK, plain, tidy

if TYPE_CHECKING:
    from .instagram import InstagramService
    from .service import ReportService

log = logging.getLogger(__name__)

TEXT_MAX = 2000  # mijozga yoki savolga javob (Instagram boti uzun matnni bo'laklab yuboradi)
TEACH_MAX = 4000  # o'qitish suhbatidagi xabar
REPORT_HOURS = (24, 168, 720)  # hisobot davri: 1, 7, 30 kun
ANALYZE_DAYS = (7, 14, 30)
EXCEL_DAYS = (7, 30, 90, 365)  # lidlar Excel fayli
IDS_MAX = 100
SETTING_KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,39}")
SETTING_MAX = 200  # sozlama qiymati (model nomi, ish vaqti, kanal ID'si)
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
    def __init__(self, service: "ReportService", bot: Any = None, uid_key: Any = None) -> None:
        self.service = service
        self.bot = bot  # fon vazifalari natijasini egasining chatiga yuborish uchun
        self.uid_key = uid_key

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
        # v1.25
        add("POST", "/api/ig/queue/resume", self.queue_resume)
        add("POST", "/api/ig/queue/budget_off", self.budget_off)
        add("POST", "/api/ig/chats/{ig_id}/block", self.block)
        add("GET", "/api/ig/bot", self.bot_info)
        add("POST", "/api/ig/report", self.report)
        add("POST", "/api/ig/analyze", self.analyze)
        add("GET", "/api/ig/suggestions", self.suggestions)
        add("POST", "/api/ig/suggestions/{action}", self.suggestions_action)
        add("GET", "/api/ig/teach", self.teach_history)
        add("POST", "/api/ig/teach", self.teach)
        add("POST", "/api/ig/teach/fill", self.teach_fill)
        add("POST", "/api/ig/teach/undo", self.teach_undo)
        add("POST", "/api/ig/teach/clear", self.teach_clear)
        add("GET", "/api/ig/knowledge", self.knowledge)
        add("GET", "/api/ig/test", self.test_state)
        add("POST", "/api/ig/test", self.test_message)
        add("POST", "/api/ig/test/start", self.test_start)
        add("POST", "/api/ig/test/fix", self.test_fix)
        add("POST", "/api/ig/tests", self.tests)
        add("GET", "/api/ig/coach", self.coach)
        add("POST", "/api/ig/coach/run", self.coach_run)
        add("POST", "/api/ig/diagnostics", self.diagnostics)
        add("GET", "/api/ig/settings", self.settings)
        add("POST", "/api/ig/settings", self.settings_set)
        add("GET", "/api/ig/logs", self.logs)
        add("POST", "/api/ig/backup", self.backup)
        add("POST", "/api/ig/leads/excel", self.leads_excel)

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

    # ------------------------------------------------------------------ v1.25: navbat va bloklash
    async def queue_resume(self, request: web.Request) -> web.Response:
        """Pauza paytida yozgan mijozlar: {"answer": true} — javob berishni boshlash, false — o'tkazib yuborish."""
        body = await self._body(request)
        if not isinstance(body.get("answer"), bool):
            return _error("answer: true yoki false")
        answer = body["answer"]

        async def build() -> dict:
            message = await self.ig.act(lambda c: c.queue_resume(answer))
            log.info("Instagram: egasi kutayotgan suhbatlarni %s", "davom ettirdi" if answer else "o'tkazib yubordi")
            return {"ok": True, "message": tidy(message) or "Bajarildi"}
        return await self._run(build)

    async def budget_off(self, request: web.Request) -> web.Response:
        async def build() -> dict:
            message = await self.ig.act(lambda c: c.budget_off())
            log.info("Instagram: egasi bugungi javob limitini olib tashladi")
            return {"ok": True, "message": tidy(message) or "Bugungi limit olib tashlandi"}
        return await self._run(build)

    async def block(self, request: web.Request) -> web.Response:
        ig_id = self._ig_id(request)
        body = await self._body(request)
        if not isinstance(body.get("blocked"), bool):
            return _error("blocked: true yoki false")
        blocked = body["blocked"]

        async def build() -> dict:
            message = await self.ig.act(lambda c: c.block(ig_id, blocked))
            log.info("Instagram: egasi suhbatni %s", "blokladi" if blocked else "blokdan chiqardi")
            return {"ok": True, "blocked": blocked, "message": tidy(message) or ("Bloklandi" if blocked else "Blokdan chiqarildi")}
        return await self._run(build)

    # ------------------------------------------------------------------ v1.25: «Bot» ekrani
    async def bot_info(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_bot)

    async def report(self, request: web.Request) -> web.Response:
        hours = (await self._body(request)).get("hours")
        if hours not in REPORT_HOURS:
            return _error("Davr: 24, 168 yoki 720 soat")

        async def build() -> dict:
            return {"ok": True, "hours": hours, "text": tidy(await self.ig.client().report(hours)) or "Hisobot bo'sh."}
        return await self._run(build)

    def _background(self, request: web.Request, name: str, title: str, busy: str,
                    work: Callable[[InstabotClient], Awaitable[str]]) -> web.Response:
        """Uzoq AI amalini fon vazifasida boshlaydi — natija egasining chatiga keladi. Ketayotgan bo'lsa — 409."""
        if not self.ig.connected:
            return _error(self.ig.not_connected(), 409, "not_connected")
        if not self.ig.start_job(name, self.bot, request[self.uid_key], title, work):
            return _error(busy, 409, "busy")
        log.info("Instagram: egasi «%s» ni boshladi", name)
        return _json({"ok": True, "started": True, "message": "Boshlandi — natija 1–3 daqiqada chatga keladi"})

    async def analyze(self, request: web.Request) -> web.Response:
        """So'nggi kunlar suhbatlarining AI tahlili (bilimlar bazasi uchun tavsiyalar) — natija chatga keladi."""
        days = (await self._body(request)).get("days", ANALYZE_DAYS[0])
        if days not in ANALYZE_DAYS:
            return _error("Davr: 7, 14 yoki 30 kun")

        return self._background(request, "analyze", f"Instagram — suhbatlar tahlili ({days} kun)",
                                "Tahlil allaqachon ketmoqda — natija chatga keladi.", lambda c: c.analyze(days))

    async def suggestions(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_suggestions)

    async def suggestions_action(self, request: web.Request) -> web.Response:
        action = request.match_info.get("action", "")
        if action not in ("apply", "reject"):
            raise _bad("Bunday amal yo'q", web.HTTPNotFound)
        raw = (await self._body(request)).get("ids")
        if (not isinstance(raw, list) or not raw or len(raw) > IDS_MAX
                or not all(isinstance(i, int) and not isinstance(i, bool) and 0 < i < 10 ** 12 for i in raw)):
            return _error("Takliflarni tanlang")
        ids = list(dict.fromkeys(raw))

        async def build() -> dict:
            if action == "apply":
                data = await self.ig.act(lambda c: c.suggestions_apply(ids))
            else:
                data = await self.ig.act(lambda c: c.suggestions_reject(ids))
            log.info("Instagram: egasi %s ta taklifni %s", len(ids), "qo'shdi" if action == "apply" else "rad etdi")
            return {"ok": True, "message": tidy(data.get("message")) or "Bajarildi",
                    "items": self.ig.suggestion_items(data.get("items") or [])}
        return await self._run(build)

    @staticmethod
    def _message(body: dict, limit: int) -> str | None:
        text = str(body.get("text") or "").strip()
        return text if 0 < len(text) <= limit else None

    async def teach_history(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_teach)

    async def teach(self, request: web.Request) -> web.Response:
        """O'qitish: egasining xabari → Instagram botining o'qituvchi AI'si bilimlar bazasini yangilaydi → javobi."""
        text = self._message(await self._body(request), TEACH_MAX)
        if text is None:
            return _error(f"Xabar bo'sh yoki juda uzun ({TEACH_MAX} belgigacha)")

        async def build() -> dict:
            reply = await self.ig.act(lambda c: c.teach(text))
            log.info("Instagram: egasi botni o'qitdi (%s belgi)", len(text))
            return {"ok": True, "reply": tidy(reply) or "Javob bo'sh keldi."}
        return await self._run(build)

    async def teach_fill(self, request: web.Request) -> web.Response:
        """To'ldirish rejimi: o'qituvchi AI bilimlar bazasidagi bo'sh joylar bo'yicha o'zi savol beradi."""
        async def build() -> dict:
            reply = await self.ig.act(lambda c: c.fill())
            log.info("Instagram: egasi bo'sh joylarni to'ldirishni boshladi")
            return {"ok": True, "reply": tidy(reply) or "Javob bo'sh keldi."}
        return await self._run(build)

    async def teach_undo(self, request: web.Request) -> web.Response:
        async def build() -> dict:
            message = await self.ig.act(lambda c: c.undo())
            log.info("Instagram: egasi bilimlar bazasidagi oxirgi o'zgarishni qaytardi")
            return {"ok": True, "message": tidy(message) or "Qaytarildi"}
        return await self._run(build)

    async def teach_clear(self, request: web.Request) -> web.Response:
        async def build() -> dict:
            return {"ok": True, "message": tidy(await self.ig.act(lambda c: c.teach_clear())) or "Tozalandi"}
        return await self._run(build)

    async def knowledge(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_knowledge)

    # ------------------------------------------------------------------ v1.25: sinov suhbati
    async def test_state(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_test)

    async def test_start(self, request: web.Request) -> web.Response:
        async def build() -> dict:
            await self.ig.client().test_start()  # Instagram botining javobi — Telegram uchun yo'riqnoma, ilovaga kerak emas
            return {"ok": True, "message": "Sinov suhbati yangidan boshlandi"}
        return await self._run(build)

    async def test_message(self, request: web.Request) -> web.Response:
        """Egasi mijoz bo'lib yozadi → bot haqiqiy mijozga bergandek javob beradi (Instagram'ga hech narsa ketmaydi)."""
        text = self._message(await self._body(request), TEXT_MAX)
        if text is None:
            return _error(f"Xabar bo'sh yoki juda uzun ({TEXT_MAX} belgigacha)")

        async def build() -> dict:
            data = await self.ig.client().test_message(text)
            if not data.get("ok"):
                raise InstabotError(tidy(data.get("text")) or "Bot javob bera olmadi.", retryable=True)
            return {"ok": True, "reply": plain(data.get("reply")) or "(bot javob yozmadi)",
                    "actions": [plain(a) for a in data.get("actions") or [] if plain(a)]}
        return await self._run(build)

    async def test_fix(self, request: web.Request) -> web.Response:
        """Oxirgi javobni tuzatish: o'qituvchi AI bilimlar bazasini o'zgartiradi, bot o'sha savolga qayta javob beradi."""
        text = self._message(await self._body(request), TEACH_MAX)
        if text is None:
            return _error(f"Tuzatish matni bo'sh yoki juda uzun ({TEACH_MAX} belgigacha)")

        async def build() -> dict:
            data = await self.ig.act(lambda c: c.test_fix(text))
            if not data.get("ok"):
                raise InstabotError(tidy(data.get("text")) or "Tuzatib bo'lmadi.")
            log.info("Instagram: egasi sinov suhbatida javobni tuzatdi (%s belgi)", len(text))
            return {"ok": True, "note": tidy(data.get("text")), "again": tidy(data.get("again"))}
        return await self._run(build)

    async def tests(self, request: web.Request) -> web.Response:
        """Sinov savollari (bilimlar bazasidagi «Sinov savollari» bo'limi yoki standart savollar) — natija chatga."""
        return self._background(request, "tests", "Instagram — sinov savollari",
                                "Sinov allaqachon ketmoqda — natija chatga keladi.", lambda c: c.tests())

    # ------------------------------------------------------------------ v1.25: maslahatchi va tekshiruv
    async def coach(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_coach)

    async def coach_run(self, request: web.Request) -> web.Response:
        """Maslahatchi: so'nggi kunlar bo'yicha maslahat — fon vazifasida, natija chatga keladi."""
        days = (await self._body(request)).get("days", ANALYZE_DAYS[0])
        if days not in ANALYZE_DAYS:
            return _error("Davr: 7, 14 yoki 30 kun")

        async def work(client: InstabotClient) -> str:
            data = await client.coach_run(days)
            if not data.get("ok"):
                return str(data.get("message") or "Maslahat tuzilmadi.")
            count = int(data.get("suggestions") or 0)
            return str(data.get("text") or "") + (
                f"\n\n💡 {count} ta yangi taklif — ilovada: Instagram → Bot → Takliflar" if count else "")

        return self._background(request, "coach", f"Instagram — maslahatchi ({days} kun)",
                                "Maslahat allaqachon tayyorlanmoqda — natija chatga keladi.", work)

    async def diagnostics(self, request: web.Request) -> web.Response:
        async def build() -> dict:
            return {"ok": True, "text": self.ig.safe(await self.ig.client().diagnostics()) or "Natija bo'sh keldi."}
        return await self._run(build)

    # ------------------------------------------------------------------ v1.25: sozlamalar, loglar, zaxira, Excel
    async def settings(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_settings)

    async def settings_set(self, request: web.Request) -> web.Response:
        """{"key", "value"} — o'zgartirish (bool uchun true / false), {"key", "reset": true} — standartga qaytarish.
        Qiymatni Instagram botining o'zi tekshiradi (chegaralar, model sinovi, kanalni ko'rishi)."""
        body = await self._body(request)
        key = body.get("key")
        if not isinstance(key, str) or not SETTING_KEY_RE.fullmatch(key):
            return _error("Sozlama nomi noto'g'ri")
        reset = body.get("reset") is True
        value = body.get("value")
        if isinstance(value, bool):
            value = "ha" if value else "yo'q"
        elif isinstance(value, (int, float)):
            value = str(value)
        if not reset and (not isinstance(value, str) or len(value) > SETTING_MAX or "\n" in value):
            return _error(f"Qiymat noto'g'ri ({SETTING_MAX} belgigacha, bitta qator)")

        async def build() -> dict:
            if reset:
                data = await self.ig.act(lambda c: c.settings_reset(key))
            else:
                data = await self.ig.act(lambda c: c.settings_set(key, value.strip()))
            message = tidy(data.get("message")).split("\n")[0]
            if not message.startswith(SETTING_OK):  # «⚠️ kunlik_limit: 0 dan 100000 gacha…», «Bunday sozlama yo'q»
                raise _bad(message.removeprefix("⚠️").strip() or "Sozlama saqlanmadi")
            log.info("Instagram: egasi «%s» sozlamasini %s", key, "standartga qaytardi" if reset else "o'zgartirdi")
            return {"ok": True, "message": message, **self.ig.settings_view(data.get("items") or [])}
        return await self._run(build)

    async def logs(self, request: web.Request) -> web.Response:
        return await self._run(self.ig.web_logs)

    async def backup(self, request: web.Request) -> web.Response:
        async def build() -> dict:
            message = await self.ig.client().backup()
            log.info("Instagram: egasi zaxira nusxa oldi")
            return {"ok": True, "message": tidy(message) or "Zaxira nusxa olindi"}
        return await self._run(build)

    async def leads_excel(self, request: web.Request) -> web.Response:
        """Instagram lidlari Excel fayli (Instagram boti yasaydi) — egasining shu botdagi chatiga hujjat bo'lib."""
        days = (await self._body(request)).get("days", EXCEL_DAYS[1])
        if days not in EXCEL_DAYS:
            return _error("Davr: 7, 30, 90 yoki 365 kun")
        uid = request[self.uid_key]

        async def build() -> dict:
            content = await self.ig.client().leads_xlsx(days)
            try:
                await self.bot.send_document(uid, BufferedInputFile(content, f"instagram-lidlar-{days}-kun.xlsx"),
                                             caption=f"📷 Instagram lidlari — so'nggi {days} kun")
            except TelegramForbiddenError:
                raise _bad("Bot sizga yoza olmaydi: botni oching va /start bosing, keyin qayta urinib ko'ring.",
                           web.HTTPConflict) from None
            except TelegramAPIError as exc:
                log.warning("Instagram lidlari fayli yuborilmadi: %s", exc)
                raise _bad("Fayl yuborilmadi: Telegram bilan aloqa yo'q. Birozdan keyin qayta urinib ko'ring.",
                           web.HTTPBadGateway) from None
            log.info("Instagram: egasi lidlar Excel faylini oldi (%s kun, %s bayt)", days, len(content))
            return {"ok": True, "message": "Excel fayli chatga yuborildi"}
        return await self._run(build)

