"""Instagram (v1.21, faqat egasiga) — TTA Instagram boti ma'lumoti: DM suhbatlar, lidlar, bot bilmagan savollar (❓).

Ma'lumot Instagram botining veb API'sidan (bot/instabot.py). Ko'rinadi: /instagram (/ig), kundalik (20:00), kunlik
tavsiya («instagram» bo'limi), AI suhbati (instagram_info), Mini App «Instagram» bo'limi (bot/reports/igapi.py) —
savollarga javob, mijozga yozish, lid holati, avto-javobni to'xtatish / yoqish; v1.25: javob navbati, bloklash, botni
o'qitish (suhbat, sinov suhbati, takliflar, bilimlar bazasi), hisobot, tahlil, maslahatchi, Instagram botining sozlamalari,
loglari, zaxira nusxasi, lidlar Excel fayli. Rahbarlar guruhidagi hisobotga chiqmaydi.
Instagram lidlari alohida Telegram guruhiga tushadi va Instagram boti tugmalari bilan belgilanadi — call center
sonlariga (lidlar guruhi) qo'shilmaydi, alohida blok bo'lib turadi."""
from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import re
from datetime import date, datetime, timedelta
from time import monotonic
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from aiogram.exceptions import AiogramError

from ..instabot import LEAD_STATUSES, HttpInstabot, InstabotClient, InstabotError
from ..logbuf import Masker
from ..tgformat import split_plain
from .excel import hide_numbers

if TYPE_CHECKING:
    from .service import ReportService

log = logging.getLogger(__name__)

CACHE_TTL = 60.0  # soniya: o'qish so'rovlari shu vaqt qayta yuborilmaydi (Mini App, kundalik, AI)
CACHE_SIZE = 50
DAYS_MAX = 92  # Instagram boti kunlik qatorni shuncha kungacha beradi
TREND_DAYS = 14
SHOWN = 5  # /instagram dagi ro'yxatlar
LIST_LIMIT, LIST_MAX = 20, 100  # AI vositasi
TEXT_LIMIT = 400  # bitta xabar / savol matni (AI va tavsiya)
MESSAGES_MAX = 80
SECTIONS = ("overview", "daily", "leads", "conversations", "unanswered", "conversation", "questions")
NOTE = ("Instagram boti ma'lumoti (alohida xizmat). Kunlar — Instagram boti vaqti bilan kalendar kunlar. leads — "
        "telefon qoldirgan arizalar (call center lidlar guruhiga emas, alohida Instagram guruhiga tushadi, holati "
        "Instagram boti tugmalari bilan belgilanadi). waiting — mijoz yozgan, javob kutayotgan suhbat; human — operator "
        "yozgani uchun bot shu suhbatda jim.")
TG_TAG_RE = re.compile(r"</?(?:b|strong|i|em|u|s|code|pre|a|blockquote|tg-spoiler)(?:\s[^>]*)?>")  # Telegram HTML teglari
# Instagram botining matnlari o'z Telegram chatiga mo'ljallangan: undagi buyruqlar (/toldir, /takliflar…) TTA Yordamchi
# chatida ishlamaydi. Ilovada o'rniga ekran yoki tugma bor — matnda uning nomi turadi; ilovada yo'g'i «Instagram botida /x».
HINTS = (  # butun gap almashadigan joylar
    (" Qaytarish: /bekor", ""),
    ("shu ma'lumotlarni yozib bering yoki /toldir", "shu ma'lumotlarni «O'qitish suhbati»ga yozing yoki "
                                                    "«Bo'sh joylarni to'ldirish»ni bosing"),
    ("to'g'risini shu yerga yozing, bazaga kiritaman", "to'g'risini «O'qitish suhbati»ga yozing — bazaga kiritiladi"),
)
COMMANDS = {  # Instagram boti buyrug'i → ilovadagi (Instagram bo'limi) nomi
    "toldir": "«Bo'sh joylarni to'ldirish»", "takliflar": "«Takliflar»", "bekor": "«Oxirgi o'zgarishni qaytarish»",
    "baza": "«Bilimlar bazasi»", "sinov": "«Sinov suhbati»", "test": "«Sinov suhbati»", "sinovlar": "«Sinov savollari»",
    "tahlil": "«AI tahlil»", "maslahat": "«Maslahatchi»", "hisobot": "«Hisobot»", "excel": "«Lidlar → Excel»",
    "sozlama": "«Sozlamalar»", "tekshir": "«Tekshiruv»", "loglar": "«Loglar»", "zaxira": "«Zaxira nusxa»",
    "savollar": "«Savollar»", "lidlar": "«Lidlar»", "javobsiz": "«Suhbatlar»", "navbat": "«Bot holati»",
    "pauza": "«Avto-javob»", "davom": "«Avto-javob»",
}
FOREIGN = ("ai_kalit", "aikalit", "ig_token", "eski", "organ", "yangi", "test_tugat", "javobber", "backlog", "tozala",
           "takrorlar", "shablonlar", "shablon", "reklama", "kreativlar", "lid")  # faqat Instagram botining o'zida
CMD_RE = re.compile(r"(?<![\w/@.:])/(%s)(?!\w)" % "|".join(sorted((*COMMANDS, *FOREIGN), key=len, reverse=True)))
LEAD_CMD_RE = re.compile(r"\s*·?\s*/lid_\d+")  # hisobotdagi «· /lid_12» — ilovada lid «Lidlar»da ochiladi
KNOWLEDGE_SHOWN = 60000  # bilimlar bazasi matni (ilovada ko'rish uchun)
COACH_SHOWN = 6000  # bitta maslahat matni
LOG_LINE = 600  # bitta log yozuvi matni
LOG_RE = re.compile(r"(\d{2}\.\d{2}) (\d{2}:\d{2}:\d{2}) ([A-Z]{1,8}) (\S+?): (.*)", re.S)  # «21.10 10:15:40 WARN instagram: …»
LOG_LEVELS = {"WARN": "warning", "ERRO": "error", "CRIT": "error"}
FILL_MARK = "[To'ldirish rejimi]"  # o'qitish suhbatidagi xizmat xabari: «bo'sh joylarni to'ldiramiz»
TEST_FIX_RE = re.compile(r"\[Sinov chati\].*?Egasining tuzatishi:\s*(.*)", re.S)  # sinov suhbatidagi tuzatish
SETTING_OK = ("✅", "↩️")  # Instagram boti sozlamani qabul qilganda javob shu belgilardan boshlanadi
TODAY_LABELS = (  # overview.today (oxirgi 24 soat) → o'zbekcha nom
    ("active_conversations", "faol suhbat"), ("new_conversations", "yangi suhbat"), ("user_messages", "mijoz xabari"),
    ("bot_messages", "bot javobi"), ("operator_messages", "operator xabari"), ("leads", "lid"),
    ("comments", "komment"), ("interested_comments", "qiziqqan komment"), ("pending_answered", "javob berilgan savol"),
    ("handoffs", "operatorga uzatildi"),
)


def esc(text: Any) -> str:
    return html.escape(str(text), quote=False)


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def plain(text: Any) -> str:
    """Instagram boti matnlari Telegram HTML'ida keladi (<b>, &amp;) — ilovada va chatda oddiy matn."""
    return html.unescape(TG_TAG_RE.sub("", str(text or ""))).strip()


def localize(text: str) -> str:
    """Instagram botining chat buyruqlariga ishoralar → ilovadagi nomi (yuqoridagi izoh)."""
    for old, new in HINTS:
        text = text.replace(old, new)
    text = LEAD_CMD_RE.sub("", text)
    return CMD_RE.sub(lambda m: COMMANDS.get(m.group(1)) or f"Instagram botida /{m.group(1)}", text)


def tidy(message: Any) -> str:
    """Instagram botining matni ilova va shu bot chati uchun: teglarsiz, o'z chat buyruqlariga ishoralarsiz."""
    return localize(plain(message))


def teach_text(content: Any) -> str:
    """O'qitish suhbatidagi xabar: Instagram botining xizmat belgilari o'rniga tushunarli matn."""
    text = plain(content)
    if text == FILL_MARK:
        return "🧩 Bo'sh joylarni to'ldiramiz"
    found = TEST_FIX_RE.fullmatch(text)
    return f"✏️ Sinov suhbatidagi tuzatish: {found.group(1).strip()}" if found else localize(text)


def who(item: dict) -> str:
    """Mijoz nomi: @username, ismi yoki ID."""
    username = str(item.get("username") or "").lstrip("@")
    if username:
        return "@" + username
    return str(item.get("name") or item.get("ig_user_id") or "?")


def ago(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return f"{minutes} daq"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} soat"
    return f"{hours // 24} kun"


class InstagramService:
    def __init__(self, reports: "ReportService", client: InstabotClient | None = None) -> None:
        self.reports = reports
        self.ctx = reports.ctx
        self.provider = client  # testda — soxta provayder (InstabotClient)
        self._http: InstabotClient | None = None
        self._cache: dict[tuple, tuple[float, Any]] = {}
        self.busy: set[str] = set()  # v1.25: fon vazifasida ketayotgan uzoq amallar («analyze», «coach», «tests»)
        self._jobs: set[asyncio.Task] = set()
        self._mask: Masker | None = None

    # ------------------------------------------------------------------ ulanish
    @property
    def connected(self) -> bool:
        s = self.ctx.settings
        return self.provider is not None or bool(s.instabot_url and s.instabot_key)

    def not_connected(self) -> str:
        problem = self.ctx.settings.instabot_problem
        text = ("📷 Instagram boti ulanmagan. Ulash: .env ga INSTABOT_URL (masalan https://bepulkurs.uz/instabot) va "
                "INSTABOT_KEY (Instagram botining TRAINER_WEB_KEY qiymati) yozing va botni qayta ishga tushiring. "
                "README → «Instagram».")
        return f"{text}\n⚠️ {problem}" if problem else text

    def client(self) -> InstabotClient:
        if self.provider is not None:
            return self.provider
        if not self.connected:
            raise InstabotError(self.not_connected())
        if self._http is None:
            s = self.ctx.settings
            assert s.instabot_url and s.instabot_key
            self._http = HttpInstabot(s.instabot_url, s.instabot_key)
        return self._http

    def tz(self):
        return self.reports.tz

    def safe(self, text: Any) -> str:
        """Instagram botining xizmat matni (log, tekshiruv): teglarsiz; token va kalitga o'xshagan qiymatlar yopiladi
        (Instagram boti o'zi ham yashiradi — bu ikkinchi to'siq)."""
        if self._mask is None:
            self._mask = Masker([self.ctx.settings.instabot_key or ""])
        return self._mask(tidy(text))

    def when(self, ts: Any, fmt: str = "%d.%m %H:%M") -> str:
        try:
            return datetime.fromtimestamp(float(ts), self.tz()).strftime(fmt)
        except (TypeError, ValueError, OverflowError, OSError):
            return ""

    async def _cached(self, key: tuple, build: Callable[[], Awaitable[Any]], *, fresh: bool = False) -> Any:
        now = monotonic()
        hit = self._cache.get(key)
        if hit and not fresh and now - hit[0] < CACHE_TTL:
            return hit[1]
        value = await build()
        if len(self._cache) >= CACHE_SIZE:
            self._cache.clear()
        self._cache[key] = (now, value)
        return value

    def forget(self) -> None:
        """Amaldan keyin (javob, holat, pauza) — keyingi o'qish yangi ma'lumot olsin."""
        self._cache.clear()

    # ------------------------------------------------------------------ o'qish
    async def overview(self, *, fresh: bool = False) -> dict:
        return await self._cached(("overview",), self.client().overview, fresh=fresh)

    async def daily(self, days: int) -> list[dict]:
        days = max(1, min(DAYS_MAX, days))
        return await self._cached(("daily", days), lambda: self.client().daily(days))

    async def leads(self) -> dict:
        return await self._cached(("leads",), self.client().leads)

    async def pending(self) -> list[dict]:
        return await self._cached(("pending",), self.client().pending)

    async def unanswered(self) -> list[dict]:
        return await self._cached(("unanswered",), self.client().unanswered)

    async def conversations(self) -> list[dict]:
        return await self._cached(("conversations",), self.client().conversations)

    @staticmethod
    def labels(data: dict) -> dict[str, str]:
        raw = data.get("status_labels") or data.get("statuses")
        return {**LEAD_STATUSES, **(raw if isinstance(raw, dict) else {})}

    def status_counts(self, ov: dict) -> list[tuple[str, str, int]]:
        """30 kunlik lid holatlari: (kod, yozuv, soni) — Instagram botidagi tartibda."""
        labels = self.labels(ov)
        counts = {str(k): _int(v) for k, v in (ov.get("statuses") or {}).items() if _int(v)}
        order = list(labels) + [k for k in counts if k not in labels]
        return [(code, labels.get(code, code), counts[code]) for code in order if code in counts]

    async def day_rows(self, first: date, last: date, now: datetime) -> list[dict]:
        """Kunlik qatorlar (Instagram botida «dd.mm» yorlig'i bilan) — [first, last] oralig'i, yo'q kun — nol."""
        span = (now.date() - first).days + 1
        if span < 1 or last < first:
            return []
        rows = {str(r.get("day")): r for r in await self.daily(span)}
        out = []
        day = first
        while day <= last:
            r = rows.get(day.strftime("%d.%m"), {})
            out.append({"date": day.isoformat(), "conversations": _int(r.get("conversations")),
                        "leads": _int(r.get("leads")), "comments": _int(r.get("comments")),
                        "bot_messages": _int(r.get("bot_messages")),
                        "operator_messages": _int(r.get("operator_messages"))})
            day += timedelta(days=1)
        return out

    @staticmethod
    def total(rows: list[dict], key: str) -> int:
        return sum(_int(r.get(key)) for r in rows)

    # ------------------------------------------------------------------ /instagram
    def _status_line(self, ov: dict) -> str | None:
        parts = [f"{label} {count}" for _, label, count in self.status_counts(ov)]
        return "Lidlar holati (30 kun): " + " · ".join(parts) if parts else None

    def _state_line(self, ov: dict) -> str:
        if ov.get("paused"):
            waiting = _int(ov.get("paused_waiting"))
            return "⏸ <b>Avto-javob to'xtatilgan</b>" + (f" — {waiting} ta mijoz javob kutyapti" if waiting else "")
        if ov.get("budget_exceeded"):
            return "⚠️ Kunlik Claude limiti tugagan — bot javob bermayapti"
        return "▶️ Avto-javob yoqiq"

    async def overview_text(self, now: datetime) -> str:
        if not self.connected:
            return self.not_connected()
        try:
            ov = await self.overview(fresh=True)
            waiting = await self.unanswered()
            questions = await self.pending()
        except InstabotError as exc:
            return f"📷 <b>Instagram</b>\n⚠️ {esc(exc)}"
        account = str(ov.get("account") or "").lstrip("@")
        today = ov.get("today") or {}
        lines = ["📷 <b>Instagram</b>" + (f" · @{esc(account)}" if account else ""), self._state_line(ov), "",
                 "<b>So'nggi 24 soat</b>",
                 f"💬 Suhbatlar: {_int(today.get('active_conversations'))} (yangi {_int(today.get('new_conversations'))})"
                 f" · mijoz xabarlari: {_int(today.get('user_messages'))}",
                 f"🤖 Bot javoblari: {_int(today.get('bot_messages'))} · 👤 operator: {_int(today.get('operator_messages'))}",
                 f"📋 Lidlar: {_int(today.get('leads'))} · 💭 kommentlar: {_int(today.get('comments'))}"]
        if questions:
            lines += ["", f"❓ <b>Bot bilmagan savollar: {len(questions)}</b>"]
            for q in questions[:SHOWN]:
                lines.append(f"• {esc(who(q))}: «{esc(str(q.get('question') or '')[:120])}» — {_int(q.get('minutes'))} daq")
        if waiting:
            lines += ["", f"⏳ <b>Javob kutayotgan suhbatlar: {len(waiting)}</b>"]
            now_ts = now.timestamp()
            for c in waiting[:SHOWN]:
                since = ago(now_ts - float(c.get("last_at") or now_ts))
                lines.append(f"• {esc(who(c))} — {since}: «{esc(str(c.get('last_message') or '')[:80])}»")
        status = self._status_line(ov)
        if status:
            lines += ["", status]
        for alert in (ov.get("alerts") or [])[:3]:
            lines.append(f"⚠️ {esc(tidy(alert)[:200])}")
        return "\n".join(lines)

    async def list_text(self, kind: str, now: datetime) -> str:
        """/instagram tugmalari: q — savollar, u — javobsizlar, l — so'nggi lidlar."""
        try:
            if kind == "q":
                items = await self.pending()
                if not items:
                    return "❓ Ochiq savol yo'q — bot hammasiga javob bergan."
                lines = [f"❓ <b>Bot bilmagan savollar: {len(items)}</b>"]
                for q in items[:15]:
                    lines.append(f"• {esc(who(q))} ({_int(q.get('minutes'))} daq): {esc(str(q.get('question') or '')[:200])}")
                lines.append("\nJavob — Mini App → Instagram → Savollar (yoki Instagram botida savolga reply).")
                return "\n".join(lines)
            if kind == "u":
                items = await self.unanswered()
                if not items:
                    return "⏳ Javob kutayotgan suhbat yo'q."
                lines = [f"⏳ <b>Javob kutayotgan suhbatlar: {len(items)}</b>"]
                now_ts = now.timestamp()
                for c in items[:15]:
                    since = ago(now_ts - float(c.get("last_at") or now_ts))
                    lines.append(f"• {esc(who(c))} — {since}: {esc(str(c.get('last_message') or '')[:150])}")
                return "\n".join(lines)
            data = await self.leads()
            items = [lead for lead in data["items"] if not lead.get("is_update")][:15]
            if not items:
                return "📋 Instagram'dan hali lid yo'q."
            labels = self.labels(data)
            lines = ["📋 <b>So'nggi Instagram lidlari</b>"]
            for lead in items:
                status = labels.get(str(lead.get("status") or "new"), str(lead.get("status") or ""))
                bits = [b for b in (lead.get("course"), lead.get("district")) if b]
                lines.append(f"• {self.when(lead.get('created_at'))} — <b>{esc(lead.get('name') or '—')}</b> "
                             f"{esc(lead.get('phone') or '')}" + (f" · {esc(', '.join(map(str, bits)))}" if bits else "")
                             + f" · {esc(status)}")
            return "\n".join(lines)
        except InstabotError as exc:
            return f"⚠️ {esc(exc)}"

    # ------------------------------------------------------------------ kundalik
    async def journal_lines(self, day: date, now: datetime) -> list[str]:
        """Kundalik uchun qisqa blok (ulanmagan bo'lsa — bo'sh)."""
        if not self.connected:
            return []
        head = "📷 <b>Instagram</b>"
        try:
            ov = await self.overview()
            rows = await self.day_rows(day - timedelta(days=6), day, now)
            questions = _int((ov.get("stats") or {}).get("pending_open"))
            waiting = len(await self.unanswered())
        except InstabotError as exc:
            return [head, f"⚠️ {esc(exc)}"]
        if ov.get("paused"):
            head += " · ⏸ avto-javob to'xtatilgan"
        that = rows[-1] if rows else {}
        lines = [head,
                 f"Bugun: 💬 {_int(that.get('conversations'))} suhbat · 📋 {_int(that.get('leads'))} lid · "
                 f"🤖 {_int(that.get('bot_messages'))} bot javobi · 👤 {_int(that.get('operator_messages'))} operator · "
                 f"💭 {_int(that.get('comments'))} komment",
                 f"7 kun: 💬 {self.total(rows, 'conversations')} suhbat · 📋 {self.total(rows, 'leads')} lid"]
        if questions or waiting:
            lines.append(f"❓ Ochiq savollar: {questions} · ⏳ javob kutayotgan suhbatlar: {waiting}")
        status = self._status_line(ov)
        if status:
            lines.append(status)
        return lines

    # ------------------------------------------------------------------ kunlik tavsiya
    async def digest(self, day: date, now: datetime) -> dict | None:
        """Tavsiya uchun (ulanmagan bo'lsa — None). Mijozlar ismi va telefoni yuborilmaydi."""
        if not self.connected:
            return None
        ov = await self.overview()
        rows = await self.day_rows(day - timedelta(days=TREND_DAYS - 1), day, now)
        questions = await self.pending()
        waiting = await self.unanswered()
        return {
            "auto_reply": "to'xtatilgan" if ov.get("paused") else "yoqiq",
            "last_24h": {label: _int((ov.get("today") or {}).get(key)) for key, label in TODAY_LABELS},
            "days_14": rows,
            "lead_statuses_30d": {label: count for _, label, count in self.status_counts(ov)},
            "open_questions": [{"question": hide_numbers(str(q.get("question") or ""))[:TEXT_LIMIT],
                                "minutes": _int(q.get("minutes"))} for q in questions[:10]],
            "waiting_conversations": len(waiting),
            "alerts": [tidy(a)[:300] for a in (ov.get("alerts") or [])][:5],
            "note": NOTE,
        }

    # ------------------------------------------------------------------ AI vositasi instagram_info
    async def stats(self, args: dict, now: datetime) -> dict:
        """Faqat egasi — to'liq ma'lumot (telefonlar bilan)."""
        if not self.connected:
            raise InstabotError(self.not_connected())
        section = str(args.get("section") or "overview")
        if section not in SECTIONS:
            raise InstabotError(f"section: {', '.join(SECTIONS)}")
        limit = max(1, min(LIST_MAX, _int(args.get("limit")) or LIST_LIMIT))
        search = str(args.get("search") or "").strip().lower()
        if section == "overview":
            ov = await self.overview(fresh=True)
            return {
                "account": ov.get("account"), "auto_reply": "to'xtatilgan" if ov.get("paused") else "yoqiq",
                "waiting_while_paused": _int(ov.get("paused_waiting")),
                "last_24h": {label: _int((ov.get("today") or {}).get(key)) for key, label in TODAY_LABELS},
                "totals": {k: (ov.get("stats") or {}).get(k) for k in ("conversations", "leads_total", "comments_total",
                                                                       "pending_open", "learned_answers")},
                "lead_statuses_30d": {label: count for _, label, count in self.status_counts(ov)},
                "claude_24h": (ov.get("stats") or {}).get("usage_24h"),
                "alerts": [tidy(a) for a in ov.get("alerts") or []], "version": ov.get("version"), "note": NOTE,
            }
        if section == "daily":
            days = max(1, min(DAYS_MAX, _int(args.get("days")) or TREND_DAYS))
            rows = await self.day_rows(now.date() - timedelta(days=days - 1), now.date(), now)
            return {"days": rows, "totals": {k: self.total(rows, k) for k in
                                              ("conversations", "leads", "comments", "bot_messages", "operator_messages")},
                    "note": NOTE}
        if section == "leads":
            data = await self.leads()
            labels = self.labels(data)
            status = str(args.get("status") or "").strip().lower()
            items = []
            for lead in data["items"]:
                code = str(lead.get("status") or "new")
                label = labels.get(code, code)
                if status and status not in (code, label.lower()) and status not in label.lower():
                    continue
                text = " ".join(str(lead.get(k) or "") for k in ("name", "phone", "course", "district", "username"))
                if search and search not in text.lower():
                    continue
                items.append({"id": lead.get("id"), "time": self.when(lead.get("created_at")), "name": lead.get("name"),
                              "phone": lead.get("phone"), "course": lead.get("course"), "district": lead.get("district"),
                              "age": lead.get("age"), "instagram": who(lead), "status": label,
                              "status_by": lead.get("status_by"), "note": lead.get("note") or None,
                              "repeat": bool(lead.get("is_update")) or None, "source": lead.get("source")})
            return {"total": len(items), "shown": min(len(items), limit), "items": items[:limit],
                    "statuses": list(labels.values()), "note": "So'nggi 100 ta lid ichidan. " + NOTE}
        if section in ("conversations", "unanswered"):
            rows = await (self.unanswered() if section == "unanswered" else self.conversations())
            now_ts = now.timestamp()
            items = []
            for c in rows:
                if search and search not in f"{c.get('username') or ''} {c.get('name') or ''}".lower():
                    continue
                at = c.get("last_at") or c.get("last_seen")
                items.append({"user": who(c), "ig_user_id": c.get("ig_user_id"), "last": self.when(at),
                              "ago": ago(now_ts - float(at)) if at else None,
                              "last_message": str(c.get("last_message") or "")[:TEXT_LIMIT],
                              "waiting": bool(c.get("waiting")) or section == "unanswered",
                              "human": bool(c.get("human")), "lead": bool(c.get("lead"))})
            return {"total": len(items), "items": items[:limit], "note": NOTE}
        if section == "conversation":
            user = str(args.get("user") or "").strip().lstrip("@")
            if not user:
                raise InstabotError("user — mijozning @username'i yoki ig_user_id kerak")
            target = user if user.isdigit() else None
            if target is None:
                for c in await self.conversations():
                    if str(c.get("username") or "").lower() == user.lower() or \
                            user.lower() in str(c.get("name") or "").lower():
                        target = str(c.get("ig_user_id"))
                        break
            if target is None:
                raise InstabotError(f"«{user}» so'nggi suhbatlarda topilmadi — ig_user_id bilan so'rang")
            data = await self.client().conversation(target)
            conv = data.get("conversation") or {}
            msgs = [{"time": self.when(m.get("created_at")), "from": m.get("author") or m.get("role"),
                     "text": str(m.get("content") or "")[:TEXT_LIMIT]}
                    for m in (data.get("messages") or [])[-min(limit * 2, MESSAGES_MAX):] if m.get("role") != "system"]
            return {"user": who(conv) if conv else user, "lead": data.get("lead"), "messages": msgs,
                    "human_mode": bool(_int(conv.get("human_until")) > now.timestamp())}
        questions = await self.pending()
        return {"total": len(questions), "items": [
            {"id": q.get("id"), "user": who(q), "minutes": _int(q.get("minutes")),
             "question": str(q.get("question") or "")[:TEXT_LIMIT]} for q in questions[:limit]]}

    # ------------------------------------------------------------------ Mini App (bot/reports/igapi.py)
    async def info(self) -> dict:
        """/api/me va Mini App tanlov ekrani uchun qisqa holat."""
        data: dict[str, Any] = {"connected": self.connected, "problem": self.ctx.settings.instabot_problem}
        if not self.connected:
            return data
        try:
            ov = await self.overview()
        except InstabotError as exc:
            data["error"] = str(exc)
            return data
        stats = ov.get("stats") or {}
        data.update(account=ov.get("account"), paused=bool(ov.get("paused")),
                    questions=_int(stats.get("pending_open")), leads_24h=_int((ov.get("today") or {}).get("leads")))
        return data

    async def web_overview(self, now: datetime) -> dict:
        ov = await self.overview(fresh=True)
        rows = await self.day_rows(now.date() - timedelta(days=TREND_DAYS - 1), now.date(), now)
        waiting = await self.unanswered()
        stats = ov.get("stats") or {}
        today = ov.get("today") or {}
        queue = ov.get("queue") if isinstance(ov.get("queue"), dict) else {}
        return {
            "account": ov.get("account"), "paused": bool(ov.get("paused")), "waiting": _int(ov.get("paused_waiting")),
            "budget_exceeded": bool(ov.get("budget_exceeded")),
            # v1.25: javob navbati (pauza, kunlik limit yoki AI uzilishi sabab kutayotgan suhbatlar)
            "queue": {"ai_down": bool(queue.get("ai_down")), "deferred": _int(queue.get("deferred")),
                      "replies_today": _int(queue.get("replies_today")), "daily_limit": _int(queue.get("daily_reply_limit")),
                      "text": tidy(ov.get("queue_text"))},
            "suggestions": _int(stats.get("suggestions_new")), "placeholders": _int(ov.get("placeholders")),
            "today": {key: _int(today.get(key)) for key, _ in TODAY_LABELS},
            "questions": _int(stats.get("pending_open")), "unanswered": len(waiting),
            "conversations_total": _int(stats.get("conversations")), "leads_total": _int(stats.get("leads_total")),
            "statuses": [{"code": c, "label": label, "count": n} for c, label, n in self.status_counts(ov)],
            "days": [{"date": r["date"], "label": r["date"][8:10] + "." + r["date"][5:7],
                      "conversations": r["conversations"], "leads": r["leads"]} for r in rows],
            "alerts": [tidy(a) for a in (ov.get("alerts") or [])][:5], "version": ov.get("version"),
        }

    def chat_item(self, c: dict, now_ts: float) -> dict:
        at = c.get("last_at") or c.get("last_seen")
        return {"id": str(c.get("ig_user_id") or ""), "title": who(c), "name": c.get("name"),
                "last": str(c.get("last_message") or "")[:160],
                "last_role": c.get("last_role") or ("user" if c.get("last_at") else None),  # javobsizlarda — mijoz
                "when": self.when(at), "ago": ago(now_ts - float(at)) if at else "",
                "waiting": bool(c.get("waiting") or c.get("last_at")), "human": bool(c.get("human")),
                "lead": bool(c.get("lead")), "blocked": bool(c.get("blocked"))}

    async def web_chats(self, kind: str, now: datetime) -> dict:
        rows = await (self.unanswered() if kind == "waiting" else self.conversations())
        now_ts = now.timestamp()
        return {"kind": kind, "items": [self.chat_item(c, now_ts) for c in rows]}

    async def web_chat(self, ig_user_id: str, now: datetime) -> dict:
        data = await self.client().conversation(ig_user_id)
        conv = data.get("conversation") or {}
        human_until = float(conv.get("human_until") or 0)
        messages = []
        for m in (data.get("messages") or [])[-MESSAGES_MAX:]:
            role = str(m.get("role") or "")
            if role == "system":
                continue
            author = str(m.get("author") or ("customer" if role == "user" else "bot"))
            messages.append({"mine": role != "user", "author": author, "text": str(m.get("content") or ""),
                             "time": self.when(m.get("created_at"), "%d.%m %H:%M")})
        lead = data.get("lead") if isinstance(data.get("lead"), dict) else None
        return {"id": ig_user_id, "title": who(conv) if conv else ig_user_id, "name": conv.get("name"),
                "human": human_until > now.timestamp(),
                "human_until": self.when(human_until, "%d.%m %H:%M") if human_until > now.timestamp() else None,
                "operator": conv.get("operator_name"), "blocked": bool(conv.get("blocked")), "messages": messages,
                "lead": {k: lead.get(k) for k in ("name", "phone", "course", "district", "age") if lead.get(k)}
                if lead else None}

    async def web_questions(self) -> dict:
        items = await self._cached(("pending",), self.client().pending, fresh=True)
        return {"items": [{"id": _int(q.get("id")), "who": who(q), "ig_user_id": q.get("ig_user_id"),
                           "question": str(q.get("question") or ""), "context": str(q.get("context") or "")[:600],
                           "minutes": _int(q.get("minutes"))} for q in items]}

    async def web_leads(self) -> dict:
        data = await self._cached(("leads",), self.client().leads, fresh=True)
        labels = self.labels(data)
        items = []
        for lead in data["items"]:
            code = str(lead.get("status") or "new")
            items.append({"id": _int(lead.get("id")), "time": self.when(lead.get("created_at")),
                          "name": lead.get("name") or "", "phone": lead.get("phone") or "",
                          "course": lead.get("course") or "", "district": lead.get("district") or "",
                          "age": lead.get("age") or "", "note": lead.get("note") or "", "status": code,
                          "status_label": labels.get(code, code), "status_by": lead.get("status_by") or "",
                          "instagram": who(lead), "ig_user_id": lead.get("ig_user_id") or "",
                          "repeat": bool(lead.get("is_update"))})
        return {"items": items, "statuses": [{"code": c, "label": label} for c, label in labels.items()]}

    # ------------------------------------------------------------------ Mini App, v1.25: o'qitish va tahlil
    async def web_bot(self) -> dict:
        """«Bot» ekrani: o'qitish vositalari yonidagi sonlar va holat."""
        ov = await self.overview(fresh=True)
        stats = ov.get("stats") or {}
        queue = ov.get("queue") if isinstance(ov.get("queue"), dict) else {}
        return {"account": ov.get("account"), "version": ov.get("version"), "paused": bool(ov.get("paused")),
                "ai_down": bool(queue.get("ai_down")), "suggestions": _int(stats.get("suggestions_new")),
                "placeholders": _int(ov.get("placeholders")), "learned": _int(stats.get("learned_answers")),
                "questions": _int(stats.get("pending_open")), "busy": sorted(self.busy),
                "state": tidy(ov.get("queue_text"))}

    def suggestion_items(self, rows: list[dict]) -> list[dict]:
        return [{"id": _int(r.get("id")), "kind": str(r.get("kind") or ""), "section": str(r.get("section") or ""),
                 "text": str(r.get("text") or ""), "why": str(r.get("why") or ""), "source": str(r.get("source") or ""),
                 "time": self.when(r.get("created_at"))} for r in rows if _int(r.get("id"))]

    async def web_suggestions(self) -> dict:
        return {"items": self.suggestion_items(await self.client().suggestions())}

    async def web_teach(self) -> dict:
        """O'qitish suhbati tarixi (Instagram botidagi «veb» suhbat — brauzer sahifasi bilan umumiy)."""
        rows = await self.client().teach_history()
        ov = await self.overview()
        return {"placeholders": _int(ov.get("placeholders")),
                "items": [{"mine": m.get("role") == "user", "text": teach_text(m.get("content")),
                           "time": self.when(m.get("created_at"))} for m in rows if m.get("role") in ("user", "assistant")]}

    async def web_test(self) -> dict:
        """Sinov suhbati: egasi mijoz bo'lib yozadi (Instagram'ga hech narsa ketmaydi, lid saqlanmaydi)."""
        data = await self.client().test_state()
        return {"active": data["active"],
                "items": [{"mine": m.get("role") == "user", "text": plain(m.get("content"))}
                          for m in data["history"] if m.get("role") in ("user", "assistant")]}

    @staticmethod
    def settings_view(rows: list[dict]) -> dict:
        """Instagram botining sozlamalari guruhlab: value — ko'rsatish uchun, edit — tahrirlash maydoniga."""
        groups: dict[str, list[dict]] = {}
        for r in rows:
            key = str(r.get("key") or "")
            if not key:
                continue
            kind = str(r.get("kind") or "str")
            shown = str(r.get("value") if r.get("value") is not None else "")
            item = {"key": key, "label": str(r.get("label") or key), "kind": kind, "value": shown,
                    "edit": "" if shown == "—" else shown, "default": str(r.get("default") or ""),
                    "changed": bool(r.get("changed"))}
            if kind == "bool":
                item["on"] = bool(r.get("raw"))
            groups.setdefault(str(r.get("group") or "Boshqa"), []).append(item)
        return {"groups": [{"name": name, "items": items} for name, items in groups.items()],
                "total": sum(len(items) for items in groups.values()),
                "changed": sum(1 for items in groups.values() for item in items if item["changed"])}

    async def web_settings(self) -> dict:
        return self.settings_view(await self.client().settings())

    async def web_logs(self) -> dict:
        """Instagram botining so'nggi ogohlantirish va xatolari — yangisi tepada."""
        items = []
        for line in reversed(await self.client().logs()):
            found = LOG_RE.fullmatch(self._line(line))
            if found:
                day, clock, level, name, text = found.groups()
                items.append({"day": day, "time": clock, "level": LOG_LEVELS.get(level, "info"), "name": name,
                              "text": text[:LOG_LINE]})
            else:
                items.append({"day": "", "time": "", "level": "info", "name": "", "text": self._line(line)[:LOG_LINE]})
        return {"items": items, "errors": sum(1 for x in items if x["level"] == "error"),
                "warnings": sum(1 for x in items if x["level"] == "warning")}

    def _line(self, line: Any) -> str:
        if self._mask is None:
            self._mask = Masker([self.ctx.settings.instabot_key or ""])
        return self._mask(str(line)).strip()

    async def web_knowledge(self) -> dict:
        data = await self.client().knowledge()
        content = data["content"]
        return {"content": content[:KNOWLEDGE_SHOWN], "size": len(content), "cut": len(content) > KNOWLEDGE_SHOWN,
                "placeholders": data["placeholders"][:50]}

    async def web_coach(self) -> dict:
        rows = await self.client().coach()
        return {"busy": "coach" in self.busy, "items": [
            {"id": _int(r.get("id")), "kind": str(r.get("kind") or ""), "days": _int(r.get("days")),
             "text": tidy(r.get("text"))[:COACH_SHOWN], "time": self.when(r.get("created_at"))} for r in rows]}

    def start_job(self, name: str, bot: Any, chat_id: int, title: str,
                  work: Callable[[InstabotClient], Awaitable[str]]) -> bool:
        """Uzoq AI amali (tahlil, maslahat) fon vazifasida: natija egasining chatiga oddiy matn bo'lib keladi.
        Shu amal allaqachon ketayotgan bo'lsa — False."""
        if name in self.busy:
            return False
        client = self.client()  # ulanmagan bo'lsa — xato shu yerda (so'rov javobida)
        self.busy.add(name)
        task = asyncio.create_task(self._job(name, bot, chat_id, title, work, client))
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)
        return True

    async def _job(self, name: str, bot: Any, chat_id: int, title: str,
                   work: Callable[[InstabotClient], Awaitable[str]], client: InstabotClient) -> None:
        try:
            try:
                text = tidy(await work(client)) or "Natija bo'sh keldi."
            except InstabotError as exc:
                text = f"⚠️ {exc}"
            except Exception:  # noqa: BLE001 — kutilmagan javob: egasi sababsiz kutib qolmasin
                log.exception("Instagram: «%s» bajarilmadi", name)
                text = "⚠️ Bajarilmadi — Instagram boti kutilmagan javob qaytardi. Birozdan keyin qayta urinib ko'ring."
            self.forget()
            for part in split_plain(f"📷 {title}\n\n{text}"):  # oddiy matn (parse_mode yo'q): qator yoki so'z chegarasida
                await bot.send_message(chat_id, part)
        except AiogramError as exc:
            log.warning("Instagram: «%s» natijasi yuborilmadi: %s", name, exc)
        finally:
            self.busy.discard(name)

    async def stop(self) -> None:
        """Bot to'xtayotganda: tugallanmagan fon vazifalari bekor qilinadi (natija yuborilmaydi)."""
        jobs = list(self._jobs)
        for task in jobs:
            task.cancel()
        for task in jobs:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def act(self, action: Callable[[InstabotClient], Awaitable[Any]]) -> Any:
        """Instagram botidagi amal (javob, yozish, holat, pauza) — keyin kesh tozalanadi."""
        try:
            return await action(self.client())
        finally:
            self.forget()
