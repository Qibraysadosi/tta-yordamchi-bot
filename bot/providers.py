"""AI kalitlari navbati (v1.22): asosiy Claude kaliti ishlamasa — bot zaxira kalitlar bilan ishlab ketadi.

Tartib: asosiy Claude → zaxira Claude kalitlari (boshqa akkaunt, o'sha modellar) → OpenAI → Gemini; egasi boshqa kalitni
birinchi qilib qo'yishi mumkin (/ai_kalit asosiy N). Kalit xato bersa (pul tugadi, bekor qilindi, limit, server band,
aloqa yo'q) shu so'rov keyingi kalitga o'tadi, kalitning o'zi esa sababiga qarab bir muddat «dam oladi»:
egasi aralashmaguncha tuzalmaydigan sabablar (kredit, kalit, xarajat limiti) — AI_FAILOVER_RETRY_MIN daqiqa,
vaqtinchaliklari — bir-ikki daqiqa. Muddat o'tgach kalit yana birinchi bo'lib sinaladi: tuzalgan bo'lsa bot o'zi qaytadi.

So'rovning o'zi yaroqsiz bo'lsa (juda uzun suhbat, noto'g'ri fayl) boshqa kalitga o'tilmaydi — xato darhol ko'rsatiladi.
Bu yerda faqat navbat va holat; API chaqiruvlari — bot/claude.py (Claude) va bot/llm.py (OpenAI, Gemini)."""
from __future__ import annotations

import html
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Sequence, TypeVar

from .llm import KIND_TITLES, key_id, mask

log = logging.getLogger(__name__)

T = TypeVar("T")

# Egasi aralashmaguncha tuzalmaydigan sabablar: kalit uzoqroq «dam oladi» va egasiga xabar boradi
LONG = frozenset({"credits", "auth", "limit"})
# Vaqtinchalik sabablar: birozdan keyin qayta urinsa bo'ladi
TRANSIENT = frozenset({"rate", "busy", "network"})
COOLDOWN = {"rate": 60.0, "busy": 60.0, "network": 45.0, "model": 600.0}
ALERT_EVERY = 6 * 3600.0  # «hech bir kalit ishlamayapti» xabari egasiga shundan tez-tez bormaydi
ORDER = {"claude": 0, "openai": 1, "gemini": 2}
SHORT = {
    "credits": "kredit tugagan",
    "auth": "kalit noto'g'ri yoki bekor qilingan",
    "limit": "xarajat limitiga yetilgan",
    "denied": "bu kalitga ruxsat berilmagan",
    "rate": "so'rovlar limiti oshdi",
    "busy": "serverlari band",
    "network": "aloqa yo'q",
    "model": "model topilmadi yoki bu kalitga yopiq",
    "request": "so'rovni qabul qilmadi",
}


@dataclass
class Failure:
    """Bitta kalit bilan urinish natijasi (xato). kind — sabab turi (SHORT kalitlari); message — foydalanuvchiga
    ko'rsatiladigan to'liq matn; short — ro'yxatdagi bir og'iz sabab; stop — boshqa kalitga o'tish foydasiz
    (so'rovning o'zi yaroqsiz yoki internet qidiruvisiz qayta urinish kerak)."""

    kind: str
    message: str
    short: str = ""
    retry_after: float | None = None
    stop: bool = False
    search_problem: bool = False
    retryable: bool | None = None  # None — sabab turidan (TRANSIENT)

    def __post_init__(self) -> None:
        if not self.short:
            self.short = SHORT.get(self.kind, self.kind)
        if self.retryable is None:
            self.retryable = self.kind in TRANSIENT


class Failed(Exception):
    """Kalit(lar) javob bermadi. failure — foydalanuvchiga ko'rsatiladigan xulosa."""

    def __init__(self, failure: Failure) -> None:
        super().__init__(failure.message)
        self.failure = failure


@dataclass
class Provider:
    """Bitta AI kaliti. client — Claude uchun anthropic.AsyncAnthropic, qolganlariga bot/llm.py adapteri."""

    kind: str  # claude | openai | gemini
    key: str
    client: Any
    main: bool = False
    down_until: float = 0.0
    down_kind: str = ""
    down_message: str = ""
    down_short: str = ""
    ok: int = 0
    fails: int = 0
    last_ok_at: float = 0.0  # devor soati (time.time) — holat ekranida ko'rsatiladi
    last_fail_at: float = 0.0
    last_error: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return "main" if self.main else key_id(self.kind, self.key)

    @property
    def tag(self) -> str:
        """usage_log.provider: asosiy kalit — «», zaxira — «openai:abcd» (kalitning oxirgi 4 belgisi)."""
        return "" if self.main else f"{self.kind}:{self.key[-4:]}"

    @property
    def title(self) -> str:
        if self.main:
            return "Claude (asosiy)"
        if self.kind == "claude":
            return f"Claude (zaxira {mask(self.key)})"
        return f"{KIND_TITLES.get(self.kind, self.kind)} {mask(self.key)}"

    def down(self, now: float) -> bool:
        return self.down_until > now


def tag_title(tag: str) -> str:
    """usage_log.provider belgisi → ko'rsatiladigan nom: «» → «Claude (asosiy)», «openai:abcd» → «OpenAI …abcd»."""
    if not tag:
        return "Claude (asosiy)"
    kind, _, tail = tag.partition(":")
    name = "Claude (zaxira)" if kind == "claude" else KIND_TITLES.get(kind, kind)
    return f"{name} …{tail}" if tail else name


Notify = Callable[[str], Awaitable[None]]


def _esc(text: str) -> str:
    """Egasiga xabar HTML ko'rinishida ketadi: xizmat qaytargan xato matnidagi < > & buzmasin."""
    return html.escape(str(text), quote=False)


class ProviderChain:
    def __init__(self, providers: Sequence[Provider], *, retry_seconds: float = 1800.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.providers = list(providers)
        self.retry_seconds = max(float(retry_seconds), 30.0)
        self.clock = clock
        self.prefer: str | None = None  # egasi «birinchi» qilib qo'ygan kalit (Provider.id)
        # v1.26: egasi «/ai_kalit openai» dedi — tanlangan kalit ishlaydi, asosiy Claude umuman chaqirilmaydi
        # (pul tugaganda qayta-qayta tekshirilmasin) — «/ai_kalit claude» deguncha
        self.main_off = False
        self.notify: Notify | None = None  # egasiga xabar (bot/app.py ulaydi)
        self._announced: str | None = None  # qaysi kalit uzoq muddatga ishlamayotgani egasiga aytilgan
        self._alerted_at = float("-inf")

    # --- tarkib
    @property
    def main(self) -> Provider:
        return next(p for p in self.providers if p.main)

    @property
    def backups(self) -> list[Provider]:
        return [p for p in self.order() if not p.main]

    def get(self, provider_id: str | None) -> Provider | None:
        return next((p for p in self.providers if p.id == provider_id), None)

    def order(self) -> list[Provider]:
        """Sinash tartibi: egasi tanlagani (bo'lsa), asosiy Claude, zaxira Claude kalitlari, OpenAI, Gemini."""
        items = sorted(self.providers, key=lambda p: (not p.main, ORDER.get(p.kind, 9)))
        chosen = self.get(self.prefer)
        if chosen is not None and items and items[0] is not chosen:
            items.remove(chosen)
            items.insert(0, chosen)
        return items

    def add(self, provider: Provider) -> None:
        self.providers.append(provider)

    def remove(self, provider_id: str) -> Provider | None:
        provider = self.get(provider_id)
        if provider is None or provider.main:
            return None
        self.providers.remove(provider)
        if self.prefer == provider_id:
            self.prefer = None
            self.main_off = False
        if self._announced == provider_id:
            self._announced = None
        return provider

    def set_prefer(self, provider_id: str | None, main_off: bool = False) -> None:
        """Birinchi sinaladigan kalit; main_off=True — asosiy Claude esa umuman ishlatilmaydi (v1.26)."""
        self.prefer = provider_id if self.get(provider_id) is not None and provider_id != "main" else None
        self.main_off = bool(main_off and self.prefer)
        self._announced = None

    @property
    def main_disabled(self) -> bool:
        """Egasi asosiy Claude'ni o'chirgan va tanlagan kaliti hali ro'yxatda."""
        return self.main_off and self.get(self.prefer) is not None

    def reset(self) -> None:
        """Hamma kalit qayta sinaladi (egasi «qayta tekshir» dedi yoki kreditni to'ldirdi)."""
        for provider in self.providers:
            provider.down_until, provider.down_kind = 0.0, ""
            provider.down_message = provider.down_short = ""

    # --- asosiy ish
    async def run(self, call: Callable[[Provider], Awaitable[T]], *, first: str | None = None,
                  only: str | None = None) -> tuple[Provider, T]:
        """call(provider) ni navbat bilan sinaydi va (kalit, natija) qaytaradi; hech biri ishlamasa — Failed.

        call xato bo'lsa Failed(Failure) ko'taradi. first — shu kalit birinchi sinaladi (javobning oldingi qadamini
        shu bergan); only — faqat shu kalit, «dam olayotgan» bo'lsa ham (kalit sinovi)."""
        order = self.order()
        now = self.clock()
        if only is not None:
            queue = [p for p in order if p.id == only]
            if not queue:
                raise Failed(Failure("request", "Bunday AI kaliti yo'q — /ai_kalit ro'yxatini qayta oching.", stop=True))
            resting: list[Provider] = []
        else:
            if self.main_disabled:  # v1.26: egasi o'chirgan — na sinaladi, na «dam olayotganlar» ro'yxatida turadi
                order = [p for p in order if not p.main]
            chosen = self.get(first)
            if chosen is not None and chosen in order and order[0] is not chosen:
                order.remove(chosen)
                order.insert(0, chosen)
            # Hammasi «dam olayotgan» bo'lsa — baribir sinab ko'ramiz: holat eskirgan bo'lishi mumkin
            queue = [p for p in order if not p.down(now)] or order
            resting = [p for p in order if p not in queue]
        failures: list[tuple[Provider, Failure]] = []
        for provider in queue:
            try:
                result = await call(provider)
            except Failed as exc:
                failure = exc.failure
                if failure.stop:
                    raise  # kalit aybdor emas — so'rovning o'zi yaroqsiz
                self._mark(provider, failure)
                failures.append((provider, failure))
                continue
            await self._succeeded(provider, only is not None)
            return provider, result
        if only is None:
            await self._alert(failures, resting)
        raise Failed(self._summary(failures, resting))

    def _cooldown(self, provider: Provider, failure: Failure) -> float:
        if failure.kind in LONG:
            return self.retry_seconds
        if failure.kind == "rate" and failure.retry_after is not None:
            return min(max(failure.retry_after, 5.0), 600.0)
        if failure.kind == "denied":
            # Claude'da — shu modelga ruxsat yo'q (boshqa modellar ishlaydi): faqat shu so'rov o'tkaziladi;
            # zaxira xizmatda — odatda hudud yoki tarif cheklovi: har savolda qayta so'ramaymiz
            return 0.0 if provider.kind == "claude" else COOLDOWN["model"]
        return COOLDOWN.get(failure.kind, 0.0)

    def _mark(self, provider: Provider, failure: Failure) -> None:
        provider.fails += 1
        provider.last_fail_at = time.time()
        provider.last_error = failure.short
        seconds = self._cooldown(provider, failure)
        log.warning("AI kaliti javob bermadi: %s — %s%s", provider.title, failure.short,
                    f" ({int(seconds)} s dam oladi)" if seconds else "")
        if seconds > 0:
            provider.down_until = self.clock() + seconds
            provider.down_kind, provider.down_message, provider.down_short = failure.kind, failure.message, failure.short

    async def _succeeded(self, provider: Provider, probe: bool) -> None:
        recovered = provider.down_kind in LONG
        provider.ok += 1
        provider.last_ok_at = time.time()
        provider.down_until, provider.down_kind = 0.0, ""
        provider.down_message = provider.down_short = ""
        if probe:
            if recovered and self._announced == provider.id:
                self._announced = None
            return
        top = self.order()[0]
        if provider is top:
            if self._announced == provider.id:
                self._announced = None
                await self._tell(f"✅ <b>{_esc(provider.title)}</b> yana ishlayapti — bot unga qaytdi.")
            return
        if top.down_kind in LONG and self._announced != top.id:
            self._announced = top.id
            minutes = max(round(self.retry_seconds / 60), 1)
            head = "Zaxira AI ishga tushdi" if top.main else "Birinchi qilib qo'yilgan kalit ishlamayapti"
            await self._tell(
                f"🔁 <b>{head}</b>\n\n{_esc(top.title)} ishlamayapti: {_esc(top.down_short)}. Javoblarni "
                f"endi <b>{_esc(provider.title)}</b> beryapti — internet qidiruvi, fayllar va vositalar bilan.\n"
                f"{_esc(top.title)} har {minutes} daqiqada qayta tekshiriladi: tuzalsa, bot o'zi unga qaytadi.\n\n"
                "/ai_kalit — kalitlar holati"
            )

    async def _alert(self, failures: list[tuple[Provider, Failure]], resting: list[Provider]) -> None:
        """Hech bir kalit javob bermadi va sabab egasining aralashuvini talab qiladi — unga xabar (kamdan-kam)."""
        kinds = [failure.kind for _, failure in failures] + [p.down_kind for p in resting]
        if not kinds or not all(kind in LONG for kind in kinds):
            return  # vaqtinchalik nosozlik: o'zi tuzaladi
        now = self.clock()
        if now - self._alerted_at < ALERT_EVERY:
            return
        self._alerted_at = now
        lines = ([f"• {_esc(p.title)} — {_esc(f.short)}" for p, f in failures]
                 + [f"• {_esc(p.title)} — {_esc(p.down_short)}" for p in resting])
        hint = ("Kreditni to'ldiring yoki kalitni yangilang." + (
                    " Claude (asosiy) siz o'chirgansiz — qaytarish: /ai_kalit claude" if self.main_disabled else "")
                if len(self.providers) > 1 else
                "Kreditni to'ldiring yoki /ai_kalit orqali zaxira kalit qo'shing — bunday paytda bot boshqa AI bilan "
                "ishlab ketadi.")
        await self._tell("⚠️ <b>AI kalitlari ishlamayapti</b> — bot savollarga javob bera olmayapti.\n\n"
                         + "\n".join(lines) + f"\n\n{hint}\n/ai_kalit — kalitlar holati")

    async def _tell(self, text: str) -> None:
        if self.notify is None:
            return
        try:
            await self.notify(text)
        except Exception:  # noqa: BLE001 — xabar yetmasa ham javob to'xtamasin
            log.exception("AI kalitlari haqidagi xabar yuborilmadi")

    def _summary(self, failures: list[tuple[Provider, Failure]], resting: list[Provider]) -> Failure:
        """Hamma urinishlar xulosasi: bitta kalit bo'lsa — uning o'z xatosi, aks holda ro'yxat."""
        rows: list[tuple[Provider, str, str, str, bool]] = [
            (p, p.down_kind, p.down_message, p.down_short, p.down_kind in TRANSIENT) for p in resting
        ] + [(p, f.kind, f.message, f.short, bool(f.retryable)) for p, f in failures]
        position = {p.id: index for index, p in enumerate(self.order())}
        rows.sort(key=lambda row: position.get(row[0].id, 99))
        if len(rows) == 1 and failures:
            return failures[0][1]
        head = rows[0]
        others = "\n".join(f"• {p.title} — {short}" for p, _, _, short, _ in rows[1:])
        message = f"{head[2]}\n\n🔁 Zaxira AI ham javob bermadi:\n{others}" if others else head[2]
        return Failure(head[1], message, short=head[3], retryable=any(row[4] for row in rows))

    # --- holat (ko'rsatish uchun)
    def snapshot(self) -> list[dict]:
        now, wall = self.clock(), time.time()
        rows = []
        for index, provider in enumerate(self.order()):
            left = max(provider.down_until - now, 0.0)
            rows.append({
                "id": provider.id, "kind": provider.kind, "title": provider.title, "main": provider.main,
                "mask": mask(provider.key), "first": index == 0, "preferred": self.prefer == provider.id,
                "off": provider.main and self.main_disabled,
                "down": left > 0, "reason": provider.down_short if left > 0 else "",
                "retry_in": int(left), "ok": provider.ok, "fails": provider.fails,
                "last_ok": int(wall - provider.last_ok_at) if provider.last_ok_at else None,
                "last_error": provider.last_error if provider.last_fail_at > provider.last_ok_at else "",
            })
        return rows
