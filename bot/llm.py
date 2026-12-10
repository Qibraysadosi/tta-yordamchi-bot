"""Zaxira AI xizmatlari (v1.22): OpenAI (Responses API) va Google Gemini (generateContent).

Asosiy Claude kaliti ishlamay qolsa (pul tugadi, kalit bekor qilindi, limit) bot shu xizmatlarga o'tadi: navbat va
o'tish qoidalari — bot/providers.py, yo'naltirish — bot/claude.py. Bu yerda faqat «tarjima»: so'rov botning odatdagi
(Claude Messages) ko'rinishida keladi — system, messages, tools — va javob ham shu ko'rinishda qaytadi (Reply: matn va
tool_use bloklari, stop_reason, usage). Shuning uchun botning qolgan kodi (vositalar sikli, narx, tarix) o'zgarmaydi.

Ikkala xizmatda ham: internet qidiruvi (OpenAI web_search, Google Search), PDF va rasm, bot vositalari (function
calling), oqimli javob. Xizmat biror sozlamani qabul qilmasa (400) — shu sozlama olib tashlanib qayta uriniladi
(fikrlash darajasi → holat → qidiruv → PDF matn sifatida), model topilmasa — boshqa darajadagi model sinaladi.
Kalit faqat sarlavhada yuboriladi: URL, log va xato matniga tushmaydi."""
from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Sequence
from urllib.parse import quote

import httpx2

log = logging.getLogger(__name__)

OPENAI_BASE = "https://api.openai.com/v1"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
KINDS = ("claude", "openai", "gemini")
KIND_TITLES = {"claude": "Claude", "openai": "OpenAI", "gemini": "Gemini"}
KEY_SHAPE = re.compile(r"^[A-Za-z0-9_.\-]{20,300}$")
# Fikrlovchi modellarda fikrlash ham chiqish chegarasiga kiradi: juda kichik chegara (tasniflash — 1024) javobsiz qoldiradi
MIN_OUTPUT_TOKENS = 2048
GEMINI_MAX_OUTPUT = 65_536
TIMEOUT = 900.0  # Claude mijozi bilan bir xil: uzun javob ham ulgursin
BAD_MODEL_TTL = 6 * 3600  # topilmagan (yoki kalitga yopiq) model shuncha vaqt qayta sinalmaydi
LEAN_TTL = 6 * 3600  # xizmat rad etgan sozlama shuncha vaqt yuborilmaydi
RETRY_DELAYS = (1.5, 4.0)  # vaqtinchalik xatoda (server band, aloqa uzildi) shuncha soniyadan keyin qayta urinish
DOCUMENT_TEXT_LIMIT = 400_000
# Gemini 3+: boshqa xizmatdan o'tgan (imzosiz) vosita chaqiruvi shu qiymat bilan qabul qilinadi (rasmiy hujjat)
SKIP_SIGNATURE = "skip_thought_signature_validator"
# Botning fikrlash darajalari → ikkala xizmatda ham bor bo'lgan uchta daraja
EFFORTS = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}
_SECRET = re.compile(r"(sk-[A-Za-z0-9_.*\-]{6,}|AIza[A-Za-z0-9_.*\-]{6,}|AQ\.[A-Za-z0-9_.*\-]{10,})")
_TOO_LONG = ("context length", "context window", "context_length", "too many tokens", "token count", "maximum context",
             "exceeds the maximum", "too long", "request payload size", "payload size exceeds")
_ID_SAFE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def detect_kind(key: str) -> str:
    """Kalit turini ko'rinishidan aniqlaydi: sk-ant-… — Claude, AIza… va AQ.… — Gemini, sk-… — OpenAI; boshqasi — «».
    AQ.… — Google'ning yangi «auth key» ko'rinishi (2026: AI Studio endi faqat shunday kalit beradi)."""
    key = (key or "").strip()
    if key.startswith("sk-ant-"):
        return "claude"
    if key.startswith(("AIza", "AQ.")):
        return "gemini"
    if key.startswith("sk-"):
        return "openai"
    return ""


def mask(key: str) -> str:
    """Kalitning ko'rsatiladigan qismi — faqat oxirgi 4 belgisi."""
    key = (key or "").strip()
    return f"…{key[-4:]}" if len(key) >= 12 else "…"


def key_id(kind: str, key: str) -> str:
    """Kalitning qisqa belgisi (tugma va API manzillarida): kalitning o'zi tiklanmaydi."""
    return f"{kind}-{hashlib.sha256(key.strip().encode()).hexdigest()[:10]}"


def scrub(text: str) -> str:
    """Xato matnidan kalitga o'xshash bo'laklarni olib tashlaydi (OpenAI xatoda kalitning bir qismini qaytaradi)."""
    return _SECRET.sub("…", text or "")


class ProviderError(Exception):
    """Zaxira xizmat xatosi. reason — sabab turi (bot/providers.py: credits, auth, denied, limit, rate, busy, network,
    model, request); param / code — xizmat ko'rsatgan parametr va xato kodi."""

    def __init__(self, status: int, message: str, *, reason: str = "request", retry_after: float | None = None,
                 param: str = "", code: str = "") -> None:
        self.message = scrub(str(message or "")).strip()[:600] or f"HTTP {status}"
        super().__init__(self.message)
        self.status = status
        self.reason = reason
        self.retry_after = retry_after
        self.param = str(param or "")
        self.code = str(code or "")


class Block:
    """Zaxira xizmat javobidagi blok — Claude javob bloki ko'rinishida: text yoki tool_use.

    native — («openai» | «gemini», xizmatning o'z javob bo'laklari): vositalar siklida keyingi so'rovga aynan shu
    ko'rinishda qaytariladi (OpenAI — shifrlangan fikrlash, Gemini — thoughtSignature). Faqat javobning birinchi
    blokida turadi. call_id — xizmatning o'z chaqiruv raqami (Gemini functionCall.id)."""

    __slots__ = ("type", "text", "id", "name", "input", "citations", "native", "call_id")

    def __init__(self, type: str, *, text: str = "", id: str = "", name: str = "", input: dict | None = None,
                 citations: list[dict] | None = None, call_id: str | None = None) -> None:
        self.type = type
        self.text = text
        self.id = id
        self.name = name
        self.input = input if input is not None else {}
        self.citations = citations or []
        self.native: tuple[str, list[dict]] | None = None
        self.call_id = call_id

    def to_anthropic(self) -> dict:
        """Claude'ga (yoki boshqa xizmatga) qaytariladigan toza ko'rinish — manbalar va native qismlarsiz."""
        if self.type == "tool_use":
            return {"type": "tool_use", "id": self.id, "name": self.name, "input": self.input}
        return {"type": "text", "text": self.text}

    def __repr__(self) -> str:
        body = f"{self.name}({self.input})" if self.type == "tool_use" else repr(self.text[:60])
        return f"<Block {self.type} {body}>"


@dataclass
class Request:
    """Botning so'rovi (Claude Messages ko'rinishida). effort: low | medium | high | xhigh | max; None — standart."""

    messages: list[dict]
    system: str | None = None
    tools: Sequence[dict] = ()
    effort: str | None = None
    web_search: bool = False
    max_tokens: int = 4096
    search_max_uses: int = 5
    location: dict | None = None  # qidiruv uchun: {"city": …, "country": …, "timezone": …}


@dataclass
class Reply:
    """Xizmat javobi — Claude Message ko'rinishida (content, stop_reason, usage, stop_details)."""

    content: list[Block]
    stop_reason: str
    usage: dict[str, Any]
    model: str  # so'ralgan model nomi (narx va nom shu bo'yicha)
    stop_details: dict[str, Any] | None = None
    degraded: tuple[str, ...] = ()  # xizmat rad etgani uchun olib tashlangan imkoniyatlar: «search», «pdf» …
    served: str = ""  # xizmat qaytargan aniq model nomi (masalan, sanasi bilan)


class Sink:
    """Oqim hodisalari (bot/claude.py javobni jonli ko'rsatadi). Standart holatda hech narsa qilmaydi."""

    async def start(self, model: str) -> None:
        """Yangi urinish boshlandi (boshqa model yoki sozlamasiz qayta) — avval ko'rsatilgan qism bekor."""

    async def thinking(self) -> None: ...

    async def search(self, query: str | None) -> None: ...

    async def block(self, kind: str) -> None:
        """Yangi blok boshlandi: «text» yoki «tool_use»."""

    async def text(self, piece: str) -> None: ...


# ------------------------------------------------------------------ umumiy yordamchilar
def new_id() -> str:
    return "toolu_" + uuid.uuid4().hex[:20]


def view(block: Any) -> dict:
    """Blokning lug'at ko'rinishi: oddiy lug'at, Block yoki Anthropic SDK obyekti (tarixdagi Claude javobi)."""
    if isinstance(block, dict):
        return block
    if isinstance(block, Block):
        return block.to_anthropic()
    dump = getattr(block, "model_dump", None)
    if callable(dump):
        try:
            data = dump(exclude_none=True)
        except TypeError:
            data = dump()
        if isinstance(data, dict):
            return data
    return {"type": getattr(block, "type", None), "text": getattr(block, "text", None)}


def _native(blocks: Sequence[Any], kind: str) -> list[dict] | None:
    for block in blocks:
        native = getattr(block, "native", None) if isinstance(block, Block) else None
        if native is not None and native[0] == kind:
            return native[1]
    return None


def _result_text(content: Any) -> str:
    """tool_result mazmuni: matn yoki bloklar ro'yxati (faqat matnlari)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(view(b).get("text") or "") for b in content if view(b).get("type") == "text")
    return "" if content is None else str(content)


def _loads(raw: bytes | str) -> Any:
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _parse_args(raw: Any) -> dict | None:
    """Vosita argumentlari (JSON satr yoki lug'at); buzuq bo'lsa — None."""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    data = _loads(raw)
    return data if isinstance(data, dict) else None


def _retry_after(headers: Any) -> float | None:
    try:
        value = headers.get("retry-after") if headers is not None else None
        return max(0.0, min(float(value), 3600.0)) if value is not None else None
    except (TypeError, ValueError):
        return None


def _too_long(low: str) -> bool:
    return any(word in low for word in _TOO_LONG)


def _has_pdf(req: Request) -> bool:
    for message in req.messages:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            data = view(block)
            source = data.get("source") if data.get("type") == "document" else None
            if isinstance(source, dict) and source.get("type") == "base64":
                return True
    return False


def _pdf_text(data_b64: Any, title: str) -> str:
    """PDF'ni xizmat qabul qilmasa — matnini ko'chirib beramiz (skaner bo'lsa matn chiqmaydi)."""
    try:
        from . import pdfs  # noqa: PLC0415 — pypdf ixtiyoriy kutubxona

        text = pdfs.text(base64.b64decode(str(data_b64 or ""), validate=False)).strip()
    except Exception as exc:  # noqa: BLE001 — o'qib bo'lmasa ham so'rov ketsin
        log.warning("PDF matnini ko'chirib bo'lmadi (%s): %s", title, type(exc).__name__)
        text = ""
    if not text:
        return f"[PDF «{title}»: matnini o'qib bo'lmadi — fayl skanerlangan bo'lishi mumkin]"
    if len(text) > DOCUMENT_TEXT_LIMIT:
        text = text[:DOCUMENT_TEXT_LIMIT] + "\n[… hujjat juda uzun — boshi olindi]"
    return f"[PDF «{title}» matni]\n{text}"


def _document_text(data: dict) -> str | None:
    """Matnli hujjat bloki (Word / Excel / havola matni) — sarlavhasi bilan oddiy matn; boshqa turi — None."""
    source = data.get("source") if isinstance(data.get("source"), dict) else {}
    title = str(data.get("title") or "hujjat")
    if source.get("type") == "text":
        return f"[Hujjat: {title}]\n{source.get('data') or ''}"
    if source.get("type") == "content":
        return f"[Hujjat: {title}]\n{_result_text(source.get('content'))}"
    return None


def _usage(*, prompt: int, cached: int, output: int, thinking: int, searches: int) -> dict[str, Any]:
    """Sarf — Claude usage ko'rinishida (bot/models.py: usage_numbers shu maydonlarni o'qiydi)."""
    return {
        "input_tokens": max(prompt - cached, 0),
        "output_tokens": output,
        "cache_read_input_tokens": cached,
        "cache_creation_input_tokens": 0,
        "output_tokens_details": {"thinking_tokens": thinking},
        "server_tool_use": {"web_search_requests": searches},
    }


def _int(value: Any) -> int:
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _links(node: Any, into: dict[str, str], depth: int = 0) -> None:
    """Ichma-ich javobdan havolalarni yig'adi: {"uri" | "url": "https://…", "title": …} ko'rinishidagi obyektlar."""
    if depth > 6 or len(into) >= 20:
        return
    if isinstance(node, dict):
        url = node.get("uri") or node.get("url")
        if isinstance(url, str) and url.startswith(("http://", "https://")) and url not in into:
            into[url] = str(node.get("title") or url)
        for value in node.values():
            if isinstance(value, (dict, list)):
                _links(value, into, depth + 1)
    elif isinstance(node, list):
        for value in node[:50]:
            _links(value, into, depth + 1)


# ------------------------------------------------------------------ asos
class Adapter:
    """Bitta xizmat va bitta kalit. models — (arzon, o'rta, kuchli): Claude modeli darajasiga mos model tanlanadi."""

    kind = ""
    title = ""
    BASE = ""
    EXTRAS: tuple[str, ...] = ()  # xizmat rad etsa olib tashlanadigan imkoniyatlar
    SOFT: tuple[str, ...] = ()  # sababi noma'lum 400 da birinchi navbatda olib tashlanadiganlar

    def __init__(self, key: str, models: Sequence[str], *, base_url: str | None = None, transport: Any = None,
                 timeout: float = TIMEOUT, stream: bool = True, clock: Callable[[], float] = time.monotonic) -> None:
        self.key = key.strip()
        self.models = tuple(m.strip().removeprefix("models/") for m in models if m and m.strip()) or ("",)
        self.base = (base_url or self.BASE).rstrip("/")
        self.stream = stream
        self.retries = len(RETRY_DELAYS)
        self._clock = clock
        self._sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
        self._http = httpx2.AsyncClient(transport=transport, timeout=httpx2.Timeout(timeout, connect=20.0))
        self._bad: dict[str, float] = {}  # model → qachongacha sinalmaydi
        self._lean: dict[str, tuple[frozenset[str], float]] = {}  # model → (yuborilmaydigan imkoniyatlar, qachongacha)

    async def close(self) -> None:
        await self._http.aclose()

    # --- model tanlash
    def model_for(self, tier: int) -> str:
        return self.models[min(max(tier, 0), len(self.models) - 1)]

    def candidates(self, tier: int) -> list[str]:
        """Shu darajadagi model, keyin arzonroqlari, keyin kuchliroqlari; yaqinda topilmaganlari — oxirida."""
        top = len(self.models) - 1
        tier = min(max(tier, 0), top)
        order = [tier, *range(tier - 1, -1, -1), *range(tier + 1, top + 1)]
        names = list(dict.fromkeys(self.models[i] for i in order))
        now = self._clock()
        good = [name for name in names if self._bad.get(name, 0.0) <= now]
        return good + [name for name in names if name not in good]

    # --- asosiy chaqiruv
    async def generate(self, req: Request, tier: int = 1, sink: Sink | None = None, *, stream: bool | None = None,
                       model: str | None = None) -> Reply:
        """Javob oladi. model berilsa — faqat shu model (kalit sinovi), aks holda darajaga mos model va zaxiralari."""
        sink = sink or Sink()
        stream = self.stream if stream is None else stream
        failure: ProviderError | None = None
        for name in ([model] if model else self.candidates(tier)):
            try:
                reply = await self._generate_model(req, name, sink, stream)
            except ProviderError as exc:
                if exc.reason != "model":
                    raise
                log.warning("%s: %s modeli ishlamadi (%s) — boshqasi sinaladi", self.title, name, exc.message[:160])
                self._bad[name] = self._clock() + BAD_MODEL_TTL
                failure = exc
                continue
            self._bad.pop(name, None)
            return reply
        assert failure is not None
        raise failure

    async def ping(self, tier: int = 0, model: str | None = None) -> Reply:
        """Kalit sinovi: eng arzon model bilan bitta qisqa so'rov."""
        req = Request(messages=[{"role": "user", "content": "Salom! Bitta so'z bilan javob ber."}], effort="low",
                      max_tokens=MIN_OUTPUT_TOKENS)
        return await self.generate(req, tier, stream=False, model=model)

    async def _generate_model(self, req: Request, model: str, sink: Sink, stream: bool) -> Reply:
        now = self._clock()
        skipped, until = self._lean.get(model, (frozenset(), 0.0))
        if until <= now:
            skipped = frozenset()
        extras = set(self.EXTRAS) - skipped
        drops: list[tuple[set[str], bool]] = []  # (olib tashlangan sozlamalar, taxminan olinganmi)
        blind = 0
        while True:
            try:
                reply = await self._once(req, model, frozenset(extras), sink, stream and "stream" in extras)
            except ProviderError as exc:
                if exc.reason != "request":
                    raise
                guess = self._culprit(exc, extras, req)
                guessed = guess is None
                while guess is None and blind < 2:  # sababi noma'lum: avval ixtiyoriy sozlamalar, keyin qidiruv va PDF
                    blind += 1
                    guess = self._blind(blind, extras, req) or None
                guess = (guess or set()) & extras
                if not guess:
                    raise
                log.warning("%s (%s) so'rovni rad etdi: %s — %s olib tashlanib qayta urinilmoqda",
                            self.title, model, exc.message[:200], ", ".join(sorted(guess)))
                extras -= guess
                drops.append((guess, guessed))
                continue
            # Eslab qolinadi: xizmat aniq ko'rsatgan sozlamalar va — faqat oxirgi qadam bo'lsa — taxminan olingani.
            # Taxmindan keyin yana xato chiqqan bo'lsa, u taxmin aybdor emas edi: keyingi so'rovda qayta yuboriladi
            proven = {name for index, (names, guessed) in enumerate(drops) if not guessed or index == len(drops) - 1
                      for name in names}
            if proven:
                self._lean[model] = (skipped | frozenset(proven), now + LEAN_TTL)
            lost = [name for name in ("search", "pdf") if name not in extras
                    and ((name == "search" and req.web_search) or (name == "pdf" and _has_pdf(req)))]
            reply.degraded = tuple(lost)
            return reply

    def _blind(self, step: int, extras: set[str], req: Request) -> set[str]:
        if step == 1:
            return set(self.SOFT) & extras
        hard = ({"search"} if req.web_search else set()) | ({"pdf"} if _has_pdf(req) else set())
        return hard & extras

    async def _once(self, req: Request, model: str, extras: frozenset[str], sink: Sink, stream: bool) -> Reply:
        if "pdf" not in extras and _has_pdf(req):  # PDF matnini ko'chirish og'ir ish — alohida oqimda
            payload = await asyncio.to_thread(self._payload, req, model, extras, stream)
        else:
            payload = self._payload(req, model, extras, stream)
        url = self._url(model, stream)
        attempt = 0
        while True:
            assembler = self._assembler(model, sink)
            await sink.start(model)
            await sink.thinking()
            try:
                await self._exchange(url, payload, assembler.feed)
                return assembler.finish()
            except ProviderError as exc:
                delay = self._retry_delay(exc, attempt)
                if delay is None:
                    raise
                attempt += 1
                log.warning("%s (%s): %s — %.1f s dan keyin qayta urinish (%s/%s)",
                            self.title, model, exc.message[:160], delay, attempt, self.retries)
                await self._sleep(delay)

    def _retry_delay(self, exc: ProviderError, attempt: int) -> float | None:
        """Vaqtinchalik xatoda kutish (soniya); qayta urinish foydasiz bo'lsa — None."""
        if attempt >= self.retries or exc.code == "timeout":
            return None
        if exc.reason in ("busy", "network"):
            return RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
        if exc.reason == "rate" and exc.retry_after is not None and exc.retry_after <= 10:
            return exc.retry_after + 0.5
        return None

    async def _exchange(self, url: str, payload: dict, feed: Callable[[dict], Awaitable[None]]) -> None:
        """So'rovni yuboradi; javob bo'laklarini (SSE hodisalari yoki bitta JSON) feed'ga uzatadi."""
        try:
            async with self._http.stream("POST", url, json=payload, headers=self._headers()) as res:
                if res.status_code >= 400:
                    raise self._http_error(res.status_code, await res.aread(), res.headers)
                if "text/event-stream" in res.headers.get("content-type", ""):
                    lines: list[str] = []
                    async for line in res.aiter_lines():
                        if line.startswith("data:"):
                            lines.append(line[5:].strip())
                        elif not line.strip() and lines:
                            await self._feed("\n".join(lines), feed)
                            lines = []
                    if lines:
                        await self._feed("\n".join(lines), feed)
                else:
                    await self._feed(await res.aread(), feed)
        except httpx2.TimeoutException as exc:
            raise ProviderError(0, f"{self.title} javob berishga ulgurmadi (vaqt tugadi)", reason="network",
                                code="timeout") from exc
        except httpx2.HTTPError as exc:
            raise ProviderError(0, f"{self.title} bilan aloqa uzildi ({type(exc).__name__})", reason="network") from exc

    @staticmethod
    async def _feed(raw: bytes | str, feed: Callable[[dict], Awaitable[None]]) -> None:
        if isinstance(raw, str) and raw.strip() == "[DONE]":
            return
        data = _loads(raw)
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                await feed(item)

    # --- xizmatga xos qismlar
    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _url(self, model: str, stream: bool) -> str:
        raise NotImplementedError

    def _payload(self, req: Request, model: str, extras: frozenset[str], stream: bool) -> dict:
        raise NotImplementedError

    def _assembler(self, model: str, sink: Sink) -> Any:
        raise NotImplementedError

    def _http_error(self, status: int, raw: bytes, headers: Any) -> ProviderError:
        raise NotImplementedError

    def _culprit(self, exc: ProviderError, extras: set[str], req: Request) -> set[str] | None:
        """Xizmat rad etgan imkoniyat(lar): bo'sh to'plam — qayta urinish foydasiz, None — sababi noma'lum."""
        raise NotImplementedError


# ------------------------------------------------------------------ OpenAI (Responses API)
_OPENAI_POLICY = ("invalid_prompt", "bio_policy", "misalignment_policy_violation", "image_content_policy_violation",
                  "content_policy_violation", "content_filter")


def _openai_reason(status: int, code: str, etype: str, message: str, param: str = "") -> str:
    low, code, etype = message.lower(), code.lower(), etype.lower()
    if ("insufficient_quota" in (code, etype) or "exceeded your current quota" in low or "billing_hard_limit" in code
            or ("billing" in low and status in (400, 402, 403, 429))):
        return "credits"
    if status == 401 or code == "invalid_api_key" or "incorrect api key" in low:
        return "auth"
    if "must be verified" in low and (param == "stream" or "stream" in low):
        return "request"  # tashkilot tasdiqlanmagan: model oqimsiz ishlaydi — oqim olib tashlanib qayta uriniladi
    if (status == 404 or code == "model_not_found" or "must be verified" in low
            or ("model" in low and ("does not exist" in low or "do not have access" in low or "not have access" in low))):
        return "model"
    if status == 403:
        return "denied"
    if status == 429:
        return "rate"
    if status >= 500:
        return "busy"
    if status == 408:
        return "network"
    return "request"


class OpenAIResponses(Adapter):
    """OpenAI — Responses API (holatsiz: store=false, fikrlash shifrlangan ko'rinishda qaytarib beriladi)."""

    kind = "openai"
    title = "OpenAI"
    BASE = OPENAI_BASE
    EXTRAS = ("effort", "state", "search", "location", "calls", "pdf", "tokens", "stream")
    SOFT = ("effort", "state", "location", "calls", "tokens", "stream")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}"}

    def _url(self, model: str, stream: bool) -> str:
        return f"{self.base}/responses"

    def _payload(self, req: Request, model: str, extras: frozenset[str], stream: bool) -> dict:
        body: dict[str, Any] = {"model": model, "input": self._input(req, extras), "store": False}
        if "tokens" in extras:  # rad etilsa yuborilmaydi — modelning o'z chegarasi ishlaydi
            body["max_output_tokens"] = max(int(req.max_tokens or 0), MIN_OUTPUT_TOKENS)
        if req.system:
            body["instructions"] = req.system
        tools: list[dict] = []
        searching = req.web_search and "search" in extras
        if searching:
            tool: dict[str, Any] = {"type": "web_search"}
            location = {k: v for k, v in (req.location or {}).items() if k in ("city", "country", "region", "timezone") and v}
            if location and "location" in extras:
                tool["user_location"] = {"type": "approximate", **location}
            tools.append(tool)
            if "calls" in extras and req.search_max_uses > 0:
                body["max_tool_calls"] = int(req.search_max_uses)
        for spec in req.tools:
            if not isinstance(spec, dict) or not spec.get("name") or "input_schema" not in spec:
                continue  # Claude'ning o'z (server) vositalari bu yerda ishlamaydi
            tools.append({
                "type": "function", "name": spec["name"], "description": str(spec.get("description") or ""),
                "parameters": spec.get("input_schema") or {"type": "object", "properties": {}}, "strict": False,
            })
        if tools:
            body["tools"] = tools
        if req.effort and "effort" in extras:
            body["reasoning"] = {"effort": EFFORTS.get(req.effort, "medium")}
        if "state" in extras:
            body["include"] = ["reasoning.encrypted_content"]
        if stream:
            body["stream"] = True
        return body

    def _input(self, req: Request, extras: frozenset[str]) -> list[dict]:
        items: list[dict] = []
        for message in req.messages:
            role = "assistant" if message.get("role") == "assistant" else "user"
            content = message.get("content")
            if isinstance(content, str):
                if content.strip():
                    items.append({"role": role, "content": content})
                continue
            blocks = list(content or [])
            if role == "assistant":
                native = _native(blocks, self.kind) if "state" in extras else None
                if native is not None:  # shu xizmatning o'z javobi — aynan qaytariladi (fikrlash bilan)
                    items.extend(copy.deepcopy(native))
                    continue
                texts: list[str] = []
                for block in blocks:
                    data = view(block)
                    if data.get("type") == "text" and str(data.get("text") or "").strip():
                        texts.append(str(data["text"]))
                    elif data.get("type") == "tool_use":
                        if texts:
                            items.append({"role": "assistant", "content": "\n\n".join(texts)})
                            texts = []
                        items.append({"type": "function_call", "call_id": str(data.get("id") or ""),
                                      "name": str(data.get("name") or ""),
                                      "arguments": json.dumps(data.get("input") or {}, ensure_ascii=False)})
                if texts:
                    items.append({"role": "assistant", "content": "\n\n".join(texts)})
                continue
            parts: list[dict] = []
            for block in blocks:
                data = view(block)
                kind = data.get("type")
                if kind == "tool_result":
                    if parts:
                        items.append({"role": "user", "content": parts})
                        parts = []
                    output = _result_text(data.get("content"))
                    items.append({"type": "function_call_output", "call_id": str(data.get("tool_use_id") or ""),
                                  "output": output or ("Xato" if data.get("is_error") else "OK")})
                elif kind == "text":
                    if str(data.get("text") or "").strip():
                        parts.append({"type": "input_text", "text": str(data["text"])})
                elif kind == "image":
                    url = self._image_url(data)
                    if url:
                        parts.append({"type": "input_image", "image_url": url})
                elif kind == "document":
                    parts.append(self._document(data, extras))
            if parts:
                items.append({"role": "user", "content": parts})
        return items

    @staticmethod
    def _image_url(data: dict) -> str | None:
        source = data.get("source") if isinstance(data.get("source"), dict) else {}
        if source.get("type") == "base64" and source.get("data"):
            return f"data:{source.get('media_type') or 'image/jpeg'};base64,{source['data']}"
        if source.get("type") == "url" and source.get("url"):
            return str(source["url"])
        return None

    @staticmethod
    def _document(data: dict, extras: frozenset[str]) -> dict:
        source = data.get("source") if isinstance(data.get("source"), dict) else {}
        title = str(data.get("title") or "hujjat")
        if source.get("type") == "base64":
            if "pdf" in extras:
                name = title if title.lower().endswith(".pdf") else f"{title}.pdf"
                return {"type": "input_file", "filename": name,
                        "file_data": f"data:{source.get('media_type') or 'application/pdf'};base64,{source.get('data') or ''}"}
            return {"type": "input_text", "text": _pdf_text(source.get("data"), title)}
        if source.get("type") == "url" and source.get("url"):
            return {"type": "input_file", "file_url": str(source["url"])}
        return {"type": "input_text", "text": _document_text(data) or f"[Hujjat: {title}]"}

    def _assembler(self, model: str, sink: Sink) -> "_OpenAIAssembler":
        return _OpenAIAssembler(self, model, sink)

    def _http_error(self, status: int, raw: bytes, headers: Any) -> ProviderError:
        data = _loads(raw)
        error = data.get("error") if isinstance(data, dict) else None
        return self._error(status, error if isinstance(error, dict) else {"message": raw[:300].decode("utf-8", "replace")},
                           headers)

    def _error(self, status: int, error: dict, headers: Any = None) -> ProviderError:
        message = str(error.get("message") or f"HTTP {status}")
        code, etype = str(error.get("code") or ""), str(error.get("type") or "")
        param = str(error.get("param") or "")
        return ProviderError(status, message, reason=_openai_reason(status, code, etype, message, param),
                             retry_after=_retry_after(headers), param=param, code=code or etype)

    def _culprit(self, exc: ProviderError, extras: set[str], req: Request) -> set[str] | None:
        param, low, code = exc.param.lower(), exc.message.lower(), exc.code.lower()
        if _too_long(low) or code in ("context_length_exceeded", *_OPENAI_POLICY):
            return set()

        def hit(*words: str) -> bool:
            return any(word in param or word in low for word in words)

        if "state" in extras and (param.startswith("include") or hit("encrypted_content", "not persisted", "item with id",
                                                                    "required following item", "required 'reasoning' item")):
            return {"state"}
        if "effort" in extras and (param.startswith("reasoning") or hit("reasoning.effort", "reasoning effort")):
            return {"effort"}
        if "stream" in extras and (param == "stream" or hit("to stream", "streaming")):
            return {"stream"}
        if "tokens" in extras and hit("max_output_tokens", "max output tokens"):
            return {"tokens"}
        if "calls" in extras and hit("max_tool_calls"):
            return {"calls"}
        if "location" in extras and hit("user_location"):
            return {"location"}
        if "search" in extras and req.web_search and hit("web_search", "web search"):
            return {"search", "location", "calls"}
        if "pdf" in extras and _has_pdf(req) and hit("input_file", "file_data", "pdf", "file input"):
            return {"pdf"}
        if "state" in extras and param.startswith("input"):
            return {"state"}
        return None


class _OpenAIAssembler:
    """Responses API oqimi: matn bo'laklari jonli ko'rsatiladi, yakuniy javob — tugallangan `response` obyektidan."""

    def __init__(self, adapter: OpenAIResponses, model: str, sink: Sink) -> None:
        self.adapter, self.model, self.sink = adapter, model, sink
        self.response: dict | None = None
        self.error: dict | None = None
        self._part: tuple[Any, Any] | None = None

    async def feed(self, event: dict) -> None:
        kind = str(event.get("type") or "")
        if kind == "response.output_text.delta":
            part = (event.get("output_index"), event.get("content_index"))
            if part != self._part:
                self._part = part
                await self.sink.block("text")
            await self.sink.text(str(event.get("delta") or ""))
        elif kind == "response.output_item.added":
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if item.get("type") == "web_search_call":
                await self.sink.search(None)
            elif item.get("type") == "function_call":
                await self.sink.block("tool_use")
            elif item.get("type") == "reasoning":
                await self.sink.thinking()
        elif kind == "response.output_item.done":
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if item.get("type") == "web_search_call":
                query = _search_query(item)
                if query:
                    await self.sink.search(query)
        elif kind in ("response.completed", "response.incomplete", "response.failed"):
            if isinstance(event.get("response"), dict):
                self.response = event["response"]
        elif kind == "error":
            self.error = event.get("error") if isinstance(event.get("error"), dict) else event
        elif not kind and event.get("object") == "response":  # oqimsiz javob — obyektning o'zi
            self.response = event
        elif not kind and isinstance(event.get("error"), dict):
            self.error = event["error"]

    def finish(self) -> Reply:
        if self.response is None:
            if self.error is not None:
                raise self.adapter._error(_openai_event_status(self.error), self.error)
            raise ProviderError(0, "OpenAI javobi tugallanmay uzildi", reason="network")
        return parse_openai(self.adapter, self.response, self.model)


def _search_query(item: dict) -> str | None:
    action = item.get("action") if isinstance(item.get("action"), dict) else {}
    query = action.get("query")
    if not query and isinstance(action.get("queries"), list) and action["queries"]:
        query = action["queries"][0]
    return str(query) if query else None


def _openai_event_status(error: dict) -> int:
    code = str(error.get("code") or error.get("type") or "").lower()
    if "rate_limit" in code or "insufficient_quota" in code:
        return 429
    if code in _OPENAI_POLICY or "invalid" in code:
        return 400
    return 500


def parse_openai(adapter: OpenAIResponses, data: dict, model: str) -> Reply:
    """Tugallangan Responses obyektini Claude ko'rinishidagi javobga aylantiradi."""
    status = str(data.get("status") or "")
    failure = data.get("error") if isinstance(data.get("error"), dict) else None
    details: dict[str, Any] | None = None
    if failure is not None or status == "failed":
        failure = failure or {"message": "OpenAI javob tayyorlay olmadi"}
        code = str(failure.get("code") or "").lower()
        if code not in _OPENAI_POLICY:
            raise adapter._error(_openai_event_status(failure), failure)
        details = {"category": None, "explanation": scrub(str(failure.get("message") or ""))[:400] or None}
    blocks: list[Block] = []
    searches, broken, refusal = 0, False, None
    for item in data.get("output") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "message":
            for part in item.get("content") or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "output_text":
                    text = str(part.get("text") or "")
                    cites = [
                        {"type": "web_search_result_location", "url": str(a["url"]), "title": str(a.get("title") or a["url"])}
                        for a in part.get("annotations") or []
                        if isinstance(a, dict) and a.get("type") == "url_citation" and a.get("url")
                    ]
                    if text.strip() or cites:
                        blocks.append(Block("text", text=text, citations=cites))
                elif part.get("type") == "refusal":
                    refusal = str(part.get("refusal") or "")
        elif kind == "function_call":
            args = _parse_args(item.get("arguments"))
            if args is None:  # chegaraga yetib argumentlar chala qolgan
                broken = True
                continue
            blocks.append(Block("tool_use", id=str(item.get("call_id") or item.get("id") or new_id()),
                                name=str(item.get("name") or ""), input=args))
        elif kind == "web_search_call":
            action = item.get("action") if isinstance(item.get("action"), dict) else {}
            if str(action.get("type") or "search") == "search":
                searches += 1
    incomplete = str((data.get("incomplete_details") or {}).get("reason") or "") if status == "incomplete" else ""
    has_text = any(b.type == "text" and b.text.strip() for b in blocks)
    if details is not None:
        stop = "refusal"
    elif refusal is not None and not has_text:
        stop, details = "refusal", {"category": None, "explanation": refusal[:400] or None}
    elif incomplete == "content_filter":
        stop, details = "refusal", {"category": None, "explanation": None}
    elif any(b.type == "tool_use" for b in blocks) and not broken:
        stop = "tool_use"
    elif incomplete or broken:
        stop = "max_tokens"
        blocks = [b for b in blocks if b.type == "text"]  # chala chaqiruvlar bajarilmaydi
    else:
        stop = "end_turn"
    if blocks and stop == "tool_use":
        blocks[0].native = (adapter.kind, [item for item in data.get("output") or [] if isinstance(item, dict)])
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return Reply(
        content=blocks, stop_reason=stop, model=model, stop_details=details, served=str(data.get("model") or model),
        usage=_usage(prompt=_int(usage.get("input_tokens")),
                     cached=_int((usage.get("input_tokens_details") or {}).get("cached_tokens")),
                     output=_int(usage.get("output_tokens")),
                     thinking=_int((usage.get("output_tokens_details") or {}).get("reasoning_tokens")),
                     searches=searches),
    )


# ------------------------------------------------------------------ Google Gemini (generateContent)
_GEMINI_SCHEMA_KEYS = ("type", "description", "properties", "required", "items", "enum", "nullable", "anyOf",
                       "minItems", "maxItems", "minimum", "maximum")
_GEMINI_BLOCKED = ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "LANGUAGE",
                   "IMAGE_PROHIBITED_CONTENT", "IMAGE_RECITATION")
_GEMINI_BROKEN = ("MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL", "TOO_MANY_TOOL_CALLS", "MISSING_THOUGHT_SIGNATURE",
                  "MALFORMED_RESPONSE", "NO_IMAGE")


def gemini_schema(schema: Any) -> Any:
    """JSON Schema → Gemini qabul qiladigan qism (OpenAPI'ning bir qismi): ortiqcha kalitlar olib tashlanadi,
    «type»: ["string", "number", "null"] kabi ro'yxat bitta turga keltiriladi (matn bo'lsa — matn: son ham satr bo'lib
    kelaveradi, bot uni o'zi songa aylantiradi) va nullable qo'yiladi."""
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    kind = schema.get("type")
    if isinstance(kind, list):
        kinds = [k for k in kind if k != "null"]
        if "null" in kind:
            out["nullable"] = True
        kind = "string" if "string" in kinds or not kinds else kinds[0]
    for name, value in schema.items():
        if name not in _GEMINI_SCHEMA_KEYS or name == "type":
            continue
        if name == "properties" and isinstance(value, dict):
            out[name] = {key: gemini_schema(sub) for key, sub in value.items()}
        elif name == "items":
            out[name] = gemini_schema(value)
        elif name == "anyOf" and isinstance(value, list):
            out[name] = [gemini_schema(sub) for sub in value]
        elif name == "enum" and isinstance(value, list):
            out[name] = [str(item) for item in value]
        else:
            out[name] = value
    if isinstance(kind, str):
        out = {"type": kind, **out}
    return out


def _gemini_reason(status: int, state: str, message: str, details: Any) -> tuple[str, float | None]:
    low, state = message.lower(), state.upper()
    retry: float | None = None
    quota_ids: list[str] = []
    for detail in details if isinstance(details, list) else []:
        if not isinstance(detail, dict):
            continue
        delay = detail.get("retryDelay")
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                retry = max(0.0, min(float(delay[:-1]), 3600.0))
            except ValueError:
                pass
        for violation in detail.get("violations") or []:
            if isinstance(violation, dict):
                quota_ids.append(str(violation.get("quotaId") or "") + " " + str(violation.get("quotaMetric") or ""))
        if str(detail.get("reason") or "").upper() == "API_KEY_INVALID":
            return "auth", None
    if status == 401 or "api key not valid" in low or "api key expired" in low or "reported as leaked" in low:
        return "auth", None
    if (status == 404 or state == "NOT_FOUND" or "is not found for api version" in low
            or "is not supported for generatecontent" in low):
        return "model", None
    if status == 429 or state == "RESOURCE_EXHAUSTED":
        compact = low.replace(" ", "")
        quota = " ".join(quota_ids).lower()
        if "limit:0" in compact:  # bepul tarifda bu model yopiq — boshqa model sinaladi
            return "model", None
        if "prepay" in low or "credit" in low or "spending cap" in low or "spend cap" in low:
            return "credits", None
        if "perday" in quota or "perday" in compact or "per day" in low:
            return "limit", None
        return "rate", retry
    if status == 403 or state == "PERMISSION_DENIED" or state == "FAILED_PRECONDITION" or "location is not supported" in low:
        return "denied", None
    if status >= 500 or state in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED"):
        return "busy", retry
    return "request", None


class GeminiNative(Adapter):
    """Google Gemini — generateContent / streamGenerateContent (v1beta)."""

    kind = "gemini"
    title = "Gemini"
    BASE = GEMINI_BASE
    EXTRAS = ("effort", "state", "search", "circulate", "pdf", "tokens", "stream")
    SOFT = ("effort", "state", "circulate", "tokens", "stream")

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self.key}

    def _url(self, model: str, stream: bool) -> str:
        action = "streamGenerateContent?alt=sse" if stream else "generateContent"
        return f"{self.base}/models/{quote(model, safe='')}:{action}"

    def _payload(self, req: Request, model: str, extras: frozenset[str], stream: bool) -> dict:
        body: dict[str, Any] = {"contents": self._contents(req, extras)}
        if not body["contents"]:
            raise ProviderError(400, "So'rov bo'sh", reason="request")
        if req.system:
            body["systemInstruction"] = {"parts": [{"text": req.system}]}
        declarations = []
        for spec in req.tools:
            if not isinstance(spec, dict) or not spec.get("name") or "input_schema" not in spec:
                continue
            declaration: dict[str, Any] = {"name": spec["name"], "description": str(spec.get("description") or "")}
            schema = gemini_schema(spec.get("input_schema") or {})
            if isinstance(schema, dict) and schema.get("properties"):  # bo'sh obyekt sxemasi qabul qilinmaydi
                declaration["parameters"] = schema
            declarations.append(declaration)
        searching = req.web_search and "search" in extras
        tools: list[dict] = []
        if searching:
            tools.append({"googleSearch": {}})
        if declarations:
            tools.append({"functionDeclarations": declarations})
        if tools:
            body["tools"] = tools
        if searching and declarations and "circulate" in extras:
            # Qidiruv va bot vositalari birga (Gemini 3+): xizmat qidiruv qadamlarini ham qaytaradi — ular keyingi
            # so'rovga aynan qaytariladi (native)
            body["toolConfig"] = {"includeServerSideToolInvocations": True}
        config: dict[str, Any] = {}
        if "tokens" in extras:  # rad etilsa yuborilmaydi — modelning o'z chegarasi ishlaydi
            config["maxOutputTokens"] = min(max(int(req.max_tokens or 0), MIN_OUTPUT_TOKENS), GEMINI_MAX_OUTPUT)
        if "effort" in extras:
            config["thinkingConfig"] = {"thinkingLevel": EFFORTS.get(req.effort or "medium", "medium")}
        if config:
            body["generationConfig"] = config
        return body

    def _contents(self, req: Request, extras: frozenset[str]) -> list[dict]:
        contents: list[dict] = []
        calls: dict[str, tuple[str, str | None]] = {}  # tool_use id → (funksiya nomi, Gemini'ning o'z chaqiruv raqami)

        def push(role: str, parts: list[dict]) -> None:
            if not parts:
                return
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].extend(parts)
            else:
                contents.append({"role": role, "parts": parts})

        for message in req.messages:
            role = "model" if message.get("role") == "assistant" else "user"
            content = message.get("content")
            if isinstance(content, str):
                if content.strip():
                    push(role, [{"text": content}])
                continue
            blocks = list(content or [])
            if role == "model":
                native = _native(blocks, self.kind) if "state" in extras else None
                for block in blocks:
                    data = view(block)
                    if data.get("type") == "tool_use":
                        own = getattr(block, "call_id", None) if native is not None else None
                        calls[str(data.get("id") or "")] = (str(data.get("name") or ""), own)
                if native is not None:  # shu xizmatning o'z javobi — imzolari bilan aynan qaytariladi
                    push("model", copy.deepcopy(native))
                    continue
                parts: list[dict] = []
                signed = False
                for block in blocks:
                    data = view(block)
                    if data.get("type") == "text" and str(data.get("text") or "").strip():
                        parts.append({"text": str(data["text"])})
                    elif data.get("type") == "tool_use":
                        part: dict[str, Any] = {"functionCall": {"name": str(data.get("name") or ""),
                                                                 "args": data.get("input") or {}}}
                        if not signed:  # qadamdagi birinchi chaqiruv imzoli bo'lishi shart
                            part["thoughtSignature"] = SKIP_SIGNATURE
                            signed = True
                        parts.append(part)
                push("model", parts)
                continue
            parts = []
            for block in blocks:
                data = view(block)
                kind = data.get("type")
                if kind == "tool_result":
                    name, own = calls.get(str(data.get("tool_use_id") or ""), ("tool", None))
                    text = _result_text(data.get("content"))
                    response: dict[str, Any] = {"name": name, "response": {"error": text or "Xato"} if data.get("is_error")
                                                else {"result": text or "OK"}}
                    if own:
                        response["id"] = own
                    parts.append({"functionResponse": response})
                elif kind == "text":
                    if str(data.get("text") or "").strip():
                        parts.append({"text": str(data["text"])})
                elif kind == "image":
                    source = data.get("source") if isinstance(data.get("source"), dict) else {}
                    if source.get("type") == "base64" and source.get("data"):
                        parts.append({"inlineData": {"mimeType": source.get("media_type") or "image/jpeg",
                                                     "data": source["data"]}})
                elif kind == "document":
                    parts.append(self._document(data, extras))
            push("user", parts)
        return contents

    @staticmethod
    def _document(data: dict, extras: frozenset[str]) -> dict:
        source = data.get("source") if isinstance(data.get("source"), dict) else {}
        title = str(data.get("title") or "hujjat")
        if source.get("type") == "base64":
            if "pdf" in extras:
                return {"inlineData": {"mimeType": source.get("media_type") or "application/pdf",
                                       "data": source.get("data") or ""}}
            return {"text": _pdf_text(source.get("data"), title)}
        return {"text": _document_text(data) or f"[Hujjat: {title}]"}

    def _assembler(self, model: str, sink: Sink) -> "_GeminiAssembler":
        return _GeminiAssembler(self, model, sink)

    def _http_error(self, status: int, raw: bytes, headers: Any) -> ProviderError:
        data = _loads(raw)
        if isinstance(data, list):
            data = data[0] if data else None
        error = data.get("error") if isinstance(data, dict) else None
        return self._error(status, error if isinstance(error, dict) else {"message": raw[:300].decode("utf-8", "replace")},
                           headers)

    def _error(self, status: int, error: dict, headers: Any = None) -> ProviderError:
        status = status or _int(error.get("code")) or 500
        message = str(error.get("message") or f"HTTP {status}")
        reason, retry = _gemini_reason(status, str(error.get("status") or ""), message, error.get("details"))
        return ProviderError(status, message, reason=reason, retry_after=retry if retry is not None else _retry_after(headers),
                             code=str(error.get("status") or ""))

    def _culprit(self, exc: ProviderError, extras: set[str], req: Request) -> set[str] | None:
        low = exc.message.lower()
        if _too_long(low):
            return set()
        compact = low.replace("_", "").replace(" ", "")
        if "tokens" in extras and "maxoutputtokens" in compact:
            return {"tokens"}
        if "effort" in extras and "thinking" in low:
            return {"effort"}
        if "circulate" in extras and ("includeserversidetoolinvocations" in compact or "toolconfig" in compact):
            return {"circulate"}
        if "state" in extras and "signature" in low:
            return {"state"}
        if "search" in extras and req.web_search and any(
                word in compact for word in ("googlesearch", "searchtool", "grounding", "builtintool", "built-intool",
                                             "functioncallingisunsupported", "tooluse", "multipletools")):
            return {"search", "circulate"}
        if "pdf" in extras and _has_pdf(req) and any(word in compact for word in ("inlinedata", "mimetype", "pdf", "document")):
            return {"pdf"}
        return None


class _GeminiAssembler:
    """generateContent javobi (bitta JSON yoki SSE bo'laklari): qismlar tartibi bilan yig'iladi — vositalar siklida
    xizmatga aynan shu ko'rinishda (imzolari bilan) qaytariladi."""

    def __init__(self, adapter: GeminiNative, model: str, sink: Sink) -> None:
        self.adapter, self.model, self.sink = adapter, model, sink
        self.parts: list[dict] = []
        self.finish_reason: str | None = None
        self.finish_message = ""
        self.block_reason: str | None = None
        self.grounding: dict = {}
        self.usage: dict = {}
        self.served = ""
        self.error: dict | None = None
        self._last: str | None = None

    async def feed(self, chunk: dict) -> None:
        if isinstance(chunk.get("error"), dict):
            self.error = chunk["error"]
            return
        if isinstance(chunk.get("usageMetadata"), dict):
            self.usage = chunk["usageMetadata"]
        if chunk.get("modelVersion"):
            self.served = str(chunk["modelVersion"])
        feedback = chunk.get("promptFeedback")
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            self.block_reason = str(feedback["blockReason"])
        candidates = chunk.get("candidates")
        candidate = candidates[0] if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict) else {}
        if candidate.get("finishReason"):
            self.finish_reason = str(candidate["finishReason"])
            self.finish_message = str(candidate.get("finishMessage") or "")
        grounding = candidate.get("groundingMetadata")
        if isinstance(grounding, dict):
            for name, value in grounding.items():  # bo'laklarda qisman kelishi mumkin — bo'sh qiymat eskisini o'chirmaydi
                if value:
                    self.grounding[name] = value
        content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
        for part in content.get("parts") or []:
            if not isinstance(part, dict):
                continue
            self.parts.append(part)
            if part.get("thought"):
                await self.sink.thinking()
            elif isinstance(part.get("functionCall"), dict):
                self._last = "tool_use"
                await self.sink.block("tool_use")
            elif isinstance(part.get("toolCall"), dict):
                args = part["toolCall"].get("args") if isinstance(part["toolCall"].get("args"), dict) else {}
                queries = args.get("queries") if isinstance(args.get("queries"), list) else []
                await self.sink.search(str(queries[0]) if queries else None)
            elif part.get("text"):
                if self._last != "text":
                    self._last = "text"
                    await self.sink.block("text")
                await self.sink.text(str(part["text"]))

    def finish(self) -> Reply:
        if self.error is not None:
            raise self.adapter._error(_int(self.error.get("code")), self.error)
        blocks: list[Block] = []
        searches = 0
        for part in self.parts:
            if part.get("thought"):
                continue
            call = part.get("functionCall")
            if isinstance(call, dict):
                own = str(call.get("id") or "") or None
                args = call.get("args") if isinstance(call.get("args"), dict) else {}
                blocks.append(Block("tool_use", id=own if own and _ID_SAFE.match(own) else new_id(),
                                    name=str(call.get("name") or ""), input=args, call_id=own))
            elif isinstance(part.get("toolCall"), dict):
                args = part["toolCall"].get("args") if isinstance(part["toolCall"].get("args"), dict) else {}
                searches += max(len(args.get("queries") or []), 1) if "SEARCH" in str(part["toolCall"].get("toolType") or "SEARCH") else 0
            elif part.get("text"):
                if blocks and blocks[-1].type == "text":
                    blocks[-1].text += str(part["text"])
                else:
                    blocks.append(Block("text", text=str(part["text"])))
        queries = self.grounding.get("webSearchQueries")
        if isinstance(queries, list):
            searches = max(searches, len([q for q in queries if q]))
        cites = []
        for chunk in self.grounding.get("groundingChunks") or []:
            web = chunk.get("web") if isinstance(chunk, dict) and isinstance(chunk.get("web"), dict) else None
            if web and web.get("uri"):
                cites.append({"type": "web_search_result_location", "url": str(web["uri"]),
                              "title": str(web.get("title") or web["uri"])})
        if not cites:  # qidiruv qadamlari javob ichida kelgan bo'lsa (toolResponse) — manbalar o'sha yerdan
            found: dict[str, str] = {}
            for part in self.parts:
                if isinstance(part.get("toolResponse"), dict):
                    _links(part["toolResponse"].get("response"), found)
            cites = [{"type": "web_search_result_location", "url": url, "title": title} for url, title in found.items()]
        texts = [b for b in blocks if b.type == "text"]
        if cites and texts:
            texts[-1].citations = cites
        reason = (self.finish_reason or "").upper()
        details: dict[str, Any] | None = None
        has_calls = any(b.type == "tool_use" for b in blocks)
        if self.block_reason and not blocks:
            stop, details = "refusal", {"category": None, "explanation": f"Gemini so'rovni blokladi ({self.block_reason})"}
        elif reason in _GEMINI_BLOCKED and not has_calls:
            stop, details = "refusal", {"category": None, "explanation": self.finish_message[:400] or f"Gemini: {reason}"}
        elif reason in _GEMINI_BROKEN:
            raise ProviderError(502, f"Gemini javobni tugata olmadi ({reason}) {self.finish_message}".strip(), reason="busy")
        elif has_calls:
            stop = "tool_use"
        elif reason == "MAX_TOKENS":
            stop = "max_tokens"
        elif not reason and not blocks:
            raise ProviderError(0, "Gemini javobi tugallanmay uzildi", reason="network")
        else:
            stop = "end_turn"
        if blocks and stop == "tool_use":
            blocks[0].native = (self.adapter.kind, self.parts)
        return Reply(
            content=blocks, stop_reason=stop, model=self.model, stop_details=details, served=self.served or self.model,
            usage=_usage(prompt=_int(self.usage.get("promptTokenCount")) + _int(self.usage.get("toolUsePromptTokenCount")),
                         cached=_int(self.usage.get("cachedContentTokenCount")),
                         output=_int(self.usage.get("candidatesTokenCount")) + _int(self.usage.get("thoughtsTokenCount")),
                         thinking=_int(self.usage.get("thoughtsTokenCount")), searches=searches),
        )


ADAPTERS: dict[str, type[Adapter]] = {"openai": OpenAIResponses, "gemini": GeminiNative}
