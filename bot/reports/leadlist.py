"""Lidlar ro'yxati va lid kartasi (v1.24) — AI vositasi `report_leads` (assistant.py) va Mini App «Lidlar» ekrani
(leadapi.py) uchun bitta mantiq.

- collect: davrdagi lidlar (shu davrda tushgan yoki belgilangan), har birining hozirgi natijasi, kim belgilagani,
  so'nggi izohi va vaucheri — kunlik hisobot qoidasi bilan (stats.overview_between);
- fits: kurs / ism / telefon bo'yicha saralash (rahbarga telefon bo'yicha qidiruv yopiq);
- item, card: Mini App uchun ko'rinish (rahbarga telefonlar yashirilgan), lid kartasida belgilar tarixi;
- mark: egasining belgisi (Mini App'dan) — guruhda o'zi reaksiya qo'ygandek yoziladi (hisobotda uning qo'ng'irog'i
  bo'lib sanaladi), bot belgini guruhdagi postga ham qo'yadi (operatorlar ko'rsin; qo'yib bo'lmasa — jim)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Callable

from aiogram.exceptions import AiogramError
from aiogram.types import ReactionTypeEmoji

from . import vouchers
from .excel import format_phone, hide_numbers, mask_phone
from .leads import message_link
from .stats import OTHER, Overview, Schedule, overview_between
from .store import Lead, iso
from .tasks import from_iso

if TYPE_CHECKING:
    from .service import ReportService

log = logging.getLogger(__name__)

COMMENT_LIMIT = 200
TEXT_SHOWN = 1200  # lid kartasidagi post matni
CARD_SLACK = timedelta(hours=1)  # karta: lid tushgan paytdan biroz oldinroqdan hisoblanadi
SAME_SECOND = timedelta(seconds=1)  # belgilar vaqti soniyagacha: shu soniyadagi belgi ham hisobga kirishi uchun
UNMARKED = "unmarked"  # Mini App filtri: hech kim belgilamagan
OTHER_LABEL = "aniqlanmagan"
_APOS = str.maketrans({c: "'" for c in "ʻʼ‘’`´"})


class LeadError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato (masalan, bunday status yo'q)."""


def norm(text: Any) -> str:
    """Solishtirish uchun: kichik harf, bir xil apostrof, ortiqcha bo'shliqsiz, boshidagi «@» siz."""
    return " ".join(str(text or "").translate(_APOS).lower().lstrip("@").split())


def voucher_text(row: dict | None, tz: Any) -> str | None:
    """v1.17: lid vaucherga yetgan bo'lsa — «📤 yuborildi (vaucher guruhida 23.10)» (holati va yozilgan sana)."""
    if not row:
        return None
    sent = from_iso(row["created_at"], tz)
    text = vouchers.status_text(row["status"])
    return f"{text} (vaucher guruhida {sent:%d.%m})" if sent else text


@dataclass
class Entry:
    lead: Lead
    status: str | None  # hozirgi (so'nggi) natija: status emoji, OTHER — aniqlanmagan, None — belgilanmagan
    marked_by: list[int]  # hozirgi holat bo'yicha belgilaganlar (Telegram ID)
    touched_by: list[int]  # shu davrda belgilaganlar
    note: dict  # so'nggi qo'ng'iroq izohi: text, reason, callback
    voucher: dict | None  # bog'langan vaucher odami (rp_vouchers qatori)


@dataclass
class Found:
    ov: Overview  # davr natijalari (kim shu davrda belgilagan)
    outcome: Overview  # davr boshidan hozirgacha — natijaning hozirgi holati
    entries: list[Entry]  # tushgan vaqti tartibida
    name_of: Callable[[int], str]

    @property
    def labels(self) -> dict[str, str]:
        labels = {st.emoji: st.label for st in self.ov.statuses}
        labels[OTHER] = OTHER_LABEL
        return labels


async def collect(reports: "ReportService", start: datetime, end: datetime, s: Schedule, now: datetime, *,
                  day: date | None = None, keep: Callable[[Lead], bool] | None = None) -> Found:
    """Davrdagi lidlar: shu davrda guruhga tushganlar va shu davrda belgilanganlar (oldin tushgan bo'lsa ham).
    keep — izoh va vaucherlar faqat kerakli lidlar uchun o'qilsin (qidiruvda davr uzun)."""
    store = reports.store
    ov = await overview_between(store, s, start, end, now, day)
    outcome = ov if ov.live else await overview_between(store, s, start, now, now)  # natija — hozirgi holat
    new = await store.leads_between(iso(start), iso(min(end, now)))
    ids = set(ov.lead_status) | {lead.id for lead in new}
    leads = await store.leads_by_ids(ids)
    chosen = [lead for lead in sorted(leads.values(), key=lambda item: (item.created_at or "", item.id))
              if keep is None or keep(lead)]
    notes = await reports.archive.store.lead_notes(lead.id for lead in chosen)
    name_of = await reports.archive._names()
    from .funnel import people_for_leads  # noqa: PLC0415 — funnel → vouchers (aylanma import bo'lmasin)

    vouchers_of = await people_for_leads(reports, chosen)  # v1.17: lid vaucherga yetganmi
    entries = [Entry(lead=lead, status=outcome.lead_status.get(lead.id),
                     marked_by=list(outcome.lead_people.get(lead.id, [])),
                     touched_by=list(ov.lead_people.get(lead.id, [])),
                     note=notes.get(lead.id) or {}, voucher=vouchers_of.get(lead.id)) for lead in chosen]
    return Found(ov=ov, outcome=outcome, entries=entries, name_of=name_of)


def fits(lead: Lead, *, course: str = "", search: str = "", masked: bool) -> bool:
    """Kurs va qidiruv (ikkalasi norm() dan o'tgan). Raqam bo'yicha qidiruv — faqat egasiga: rahbar raqam bo'laklarini
    so'rab, yashirilgan raqamni tiklay olmasin; ism ham unga raqamsiz ko'rinishda solishtiriladi."""
    if course and course not in norm(lead.course):
        return False
    if not search:
        return True
    name = hide_numbers(lead.name) if masked else lead.name
    if search in norm(name):
        return True
    digits = "" if masked else re.sub(r"\D", "", search)
    return len(digits) >= 3 and digits in re.sub(r"\D", "", lead.phones)


def phones_of(lead: Lead, *, masked: bool) -> list[str]:
    return [(mask_phone if masked else format_phone)(p) for p in lead.phones.split(",") if p]


def dial_numbers(lead: Lead) -> list[str]:
    """`tel:` havolasi uchun raqamlar (faqat egasiga beriladi)."""
    result = []
    for phone in lead.phones.split(","):
        digits = re.sub(r"\D", "", phone)
        if len(digits) >= 9:
            result.append("+" + digits if len(digits) >= 11 else digits)
    return result


def lead_name(lead: Lead, hide: Callable[[str], str]) -> str:
    return hide(lead.name) or ("(post mazmuni noma'lum)" if lead.source == "stub" else "(ism yo'q)")


def counts(entries: list[Entry]) -> dict[str, int]:
    """Filtr tugmalari uchun: jami, belgilanmagan va har natija bo'yicha."""
    result: dict[str, int] = {"all": len(entries), UNMARKED: 0}
    for entry in entries:
        key = entry.status or UNMARKED
        result[key] = result.get(key, 0) + 1
    return result


def item(entry: Entry, found: Found, tz: Any, *, masked: bool, day: date | None = None) -> dict:
    """Mini App ro'yxatidagi bitta lid. day — tanlangan hisobot kuni (shu kungi lidda faqat soat ko'rinadi)."""
    hide: Callable[[str], str] = hide_numbers if masked else str
    lead, note = entry.lead, entry.note
    created = from_iso(lead.created_at, tz)
    when = ""
    if created is not None:
        when = f"{created:%H:%M}" if day is not None and created.date() == day else f"{created:%d.%m %H:%M}"
    data: dict[str, Any] = {
        "id": lead.id, "when": when, "name": lead_name(lead, hide), "phones": phones_of(lead, masked=masked),
        "course": hide(lead.course), "district": hide(lead.district), "age": hide(lead.age),
        "status": entry.status, "label": found.labels.get(entry.status, "") if entry.status else "",
        "by": [hide(found.name_of(uid)) for uid in entry.marked_by],
        "comment": hide(" ".join(str(note.get("text") or "").split()))[:COMMENT_LIMIT],
        "callback": hide(note.get("callback") or ""), "reason": hide(note.get("reason") or ""),
        "voucher": voucher_text(entry.voucher, tz) or "", "stub": lead.source == "stub",
    }
    return data


async def card(reports: "ReportService", lead: Lead, now: datetime, *, masked: bool, viewer: int | None = None) -> dict:
    """Lid kartasi: ma'lumoti, hozirgi natijasi, belgilar tarixi (kim, qachon, nima), qayta qo'ng'iroqlar, vaucher."""
    store = reports.store
    tz = reports.tz
    hide: Callable[[str], str] = hide_numbers if masked else str
    events = await store.lead_events(lead.id)
    moments = [from_iso(value, tz) for value in [lead.created_at] + [e.created_at for e in events[:1]]]
    start = min([m for m in moments if m is not None] + [now]) - CARD_SLACK
    upto = now + SAME_SECOND  # hozirgina qo'yilgan belgi ham kirsin (vaqt soniyagacha yoziladi)
    found = await collect(reports, start, upto + SAME_SECOND, await reports.schedule(), upto,
                          keep=lambda candidate: candidate.id == lead.id)
    entry = found.entries[0] if found.entries else Entry(lead, None, [], [], {}, None)
    data = item(entry, found, tz, masked=masked)
    labels = found.labels
    excluded = await store.excluded_ids()
    history: list[dict] = []
    for event in events:
        at = from_iso(event.created_at, tz)
        row: dict[str, Any] = {"at": f"{at:%d.%m %H:%M}" if at else "", "who": hide(found.name_of(event.user_id)),
                               "kind": event.kind}
        if event.user_id in excluded:
            row["ignored"] = True  # istisnolar ro'yxatida — hech qayerda sanalmaydi
        if event.kind == "reaction":
            if event.status:
                row.update(status=event.status, label=labels.get(event.status, ""))
            elif event.emoji:
                row["emoji"] = event.emoji  # status bo'lmagan reaksiya
            else:
                row["removed"] = True
        else:
            row["text"] = hide(" ".join((event.text or "").split()))
            if event.analyzed == 0:
                row["pending"] = True  # AI tahlilini kutmoqda
            elif not event.is_call:
                row["aside"] = True  # qo'ng'iroq natijasi emas (ko'rsatma yoki savol)
            if event.status:
                row.update(status=event.status, label=labels.get(event.status, ""))
            if event.reason:
                row["reason"] = hide(event.reason)
            if event.callback:
                row["callback"] = hide(event.callback)
        history.append(row)
    waiting = []
    for followup in await reports.followups.store.open_for_lead(lead.id):
        due = from_iso(followup.due_at, tz)
        waiting.append({"id": followup.id, "who": hide(found.name_of(followup.user_id)),
                        "due": f"{due:%d.%m %H:%M}" if due else "", "overdue": bool(due and due <= now),
                        "note": hide(followup.note)})
    text = " ".join((await store.lead_text(lead.id)).split())[:TEXT_SHOWN]
    data.update(history=history, followups=waiting, text=hide(text), link=message_link(lead.chat_id, lead.message_id))
    if not masked:
        data["tel"] = dial_numbers(lead)
        data["mine"] = await store.current_reaction(lead.id, viewer) if viewer is not None else None
    return data


async def mark(reports: "ReportService", bot: Any, lead: Lead, user_id: int, emoji: str | None, now: datetime, *,
               username: str | None = None, name: str = "") -> dict:
    """Egasining belgisi: emoji — statuslardan biri; None — o'z belgisini olib tashlash. Guruhda reaksiya
    qo'yilgandek yoziladi. Natija: {"status", "posted"} — posted: bot belgini guruhdagi postga ham qo'ya oldi."""
    await reports.ensure()
    status: str | None = None
    if emoji is not None:
        status = (await reports.known_statuses()).get(str(emoji).replace("️", ""))
        if status is None:
            raise LeadError("Bunday status yo'q — ro'yxatdagi natijalardan birini tanlang")
    await reports.store.remember_user(user_id, username, name or "")
    await reports.store.add_reaction(lead, user_id, status, status, iso(now))
    posted = False
    if lead.message_id:
        try:
            await bot.set_message_reaction(lead.chat_id, lead.message_id,
                                           [ReactionTypeEmoji(emoji=status)] if status else [])
            posted = True
        except AiogramError as exc:  # guruh bu reaksiyani cheklagan, bot guruhda emas… — belgi hisobotda baribir bor
            log.info("Lid postiga belgi qo'yilmadi (lid %s): %s", lead.id, exc)
    log.info("Lid %s ilovadan belgilandi: %s (%s)", lead.id, status or "olib tashlandi", user_id)
    return {"status": status, "posted": posted}
