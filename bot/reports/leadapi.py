"""Mini App «Hisobotlar» bo'limi, v1.24: Lidlar (ro'yxat, karta, natijani belgilash, operatorlarga eslatma), qayta
qo'ng'iroq navbati, Vaucherlar, Reklama (Meta Ads) va tezkor amallar (kundalik, tavsiya, ixtiyoriy davr Excel) —
avval faqat chat buyruqlarida bo'lgan ishlar. Yo'llarni ReportAPI.routes ulaydi (/api/report/...).

Kirish (webapp.py middleware): GET — egasi va rahbarlar, boshqa metodlar — faqat egasi. Rahbarga telefonlar va
matnlardagi raqamlar yashirilgan (leadlist / hide_numbers); Reklama — faqat egasiga (shu yerda tekshiriladi).
Hisob-kitob shu yerda emas: leadlist (AI vositasi report_leads bilan bitta mantiq), followups, vouchers, ads."""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from aiohttp import web

from . import insights, leadlist, vouchers
from .api import MIN_DAY, ReportAPI, _day_label, _error, _json
from .assistant import ReportToolError, resolve_window
from .handlers import ADVICE_BUSY, ADVICE_SAVED, advice_now, journal_now
from .insights import InsightError
from .stats import OTHER, current_day, display_day, neighbour_day, period_bounds
from .store import Lead, iso

if TYPE_CHECKING:
    from .service import ReportService

log = logging.getLogger(__name__)

SEARCH_DAYS = 60  # qidiruv shuncha kun ichidagi lidlardan (ism yoki telefon)
BACKLOG_DAYS = 7  # «belgilanmagan» ro'yxati: so'nggi shuncha kunda tushgan, hali hech kim belgilamagan lidlar (v1.24.1)
SEARCH_MIN = 2  # qidiruv so'zi kamida shuncha belgi
QUERY_LIMIT = 60
LIST_LIMIT = 300  # bitta ekrandagi lidlar (ko'p bo'lsa — eng so'nggilari)
VOUCHER_PERIODS = ("today", "this_week", "this_month", "last_month")
VOUCHER_LIMIT = 150
REMIND_COOLDOWN = 120.0  # soniya: «Operatorlarga eslatish» shuncha vaqtda bir marta
SEGMENT_DAYS = (7, 30)


class LeadAPI:
    def __init__(self, parent: ReportAPI) -> None:
        self.parent = parent
        self.ctx, self.bot = parent.ctx, parent.bot
        self.uid_key, self.user_key, self.access_key = parent.uid_key, parent.user_key, parent.access_key
        self._reminded_at = -REMIND_COOLDOWN  # oxirgi qo'lda eslatma (monotonic)

    @property
    def service(self) -> "ReportService":
        return self.ctx.reports

    def routes(self, add) -> None:
        add("GET", "/api/report/leads", self.leads)
        add("POST", "/api/report/leads/remind", self.remind)
        add("GET", "/api/report/leads/{lead_id}", self.lead)
        add("POST", "/api/report/leads/{lead_id}/status", self.set_status)
        add("GET", "/api/report/callbacks", self.callbacks)
        add("DELETE", "/api/report/callbacks/{followup_id}", self.drop_callback)
        add("GET", "/api/report/vouchers", self.vouchers)
        add("GET", "/api/report/ads", self.ads)
        add("GET", "/api/report/ads/segments", self.ads_segments)
        add("GET", "/api/report/more", self.more)
        add("POST", "/api/report/actions/journal", self.send_journal)
        add("POST", "/api/report/actions/advice", self.request_advice)
        add("POST", "/api/report/actions/excel", self.send_excel)

    # ------------------------------------------------------------------ yordamchilar
    def _owner(self, request: web.Request) -> bool:
        return bool(request[self.access_key].get("owner"))

    def _role(self, request: web.Request) -> str:
        return "owner" if self._owner(request) else "leader"

    async def _statuses(self) -> list[dict]:
        return [{"emoji": s.emoji, "label": s.label, "positive": s.positive} for s in await self.service.store.statuses()]

    async def _lead(self, request: web.Request) -> Lead | None:
        try:
            lead_id = int(request.match_info["lead_id"])
        except ValueError:
            return None
        return await self.service.store.lead(lead_id)

    async def _waiting(self, now: datetime) -> dict:
        """Navbat soni (tab va «Yana» ekranidagi belgi uchun): faol va'dalar; eskirganlar — alohida."""
        return await self.service.followups.waiting_counts(now)

    # ------------------------------------------------------------------ lidlar
    async def leads(self, request: web.Request) -> web.Response:
        """Tanlangan hisobot kunidagi lidlar (shu davrda tushgan yoki belgilangan), qidiruv (so'nggi SEARCH_DAYS kun)
        yoki scope=backlog — so'nggi BACKLOG_DAYS kunda tushgan, hali hech kim belgilamagan lidlar. status — natija
        emoji, «unmarked» (belgilanmagan) yoki bo'sh (hammasi)."""
        service = self.service
        await service.ensure()
        now = service.now()
        schedule = await service.schedule()
        masked = not self._owner(request)
        today = current_day(now, schedule)  # joriy (davom etayotgan) davr — eng keyingi ko'rsatiladigan kun
        day = display_day(now, schedule)
        raw = (request.query.get("day") or "").strip()
        if raw:
            try:
                day = datetime.strptime(raw, "%Y-%m-%d").date()
            except ValueError:
                return _error("Sana noto'g'ri (YYYY-MM-DD)")
            if day < MIN_DAY:
                return _error("Sana noto'g'ri (YYYY-MM-DD)")
            day = min(day, today)
        query = leadlist.norm(request.query.get("q"))[:QUERY_LIMIT]
        status = (request.query.get("status") or "").strip()
        start, end = period_bounds(day, schedule, service.tz)
        upto = now + leadlist.SAME_SECOND  # ilovadan hozirgina qo'yilgan belgi ham ko'rinsin
        backlog_from = now - timedelta(days=BACKLOG_DAYS)
        if len(query) < SEARCH_MIN and request.query.get("scope") == "backlog":
            mode, query, status = "backlog", "", ""
            waiting = {lead.id for lead in await service.store.unmarked_leads(iso(backlog_from), iso(upto), again=True)}
            found = await leadlist.collect(service, backlog_from, upto + leadlist.SAME_SECOND, schedule, upto,
                                           keep=lambda lead: lead.id in waiting)
        elif len(query) >= SEARCH_MIN:
            mode = "search"
            found = await leadlist.collect(
                service, now - timedelta(days=SEARCH_DAYS), upto + leadlist.SAME_SECOND, schedule, upto,
                keep=lambda lead: leadlist.fits(lead, search=query, masked=masked))
        else:
            mode, query = "day", ""
            found = await leadlist.collect(service, start, end, schedule, upto, day=day)
        entries = found.entries
        counts = leadlist.counts(entries)
        if status == leadlist.UNMARKED:
            entries = [entry for entry in entries if entry.status is None]
        elif status:
            entries = [entry for entry in entries if entry.status == status]
        total = len(entries)
        shown = entries[-LIST_LIMIT:]  # vaqt tartibida — ko'p bo'lsa eng so'nggilari; ekranda yangilari tepada
        data: dict[str, Any] = {
            "mode": mode, "day": day.isoformat(), "label": _day_label(day),
            "start": start.strftime("%Y-%m-%dT%H:%M"), "end": end.strftime("%Y-%m-%dT%H:%M"), "live": now < end,
            "prev": neighbour_day(day, schedule, -1).isoformat(),
            "next": neighbour_day(day, schedule, 1).isoformat() if day < today else None,
            "query": query, "search_days": SEARCH_DAYS, "status": status,
            "statuses": await self._statuses(), "other": OTHER, "counts": counts,
            "items": [leadlist.item(entry, found, service.tz, masked=masked, day=day if mode == "day" else None)
                      for entry in reversed(shown)],
            "total": total, "shown": len(shown), "role": self._role(request),
            "has_groups": bool(await service.store.groups_with("leads")),
            "callbacks": await self._waiting(now), "reach": await service.reach(self.bot),
            "backlog": {"days": BACKLOG_DAYS, "count": await service.store.unmarked_count(iso(backlog_from), iso(upto))},
        }
        if masked and mode == "search" and re.search(r"\d{3}", query):
            data["note"] = "Telefon raqami bo'yicha qidiruv rahbar uchun yopiq — ism bo'yicha qidiring."
        return _json(data)

    async def lead(self, request: web.Request) -> web.Response:
        service = self.service
        await service.ensure()
        lead = await self._lead(request)
        if lead is None:
            return _error("Lid topilmadi", 404, "not_found")
        owner = self._owner(request)
        data = await leadlist.card(service, lead, service.now(), masked=not owner,
                                   viewer=request[self.uid_key] if owner else None)
        data.update(statuses=await self._statuses(), other=OTHER, role=self._role(request))
        return _json(data)

    async def set_status(self, request: web.Request) -> web.Response:
        """Egasi lid natijasini ilovadan belgilaydi (yoki o'z belgisini olib tashlaydi): {"status": "👍" | null}."""
        service = self.service
        await service.ensure()
        lead = await self._lead(request)
        if lead is None:
            return _error("Lid topilmadi", 404, "not_found")
        body = await self.parent._body(request)
        emoji = str(body.get("status") or "").strip() or None
        uid = request[self.uid_key]
        store = service.store
        if uid in await store.excluded_ids():
            return _error("Siz «Istisnolar» ro'yxatidasiz — belgilaringiz sanalmaydi. Avval ro'yxatdan chiqing "
                          "(Yana → Operatorlar).", 409, "excluded")
        if emoji is None and await store.current_reaction(lead.id, uid) is None:
            return _error("Bu lidda sizning belgingiz yo'q.", 409, "no_mark")
        user = request[self.user_key]
        name = " ".join(str(part) for part in (user.get("first_name"), user.get("last_name")) if part)
        now = service.now()
        try:
            result = await leadlist.mark(service, self.bot, lead, uid, emoji, now, username=user.get("username"),
                                         name=name)
        except leadlist.LeadError as exc:
            return _error(str(exc))
        card = await leadlist.card(service, lead, now, masked=False, viewer=uid)
        card.update(statuses=await self._statuses(), other=OTHER, role="owner")
        if result["status"] is None:
            message = "Belgingiz olib tashlandi"
        else:
            label = next((s["label"] for s in card["statuses"] if s["emoji"] == result["status"]), "")
            message = f"Belgilandi: {result['status']} {label}".strip()
        if not result["posted"]:
            message += " · guruhdagi postga qo'yib bo'lmadi (hisobotda bor)"
        return _json({"ok": True, "message": message, "posted": result["posted"], "lead": card})

    async def remind(self, request: web.Request) -> web.Response:
        """Belgilanmagan lidlar haqida operatorlarga hozir eslatma (lichkaga)."""
        service = self.service
        await service.ensure()
        if time.monotonic() - self._reminded_at < REMIND_COOLDOWN:
            return _error("Eslatma hozirgina yuborildi — biroz kuting.", 429, "too_fast")
        result = await service.remind_now(self.bot, service.now())
        if not result["leads"]:
            return _json({"ok": True, "sent": 0, "leads": 0, "message": "Belgilanmagan lid yo'q"})
        if not result["operators"]:
            return _error("Eslatma oladigan operator yo'q: hech biri botni ochib «Start» bosmagan. Operatorlarga bot "
                          "havolasini yuboring.", 409, "no_operators")
        if not result["sent"]:
            return _error("Eslatma hech kimga yetmadi — operatorlar botni to'xtatgan bo'lishi mumkin.", 502, "not_sent")
        self._reminded_at = time.monotonic()
        return _json({"ok": True, "sent": result["sent"], "leads": result["leads"],
                      "message": f"{result['leads']} ta lid haqida {result['sent']} ta operatorga eslatildi"})

    # ------------------------------------------------------------------ qayta qo'ng'iroq navbati
    async def callbacks(self, request: web.Request) -> web.Response:
        service = self.service
        await service.ensure()
        await service.followups.sync()
        view = "stale" if request.query.get("view") == "stale" else "active"
        data = await service.followups.queue_data(service.now(), hide=self.parent._show(request), view=view)
        data.update(role=self._role(request), reach=await service.reach(self.bot))
        return _json(data)

    async def drop_callback(self, request: web.Request) -> web.Response:
        try:
            followup_id = int(request.match_info["followup_id"])
        except ValueError:
            return _error("Topilmadi", 404, "not_found")
        if not await self.service.followups.drop(followup_id):
            return _error("Bu qayta qo'ng'iroq navbatda yo'q (bajarilgan yoki olib tashlangan).", 404, "not_found")
        return _json({"ok": True})

    # ------------------------------------------------------------------ vaucherlar
    async def vouchers(self, request: web.Request) -> web.Response:
        """Davrda vaucherga yuborilgan yoki holati o'zgarganlar (kalendar kunlar) + bugun / hafta / oy xulosasi."""
        service = self.service
        await service.ensure()
        now = service.now()
        owner = self._owner(request)
        period = request.query.get("period") or "this_month"
        if period not in VOUCHER_PERIODS:
            period = "this_month"
        status = request.query.get("status") or ""
        if status not in vouchers.STATUSES:
            status = ""
        query = " ".join((request.query.get("q") or "").split())[:QUERY_LIMIT]
        args: dict[str, Any] = {"period": period, "calendar": True, "limit": VOUCHER_LIMIT}
        if status:
            args["status"] = status
        if len(query) >= SEARCH_MIN:
            args["search"] = query
        try:
            window = resolve_window(args, now, await service.schedule())
            listed = await vouchers.voucher_list(service.vouchers, window, args, now, masked=not owner)
        except (ReportToolError, vouchers.VoucherError) as exc:
            return _error(str(exc))
        return _json({
            "period": period, "label": window.label, "status": status, "query": query,
            "summary": await service.vouchers.summary(now),
            "statuses": [{"key": key, "label": vouchers.status_text(key)} for key in vouchers.STATUSES],
            "total": listed["total"], "shown": listed["shown"], "totals": listed["totals"],
            "by_sender": listed["by_sender"], "by_course": listed["by_course"], "from_leads": listed["from_leads"],
            "people": list(reversed(listed["people"])),  # yangilari tepada
            "not_counted": listed.get("not_counted"), "waiting": listed.get("waiting_analysis"),
            "weak_label": vouchers.WEAK_LABEL, "weak_why": vouchers.WEAK_WHY, "role": self._role(request),
        })

    # ------------------------------------------------------------------ reklama (faqat egasi)
    async def ads(self, request: web.Request) -> web.Response:
        if not self._owner(request):
            return _error("Reklama bo'limi faqat bot egasiga ko'rinadi.", 403, "forbidden")
        service = self.service
        await service.ensure()
        return _json(await service.ads.web_overview(service.now()))

    async def ads_segments(self, request: web.Request) -> web.Response:
        if not self._owner(request):
            return _error("Reklama bo'limi faqat bot egasiga ko'rinadi.", 403, "forbidden")
        try:
            days = int(request.query.get("days") or SEGMENT_DAYS[0])
        except ValueError:
            days = SEGMENT_DAYS[0]
        if days not in SEGMENT_DAYS:
            days = SEGMENT_DAYS[0]
        service = self.service
        await service.ensure()
        return _json(await service.ads.web_segments(days, service.now()))

    # ------------------------------------------------------------------ «Yana» ekrani
    async def more(self, request: web.Request) -> web.Response:
        service = self.service
        await service.ensure()
        now = service.now()
        owner = self._owner(request)
        store = service.store
        data: dict[str, Any] = {
            "role": self._role(request), "has_groups": bool(await store.groups_with("leads")),
            "operators": len(await store.people("operator")), "callbacks": await self._waiting(now),
            "reach": await service.reach(self.bot),
            "vouchers": {"connected": bool(await service.vouchers.groups()),
                         "total": await service.vouchers.store.voucher_total(counted=True)},
        }
        if owner:
            schedule = await service.schedule()
            data.update(
                ads={"connected": service.ads.connected},
                advice={"busy": service.advisor.busy, "model": service.advisor.model_label(),
                        "enabled": schedule.advice_enabled, "time": schedule.advice_time},
                journal={"enabled": schedule.journal_enabled, "time": schedule.journal_time},
                since=(await service.since()).astimezone(service.tz).date().isoformat(),
                today=now.date().isoformat(),
            )
        return _json(data)

    # ------------------------------------------------------------------ tezkor amallar (faqat egasi)
    async def send_journal(self, request: web.Request) -> web.Response:
        """Kundalik — hozirgi holat bo'yicha, egasining chatiga (/kundalik bilan bir xil)."""
        service = self.service
        await service.ensure()
        uid = request[self.uid_key]

        async def send() -> None:
            text, markup = await journal_now(self.bot, service)
            await service.archive.send_text(self.bot, uid, text, markup)

        failed = await self.parent._deliver(uid, send, what="Kundalik")
        return failed or _json({"ok": True, "message": "Kundalik chatga yuborildi"})

    async def request_advice(self, request: web.Request) -> web.Response:
        """AI tavsiya: {"when": "today"} — hozirgi holat bo'yicha, aks holda so'nggi tugagan hisobot kuni. Saqlangani
        bo'lsa — o'sha yuboriladi (bepul); bo'lmasa tahlil fon vazifasida boshlanadi, natija chatga keladi."""
        service = self.service
        await service.ensure()
        if not await service.store.groups_with("leads"):
            return _error("Lidlar guruhi hali ulanmagan — tavsiya uchun ma'lumot yo'q.", 409, "no_groups")
        body = await self.parent._body(request)
        uid = request[self.uid_key]
        try:
            outcome = await advice_now(self.bot, uid, service, today=body.get("when") == "today", background=True)
        except TelegramForbiddenError:
            return _error("Bot sizga yoza olmaydi: botni oching va /start bosing, keyin qayta urinib ko'ring.", 409,
                          "blocked")
        except TelegramAPIError as exc:
            log.warning("Tavsiya yuborilmadi: %s", exc)
            return _error("Tavsiya yuborilmadi: Telegram bilan aloqa yo'q. Birozdan keyin qayta urinib ko'ring.", 502,
                          "send_failed")
        if outcome == ADVICE_BUSY:
            return _error("Tahlil allaqachon ketmoqda — tayyor bo'lishi bilan chatga keladi.", 409, "busy")
        if outcome == ADVICE_SAVED:
            return _json({"ok": True, "started": False, "message": "Tayyor tavsiya chatga yuborildi"})
        return _json({"ok": True, "started": True,
                      "message": f"{service.advisor.model_label()} tahlil qilmoqda — 1–3 daqiqada chatga keladi"})

    async def send_excel(self, request: web.Request) -> web.Response:
        """Ixtiyoriy davr Excel'i egasining chatiga: {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"} (to'liq nusxa)."""
        service = self.service
        await service.ensure()
        if not await service.store.groups_with("leads"):
            return _error("Lidlar guruhi hali ulanmagan — Excel uchun ma'lumot yo'q.", 409, "no_groups")
        body = await self.parent._body(request)
        try:
            first = datetime.strptime(str(body.get("from") or ""), "%Y-%m-%d").date()
            last = datetime.strptime(str(body.get("to") or ""), "%Y-%m-%d").date()
        except ValueError:
            return _error("Boshlanish va tugash sanasini tanlang.")
        now = service.now()
        schedule = await service.schedule()
        try:
            window = resolve_window({"period": "range", "date_from": first.isoformat(), "date_to": last.isoformat()},
                                    now, schedule)
        except ReportToolError as exc:
            return _error(str(exc))
        since = (await service.since()).astimezone(service.tz).date()
        if window.last is not None and window.last < since:
            return _error(f"Bu davrda ma'lumot yo'q — bot lidlarni {since:%d.%m.%Y} dan kuzatadi.")
        uid = request[self.uid_key]
        sent: dict = {}

        async def send() -> None:
            sent.update(await insights.send_excel(service, self.bot, uid, window, schedule, now, masked=False))

        try:
            failed = await self.parent._deliver(uid, send, cooldown=True, passthrough=(InsightError,))
        except InsightError as exc:
            return _error(str(exc))
        return failed or _json({"ok": True, "period": sent.get("period", ""),
                                "message": "Excel chatga yuborildi" + (f": {sent['period']}" if sent.get("period") else "")})
