"""Zaxira AI kalitlarini boshqarish (v1.22): holat, qo'shish, olib tashlash, tartib va to'liq sinov.

Bitta mantiq ikki joyda ishlatiladi: Telegram'dagi /ai_kalit (bot/handlers.py) va Mini App → Admin → AI kalitlari
(bot/webapp.py). Kalitlar faqat .env da saqlanadi (bot/envfile.py): bazaga, logga va javob matniga tushmaydi — ekranda
faqat oxirgi 4 belgisi ko'rinadi. Navbat va holat — bot/providers.py, API chaqiruvlari — bot/claude.py."""
from __future__ import annotations

import asyncio
import html
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import envconf, envfile
from .claude import ClaudeError, KeyCheck
from .config import AI_BACKUP_LIMIT, AI_KEY_ENV
from .llm import KEY_SHAPE, KIND_TITLES, KINDS, detect_kind
from .models import Usage, label
from .providers import LONG, Failure, Provider

if TYPE_CHECKING:
    from .handlers import AppContext

log = logging.getLogger(__name__)

CONFIG_PREFER = "ai_prefer"  # bot_config: egasi «birinchi» qilib qo'ygan kalit belgisi (kalitning o'zi emas)
CONFIG_MAIN_OFF = "ai_main_off"  # v1.26: «1» — asosiy Claude egasi tanlovi bilan o'chirilgan (/ai_kalit openai)
USE_WORDS = ("claude", "openai", "gemini")  # /ai_kalit openai | gemini | claude — qaysi AI javob beradi
TEST_TIMEOUT = 240.0  # bitta sinov so'rovi shundan uzoq kutilmaydi
CHECK_TIMEOUT = 60.0  # yangi kalitni tekshiruvchi qisqa so'rov
TEST_SYSTEM = "Sen sinov yordamchisisan. Juda qisqa va aniq javob ber."
TEST_TOOL = {
    "name": "sinov_kodi",
    "description": "Sinov kodini qaytaradi. Foydalanuvchi sinov kodini so'rasa, albatta shu vositani chaqir.",
    "input_schema": {
        "type": "object",
        "properties": {"sabab": {"type": "string", "description": "Nega chaqirilayotgani (bir-ikki so'z)"}},
        "required": ["sabab"],
    },
}
TOOL_CODE = "KOD-7391"
PDF_WORD = "LOLA-5826"
ALIASES = {"anthropic": "claude", "gpt": "openai", "chatgpt": "openai", "google": "gemini"}
# Zaxira xizmatda model darajasi so'ralgan Claude modelidan olinadi (models.tier): arzon / o'rta / kuchli
TIER_MODELS = ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5")


def esc(text: Any) -> str:
    """Telegram HTML uchun: faqat < > & (apostrof o'zgarmaydi — o'zbekcha matnda ko'p)."""
    return html.escape(str(text), quote=False)


@dataclass
class Outcome:
    ok: bool
    text: str  # HTML (Telegram) — Mini App uni oddiy matnga aylantirib ko'rsatadi


class _Quiet:
    """Sinov so'rovlari uchun jim tinglovchi."""

    async def on_message_start(self, model: str, usage: Any) -> None: ...
    async def on_thinking(self) -> None: ...
    async def on_search(self, query: str | None) -> None: ...
    async def on_text(self, text: str) -> None: ...
    async def on_tool(self, status: str) -> None: ...
    async def on_iteration_done(self, cost: float) -> None: ...


def _models_of(provider: Provider) -> list[str]:
    return [label(name) for name in getattr(provider.client, "models", ())] if provider.kind != "claude" else []


async def overview(ctx: "AppContext") -> dict:
    """Kalitlar holati (Mini App va /ai_kalit): tartib, ishlayaptimi, shu davrdagi sarf."""
    from .handlers import billing_cycle_start  # noqa: PLC0415 — handlers shu modulni import qiladi

    chain = ctx.claude.chain
    since = billing_cycle_start(ctx.now(), ctx.settings.budget_reset_day)
    spend = await ctx.db.spend_by_provider(since)
    rows = []
    for number, row in enumerate(chain.snapshot(), start=1):
        provider = chain.get(row["id"])
        cost, count = spend.get(provider.tag, (0.0, 0))
        rows.append({**row, "n": number, "models": _models_of(provider), "spend": round(cost, 4), "requests": count})
    backup_cost = sum(cost for tag, (cost, _) in spend.items() if tag)
    backup_count = sum(count for tag, (_, count) in spend.items() if tag)
    return {
        "providers": rows,
        "main_off": chain.main_disabled,
        "backups": len(chain.backups),
        "limit": AI_BACKUP_LIMIT,
        "retry_minutes": max(round(chain.retry_seconds / 60), 1),
        "problem": ctx.settings.ai_problem,
        "backup_spend": round(backup_cost, 4),
        "backup_requests": backup_count,
        "kinds": [{"id": kind, "title": KIND_TITLES[kind]} for kind in KINDS],
    }


def _state_line(row: dict) -> str:
    if row.get("off"):
        return "⏸ siz o'chirgansiz (/ai_kalit claude — yoqish)"
    if row["down"]:
        minutes = max(round(row["retry_in"] / 60), 1)
        return f"🔴 {esc(row['reason'] or 'ishlamayapti')} · qayta sinov ≈{minutes} daq"
    if row["ok"]:
        return "🟢 ishlayapti"
    if row["last_error"]:
        return f"🟡 oxirgi xato: {esc(row['last_error'])}"
    return "🟢 ishlayapti" if row["main"] else "⚪️ tayyor (hali ishlatilmagan)"


def status_text(data: dict) -> str:
    """/ai_kalit javobi (HTML)."""
    lines = ["🔑 <b>AI kalitlari</b>", ""]
    for row in data["providers"]:
        title = esc(row["title"])
        head = f"{row['n']}. <b>{title}</b>" + (" ⭐️" if row["preferred"] else "")
        lines.append(f"{head} — {_state_line(row)}")
        details = []
        if row["models"]:
            details.append(" / ".join(esc(name) for name in row["models"]))
        if row["requests"]:
            details.append(f"shu davrda ${row['spend']:.2f} ({row['requests']} so'rov)")
        if details:
            lines.append("    " + " · ".join(details))
    lines.append("")
    chosen = next((row for row in data["providers"] if row["preferred"]), None)
    if data.get("main_off") and chosen is not None:
        lines += [f"🎛 Rejim: savollarga <b>{esc(chosen['title'])}</b> javob beradi — asosiy Claude ishlatilmaydi va "
                  "tekshirilmaydi. Qaytarish: /ai_kalit claude", ""]
    if data["backups"]:
        lines.append(
            "Birinchi kalit javob bermasa (pul tugadi, limit, server band) — bot shu tartibda keyingisiga o'tadi va "
            f"u tuzalgach o'zi qaytadi (har {data['retry_minutes']} daqiqada tekshiradi). Zaxira AI ham internetdan "
            "qidiradi, PDF va rasmlarni o'qiydi, fayl yaratadi."
        )
    else:
        lines.append(
            "Zaxira kalit yo'q: Claude kreditida pul tugasa, bot javob bera olmay qoladi. Zaxira qo'shsangiz — shunday "
            "paytda o'zi boshqa AI bilan ishlab ketadi (internet qidiruvi, PDF va fayllar bilan)."
        )
    if data["problem"]:
        lines += ["", f"⚠️ .env: {esc(data['problem'])}"]
    lines += [
        "",
        "<b>Kalit qo'shish:</b> kalitni shu chatga yuboring (xabar darhol o'chiriladi) — OpenAI (sk-…), Gemini "
        "(AIza… yoki AQ.…) yoki boshqa akkauntdagi Claude kaliti (sk-ant-…). Mini App → Admin → AI kalitlari orqali ham bo'ladi.",
        "/ai_kalit sinov — to'liq tekshiruv: matn, internet qidiruvi, vosita, PDF",
    ]
    if data["backups"]:
        kinds = [kind for kind in ("openai", "gemini") if any(row["kind"] == kind for row in data["providers"])]
        lines += [
            "/ai_kalit ochir 2 — 2-kalitni olib tashlash",
            "/ai_kalit asosiy 2 — 2-kalitni birinchi qilish (Claude zaxirada qoladi; /ai_kalit asosiy — qaytarish)",
        ]
        if kinds:
            lines.append(" · ".join(f"/ai_kalit {kind}" for kind in kinds)
                         + " — faqat shu AI javob bersin (Claude to'xtaydi) · /ai_kalit claude — Claude'ga qaytish")
    return "\n".join(lines)


def find(ctx: "AppContext", ref: str | None) -> Provider | None:
    """Kalit — ro'yxatdagi tartib raqami («2») yoki belgisi (Provider.id) bo'yicha."""
    chain = ctx.claude.chain
    ref = (ref or "").strip()
    if ref.isdigit():
        order = chain.order()
        return order[int(ref) - 1] if 1 <= int(ref) <= len(order) else None
    return chain.get(ref)


def _save(ctx: "AppContext", kind: str) -> str | None:
    """Shu turdagi zaxira kalitlarni .env ga yozadi; yozib bo'lmasa — sababi (kalit xotirada ishlayveradi)."""
    keys = [p.key for p in ctx.claude.chain.providers if p.kind == kind and not p.main]
    change = {AI_KEY_ENV[kind]: ",".join(keys)}
    data = ctx.settings.db_path.resolve().parent
    try:
        envfile.update(change, ctx.env_file, envconf.environ_of(ctx), backup_dir=data / "backups")
    except envfile.EnvFileError as exc:
        log.warning("Zaxira AI kalitini .env ga yozib bo'lmadi: %s", exc)
        return str(exc)
    envconf.keep(data, change)  # v1.23: sozlamalar «sinovda» bo'lsa — kalit ishonchli .env nusxasiga ham yoziladi
    return None


async def add(ctx: "AppContext", raw: str, kind: str | None = None, *, uid: int) -> Outcome:
    """Yangi zaxira kalit: bitta qisqa so'rov bilan sinaladi, .env ga yoziladi va darhol navbatga qo'shiladi."""
    key = (raw or "").strip().strip("'\"`<>")
    if not KEY_SHAPE.match(key):
        return Outcome(False, "Kalit ko'rinishi noto'g'ri — uni to'liq, bo'shliqsiz yuboring.")
    kind = ALIASES.get((kind or "").lower(), (kind or "").lower()) or detect_kind(key)
    if kind not in KINDS:
        return Outcome(False, "Kalit turini aniqlab bo'lmadi. Turini yozing: <code>/ai_kalit openai KALIT</code> "
                              "(yoki gemini, claude).")
    async with ctx.ai_lock:  # ikki marta bosilsa ham kalit bir marta qo'shiladi
        return await _add(ctx, key, kind, uid)


async def _add(ctx: "AppContext", key: str, kind: str, uid: int) -> Outcome:
    chain = ctx.claude.chain
    if any(p.key == key for p in chain.providers):
        return Outcome(False, "Bu kalit allaqachon ishlatilmoqda.")
    if len(chain.backups) >= AI_BACKUP_LIMIT:
        return Outcome(False, f"Zaxira kalitlar soni chegarada ({AI_BACKUP_LIMIT} ta) — avval birortasini olib tashlang.")
    try:
        check = await asyncio.wait_for(ctx.claude.check_key(kind, key, ctx.settings.quick_model), CHECK_TIMEOUT)
    except asyncio.TimeoutError:  # xizmat javob bermayapti: kalit saqlanadi, keyin o'zi sinaladi
        check = KeyCheck(Failure("network", "javob vaqtida kelmadi", short="javob vaqtida kelmadi"), Usage())
    if check.cost:
        await ctx.db.log_usage(uid, check.numbers.model, check.numbers, check.cost)
    failure = check.failure
    if failure is not None and failure.kind == "auth":
        return Outcome(False, f"🔑 {KIND_TITLES[kind]} bu kalitni tanimadi (noto'g'ri yoki bekor qilingan) — qo'shilmadi.")
    provider = ctx.claude.add_backup(kind, key)
    problem = _save(ctx, kind)
    title = esc(provider.title)
    if failure is None:
        text = f"✅ <b>{title}</b> zaxira kalit sifatida qo'shildi — sinov so'roviga javob berdi."
    else:
        text = (f"✅ <b>{title}</b> qo'shildi.\n⚠️ Lekin hozir javob bermadi: {esc(failure.short)}. "
                "Sabab bartaraf bo'lgach o'zi ishlab ketadi.")
    if problem:
        text += (f"\n⚠️ {esc(problem)}. Kalit bot qayta ishga tushguncha ishlaydi — doimiy qolishi uchun "
                 f"serverdagi .env ga <code>{AI_KEY_ENV[kind]}=</code> qatoriga qo'shing.")
    text += "\n\n/ai_kalit sinov — to'liq tekshiruv (matn, internet qidiruvi, vosita, PDF)."
    return Outcome(True, text)


async def remove(ctx: "AppContext", ref: str) -> Outcome:
    async with ctx.ai_lock:
        return await _remove(ctx, ref)


async def _remove(ctx: "AppContext", ref: str) -> Outcome:
    provider = find(ctx, ref)
    if provider is None:
        return Outcome(False, "Bunday kalit yo'q — /ai_kalit ro'yxatidagi raqamni yozing.")
    if provider.main:
        return Outcome(False, "Asosiy Claude kaliti olib tashlanmaydi — u .env dagi ANTHROPIC_API_KEY.")
    await ctx.claude.remove_backup(provider.id)
    if await ctx.db.get_config(CONFIG_PREFER) == provider.id:
        await ctx.db.delete_config(CONFIG_PREFER)
    problem = _save(ctx, provider.kind)
    text = f"🗑 <b>{esc(provider.title)}</b> olib tashlandi."
    if problem:
        text += f"\n⚠️ {esc(problem)} — serverdagi .env dan ham qo'lda o'chiring, aks holda qayta paydo bo'ladi."
    return Outcome(True, text)


async def prefer(ctx: "AppContext", ref: str | None) -> Outcome:
    """Qaysi kalit birinchi sinalishini belgilaydi (ref — raqam yoki belgi; asosiy kalit yoki bo'sh — standart tartib)."""
    chain = ctx.claude.chain
    provider = find(ctx, ref) if ref else chain.main
    if provider is None:
        return Outcome(False, "Bunday kalit yo'q — /ai_kalit ro'yxatidagi raqamni yozing.")
    chain.set_prefer(None if provider.main else provider.id)
    await ctx.db.delete_config(CONFIG_MAIN_OFF)  # «birinchi» — Claude zaxirada qoladi (v1.26 rejimidan farqi)
    if chain.prefer:
        await ctx.db.set_config(CONFIG_PREFER, chain.prefer)
        return Outcome(True, f"⭐️ Endi birinchi bo'lib <b>{esc(provider.title)}</b> ishlatiladi; u javob bermasa — "
                             "qolganlari navbat bilan.")
    await ctx.db.delete_config(CONFIG_PREFER)
    return Outcome(True, "✅ Standart tartib: birinchi — Claude (asosiy), zaxiralar faqat u ishlamaganda.")


async def restore_prefer(ctx: "AppContext") -> None:
    """Ishga tushganda: egasi tanlagan «birinchi» kalit (agar hali bor bo'lsa) va Claude o'chirilganmi (v1.26)."""
    chosen = await ctx.db.get_config(CONFIG_PREFER)
    if chosen:
        ctx.claude.chain.set_prefer(chosen, main_off=await ctx.db.get_config(CONFIG_MAIN_OFF) == "1")


async def use(ctx: "AppContext", ref: str) -> Outcome:
    """v1.26: qaysi AI javob beradi. ref — «openai» / «gemini» (shu turdagi birinchi zaxira kalit) yoki kalit belgisi:
    shu kalit ishlaydi, asosiy Claude umuman chaqirilmaydi; «claude» / «main» / bo'sh — standart tartib."""
    chain = ctx.claude.chain
    ref = (ref or "").strip().lower() if (ref or "").strip().lower() in USE_WORDS else (ref or "").strip()
    if ref in ("", "claude", "main"):
        chain.set_prefer(None)
        chain.main.down_until, chain.main.down_kind = 0.0, ""  # darhol qayta sinalsin
        await ctx.db.delete_config(CONFIG_PREFER)
        await ctx.db.delete_config(CONFIG_MAIN_OFF)
        return Outcome(True, "✅ Endi yana <b>Claude (asosiy)</b> javob beradi; zaxira kalitlar faqat u ishlamaganda. "
                             "Claude'da hali pul bo'lmasa — bot o'zi zaxiraga o'tadi.")
    if ref in USE_WORDS:
        provider = next((p for p in chain.order() if p.kind == ref and not p.main), None)
        if provider is None:
            return Outcome(False, f"{KIND_TITLES[ref]} kaliti yo'q — avval qo'shing: kalitni shu chatga yuboring "
                                  f"yoki /ai_kalit {ref} KALIT")
    else:
        provider = chain.get(ref)
        if provider is None or provider.main:
            return Outcome(False, "Bunday zaxira kalit yo'q — /ai_kalit ro'yxatini qayta oching.")
    chain.set_prefer(provider.id, main_off=True)
    provider.down_until, provider.down_kind = 0.0, ""  # tanlangani «dam olish»ni kutmasin
    await ctx.db.set_config(CONFIG_PREFER, provider.id)
    await ctx.db.set_config(CONFIG_MAIN_OFF, "1")
    return Outcome(True, f"✅ Endi savollarga, hisobot va tahlillarga <b>{esc(provider.title)}</b> javob beradi.\n"
                         "Asosiy Claude ishlatilmaydi va tekshirilmaydi — kreditni to'ldirgach: /ai_kalit claude")


def recheck(ctx: "AppContext") -> Outcome:
    ctx.claude.chain.reset()
    return Outcome(True, "🔄 Hamma kalit keyingi so'rovda qaytadan sinaladi.")


# ------------------------------------------------------------------ to'liq sinov
def _test_pdf() -> dict:
    from . import files, media  # noqa: PLC0415 — fpdf2 ixtiyoriy kutubxona

    data = files.build_pdf(f"Bu sinov hujjati.\n\nMaxfiy so'z: {PDF_WORD}\n\nBoshqa ma'lumot yo'q.", "Sinov")
    return media.pdf_block(data, "sinov.pdf")


async def _ask(ctx: "AppContext", uid: int, provider: Provider, model: str, content: Any, **options: Any):
    """Bitta sinov so'rovi faqat shu kalit bilan; sarf usage_log ga yoziladi. (natija | None, xato matni, soniya)."""
    started = time.monotonic()
    try:
        result = await asyncio.wait_for(
            ctx.claude.run_turn(
                model=model, system=TEST_SYSTEM, messages=[{"role": "user", "content": content}], effort="low",
                web_search=bool(options.pop("web_search", False)), listener=_Quiet(), cache=False, provider=provider.id,
                **options,
            ),
            TEST_TIMEOUT,
        )
    except ClaudeError as exc:
        if exc.cost:
            await ctx.db.log_usage(uid, model, exc.numbers, exc.cost)
        return None, exc, time.monotonic() - started
    except asyncio.TimeoutError:
        return None, ClaudeError("javob vaqtida kelmadi", retryable=True, kind="network"), time.monotonic() - started
    await ctx.db.log_usage(uid, model, result.numbers, result.cost)
    return result, None, time.monotonic() - started


def _why(exc: ClaudeError) -> str:
    return esc(exc.user_message.split("\n")[0][:220])


async def _test_provider(ctx: "AppContext", uid: int, provider: Provider) -> tuple[list[str], float]:
    """Bitta kalit sinovi: qatorlar va sarf."""
    lines: list[str] = []
    spent = 0.0
    backup = provider.kind != "claude"
    # 1) Matn: zaxira xizmatda har darajadagi model alohida, Claude kalitida — arzon model (modellar bir xil)
    plan = list(enumerate(TIER_MODELS)) if backup else [(0, ctx.settings.quick_model)]
    alive = False
    for index, model in plan:
        wanted = provider.client.models[min(index, len(provider.client.models) - 1)] if backup else model
        if backup and index and wanted == provider.client.models[index - 1]:
            continue  # shu model allaqachon sinaldi
        result, error, seconds = await _ask(ctx, uid, provider, model, "17 + 25 nechchi? Faqat sonni yoz.")
        if result is None:
            lines.append(f"❌ Matn — {esc(label(wanted))}: {_why(error)}")
            if error.kind in LONG:
                lines.append("    Qolgan sinovlar o'tkazilmadi — avval shu sababni bartaraf qiling.")
                return lines, spent
            continue
        spent += result.cost
        alive = True
        answered = "42" in result.text
        if result.served != wanted:
            lines.append(f"⚠️ Matn — {esc(label(wanted))} bu kalitda ishlamadi, o'rniga "
                         f"{esc(label(result.served))} javob berdi")
        elif answered:
            lines.append(f"✅ Matn — {esc(label(wanted))} ({seconds:.1f} s)")
        else:
            lines.append(f"⚠️ Matn — {esc(label(wanted))} javob berdi, lekin kutilgan javob emas")
    if not alive:
        lines.append("    Qolgan sinovlar o'tkazilmadi.")
        return lines, spent
    model = TIER_MODELS[1] if backup else ctx.settings.quick_model
    # 2) Internet qidiruvi
    result, error, _ = await _ask(
        ctx, uid, provider, model,
        "Internetdan qidirib top: O'zbekiston Markaziy banki bugun 1 AQSH dollari uchun qanday rasmiy kurs belgilagan? "
        "Bir jumla bilan javob ber.", web_search=True)
    if result is None:
        lines.append(f"❌ Internet qidiruvi: {_why(error)}")
    else:
        spent += result.cost
        if "search" in result.degraded:
            lines.append("❌ Internet qidiruvi — bu kalitda ishlamadi (javob qidiruvsiz berildi)")
        elif result.searches or result.sources:
            lines.append(f"✅ Internet qidiruvi — {result.searches} qidiruv, {len(result.sources)} manba")
        else:
            lines.append("⚠️ Internet qidiruvi — model qidirmasdan javob berdi")
    # 3) Vosita chaqiruvi (botning fayl yaratish, hisobot kabi vositalari shu yo'l bilan ishlaydi)
    async def runner(name: str, args: dict) -> str:
        return TOOL_CODE

    result, error, _ = await _ask(
        ctx, uid, provider, model, "sinov_kodi vositasini chaqir va u qaytargan kodni aynan o'zini yoz.",
        tools=[TEST_TOOL], tool_runner=runner)
    if result is None:
        lines.append(f"❌ Vositalar: {_why(error)}")
    else:
        spent += result.cost
        if result.tool_calls and "7391" in result.text:
            lines.append("✅ Vositalar (fayl yaratish, hisobotlar)")
        elif result.tool_calls:
            lines.append("⚠️ Vositalar — chaqirildi, lekin natija javobga tushmadi")
        else:
            lines.append("❌ Vositalar — model vositani chaqirmadi")
    # 4) PDF o'qish
    try:
        block = await asyncio.to_thread(_test_pdf)
    except Exception as exc:  # noqa: BLE001 — kutubxona yo'q bo'lsa sinovning shu qismi o'tkazilmaydi
        lines.append(f"➖ PDF — sinov fayli tayyorlanmadi ({type(exc).__name__})")
        return lines, spent
    result, error, _ = await _ask(
        ctx, uid, provider, model, [block, {"type": "text", "text": "Hujjatdagi maxfiy so'z nima? Faqat o'zini yoz."}])
    if result is None:
        lines.append(f"❌ PDF o'qish: {_why(error)}")
    else:
        spent += result.cost
        if "5826" not in result.text:
            lines.append("❌ PDF o'qish — hujjat mazmuni o'qilmadi")
        elif "pdf" in result.degraded:
            lines.append("⚠️ PDF — faqat matni o'qildi (xizmat faylni qabul qilmadi: rasm va jadvallar ko'rinmaydi)")
        else:
            lines.append("✅ PDF o'qish")
    return lines, spent


async def selftest(ctx: "AppContext", uid: int, ref: str | None = None) -> Outcome:
    """Kalit(lar)ni haqiqiy so'rovlar bilan sinaydi: matn (har darajadagi model), internet qidiruvi, vosita, PDF.
    ref — bitta kalit (raqam yoki belgi); bo'sh — hammasi. Bir vaqtda bitta sinov."""
    chain = ctx.claude.chain
    if ref:
        provider = find(ctx, ref)
        if provider is None:
            return Outcome(False, "Bunday kalit yo'q — /ai_kalit ro'yxatidagi raqamni yozing.")
        targets = [provider]
    else:
        targets = chain.order()
    if ctx.ai_testing:
        return Outcome(False, "🧪 Sinov allaqachon ketmoqda — natijasini kuting.")
    ctx.ai_testing = True
    try:
        parts = ["🧪 <b>AI kalitlari sinovi</b>"]
        total = 0.0
        for provider in targets:
            try:
                lines, spent = await _test_provider(ctx, uid, provider)
            except Exception:  # noqa: BLE001 — bitta kalit sinovidagi xato qolganlarini to'xtatmasin
                log.exception("AI kaliti sinovida xato (%s)", provider.title)
                lines, spent = ["❌ Sinovda kutilmagan xato — serverdagi loglarni tekshiring."], 0.0
            total += spent
            parts.append(f"<b>{esc(provider.title)}</b>\n" + "\n".join(lines))
        parts.append(f"Sinov narxi: ${total:.4f}")
        ok = not any("❌" in part for part in parts)
        return Outcome(ok, "\n\n".join(parts))
    finally:
        ctx.ai_testing = False
