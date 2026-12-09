"""Botni yig'ish va ishga tushirish."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.types import BotCommandScopeChat, MenuButtonDefault, MenuButtonWebApp, User, WebAppInfo

from . import aikeys, branding, envconf, envfile, logbuf, reports, scheduler, server, webapp
from .claude import ClaudeService
from .config import ConfigError, Settings, load_settings
from .config import data_dir as env_data_dir
from .db import Database
from .filestore import FileStore
from .github import GitHubClient
from .handlers import COMMANDS, OWNER_COMMANDS, AccessMiddleware, AppContext, build_router
from .models import label
from .prompt import PromptLoader
from .rules import RuleBook
from .server import missing_libraries
from .updater import UpdateManager

UPDATE_CHECK_DEFAULT_TIME = "03:30"  # BACKUP_TIME o'chiq bo'lsa, GitHub tekshiruvi shu vaqtda
CONNECT_ATTEMPTS = 10

log = logging.getLogger("bot")

APP_DIR = Path(__file__).resolve().parent.parent  # /app: bot/, prompts/, VERSION, launcher.py


def build_dispatcher(ctx: AppContext) -> Dispatcher:
    dp = Dispatcher(ctx=ctx)
    access = AccessMiddleware()
    dp.message.outer_middleware(access)
    dp.callback_query.outer_middleware(access)
    if ctx.reports is None:
        ctx.reports = reports.ReportService(ctx)
    if ctx.rules is None:  # v1.19: egasi qoidalari — hamma AI chaqiruviga (ClaudeService._system)
        ctx.rules = RuleBook(ctx.db)
    ctx.claude.rules = ctx.rules
    # Hisobot routeri birinchi: guruh yangilanishlari va /hisobot, /guruhlar (asosiy routerdagi «noma'lum buyruq»dan oldin)
    dp.include_router(reports.build_router())
    dp.include_router(build_router())
    ctx.dispatcher = dp
    return dp


def build_claude(settings: Settings) -> ClaudeService:
    return ClaudeService(
        api_key=settings.anthropic_api_key,
        max_tokens=settings.max_tokens,
        web_search_tool=settings.web_search_tool,
        web_search_max_uses=settings.web_search_max_uses,
        cache_ttl=settings.cache_ttl,
        search_city=settings.search_city,
        search_country=settings.search_country,
        timezone=settings.timezone,
        # v1.22 — zaxira AI: asosiy kalit ishlamasa navbat bilan zaxira Claude → OpenAI → Gemini
        backups=settings.ai_backups,
        openai_models=settings.openai_models,
        gemini_models=settings.gemini_models,
        retry_minutes=settings.ai_retry_minutes,
        backup_stream=settings.ai_backup_stream,
        base_urls={kind: url for kind, url in (("openai", settings.openai_base_url), ("gemini", settings.gemini_base_url))
                   if url},
    )


def owner_notifier(bot: Bot, owner_ids: frozenset[int]):
    """AI kalitlari navbati (bot/providers.py) egasiga shu orqali xabar beradi: zaxiraga o'tildi, asosiyga qaytildi."""
    async def notify(text: str) -> None:
        for owner_id in sorted(owner_ids):
            with contextlib.suppress(TelegramAPIError):
                await bot.send_message(owner_id, text, parse_mode="HTML")
    return notify


async def connect(bot: Bot, owner_ids: frozenset[int] = frozenset(), attempts: int = CONNECT_ATTEMPTS) -> User:
    """Telegram'ga ulanish: tarmoq uzilsa, Telegram serveri vaqtincha xato bersa (5xx) yoki «kuting» desa (429) —
    bir necha marta qayta urinadi (jami ~4 daqiqa): vaqtinchalik nosozlik tufayli yaxshi yangilanish qaytarilmasin."""
    me: User | None = None
    for attempt in range(1, attempts + 1):
        try:
            await bot.set_my_commands(COMMANDS)
            me = await bot.get_me()
            break
        except TelegramUnauthorizedError as exc:
            raise ConfigError("TELEGRAM_BOT_TOKEN noto'g'ri — @BotFather'dan olingan tokenni tekshiring") from exc
        except TelegramRetryAfter as exc:
            if attempt == attempts:
                raise
            log.warning("Telegram kutishni so'radi (%s/%s): %s s", attempt, attempts, exc.retry_after)
            await asyncio.sleep(min(exc.retry_after, 60) + 1)
        except (TelegramNetworkError, TelegramServerError) as exc:
            if attempt == attempts:
                raise
            log.warning("Telegram'ga ulanib bo'lmadi (%s/%s): %s", attempt, attempts, exc)
            await asyncio.sleep(5 * attempt)
    if me is None:
        raise RuntimeError("unreachable")
    for owner_id in sorted(owner_ids):
        # Admin buyruqlari faqat egasining menyusida ko'rinadi
        with contextlib.suppress(TelegramAPIError):
            await bot.set_my_commands(OWNER_COMMANDS, scope=BotCommandScopeChat(chat_id=owner_id))
    return me


async def apply_menu_button(bot: Bot, webapp_url: str | None) -> None:
    """Chatning pastki chap burchagidagi menyu tugmasi: Mini App ulangan bo'lsa — «Ilova», aks holda buyruqlar."""
    with contextlib.suppress(TelegramAPIError):
        if webapp_url:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Ilova", web_app=WebAppInfo(url=webapp_url)))
        else:
            await bot.set_chat_menu_button(menu_button=MenuButtonDefault())


async def announce_after_probation(bot: Bot, ctx: AppContext, delay: float) -> None:
    """Hammasi ishga tushib, bot `delay` soniya (UPDATE_PROBATION) ishlab turgach — yangilanish muvaffaqiyatli
    (pending.json o'chadi). Undan oldin yiqilsa, launcher eski versiyani tiklaydi."""
    updater = ctx.updater
    if updater is not None and updater.pending_file.exists():
        await asyncio.sleep(delay)
    try:
        await announce_update(bot, ctx)
    except Exception:  # noqa: BLE001 — xabar yuborilmasa ham bot ishlayversin
        log.exception("Yangilanish natijasini yakunlashda xato")


async def announce_update(bot: Bot, ctx: AppContext) -> None:
    """Yangilanish yoki avtomatik tiklash natijasini egasiga yozadi."""
    if ctx.updater is None:
        return
    notice = ctx.updater.finalize()
    if notice is None:
        return
    log.info("Yangilanish natijasi: %s", notice.text.splitlines()[0])
    text = notice.text
    missing = missing_libraries()
    if missing:
        text += (
            f"\n\n⚠️ Kutubxonalar o'rnatilmadi: {', '.join(missing)} — fayl yaratish (PDF, taqdimot, grafik) "
            "ishlamaydi. Serverda: docker compose up -d --build"
        )
    targets = [notice.chat_id] if notice.chat_id else sorted(ctx.settings.owner_ids)
    for chat_id in targets:
        with contextlib.suppress(TelegramAPIError):
            await bot.send_message(chat_id=chat_id, text=text)


async def send_notes(bot: Bot, ctx: AppContext, notes: list[envconf.Note]) -> None:
    """Ishga tushgandan keyingi xabarlar (v1.23): «bot qayta ishga tushdi», «xato sozlamadan qaytildi» — so'ragan
    egaga, u noma'lum bo'lsa hamma egaga. Oddiy matn: xato matni HTML'ni buzmasin."""
    for note in notes:
        targets = [note.chat_id] if note.chat_id else sorted(ctx.settings.owner_ids)
        for chat_id in targets:
            with contextlib.suppress(TelegramAPIError):
                await bot.send_message(chat_id=chat_id, text=note.text)


def load_checked_settings() -> tuple[Settings, list[envconf.Note]]:
    """.env ni qayta o'qib (fayl ustun), sozlamalarni tekshiradi. Bot o'zi yozgan sozlama (Mini App, /sozlama) bilan
    ishga tushib bo'lmasa — oldingi .env tiklanadi va egasiga yoziladigan xabar qaytadi (v1.23)."""
    before = dict(os.environ)
    refreshed = envfile.load()
    if refreshed:
        log.info(".env dan yangilangan sozlamalar: %s ta", len(refreshed))
    try:
        settings = load_settings()
    except ConfigError as exc:
        note = envconf.recover(str(exc), env_data_dir())
        if note is None:
            raise  # faylni bot yozmagan (qo'lda tahrirlangan) — egasi serverda tuzatadi
        log.error("Yangi sozlamalar bilan ishga tushib bo'lmadi (%s) — oldingi .env tiklandi", exc)
        os.environ.clear()
        os.environ.update(before)
        envfile.load()
        return load_settings(), [note]
    envconf.confirm(settings.db_path.resolve().parent)  # hozirgi .env ishladi — «sinovdagi o'zgarish» belgisi kerak emas
    return settings, []


def start_backup_job(bot: Bot, ctx: AppContext) -> scheduler.DailyJob | None:
    """Avtomatik zaxira: haftada bir marta (BACKUP_DAY, standart dushanba; «har kuni» ham mumkin) BACKUP_TIME da
    egasiga bot.db nusxasi; o'tkazib yuborilgan bo'lsa — ishga tushganda."""
    at = ctx.settings.backup_time
    if not at:
        return None
    owners = sorted(ctx.settings.owner_ids)
    weekday = ctx.settings.backup_day
    title = "Kunlik zaxira" if weekday is None else "Haftalik zaxira"

    async def run_backup(reason: str = title) -> None:
        await scheduler.send_backup(bot, ctx.db, ctx.settings.db_path, owners, ctx.settings.timezone, reason=reason)

    async def catch_up() -> None:
        if await scheduler.missed_backup(ctx.db, ctx.settings.timezone, at, weekday):
            await run_backup(f"{title} (kechikkan)")

    job = scheduler.DailyJob("backup", at, ctx.settings.timezone, run_backup, weekday=weekday)
    job.start(catch_up)
    return job


def start_update_check_job(bot: Bot, ctx: AppContext) -> scheduler.DailyJob | None:
    """Har kuni (zaxira vaqtida) GitHub'da yangi versiya bormi — bo'lsa egasiga bir marta xabar."""
    if ctx.github is None or not ctx.settings.update_check or ctx.updater is None:
        return None
    at = ctx.settings.backup_time or UPDATE_CHECK_DEFAULT_TIME
    owners = sorted(ctx.settings.owner_ids)

    async def run_check() -> None:
        await scheduler.check_update(bot, ctx.db, ctx.github, ctx.updater.version, owners, ctx.settings.timezone)

    async def catch_up() -> None:
        if await scheduler.missed_update_check(ctx.db, ctx.settings.timezone, at):
            await run_check()

    job = scheduler.DailyJob("update-check", at, ctx.settings.timezone, run_check)
    job.start(catch_up)
    return job


async def run() -> bool:
    """Botni ishlatadi. True — qayta ishga tushirish so'ralgan (yangilanish o'rnatildi)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # HTTP so'rovlar logi to'liq URL'ni yozadi (havoladagi tokenlar, GitHub imzoli manzillari) — faqat ogohlantirishlar
    for name in ("httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logs = logbuf.install()  # v1.23: loglar xotirada ham turadi (Mini App → Server → Loglar, /loglar)
    try:
        return await _run(logs)
    finally:
        logging.getLogger().removeHandler(logs)
        logs.close()


async def _run(logs: logbuf.LogBuffer) -> bool:
    # .env qayta o'qiladi (fayl ustun): bot o'zi yozgan sozlamalar — /ai_kalit bilan qo'shilgan zaxira kalit, Mini App
    # yoki /sozlama bilan o'zgartirilgan qiymat — konteynerni qayta yaratmasdan ham kuchga kiradi
    settings, notes = load_checked_settings()
    logs.masker.refresh()
    logs.attach(settings.db_path.resolve().parent / "logs", settings.timezone)
    db = await Database.open(settings.db_path)
    # Baza ochilgach har qanday xato ham uni yopsin: aks holda aiosqlite oqimi jarayonni osib qo'yadi
    # va launcher buzilgan yangilanishni orqaga qaytara olmaydi
    bot: Bot | None = None
    claude: ClaudeService | None = None
    try:
        claude = build_claude(settings)
        data_dir = settings.db_path.resolve().parent
        ctx = AppContext(
            settings=settings,
            db=db,
            claude=claude,
            prompt=PromptLoader(settings.system_prompt_path, settings.timezone),
            updater=UpdateManager(app_dir=APP_DIR, data_dir=data_dir),
            files=FileStore(db, data_dir / "files", settings.files_max_bytes),
            github=GitHubClient(settings.github_repo, settings.github_token, settings.github_branch) if settings.github_repo else None,
            logs=logs,
            env_boot=envconf.snapshot(),  # shu holatdan farq qilgan sozlama — «qayta ishga tushirishni kutmoqda»
        )
        bot = Bot(settings.telegram_token, default=DefaultBotProperties(link_preview_is_disabled=True))
        claude.chain.notify = owner_notifier(bot, settings.owner_ids)
        await aikeys.restore_prefer(ctx)
        dp = build_dispatcher(ctx)
        me = await connect(bot, settings.owner_ids)
        ctx.reports.set_bot_info(me)
        restarted = server.boot_note(ctx)  # /qayta_ishga yoki ilovadagi «Qayta ishga tushirish»dan keyin — «tayyor»
        await send_notes(bot, ctx, notes + ([restarted] if restarted is not None else []))
        log.info(
            "Bot ishga tushdi: @%s · v%s · standart model: %s · egalari: %s",
            me.username,
            ctx.updater.version,
            label(settings.default_model),
            ", ".join(str(i) for i in sorted(settings.owner_ids)),
        )
        if ctx.github is not None:
            log.info(
                "GitHub'dan yangilash: %s (token: %s, kunlik tekshiruv: %s)",
                ctx.github.repo, "bor" if ctx.github.has_token else "yo'q", "on" if settings.update_check else "off",
            )
        if missing_libraries():
            log.warning("Kutubxonalar yo'q: %s (pip install -r requirements.txt)", ", ".join(missing_libraries()))
        backups = claude.chain.backups
        log.info("Zaxira AI: %s", ", ".join(p.title for p in backups) if backups else "yo'q (/ai_kalit bilan qo'shiladi)")
        if settings.ai_problem:
            log.warning("Zaxira AI sozlamasi: %s", settings.ai_problem)
        try:
            await branding.apply_profile(bot, db)  # tavsif va profil rasmi (faqat o'zgarganda)
        except Exception:  # noqa: BLE001 — ko'rinish botning ishlashiga xalaqit bermasin
            log.exception("Bot profilini o'rnatishda xato")
        await apply_menu_button(bot, settings.webapp_url)
        web_server = None
        if settings.webapp_url:
            try:
                web_server = await webapp.start_webapp(ctx, bot)
            except OSError:
                log.exception("Mini App serveri ishga tushmadi (port %s band?)", settings.webapp_port)
        jobs = [job for job in (start_backup_job(bot, ctx), start_update_check_job(bot, ctx)) if job is not None]
        ctx.reports.start(bot)  # izohlar tahlili, kunlik hisobot, belgilanmagan lid eslatmasi
        # Yangilanish faqat hammasi ishga tushib, bot biroz ishlab turgach «muvaffaqiyatli» bo'ladi: undan oldingi har
        # qanday yiqilishda pending.json qoladi va launcher eski versiyani tiklaydi
        announcer = asyncio.create_task(announce_after_probation(bot, ctx, settings.update_probation),
                                        name="update-probation")
        try:
            await dp.start_polling(bot)
        finally:
            announcer.cancel()
            await ctx.reports.stop()
            for job in jobs:
                await job.stop()
            await webapp.stop_webapp(web_server)
    finally:
        await db.close()
        if bot is not None:
            await bot.session.close()
        if claude is not None:
            with contextlib.suppress(Exception):
                await claude.close()
    return ctx.restart_requested
