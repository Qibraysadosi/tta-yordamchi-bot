"""Sozlamalar — hammasi .env faylidan (muhit o'zgaruvchilaridan) o'qiladi."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram.utils.token import TokenValidationError, validate_token

from .llm import KEY_SHAPE, KINDS, detect_kind
from .models import AUTO_MODEL, GEMINI_TIERS, MODELS, OPENAI_TIERS, SELECTABLE_MODELS

EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
WEB_SEARCH_TOOLS = ("web_search_20250305", "web_search_20260209", "web_search_20260318")


class ConfigError(RuntimeError):
    pass


# Sozlamalar manbai: odatda muhit (os.environ). load_settings(environ=…) uni vaqtincha almashtiradi — bot/envconf.py
# yangi qiymatlarni .env ga yozishdan oldin xuddi shu tekshiruvdan o'tkazadi (v1.23)
_SOURCE: Mapping[str, str] | None = None
INCOMPLETE = "yozilmagan"  # juft sozlamaning ikkinchisi yo'q (Meta: token + kabinet; Instagram: manzil + kalit)


def _env(name: str, default: str | None = None) -> str | None:
    value = (os.environ if _SOURCE is None else _SOURCE).get(name)
    if value is None or not value.strip():
        return default
    return value.strip()


BACKUP_DAYS = ("dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba")
BACKUP_DAYS_EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAILY_WORDS = ("har kuni", "harkuni", "kunlik", "daily", "every day")


def _backup_day() -> int | None:
    """BACKUP_DAY: haftalik zaxira kuni (0 — dushanba … 6 — yakshanba) yoki None — har kuni."""
    raw = " ".join((_env("BACKUP_DAY", "dushanba") or "").lower().replace("ʻ", "'").replace("’", "'").split())
    if raw in DAILY_WORDS:
        return None
    if raw.isdigit() and 1 <= int(raw) <= 7:
        return int(raw) - 1
    for names in (BACKUP_DAYS, BACKUP_DAYS_EN):
        if raw in names:
            return names.index(raw)
    raise ConfigError("BACKUP_DAY hafta kuni bo'lsin (dushanba … yakshanba yoki 1–7) yoki «har kuni»")


def _int(name: str, default: int, low: int, high: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} butun son bo'lishi kerak (hozir: {raw!r})") from exc
    if not low <= value <= high:
        raise ConfigError(f"{name} {low}…{high} oralig'ida bo'lishi kerak (hozir: {value})")
    return value


def _float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} son bo'lishi kerak (hozir: {raw!r})") from exc


def _bool(name: str, default: bool) -> bool:
    raw = _env(name)
    if raw is None:
        return default
    return raw.lower() in ("1", "true", "yes", "on", "ha")


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    anthropic_api_key: str
    owner_ids: frozenset[int]
    default_model: str
    fallback_model: str | None
    max_tokens: int
    web_search_default: bool
    web_search_tool: str
    web_search_max_uses: int
    search_city: str
    search_country: str
    cache_ttl: str
    history_max_messages: int
    long_context_tokens: int
    image_max_edge: int
    monthly_budget: float
    budget_reset_day: int
    budget_economy_percent: int  # kredit shu foizga yetganda hamma tejamkor modelga o'tadi (0 — o'chiq)
    economy_model: str
    auto_models: tuple[str, str, str]  # avto-model: oddiy / o'rta / murakkab savollar uchun
    quick_model: str  # tasniflash, qisqartirish, tarjima kabi tez ishlar uchun arzon model
    link_reading: bool
    link_max_bytes: int
    backup_time: str | None  # kunlik zaxira vaqti (HH:MM), None — o'chiq
    webapp_url: str | None  # Mini App'ning ochiq (HTTPS) manzili; None — ilova o'chiq
    webapp_port: int  # konteyner ichida Mini App serveri tinglaydigan port
    files_max_bytes: int  # har foydalanuvchi uchun saqlanadigan yaratilgan fayllar hajmi
    timezone: str
    db_path: Path
    system_prompt_path: Path
    modes_dir: Path
    github_repo: str | None = None  # GitHub'dan yangilash: owner/repo; None — o'chiq
    github_token: str | None = None  # yopiq repo uchun faqat o'qish huquqli token (ixtiyoriy)
    github_branch: str = "main"  # release bo'lmasa shu tarmoqning arxivi olinadi
    update_check: bool = True  # har kuni (zaxira vaqtida) GitHub'da yangi versiya bormi tekshirish
    report_model: str = "claude-haiku-5-5"  # hisobot: lid izohlarini tahlil qiluvchi arzon model
    leader_daily_limit: int = 30  # rahbarning AI'ga kunlik savollari (0 — cheklanmagan)
    update_probation: int = 30  # yangi versiya shuncha soniya ishlab tursa — yangilanish muvaffaqiyatli
    backup_day: int | None = 0  # avtomatik zaxira kuni: 0 — dushanba … 6 — yakshanba; None — har kuni
    advice_model: str = "claude-fable-5-2"  # v1.15: kunlik tavsiya — hisobot, lidlar va yozishmalarni tahlil qiladi
    advice_effort: str = "high"  # kunlik tavsiya uchun fikrlash darajasi: low | medium | high
    meta_access_token: str | None = None  # v1.16: Meta Ads (faqat o'qish) — System User token, ads_read ruxsati
    meta_ad_account_id: str | None = None  # reklama kabineti: act_<raqam>
    meta_app_secret: str | None = None  # ilovada «Require App Secret» yoqilgan bo'lsa (appsecret_proof uchun)
    meta_api_version: str = "v26.0"
    meta_problem: str | None = None  # .env dagi Meta sozlamasidagi xato: bot ishlayveradi, /reklama sababini aytadi
    instabot_url: str | None = None  # v1.21: TTA Instagram boti manzili (https://…/instabot); None — ulanmagan
    instabot_key: str | None = None  # uning TRAINER_WEB_KEY qiymati (X-Trainer-Key sarlavhasida ketadi)
    instabot_problem: str | None = None  # .env dagi Instagram sozlamasidagi xato: bot ishlayveradi, /instagram aytadi
    # v1.22 — zaxira AI: asosiy Claude kaliti ishlamasa navbat bilan zaxira Claude → OpenAI → Gemini
    ai_backups: tuple[tuple[str, str], ...] = ()  # (tur, kalit): claude | openai | gemini
    openai_models: tuple[str, ...] = OPENAI_TIERS  # (arzon, o'rta, kuchli) — Haiku / Sonnet / Opus va Fable o'rniga
    gemini_models: tuple[str, ...] = GEMINI_TIERS
    ai_retry_minutes: int = 30  # ishlamay qolgan kalit shuncha daqiqadan keyin qayta sinaladi
    ai_backup_stream: bool = True  # zaxira AI javobi jonli (oqimli) ko'rsatiladi
    openai_base_url: str | None = None  # OpenAI-mos boshqa manzil (ixtiyoriy)
    gemini_base_url: str | None = None
    ai_problem: str | None = None  # .env dagi zaxira AI sozlamasidagi xato: bot ishlayveradi, /ai_kalit aytadi


OFF_WORDS = ("off", "none", "0", "yoq", "yo'q")
ADVICE_EFFORTS = ("low", "medium", "high")  # kunlik tavsiya: xhigh / max — bitta tahlil uchun ortiqcha qimmat
DEFAULT_GITHUB_REPO = "Qibraysadosi/tta-yordamchi-bot"
META_API_VERSION = "v26.0"  # Graph / Marketing API (2026-07-29); eskirsa — .env da META_API_VERSION


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Sozlamalarni o'qiydi va tekshiradi. environ berilsa — muhit o'rniga shu lug'atdan (o'zgarishni saqlashdan
    oldin sinash uchun; muhitning o'zi o'zgarmaydi)."""
    global _SOURCE
    if environ is None:
        return _load()
    previous, _SOURCE = _SOURCE, environ
    try:
        return _load()
    finally:
        _SOURCE = previous


def _load() -> Settings:
    token = _env("TELEGRAM_BOT_TOKEN")
    api_key = _env("ANTHROPIC_API_KEY")
    owners_raw = _env("OWNER_IDS")
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", token),
            ("ANTHROPIC_API_KEY", api_key),
            ("OWNER_IDS", owners_raw),
        )
        if not value
    ]
    if missing:
        raise ConfigError(".env faylida to'ldirilmagan: " + ", ".join(missing))
    try:
        validate_token(token)
    except TokenValidationError as exc:
        raise ConfigError(
            "TELEGRAM_BOT_TOKEN ko'rinishi noto'g'ri — @BotFather bergan tokenni to'liq, bo'shliqsiz yozing "
            "(masalan 123456789:AAH...)"
        ) from exc

    try:
        owner_ids = frozenset(int(x) for x in owners_raw.replace(" ", "").split(",") if x)
    except ValueError as exc:
        raise ConfigError("OWNER_IDS faqat raqamlar bo'lishi kerak, masalan: 123456789,987654321") from exc
    if not owner_ids:
        raise ConfigError("OWNER_IDS bo'sh")

    default_model = _env("DEFAULT_MODEL", "claude-opus-5-5")
    if default_model not in SELECTABLE_MODELS and default_model != AUTO_MODEL:
        raise ConfigError(f"DEFAULT_MODEL quyidagilardan biri bo'lsin: {AUTO_MODEL}, {', '.join(SELECTABLE_MODELS)}")

    auto_raw = _env("AUTO_MODELS", "claude-haiku-5-5,claude-sonnet-5-5,claude-opus-5-5")
    auto_models = tuple(x.strip() for x in auto_raw.split(",") if x.strip())
    if len(auto_models) != 3 or any(m not in MODELS for m in auto_models):
        raise ConfigError("AUTO_MODELS vergul bilan 3 ta model bo'lsin: arzon,o'rta,kuchli")

    quick_model = _env("QUICK_MODEL", "claude-haiku-5-5")
    economy_model = _env("ECONOMY_MODEL", "claude-haiku-5-5")
    report_model = _env("REPORT_MODEL", "claude-haiku-5-5")
    advice_model = _env("ADVICE_MODEL", "claude-fable-5-2")
    for name, value in (("QUICK_MODEL", quick_model), ("ECONOMY_MODEL", economy_model), ("REPORT_MODEL", report_model),
                        ("ADVICE_MODEL", advice_model)):
        if value not in MODELS:
            raise ConfigError(f"{name} quyidagilardan biri bo'lsin: {', '.join(MODELS)}")
    advice_effort = _env("ADVICE_EFFORT", "high").lower()
    if advice_effort not in ADVICE_EFFORTS:
        raise ConfigError(f"ADVICE_EFFORT quyidagilardan biri bo'lsin: {', '.join(ADVICE_EFFORTS)}")

    backup_time: str | None = _env("BACKUP_TIME", "03:30")
    if backup_time.lower() in ("off", "none", "0", "yoq", "yo'q"):
        backup_time = None
    else:
        try:
            hours, minutes = backup_time.split(":")
            if not (0 <= int(hours) <= 23 and 0 <= int(minutes) <= 59):
                raise ValueError
        except ValueError as exc:
            raise ConfigError("BACKUP_TIME HH:MM ko'rinishida bo'lsin (masalan 03:30) yoki off") from exc

    webapp_url: str | None = _env("WEBAPP_URL")
    if webapp_url is not None:
        if webapp_url.lower() in ("off", "none", "0", "yoq", "yo'q"):
            webapp_url = None
        elif not webapp_url.startswith("https://"):
            raise ConfigError("WEBAPP_URL https:// bilan boshlanishi kerak (Telegram Mini App faqat HTTPS'da ochiladi)")
        elif not webapp_url.endswith("/"):
            webapp_url += "/"

    fallback_model = _env("FALLBACK_MODEL", "claude-opus-4-8")
    if fallback_model.lower() in ("off", "none", "0", "yoq", "yo'q"):
        fallback_model = None
    elif fallback_model not in MODELS:
        raise ConfigError(f"FALLBACK_MODEL quyidagilardan biri bo'lsin: {', '.join(MODELS)} yoki off")

    web_search_tool = _env("WEB_SEARCH_TOOL", "web_search_20250305")
    if web_search_tool not in WEB_SEARCH_TOOLS:
        raise ConfigError(f"WEB_SEARCH_TOOL quyidagilardan biri bo'lsin: {', '.join(WEB_SEARCH_TOOLS)}")

    cache_ttl = _env("CACHE_TTL", "5m")
    if cache_ttl not in ("5m", "1h"):
        raise ConfigError("CACHE_TTL faqat 5m yoki 1h bo'lishi mumkin")

    tz_name = _env("TIMEZONE", "Asia/Tashkent")
    try:
        ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"TIMEZONE noto'g'ri: {tz_name!r} (masalan Asia/Tashkent)") from exc

    github_repo: str | None = _env("GITHUB_REPO", DEFAULT_GITHUB_REPO)
    if github_repo.lower() in OFF_WORDS:
        github_repo = None
    elif not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", github_repo):
        raise ConfigError(f"GITHUB_REPO owner/repo ko'rinishida bo'lsin (masalan {DEFAULT_GITHUB_REPO}) yoki off")
    github_token = _env("GITHUB_TOKEN")
    if github_token is not None and not re.fullmatch(r"\S{4,255}", github_token):
        raise ConfigError("GITHUB_TOKEN ko'rinishi noto'g'ri — GitHub bergan tokenni to'liq, bo'shliqsiz yozing")
    github_branch = _env("GITHUB_BRANCH", "main")
    if not re.fullmatch(r"[A-Za-z0-9_./-]{1,100}", github_branch) or ".." in github_branch:
        raise ConfigError("GITHUB_BRANCH tarmoq nomi bo'lsin (masalan main)")

    meta = _meta_settings()
    instabot = _instabot_settings()
    backup_ai = _ai_settings(api_key)

    return Settings(
        telegram_token=token,
        anthropic_api_key=api_key,
        owner_ids=owner_ids,
        default_model=default_model,
        fallback_model=fallback_model,
        max_tokens=_int("MAX_TOKENS", 32000, 1024, 128000),
        web_search_default=_bool("WEB_SEARCH", True),
        web_search_tool=web_search_tool,
        web_search_max_uses=_int("WEB_SEARCH_MAX_USES", 5, 1, 20),
        search_city=_env("SEARCH_CITY", "Tashkent"),
        search_country=_env("SEARCH_COUNTRY", "") or "",
        cache_ttl=cache_ttl,
        history_max_messages=_int("HISTORY_MAX_MESSAGES", 40, 4, 1000),
        long_context_tokens=_int("LONG_CONTEXT_WARN_TOKENS", 80000, 1000, 1_000_000),
        image_max_edge=_int("IMAGE_MAX_EDGE", 1568, 256, 2576),
        monthly_budget=_float("MONTHLY_BUDGET", 100.0),
        budget_reset_day=_int("BUDGET_RESET_DAY", 1, 1, 28),
        budget_economy_percent=_int("BUDGET_ECONOMY_PERCENT", 90, 0, 100),
        economy_model=economy_model,
        auto_models=auto_models,  # type: ignore[arg-type]
        quick_model=quick_model,
        link_reading=_bool("LINK_READING", True),
        link_max_bytes=_int("LINK_MAX_MB", 8, 1, 20) * 1024 * 1024,
        backup_time=backup_time,
        webapp_url=webapp_url,
        webapp_port=_int("WEBAPP_PORT", 8091, 1, 65535),
        files_max_bytes=_int("FILES_MAX_MB", 300, 10, 10_000) * 1024 * 1024,
        timezone=tz_name,
        db_path=Path(_env("DB_PATH", DEFAULT_DB_PATH)),
        system_prompt_path=Path(_env("SYSTEM_PROMPT_FILE", "prompts/system.md")),
        modes_dir=Path(_env("MODES_DIR", "prompts/modes")),
        github_repo=github_repo,
        github_token=github_token,
        github_branch=github_branch,
        update_check=_bool("UPDATE_CHECK", True),
        report_model=report_model,
        leader_daily_limit=_int("LEADER_DAILY_LIMIT", 30, 0, 10_000),
        update_probation=_int("UPDATE_PROBATION", 30, 0, 600),
        backup_day=_backup_day(),
        advice_model=advice_model,
        advice_effort=advice_effort,
        **meta,
        **instabot,
        **backup_ai,
    )


AI_KEY_ENV = {"claude": "ANTHROPIC_BACKUP_KEYS", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
AI_MODEL_ENV = {"openai": "OPENAI_MODELS", "gemini": "GEMINI_MODELS"}
AI_BACKUP_LIMIT = 8  # jami zaxira kalitlar
# Maxfiy sozlamalar (v1.23): qiymati hech qayerda ko'rsatilmaydi — Mini App va /sozlama faqat almashtiradi, loglarda
# «…» bilan yopiladi (bot/logbuf.py). Yangi maxfiy sozlama qo'shilsa — shu ro'yxatga ham
SECRET_ENV = (
    "TELEGRAM_BOT_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_BACKUP_KEYS", "OPENAI_API_KEY", "GEMINI_API_KEY",
    "META_ACCESS_TOKEN", "META_APP_SECRET", "INSTABOT_KEY", "GITHUB_TOKEN",
)
DEFAULT_DB_PATH = "data/bot.db"


def data_dir(environ: Mapping[str, str] | None = None) -> Path:
    """data/ papkasi (baza, zaxiralar, loglar) — sozlamalar hali o'qilmagan paytda ham (DB_PATH bo'yicha)."""
    raw = ((os.environ if environ is None else environ).get("DB_PATH") or "").strip() or DEFAULT_DB_PATH
    return Path(raw).resolve().parent


def split_keys(raw: str | None) -> list[str]:
    """Vergul (yoki bo'shliq, nuqtali vergul) bilan yozilgan kalitlar ro'yxati — takrorlarsiz, tartibi saqlanadi."""
    return list(dict.fromkeys(part for part in re.split(r"[\s,;]+", raw or "") if part))


def tier_models(raw: str | None, default: tuple[str, ...]) -> tuple[tuple[str, ...], str | None]:
    """«arzon,o'rta,kuchli» — uchta model; kam yozilsa oxirgisi takrorlanadi. Ikkinchi qiymat — xato matni."""
    names = [part.removeprefix("models/") for part in re.split(r"[\s,;]+", raw or "") if part]
    if not names:
        return default, None
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:\-]{1,80}", name) for name in names):
        return default, "model nomi noto'g'ri"
    names = (names + [names[-1]] * 3)[:3]
    return tuple(names), None


def _ai_settings(main_key: str | None) -> dict:
    """Zaxira AI (v1.22) — ixtiyoriy: xato yozilgan kalit tashlab ketiladi, bot to'xtamaydi, /ai_kalit sababini aytadi."""
    problems: list[str] = []
    backups: list[tuple[str, str]] = []
    for kind in KINDS:
        name = AI_KEY_ENV[kind]
        for key in split_keys(_env(name)):
            if not KEY_SHAPE.match(key):
                problems.append(f"{name} ichidagi kalit ko'rinishi noto'g'ri — to'liq, bo'shliqsiz yozing")
            elif kind == "claude" and key == main_key:
                continue  # asosiy kalitning o'zi zaxira bo'la olmaydi
            elif kind == "claude" and detect_kind(key) not in ("claude", ""):
                problems.append(f"{name} — bu Claude kaliti emas (sk-ant-… bo'lishi kerak)")
            elif (kind, key) not in backups:
                backups.append((kind, key))
    if len(backups) > AI_BACKUP_LIMIT:
        problems.append(f"zaxira kalitlar ko'p — birinchi {AI_BACKUP_LIMIT} tasi olindi")
        backups = backups[:AI_BACKUP_LIMIT]
    models: dict[str, tuple[str, ...]] = {}
    for kind, default in (("openai", OPENAI_TIERS), ("gemini", GEMINI_TIERS)):
        models[kind], problem = tier_models(_env(AI_MODEL_ENV[kind]), default)
        if problem:
            problems.append(f"{AI_MODEL_ENV[kind]} — {problem} (masalan {','.join(default)})")
    bases: dict[str, str | None] = {}
    for kind, name in (("openai", "OPENAI_BASE_URL"), ("gemini", "GEMINI_BASE_URL")):
        url = _env(name)
        if url and not re.fullmatch(r"https://[A-Za-z0-9.\-]+(?::\d{1,5})?(?:/[A-Za-z0-9._~%/\-]*)?", url):
            problems.append(f"{name} https:// bilan boshlanadigan manzil bo'lsin")
            url = None
        bases[kind] = url.rstrip("/") if url else None
    try:
        retry = _int("AI_FAILOVER_RETRY_MIN", 30, 1, 1440)
    except ConfigError as exc:
        problems.append(str(exc))
        retry = 30
    return {
        "ai_backups": tuple(backups),
        "openai_models": models["openai"],
        "gemini_models": models["gemini"],
        "ai_retry_minutes": retry,
        "ai_backup_stream": _bool("AI_BACKUP_STREAM", True),
        "openai_base_url": bases["openai"],
        "gemini_base_url": bases["gemini"],
        "ai_problem": "; ".join(dict.fromkeys(problems)) or None,
    }


def _instabot_settings() -> dict:
    """TTA Instagram boti (v1.21) — ixtiyoriy: xato yozilsa bot to'xtamaydi, /instagram sababini aytadi."""
    raw_url, key = _env("INSTABOT_URL"), _env("INSTABOT_KEY")
    problems: list[str] = []
    url = None
    if raw_url:
        candidate = raw_url.rstrip("/").removesuffix("/trainer").rstrip("/")
        if re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[A-Za-z0-9._~%/-]*)?", candidate):
            url = candidate
        else:
            problems.append("INSTABOT_URL — Instagram boti manzili bo'lsin (masalan https://bepulkurs.uz/instabot)")
    if key and not re.fullmatch(r"\S{8,256}", key):
        problems.append("INSTABOT_KEY ko'rinishi noto'g'ri — Instagram botining TRAINER_WEB_KEY qiymatini to'liq yozing")
        key = None
    if raw_url and not _env("INSTABOT_KEY"):
        problems.append(f"INSTABOT_KEY {INCOMPLETE}")
    if _env("INSTABOT_KEY") and not raw_url:
        problems.append(f"INSTABOT_URL {INCOMPLETE}")
    connected = bool(url and key)
    return {
        "instabot_url": url if connected else None,
        "instabot_key": key if connected else None,
        "instabot_problem": "; ".join(problems) or None,
    }


def _meta_settings() -> dict:
    """Meta Ads (v1.16) — ixtiyoriy integratsiya: xato yozilsa bot to'xtamaydi, faqat ulanmagan bo'ladi va /reklama
    sababini aytadi (ConfigError bot ishga tushishiga to'sqinlik qilardi)."""
    token, raw_account = _env("META_ACCESS_TOKEN"), _env("META_AD_ACCOUNT_ID")
    problems: list[str] = []
    account = None
    if raw_account:
        digits = raw_account.lower().removeprefix("act_").strip()
        if digits.isdigit():
            account = f"act_{digits}"
        else:
            problems.append("META_AD_ACCOUNT_ID — reklama kabineti raqami bo'lsin (masalan act_1234567890)")
    if token and not re.fullmatch(r"[A-Za-z0-9_.|-]{20,}", token):
        problems.append("META_ACCESS_TOKEN ko'rinishi noto'g'ri — Meta bergan tokenni to'liq, bo'shliqsiz yozing")
        token = None
    if token and not raw_account:
        problems.append(f"META_AD_ACCOUNT_ID {INCOMPLETE}")
    if raw_account and not _env("META_ACCESS_TOKEN"):
        problems.append(f"META_ACCESS_TOKEN {INCOMPLETE}")
    version = _env("META_API_VERSION", META_API_VERSION)
    if not re.fullmatch(r"v\d{1,3}\.\d{1,2}", version):
        problems.append(f"META_API_VERSION — masalan {META_API_VERSION}")
        version = META_API_VERSION
    connected = bool(token and account)
    return {
        "meta_access_token": token if connected else None,
        "meta_ad_account_id": account if connected else None,
        "meta_app_secret": _env("META_APP_SECRET") if connected else None,
        "meta_api_version": version,
        "meta_problem": "; ".join(problems) or None,
    }
