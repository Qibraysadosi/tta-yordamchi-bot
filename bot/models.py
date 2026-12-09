"""Claude modellari va ularning narxlari; zaxira xizmatlar (OpenAI, Gemini — v1.22) modellari ham shu yerda.

Narxlar ($ / 1M token) rasmiy sahifalardan olingan. Claude (2026-11-15; Fable 5.2 — 2026-11-09 da chiqqan):
https://platform.claude.com/docs/en/about-claude/pricing
OpenAI va Gemini (2026-12-09): developers.openai.com/api/docs/pricing, ai.google.dev/gemini-api/docs/pricing
Narx o'zgarsa, faqat shu faylni yangilang.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Rates:
    input: float
    output: float
    cache_write_5m: float
    cache_write_1h: float
    cache_read: float


@dataclass(frozen=True)
class ModelSpec:
    id: str
    label: str
    note: str
    rates: Rates
    # Haiku 5.5 da 100 000 tokendan uzun promptlar qimmatroq narxda hisoblanadi
    long_prompt_threshold: int | None = None
    long_rates: Rates | None = None
    search_usd: float | None = None  # bitta internet qidiruvi narxi (None — WEB_SEARCH_USD)

    def rates_for(self, prompt_tokens: int) -> Rates:
        if (
            self.long_rates is not None
            and self.long_prompt_threshold is not None
            and prompt_tokens > self.long_prompt_threshold
        ):
            return self.long_rates
        return self.rates


MODELS: dict[str, ModelSpec] = {
    spec.id: spec
    for spec in (
        ModelSpec("claude-fable-5-2", "Fable 5.2", "eng kuchli, sekinroq", Rates(8, 40, 10, 16, 0.20)),
        ModelSpec("claude-fable-5-1", "Fable 5.1", "oldingi Fable, qimmatroq", Rates(10, 50, 12.5, 20, 0.25)),
        ModelSpec("claude-opus-5-5", "Opus 5.5", "kuchli, o'rtacha tezlik", Rates(4, 20, 5, 8, 0.20)),
        ModelSpec("claude-sonnet-5-5", "Sonnet 5.5", "tez va arzonroq", Rates(2, 10, 2.5, 4, 0.10)),
        ModelSpec(
            "claude-haiku-5-5",
            "Haiku 5.5",
            "eng tez va arzon",
            Rates(0.10, 0.50, 0.125, 0.20, 0.01),
            long_prompt_threshold=100_000,
            long_rates=Rates(0.50, 2.50, 0.625, 1.0, 0.05),
        ),
        # Zaxira: boshqa model so'rovni rad etsa, javobni shu model beradi
        ModelSpec("claude-opus-4-8", "Opus 4.8", "zaxira model", Rates(5, 25, 6.25, 10, 0.50)),
    )
}



def _external(model_id: str, name: str, note: str, price_in: float, price_out: float, cached: float, *,
              long_after: int | None = None, search_usd: float | None = None) -> ModelSpec:
    """Zaxira xizmat modeli: kesh yozish alohida hisoblanmaydi; OpenAI'da 272K tokendan uzun promptda kirish (va kesh)
    2 baravar, chiqish 1.5 baravar qimmat."""
    long_rates = Rates(price_in * 2, price_out * 1.5, 0, 0, cached * 2) if long_after else None
    return ModelSpec(model_id, name, note, Rates(price_in, price_out, 0, 0, cached),
                     long_prompt_threshold=long_after, long_rates=long_rates, search_usd=search_usd)


OPENAI_SEARCH_USD = 10 / 1000  # web_search: $10 / 1000 chaqiruv
GEMINI_SEARCH_USD = 14 / 1000  # Google Search (Gemini 3 va keyingilari): $14 / 1000 qidiruv so'rovi
# Zaxira xizmatlar modellari (v1.22): /model menyusida ko'rinmaydi — asosiy Claude kaliti ishlamaganda bot o'zi o'tadi.
# Ro'yxatda yo'q model ham ishlayveradi (OPENAI_MODELS / GEMINI_MODELS), faqat narxi 0 deb yoziladi.
EXTERNAL_MODELS: dict[str, ModelSpec] = {
    spec.id: spec
    for spec in (
        _external("gpt-6.2-astra", "GPT-6.2 Astra", "OpenAI: eng kuchli", 8, 40, 0.40, long_after=272_000,
                  search_usd=OPENAI_SEARCH_USD),
        _external("gpt-6.2-sol", "GPT-6.2 Sol", "OpenAI: kundalik ish uchun", 2, 10, 0.10, long_after=272_000,
                  search_usd=OPENAI_SEARCH_USD),
        _external("gpt-6.1-sol", "GPT-6.1 Sol", "OpenAI: oldingi Sol", 2, 10, 0.10, long_after=272_000,
                  search_usd=OPENAI_SEARCH_USD),
        _external("gpt-5.6-sol", "GPT-5.6 Sol", "OpenAI: oldingi avlod, kuchli", 4, 20, 0.40, long_after=272_000,
                  search_usd=OPENAI_SEARCH_USD),
        _external("gpt-5.6-terra", "GPT-5.6 Terra", "OpenAI: oldingi avlod, o'rta", 2, 12, 0.20, long_after=272_000,
                  search_usd=OPENAI_SEARCH_USD),
        _external("gpt-5.6-luna", "GPT-5.6 Luna", "OpenAI: tez va arzon", 0.20, 1.20, 0.02, long_after=272_000,
                  search_usd=OPENAI_SEARCH_USD),
        _external("gpt-5.4-mini", "GPT-5.4 mini", "OpenAI: eski, arzon", 0.75, 4.50, 0.075, search_usd=OPENAI_SEARCH_USD),
        _external("gemini-4-carbon", "Gemini 4 Carbon", "Google: eng kuchli", 4, 20, 0.20, search_usd=GEMINI_SEARCH_USD),
        _external("gemini-4-argon", "Gemini 4 Argon", "Google: kuchli", 4, 20, 0.20, search_usd=GEMINI_SEARCH_USD),
        _external("gemini-4-neon", "Gemini 4 Neon", "Google: o'rta-kuchli", 3, 15, 0.15, search_usd=GEMINI_SEARCH_USD),
        _external("gemini-4-hydrogen", "Gemini 4 Hydrogen", "Google: tez, kundalik ish uchun", 1.50, 7.50, 0.075,
                  search_usd=GEMINI_SEARCH_USD),
        # 2027-01-01 dan keyingi narx (2026-yil oxirigacha kirish narxi ikki baravar arzon edi)
        _external("gemini-3.8-flash", "Gemini 3.8 Flash", "Google: oldingi Flash", 1.50, 7.50, 0.15,
                  search_usd=GEMINI_SEARCH_USD),
        _external("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "Google: eng tez va arzon", 0.30, 2.50, 0.03,
                  search_usd=GEMINI_SEARCH_USD),
    )
}
# Claude modeli darajasiga mos zaxira modellar: (arzon, o'rta, kuchli) — Haiku / Sonnet / Opus va Fable o'rniga
OPENAI_TIERS = ("gpt-5.6-luna", "gpt-6.2-sol", "gpt-6.2-astra")
GEMINI_TIERS = ("gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-4-carbon")

# /model menyusida ko'rinadiganlar
SELECTABLE_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
# Avto: har savol uchun model murakkablikka qarab tanlanadi (sozlama sifatida saqlanadi, API'ga yuborilmaydi)
AUTO_MODEL = "auto"
AUTO_LABEL = "✨ Avto"

WEB_SEARCH_USD = 10 / 1000  # $10 / 1000 qidiruv


def spec_of(model_id: str) -> ModelSpec | None:
    """Claude yoki zaxira xizmat modeli (narx va nom); noma'lum model — None."""
    return MODELS.get(model_id) or EXTERNAL_MODELS.get(model_id)


def tier(model_id: str) -> int:
    """Claude modelining darajasi: 0 — arzon (Haiku), 1 — o'rta (Sonnet), 2 — kuchli (Opus, Fable va boshqalar).
    Zaxira xizmatda shu darajadagi model ishlatiladi (OPENAI_MODELS / GEMINI_MODELS)."""
    low = model_id.lower()
    if "haiku" in low:
        return 0
    if "sonnet" in low:
        return 1
    return 2


def _pretty(model_id: str) -> str:
    """Ro'yxatda yo'q zaxira model nomi: «gpt-6.3-sol» → «GPT-6.3 Sol», «gemini-4-xenon» → «Gemini 4 Xenon»."""
    if model_id.startswith("gpt-"):
        head, _, rest = model_id[4:].partition("-")
        return f"GPT-{head}" + (" " + " ".join(w.capitalize() for w in rest.split("-")) if rest else "")
    if model_id.startswith("gemini-"):
        return "Gemini " + " ".join(w.capitalize() if w.isalpha() else w for w in model_id[7:].split("-"))
    return model_id


def label(model_id: str) -> str:
    if model_id == AUTO_MODEL:
        return AUTO_LABEL
    spec = spec_of(model_id)
    return spec.label if spec else _pretty(model_id)


def _get(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _num(obj: Any, name: str) -> int:
    return int(_get(obj, name) or 0)


def usage_numbers(usage: Any, cache_ttl: str = "5m") -> dict[str, int]:
    """API qaytargan usage obyektidan kerakli sonlarni ajratadi."""
    cache_write = _num(usage, "cache_creation_input_tokens")
    breakdown = _get(usage, "cache_creation")
    if breakdown is not None:
        write_1h = _num(breakdown, "ephemeral_1h_input_tokens")
        write_5m = max(cache_write - write_1h, 0)
    elif cache_ttl == "1h":
        write_1h, write_5m = cache_write, 0
    else:
        write_1h, write_5m = 0, cache_write
    return {
        "input": _num(usage, "input_tokens"),
        "output": _num(usage, "output_tokens"),  # fikrlash tokenlari ham shu ichida
        "thinking": _num(_get(usage, "output_tokens_details"), "thinking_tokens"),
        "cache_write": cache_write,
        "cache_write_5m": write_5m,
        "cache_write_1h": write_1h,
        "cache_read": _num(usage, "cache_read_input_tokens"),
        "searches": _num(_get(usage, "server_tool_use"), "web_search_requests"),
    }


class Usage(dict):
    """Sarf sonlari (usage_numbers ko'rinishidagi lug'at) + javobni haqiqatda bergan model va kalit.

    Zaxira AI javob berganda (v1.22) so'ralgan Claude modeli emas, shu model va kalit usage_log ga yoziladi —
    Database.log_usage shu yerdan oladi, chaqiruvchilar o'zgarmaydi. provider: «» — asosiy Claude kaliti,
    aks holda «openai:…abcd» kabi belgi (bot/providers.py: Provider.tag)."""

    __slots__ = ("model", "provider")

    def __init__(self, numbers: Any = None, *, model: str = "", provider: str = "") -> None:
        super().__init__(numbers or {})
        self.model = model
        self.provider = provider


def cost_usd(model_id: str, numbers: dict[str, int]) -> float:
    """Bitta API so'rovining narxi (USD)."""
    spec = spec_of(model_id)
    if spec is None:
        return 0.0
    prompt_tokens = numbers.get("input", 0) + numbers.get("cache_read", 0) + numbers.get("cache_write", 0)
    r = spec.rates_for(prompt_tokens)
    tokens = (
        numbers.get("input", 0) * r.input
        + numbers.get("output", 0) * r.output
        + numbers.get("cache_write_5m", 0) * r.cache_write_5m
        + numbers.get("cache_write_1h", 0) * r.cache_write_1h
        + numbers.get("cache_read", 0) * r.cache_read
    ) / 1_000_000
    search = WEB_SEARCH_USD if spec.search_usd is None else spec.search_usd
    return tokens + numbers.get("searches", 0) * search
