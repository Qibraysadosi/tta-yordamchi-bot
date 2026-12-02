"""Instagram (v1.21, faqat egasiga) — TTA Instagram boti ma'lumoti: DM suhbatlar, lidlar, bot bilmagan savollar (❓).

Ma'lumot Instagram botining veb API'sidan (bot/instabot.py). Ko'rinadi: /instagram (/ig), kundalik (20:00), kunlik
tavsiya («instagram» bo'limi), AI suhbati (instagram_info), Mini App «Instagram» bo'limi (bot/reports/igapi.py) —
savollarga javob, mijozga yozish, lid holati, avto-javobni to'xtatish / yoqish. Rahbarlar guruhidagi hisobotga chiqmaydi.
Instagram lidlari alohida Telegram guruhiga tushadi va Instagram boti tugmalari bilan belgilanadi — call center
sonlariga (lidlar guruhi) qo'shilmaydi, alohida blok bo'lib turadi."""
from __future__ import annotations

import html
import logging
from datetime import date, datetime, timedelta
from time import monotonic
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from ..instabot import LEAD_STATUSES, HttpInstabot, InstabotClient, InstabotError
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
            lines.append(f"⚠️ {esc(str(alert)[:200])}")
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
            "alerts": [str(a)[:300] for a in (ov.get("alerts") or [])][:5],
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
                "alerts": ov.get("alerts") or [], "version": ov.get("version"), "note": NOTE,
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
        return {
            "account": ov.get("account"), "paused": bool(ov.get("paused")), "waiting": _int(ov.get("paused_waiting")),
            "budget_exceeded": bool(ov.get("budget_exceeded")),
            "today": {key: _int(today.get(key)) for key, _ in TODAY_LABELS},
            "questions": _int(stats.get("pending_open")), "unanswered": len(waiting),
            "conversations_total": _int(stats.get("conversations")), "leads_total": _int(stats.get("leads_total")),
            "statuses": [{"code": c, "label": label, "count": n} for c, label, n in self.status_counts(ov)],
            "days": [{"date": r["date"], "label": r["date"][8:10] + "." + r["date"][5:7],
                      "conversations": r["conversations"], "leads": r["leads"]} for r in rows],
            "alerts": [str(a) for a in (ov.get("alerts") or [])][:5], "version": ov.get("version"),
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

    async def act(self, action: Callable[[InstabotClient], Awaitable[Any]]) -> Any:
        """Instagram botidagi amal (javob, yozish, holat, pauza) — keyin kesh tozalanadi."""
        try:
            return await action(self.client())
        finally:
            self.forget()
