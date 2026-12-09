"""v1.23 — server boshqaruvi: loglar buferi (maxfiy qiymatlar yopiladi), /server, /loglar, /qayta_ishga, Mini App → Admin →
Server (holat, loglar, qayta ishga tushirish, yangilanishni ilovada tasdiqlash)."""
import asyncio
import json
import logging
import stat
import time
from zoneinfo import ZoneInfo

import pytest

from bot import app as bot_app
from bot import envconf, logbuf, server
from test_admin import release_zip
from test_envconf_v123 import MAIN_KEY, META_TOKEN, use_env
from test_flow import OWNER, Env, run
from test_github_update import FakeGitHub, release_json
from test_webapp import App

STAFF = 424242
BOT_TOKEN = "7123456789:" + "A" * 20 + "h" * 15  # Telegram tokeni ko'rinishida (soxta)
IG_KEY = "trainer-" + "k" * 24 + "IGKY"
TRACE = "Traceback (most recent call last):\n  File \"/app/bot/x.py\", line 7, in run\nValueError: qiymat noto'g'ri"


def attach_logs(env, name: str = "bot.sinov"):
    """Kontekstga log buferi va unga yozadigan alohida logger (ildiz loggerga tegilmaydi)."""
    logs = logbuf.LogBuffer()
    logs.tz = ZoneInfo("Asia/Tashkent")
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers = [logs]
    env.ctx.logs = logs
    return logs, logger


def texts(env) -> list[str]:
    return [text for _, text in env.session.outgoing()]


# ----------------------------------------------------------------------------- loglar buferi
def test_masker_hides_secrets():
    mask = logbuf.Masker([IG_KEY, "qisqa", f"{MAIN_KEY}, {META_TOKEN}"])
    cases = {
        f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates: timeout": "https://api.telegram.org/bot…/getUpdates: timeout",
        f"Authorization: Bearer {MAIN_KEY}": "Authorization: Bearer …",
        f"GET /act_1/insights?access_token={META_TOKEN}&fields=spend": "GET /act_1/insights?access_token=…&fields=spend",
        f"X-Trainer-Key: {IG_KEY} rad etildi": "X-Trainer-Key: … rad etildi",
        f"kalit {IG_KEY} bilan": "kalit … bilan",  # ko'rinishi oddiy, lekin .env dagi qiymat — aynan o'zi yopiladi
        "key=" + "AIzaSy" + "B" * 29 + "GEMI": "key=…",
        "token " + "ghp_" + "g" * 36: "token …",
        "parol: juda-maxfiy-so'z": "parol: …",
        # oddiy matn o'zgarmaydi
        "GitHub'dan yangilash: Qibraysadosi/tta-yordamchi-bot (token: yo'q, kunlik tekshiruv: on)":
            "GitHub'dan yangilash: Qibraysadosi/tta-yordamchi-bot (token: yo'q, kunlik tekshiruv: on)",
        "max_tokens=32000 model=claude-opus-5-5 2026-12-09 10:11:12,123": "max_tokens=32000 model=claude-opus-5-5 2026-12-09 10:11:12,123",
        "qisqa so'z va 12:30 dagi hisobot": "qisqa so'z va 12:30 dagi hisobot",
    }
    for text, expected in cases.items():
        assert mask(text) == expected
    mask.refresh({"INSTABOT_KEY": "yangi-kalit-qiymati", "SEARCH_CITY": "Tashkent-shahri"})
    assert mask("yangi-kalit-qiymati Tashkent-shahri") == "… Tashkent-shahri"  # faqat maxfiy sozlamalar


def test_log_buffer_levels_file_and_restart(tmp_path):
    logs = logbuf.LogBuffer(capacity=50, masker=logbuf.Masker([IG_KEY]))
    logger = logging.getLogger("bot.sinov.bufer")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.handlers = [logs]
    noisy = logging.getLogger("aiogram.event")
    noisy.addHandler(logs)
    try:
        started = time.time()
        logger.debug("debug yozuvi")  # INFO dan past — olinmaydi
        logger.info("Bot ishga tushdi")
        noisy.info("Update id=1 is handled. Duration 12 ms")  # har yangilanishdagi qator — buferga tushmaydi
        noisy.warning("Update id=2 failed")
        logs.attach(tmp_path / "logs", "Asia/Tashkent")  # shu paytgacha yig'ilganlar ham faylga tushadi
        logger.warning("Instagram boti rad etdi: %s", IG_KEY)
        try:
            raise ValueError("qiymat noto'g'ri")
        except ValueError:
            logger.exception("Vaucher o'qilmadi")
        logger.info("x" * 9000)

        entries = logs.snapshot()
        assert [entry.level_name for entry in entries] == ["info", "warning", "warning", "error", "info"]
        assert [entry.id for entry in entries] == sorted(entry.id for entry in entries) and not any(e.old for e in entries)
        assert entries[2].text == "Instagram boti rad etdi: …" and IG_KEY not in logs.text()
        assert entries[3].text.startswith("Vaucher o'qilmadi\nTraceback") and entries[3].text.endswith("ValueError: qiymat noto'g'ri")
        assert len(entries[4].text) == logbuf.MAX_TEXT and entries[4].text.endswith("…")
        assert [e.text for e in logs.select("warn")] == [entries[1].text, entries[2].text, entries[3].text]
        assert [e.level_name for e in logs.select("error")] == ["error"]
        assert [e.name for e in logs.select("all", "VAUCHER")] == ["bot.sinov.bufer"] and logs.select("all", "yo'q-so'z") == []
        assert len(logs.select("all", limit=2)) == 2 and logs.select("all", limit=2)[-1] is entries[-1]
        assert logs.counts() == {"warnings": 2, "errors": 1} and logs.counts(since=started + 3600) == {"warnings": 0, "errors": 0}
        assert logs.when(entries[0])[:4] == time.strftime("%Y")

        path = tmp_path / "logs" / "bot.log"
        text = path.read_text(encoding="utf-8")
        assert stat.S_IMODE(path.stat().st_mode) == 0o600 and IG_KEY not in text
        assert " INFO bot.sinov.bufer: Bot ishga tushdi\n" in text and "\n\tValueError: qiymat noto'g'ri\n" in text
        logs.close()

        # qayta ishga tushgandan keyin: oldingi ishga tushirishning oxirgi yozuvlari ko'rinadi
        again = logbuf.LogBuffer()
        again.attach(tmp_path / "logs", "Asia/Tashkent")
        logger.handlers = [again]
        logger.error("yangi xato")
        loaded = again.snapshot()
        assert [e.old for e in loaded] == [True] * 5 + [False] and loaded[3].text == entries[3].text
        assert abs(loaded[0].time - entries[0].time) < 2 and loaded[0].level == logging.INFO
        assert again.counts() == {"warnings": 0, "errors": 1}  # eski yozuvlar sanalmaydi
        dump = again.text()
        assert dump.count("----- bot qayta ishga tushdi -----") == 1 and dump.rstrip().endswith("bot.sinov.bufer: yangi xato")
        again.close()
    finally:
        logger.handlers = []
        noisy.removeHandler(logs)


def test_log_buffer_works_without_a_file(tmp_path):
    blocked = tmp_path / "fayl"
    blocked.write_text("x")
    logs = logbuf.LogBuffer()
    logger = logging.getLogger("bot.sinov.faylsiz")
    logger.propagate = False
    logger.handlers = [logs]
    try:
        logger.warning("birinchi")
        logs.attach(blocked / "logs")  # papka ochilmaydi — faqat xotira
        logger.warning("ikkinchi")
        assert [e.text for e in logs.snapshot()] == ["birinchi", "ikkinchi"] and logs.path is None
    finally:
        logger.handlers = []
        logs.close()


def test_install_is_idempotent_and_run_detaches_buffer(tmp_path, monkeypatch):
    """bot.app.run(): bufer ildiz loggerga ulanadi, loglar data/logs ga yoziladi, chiqishda uziladi."""
    from test_fix_infra import _base_env
    _base_env(monkeypatch, tmp_path)
    monkeypatch.delenv("MAX_TOKENS", raising=False)
    monkeypatch.setenv("ENV_FILE", str(tmp_path / "yoq.env"))
    monkeypatch.setenv("INSTABOT_KEY", IG_KEY)
    monkeypatch.setenv("INSTABOT_URL", "https://bepulkurs.uz/instabot")
    seen = {}

    def boom(ctx):
        seen["logs"], seen["boot"] = ctx.logs, ctx.env_boot
        logging.getLogger("bot.sinov.run").warning("ulanib bo'lmadi: X-Trainer-Key %s", IG_KEY)
        raise RuntimeError("to'xtadi")

    monkeypatch.setattr(bot_app, "build_dispatcher", boom)
    before = list(logging.getLogger().handlers)
    with pytest.raises(RuntimeError, match="to'xtadi"):
        run(bot_app.run())
    assert logging.getLogger().handlers == before  # bufer uzilgan
    assert isinstance(seen["logs"], logbuf.LogBuffer) and seen["boot"]["MAX_TOKENS"] == "32000"
    assert IG_KEY not in json.dumps(seen["boot"])
    text = (tmp_path / "data" / "logs" / "bot.log").read_text(encoding="utf-8")
    assert "WARNING bot.sinov.run: ulanib bo'lmadi: X-Trainer-Key …" in text and IG_KEY not in text
    root = logging.getLogger("bot.sinov.install")
    first = logbuf.install(logger=root)
    try:
        assert logbuf.install(logger=root) is first
    finally:
        root.removeHandler(first)


# ----------------------------------------------------------------------------- holat va chat buyruqlari
def test_human_helpers():
    assert [server.human_duration(s) for s in (5, 75, 3600, 3725, 86400, 93600, 200000)] == [
        "5 soniya", "1 daq", "1 soat", "1 soat 2 daq", "1 kun", "1 kun 2 soat", "2 kun 7 soat"]
    assert [server.human_size(n) for n in (None, 0, 2048, 5 * 1024 ** 2, 3.5 * 1024 ** 3)] == ["?", "0 B", "2.0 KB", "5.0 MB", "3.5 GB"]


def test_server_command_shows_status(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            logs, logger = attach_logs(env)
            logger.warning("sekin javob")
            logs._add(time.time() - 2 * 86400, logging.ERROR, "bot.sinov", "ikki kun oldingi xato")  # 24 soatdan eski — sanalmaydi
            data = await server.status(env.ctx)
            assert data["version"] == "1.1.0" and data["boot"] == int(server.STARTED) and data["uptime"] >= 0
            assert 0 < data["db_size"] <= data["data_size"] and data["disk_free"] > 0 and data["disk_total"] >= data["disk_free"]
            assert data["backup"] == {"time": "03:30", "label": "har dushanba 03:30 da", "last": None}
            assert (data["github"], data["versions"], data["busy"], data["pending"]) == (None, [], 0, [])
            assert data["logs"] == {"warnings": 1, "errors": 0} and data["timezone"] == "Asia/Tashkent" and not data["restarting"]

            await env.send_text("/server")
            message = env.session.of("SendMessage")[-1]
            for needle in ("🖥 <b>Server</b>", "Versiya: <b>v1.1.0</b>", "⏱ Ishlayapti:", "💾 Baza:", "🗄 Disk:",
                           "📦 Zaxira: har dushanba 03:30 da", "📜 Loglar (24 soat): 1 ta ogohlantirish, 0 ta xato — /loglar"):
                assert needle in message.text, needle
            assert "Kuchga kirmagan" not in message.text and "GitHub" not in message.text
            buttons = [button.callback_data for row in message.reply_markup.inline_keyboard for button in row]
            assert buttons == ["sv:restart", "sv:logs", "sv:env"]

            await env.db.set_config("backup:last", "2026-12-07")
            await env.db.set_config("update:notified", "1.3.0")
            from bot.github import GitHubClient
            env.ctx.github = GitHubClient("Qibraysadosi/tta-yordamchi-bot", None, "main")
            use_env(env, tmp_path)
            await envconf.save(env.ctx, {"MAX_TOKENS": "64000"}, uid=OWNER)
            await env.send_text("/holat")
            text = texts(env)[-1]
            assert "oxirgisi 2026-12-07" in text and "🆕 v1.3.0 bor — /yangilash github" in text
            assert "⟳ Kuchga kirmagan sozlamalar: MAX_TOKENS — /qayta_ishga" in text

            await env.db.add_member(STAFF, "Xodim", None)
            for command in ("/server", "/loglar", "/qayta_ishga", "/sozlama"):
                env.session.clear()
                await env.send_text(command, user_id=STAFF)
                assert texts(env) == ["Bu buyruq faqat bot egasi uchun."], command
            await env.press("sv:restart:yes", user_id=STAFF)
            assert not env.ctx.restart_requested
        finally:
            await env.close()
    run(go())


def test_logs_command_and_file(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            await env.send_text("/loglar")
            assert "Loglar buferi ulanmagan" in texts(env)[-1]
            logs, logger = attach_logs(env)
            await env.send_text("/loglar fayl")
            assert texts(env)[-1] == "📜 Loglar bo'sh." and not env.session.documents
            logs.masker.learn([IG_KEY])
            logger.info("Bot ishga tushdi: @sinov_bot")
            logger.warning("Instagram boti: kalit %s <rad> etildi", IG_KEY)
            logger.error("Vaucher o'qilmadi\n%s", TRACE)

            await env.send_text("/loglar")
            message = env.session.of("SendMessage")[-1]
            assert message.text.startswith("📜 <b>Loglar</b> — so'nggi 24 soatda 1 ta ogohlantirish, 1 ta xato")
            assert "⚠️ bot.sinov: Instagram boti: kalit … &lt;rad&gt; etildi" in message.text  # HTML buzilmaydi, kalit yopiq
            assert "🔴 bot.sinov: Vaucher o'qilmadi ↳ ValueError: qiymat noto'g'ri" in message.text  # xatoning o'zi
            assert "Bot ishga tushdi" not in message.text and "/loglar fayl" in message.text
            assert message.reply_markup.inline_keyboard[0][0].callback_data == "sv:logfile"
            assert message.text.index("Instagram boti") < message.text.index("Vaucher")  # eskisi tepada

            await env.send_text("/loglar hammasi")
            assert "▫️ bot.sinov: Bot ishga tushdi: @sinov_bot" in texts(env)[-1]
            await env.send_text("/loglar xato")
            assert "Instagram boti" not in texts(env)[-1] and "Vaucher o'qilmadi" in texts(env)[-1]

            await env.send_text("/loglar fayl")
            name, data, caption = env.session.documents[-1]
            assert name.startswith("bot-log-") and name.endswith(".txt") and "kalit va tokenlar yopilgan" in caption
            body = data.decode("utf-8")
            assert "WARNING bot.sinov: Instagram boti: kalit … <rad> etildi" in body and "ValueError: qiymat noto'g'ri" in body
            assert IG_KEY not in body and IG_KEY not in "\n".join(texts(env))
            await env.press("sv:logfile")
            assert len(env.session.documents) == 2
            await env.press("sv:logs")
            assert texts(env)[-1].startswith("📜 <b>Loglar</b>")
            await env.press("sv:env")
            assert texts(env)[-1].startswith("⚙️ <b>Sozlamalar</b>") or "Sozlamalar" in "\n".join(texts(env)[-3:])

            for index in range(60):  # uzun ro'yxat Telegram chegarasiga sig'adi — eng yangilari qoladi
                logger.warning("ogohlantirish %s %s", index, "z" * 300)
            await env.send_text("/loglar")
            assert len(texts(env)[-1]) < 4096 and "ogohlantirish 59 " in texts(env)[-1] and "ogohlantirish 0 " not in texts(env)[-1]
            logger.handlers = []
        finally:
            await env.close()
    run(go())


def test_restart_from_chat(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            use_env(env, tmp_path)
            marker = tmp_path / "update" / server.RESTART_MARKER
            await env.send_text("/qayta_ishga")
            ask = env.session.of("SendMessage")[-1]
            assert "Botni qayta ishga tushiraymi?" in ask.text and "Kuchga kiradigan" not in ask.text
            assert [[b.callback_data for b in row] for row in ask.reply_markup.inline_keyboard] == [["sv:restart:yes"], ["sv:restart:no"]]
            await env.press("sv:restart:no")
            assert env.last_edit().text == "❌ Bekor qilindi — bot ishlab turibdi." and not env.ctx.restart_requested

            await envconf.save(env.ctx, {"MAX_TOKENS": "64000", "SEARCH_CITY": "Samarqand"}, uid=OWNER)
            writing = asyncio.create_task(asyncio.sleep(30))
            env.ctx.active[OWNER] = writing
            await env.send_text("/restart")
            ask = env.session.of("SendMessage")[-1]
            assert "Kuchga kiradigan sozlamalar: MAX_TOKENS, SEARCH_CITY" in ask.text
            assert "Hozir 1 ta javob yozilmoqda — ular to'xtatiladi." in ask.text
            assert ask.reply_markup.inline_keyboard[0][0].callback_data == "sv:restart:force"

            await env.press("sv:restart:yes")  # eski tugma: javob yozilayotganda — rad etiladi, «baribir» taklif qilinadi
            alert = env.session.of("AnswerCallbackQuery")[-1]
            assert alert.show_alert and "1 ta javob yozilmoqda" in alert.text and not env.ctx.restart_requested
            assert env.session.of("EditMessageText")[-1].reply_markup.inline_keyboard[0][0].callback_data == "sv:restart:force"
            assert not marker.exists() and not writing.cancelled()

            await env.press("sv:restart:force")
            await env.ctx.restart_task
            await asyncio.sleep(0)
            assert env.ctx.restart_requested and writing.cancelled()
            assert env.last_edit().text.startswith("♻️ Bot qayta ishga tushmoqda")
            info = json.loads(marker.read_text())
            assert info["chat_id"] == OWNER and info["settings"] == ["MAX_TOKENS", "SEARCH_CITY"]
            await env.press("sv:restart:yes")  # ikkinchi marta bosilsa
            assert "allaqachon qayta ishga tushmoqda" in env.session.of("AnswerCallbackQuery")[-1].text

            # keyingi ishga tushish: so'ragan egaga «tayyor» xabari, belgi bir marta o'qiladi
            note = server.boot_note(env.ctx)
            assert note.chat_id == OWNER and note.text.startswith("✅ Bot qayta ishga tushdi · v1.1.0 (")
            assert note.text.endswith("⚙️ Kuchga kirgan sozlamalar: MAX_TOKENS, SEARCH_CITY")
            assert not marker.exists() and server.boot_note(env.ctx) is None
            env.session.clear()
            await bot_app.send_notes(env.bot, env.ctx, [note, envconf.Note(None, "⚠️ <oldingi .env> tiklandi")])
            sent = env.session.of("SendMessage")
            assert [(m.chat_id, m.text) for m in sent] == [(OWNER, note.text), (OWNER, "⚠️ <oldingi .env> tiklandi")]
            assert all(m.parse_mode != "HTML" for m in sent)  # xato matni HTML sifatida o'qilmaydi
            marker.write_text("buzuq")
            assert server.boot_note(env.ctx) is None and not marker.exists()
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- Mini App API
def test_miniapp_server_api(tmp_path):
    async def go():
        app = await App().start(tmp_path)
        env = app.env
        try:
            await env.db.add_member(STAFF, "Xodim", None)
            for path in ("/api/admin/server", "/api/admin/logs"):
                await app.get(path, user_id=STAFF, status=403)
            for path in ("/api/admin/restart", "/api/admin/logs/send"):
                await app.post(path, user_id=STAFF, status=403)

            health = await (await app.client.get("/health")).json()  # kirishsiz: ilova bot qaytganini shundan biladi
            assert health == {"ok": True, "version": "1.1.0", "boot": int(server.STARTED)}
            empty = await app.get("/api/admin/logs")
            assert empty == {"available": False, "items": [], "counts": {"warnings": 0, "errors": 0}, "level": "all"}
            assert (await app.get("/api/admin"))["server"] == {"uptime": (await app.get("/api/admin"))["server"]["uptime"],
                                                               "logs": None, "newer": None, "pending": []}

            logs, logger = attach_logs(env)
            await app.post("/api/admin/logs/send", status=409)
            logs.masker.learn([IG_KEY])
            logger.info("Bot ishga tushdi")
            logger.warning("Instagram boti: kalit %s rad etildi", IG_KEY)
            logger.error("Vaucher o'qilmadi\n%s", TRACE)
            status = await app.get("/api/admin/server")
            assert status["logs"] == {"warnings": 1, "errors": 1} and status["staged"] is None and status["version"] == "1.1.0"
            assert (await app.get("/api/admin"))["server"]["logs"] == {"warnings": 1, "errors": 1}

            everything = await app.get("/api/admin/logs")
            assert [item["level"] for item in everything["items"]] == ["info", "warning", "error"] and everything["available"]
            first = everything["items"][1]
            assert set(first) == {"id", "time", "level", "name", "text", "old"} and first["name"] == "bot.sinov"
            assert first["text"] == "Instagram boti: kalit … rad etildi" and IG_KEY not in json.dumps(everything)
            assert [i["level"] for i in (await app.get("/api/admin/logs?level=warn"))["items"]] == ["warning", "error"]
            assert [i["level"] for i in (await app.get("/api/admin/logs?level=error"))["items"]] == ["error"]
            assert (await app.get("/api/admin/logs?level=nimadir"))["level"] == "all"
            assert [i["level"] for i in (await app.get("/api/admin/logs?q=valueerror"))["items"]] == ["error"]
            assert len((await app.get("/api/admin/logs?limit=1"))["items"]) == 1
            assert len((await app.get("/api/admin/logs?limit=abc"))["items"]) == 3

            sent = await app.post("/api/admin/logs/send")
            assert sent["message"] == "Log fayli chatga yuborildi." and env.session.documents[-1][0].startswith("bot-log-")
            assert IG_KEY.encode() not in env.session.documents[-1][1]

            writing = asyncio.create_task(asyncio.sleep(30))
            env.ctx.active[OWNER] = writing
            assert (await app.get("/api/admin/server"))["busy"] == 1
            busy = await app.post("/api/admin/restart", status=409)
            assert busy["error"] == "busy" and busy["busy"] == 1 and not env.ctx.restart_requested
            done = await app.post("/api/admin/restart", {"force": True})
            assert done["ok"] and done["boot"] == int(server.STARTED) and "qayta ishga tushmoqda" in done["message"]
            await env.ctx.restart_task
            await asyncio.sleep(0)
            assert env.ctx.restart_requested and writing.cancelled()
            assert json.loads((tmp_path / "update" / server.RESTART_MARKER).read_text())["chat_id"] == OWNER
            again = await app.post("/api/admin/restart", status=409)
            assert again["error"] == "restarting" and (await app.get("/api/admin/server"))["restarting"] is True
            logger.handlers = []
        finally:
            await app.close()
    run(go())


def test_miniapp_server_screen_logs_and_restart_in_browser(tmp_path, monkeypatch):
    from test_fix_miniapp import chromium, go_hash, settled

    async def go():
        app = await App().start(tmp_path)
        env = app.env
        try:
            logs, logger = attach_logs(env)
            logger.info("Bot ishga tushdi")
            logger.warning("Meta Ads: so'rov chegarasi")
            logger.error("Vaucher o'qilmadi\n%s", TRACE)
            async with chromium() as open_page:
                page, base = await open_page(app, width=360)
                await page.goto(base + "#admin")
                await settled(page)
                hub = await page.evaluate("document.querySelector('#screen').textContent")
                assert "Serverv1.1.0" in hub and "1 ta xato" in hub and "Sozlamalar" in hub
                await page.click("[data-action=go][data-to='admin/server']")
                await page.wait_for_selector("[data-action=srv-restart]")
                screen = await page.evaluate("document.querySelector('#screen').textContent")
                for needle in ("Server", "v1.1.0", "Baza zaxirasi", "har dushanba 03:30 da", "Oldingi versiya yo'q",
                               "so'nggi 24 soatda 1 ta ogohlantirish, 1 ta xato", "Qayta ishga tushirish"):
                    assert needle in screen, needle

                await page.click("[data-action=srv-go][data-to='admin/logs']")
                await page.wait_for_selector(".logrow")
                assert await page.locator(".logrow").count() == 2  # standart: ogohlantirish va xatolar, yangisi tepada
                assert "Vaucher o'qilmadi" in await page.locator(".logrow").first.text_content()
                assert "ValueError: qiymat noto'g'ri" in await page.locator(".logrow.error .lm").text_content()
                await page.click("[data-action=log-level][data-level=all]")
                await page.wait_for_function("document.querySelectorAll('.logrow').length === 3")
                await page.fill("[data-search=logs]", "meta")
                await page.wait_for_function("document.querySelectorAll('.logrow').length === 1")
                await page.fill("[data-search=logs]", "")
                await page.wait_for_function("document.querySelectorAll('.logrow').length === 3")
                await page.click(".logrow.error")
                await page.wait_for_selector(".sheet .pre-text")
                assert "line 7, in run" in await page.evaluate("document.querySelector('.sheet').textContent")
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/logs/send")):
                    await page.evaluate("document.querySelector('[data-action=log-send]').click()")
                await page.wait_for_function("document.querySelector('#toast').textContent === 'Log fayli chatga yuborildi.'")
                assert env.session.documents[-1][0].startswith("bot-log-")

                # qayta ishga tushirish: tasdiq → kutish ekrani → bot qaytgach ekran o'zi yangilanadi
                await go_hash(page, "#admin/server")
                await page.click("[data-action=srv-restart]")
                await page.wait_for_selector(".sheet [data-action=srv-restart-go]")
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/restart")):
                    await page.click(".sheet [data-action=srv-restart-go]")
                await page.wait_for_selector(".wait .spinner")
                assert "Bot qayta ishga tushmoqda" in await page.evaluate("document.querySelector('.wait').textContent")
                assert env.ctx.restart_requested
                env.ctx.restart_requested = False
                monkeypatch.setattr(server, "STARTED", server.STARTED + 60)  # «yangi jarayon»: /health dagi boot o'zgaradi
                await page.wait_for_selector("[data-action=srv-restart]", timeout=15000)
                assert await page.locator(".wait").count() == 0
                assert await page.evaluate("document.querySelector('#toast').textContent") == "Bot qayta ishga tushdi"
            logger.handlers = []
        finally:
            await app.close()
    run(go())


def test_miniapp_update_is_confirmed_and_installed_in_browser(tmp_path, monkeypatch):
    from test_fix_miniapp import chromium, settled

    async def go():
        app = await App().start(tmp_path)
        env = app.env
        same = release_zip(env.app_dir, "1.1.0")
        gh = FakeGitHub(release=release_json("1.1.0", asset="claude-telegram-bot-v1.1.0.zip", size=len(same)), asset=same)
        env.ctx.github = gh.client()
        try:
            async with chromium() as open_page:
                page, base = await open_page(app, width=360)
                await page.goto(base + "#admin/server")
                await settled(page)
                # yangi versiya yo'q: xabar va «qayta o'rnatish»; bekor qilinsa — tayyorlov o'chadi
                await page.click("[data-action=srv-update]")
                await page.wait_for_selector(".sheet [data-action=srv-stage]")
                assert "Eng so'nggi versiyadasiz" in await page.evaluate("document.querySelector('.sheet').textContent")
                await page.click(".sheet [data-action=srv-stage]")
                await page.wait_for_selector(".sheet [data-action=srv-apply]")
                sheet = await page.evaluate("document.querySelector('.sheet').textContent")
                assert "Yangilanish: v1.1.0 → v1.1.0" in sheet and "allaqachon o'rnatilgan" in sheet and OWNER in env.ctx.staged
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/update/cancel")):
                    await page.click(".sheet [data-action=srv-cancel]")
                await settled(page)
                assert not env.ctx.staged and await page.locator(".sheet").count() == 0

                # yangi versiya: tekshiradi → yuklaydi → xulosa → o'rnatadi → bot qaytgach yangi versiya bilan ochiladi
                asset = release_zip(env.app_dir, "1.2.0", marker="brauzer", extra={"UPDATE_NOTES.md": "Yangi: server boshqaruvi"})
                gh.release, gh.asset = release_json("1.2.0", asset="claude-telegram-bot-v1.2.0.zip", size=len(asset)), asset
                await page.click("[data-action=srv-update]")
                await page.wait_for_selector(".sheet [data-action=srv-apply]")
                sheet = await page.evaluate("document.querySelector('.sheet').textContent")
                for needle in ("Yangilanish: v1.1.0 → v1.2.0", "GitHub Release v1.2.0", "Yangi: server boshqaruvi",
                               "O'zgaradigan fayllar · 2 ta", "bot/models.py"):
                    assert needle in sheet, needle
                assert not env.session.of("SendMessage")  # tasdiq chatga emas — shu oynada
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/update/apply")):
                    await page.click(".sheet [data-action=srv-apply]")
                await page.wait_for_selector(".wait .spinner")
                assert "v1.2.0 o'rnatilmoqda" in await page.evaluate("document.querySelector('.wait').textContent")
                assert env.ctx.restart_requested and env.ctx.updater.version == "1.2.0"
                env.ctx.restart_requested = False
                monkeypatch.setattr(server, "STARTED", server.STARTED + 60)
                await page.wait_for_function(
                    "!document.querySelector('.wait') && document.querySelector('#screen').textContent.includes('v1.2.0')",
                    timeout=15000)
                screen = await page.evaluate("document.querySelector('#screen').textContent")
                assert "Oldingi versiyaga qaytish" in screen and "v1.1.0" in screen  # eski versiya — zaxirada
                await bot_app.announce_update(env.bot, env.ctx)
                assert env.session.of("SendMessage")[-1].text.startswith(
                    "✅ Bot yangilandi: v1.1.0 → v1.2.0\n\nYangi: server boshqaruvi")

                # oldingi versiyaga qaytish ham shu yerda tasdiqlanadi; versiya ishga tushmasa (launcher eskisini
                # tiklasa) — ilova buni aytadi
                await settled(page)
                await page.click("[data-action=srv-restore]")
                await page.wait_for_selector(".sheet [data-action=srv-apply]")
                assert "Oldingi versiyaga qaytish: v1.2.0 → v1.1.0" in await page.evaluate("document.querySelector('.sheet').textContent")
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/update/apply")):
                    await page.click(".sheet [data-action=srv-apply]")
                await page.wait_for_selector(".wait .spinner")
                assert env.ctx.updater.version == "1.1.0"
                env.ctx.restart_requested = False
                (env.app_dir / "VERSION").write_text("1.2.0\n")  # v1.1.0 ishga tushmadi — launcher v1.2.0 ni tikladi
                monkeypatch.setattr(server, "STARTED", server.STARTED + 60)
                await page.wait_for_function("document.querySelector('#screen').textContent.includes('v1.1.0 ishga tushmadi')",
                                             timeout=15000)
                failed = await page.evaluate("document.querySelector('#screen').textContent")
                assert "Oldingi versiya (v1.2.0) o'zi tiklandi" in failed
                await page.click("[data-action=srv-recheck]")
                await page.wait_for_selector("[data-action=srv-restart]")
        finally:
            await app.close()
    run(go())
