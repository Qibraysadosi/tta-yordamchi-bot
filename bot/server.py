"""Server boshqaruvi (v1.23): holat, loglar, qayta ishga tushirish va yangilanishni o'rnatish.

Bitta mantiq ikki joyda ishlatiladi: chatdagi /server, /loglar, /qayta_ishga (bot/handlers.py) va Mini App → Admin →
Server (bot/webapp.py). Bot serverga hech qanday buyruq yubormaydi: «qayta ishga tushirish» — jarayon 75 kodi bilan
chiqadi va launcher.py uni qaytadan ishga tushiradi (yangilanishdagi kabi)."""
from __future__ import annotations

import asyncio
import contextlib
import html
import importlib.util
import json
import logging
import os
import platform
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from . import envconf, scheduler
from .envconf import Note
from .github import is_newer
from .logbuf import LEVELS, Entry
from .updater import StagedUpdate

if TYPE_CHECKING:
    from .handlers import AppContext

log = logging.getLogger(__name__)

STARTED = time.time()  # jarayon ishga tushgan vaqt (/health dagi «boot» — ilova qayta ishga tushganini shundan biladi)
RESTART_MARKER = "restart.json"  # data/update: kim va qachon qayta ishga tushirdi — tayyor bo'lgach unga yoziladi
SCAN_LIMIT = 50_000  # data/ hajmini sanashda ko'pi bilan shuncha fayl ko'riladi
CHAT_LOG_LINES = 25
CHAT_LOG_CHARS = 3600
RECENT = 24 * 3600  # ogohlantirish va xatolar shu davr uchun sanaladi — eski xato belgisi abadiy osilib turmasin
MAX_CHANGED = 40  # ilovaga yuboriladigan o'zgargan fayllar ro'yxati

# Fayl yaratish vositalari uchun kutubxonalar (modul nomi → pip paketi); yo'qligi botni to'xtatmaydi
OPTIONAL_LIBRARIES = {"fpdf": "fpdf2", "pptx": "python-pptx", "pypdf": "pypdf", "matplotlib": "matplotlib"}
LEVEL_MARK = {"error": "🔴", "warning": "⚠️", "info": "▫️", "debug": "▫️"}


def missing_libraries() -> list[str]:
    return [package for module, package in OPTIONAL_LIBRARIES.items() if importlib.util.find_spec(module) is None]


class UpdateStale(Exception):
    """Tasdiqlanayotgan yangilanish allaqachon bekor qilingan yoki boshqasi bilan almashgan."""


class BotBusy(Exception):
    """Hozir javob yozilmoqda — qayta ishga tushirib bo'lmaydi."""


@dataclass
class Outcome:
    ok: bool
    text: str
    code: str = ""


def esc(text: Any) -> str:
    return html.escape(str(text), quote=False)


def data_dir(ctx: "AppContext") -> Path:
    return ctx.settings.db_path.resolve().parent


def busy(ctx: "AppContext") -> int:
    """Hozir yozilayotgan javoblar soni."""
    return sum(1 for task in ctx.active.values() if not task.done())


# ---------------------------------------------------------------------- ko'rinish yordamchilari
def human_size(size: float | None) -> str:
    if size is None:
        return "?"
    for unit, scale in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{int(size)} B"


def human_duration(seconds: float) -> str:
    seconds = max(int(seconds), 0)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days} kun {hours} soat" if hours else f"{days} kun"
    if hours:
        return f"{hours} soat {minutes} daq" if minutes else f"{hours} soat"
    if minutes:
        return f"{minutes} daq"
    return f"{secs} soniya"


# ---------------------------------------------------------------------- holat
def _memory() -> int | None:
    """Jarayon egallagan xotira (bayt) — Linux'da /proc dan; bilib bo'lmasa None."""
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _sizes(db_path: Path, folder: Path) -> dict[str, int | None]:
    """Baza, data/ papkasi va disk hajmlari (sinxron — alohida oqimda chaqiriladi)."""
    database = 0
    for suffix in ("", "-wal"):
        with contextlib.suppress(OSError):
            database += db_path.with_name(db_path.name + suffix).stat().st_size
    total, seen, stack = 0, 0, [folder]
    while stack and seen < SCAN_LIMIT:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    seen += 1
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    try:
        usage = shutil.disk_usage(folder)
        free, capacity = usage.free, usage.total
    except OSError:
        free = capacity = None
    return {"db": database, "data": total, "disk_free": free, "disk_total": capacity}


async def newer_version(ctx: "AppContext") -> str | None:
    """Kunlik tekshiruv topgan, hali o'rnatilmagan yangi versiya (GitHub'ga so'rov yuborilmaydi)."""
    if ctx.github is None or ctx.updater is None:
        return None
    known = await ctx.db.get_config(scheduler.UPDATE_NOTIFIED_KEY)
    return known if known and is_newer(known, ctx.updater.version) else None


def recent_counts(ctx: "AppContext") -> dict[str, int] | None:
    """So'nggi 24 soatdagi (shu ishga tushirishdagi) ogohlantirish va xatolar soni; bufer ulanmagan — None."""
    logs = getattr(ctx, "logs", None)
    return logs.counts(time.time() - RECENT) if logs is not None else None


async def brief(ctx: "AppContext") -> dict:
    """Admin bosh ekrani uchun qisqa holat."""
    return {"uptime": int(time.time() - STARTED), "logs": recent_counts(ctx),
            "newer": await newer_version(ctx), "pending": envconf.pending(ctx)}


async def status(ctx: "AppContext") -> dict:
    """Server holati: versiya, ishlash vaqti, hajmlar, zaxira, yangilanish manbai, loglar va kutilayotgan sozlamalar."""
    settings, updater = ctx.settings, ctx.updater
    tz = ZoneInfo(settings.timezone)
    sizes = await asyncio.to_thread(_sizes, settings.db_path, data_dir(ctx))
    versions = await asyncio.to_thread(updater.backup_versions) if updater is not None else []
    current = updater.version if updater is not None else "?"
    github = None
    if ctx.github is not None:
        github = {"repo": ctx.github.repo, "branch": settings.github_branch, "check": bool(settings.update_check),
                  "newer": await newer_version(ctx)}
    return {
        "version": current,
        "boot": int(STARTED),
        "started_at": datetime.fromtimestamp(STARTED, tz).strftime("%Y-%m-%dT%H:%M:%S"),
        "uptime": int(time.time() - STARTED),
        "python": platform.python_version(),
        "memory": _memory(),
        "db_size": sizes["db"], "data_size": sizes["data"],
        "disk_free": sizes["disk_free"], "disk_total": sizes["disk_total"],
        "backup": {
            "time": settings.backup_time,
            "label": scheduler.schedule_label(settings.backup_time, settings.backup_day) if settings.backup_time else None,
            "last": await ctx.db.get_config(scheduler.BACKUP_STAMP_KEY),
        },
        "versions": [
            {"version": version, "created_at": created.astimezone(tz).strftime("%Y-%m-%dT%H:%M:%S") if created else None}
            for version, created in versions
        ],
        "github": github,
        "busy": busy(ctx),
        "pending": envconf.pending(ctx),
        "logs": recent_counts(ctx),
        "libraries": missing_libraries(),
        "restarting": bool(ctx.restart_requested),
        "timezone": settings.timezone,
        "webapp_url": settings.webapp_url,
    }


def status_text(data: dict) -> str:
    """/server javobi (HTML)."""
    started = datetime.strptime(data["started_at"], "%Y-%m-%dT%H:%M:%S")
    lines = [
        "🖥 <b>Server</b>",
        "",
        f"🏷 Versiya: <b>v{esc(data['version'])}</b> · Python {esc(data['python'])}",
        f"⏱ Ishlayapti: <b>{human_duration(data['uptime'])}</b> ({started:%d.%m %H:%M} dan)",
        f"💾 Baza: {human_size(data['db_size'])} · data/ papkasi: {human_size(data['data_size'])}",
    ]
    if data["disk_free"] is not None:
        lines.append(f"🗄 Disk: {human_size(data['disk_free'])} bo'sh (jami {human_size(data['disk_total'])})")
    if data["memory"]:
        lines.append(f"🧠 Xotira: {human_size(data['memory'])}")
    backup = data["backup"]
    if backup["label"]:
        lines.append(f"📦 Zaxira: {esc(backup['label'])}" + (f" · oxirgisi {esc(backup['last'])}" if backup["last"] else ""))
    else:
        lines.append("📦 Avtomatik zaxira o'chiq — qo'lda: /zaxira")
    github = data["github"]
    if github:
        line = f"🐙 Yangilanish: {esc(github['repo'])} ({esc(github['branch'])})"
        if github["newer"]:
            line += f" · 🆕 v{esc(github['newer'])} bor — /yangilash github"
        elif github["check"]:
            line += " · har kuni tekshiriladi"
        lines.append(line)
    if data["versions"]:
        lines.append(f"↩️ Qaytish mumkin: v{esc(data['versions'][0]['version'])} — /qaytarish")
    if data["logs"] is not None:
        counts = data["logs"]
        lines.append(f"📜 Loglar (24 soat): {counts['warnings']} ta ogohlantirish, {counts['errors']} ta xato — /loglar")
    if data["libraries"]:
        lines.append(f"⚠️ Kutubxonalar yo'q: {esc(', '.join(data['libraries']))}")
    if data["busy"]:
        lines.append(f"✍️ Hozir {data['busy']} ta javob yozilmoqda")
    if data["pending"]:
        lines += ["", f"⟳ Kuchga kirmagan sozlamalar: {esc(', '.join(data['pending']))} — /qayta_ishga"]
    return "\n".join(lines)


# ---------------------------------------------------------------------- loglar
def entry_payload(ctx: "AppContext", entry: Entry) -> dict:
    return {"id": entry.id, "time": ctx.logs.when(entry), "level": entry.level_name, "name": entry.name,
            "text": entry.text, "old": entry.old}


def logs_payload(ctx: "AppContext", level: str = "all", query: str = "", limit: int = 200) -> dict:
    logs = getattr(ctx, "logs", None)
    if logs is None:
        return {"available": False, "items": [], "counts": {"warnings": 0, "errors": 0}, "level": "all"}
    level = level if level in LEVELS else "all"
    return {
        "available": True,
        "level": level,
        "items": [entry_payload(ctx, entry) for entry in logs.select(level, query, limit)],
        "counts": recent_counts(ctx),
    }


def _brief(entry: Entry, limit: int = 320) -> str:
    """Bitta yozuv bir-ikki qatorda: birinchi qator va (xato izi bo'lsa) oxirgi qator — xatoning o'zi."""
    rows = [row for row in entry.text.splitlines() if row.strip()]
    text = rows[0] if rows else ""
    if len(rows) > 1:
        text += " ↳ " + rows[-1].strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def logs_text(ctx: "AppContext", level: str = "warn") -> str:
    """/loglar javobi (HTML): oxirgi ogohlantirish va xatolar (yoki hammasi) — qisqa ko'rinishda."""
    logs = getattr(ctx, "logs", None)
    if logs is None:
        return "📜 Loglar buferi ulanmagan — serverda: docker compose logs --tail=200"
    counts = recent_counts(ctx)
    head = f"📜 <b>Loglar</b> — so'nggi 24 soatda {counts['warnings']} ta ogohlantirish, {counts['errors']} ta xato"
    chosen: list[str] = []
    used = 0
    for entry in reversed(logs.select(level, limit=CHAT_LOG_LINES)):
        mark = LEVEL_MARK.get(entry.level_name, "▫️")
        row = f"<code>{logs.when(entry)[5:16].replace('T', ' ')}</code> {mark} {esc(entry.name)}: {esc(_brief(entry))}"
        if used + len(row) > CHAT_LOG_CHARS:
            break
        chosen.append(row)
        used += len(row) + 1
    if not chosen:
        body = "Ogohlantirish va xatolar yo'q ✅" if level != "all" else "Hali yozuv yo'q."
    else:
        body = "\n".join(reversed(chosen))
    tail = "To'liq fayl: /loglar fayl" + (" · hamma yozuvlar: /loglar hammasi" if level != "all" else "")
    return f"{head}\n\n{body}\n\n{tail}"


def logs_file(ctx: "AppContext") -> tuple[bytes, str] | None:
    """Butun bufer matn fayl sifatida (maxfiy qiymatlar yozilayotgandayoq yopilgan)."""
    logs = getattr(ctx, "logs", None)
    if logs is None:
        return None
    text = logs.text()
    if not text:
        return None
    return text.encode("utf-8"), f"bot-log-{ctx.now():%Y%m%d-%H%M}.txt"


# ---------------------------------------------------------------------- qayta ishga tushirish
def _write_marker(ctx: "AppContext", uid: int, names: list[str]) -> None:
    folder = data_dir(ctx) / "update"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / RESTART_MARKER).write_text(json.dumps({
            "chat_id": uid, "settings": names, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:  # belgi yozilmasa ham qayta ishga tushadi — faqat «tayyor» xabari kelmaydi
        log.warning("Qayta ishga tushirish belgisini yozib bo'lmadi: %s", type(exc).__name__)


def schedule_restart(ctx: "AppContext") -> asyncio.Task:
    """Qayta ishga tushirishni fon vazifasida boshlaydi: so'rovga (Mini App) javob yuborib ulgursin."""
    ctx.restart_requested = True
    task = asyncio.create_task(ctx.request_restart(), name="restart")
    ctx.restart_task = task  # havola saqlanadi — vazifa tugamay turib yig'ib olinmasin
    return task


async def restart(ctx: "AppContext", uid: int, *, force: bool = False) -> Outcome:
    """Botni qayta ishga tushiradi (10–30 soniya). force — yozilayotgan javoblar to'xtatiladi."""
    if ctx.restart_requested:
        return Outcome(False, "Bot allaqachon qayta ishga tushmoqda.", "restarting")
    active = busy(ctx)
    if active and not force:
        return Outcome(False, f"Hozir {active} ta javob yozilmoqda — tugagach qayta urinib ko'ring.", "busy")
    for task in list(ctx.active.values()):
        if not task.done():
            task.cancel()
    names = envconf.pending(ctx)
    _write_marker(ctx, uid, names)
    log.info("Qayta ishga tushirish so'raldi (%s)%s", uid, f": {', '.join(names)}" if names else "")
    schedule_restart(ctx)
    return Outcome(True, "Bot qayta ishga tushmoqda — 10–30 soniya. Tayyor bo'lgach chatga yozaman.")


def boot_note(ctx: "AppContext") -> Note | None:
    """Bot ishga tushgach: qayta ishga tushirishni so'ragan egaga «tayyor» xabari (belgi bir marta o'qiladi)."""
    marker = data_dir(ctx) / "update" / RESTART_MARKER
    try:
        info = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    finally:
        with contextlib.suppress(OSError):
            marker.unlink(missing_ok=True)
    if not isinstance(info, dict):
        return None
    version = ctx.updater.version if ctx.updater is not None else "?"
    text = f"✅ Bot qayta ishga tushdi · v{version}"
    try:
        took = time.time() - datetime.fromisoformat(str(info.get("time"))).timestamp()
        if 0 <= took < 3600:
            text += f" ({human_duration(took)}da)"
    except (TypeError, ValueError):
        pass
    names = [str(name) for name in info.get("settings") or []]
    if names:
        text += f"\n⚙️ Kuchga kirgan sozlamalar: {', '.join(names)}"
    chat_id = info.get("chat_id")
    return Note(chat_id if isinstance(chat_id, int) else None, text)


# ---------------------------------------------------------------------- yangilanish
async def check_update(ctx: "AppContext") -> dict:
    """GitHub'dagi so'nggi versiya (yuklamaydi). GitHubError — chaqiruvchida."""
    current = ctx.updater.version
    release = await ctx.github.latest()
    return {
        "current": current, "latest": release.version, "label": release.label,
        "newer": is_newer(release.version, current), "same": release.version == current,
    }


def staged_payload(staged: StagedUpdate) -> dict:
    """Tasdiq kutayotgan yangilanish (yoki oldingi versiyaga qaytish) — ilovadagi tasdiq oynasi uchun."""
    older = (not staged.is_restore and bool(staged.source) and staged.version != staged.current_version
             and not is_newer(staged.version, staged.current_version))
    return {
        "id": staged.id, "version": staged.version, "current": staged.current_version, "restore": staged.is_restore,
        "source": staged.source, "files": len(staged.files), "changed": staged.changed[:MAX_CHANGED],
        "changed_total": len(staged.changed), "skipped": len(staged.skipped), "notes": staged.notes,
        "requirements": staged.requirements_changed, "same": staged.version == staged.current_version, "older": older,
    }


async def install(ctx: "AppContext", uid: int, stage_id: str) -> StagedUpdate:
    """Tasdiqlangan yangilanishni (yoki qaytishni) o'rnatadi. Qayta ishga tushirish — chaqiruvchida.
    UpdateStale — so'rov eskirgan; BotBusy — javob yozilmoqda; boshqa xato — o'rnatib bo'lmadi (eski versiya joyida)."""
    staged = ctx.staged.get(uid)
    if staged is None or staged.id != stage_id:
        raise UpdateStale
    if busy(ctx):
        raise BotBusy
    ctx.staged.pop(uid, None)
    async with ctx.staging_lock:  # boshqa arxiv ochilayotganda staging papkasi o'chib ketmasin
        await asyncio.to_thread(ctx.updater.apply, staged, chat_id=uid)
    log.info("%s: v%s → v%s (%s)", "Oldingi versiyaga qaytildi" if staged.is_restore else "Yangilanish o'rnatildi",
             staged.current_version, staged.version, uid)
    return staged
