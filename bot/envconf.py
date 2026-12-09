"""Server sozlamalari (.env) — ko'rish va o'zgartirish (v1.23): Mini App → Admin → Sozlamalar va /sozlama.

Qoidalar:
- `GROUPS` — bot biladigan sozlamalar ro'yxati: nomi, turi, standart qiymati, izohi. Ro'yxatda yo'q nom o'zgartirilmaydi.
- Maxfiy qiymat (kalit, token) hech qachon qaytarilmaydi: faqat «o'rnatilgan …abcd» ko'rinadi, faqat almashtiriladi.
- Yangi qiymat .env ga yozilishidan OLDIN botning o'z tekshiruvidan o'tadi (`config.load_settings(environ=…)`): bot
  ishga tushmaydigan qiymat saqlanmaydi.
- O'zgarish bot qayta ishga tushgach kuchga kiradi (`pending`). Shunda ham ishga tushmasa — `recover()` oldingi .env ni
  tiklaydi (bot ishlab turgan paytdagi nusxa: data/backups/env.good), egasiga sababi yoziladi.
- Qayerdan o'zgartirish mumkin (`scope`): APP — ilova va chat; CHAT — faqat chatdagi /sozlama (ilovada faqat ko'rinadi:
  yangilanish manbai, egalar, API manzillari — ilova sessiyasi o'g'irlansa ham bot kodi va kalitlar chiqib ketmasin);
  SERVER — faqat serverdagi .env (xato qiymat botni yoki ilovani o'chiradi, bot uni o'zi tuzata olmaydi)."""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, MutableMapping

from . import envfile
from .config import (
    ADVICE_EFFORTS,
    BACKUP_DAYS,
    DEFAULT_GITHUB_REPO,
    INCOMPLETE,
    META_API_VERSION,
    OFF_WORDS,
    ConfigError,
    Settings,
    load_settings,
)
from .llm import KEY_SHAPE, detect_kind, mask
from .models import AUTO_MODEL, GEMINI_TIERS, MODELS, OPENAI_TIERS, SELECTABLE_MODELS

if TYPE_CHECKING:
    from .handlers import AppContext

log = logging.getLogger(__name__)

APP, CHAT, SERVER = "app", "chat", "server"
MARKER = "env.json"  # data/update: bot o'zgartirgan sozlamalar hali «sinovdan o'tmagan» (qayta ishga tushmagan)
GOOD = "env.good"  # data/backups: birinchi o'zgarishdan oldingi, ishlab turgan .env nusxasi
CHECK_TIMEOUT = 60.0  # yangi Claude kalitini tekshiruvchi qisqa so'rov
TEXT_LIMIT = 300
TRUE_WORDS = ("1", "true", "yes", "on", "ha", "yoqiq", "yoqilgan")  # bot/config.py: _bool bilan mos
FALSE_WORDS = ("0", "false", "no", "off", "yo'q", "yoq", "o'chiq", "o'chir", "ochir", "o'chirilgan")
RESET_WORDS = ("standart", "default", "reset", "-")  # /sozlama NOM standart — yozilgan qiymatni olib tashlash
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_APOSTROPHES = str.maketrans({char: "'" for char in "’ʻ‘`ʼ"})


class Invalid(ValueError):
    """Qiymat yaroqsiz (matni foydalanuvchiga ko'rsatiladi)."""


@dataclass(frozen=True)
class Field:
    name: str
    title: str
    hint: str = ""
    kind: str = "text"  # text | int | float | bool | choice | models | time | secret | ids
    default: str = ""  # qiymat yozilmagan bo'lsa bot shuni oladi (bot/config.py bilan bir xil — test tekshiradi)
    choices: tuple[tuple[str, str], ...] = ()
    low: float | None = None
    high: float | None = None
    pattern: str = ""  # text: qiymat shu ifodaga to'liq mos kelishi kerak
    example: str = ""
    unit: str = ""
    scope: str = APP
    note: str = ""  # scope APP emas: nega ilovada o'zgartirilmaydi
    needs: tuple[str, ...] = ()  # ilovada shu maydon o'zgarsa, bular ham birga kiritiladi
    required: bool = False  # bo'sh qoldirib bo'lmaydi
    off: bool = False  # time: «off» ham mumkin

    @property
    def secret(self) -> bool:
        return self.kind == "secret"


@dataclass(frozen=True)
class Group:
    id: str
    title: str
    icon: str
    tile: str
    hint: str
    fields: tuple[Field, ...]


@dataclass
class Result:
    ok: bool
    message: str  # oddiy matn (ilova va chat uchun)
    errors: dict[str, str] = field(default_factory=dict)  # sozlama nomi → xato («_» — umumiy)
    warnings: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Note:
    """Bot ishga tushgach egasiga yoziladigan xabar."""
    chat_id: int | None
    text: str


# ---------------------------------------------------------------------- sozlamalar ro'yxati
_ALL_MODELS = tuple((spec.id, spec.label) for spec in MODELS.values())
_SELECTABLE = ((AUTO_MODEL, "Avto"),) + tuple((model, MODELS[model].label) for model in SELECTABLE_MODELS)
_DAYS = tuple((day, day.capitalize()) for day in BACKUP_DAYS) + (("har kuni", "Har kuni"),)
_TIERS = r"[A-Za-z0-9][A-Za-z0-9._:\-]{1,80}(?:\s*,\s*[A-Za-z0-9][A-Za-z0-9._:\-]{1,80}){0,2}"
_ONLY_CHAT = "faqat chatda: /sozlama {name} qiymat"
_CODE_SOURCE = "bot kodi shu manbadan o'rnatiladi — " + _ONLY_CHAT
_KEY_TARGET = "AI kalitlari shu manzilga yuboriladi — " + _ONLY_CHAT

GROUPS: tuple[Group, ...] = (
    Group("models", "AI modellari", "cpu", "model", "qaysi ishga qaysi model", (
        Field("DEFAULT_MODEL", "Standart model", "yangi foydalanuvchi shu model bilan boshlaydi", "choice",
              "claude-opus-5-5", _SELECTABLE),
        Field("AUTO_MODELS", "Avto rejim modellari", "oddiy, o'rta va murakkab savol uchun", "models",
              "claude-haiku-5-5,claude-sonnet-5-5,claude-opus-5-5", _ALL_MODELS),
        Field("QUICK_MODEL", "Tez ishlar modeli", "tasniflash, qisqartirish, tarjima tugmalari", "choice",
              "claude-haiku-5-5", _ALL_MODELS),
        Field("FALLBACK_MODEL", "Rad etilganda", "model javob bermasa shu model javob beradi", "choice",
              "claude-opus-4-8", (("off", "O'chiq"),) + _ALL_MODELS),
        Field("ECONOMY_MODEL", "Tejamkor model", "kredit chegarasidan keyin hamma shu modelda", "choice",
              "claude-haiku-5-5", _ALL_MODELS),
        Field("MAX_TOKENS", "Javob uzunligi chegarasi", "bitta javob uchun (fikrlash bilan birga)", "int", "32000",
              low=1024, high=128000, unit="token"),
    )),
    Group("chat", "Suhbat va qidiruv", "chat", "chat", "qidiruv, havolalar, kontekst", (
        Field("WEB_SEARCH", "Internet qidiruvi", "yangi foydalanuvchida yoqiq turadi", "bool", "on"),
        Field("WEB_SEARCH_MAX_USES", "Bitta javobda qidiruvlar", "ko'pi bilan", "int", "5", low=1, high=20, unit="ta"),
        Field("SEARCH_CITY", "Qidiruv shahri", "mahalliy natijalar uchun", default="Tashkent", example="Tashkent"),
        Field("SEARCH_COUNTRY", "Qidiruv mamlakati", "ISO kod; odatda bo'sh (UZ qabul qilinmaydi)",
              pattern=r"[A-Za-z]{2}", example="US"),
        Field("LINK_READING", "Havolalarni o'qish", "xabardagi maqola va PDF havolalari", "bool", "on"),
        Field("LINK_MAX_MB", "Havoladagi fayl chegarasi", "", "int", "8", low=1, high=20, unit="MB"),
        Field("CACHE_TTL", "Kesh muddati", "1 soat — uzoq tanaffusli suhbatga; yozish 2 baravar qimmat", "choice", "5m",
              (("5m", "5 daqiqa"), ("1h", "1 soat"))),
        Field("HISTORY_MAX_MESSAGES", "Kontekstdagi xabarlar", "oshsa, eng eski yarmi chiqariladi", "int", "40",
              low=4, high=1000, unit="ta"),
        Field("LONG_CONTEXT_WARN_TOKENS", "Uzun suhbat ogohlantirishi", "shundan oshsa /new tavsiya qilinadi", "int",
              "80000", low=1000, high=1_000_000, unit="token"),
        Field("FILES_MAX_MB", "Fayllar galereyasi hajmi", "har foydalanuvchi uchun", "int", "300", low=10, high=10_000,
              unit="MB"),
    )),
    Group("budget", "Kredit", "wallet", "cost", "oylik kredit va tejamkor rejim", (
        Field("MONTHLY_BUDGET", "Oylik kredit", "0 — nazorat o'chiq", "float", "100", low=0, high=100_000, unit="$"),
        Field("BUDGET_RESET_DAY", "Kredit yangilanadigan kun", "oyning kuni", "int", "1", low=1, high=28),
        Field("BUDGET_ECONOMY_PERCENT", "Tejamkor rejim chegarasi", "0 — o'chiq", "int", "90", low=0, high=100, unit="%"),
    )),
    Group("backup", "Zaxira va vaqt", "database", "backup", "avtomatik zaxira, yangilanish, vaqt zonasi", (
        Field("BACKUP_DAY", "Zaxira kuni", "baza nusxasi egasiga keladi", "choice", "dushanba", _DAYS),
        Field("BACKUP_TIME", "Zaxira vaqti", "o'chirilsa — avtomatik zaxira bo'lmaydi", "time", "03:30", off=True),
        Field("UPDATE_CHECK", "Yangi versiyani tekshirish", "har kuni, bo'lsa bir marta xabar", "bool", "on"),
        Field("UPDATE_PROBATION", "Yangilanish sinov muddati", "shu vaqtda yiqilsa eski versiya tiklanadi", "int", "30",
              low=0, high=600, unit="soniya"),
        Field("TIMEZONE", "Vaqt zonasi", "hisobot va zaxira vaqtlari shu zonada", default="Asia/Tashkent",
              example="Asia/Tashkent"),
    )),
    Group("reports", "Hisobotlar", "chart", "report", "tahlil modellari va rahbarlar chegarasi", (
        Field("REPORT_MODEL", "Izohlar tahlili modeli", "lid izohlari va vaucherlar", "choice", "claude-haiku-5-5",
              _ALL_MODELS),
        Field("ADVICE_MODEL", "Kunlik tavsiya modeli", "kun natijalarini tahlil qiladi", "choice", "claude-fable-5-2",
              _ALL_MODELS),
        Field("ADVICE_EFFORT", "Tavsiya fikrlash darajasi", "pastroq — arzonroq", "choice", "high",
              tuple((level, level) for level in ADVICE_EFFORTS)),
        Field("LEADER_DAILY_LIMIT", "Rahbar savollari", "har rahbarga kuniga; 0 — cheklanmagan", "int", "30",
              low=0, high=10_000, unit="ta"),
    )),
    Group("meta", "Reklama (Meta Ads)", "megaphone", "ads", "faqat o'qish: sarf, lidlar, kampaniyalar", (
        Field("META_ACCESS_TOKEN", "Meta token", "System User token, ads_read ruxsati", "secret"),
        Field("META_AD_ACCOUNT_ID", "Reklama kabineti", "Ads Manager manzilidagi act= raqami",
              pattern=r"(?i)(?:act_)?\d{5,20}", example="act_1234567890"),
        Field("META_APP_SECRET", "App Secret", "faqat «Require App Secret» yoqilgan bo'lsa", "secret"),
        Field("META_API_VERSION", "Graph API versiyasi", "eskirsa — yangisini yozing", default=META_API_VERSION,
              pattern=r"v\d{1,3}\.\d{1,2}", example=META_API_VERSION),
    )),
    Group("instagram", "Instagram boti", "camera", "template", "TTA Instagram DM boti bilan ulanish", (
        Field("INSTABOT_URL", "Instagram boti manzili", "manzil o'zgarsa, kaliti ham qayta kiritiladi",
              pattern=r"https?://[A-Za-z0-9.\-]+(?::\d{1,5})?(?:/[A-Za-z0-9._~%/\-]*)?",
              example="https://bepulkurs.uz/instabot", needs=("INSTABOT_KEY",)),
        Field("INSTABOT_KEY", "Instagram boti kaliti", "uning .env idagi TRAINER_WEB_KEY", "secret"),
    )),
    Group("ai", "Zaxira AI", "sparkles", "ai-claude", "kalitlar — «AI kalitlari» bo'limida", (
        Field("OPENAI_MODELS", "OpenAI modellari", "arzon,o'rta,kuchli", default=",".join(OPENAI_TIERS), pattern=_TIERS,
              example=",".join(OPENAI_TIERS)),
        Field("GEMINI_MODELS", "Gemini modellari", "arzon,o'rta,kuchli", default=",".join(GEMINI_TIERS), pattern=_TIERS,
              example=",".join(GEMINI_TIERS)),
        Field("AI_FAILOVER_RETRY_MIN", "Qayta sinash oralig'i", "ishlamagan kalit shundan keyin qayta sinaladi", "int",
              "30", low=1, high=1440, unit="daqiqa"),
        Field("AI_BACKUP_STREAM", "Zaxira AI javobi jonli", "o'chiq — javob tayyor bo'lgach bir yo'la", "bool", "on"),
        Field("OPENAI_BASE_URL", "OpenAI API manzili", "odatda bo'sh", example="https://…", scope=CHAT,
              note=_KEY_TARGET),
        Field("GEMINI_BASE_URL", "Gemini API manzili", "odatda bo'sh", example="https://…", scope=CHAT,
              note=_KEY_TARGET),
    )),
    Group("access", "Kirish va manba", "key", "admin", "asosiy kalit, egalar, yangilanish manbai", (
        Field("ANTHROPIC_API_KEY", "Asosiy Claude kaliti", "almashtirilganda sinov so'rovi bilan tekshiriladi", "secret",
              required=True),
        Field("OWNER_IDS", "Bot egalari", "Telegram ID, vergul bilan", "ids", required=True, scope=CHAT,
              note="yangi ega botni to'liq boshqaradi — " + _ONLY_CHAT),
        Field("GITHUB_REPO", "Yangilanish manbai", "owner/repo yoki off", default=DEFAULT_GITHUB_REPO, scope=CHAT,
              note=_CODE_SOURCE),
        Field("GITHUB_BRANCH", "Tarmoq", "release bo'lmasa shu tarmoq arxivi", default="main", scope=CHAT,
              note=_CODE_SOURCE),
        Field("GITHUB_TOKEN", "GitHub token", "faqat yopiq repo uchun", "secret", scope=CHAT, note=_CODE_SOURCE),
        Field("WEBAPP_URL", "Mini App manzili", "HTTPS manzil yoki off", example="https://…/yordamchi/", scope=CHAT,
              note="xato manzil ilovani ochilmaydigan qiladi — " + _ONLY_CHAT),
        Field("TELEGRAM_BOT_TOKEN", "Telegram bot tokeni", "", "secret", required=True, scope=SERVER,
              note="faqat serverdagi .env faylida: xato token botni butunlay o'chiradi"),
    )),
)
FIELDS: dict[str, Field] = {item.name: item for group in GROUPS for item in group.fields}


# ---------------------------------------------------------------------- qiymatlar
def environ_of(ctx: "AppContext") -> MutableMapping[str, str]:
    custom = getattr(ctx, "environ", None)
    return os.environ if custom is None else custom


def raw(environ: Mapping[str, str], name: str) -> str:
    """Muhitdagi qiymat (yozilmagan — bo'sh satr)."""
    return (environ.get(name) or "").strip()


def effective(item: Field, environ: Mapping[str, str]) -> str:
    """Bot ishlatadigan qiymat: yozilgani yoki standart — bir xil ko'rinishda («true» → «on», «3:30» → «03:30»)."""
    value = raw(environ, item.name) or item.default
    try:
        return normalize(item, value)
    except Invalid:  # qo'lda yozilgan g'alati qiymat — borligicha ko'rsatiladi
        return value


def _digest(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest() if value else ""


def _state(item: Field, environ: Mapping[str, str]) -> str:
    """Solishtirish uchun holat: maxfiy qiymat o'rniga uning izi (qiymatning o'zi xotirada ko'paymasin)."""
    return _digest(raw(environ, item.name)) if item.secret else effective(item, environ)


def snapshot(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Hozirgi holat — bot ishga tushganda olinadi; keyin o'zgarganlari «qayta ishga tushirishni kutmoqda»."""
    environ = os.environ if environ is None else environ
    return {name: _state(item, environ) for name, item in FIELDS.items()}


def boot(ctx: "AppContext") -> dict[str, str]:
    if getattr(ctx, "env_boot", None) is None:
        ctx.env_boot = snapshot(environ_of(ctx))
    return ctx.env_boot


def pending(ctx: "AppContext") -> list[str]:
    """O'zgartirilgan, lekin hali kuchga kirmagan (bot qayta ishga tushmagan) sozlamalar."""
    environ, start = environ_of(ctx), boot(ctx)
    return [name for name, item in FIELDS.items() if _state(item, environ) != start.get(name, "")]


def _label(item: Field, value: str) -> str:
    for key, title in item.choices:
        if key == value:
            return title
    return value


def display(item: Field, value: str) -> str:
    """Qiymatning ko'rinadigan matni (maxfiy qiymat uchun — faqat oxirgi 4 belgisi)."""
    if item.secret:
        return f"o'rnatilgan {mask(value)}" if value else "yo'q"
    if not value:
        return "—"
    if item.kind == "bool":
        return "yoqiq" if value.lower() in TRUE_WORDS else "o'chiq"
    if item.kind == "choice":
        return _label(item, value)
    if item.kind == "models":
        return ", ".join(_label(item, part.strip()) for part in value.split(",") if part.strip())
    if item.kind == "time":
        return "o'chiq" if value.lower() in OFF_WORDS else value
    if item.unit == "$":
        return f"${value}"
    if item.unit == "%":
        return f"{value}%"
    return f"{value} {item.unit}" if item.unit else value


def _keyword(text: str) -> str:
    return text.strip().lower().translate(_APOSTROPHES)


def normalize(item: Field, value: Any) -> str:
    """Kiritilgan qiymatni .env ga yoziladigan ko'rinishga keltiradi; yaroqsiz bo'lsa — Invalid. Bo'sh — standart."""
    if value is None:
        return ""
    if isinstance(value, bool):
        value = "on" if value else "off"
    text = str(value).strip()
    if not text:
        return ""
    if _CONTROL.search(text):
        raise Invalid("bir qatorda, maxsus belgilarsiz yozing")
    kind = item.kind
    if kind == "bool":
        word = _keyword(text)
        if word in TRUE_WORDS:
            return "on"
        if word in FALSE_WORDS:
            return "off"
        raise Invalid("on yoki off bo'lsin")
    if kind in ("int", "float"):
        cleaned = text.replace(" ", "").replace("_", "").lstrip("$")
        try:
            number = int(cleaned) if kind == "int" else float(cleaned.replace(",", "."))
        except ValueError:
            raise Invalid("butun son bo'lsin" if kind == "int" else "son bo'lsin") from None
        if not math.isfinite(number):
            raise Invalid("son bo'lsin")
        if (item.low is not None and number < item.low) or (item.high is not None and number > item.high):
            raise Invalid(f"{_number(item.low)}…{_number(item.high)} oralig'ida bo'lsin")
        return _number(number)
    if kind == "choice":
        return _choice(item, text)
    if kind == "models":
        parts = [part.strip() for part in text.split(",") if part.strip()]
        if len(parts) != 3:
            raise Invalid("vergul bilan 3 ta model bo'lsin: arzon,o'rta,kuchli")
        return ",".join(_choice(item, part) for part in parts)
    if kind == "time":
        if item.off and _keyword(text) in OFF_WORDS + FALSE_WORDS:
            return "off"
        match = re.fullmatch(r"(\d{1,2})[:.](\d{2})", text)
        if match is None or int(match.group(1)) > 23 or int(match.group(2)) > 59:
            raise Invalid("HH:MM ko'rinishida bo'lsin (masalan 03:30)" + (" yoki off" if item.off else ""))
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    if kind == "secret":
        token = text.strip("'\"`<>")
        if not re.fullmatch(r"[\x21-\x7e]{8,500}", token):
            raise Invalid("ko'rinishi noto'g'ri — to'liq, bo'shliqsiz kiriting")
        return token
    if kind == "ids":
        parts = [part for part in re.split(r"[\s,;]+", text) if part]
        if not parts or any(not re.fullmatch(r"\d{1,15}", part) for part in parts):
            raise Invalid("Telegram ID raqamlari bo'lsin, vergul bilan (masalan 123456789,987654321)")
        return ",".join(dict.fromkeys(parts))
    if len(text) > TEXT_LIMIT:
        raise Invalid(f"juda uzun ({TEXT_LIMIT} belgidan oshmasin)")
    if item.pattern and not re.fullmatch(item.pattern, text):
        raise Invalid("ko'rinishi noto'g'ri" + (f" (masalan {item.example})" if item.example else ""))
    return text


def _number(value: float | None) -> str:
    if value is None:
        return ""
    return str(int(value)) if float(value).is_integer() else f"{value:.6f}".rstrip("0").rstrip(".")


def _choice(item: Field, text: str) -> str:
    word = _keyword(text)
    for key, title in item.choices:
        if word in (key.lower(), _keyword(title)):
            return key
    options = ", ".join(key for key, _ in item.choices)
    raise Invalid(f"quyidagilardan biri bo'lsin: {options}")


# ---------------------------------------------------------------------- ko'rinish
def _current(environ: Mapping[str, str]) -> Settings | None:
    """Hozirgi (.env dagi, kutilayotgan o'zgarishlar bilan) sozlamalar; o'qib bo'lmasa — None."""
    try:
        return load_settings(environ=dict(environ))
    except ConfigError:
        return None


def _problems(settings: Settings | None) -> dict[str, list[str]]:
    """Ixtiyoriy ulanishlardagi kamchiliklar (bot ishlayveradi, ulanish o'chiq turadi): guruh → sabablar."""
    if settings is None:
        return {}
    found = {"meta": settings.meta_problem, "instagram": settings.instabot_problem, "ai": settings.ai_problem}
    return {group: [part.strip() for part in text.split(";") if part.strip()] for group, text in found.items() if text}


def _writable(path: Path) -> bool:
    target = path if path.exists() else path.parent
    return os.access(target, os.W_OK)


def _path(ctx: "AppContext") -> Path:
    return getattr(ctx, "env_file", None) or envfile.env_path()


def field_payload(item: Field, environ: Mapping[str, str], waiting: set[str]) -> dict:
    value = raw(environ, item.name)
    shown = effective(item, environ)
    data: dict[str, Any] = {
        "name": item.name, "title": item.title, "hint": item.hint, "kind": item.kind, "unit": item.unit,
        "example": item.example, "set": bool(value), "shown": display(item, value if item.secret else shown),
        "is_default": not value or (not item.secret and value == item.default),
        "pending": item.name in waiting, "scope": item.scope, "required": item.required,
    }
    if item.scope != APP:
        data["note"] = item.note.format(name=item.name)
    if item.secret:
        return data  # qiymatning o'zi hech qachon qaytarilmaydi
    data["value"] = shown
    data["default"] = item.default
    data["default_shown"] = display(item, item.default) if item.default else ""
    if item.choices:
        data["choices"] = [{"value": key, "label": title} for key, title in item.choices]
    if item.low is not None:
        data["low"], data["high"] = item.low, item.high
    if item.off:
        data["off"] = True
    if item.needs:
        data["needs"] = [{"name": name, "title": FIELDS[name].title, "hint": FIELDS[name].hint} for name in item.needs]
    return data


def overview(ctx: "AppContext") -> dict:
    """Mini App → Sozlamalar: guruhlar, qiymatlar (maxfiylarisiz) va kutilayotgan o'zgarishlar."""
    environ = environ_of(ctx)
    waiting = set(pending(ctx))
    settings = _current(environ)
    problems = _problems(settings)
    connected = {
        "meta": bool(settings and settings.meta_access_token),
        "instagram": bool(settings and settings.instabot_url),
    }
    groups = []
    for group in GROUPS:
        entry: dict[str, Any] = {
            "id": group.id, "title": group.title, "icon": group.icon, "tile": group.tile, "hint": group.hint,
            "fields": [field_payload(item, environ, waiting) for item in group.fields],
        }
        if group.id in connected:
            entry["connected"] = connected[group.id]
        if group.id in problems:
            entry["problems"] = problems[group.id]
        groups.append(entry)
    return {"groups": groups, "pending": [name for name in FIELDS if name in waiting],
            "writable": _writable(_path(ctx))}


def esc(text: Any) -> str:
    return html.escape(str(text), quote=False)


def summary_text(ctx: "AppContext") -> str:
    """/sozlama javobi (HTML): hamma sozlama guruhlab, maxfiylari yopiq."""
    environ = environ_of(ctx)
    waiting = set(pending(ctx))
    problems = _problems(_current(environ))
    lines = ["⚙️ <b>Sozlamalar</b> (.env)"]
    for group in GROUPS:
        lines += ["", f"<b>{esc(group.title)}</b>"]
        for item in group.fields:
            value = raw(environ, item.name) if item.secret else effective(item, environ)
            mark = " ⟳" if item.name in waiting else ""
            lines.append(f"<code>{item.name}</code>: {esc(display(item, value))}{mark}")
        if group.id == "ai":
            lines.append("Zaxira kalitlar (OpenAI, Gemini, Claude): /ai_kalit")
        lines += [f"⚠️ {esc(text)}" for text in problems.get(group.id, [])]
    lines += [
        "",
        "O'zgartirish: <code>/sozlama NOM qiymat</code> (kalit va token yozilgan xabar darhol o'chiriladi)",
        "Standartga qaytarish: <code>/sozlama NOM standart</code> · batafsil: <code>/sozlama NOM</code>",
    ]
    if waiting:
        lines.append(f"⟳ Kuchga kirmagan: {len(waiting)} ta — /qayta_ishga")
    else:
        lines.append("O'zgarishlar bot qayta ishga tushgach kuchga kiradi: /qayta_ishga")
    return "\n".join(lines)


def find(name: str | None) -> Field | None:
    return FIELDS.get((name or "").strip().upper())


def field_text(ctx: "AppContext", item: Field) -> str:
    """/sozlama NOM — bitta sozlama haqida (HTML)."""
    environ = environ_of(ctx)
    value = raw(environ, item.name) if item.secret else effective(item, environ)
    lines = [f"⚙️ <b>{esc(item.title)}</b> — <code>{item.name}</code>"]
    if item.hint:
        lines.append(esc(item.hint[0].upper() + item.hint[1:]))
    lines.append(f"Hozir: <b>{esc(display(item, value))}</b>" + (" ⟳ (qayta ishga tushgach)" if item.name in pending(ctx) else ""))
    if item.default and not item.secret:
        lines.append(f"Standart: {esc(display(item, item.default))}")
    if item.choices:
        lines.append("Qiymatlar: " + ", ".join(f"<code>{esc(key)}</code>" for key, _ in item.choices))
    elif item.low is not None:
        lines.append(f"Oraliq: {_number(item.low)}…{_number(item.high)}" + (f" {esc(item.unit)}" if item.unit else ""))
    elif item.kind == "bool":
        lines.append("Qiymatlar: <code>on</code>, <code>off</code>")
    if item.scope == SERVER:
        lines.append(f"🔒 {esc(item.note.format(name=item.name))}")
    else:
        sample = "QIYMAT" if item.secret else (item.example or value or item.default or "qiymat")
        lines.append(f"O'zgartirish: <code>/sozlama {item.name} {esc(sample)}</code>")
    return "\n".join(lines)


# ---------------------------------------------------------------------- saqlash
def _blame(text: str, names: list[str]) -> str:
    """Xato matni qaysi sozlama haqida: matnda nomi uchraganini, bo'lmasa «_» (umumiy)."""
    for name in sorted(names, key=len, reverse=True):
        if name in text:
            return name
    return "_"


def _check_owners(value: str, uid: int) -> None:
    if str(uid) not in value.split(","):
        raise Invalid("o'zingizni ro'yxatdan chiqarib bo'lmaydi — o'z ID'ingiz ham bo'lsin")


async def _check_main_key(ctx: "AppContext", key: str, uid: int) -> str | None:
    """Yangi asosiy Claude kalitini bitta qisqa so'rov bilan sinaydi. Rad etilsa — Invalid; boshqa muammo — ogohlantirish."""
    if not KEY_SHAPE.match(key) or detect_kind(key) not in ("claude", ""):
        raise Invalid("bu Claude kaliti emas (sk-ant-… bo'lishi kerak)")
    try:
        check = await asyncio.wait_for(ctx.claude.check_key("claude", key, ctx.settings.quick_model), CHECK_TIMEOUT)
    except asyncio.TimeoutError:
        return "Claude javob bermadi — kalit tekshirilmadi, lekin saqlandi"
    if check.cost:
        await ctx.db.log_usage(uid, check.numbers.model, check.numbers, check.cost)
    if check.failure is None:
        return None
    if check.failure.kind == "auth":
        raise Invalid("Claude bu kalitni tanimadi (noto'g'ri yoki bekor qilingan)")
    return f"kalit saqlandi, lekin hozir javob bermadi: {check.failure.short}"


async def save(ctx: "AppContext", changes: Mapping[str, Any], *, uid: int, origin: str = APP) -> Result:
    """O'zgarishlarni tekshiradi va .env ga yozadi. Bittasi ham yaroqsiz bo'lsa — hech narsa yozilmaydi.
    origin: APP — Mini App (scope CHAT bo'lgan sozlamalar rad etiladi), CHAT — /sozlama."""
    environ = environ_of(ctx)
    boot(ctx)  # «ishga tushgandagi holat» o'zgarishdan oldin olingan bo'lsin
    provided: dict[str, str] = {}  # kiritilgan (yaroqli) qiymatlar
    clean: dict[str, str] = {}  # ulardan haqiqatan o'zgarganlari
    errors: dict[str, str] = {}
    warnings: list[str] = []
    for name, value in changes.items():
        item = FIELDS.get(str(name))
        if item is None:
            errors[str(name)] = "noma'lum sozlama"
            continue
        if item.scope == SERVER or (item.scope == CHAT and origin != CHAT):
            errors[item.name] = item.note.format(name=item.name)
            continue
        try:
            new = normalize(item, value)
            if not new and item.required:
                raise Invalid("bo'sh bo'lishi mumkin emas")
            if item.name == "OWNER_IDS":
                _check_owners(new, uid)
        except Invalid as exc:
            errors[item.name] = str(exc)
            continue
        provided[item.name] = new
        same = new == raw(environ, item.name) if item.secret else (new or item.default) == effective(item, environ)
        if not same:
            clean[item.name] = new
    if not errors and origin == APP:
        for name in list(clean):
            for extra in FIELDS[name].needs:
                if clean[name] and not provided.get(extra):
                    errors[extra] = f"{FIELDS[name].title.lower()} o'zgarsa, buni ham qayta kiriting"
    if errors:
        return Result(False, _first(errors), errors)
    if not clean:
        return Result(True, "O'zgarish yo'q.")
    if clean.get("ANTHROPIC_API_KEY"):
        try:
            warning = await _check_main_key(ctx, clean["ANTHROPIC_API_KEY"], uid)
        except Invalid as exc:
            return Result(False, str(exc), {"ANTHROPIC_API_KEY": str(exc)})
        if warning:
            warnings.append(warning)
    # Shu yerdan boshlab kutish (await) yo'q: tekshiruv va yozish orasida muhit o'zgarib qolmaydi
    candidate = {**environ, **clean}
    names = list(clean)
    try:
        settings = load_settings(environ=candidate)
    except ConfigError as exc:
        return Result(False, str(exc), {_blame(str(exc), names): str(exc)})
    before = {part for parts in _problems(_current(environ)).values() for part in parts}
    for parts in _problems(settings).values():
        for part in parts:
            if part in before and _blame(part, names) == "_":
                continue  # eski kamchilik, bu o'zgarishga aloqasi yo'q
            if part.endswith(INCOMPLETE):
                warnings.append(part)  # juftning ikkinchisi hali kiritilmagan — ulanish o'chiq turadi
            else:
                errors[_blame(part, names)] = part
    if errors:
        return Result(False, _first(errors), errors)
    path = _path(ctx)
    data = ctx.settings.db_path.resolve().parent
    try:
        old = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
        envfile.update(clean, path, environ, backup_dir=data / "backups")
    except (OSError, UnicodeDecodeError, envfile.EnvFileError) as exc:
        text = str(exc) if isinstance(exc, envfile.EnvFileError) else f".env faylini o'qib bo'lmadi ({type(exc).__name__})"
        return Result(False, text, {"_": text})
    _remember(data, old, names, uid)
    logs = getattr(ctx, "logs", None)
    if logs is not None:
        logs.masker.refresh(environ)  # yangi kalit loglarda ham yopilsin
    log.info("Sozlamalar o'zgartirildi (%s): %s", origin, ", ".join(names))
    waiting = pending(ctx)
    message = "Saqlandi: " + ", ".join(names) + "."
    if waiting:
        message += " Kuchga kirishi uchun botni qayta ishga tushiring."
    return Result(True, message, warnings=warnings, changed=names)


def _first(errors: dict[str, str]) -> str:
    name, text = next(iter(errors.items()))
    return text if name == "_" else f"{name}: {text}"


# ---------------------------------------------------------------------- xavfsizlik to'ri: xato sozlamadan qaytish
def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _private_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.chmod(path, 0o600)


def _remember(data: Path, old: str, names: list[str], uid: int) -> None:
    """Qayta ishga tushmagan o'zgarishlarni belgilab qo'yadi. Shu ishga tushirishdagi BIRINCHI o'zgarishda undan
    oldingi .env matni (old — bot shu bilan ishlab turibdi) ishonchli nusxa bo'lib saqlanadi: recover() shuni qaytaradi."""
    marker = data / "update" / MARKER
    try:
        info = _read_json(marker)
        if not info:
            _private_write(data / "backups" / GOOD, old)
            info = {"names": [], "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        info["names"] = sorted(set(info.get("names") or []) | set(names))
        info["chat_id"] = uid
        _private_write(marker, json.dumps(info, ensure_ascii=False))
    except OSError as exc:
        log.warning("Sozlama o'zgarishini belgilab bo'lmadi: %s", type(exc).__name__)


def keep(data: Path, changes: Mapping[str, str | None]) -> None:
    """Sinovdagi sozlama o'zgarishi bor paytda botning boshqa yozuvi (masalan, /ai_kalit bilan qo'shilgan zaxira
    kalit) ishonchli nusxaga ham tushadi — xato sozlamadan qaytilganda u yo'qolib qolmasin."""
    good = data / "backups" / GOOD
    if not good.is_file():
        return
    try:
        envfile.update(changes, good, {})
    except envfile.EnvFileError as exc:
        log.warning("Ishonchli .env nusxasini yangilab bo'lmadi: %s", exc)


def recover(error: str, data: Path, path: Path | None = None) -> Note | None:
    """Bot yangi sozlamalar bilan ishga tushmadi (ConfigError): agar ularni bot o'zi yozgan bo'lsa — oldingi .env ni
    qaytaradi va egasiga yoziladigan xabarni beradi. Bot yozmagan (qo'lda tahrirlangan) faylga tegilmaydi — None."""
    marker, good = data / "update" / MARKER, data / "backups" / GOOD
    info = _read_json(marker)
    if not info or not good.is_file():
        return None
    try:
        envfile.restore(good.read_text(encoding="utf-8"), path)
    except (OSError, envfile.EnvFileError) as exc:
        log.error("Oldingi .env ni tiklab bo'lmadi: %s", type(exc).__name__)
        return None
    marker.unlink(missing_ok=True)
    good.unlink(missing_ok=True)
    names = ", ".join(str(name) for name in info.get("names") or []) or "?"
    chat_id = info.get("chat_id")
    return Note(chat_id if isinstance(chat_id, int) else None,
                "⚠️ Yangi sozlamalar bilan bot ishga tushmadi — oldingi sozlamalar (.env) tiklandi, bot ishlayapti.\n"
                f"O'zgartirilgan edi: {names}\nXato: {error}")


def confirm(data: Path) -> None:
    """Bot hozirgi .env bilan ishga tushdi — kutilayotgan o'zgarish belgisi va ishonchli nusxa kerak emas."""
    for path in (data / "update" / MARKER, data / "backups" / GOOD):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
