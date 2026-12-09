"""Claude API bilan ishlash: oqimli javob, internet qidiruvi, pause_turn, rad etish va narx hisobi.

v1.22 — zaxira AI: har chaqiruv kalitlar navbatidan o'tadi (bot/providers.py). Asosiy Claude kaliti ishlamasa (pul
tugadi, bekor qilindi, limit, server band) so'rov zaxira Claude kalitiga yoki OpenAI / Gemini'ga o'tadi (bot/llm.py —
internet qidiruvi, PDF, rasm va vositalar bilan). Chaqiruvchilar o'zgarmaydi: natijadagi sonlar (models.Usage) javobni
haqiqatda bergan model va kalitni o'zi bilan olib yuradi — Database.log_usage shundan oladi."""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol, Sequence

import anthropic
import httpx2

from . import llm
from .models import GEMINI_TIERS, OPENAI_TIERS, Usage, cost_usd, tier, usage_numbers
from .providers import SHORT, Failed, Failure, Provider, ProviderChain

log = logging.getLogger(__name__)

# Uzoq qidiruvda API javobni "pause_turn" bilan to'xtatib turadi — shuncha marta davom ettiramiz
MAX_CONTINUATIONS = 4
# Bitta javob ichida vositalar (fayl yaratish va h.k.) ko'pi bilan shuncha marta chaqiriladi
MAX_TOOL_ROUNDS = 6
# Tasniflashda fikrlashni o'chirish mumkin bo'lgan modellar (boshqalarida `disabled` 400 qaytaradi)
CLASSIFY_NO_THINKING = frozenset({"claude-haiku-5-5"})
# Chuqur fikrlashda javob chegarasi (fikrlash ham max_tokens ga kiradi): effort max bilan model 32k ni o'ylashga
# sarflab, javob yozmay qolardi. Hamma joriy modellarda chiqish chegarasi 128K — shundan oshmaydi.
DEEP_MAX_TOKENS = {"high": 64000, "max": 96000}
# Oqim ichidagi `event: error` (HTTP 200): xato turi bo'yicha mos HTTP holati
STREAM_ERROR_STATUS = {
    "invalid_request_error": 400, "authentication_error": 401, "billing_error": 402,
    "permission_error": 403, "not_found_error": 404, "request_too_large": 413,
    "rate_limit_error": 429, "api_error": 500, "timeout_error": 504, "overloaded_error": 529,
}

ToolRunner = Callable[[str, dict], Awaitable[str]]


class StreamListener(Protocol):
    async def on_message_start(self, model: str, usage: Any) -> None: ...
    async def on_thinking(self) -> None: ...
    async def on_search(self, query: str | None) -> None: ...
    async def on_text(self, text: str) -> None: ...
    async def on_tool(self, status: str) -> None: ...
    async def on_iteration_done(self, cost: float) -> None: ...


@dataclass
class TurnResult:
    model: str
    text: str
    stop_reason: str | None
    numbers: dict[str, int]
    cost: float
    sources: list[tuple[str, str]] = field(default_factory=list)  # (sarlavha, url)
    prompt_tokens: int = 0
    refusal_category: str | None = None
    refusal_explanation: str | None = None
    tool_calls: int = 0
    served: str = ""  # javobni haqiqatda bergan model (zaxira AI bo'lsa — uning modeli, masalan gpt-6.2-sol)
    provider: str = ""  # zaxira kalit nomi («OpenAI …abcd»); asosiy Claude kaliti — «»
    degraded: tuple[str, ...] = ()  # zaxira xizmatda ishlamagan imkoniyatlar: «search», «pdf»

    @property
    def refused(self) -> bool:
        return self.stop_reason == "refusal"

    @property
    def backup(self) -> bool:
        """Javobni asosiy Claude kaliti emas, zaxira kalit berdi."""
        return bool(self.provider)

    @property
    def searches(self) -> int:
        return self.numbers.get("searches", 0)


class ClaudeError(Exception):
    """Foydalanuvchiga ko'rsatiladigan API xatosi."""

    def __init__(self, message: str, *, search_problem: bool = False, retryable: bool = False,
                 kind: str = "request") -> None:
        super().__init__(message)
        self.user_message = message
        self.search_problem = search_problem
        self.retryable = retryable  # vaqtinchalik xato (band, limit, tarmoq) — qayta urinsa bo'ladi
        self.kind = kind  # sabab turi (bot/providers.py: SHORT) — credits, auth, limit, rate, busy, network …
        # Xatogacha tugagan (to'langan) qadamlar — usage_log ga yoziladi
        self.numbers: dict[str, int] = {}
        self.cost = 0.0


def _with_spent(err: ClaudeError, numbers: dict[str, int], cost: float) -> ClaudeError:
    err.numbers, err.cost = numbers, cost
    return err


def _error(failure: Failure) -> ClaudeError:
    return ClaudeError(failure.message, search_problem=failure.search_problem, retryable=bool(failure.retryable),
                       kind=failure.kind)


def _attr(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def blocks_to_text(blocks: list[Any]) -> str:
    """Javobdagi matn bloklarini birlashtiradi (qidiruvdan oldingi va keyingi matn orasiga bo'sh qator)."""
    parts: list[str] = []
    previous = None
    for block in blocks:
        btype = _attr(block, "type")
        if btype == "text":
            piece = _attr(block, "text") or ""
            if parts and previous != "text" and not parts[-1].endswith("\n") and not piece.startswith("\n"):
                parts.append("\n\n")
            parts.append(piece)
        previous = btype
    return "".join(parts).strip()


def collect_sources(blocks: list[Any], into: dict[str, str]) -> None:
    for block in blocks:
        if _attr(block, "type") != "text":
            continue
        for citation in _attr(block, "citations") or []:
            if _attr(citation, "type") == "web_search_result_location":
                url = _attr(citation, "url")
                if url and url not in into:
                    into[url] = _attr(citation, "title") or url


def _error_text(exc: anthropic.APIStatusError) -> str:
    body = exc.body
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return str(getattr(exc, "message", "") or exc)


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    try:
        return max(0.0, min(float(exc.response.headers.get("retry-after")), 3600.0))
    except (AttributeError, TypeError, ValueError):
        return None


def _status_failure(exc: anthropic.APIStatusError, web_search: bool) -> Failure:
    """Claude API xatosi → sabab turi va foydalanuvchiga matn. stop — so'rovning o'zi yaroqsiz: boshqa kalit ham
    yordam bermaydi, shuning uchun zaxiraga o'tilmaydi."""
    status = exc.status_code
    if status < 400:  # oqim ichidagi `event: error`: javob 200 bilan ochilgan, asl turi body'da
        error = exc.body.get("error") if isinstance(exc.body, dict) else None
        status = STREAM_ERROR_STATUS.get(error.get("type") if isinstance(error, dict) else None, 500)
    text = _error_text(exc)
    low = text.lower()
    log.warning("Claude API xatosi %s: %s", status, text)
    if "credit balance" in low or status == 402:
        return Failure("credits", "💳 API kredit tugadi. Oylik kredit yangilanishini kuting yoki "
                                  "platform.claude.com → Settings → Billing bo'limida to'ldiring.")
    if status == 401:
        return Failure("auth", "🔑 ANTHROPIC_API_KEY noto'g'ri yoki bekor qilingan. Serverdagi .env faylini tekshiring.")
    if status == 403:
        return Failure("denied", "🚫 Bu API kalit bilan ushbu modelga ruxsat yo'q. /model orqali boshqasini tanlang.")
    if status == 404:
        return Failure("model", "❓ Model topilmadi. /model orqali boshqasini tanlang.", stop=True)
    if status == 413:
        return Failure("request", "📦 So'rov juda katta (fayl yoki suhbat uzun). /new bosing yoki kichikroq fayl yuboring.",
                       stop=True)
    if status == 429:
        if "spend" in low:
            return Failure("limit", "💸 Console'dagi xarajat limitiga yetildi. Limitni oshiring yoki keyingi oyni kuting.")
        return Failure("rate", "⏳ So'rovlar limiti oshdi. Bir daqiqadan keyin qayta urinib ko'ring.",
                       retry_after=_retry_after(exc))
    if status >= 500:
        return Failure("busy", "🛠 Anthropic serverlari hozir band. Birozdan keyin qayta urinib ko'ring.")
    if status == 400:
        if "prompt is too long" in low or "context window" in low or "too many tokens" in low:
            return Failure("request", "📚 Suhbat model chegarasidan uzun bo'lib ketdi. /new bosing.", stop=True)
        if "spend" in low and "limit" in low:
            return Failure("limit", "💸 Xarajat limitiga yetildi (Console → Limits).")
        if web_search and ("web_search" in low or "tool" in low):
            return Failure("request", "🔎 Internet qidiruvi bu modelda ishlamadi.", stop=True, search_problem=True)
    return Failure("request", f"⚠️ API xatosi ({status}): {text[:300]}", stop=True)


# Claude chaqiruvida ushlanadigan xatolar (APITimeoutError — APIConnectionError'ning bir turi)
CLAUDE_ERRORS = (anthropic.APIStatusError, anthropic.APIConnectionError, httpx2.TimeoutException, httpx2.TransportError)


def claude_failure(exc: BaseException, web_search: bool = False, *, timeout: str | None = None,
                   connect: str | None = None) -> Failure:
    """Claude chaqiruvidagi xato (CLAUDE_ERRORS) → Failure. timeout / connect — shu chaqiruvga xos matn."""
    if isinstance(exc, anthropic.APIStatusError):
        return _status_failure(exc, web_search)
    if isinstance(exc, (anthropic.APITimeoutError, httpx2.TimeoutException)):
        return Failure("network", timeout or "⏱ Claude javob berishga ulgurmadi (vaqt tugadi). Qayta urinib ko'ring.",
                       short="javob vaqtida kelmadi")
    if isinstance(exc, anthropic.APIConnectionError):
        return Failure("network", connect or "🌐 Anthropic serveriga ulanib bo'lmadi. Server internetini tekshiring.",
                       short="serverga ulanib bo'lmadi")
    # oqim o'rtasida aloqa uzildi (SDK buni o'ramaydi)
    return Failure("network", connect or "🌐 Anthropic bilan aloqa uzilib qoldi. Qayta urinib ko'ring.",
                   short="aloqa uzilib qoldi")


def translate_error(exc: anthropic.APIStatusError, web_search: bool) -> ClaudeError:
    return _error(_status_failure(exc, web_search))


def backup_failure(provider: Provider, exc: llm.ProviderError) -> Failure:
    """Zaxira xizmat (OpenAI, Gemini) xatosi → Failure. Bu yerda har xato keyingi kalitga o'tkazadi."""
    name, detail = provider.title, exc.message[:200]
    messages = {
        "credits": f"💳 {name}: hisobda mablag' tugagan — to'ldirish kerak.",
        "auth": f"🔑 {name}: kalit noto'g'ri yoki bekor qilingan.",
        "denied": f"🚫 {name}: bu kalitga ruxsat berilmagan ({detail}).",
        "limit": f"💸 {name}: kunlik yoki oylik limit tugagan.",
        "rate": f"⏳ {name}: so'rovlar limiti oshdi. Birozdan keyin qayta urinib ko'ring.",
        "busy": f"🛠 {name} serverlari hozir band. Birozdan keyin qayta urinib ko'ring.",
        "network": f"🌐 {name} bilan aloqa bo'lmadi. Qayta urinib ko'ring.",
        "model": f"❓ {name}: modellar topilmadi yoki bu kalitga yopiq ({detail}).",
    }
    message = messages.get(exc.reason) or f"⚠️ {name} xatosi ({exc.status}): {exc.message[:300]}"
    short = SHORT.get(exc.reason, exc.reason)
    if exc.reason in ("request", "model", "denied"):
        short = f"{short} ({exc.message[:120]})"
    return Failure(exc.reason, message, short=short, retry_after=exc.retry_after)


def _for_claude(messages: list[dict]) -> list[dict]:
    """Zaxira AI yozgan qadamlar (llm.Block) Claude'ga oddiy bloklar ko'rinishida qaytariladi."""
    out: list[dict] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list) and any(isinstance(block, llm.Block) for block in content):
            blocks = [block.to_anthropic() if isinstance(block, llm.Block) else block for block in content]
            blocks = [b for b in blocks
                      if not (isinstance(b, dict) and b.get("type") == "text" and not str(b.get("text") or "").strip())]
            message = {**message, "content": blocks or [{"type": "text", "text": "…"}]}
        out.append(message)
    return out


async def _close(client: Any) -> None:
    try:
        await client.close()
    except Exception as exc:  # noqa: BLE001 — yopishdagi xato hech narsani buzmasin
        log.debug("AI mijozini yopishda xato: %s", exc)


@dataclass
class _Step:
    """Bitta API javobi (qaysi kalit bergani ProviderChain.run natijasida)."""

    content: list[Any]
    stop_reason: str | None
    numbers: dict[str, int]
    model: str  # narx shu model bo'yicha (zaxira AI bo'lsa — uning modeli)
    stop_details: Any = None
    degraded: tuple[str, ...] = ()
    fresh: bool = False  # to'xtab turgan (pause_turn) javob davom ettirilmadi — zaxira AI boshidan yozdi


@dataclass
class KeyCheck:
    """Yangi kalit sinovi natijasi (ClaudeService.check_key)."""

    failure: Failure | None
    numbers: Usage
    cost: float = 0.0


class _Display:
    """Jonli ko'rsatiladigan matn. Har urinish (boshqa kalit, boshqa model) avvalgi holatdan boshlanadi."""

    __slots__ = ("text", "last")

    def __init__(self) -> None:
        self.text = ""
        self.last: str | None = None

    def mark(self) -> tuple[str, str | None]:
        return self.text, self.last

    def restore(self, mark: tuple[str, str | None]) -> None:
        self.text, self.last = mark

    def begin(self, kind: str | None) -> None:
        """Yangi blok: qidiruv yoki vositadan keyingi matn yangi abzatsdan boshlanadi."""
        if kind == "text" and self.text and self.last != "text" and not self.text.endswith("\n"):
            self.text += "\n\n"
        self.last = kind

    def gap(self) -> None:
        if self.text and not self.text.endswith("\n"):
            self.text += "\n\n"
            self.last = None


class _Sink(llm.Sink):
    """Zaxira xizmat oqimini botning jonli xabariga uzatadi."""

    def __init__(self, listener: StreamListener, display: _Display, tag: str) -> None:
        self.listener, self.display, self.tag = listener, display, tag
        self.origin = display.mark()
        self.started = False
        self.streamed = False  # matn bo'lak-bo'lak ko'rsatildi

    async def start(self, model: str) -> None:
        if self.started:  # boshqa model yoki sozlamasiz qayta urinish — ko'rsatilgan chala matn olib tashlanadi
            self.display.restore(self.origin)
            await self.listener.on_text(self.display.text)
        self.started, self.streamed = True, False
        await self.listener.on_message_start(model, Usage(model=model, provider=self.tag))

    async def show(self, blocks: list[Any]) -> None:
        """Oqimsiz kelgan javob (AI_BACKUP_STREAM=off yoki xizmat oqim bermadi): matni bir yo'la ko'rsatiladi."""
        for block in blocks:
            self.display.begin(block.type)
            if block.type == "text":
                self.display.text += block.text
        await self.listener.on_text(self.display.text)

    async def thinking(self) -> None:
        await self.listener.on_thinking()

    async def search(self, query: str | None) -> None:
        await self.listener.on_search(query)

    async def block(self, kind: str) -> None:
        self.display.begin(kind)

    async def text(self, piece: str) -> None:
        if piece:
            self.streamed = True
            self.display.text += piece
            await self.listener.on_text(self.display.text)


class ClaudeService:
    def __init__(
        self,
        *,
        api_key: str,
        max_tokens: int,
        web_search_tool: str,
        web_search_max_uses: int,
        cache_ttl: str,
        search_city: str = "Tashkent",
        search_country: str = "",
        timezone: str = "Asia/Tashkent",
        client: anthropic.AsyncAnthropic | None = None,
        backups: Sequence[tuple[str, str]] = (),
        openai_models: Sequence[str] = OPENAI_TIERS,
        gemini_models: Sequence[str] = GEMINI_TIERS,
        retry_minutes: int = 30,
        backup_stream: bool = True,
        base_urls: dict[str, str] | None = None,
        transports: dict[str, Any] | None = None,
    ) -> None:
        """backups — zaxira kalitlar: (tur, kalit) juftlari, tur — claude | openai | gemini (v1.22).
        transports — testlar uchun: turga mos soxta HTTP transporti."""
        self.transports = dict(transports or {})
        self.base_urls = dict(base_urls or {})
        self.backup_models = {"openai": tuple(openai_models), "gemini": tuple(gemini_models)}
        self.backup_stream = backup_stream
        # Kalitlar navbati: asosiy Claude → zaxira Claude kalitlari → OpenAI → Gemini
        main = Provider("claude", api_key, client or self._client_for("claude", api_key), main=True)
        self.chain = ProviderChain([main], retry_seconds=retry_minutes * 60)
        self.max_tokens = max_tokens
        self.rules: Any = None  # bot/rules.py: RuleBook — egasi qoidalari hamma chaqiruvga (v1.19, build_dispatcher)
        self.web_search_tool = web_search_tool
        self.web_search_max_uses = web_search_max_uses
        self.cache_ttl = cache_ttl
        # Qidiruv uchun joylashuv: country — ISO kodi, lekin API ba'zi mamlakatlarni (UZ ham) qabul qilmaydi
        # («Country code UZ is not supported»), shuning uchun standartda yuborilmaydi; shahar va vaqt zonasi yetarli
        self.user_location = {"type": "approximate"}
        if search_city:
            self.user_location["city"] = search_city
        if search_country:
            self.user_location["country"] = search_country
        if timezone:
            self.user_location["timezone"] = timezone
        for kind, key in backups:
            self.add_backup(kind, key)

    # ------------------------------------------------------------------ kalitlar
    @property
    def client(self) -> anthropic.AsyncAnthropic:
        """Asosiy Claude kaliti mijozi."""
        return self.chain.main.client

    @client.setter
    def client(self, value: anthropic.AsyncAnthropic) -> None:
        self.chain.main.client = value

    def _client_for(self, kind: str, key: str, *, retries: int = 3) -> Any:
        if kind == "claude":
            options: dict[str, Any] = {"api_key": key, "max_retries": retries,
                                       "timeout": anthropic.Timeout(900.0, connect=20.0)}
            if self.base_urls.get("claude"):
                options["base_url"] = self.base_urls["claude"]
            if self.transports.get("claude") is not None:
                options["http_client"] = httpx2.AsyncClient(transport=self.transports["claude"])
                options["max_retries"] = 0
            return anthropic.AsyncAnthropic(**options)
        adapter = llm.ADAPTERS[kind](key, self.backup_models[kind], base_url=self.base_urls.get(kind),
                                     transport=self.transports.get(kind), stream=self.backup_stream)
        if not retries:
            adapter.retries = 0
        return adapter

    def add_backup(self, kind: str, key: str) -> Provider:
        provider = Provider(kind, key, self._client_for(kind, key))
        self.chain.add(provider)
        return provider

    async def remove_backup(self, provider_id: str) -> Provider | None:
        provider = self.chain.remove(provider_id)
        if provider is not None:
            await _close(provider.client)
        return provider

    async def close(self) -> None:
        for provider in self.chain.providers:
            await _close(provider.client)

    async def check_key(self, kind: str, key: str, model: str) -> KeyCheck:
        """Yangi kalitni bitta qisqa so'rov bilan sinaydi (navbatga qo'shmasdan). model — Claude modeli: zaxira
        xizmatda shu darajadagi model olinadi."""
        provider = Provider(kind, key, self._client_for(kind, key, retries=0))
        try:
            step = await self._ask(provider, model=model, system=await self._system(None),
                                   content="Salom! Bitta so'z bilan javob ber.", max_tokens=256, effort="low", quiet=True)
        except Failed as exc:
            return KeyCheck(exc.failure, Usage(model=model, provider=provider.tag))
        finally:
            await _close(provider.client)
        return KeyCheck(None, Usage(step.numbers, model=step.model, provider=provider.tag),
                        cost_usd(step.model, step.numbers))

    # ------------------------------------------------------------------ yordamchilar
    async def _system(self, system: str | None) -> str | None:
        """Egasi belgilagan ish qoidalari (v1.19) — system promptning oxiriga. Bu yerdagi HAR API chaqiruvi shundan
        o'tadi (run_turn, classify, complete_json, translate_items): yangi chaqiruv ham shu yerdan foydalansin."""
        if self.rules is None:
            return system
        try:
            block = await self.rules.block()
        except Exception:  # noqa: BLE001 — qoidalarni o'qib bo'lmasa ham javob ketsin
            log.exception("Ish qoidalarini o'qib bo'lmadi")
            return system
        if not block:
            return system
        return f"{system}\n\n{block}" if system else block

    def build_params(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict],
        effort: str | None,
        web_search: bool,
        tools: list[dict] | None = None,
        cache: bool = True,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": max(self.max_tokens, DEEP_MAX_TOKENS.get(effort or "", 0)),
            "system": system,
            "messages": messages,
        }
        if cache:
            # Avtomatik kesh: takrorlanuvchi suhbat tarixi 10–40 baravar arzon o'qiladi.
            # cache=False — bir martalik so'rov (kunlik tavsiya): keshga yozish 25% qimmat, foydasi yo'q
            cache_control: dict[str, str] = {"type": "ephemeral"}
            if self.cache_ttl == "1h":
                cache_control["ttl"] = "1h"
            params["cache_control"] = cache_control
        if effort:
            params["output_config"] = {"effort": effort}
        all_tools: list[dict] = []
        if web_search:
            all_tools.append(
                {
                    "type": self.web_search_tool,
                    "name": "web_search",
                    "max_uses": self.web_search_max_uses,
                    "user_location": dict(self.user_location),
                }
            )
        all_tools.extend(tools or [])
        if all_tools:
            params["tools"] = all_tools
        return params

    def _request(self, *, system: str | None, messages: list[dict], effort: str | None, web_search: bool = False,
                 tools: list[dict] | None = None, max_tokens: int | None = None) -> llm.Request:
        """Zaxira xizmat uchun so'rov — Claude'ga ketadigan bilan bir xil mazmun."""
        location = {k: v for k, v in self.user_location.items() if k != "type"}
        return llm.Request(
            messages=messages, system=system, tools=tools or (), effort=effort, web_search=web_search,
            max_tokens=max_tokens or max(self.max_tokens, DEEP_MAX_TOKENS.get(effort or "", 0)),
            search_max_uses=self.web_search_max_uses, location=location,
        )

    # ------------------------------------------------------------------ suhbat javobi
    async def _claude_step(
        self, provider: Provider, *, model: str, system: str, messages: list[dict], effort: str | None,
        web_search: bool, tools: list[dict] | None, cache: bool, listener: StreamListener, display: _Display,
    ) -> _Step:
        params = self.build_params(model=model, system=system, messages=_for_claude(messages), effort=effort,
                                   web_search=web_search, tools=tools, cache=cache)
        try:
            async with provider.client.messages.stream(**params) as stream:
                async for event in stream:
                    etype = event.type
                    if etype == "message_start":
                        start = Usage(usage_numbers(event.message.usage, self.cache_ttl), model=model, provider=provider.tag)
                        await listener.on_message_start(model, start)
                    elif etype == "content_block_start":
                        btype = event.content_block.type
                        if btype in ("thinking", "redacted_thinking"):
                            await listener.on_thinking()
                        elif btype == "server_tool_use":
                            await listener.on_search(None)
                        display.begin(btype)
                    elif etype == "content_block_stop":
                        block = getattr(event, "content_block", None)
                        if block is not None and block.type == "server_tool_use":
                            query = block.input.get("query") if isinstance(block.input, dict) else None
                            await listener.on_search(query)
                    elif etype == "text":
                        display.text += event.text
                        await listener.on_text(display.text)
                final = await stream.get_final_message()
        except CLAUDE_ERRORS as exc:
            raise Failed(claude_failure(exc, web_search)) from exc
        return _Step(list(final.content), final.stop_reason, usage_numbers(final.usage, self.cache_ttl), model,
                     getattr(final, "stop_details", None))

    async def _backup_step(
        self, provider: Provider, *, model: str, system: str, messages: list[dict], effort: str | None,
        web_search: bool, tools: list[dict] | None, listener: StreamListener, display: _Display, fresh: bool,
    ) -> _Step:
        request = self._request(system=system, messages=messages, effort=effort, web_search=web_search, tools=tools)
        sink = _Sink(listener, display, provider.tag)
        try:
            reply = await provider.client.generate(request, tier(model), sink)
        except llm.ProviderError as exc:
            raise Failed(backup_failure(provider, exc)) from exc
        if not sink.streamed and reply.content:
            await sink.show(reply.content)
        return _Step(list(reply.content), reply.stop_reason, usage_numbers(reply.usage), reply.model,
                     reply.stop_details, reply.degraded, fresh)

    async def run_turn(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict],
        effort: str | None,
        web_search: bool,
        listener: StreamListener,
        tools: list[dict] | None = None,
        tool_runner: ToolRunner | None = None,
        cache: bool = True,
        provider: str | None = None,
    ) -> TurnResult:
        """provider — faqat shu kalit bilan (Provider.id; kalit sinovi), odatda navbat o'zi tanlaydi."""
        assistant_blocks: list[Any] = []  # javobning barcha bloklari (matn tarixga shu yerdan olinadi)
        pending_blocks: list[Any] = []  # pause_turn: to'xtagan javobni o'zgarishsiz qaytarib, davom ettiramiz
        pending_mark: tuple[str, str | None] | None = None  # to'xtash boshlanishidagi ko'rinish
        extra: list[dict] = []  # vositalar: assistant(tool_use) + user(tool_result) juftlari
        numbers: Counter[str] = Counter()
        cost = 0.0
        display = _Display()
        prompt_tokens = 0
        step: _Step | None = None
        served: Provider | None = None  # oxirgi qadamni bergan kalit — keyingi qadam ham avval shundan so'raladi
        spent_model = model
        degraded: set[str] = set()
        tool_calls = 0
        tool_rounds = 0
        continuations = 0
        system = await self._system(system) or system

        for _ in range(MAX_CONTINUATIONS + MAX_TOOL_ROUNDS + 1):
            convo = list(messages) + extra
            mark = display.mark()
            tries = 0

            async def attempt(candidate: Provider) -> _Step:
                nonlocal tries
                # Zaxira xizmat to'xtab turgan (pause_turn) javobni davom ettira olmaydi — javobni boshidan yozadi
                fresh = bool(pending_blocks) and candidate.kind != "claude"
                display.restore(pending_mark if fresh and pending_mark is not None else mark)
                if tries or fresh:  # oldingi urinish ko'rsatgan chala matn olib tashlanadi
                    await listener.on_text(display.text)
                tries += 1
                if candidate.kind != "claude":
                    return await self._backup_step(
                        candidate, model=model, system=system, messages=convo, effort=effort, web_search=web_search,
                        tools=tools, listener=listener, display=display, fresh=fresh,
                    )
                paused = [{"role": "assistant", "content": list(pending_blocks)}] if pending_blocks else []
                return await self._claude_step(
                    candidate, model=model, system=system, messages=convo + paused, effort=effort,
                    web_search=web_search, tools=tools, cache=cache, listener=listener, display=display,
                )

            try:
                served, step = await self.chain.run(attempt, first=served.id if served else None, only=provider)
            except Failed as exc:
                spent = Usage(dict(numbers), model=spent_model, provider=served.tag if served else "")
                raise _with_spent(_error(exc.failure), spent, cost) from exc

            if step.fresh and pending_blocks:
                del assistant_blocks[len(assistant_blocks) - len(pending_blocks):]
                pending_blocks, pending_mark = [], None
            step_cost = cost_usd(step.model, step.numbers)
            numbers.update(step.numbers)
            cost += step_cost
            spent_model = step.model
            degraded.update(step.degraded)
            prompt_tokens = step.numbers["input"] + step.numbers["cache_read"] + step.numbers["cache_write"]
            await listener.on_iteration_done(step_cost)
            assistant_blocks.extend(step.content)
            if step.stop_reason == "pause_turn":
                if continuations >= MAX_CONTINUATIONS:
                    break  # uzoq qidiruv: shu yerda to'xtaymiz (javob ostida izoh chiqadi)
                continuations += 1
                if not pending_blocks:
                    pending_mark = mark
                pending_blocks.extend(step.content)
                continue
            if step.stop_reason == "tool_use" and tool_runner is not None and tool_rounds < MAX_TOOL_ROUNDS:
                tool_rounds += 1
                results = []
                for block in step.content:
                    if _attr(block, "type") != "tool_use":
                        continue
                    tool_calls += 1
                    try:
                        output = await tool_runner(block.name, dict(block.input or {}))
                        results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
                    except Exception as exc:  # noqa: BLE001 — xato Claude'ga qaytadi, u foydalanuvchiga tushuntiradi
                        log.warning("Vosita xatosi (%s): %s", block.name, exc)
                        results.append(
                            {"type": "tool_result", "tool_use_id": block.id, "content": f"Xato: {exc}", "is_error": True}
                        )
                extra += pending_blocks and [{"role": "assistant", "content": list(pending_blocks)}] or []
                extra.append({"role": "assistant", "content": list(step.content)})
                extra.append({"role": "user", "content": results})
                pending_blocks, pending_mark = [], None
                display.gap()
                continue
            break

        details = step.stop_details
        refused = step.stop_reason == "refusal"
        sources: dict[str, str] = {}
        collect_sources(assistant_blocks, sources)
        return TurnResult(
            model=model,
            # Rad etilgan javobning chala qismi tashlab yuboriladi (rasmiy tavsiya)
            text="" if refused else blocks_to_text(assistant_blocks),
            stop_reason=step.stop_reason,
            numbers=Usage(dict(numbers), model=step.model, provider=served.tag),
            cost=cost,
            sources=[] if refused else [(title, url) for url, title in sources.items()],
            prompt_tokens=prompt_tokens,
            refusal_category=_attr(details, "category") if details else None,
            refusal_explanation=_attr(details, "explanation") if details else None,
            tool_calls=tool_calls,
            served=step.model,
            provider="" if served.main else served.title,
            degraded=tuple(sorted(degraded)),
        )

    # ------------------------------------------------------------------ oqimsiz so'rovlar
    async def _ask(
        self, provider: Provider, *, model: str, system: str | None, content: str | list[dict], max_tokens: int,
        effort: str | None, quiet: bool, timeout: str | None = None, connect: str | None = None,
    ) -> _Step:
        """Bitta oqimsiz so'rov bitta kalit bilan. quiet — fikrlashni o'chirish mumkin bo'lgan modelda o'chiriladi."""
        messages = [{"role": "user", "content": content}]
        if provider.kind != "claude":
            request = self._request(system=system, messages=messages, effort=effort, max_tokens=max_tokens)
            try:
                reply = await provider.client.generate(request, tier(model), stream=False)
            except llm.ProviderError as exc:
                raise Failed(backup_failure(provider, exc)) from exc
            return _Step(list(reply.content), reply.stop_reason, usage_numbers(reply.usage), reply.model)
        params: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "messages": messages}
        if system:
            params["system"] = system
        if effort:
            params["output_config"] = {"effort": effort}
        if quiet and model in CLASSIFY_NO_THINKING:
            params["thinking"] = {"type": "disabled"}
        try:
            response = await provider.client.messages.create(**params)
        except CLAUDE_ERRORS as exc:
            raise Failed(claude_failure(exc, timeout=timeout, connect=connect)) from exc
        return _Step(list(response.content), _attr(response, "stop_reason"),
                     usage_numbers(response.usage, self.cache_ttl), model)

    async def _complete(self, model: str, **options: Any) -> tuple[_Step, Usage, float]:
        """Oqimsiz so'rov kalitlar navbati bilan: (javob, sonlar — model va kalit bilan, narx). Xato — Failed."""
        async def attempt(candidate: Provider) -> _Step:
            return await self._ask(candidate, model=model, **options)

        provider, step = await self.chain.run(attempt)
        return step, Usage(step.numbers, model=step.model, provider=provider.tag), cost_usd(step.model, step.numbers)

    async def classify(self, model: str, text: str, has_files: bool) -> tuple[str, dict[str, int], float]:
        """Avto-model uchun savol murakkabligi: simple / medium / complex (arzon model bilan, bir necha token)."""
        snippet = " ".join(text.split())[:1500] or "(matnsiz)"
        note = "Xabarga fayl yoki rasm biriktirilgan.\n" if has_files else ""
        prompt = (
            "Quyidagi foydalanuvchi so'rovini murakkablik bo'yicha tasnifla. Faqat bitta so'z bilan javob ber:\n"
            "simple — salomlashish, qisqa faktik savol, oddiy tarjima yoki qayta yozish, 1-2 jumlalik javob yetarli;\n"
            "medium — tushuntirish, matn yozish (post, xat, ro'yxat), fayl mazmuni bo'yicha savol, o'rtacha kod;\n"
            "complex — chuqur tahlil, ko'p bosqichli mantiq, hujjat tuzish, murakkab kod yoki hisob-kitob, tadqiqot.\n\n"
            f"{note}So'rov:\n{snippet}"
        )
        system = await self._system(None)
        try:
            # Fikrlash max_tokens ga kiradi: joy qoldiramiz, Haiku'da esa fikrlashni o'chiramiz (quiet)
            step, numbers, cost = await self._complete(
                model, system=system, content=prompt, max_tokens=1024, effort="low", quiet=True)
        except Failed as exc:
            log.warning("Tasniflash ishlamadi, o'rta model tanlanadi: %s", exc)
            return "medium", {}, 0.0
        try:
            answer = blocks_to_text(step.content).strip().lower()
        except (AttributeError, TypeError) as exc:
            log.warning("Tasniflash javobi tushunarsiz, o'rta model tanlanadi: %s", exc)
            return "medium", {}, 0.0
        level = next((name for name in ("simple", "medium", "complex") if name in answer), None)
        if level is None:
            log.warning("Tasniflash javobsiz (stop_reason=%s), o'rta model tanlanadi", step.stop_reason)
            level = "medium"
        return level, numbers, cost

    async def complete_json(
        self, model: str, system: str, payload: str | list[dict], max_tokens: int = 4000
    ) -> tuple[Any, dict[str, int], float]:
        """Bitta oqimsiz so'rov, javobdan JSON (massiv yoki obyekt) ajratiladi. JSON bo'lmasa — None.

        Hisobot tahlili uchun (izohlarni tasniflash, vaucher xabarlari): fikrlash o'chiq (Haiku), effort past.
        payload — matn yoki kontent bloklari (matn + rasmlar)."""
        system = await self._system(system) or system
        try:
            step, numbers, cost = await self._complete(
                model, system=system, content=payload, max_tokens=max_tokens, effort="low", quiet=True,
                timeout="⏱ Claude javob berishga ulgurmadi.", connect="🌐 Anthropic serveriga ulanib bo'lmadi.")
        except Failed as exc:
            raise _error(exc.failure) from exc
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", blocks_to_text(step.content).strip())
        starts = [i for i in (text.find("["), text.find("{")) if i >= 0]
        if not starts:
            return None, numbers, cost
        start = min(starts)
        end = text.rfind("]" if text[start] == "[" else "}")
        try:
            parsed = json.loads(text[start : end + 1]) if end > start else None
        except json.JSONDecodeError:
            parsed = None
        return parsed, numbers, cost

    async def translate_items(
        self, model: str, target: str, glossary: str | None, items: list[str]
    ) -> tuple[list[str], dict[str, int], float]:
        """Hujjat bo'laklarini (abzatslar) JSON massiv ko'rinishida tarjima qiladi — tartib va soni saqlanadi."""
        system = (
            "Sen professional hujjat tarjimonisan. Foydalanuvchi JSON massivda matn bo'laklarini beradi. "
            f"Har bir bo'lakni {target} tiliga tarjima qil va FAQAT shu uzunlikdagi JSON massiv (satrlar) qaytar — "
            "izohsiz, kod blokisiz. Bo'laklar tartibi va soni o'zgarmasin. Sanalar, raqamlar, ismlar, kodlar va "
            "URL'larni saqla; rasmiy uslub va atamalar izchilligini saqla; faqat raqam yoki belgi bo'lgan "
            "bo'lakni o'zgarishsiz qaytar."
        )
        if glossary and glossary.strip():
            system += f"\n\nQo'shimcha ko'rsatmalar va lug'at:\n{glossary.strip()[:4000]}"
        system = await self._system(system) or system
        payload = json.dumps(items, ensure_ascii=False)
        try:
            # Narx tahlildan oldin: javob yaroqsiz bo'lsa ham to'langan chaqiruv usage_log ga tushadi
            step, numbers, cost = await self._complete(
                model, system=system, content=payload, max_tokens=16000, effort=None, quiet=False,
                timeout="⏱ Tarjima vaqti tugadi. Qayta urinib ko'ring.", connect="🌐 Anthropic serveriga ulanib bo'lmadi.")
        except Failed as exc:
            raise _error(exc.failure) from exc
        text = blocks_to_text(step.content).strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
        start, end = text.find("["), text.rfind("]")
        try:
            parsed = json.loads(text[start : end + 1]) if start >= 0 and end > start else None
        except json.JSONDecodeError:
            parsed = None
        if not isinstance(parsed, list):
            # Bo'sh ro'yxat: chaqiruvchi narxni yozadi, doctrans esa «soni mos kelmadi» xatosini beradi
            log.warning("Tarjima javobi JSON massiv emas (stop_reason=%s)", step.stop_reason)
            return [], numbers, cost
        return [str(x) if x is not None else "" for x in parsed], numbers, cost

    def estimate_partial(self, model: str, start_usage: Any, partial_text: str) -> tuple[dict[str, int], float]:
        """Javob to'xtatilganda taxminiy narx: kirish aniq, chiqish matn uzunligidan taxminan.
        start_usage — run_turn listener'ga bergan boshlang'ich sarf (Usage: javob berayotgan model va kalit bilan)."""
        if isinstance(start_usage, Usage):
            numbers = Usage(start_usage, model=start_usage.model or model, provider=start_usage.provider)
        else:
            numbers = Usage(usage_numbers(start_usage, self.cache_ttl) if start_usage is not None else {}, model=model)
        numbers["output"] = max(numbers.get("output", 0), len(partial_text) // 3)
        return numbers, cost_usd(numbers.model, numbers)
