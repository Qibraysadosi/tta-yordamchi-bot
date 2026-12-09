"""v1.25: Instagram amallari Mini App'da — javob navbati (davom ettirish / o'tkazib yuborish, kunlik limit), bloklash,
lidlar Excel fayli va «Bot» ekrani: o'qitish suhbati (bo'sh joylarni to'ldirish), sinov suhbati (javobni tuzatish),
sinov savollari, takliflar, bilimlar bazasi, hisobot, AI tahlil, maslahatchi, sozlamalar, tekshiruv, loglar, zaxira."""
import asyncio

import pytest
from aiogram.exceptions import TelegramForbiddenError
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot import instabot
from bot.instabot import HttpInstabot, InstabotError
from bot.reports.instagram import plain, teach_text, tidy
from test_assistant import LEADER
from test_fix_miniapp import chromium, go_hash, navigate, settled
from test_flow import OWNER, run
from test_instagram_v121 import MEMBER, connect
from test_reports_api import Api, init_data


async def finished(env) -> None:
    """Fon vazifalari (tahlil, maslahat, sinov savollari) tugashini kutadi."""
    ig = env.ctx.reports.instagram
    await asyncio.gather(*list(ig._jobs))
    assert not ig.busy


def texts(env) -> list[str]:
    return [m.text for m in env.session.of("SendMessage")]


# --------------------------------------------------------------------------- yordamchilar
def test_plain_tidy_and_teach_text():
    assert plain("📊 <b>Hisobot</b> — <i>24 soat</i>\n💬 12 &amp; 4 &lt;lid&gt;  ") == "📊 Hisobot — 24 soat\n💬 12 & 4 <lid>"
    assert plain('<a href="https://x.uz">havola</a> <code>1,3</code> <blockquote expandable>iqtibos</blockquote>') == "havola 1,3 iqtibos"
    assert plain("narx < 300 > 100, <vaucher bilan>") == "narx < 300 > 100, <vaucher bilan>"  # teg emas — joyida
    assert plain(None) == "" and plain(15) == "15"
    assert tidy("✅ 2 ta taklif bilimlar bazasiga qo'shildi. Qaytarish: /bekor") == "✅ 2 ta taklif bilimlar bazasiga qo'shildi."
    assert tidy("↩️ Qaytarildi. 2 ta taklif yana /takliflar ro'yxatiga qaytdi.") == (
        "↩️ Qaytarildi. 2 ta taklif yana «Takliflar» ro'yxatiga qaytdi.")
    # Instagram botining o'z chat buyruqlari bu yerda ishlamaydi — o'rniga ilovadagi nomi; ilovada yo'g'i — «Instagram botida»
    assert tidy("⚠️ 2 ta savolga bot javob bilmadi — shu ma'lumotlarni yozib bering yoki /toldir.") == (
        "⚠️ 2 ta savolga bot javob bilmadi — shu ma'lumotlarni «O'qitish suhbati»ga yozing yoki «Bo'sh joylarni to'ldirish»ni bosing.")
    assert tidy("Bazada 3 ta bo'sh joy bor — /toldir bilan to'ldiring") == "Bazada 3 ta bo'sh joy bor — «Bo'sh joylarni to'ldirish» bilan to'ldiring"
    assert tidy("— Malika, 2 soat oldin · /lid_12") == "— Malika, 2 soat oldin"
    assert tidy("Zaxira AI yo'q (/ai_kalit bilan qo'shing). Xulosa: /eski") == (
        "Zaxira AI yo'q (Instagram botida /ai_kalit bilan qo'shing). Xulosa: Instagram botida /eski")
    assert tidy("<b>Ro'yxat</b>: /sozlama, /sinovlar, /test_tugat, /test") == (
        "Ro'yxat: «Sozlamalar», «Sinov savollari», Instagram botida /test_tugat, «Sinov suhbati»")
    same = "https://bepulkurs.uz/test, data/backups/sinov, 24/7, va/yoki, /testing, /noma'lum"  # buyruq emas — tegilmaydi
    assert tidy(same) == same
    # o'qitish suhbatidagi xizmat xabarlari — tushunarli matn
    assert teach_text("[To'ldirish rejimi]") == "🧩 Bo'sh joylarni to'ldiramiz"
    assert teach_text("[Sinov chati]\nMijoz xabari: «Narx?»\nBot javobi: «bilmayman»\nEgasining tuzatishi: Kurs bepul,\nvaucher bilan") == (
        "✏️ Sinov suhbatidagi tuzatish: Kurs bepul,\nvaucher bilan")
    assert teach_text("Massaj kursi <b>3 oy</b>") == "Massaj kursi 3 oy"
    assert teach_text("/tahlil (oxirgi 7 kun)") == "«AI tahlil» (oxirgi 7 kun)"


# --------------------------------------------------------------------------- HTTP mijoz
XLSX = b"PK\x03\x04" + b"x" * 300


def trainer_app(log, files):
    replies = {
        ("POST", "queue/resume"): {"message": "✅ 3 ta mijozga javob berishni boshladim."},
        ("POST", "queue/budget_off"): {"message": "♾ Bugungi kunlik limit olib tashlandi."},
        ("POST", "conversation/111/block"): {"message": "🚫 Bloklandi"},
        ("POST", "report"): {"text": "📊 <b>Hisobot</b>"},
        ("POST", "analyze"): {"text": "🔎 Tahlil"},
        ("GET", "suggestions"): {"items": [{"id": 11, "text": "Narx"}, "buzuq"]},
        ("POST", "suggestions/apply"): {"message": "✅ 1 ta", "items": [{"id": 12}]},
        ("POST", "suggestions/reject"): {"message": "🚫 1 ta", "items": []},
        ("POST", "chat"): {"reply": "✅ Yozib qo'ydim"},
        ("GET", "history"): {"items": [{"role": "user", "content": "Narx bepul", "created_at": 1}]},
        ("POST", "history/clear"): {"message": "🧹 Tozalandi"},
        ("POST", "fill"): {"reply": "🧩 1-savol"},
        ("POST", "undo"): {"message": "↩️ Qaytarildi"},
        ("GET", "knowledge"): {"content": "# Baza", "placeholders": ["- Massaj — TO'LDIRING", 7]},
        ("GET", "testchat/state"): {"active": True, "history": [{"role": "user", "content": "Narxi?"}, "buzuq"]},
        ("POST", "testchat/start"): {"message": "🧪 Boshlandi"},
        ("POST", "testchat"): {"ok": True, "text": "🤖 Bepul", "reply": "Bepul", "actions": []},
        ("POST", "testchat/fix"): {"ok": True, "text": "✅ Yangiladim", "again": "🔁 Bepul"},
        ("POST", "tests"): {"text": "🧪 Sinov: 2 ta savol"},
        ("GET", "coach"): {"items": [{"id": 1, "kind": "weekly", "days": 7, "text": "Maslahat", "created_at": 1}]},
        ("POST", "coach/run"): {"ok": True, "text": "📈 Maslahat", "suggestions": 2},
        ("POST", "diagnostics"): {"text": "🩺 Tekshiruv"},
        ("GET", "settings"): {"items": [{"key": "kunlik_limit", "value": "300"}, None]},
        ("POST", "settings"): {"message": "✅ kunlik_limit = 200", "items": [{"key": "kunlik_limit", "value": "200"}]},
        ("GET", "logs"): {"lines": ["21.10 10:14:02 WARN instagram: chegara", 5]},
        ("POST", "backup"): {"message": "💾 Zaxira nusxa olindi"},
    }

    async def handle(request):
        body = await request.json() if request.method == "POST" else None
        path = request.raw_path.split("?")[0].removeprefix("/trainer/")
        log.append((request.method, path.removeprefix("api/"), body or (dict(request.query) or None)))
        if request.headers.get("X-Trainer-Key") != "kalit-123456":
            return web.json_response({"error": "forbidden"}, status=403)
        if path == "export.xlsx":  # fayl — API'dan tashqarida
            if files["content"] is None:
                return web.Response(text="not found", status=404)
            return web.Response(body=files["content"], content_type="application/octet-stream")
        found = replies.get((request.method, path.removeprefix("api/")))
        return web.json_response(found) if found is not None else web.json_response({"error": "not found"}, status=404)

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handle)
    return app


def test_http_client_v125(monkeypatch):
    async def go():
        log, waits, files = [], [], {"content": XLSX}
        server = TestServer(trainer_app(log, files))
        await server.start_server()
        real = instabot.aiohttp.ClientTimeout
        monkeypatch.setattr(instabot.aiohttp, "ClientTimeout", lambda total: waits.append(total) or real(total=total))
        try:
            base = str(server.make_url("/")).rstrip("/")
            client = HttpInstabot(base, "kalit-123456")
            assert await client.queue_resume(False) == "✅ 3 ta mijozga javob berishni boshladim."
            assert log[-1] == ("POST", "queue/resume", {"answer": False})
            assert (await client.budget_off()).startswith("♾") and log[-1] == ("POST", "queue/budget_off", None)
            assert await client.block("111", True) == "🚫 Bloklandi" and log[-1][2] == {"blocked": True}
            assert await client.report(168) == "📊 <b>Hisobot</b>" and log[-1] == ("POST", "report", {"hours": 168})
            assert await client.suggestions() == [{"id": 11, "text": "Narx"}]  # buzuq yozuv tashlanadi
            assert await client.suggestions_apply([11, "12"]) == {"message": "✅ 1 ta", "items": [{"id": 12}]}
            assert log[-1] == ("POST", "suggestions/apply", {"ids": [11, 12]})
            assert (await client.suggestions_reject([12]))["items"] == [] and log[-1][1] == "suggestions/reject"
            assert (await client.teach_history())[0]["content"] == "Narx bepul" and log[-1] == ("GET", "history", None)
            assert await client.teach_clear() == "🧹 Tozalandi" and await client.undo() == "↩️ Qaytarildi"
            assert await client.knowledge() == {"content": "# Baza", "placeholders": ["- Massaj — TO'LDIRING", "7"]}
            assert (await client.coach())[0]["kind"] == "weekly"
            assert await client.test_state() == {"active": True, "history": [{"role": "user", "content": "Narxi?"}]}
            assert await client.test_start() == "🧪 Boshlandi" and log[-1] == ("POST", "testchat/start", None)
            assert await client.settings() == [{"key": "kunlik_limit", "value": "300"}]
            assert (await client.settings_reset("kunlik_limit"))["items"] == [{"key": "kunlik_limit", "value": "200"}]
            assert log[-1] == ("POST", "settings", {"key": "kunlik_limit", "reset": True})
            assert await client.logs() == ["21.10 10:14:02 WARN instagram: chegara", "5"]
            assert set(waits) == {instabot.TIMEOUT}  # oddiy amallar — qisqa kutish

            waits.clear()  # AI amallari uzoq kutiladi
            assert await client.analyze(14) == "🔎 Tahlil" and log[-1] == ("POST", "analyze", {"days": 14})
            assert await client.teach("Narx bepul") == "✅ Yozib qo'ydim" and log[-1] == ("POST", "chat", {"message": "Narx bepul"})
            assert await client.fill() == "🧩 1-savol" and log[-1] == ("POST", "fill", None)
            assert (await client.test_message("Narxi?"))["reply"] == "Bepul" and log[-1] == ("POST", "testchat", {"message": "Narxi?"})
            assert (await client.test_fix("Bepul de"))["again"] == "🔁 Bepul"
            assert log[-1] == ("POST", "testchat/fix", {"correction": "Bepul de"})
            assert await client.coach_run(None) == {"ok": True, "text": "📈 Maslahat", "suggestions": 2}
            assert log[-1] == ("POST", "coach/run", {"days": 0})
            assert await client.diagnostics() == "🩺 Tekshiruv"
            assert (await client.settings_set("kunlik_limit", "200"))["message"] == "✅ kunlik_limit = 200"  # model sinovi bo'lishi mumkin
            assert log[-1] == ("POST", "settings", {"key": "kunlik_limit", "value": "200"})
            assert waits == [instabot.AI_TIMEOUT] * 8 and instabot.AI_TIMEOUT >= 120
            waits.clear()
            assert await client.tests() == "🧪 Sinov: 2 ta savol" and waits == [instabot.TESTS_TIMEOUT]
            assert instabot.TESTS_TIMEOUT > instabot.AI_TIMEOUT
            waits.clear()
            assert await client.backup() == "💾 Zaxira nusxa olindi" and waits == [instabot.FILE_TIMEOUT]

            # Excel fayli: kalit sarlavhada, kunlar chegaralangan
            assert await client.leads_xlsx(30) == XLSX and log[-1] == ("GET", "export.xlsx", {"days": "30"})
            await client.leads_xlsx(5000)
            assert log[-1][2] == {"days": "366"}
            files["content"] = b"<html>Caddy</html>"  # fayl o'rniga boshqa narsa
            with pytest.raises(InstabotError) as err:
                await client.leads_xlsx(30)
            assert "INSTABOT_URL" in str(err.value) and err.value.retryable
            files["content"] = XLSX
            monkeypatch.setattr(instabot, "FILE_MAX", 100)
            with pytest.raises(InstabotError) as err:
                await client.leads_xlsx(30)
            assert "juda katta" in str(err.value)
            files["content"] = None  # eski Instagram boti
            with pytest.raises(InstabotError) as err:
                await client.leads_xlsx(30)
            assert "yangilang" in str(err.value)
            with pytest.raises(InstabotError) as err:
                await HttpInstabot(base, "boshqa-kalit").leads_xlsx(30)
            assert err.value.auth and "INSTABOT_KEY" in str(err.value)
            with pytest.raises(InstabotError) as err:
                await HttpInstabot("http://127.0.0.1:9", "kalit-123456", timeout=3).leads_xlsx(30)
            assert err.value.retryable

            with pytest.raises(InstabotError) as err:  # eski Instagram boti (bu manzil yo'q)
                await client.block("999", True)
            assert "yangilang" in str(err.value)
        finally:
            await server.close()
    run(go())


# --------------------------------------------------------------------------- API
def test_queue_and_block_api(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            await api.call("POST", "/api/ig/queue/resume", {"answer": True}, status=409)  # ulanmagan
            fake = connect(api.env)
            fake.waiting, fake.budget = 3, True
            ov = await api.call("GET", "/api/ig/overview")
            assert ov["waiting"] == 3 and ov["budget_exceeded"] is True and ov["suggestions"] == 3 and ov["placeholders"] == 1
            assert ov["queue"] == {"ai_down": False, "deferred": 3, "replies_today": 35, "daily_limit": 300,
                                   "text": "🟢 Claude ishlayapti\n⏳ Navbat bo'sh\n📊 Bugun: 35 / 300 javob & 4 lid"}

            await api.call("POST", "/api/ig/queue/resume", {}, status=400)
            await api.call("POST", "/api/ig/queue/resume", {"answer": "ha"}, status=400)
            res = await api.call("POST", "/api/ig/queue/resume", {"answer": True})
            assert res == {"ok": True, "message": "✅ 3 ta mijozga javob berishni boshladim."}
            assert fake.calls[-1] == ("queue_resume", True)
            assert (await api.call("GET", "/api/ig/overview"))["waiting"] == 0  # kesh tozalangan
            fake.waiting = 2
            res = await api.call("POST", "/api/ig/queue/resume", {"answer": False})
            assert res["message"] == "🚫 2 ta suhbat o'tkazib yuborildi." and fake.calls[-1] == ("queue_resume", False)
            res = await api.call("POST", "/api/ig/queue/budget_off", {})
            assert res["message"] == "♾ Bugungi kunlik limit olib tashlandi." and fake.budget is False
            assert (await api.call("GET", "/api/ig/overview"))["budget_exceeded"] is False

            fake.ai_down = fake.hint = True
            api.env.ctx.reports.instagram.forget()
            ov = await api.call("GET", "/api/ig/overview")
            assert ov["queue"]["ai_down"] is True
            assert ov["queue"]["text"].startswith("🔴 Claude ishlamayapti: hisobda mablag' tugagan")
            # ogohlantirishdagi Instagram boti buyrug'i — ilovadagi nomi bilan (chatdagi /instagram da ham)
            assert ov["alerts"][1] == "Bilimlar bazasida 1 ta to'ldirilmagan joy bor — «Bo'sh joylarni to'ldirish» bilan to'ldiring"
            api.env.session.clear()
            await api.env.send_text("/instagram")
            assert "«Bo'sh joylarni to'ldirish» bilan to'ldiring" in api.env.session.of("SendMessage")[-1].text
            assert "/toldir" not in api.env.session.of("SendMessage")[-1].text

            # bloklash
            assert (await api.call("GET", "/api/ig/chats/111"))["blocked"] is False
            await api.call("POST", "/api/ig/chats/111/block", {}, status=400)
            await api.call("POST", "/api/ig/chats/111/block", {"blocked": 1}, status=400)
            await api.call("POST", "/api/ig/chats/bad%20id!/block", {"blocked": True}, status=400)
            res = await api.call("POST", "/api/ig/chats/111/block", {"blocked": True})
            assert res == {"ok": True, "blocked": True, "message": "🚫 Bloklandi"} and fake.calls[-1] == ("block", "111", True)
            assert (await api.call("GET", "/api/ig/chats/111"))["blocked"] is True
            res = await api.call("POST", "/api/ig/chats/111/block", {"blocked": False})
            assert res["message"] == "✅ Blokdan chiqarildi" and fake.blocked == set()

            # faqat egasi
            await api.env.ctx.reports.store.add_person("leader", username="rahbar_1", user_id=None, name="Rahbar")
            await api.env.db.add_member(MEMBER, "Ali", "ali")
            calls = len(fake.calls)
            for user in ((LEADER, "rahbar_1"), (MEMBER, "ali")):
                for method, path, body in (
                        ("POST", "/api/ig/queue/resume", {"answer": True}), ("POST", "/api/ig/queue/budget_off", {}),
                        ("POST", "/api/ig/chats/111/block", {"blocked": True}), ("GET", "/api/ig/bot", None),
                        ("GET", "/api/ig/knowledge", None), ("POST", "/api/ig/teach", {"text": "narx 1 so'm"}),
                        ("POST", "/api/ig/teach/fill", {}), ("POST", "/api/ig/suggestions/apply", {"ids": [11]}),
                        ("POST", "/api/ig/analyze", {"days": 7}), ("POST", "/api/ig/tests", {}),
                        ("GET", "/api/ig/test", None), ("POST", "/api/ig/test", {"text": "narx"}),
                        ("POST", "/api/ig/test/fix", {"text": "bepul"}), ("GET", "/api/ig/settings", None),
                        ("POST", "/api/ig/settings", {"key": "kunlik_limit", "value": "1"}), ("GET", "/api/ig/logs", None),
                        ("POST", "/api/ig/backup", {}), ("POST", "/api/ig/leads/excel", {"days": 30})):
                    await api.call(method, path, body, user=user, status=403)
            assert len(fake.calls) == calls and not api.env.ctx.reports.instagram.busy
            assert not api.env.session.of("SendDocument")
        finally:
            await api.close()
    run(go())


def test_teach_suggestions_and_knowledge_api(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            for path in ("/api/ig/bot", "/api/ig/suggestions", "/api/ig/teach", "/api/ig/knowledge", "/api/ig/coach",
                         "/api/ig/test", "/api/ig/settings", "/api/ig/logs"):
                assert (await api.call("GET", path, status=409))["error"] == "not_connected"
            fake = connect(api.env)

            bot = await api.call("GET", "/api/ig/bot")
            assert bot == {"account": "talim_akademiyasi", "version": "4.0.0", "paused": False, "ai_down": False,
                           "suggestions": 3, "placeholders": 1, "learned": 5, "questions": 2, "busy": [],
                           "state": "🟢 Claude ishlayapti\n⏳ Navbat bo'sh\n📊 Bugun: 35 / 300 javob & 4 lid"}

            # o'qitish suhbati
            history = await api.call("GET", "/api/ig/teach")
            assert history == {"placeholders": 1, "items": [  # tizim yozuvi ko'rinmaydi, teglar olib tashlangan
                {"mine": True, "text": "Massaj kursi 3 oy davom etadi", "time": "21.10 10:00"},
                {"mine": False, "text": "✅ Kurslar bo'limiga qo'shdim: massaj — 3 oy.", "time": "21.10 10:00"}]}
            res = await api.call("POST", "/api/ig/teach", {"text": "  Yangi filial — Chilonzor  "})
            assert res == {"ok": True, "reply": "✅ Yozib qo'ydim: Yangi filial — Chilonzor"}
            assert fake.calls[-1] == ("teach", "Yangi filial — Chilonzor")
            assert len((await api.call("GET", "/api/ig/teach"))["items"]) == 4
            await api.call("POST", "/api/ig/teach", {"text": "  "}, status=400)
            await api.call("POST", "/api/ig/teach", {}, status=400)
            assert "4000" in (await api.call("POST", "/api/ig/teach", {"text": "x" * 4001}, status=400))["message"]

            # bo'sh joylarni to'ldirish: o'qituvchi o'zi savol beradi; tarixda xizmat belgisi o'rniga tushunarli matn
            res = await api.call("POST", "/api/ig/teach/fill", {})
            assert res == {"ok": True, "reply": "🧩 Bazada 1 ta bo'sh joy bor. 1-savol: Kompyuter kursi qancha davom etadi?"}
            items = (await api.call("GET", "/api/ig/teach"))["items"]
            assert items[-2]["text"] == "🧩 Bo'sh joylarni to'ldiramiz" and items[-2]["mine"] is True

            res = await api.call("POST", "/api/ig/teach/undo", {})
            assert res["message"] == ("↩️ Oxirgi o'zgarish qaytarildi. Bazadan chiqib ketgan 2 ta taklif yana "
                                      "«Takliflar» ro'yxatiga qaytdi.")
            assert (await api.call("POST", "/api/ig/teach/clear", {}))["message"] == "🧹 O'qitish suhbati tozalandi."
            assert (await api.call("GET", "/api/ig/teach"))["items"] == [] and ("teach_clear",) in fake.calls

            # takliflar
            found = await api.call("GET", "/api/ig/suggestions")
            assert [x["id"] for x in found["items"]] == [11, 12, 13]
            assert found["items"][0] == {"id": 11, "kind": "fact", "section": "Narx", "source": "eski suhbatlar",
                                         "text": "Massaj kursi ham bepul (vaucher bilan)", "why": "3 ta mijoz so'radi",
                                         "time": "21.10 08:15"}
            for bad in ({}, {"ids": []}, {"ids": "11"}, {"ids": [True]}, {"ids": [0]}, {"ids": [1.5]}, {"ids": ["11"]},
                        {"ids": list(range(1, 102))}):
                await api.call("POST", "/api/ig/suggestions/apply", bad, status=400)
            await api.call("POST", "/api/ig/suggestions/delete", {"ids": [11]}, status=404)
            res = await api.call("POST", "/api/ig/suggestions/apply", {"ids": [11, 11]})
            assert res["message"] == "✅ 1 ta taklif bilimlar bazasiga qo'shildi." and fake.calls[-1] == ("apply", [11])
            assert [x["id"] for x in res["items"]] == [12, 13]
            res = await api.call("POST", "/api/ig/suggestions/reject", {"ids": [12, 13]})
            assert res == {"ok": True, "message": "🚫 2 ta taklif rad etildi.", "items": []}
            assert (await api.call("GET", "/api/ig/bot"))["suggestions"] == 0

            # bilimlar bazasi (faqat ko'rish)
            kb = await api.call("GET", "/api/ig/knowledge")
            assert kb["content"].startswith("# TTA bilimlar bazasi") and "Massaj kursi ham bepul" in kb["content"]
            assert kb["placeholders"] == ["- Massaj — TO'LDIRING"] and kb["cut"] is False and kb["size"] == len(fake.kb)
            fake.kb = "x" * 70000
            kb = await api.call("GET", "/api/ig/knowledge")
            assert len(kb["content"]) == 60000 and kb["cut"] is True and kb["size"] == 70000
            res = await api.client.post("/api/ig/knowledge", json={"content": "buzish"},  # ilovadan tahrirlanmaydi
                                        headers={"Authorization": "tma " + init_data(OWNER, "shohrux")})
            assert res.status == 405

            # hisobot va tekshiruv (kalitga o'xshagan qiymat yopiladi)
            res = await api.call("POST", "/api/ig/report", {"hours": 168})
            assert res == {"ok": True, "hours": 168, "text": "📊 Hisobot — oxirgi 168 soat\n💬 Suhbatlar: 12 & lidlar: 4\nBot javoblari: 35"}
            for bad in ({}, {"hours": 1}, {"hours": "24"}, {"hours": True}, {"hours": [24]}):
                await api.call("POST", "/api/ig/report", bad, status=400)
            res = await api.call("POST", "/api/ig/diagnostics", {})
            assert res["text"].startswith("🩺 Tekshiruv — TTA Instagram bot v4.5.0") and "<b>" not in res["text"]
            assert "q" * 20 not in res["text"] and "Kalit: " in res["text"]

            # Instagram boti javob bermasa
            fake.error = InstabotError("Instagram botiga ulanib bo'lmadi", retryable=True)
            api.env.ctx.reports.instagram.forget()
            for method, path, body in (("GET", "/api/ig/bot", None), ("GET", "/api/ig/suggestions", None),
                                       ("POST", "/api/ig/teach", {"text": "narx"}), ("POST", "/api/ig/test", {"text": "narx"}),
                                       ("POST", "/api/ig/queue/budget_off", {}), ("GET", "/api/ig/settings", None),
                                       ("POST", "/api/ig/backup", {}), ("POST", "/api/ig/leads/excel", {"days": 30})):
                data = await api.call(method, path, body, status=502)
                assert data["error"] == "instagram" and data["message"] == "Instagram botiga ulanib bo'lmadi"
        finally:
            await api.close()
    run(go())


def test_test_chat_api(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            fake = connect(api.env)
            assert await api.call("GET", "/api/ig/test") == {"active": False, "items": []}
            res = await api.call("POST", "/api/ig/test/fix", {"text": "Bepul de"}, status=400)  # hali xabar yo'q
            assert res["message"].startswith("Sinov chatida hali xabar yo'q")

            res = await api.call("POST", "/api/ig/test", {"text": "  Narxi qancha?  "})  # «start»siz ham boshlanadi
            assert res == {"ok": True, "reply": "Kurslarimiz bepul — vaucher bilan. Telefon raqamingizni qoldirasizmi?",
                           "actions": ["Mijozdan telefon so'raladi"]}
            assert fake.calls[-1] == ("test_message", "Narxi qancha?")
            assert await api.call("GET", "/api/ig/test") == {"active": True, "items": [
                {"mine": True, "text": "Narxi qancha?"},
                {"mine": False, "text": "Kurslarimiz bepul — vaucher bilan. Telefon raqamingizni qoldirasizmi?"}]}
            await api.call("POST", "/api/ig/test", {"text": ""}, status=400)
            await api.call("POST", "/api/ig/test", {"text": "x" * 2001}, status=400)

            # tuzatish: bilimlar bazasi o'zgaradi, o'sha savolga yangi javob
            for bad in ({}, {"text": " "}, {"text": "x" * 4001}):
                await api.call("POST", "/api/ig/test/fix", bad, status=400)
            res = await api.call("POST", "/api/ig/test/fix", {"text": "Avval kursni so'ra"})
            assert res == {"ok": True, "note": "✅ Narx bo'limini yangiladim.",
                           "again": "🔁 Endi o'sha savolga bot shunday javob beradi:\n\n🤖 Tuzatilgan javob: Avval kursni so'ra"}
            state = await api.call("GET", "/api/ig/test")
            assert state["items"][-1] == {"mine": False, "text": "Tuzatilgan javob: Avval kursni so'ra"}
            assert "Avval kursni so'ra" in fake.kb
            teach = (await api.call("GET", "/api/ig/teach"))["items"]  # tuzatish o'qitish suhbatida ham ko'rinadi
            assert teach[-2]["text"] == "✏️ Sinov suhbatidagi tuzatish: Avval kursni so'ra"

            res = await api.call("POST", "/api/ig/test/start", {})
            assert res == {"ok": True, "message": "Sinov suhbati yangidan boshlandi"}
            assert await api.call("GET", "/api/ig/test") == {"active": True, "items": []}

            fake.ai_down = True  # AI javob bermasa — sababi bilan
            res = await api.call("POST", "/api/ig/test", {"text": "Salom"}, status=502)
            assert res["message"] == "⚠️ Claude ishlamayapti: hisobda mablag' tugagan"
        finally:
            await api.close()
    run(go())


def test_settings_logs_backup_and_excel_api(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env = api.env
            fake = connect(env)

            # sozlamalar: guruhlab, tahrirlash qiymati bilan
            data = await api.call("GET", "/api/ig/settings")
            assert [g["name"] for g in data["groups"]] == ["Claude", "Limitlar", "Ish tartibi", "Imkoniyatlar"]
            assert data["total"] == 7 and data["changed"] == 2
            assert data["groups"][0]["items"][1] == {
                "key": "zaxira_model", "label": "Asosiy model band bo'lsa ishlatiladigan model (bo'sh — yo'q)",
                "kind": "model", "value": "—", "edit": "", "default": "—", "changed": False}
            assert data["groups"][2]["items"][1]["edit"] == "4"  # 4.0 emas
            assert data["groups"][3]["items"] == [
                {"key": "tugmalar", "label": "Javob ostida tez tanlov tugmalari", "kind": "bool", "value": "ha", "edit": "ha",
                 "default": "ha", "changed": False, "on": True},
                {"key": "rasm", "label": "Mijoz yuborgan rasmni ko'rish", "kind": "bool", "value": "yo'q", "edit": "yo'q",
                 "default": "ha", "changed": True, "on": False}]

            res = await api.call("POST", "/api/ig/settings", {"key": "kunlik_limit", "value": " 200 "})
            assert res["ok"] is True and res["message"] == "✅ kunlik_limit = 200" and res["changed"] == 3
            assert res["groups"][1]["items"][0]["value"] == "200" and fake.calls[-1] == ("setting", "kunlik_limit", "200")
            res = await api.call("POST", "/api/ig/settings", {"key": "kunlik_limit", "value": 150})  # son ham bo'ladi
            assert fake.calls[-1] == ("setting", "kunlik_limit", "150")
            res = await api.call("POST", "/api/ig/settings", {"key": "rasm", "value": True})  # tumbler
            assert res["groups"][3]["items"][1]["on"] is True and fake.calls[-1] == ("setting", "rasm", "ha")
            res = await api.call("POST", "/api/ig/settings", {"key": "tugmalar", "value": False})
            assert res["groups"][3]["items"][0]["on"] is False and fake.calls[-1] == ("setting", "tugmalar", "yo'q")
            res = await api.call("POST", "/api/ig/settings", {"key": "zaxira_model", "value": ""})  # bo'sh — o'chirish
            assert res["message"] == "✅ zaxira_model = —"
            res = await api.call("POST", "/api/ig/settings", {"key": "ish_vaqti", "reset": True})
            assert res["message"] == "↩️ ish_vaqti standart qiymatga qaytdi: —" and fake.calls[-1] == ("setting_reset", "ish_vaqti")
            assert res["groups"][2]["items"][0]["changed"] is False

            # Instagram boti rad etsa — sababi bilan, hech narsa o'zgarmaydi
            res = await api.call("POST", "/api/ig/settings", {"key": "kunlik_limit", "value": "ko'p"}, status=400)
            assert res["message"] == "kunlik_limit: butun son yozing"
            res = await api.call("POST", "/api/ig/settings", {"key": "kunlik_limit", "value": "-5"}, status=400)
            assert res["message"] == "kunlik_limit: 0 dan 100000 gacha bo'lishi kerak"
            res = await api.call("POST", "/api/ig/settings", {"key": "yoq_sozlama", "value": "1"}, status=400)
            assert res["message"].startswith("Bunday sozlama yo'q: yoq_sozlama")
            calls = len(fake.calls)
            for bad in ({}, {"key": "Kunlik Limit", "value": "1"}, {"key": "x" * 41, "value": "1"}, {"key": 5, "value": "1"},
                        {"key": "kunlik_limit"}, {"key": "kunlik_limit", "value": None}, {"key": "kunlik_limit", "value": ["1"]},
                        {"key": "kunlik_limit", "value": "x" * 201}, {"key": "kunlik_limit", "value": "1\n2"},
                        {"key": "kunlik_limit", "reset": "ha"}):
                await api.call("POST", "/api/ig/settings", bad, status=400)
            assert len(fake.calls) == calls

            # loglar: yangisi tepada, tokenga o'xshagan qiymat yopilgan
            logs = await api.call("GET", "/api/ig/logs")
            assert logs["errors"] == 1 and logs["warnings"] == 1 and len(logs["items"]) == 3
            assert logs["items"][0]["level"] == "info" and logs["items"][0]["time"] == "" and len(logs["items"][0]["text"]) == 600
            assert logs["items"][1] == {"day": "21.10", "time": "10:15:40", "level": "error", "name": "handlers",
                                        "text": "javob yuborilmadi | ClientError: token=…"}
            assert logs["items"][2] == {"day": "21.10", "time": "10:14:02", "level": "warning", "name": "instagram",
                                        "text": "Meta chegarasi yaqin: 80%"}

            # zaxira nusxa
            res = await api.call("POST", "/api/ig/backup", {})
            assert res == {"ok": True, "message": "💾 Zaxira nusxa olindi: data/backups/instabot-20261021-1015.db"}

            # lidlar Excel — egasining chatiga hujjat
            for bad in ({"days": 5}, {"days": "30"}, {"days": True}, {"days": None}):
                await api.call("POST", "/api/ig/leads/excel", bad, status=400)
            env.session.clear()
            res = await api.call("POST", "/api/ig/leads/excel", {"days": 90})
            assert res == {"ok": True, "message": "Excel fayli chatga yuborildi"} and fake.calls[-1] == ("xlsx", 90)
            doc = env.session.of("SendDocument")[-1]
            assert doc.chat_id == OWNER and doc.document.filename == "instagram-lidlar-90-kun.xlsx"
            assert doc.document.data.startswith(b"PK") and doc.caption == "📷 Instagram lidlari — so'nggi 90 kun"
            await api.call("POST", "/api/ig/leads/excel", {})  # standart — 30 kun
            assert fake.calls[-1] == ("xlsx", 30)

            original = env.session.make_request  # bot egasiga yoza olmasa — tushunarli xabar

            async def blocked(bot_, method, timeout=None):
                if type(method).__name__ == "SendDocument":
                    raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
                return await original(bot_, method, timeout)
            env.session.make_request = blocked
            res = await api.call("POST", "/api/ig/leads/excel", {"days": 7}, status=409)
            assert "/start" in res["message"]
        finally:
            await api.close()
    run(go())


def test_analysis_coach_and_tests_run_in_background(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env = api.env
            assert (await api.call("POST", "/api/ig/analyze", {"days": 7}, status=409))["error"] == "not_connected"
            fake = connect(env)
            for bad in ({"days": 5}, {"days": "7"}, {"days": True}, {"days": None}):
                await api.call("POST", "/api/ig/analyze", bad, status=400)
                await api.call("POST", "/api/ig/coach/run", bad, status=400)

            # tahlil: javob darhol, natija — egasining chatiga oddiy matn
            fake.gate = asyncio.Event()
            env.session.clear()
            res = await api.call("POST", "/api/ig/analyze", {"days": 14})
            assert res == {"ok": True, "started": True, "message": "Boshlandi — natija 1–3 daqiqada chatga keladi"}
            await asyncio.sleep(0)
            assert (await api.call("GET", "/api/ig/bot"))["busy"] == ["analyze"] and not texts(env)
            again = await api.call("POST", "/api/ig/analyze", {"days": 7}, status=409)
            assert again["error"] == "busy" and "allaqachon" in again["message"]
            started = await api.call("POST", "/api/ig/coach/run", {"days": 7})  # boshqa amallar — yonma-yon
            assert started["started"] is True and (await api.call("POST", "/api/ig/tests", {}))["started"] is True
            assert (await api.call("GET", "/api/ig/bot"))["busy"] == ["analyze", "coach", "tests"]
            assert (await api.call("GET", "/api/ig/coach"))["busy"] is True
            assert (await api.call("POST", "/api/ig/coach/run", {"days": 7}, status=409))["error"] == "busy"
            assert (await api.call("POST", "/api/ig/tests", {}, status=409))["message"].startswith("Sinov allaqachon ketmoqda")
            fake.gate.set()
            await finished(env)
            sent = env.session.of("SendMessage")
            assert {m.chat_id for m in sent} == {OWNER} and all(m.parse_mode != "HTML" for m in sent)
            assert sorted(texts(env)) == sorted([
                "📷 Instagram — suhbatlar tahlili (14 kun)\n\n🔎 Suhbatlar tahlili (14 kun)\n"
                "1. Narx haqida ko'p so'rashadi <bazada yo'q>",
                "📷 Instagram — maslahatchi (7 kun)\n\n📈 Maslahat (7 kun)\n1. Javob tezligini oshiring\n\n"
                "💡 2 ta yangi taklif — ilovada: Instagram → Bot → Takliflar",
                "📷 Instagram — sinov savollari\n\n🧪 Sinov: 2 ta savol\n\n1. 👤 Narxi qancha?\n   🤖 Kurslar bepul\n\n"
                "2. 👤 Manzil?\n   🤖 Yashnobod\n\nJavob yoqmasa — to'g'risini «O'qitish suhbati»ga yozing — bazaga kiritiladi."])
            assert ("analyze", 14) in fake.calls and ("coach_run", 7) in fake.calls and ("tests",) in fake.calls
            coach = await api.call("GET", "/api/ig/coach")
            assert coach["busy"] is False and [x["id"] for x in coach["items"]] == [3, 2, 1]
            assert coach["items"][1] == {"id": 2, "kind": "weekly", "days": 7, "time": "20.10 10:15",
                                         "text": "📈 Haftalik maslahat\n1. Narx savoliga tezroq javob bering"}

            # standart davr va «ma'lumot kam»
            fake.gate = None
            env.session.clear()
            await api.call("POST", "/api/ig/analyze", {})
            await api.call("POST", "/api/ig/coach/run", {"days": 30})
            await finished(env)
            assert ("analyze", 7) in fake.calls
            assert "📷 Instagram — maslahatchi (30 kun)\n\nMaslahat uchun ma'lumot kam." in texts(env)

            # xato — egasi sababini chatda ko'radi, «band» holati qolmaydi
            fake.error = InstabotError("Instagram: Claude ishlamayapti", retryable=True)
            env.session.clear()
            fake.gate = asyncio.Event()  # ulanish tekshiruvidan keyin xato bersin
            await api.call("POST", "/api/ig/analyze", {"days": 7})
            fake.gate.set()
            await finished(env)
            assert texts(env) == ["📷 Instagram — suhbatlar tahlili (7 kun)\n\n⚠️ Instagram: Claude ishlamayapti"]
            fake.error = None
            assert (await api.call("POST", "/api/ig/analyze", {"days": 7}))["started"] is True  # qayta boshlasa bo'ladi
            await finished(env)

            # bot to'xtasa — tugallanmagan vazifa bekor qilinadi, yarim natija yuborilmaydi
            fake.gate = asyncio.Event()
            env.session.clear()
            await api.call("POST", "/api/ig/analyze", {"days": 7})
            await asyncio.sleep(0)
            assert env.ctx.reports.instagram.busy == {"analyze"}
            await env.ctx.reports.instagram.stop()
            assert not env.ctx.reports.instagram.busy and not env.ctx.reports.instagram._jobs and not texts(env)
            fake.gate = None

            # uzun natija bo'laklanadi
            async def long_text(days):
                return "\n".join(f"{i}. Tavsiya matni — {'so`z ' * 12}" for i in range(1, 160))
            fake.analyze = long_text
            env.session.clear()
            await api.call("POST", "/api/ig/analyze", {"days": 7})
            await finished(env)
            parts = texts(env)
            assert len(parts) > 1 and all(len(x) <= 4096 for x in parts) and parts[0].startswith("📷 Instagram — suhbatlar")
            assert "159. Tavsiya matni" in parts[-1]

            async def one_line(days):  # qatorlarga bo'linmagan matn ham sig'adi
                return "tavsiya " * 1500
            fake.analyze = one_line
            env.session.clear()
            await api.call("POST", "/api/ig/analyze", {"days": 7})
            await finished(env)
            parts = texts(env)
            assert len(parts) >= 3 and all(len(x) <= 4096 for x in parts) and sum(x.count("tavsiya") for x in parts) == 1500
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- brauzer
SCREEN = "document.querySelector('#screen').textContent"
SHEET = "(document.querySelector('.sheet') || {textContent: ''}).textContent"
HASH = "location.hash"


async def toast(page, part: str) -> None:
    await page.wait_for_function("(part) => document.querySelector('#toast').textContent.includes(part)", arg=part)


async def answered(page, path: str, click: str, status: int = 200) -> None:
    """Tugma bosiladi → shu manzilga so'rov javobi keladi → ekran tayyor."""
    async with page.expect_response(lambda r: r.url.endswith(path) and r.status == status):
        await page.click(click)
    await settled(page)


async def open_sub(page, name: str) -> None:
    """«Bot» hub'idagi qator → ichki ekran."""
    await navigate(page, lambda: page.evaluate(
        "(name) => document.querySelector('[data-action=ig-sub][data-to=' + name + ']').click()", name))
    assert await page.evaluate(HASH) == "#ig-bot/" + name


async def up(page) -> None:
    await navigate(page, lambda: page.click("[data-action=ig-up]"))
    assert await page.evaluate(HASH) == "#ig-bot"


def test_queue_block_and_excel_in_mini_app(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env = api.env
            fake = connect(env)
            fake.waiting, fake.budget, fake.ai_down = 3, True, True
            async with chromium() as open_page:
                page, base = await open_page(api, width=360)
                await page.goto(base + "#ig-home")
                await settled(page)
                text = await page.evaluate(SCREEN)
                assert "AI ishlamayapti — bot hozir javob bera olmayapti, navbatda 3 ta suhbat" in text
                assert "Bugungi javob limiti tugagan (35 / 300)" in text and "3 ta mijoz pauza paytida yozgan" in text
                assert "Bot holatiAI ishlamayapti" in text and "3 ta yangi taklif · 1 ta bo'sh joy" in text
                tabs = await page.evaluate("[...document.querySelectorAll('.tab')].map((t) => t.dataset.tab)")
                assert tabs == ["ig-home", "ig-chats", "ig-ask", "ig-leads", "ig-bot", "choose"]

                await page.click(".callout [data-action=ig-state]")  # holat matni — teglarsiz
                await page.wait_for_selector(".sheet #ig-text")
                assert "🔴 Claude ishlamayapti: hisobda mablag' tugagan" in await page.evaluate(SHEET)
                await page.mouse.click(5, 5)  # oynadan tashqari — yopiladi
                await page.wait_for_selector(".sheet", state="detached")

                # kutayotganlarga javob berish
                await answered(page, "/api/ig/queue/resume", "[data-action=ig-queue][data-answer='1']")
                assert ("queue_resume", True) in fake.calls
                await toast(page, "3 ta mijozga javob berishni boshladim")
                assert "pauza paytida yozgan" not in await page.evaluate(SCREEN)

                # kunlik limit — tasdiq bilan
                await page.click("[data-action=ig-budget-ask]")
                await page.wait_for_selector(".sheet [data-action=ig-budget]")
                assert "cheklovsiz javob beradi" in await page.evaluate(SHEET) and fake.budget is True
                await answered(page, "/api/ig/queue/budget_off", ".sheet [data-action=ig-budget]")
                assert fake.budget is False and "limiti tugagan" not in await page.evaluate(SCREEN)
                assert not await page.query_selector(".sheet")

                # o'tkazib yuborish — tasdiq; «Bekor qilish» hech narsa qilmaydi
                fake.waiting = 2
                await go_hash(page, "#ig-ask")
                await go_hash(page, "#ig-home")
                await page.click("[data-action=ig-skip-ask]")
                await page.wait_for_selector(".sheet [data-action=ig-queue]")
                assert "2 ta mijoz pauza paytida yozgan" in await page.evaluate(SHEET)
                await page.click(".sheet [data-action=ig-sheet-close]")
                await page.wait_for_selector(".sheet", state="detached")
                assert ("queue_resume", False) not in fake.calls
                await page.click("[data-action=ig-skip-ask]")
                await answered(page, "/api/ig/queue/resume", ".sheet [data-action=ig-queue]")
                assert fake.calls.count(("queue_resume", True)) == 1 and ("queue_resume", False) in fake.calls
                assert fake.waiting == 0
                await toast(page, "2 ta suhbat o'tkazib yuborildi")

                # «Botni o'qitish» qatori — Bot ekraniga
                await navigate(page, lambda: page.click("[data-action=ig-go][data-to=ig-bot]"))
                assert await page.evaluate(HASH) == "#ig-bot"

                # suhbat: bloklash (tasdiq bilan) va blokdan chiqarish
                await go_hash(page, "#ig-chats/111")
                assert "Bloklangan" not in await page.evaluate(SCREEN)
                await page.click("[data-action=ig-block-ask]")
                await page.wait_for_selector(".sheet [data-action=ig-block]")
                assert "Mijoz bloklansinmi?" in await page.evaluate(SHEET)
                await answered(page, "/api/ig/chats/111/block", ".sheet [data-action=ig-block]")
                assert fake.blocked == {"111"} and ("block", "111", True) in fake.calls
                assert "Bloklangan — bot bu mijozga javob bermaydi" in await page.evaluate(SCREEN)
                assert not await page.query_selector("[data-action=ig-block-ask]")
                await answered(page, "/api/ig/chats/111/block", "[data-action=ig-block][data-blocked='0']")
                assert fake.blocked == set() and await page.query_selector("[data-action=ig-block-ask]")

                # lidlar → Excel: fayl chatga keladi
                await go_hash(page, "#ig-leads")
                await page.click("[data-action=ig-excel]")
                await page.wait_for_selector(".sheet [data-action=ig-excel-go]")
                assert "Fayl shu botning chatiga keladi" in await page.evaluate(SHEET)
                env.session.clear()
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/leads/excel")):
                    await page.click(".sheet [data-action=ig-excel-go][data-days='90']")
                await toast(page, "Excel fayli chatga yuborildi")
                await page.wait_for_selector(".sheet", state="detached")
                docs = env.session.of("SendDocument")
                assert len(docs) == 1 and docs[0].document.filename == "instagram-lidlar-90-kun.xlsx"
        finally:
            await api.close()
    run(go())


def test_teach_and_test_chat_in_mini_app(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env = api.env
            fake = connect(env)
            async with chromium() as open_page:
                page, base = await open_page(api, width=360)
                await page.goto(base + "#ig-bot")
                await settled(page)
                text = await page.evaluate(SCREEN)
                for part in ("@talim_akademiyasi · o'qitish va tahlil", "O'qitish suhbati", "Sinov suhbati",
                             "3 ta yangi — qo'shish yoki rad etish", "⚠️ 1 ta to'ldirilmagan joy", "Hisobot", "AI tahlil",
                             "Maslahatchi", "Sozlamalar", "Tekshiruv", "Loglar", "Zaxira nusxa", "Instagram boti v4.0.0"):
                    assert part in text, part
                assert await page.evaluate("document.querySelector('.tab.active').dataset.tab") == "ig-bot"

                # ---- o'qitish suhbati
                await open_sub(page, "teach")
                assert await page.evaluate("[...document.querySelectorAll('#ig-teach .msg')].map((m) => m.className)") == [
                    "msg user", "msg assistant"]
                assert "✅ Kurslar bo'limiga qo'shdim" in await page.evaluate(SCREEN)
                fake.gate = asyncio.Event()
                await page.fill("form[data-form=ig-teach] textarea", "Yangi filial — Chilonzor")
                await page.click("form[data-form=ig-teach] button")
                await page.wait_for_selector("#ig-typing")  # xabar darhol ko'rinadi, bot «yozmoqda»
                state = await page.evaluate("""() => ({
                    mine: document.querySelector('#ig-typing').previousElementSibling.textContent,
                    off: document.querySelector('form[data-form=ig-teach] button').disabled,
                    field: document.querySelector('form[data-form=ig-teach] textarea').value})""")
                assert state == {"mine": "Yangi filial — Chilonzor", "off": True, "field": ""}
                await page.fill("form[data-form=ig-teach] textarea", "Ikkinchi xabar")  # javob kelmaguncha — ikkinchisi ketmaydi
                await page.evaluate("document.querySelector('form[data-form=ig-teach]').requestSubmit()")
                await toast(page, "Bot hali javob yozmoqda")
                fake.gate.set()
                await page.wait_for_function("!document.querySelector('#ig-typing')")
                assert await page.evaluate("document.querySelector('#ig-teach .msg:last-child').textContent") == (
                    "✅ Yozib qo'ydim: Yangi filial — Chilonzor")
                assert [c for c in fake.calls if c[0] == "teach"] == [("teach", "Yangi filial — Chilonzor")]
                assert await page.evaluate("document.querySelector('form[data-form=ig-teach] button').disabled") is False
                fake.gate = None

                fake.error = InstabotError("Instagram: Claude ishlamayapti", retryable=True)  # yuborilmasa — matn joyiga qaytadi
                await page.fill("form[data-form=ig-teach] textarea", "Narx 0 so'm")
                await page.click("form[data-form=ig-teach] button")
                await toast(page, "Instagram: Claude ishlamayapti")
                state = await page.evaluate("""() => ({
                    count: document.querySelectorAll('#ig-teach .msg').length,
                    field: document.querySelector('form[data-form=ig-teach] textarea').value})""")
                assert state == {"count": 4, "field": "Narx 0 so'm"}
                fake.error = None

                # bo'sh joylarni to'ldirish: o'qituvchi o'zi savol beradi
                assert await page.evaluate("document.querySelector('[data-action=ig-fill]').textContent") == (
                    "🧩 Bo'sh joylarni to'ldirish · 1")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/teach/fill")):
                    await page.click("[data-action=ig-fill]")
                await page.wait_for_function("!document.querySelector('#ig-typing')")
                assert await page.evaluate("[...document.querySelectorAll('#ig-teach .msg')].slice(-2).map((m) => m.textContent)") == [
                    "🧩 Bo'sh joylarni to'ldiramiz", "🧩 Bazada 1 ta bo'sh joy bor. 1-savol: Kompyuter kursi qancha davom etadi?"]
                assert await page.evaluate("document.querySelector('form[data-form=ig-teach] textarea').value") == "Narx 0 so'm"

                await page.click("[data-action=ig-undo-ask]")  # oxirgi o'zgarishni qaytarish — tasdiq bilan
                await page.wait_for_selector(".sheet [data-action=ig-undo]")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/teach/undo")):
                    await page.click(".sheet [data-action=ig-undo]")
                await toast(page, "«Takliflar» ro'yxatiga qaytdi")
                await page.wait_for_selector(".sheet", state="detached")
                assert fake.calls[-1] == ("undo",)

                await page.click("[data-action=ig-clear-ask]")
                await page.wait_for_selector(".sheet [data-action=ig-teach-clear]")
                await answered(page, "/api/ig/teach/clear", ".sheet [data-action=ig-teach-clear]")
                assert "Botga nimani o'rgatamiz?" in await page.evaluate(SCREEN)
                assert not await page.query_selector("[data-action=ig-clear-ask]") and fake.history == []
                await up(page)  # «‹ Bot» — hub

                # ---- sinov suhbati: mijoz bo'lib yozish, javobni tuzatish
                await open_sub(page, "test")
                assert "Bot qanday javob berishini sinang" in await page.evaluate(SCREEN)
                assert not await page.query_selector("[data-action=ig-test-new]")
                await page.fill("form[data-form=ig-test] textarea", "Narxi qancha?")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/test")):
                    await page.click("form[data-form=ig-test] button")
                await page.wait_for_selector("#ig-test .fix")
                shown = await page.evaluate("""() => ({
                    kinds: [...document.querySelectorAll('#ig-test .msg')].map((m) => m.className),
                    act: document.querySelector('#ig-test .ig-meta.act').textContent,
                    reply: document.querySelector('#ig-test .msg.assistant').firstChild.textContent,
                    fresh: !!document.querySelector('[data-action=ig-test-new]'),
                    empty: !!document.querySelector('#ig-test .empty')})""")
                assert shown == {"kinds": ["msg user", "msg assistant"], "act": "⚙️ Mijozdan telefon so'raladi", "fresh": True,
                                 "reply": "Kurslarimiz bepul — vaucher bilan. Telefon raqamingizni qoldirasizmi?", "empty": False}
                assert fake.calls[-1] == ("test_message", "Narxi qancha?")

                await page.click("#ig-test .fix")
                await page.fill(".sheet form[data-form=ig-test-fix] textarea", "Avval kursni so'ra")
                await answered(page, "/api/ig/test/fix", ".sheet form[data-form=ig-test-fix] button")
                await page.wait_for_selector("#ig-test-note")
                text = await page.evaluate(SCREEN)
                assert "Tuzatish qabul qilindi" in text and "✅ Narx bo'limini yangiladim." in text
                assert await page.evaluate("[...document.querySelectorAll('#ig-test .msg')].map((m) => m.textContent)") == [
                    "Narxi qancha?", "Tuzatilgan javob: Avval kursni so'ra"]
                assert fake.calls[-2] == ("test_fix", "Avval kursni so'ra") and not await page.query_selector(".sheet")

                await page.fill("form[data-form=ig-test] textarea", "Manzil qayerda?")  # keyingi xabar: eslatma ketadi
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/test")):
                    await page.click("form[data-form=ig-test] button")
                await page.wait_for_function("document.querySelectorAll('#ig-test .msg').length === 4 && !document.querySelector('#ig-typing')")
                assert not await page.query_selector("#ig-test-note")
                assert await page.evaluate("document.querySelectorAll('#ig-test .fix').length") == 1

                fake.ai_down = True  # AI javob bermasa — sababi ko'rinadi, matn joyiga qaytadi
                await page.fill("form[data-form=ig-test] textarea", "Salom")
                await page.click("form[data-form=ig-test] button")
                await toast(page, "Claude ishlamayapti: hisobda mablag' tugagan")
                assert await page.evaluate("document.querySelector('form[data-form=ig-test] textarea').value") == "Salom"
                assert await page.evaluate("document.querySelectorAll('#ig-test .msg').length") == 4
                fake.ai_down = False

                await answered(page, "/api/ig/test/start", "[data-action=ig-test-new]")  # yangidan boshlash
                assert "Bot qanday javob berishini sinang" in await page.evaluate(SCREEN) and fake.test == []

                env.session.clear()  # sinov savollari — fon vazifasi, natija chatga
                await page.click("[data-action=ig-tests-ask]")
                await page.wait_for_selector(".sheet [data-action=ig-tests]")
                assert "10 tagacha savolga javob beradi" in await page.evaluate(SHEET)
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/tests")):
                    await page.click(".sheet [data-action=ig-tests]")
                await toast(page, "Boshlandi — natija 1–3 daqiqada chatga keladi")
                await finished(env)
                assert texts(env)[0].startswith("📷 Instagram — sinov savollari\n\n🧪 Sinov: 2 ta savol")
                await up(page)

                # ---- bilimlar bazasi → «Bo'sh joylarni to'ldirish» → o'qitish suhbati o'zi boshlaydi → hub
                await open_sub(page, "knowledge")
                text = await page.evaluate(SCREEN)
                assert "# TTA bilimlar bazasi" in text and "- Avval kursni so'ra" in text
                assert await page.evaluate("document.querySelector('.hist span').textContent") == "Massaj — TO'LDIRING"
                fills = fake.calls.count(("fill",))
                await navigate(page, lambda: page.click("[data-action=ig-fill-go]"))
                assert await page.evaluate(HASH) == "#ig-bot/teach"
                await page.wait_for_function("document.querySelectorAll('#ig-teach .msg').length >= 2 && !document.querySelector('#ig-typing')")
                assert fake.calls.count(("fill",)) == fills + 1
                assert "1-savol: Kompyuter kursi qancha davom etadi?" in await page.evaluate(SCREEN)
                await up(page)
        finally:
            await api.close()
    run(go())


def test_bot_tools_in_mini_app(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env = api.env
            fake = connect(env)
            async with chromium() as open_page:
                page, base = await open_page(api, width=360)
                await page.goto(base + "#ig-bot")
                await settled(page)

                # ---- takliflar
                await open_sub(page, "suggestions")
                assert await page.evaluate("document.querySelectorAll('#ig-sug .ig-q').length") == 3
                text = await page.evaluate(SCREEN)
                assert "Massaj kursi ham bepul (vaucher bilan)" in text and "eski suhbatlar" in text and "Uslub" in text
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/suggestions/apply")):
                    await page.click("[data-action=ig-sug][data-do=apply][data-id='11']")
                await page.wait_for_function("document.querySelectorAll('#ig-sug .ig-q').length === 2")
                assert fake.calls[-1] == ("apply", [11]) and await page.evaluate("document.querySelector('#ig-sug-count').textContent") == "2"
                await toast(page, "1 ta taklif bilimlar bazasiga qo'shildi.")
                await page.click("[data-action=ig-sug-all][data-do=reject]")
                await page.wait_for_selector(".sheet [data-action=ig-sug]")
                assert "2 ta taklif ro'yxatdan olib tashlanadi" in await page.evaluate(SHEET)
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/suggestions/reject")):
                    await page.click(".sheet [data-action=ig-sug]")
                await page.wait_for_function("document.querySelector('#ig-sug').textContent.includes('Yangi taklif yo\\'q')")
                assert fake.calls[-1] == ("reject", [12, 13]) and not await page.query_selector(".sheet")
                await up(page)

                # ---- hisobot va tekshiruv (matn oynasi)
                await page.click("[data-action=ig-report]")
                await answered(page, "/api/ig/report", ".sheet [data-action=ig-report-go][data-hours='168']")
                assert "📊 Hisobot — oxirgi 168 soat" in await page.evaluate("document.querySelector('.sheet #ig-text').textContent")
                assert "So'nggi 7 kun" in await page.evaluate(SHEET) and fake.calls[-1] == ("report", 168)
                await page.mouse.click(5, 5)
                await answered(page, "/api/ig/diagnostics", "[data-action=ig-diag]")
                shown = await page.evaluate("document.querySelector('.sheet #ig-text').textContent")
                assert shown.startswith("🩺 Tekshiruv — TTA") and "q" * 20 not in shown
                await page.mouse.click(5, 5)

                # ---- AI tahlil: fon vazifasi, natija chatga
                fake.gate = asyncio.Event()
                env.session.clear()
                await page.click("[data-action=ig-analyze]")
                await page.wait_for_selector(".sheet [data-action=ig-analyze-go]")
                assert "Natija chatga keladi" in await page.evaluate(SHEET)
                await answered(page, "/api/ig/analyze", ".sheet [data-action=ig-analyze-go][data-days='14']")
                await toast(page, "Boshlandi — natija 1–3 daqiqada chatga keladi")
                assert "tahlil ketmoqda — chatga keladi" in await page.evaluate(SCREEN)
                await page.click("[data-action=ig-analyze]")  # ikkinchi marta — «allaqachon ketmoqda»
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/analyze") and r.status == 409):
                    await page.click(".sheet [data-action=ig-analyze-go][data-days='7']")
                await toast(page, "Tahlil allaqachon ketmoqda")
                await page.mouse.click(5, 5)

                # ---- maslahatchi
                await open_sub(page, "coach")
                assert await page.evaluate("[...document.querySelectorAll('details.ig-q')].map((d) => d.open)") == [True, False]
                text = await page.evaluate(SCREEN)
                assert "20.10 10:15 · haftalik · 7 kun" in text and "so'rov bo'yicha · 14 kun" in text
                await page.click("[data-action=ig-coach-run]")
                await answered(page, "/api/ig/coach/run", ".sheet [data-action=ig-coach-go][data-days='7']")
                assert "Maslahat tayyorlanmoqda" in await page.evaluate(SCREEN)
                assert not await page.query_selector("[data-action=ig-coach-run]")
                fake.gate.set()
                await finished(env)
                sent = texts(env)
                assert any(x.startswith("📷 Instagram — suhbatlar tahlili (14 kun)\n\n🔎 Suhbatlar tahlili") for x in sent)
                assert any(x.startswith("📷 Instagram — maslahatchi (7 kun)\n\n📈 Maslahat (7 kun)") for x in sent)
                fake.gate = None
                await up(page)
                assert "tahlil ketmoqda" not in await page.evaluate(SCREEN)
                await open_sub(page, "coach")
                assert await page.evaluate("document.querySelectorAll('details.ig-q').length") == 3
                assert await page.query_selector("[data-action=ig-coach-run]")
                await up(page)

                # ---- sozlamalar
                await open_sub(page, "settings")
                text = await page.evaluate(SCREEN)
                assert "Instagram boti · 7 ta sozlama · 2 tasi o'zgartirilgan" in text
                for part in ("Claude", "Limitlar", "Ish tartibi", "Imkoniyatlar", "Kuniga eng ko'p AI javob (0 — cheklovsiz)300",
                             "09:00-18:00 · o'zgartirilgan · standart: —"):
                    assert part in text, part
                await page.click("[data-action=ig-set][data-key=kunlik_limit]")
                assert await page.input_value(".sheet input[name=value]") == "300"
                assert not await page.query_selector(".sheet [data-action=ig-set-reset]")
                await page.fill(".sheet input[name=value]", "ko'p")  # Instagram boti rad etadi — oyna ochiq qoladi
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/settings") and r.status == 400):
                    await page.click(".sheet form[data-form=ig-set] button[type=submit]")
                await toast(page, "kunlik_limit: butun son yozing")
                await page.wait_for_function("!document.querySelector('.sheet form[data-form=ig-set] button[type=submit]').disabled")
                await page.fill(".sheet input[name=value]", "250")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/settings") and r.status == 200):
                    await page.click(".sheet form[data-form=ig-set] button[type=submit]")
                await page.wait_for_selector(".sheet", state="detached")
                text = await page.evaluate(SCREEN)
                assert "250 · o'zgartirilgan · standart: 300" in text and "3 tasi o'zgartirilgan" in text
                assert fake.calls[-1] == ("setting", "kunlik_limit", "250")

                await page.click("[data-action=ig-set][data-key=kunlik_limit]")  # standartga qaytarish
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/settings")):
                    await page.click(".sheet [data-action=ig-set-reset]")
                await page.wait_for_selector(".sheet", state="detached")
                assert fake.calls[-1] == ("setting_reset", "kunlik_limit")
                assert "250" not in await page.evaluate(SCREEN) and "2 tasi o'zgartirilgan" in await page.evaluate(SCREEN)

                toggle = "document.querySelector('[data-igtoggle=set][data-key=tugmalar]')"  # tumbler — darhol saqlanadi
                assert await page.evaluate(toggle + ".checked") is True
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/settings")):
                    await page.evaluate(toggle + ".click()")
                await page.wait_for_function(toggle + ".checked === false")
                assert fake.calls[-1] == ("setting", "tugmalar", "yo'q")
                fake.error = InstabotError("Instagram botiga ulanib bo'lmadi", retryable=True)  # saqlanmasa — tumbler joyiga qaytadi
                await page.evaluate(toggle + ".click()")
                await toast(page, "Instagram botiga ulanib bo'lmadi")
                await page.wait_for_function(toggle + ".checked === false")
                fake.error = None
                await up(page)

                # ---- loglar
                await open_sub(page, "logs")
                assert await page.evaluate("[...document.querySelectorAll('.logrow')].map((r) => r.className)") == [
                    "logrow info", "logrow error", "logrow warning"]
                assert "1 ta xato, 1 ta ogohlantirish" in await page.evaluate(SCREEN)
                await page.click(".logrow.error")
                await page.wait_for_selector(".sheet .pre-text")
                text = await page.evaluate(SHEET)
                assert "Xato" in text and "21.10 · 10:15:40 · handlers" in text and "ClientError: token=…" in text
                assert "EAAGm0PX4ZCps" not in text
                await page.mouse.click(5, 5)
                await answered(page, "/api/ig/logs", "[data-action=ig-logs-refresh]")
                assert fake.calls.count(("logs",)) == 2
                await up(page)

                # ---- zaxira nusxa
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/backup")):
                    await page.click("[data-action=ig-backup]")
                await toast(page, "Zaxira nusxa olindi: data/backups/instabot-20261021-1015.db")
                assert fake.calls[-1] == ("backup",)

                # to'g'ridan-to'g'ri ochilgan ichki ekrandan «‹ Bot» — hub (tarixda ortga emas)
                await go_hash(page, "#ig-home")
                await go_hash(page, "#ig-bot/knowledge")
                await up(page)
        finally:
            await api.close()
    run(go())
