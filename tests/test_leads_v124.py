"""v1.24: Mini App «Hisobotlar» — Lidlar (ro'yxat, karta, natijani belgilash, eslatma), qayta qo'ng'iroq navbati,
Vaucherlar, Reklama, «Yana» va tezkor amallar (kundalik, tavsiya, ixtiyoriy davr Excel)."""
import asyncio
import dataclasses
import json
from datetime import date, timedelta
from urllib.parse import quote

from aiogram.exceptions import TelegramBadRequest

import fakes
from bot.reports import handlers as report_handlers
from bot.reports import leadlist
from bot.reports.leadapi import SEARCH_DAYS
from test_ads_segments_v120 import SegFake
from test_ads_v116 import FakeMeta, connect
from test_archive import MON, SAT, THU, TUE, queue_analysis, seed_week
from test_fix_miniapp import chromium, go_hash, navigate, settled
from test_flow import OWNER, run
from test_reports import LEADS, MALIKA, SARDOR, WED, Group, local, person, ts
from test_reports_api import LEADER, Api, init_data
from test_vouchers_v114 import Vouchers, answer

BOSS = (LEADER, "rahbar_1")


async def week(tmp_path, *, followups: bool = False) -> Api:
    """seed_week: 4 ta lid (Aziza — 👍 Malika, keyin 🤔 Jasur; Bobur — 🆒 → 👎 Sardor; Dilshod — Malika izohi 🆒;
    Nodira — belgilanmagan), rahbar ro'yxatda. followups=True — qayta qo'ng'iroq navbati ham shu belgilardan."""
    api = await Api().start(tmp_path)
    reports = api.env.ctx.reports
    if followups:
        await reports.followups.sync()  # kursor: bundan keyingi belgilar navbatga tushadi
    await seed_week(api.env)
    await queue_analysis(api.env)
    await reports.analyze_pending()
    await reports.store.add_person("leader", username="rahbar_1", user_id=None, name="Rahbar")
    reports.now = lambda: local(WED, "20:00")
    return api


async def lead_id(api: Api, name: str) -> int:
    row = await api.env.ctx.reports.store._one("SELECT id FROM rp_leads WHERE name = ?", (name,))
    return row["id"]


def names(data: dict) -> list[str]:
    return [item["name"] for item in data["items"]]


# --------------------------------------------------------------------------- lidlar ro'yxati
def test_leads_day_filters_and_search(tmp_path):
    async def go():
        api = await week(tmp_path)
        try:
            data = await api.call("GET", "/api/report/leads")  # chorshanba davri (seshanba 19:00 → chorshanba 19:00)
            assert (data["mode"], data["day"], data["live"]) == ("day", "2026-10-21", False)
            assert (data["prev"], data["next"]) == ("2026-10-20", "2026-10-22") and data["role"] == "owner"
            assert names(data) == ["Dilshod", "Bobur"]  # yangilari tepada; Bobur — oldin tushgan, shu davrda belgilangan
            assert data["counts"] == {"all": 2, "unmarked": 0, "🆒": 1, "👎": 1} and data["total"] == 2
            dilshod, bobur = data["items"]
            assert dilshod["when"] == "09:30" and dilshod["phones"] == ["+998 99 888-77-66"]
            assert (dilshod["status"], dilshod["label"], dilshod["by"]) == ("🆒", "ko'tarmadi", ["Malika"])
            assert dilshod["comment"].startswith("ko'tarmadi, keyin") and dilshod["callback"] == "keyin"
            assert bobur["when"] == "20.10 11:00" and (bobur["status"], bobur["by"]) == ("👎", ["Sardor"])
            assert bobur["course"] == "Massaj" and bobur["district"] == "Yunusobod" and bobur["age"] == "31"
            assert [s["emoji"] for s in data["statuses"]][:2] == ["👍", "👎"] and data["statuses"][0]["positive"]

            only = await api.call("GET", "/api/report/leads?status=" + quote("👎"))
            assert names(only) == ["Bobur"] and only["counts"]["all"] == 2  # sonlar filtrdan oldingi holat
            assert names(await api.call("GET", "/api/report/leads?status=unmarked")) == []

            api.env.ctx.reports.now = lambda: local(THU, "15:00")  # payshanba davri — jonli
            thu = await api.call("GET", "/api/report/leads")
            assert (thu["day"], thu["live"], thu["next"]) == ("2026-10-22", True, None)
            assert names(thu) == ["Nodira", "Aziza Karimova"] and thu["counts"]["unmarked"] == 1
            assert thu["items"][0]["status"] is None and thu["items"][0]["by"] == []
            assert thu["items"][1]["status"] == "🤔" and thu["items"][1]["by"] == ["Jasur"]  # shu davrda belgilagan
            assert names(await api.call("GET", "/api/report/leads?status=unmarked")) == ["Nodira"]
            past = await api.call("GET", "/api/report/leads?day=2026-10-19")
            assert names(past) == ["Aziza Karimova"] and past["items"][0]["status"] == "🤔"  # natija — hozirgi holat
            assert (await api.call("GET", "/api/report/leads?day=2030-01-01"))["day"] == "2026-10-22"  # kelajak — bugun
            await api.call("GET", "/api/report/leads?day=kecha", status=400)

            # qidiruv: so'nggi 60 kun, ism yoki telefon
            found = await api.call("GET", "/api/report/leads?q=aziza")
            assert (found["mode"], found["search_days"], names(found)) == ("search", SEARCH_DAYS, ["Aziza Karimova"])
            assert found["items"][0]["when"] == "19.10 10:00" and found["counts"] == {"all": 1, "unmarked": 0, "🤔": 1}
            assert names(await api.call("GET", "/api/report/leads?q=123+45")) == ["Aziza Karimova"]
            assert names(await api.call("GET", "/api/report/leads?q=o")) == ["Nodira", "Aziza Karimova"]  # 1 belgi — kun
            assert names(await api.call("GET", "/api/report/leads?q=massaj")) == []  # kurs bo'yicha emas — ism / telefon
            both = await api.call("GET", "/api/report/leads?q=i&status=unmarked")
            assert both["mode"] == "day"

            # rahbar: telefonlar va matndagi raqamlar yashirilgan, raqam bo'yicha qidiruv yopiq
            api.env.ctx.reports.now = lambda: local(WED, "20:00")
            hidden = await api.call("GET", "/api/report/leads", user=BOSS)
            assert hidden["role"] == "leader" and hidden["items"][0]["phones"] == ["+998 99 ***-**-66"]
            assert "888 77 66" not in json.dumps(hidden, ensure_ascii=False) and "[raqam]" in hidden["items"][0]["comment"]
            probe = await api.call("GET", "/api/report/leads?q=123+45", user=BOSS)
            assert probe["total"] == 0 and "yopiq" in probe["note"]
            assert names(await api.call("GET", "/api/report/leads?q=aziza", user=BOSS)) == ["Aziza Karimova"]
        finally:
            await api.close()
    run(go())


def test_ai_tool_and_app_share_one_logic(tmp_path):
    """report_leads (AI) va Mini App ro'yxati bir xil lidlar, natija va belgilaganlarni ko'rsatadi."""
    async def go():
        api = await week(tmp_path)
        try:
            reports = api.env.ctx.reports
            reports.now = lambda: local(THU, "15:00")
            tool = json.loads(await reports.ai_tools(masked=False).run("report_leads", {"period": "today"}))
            app = await api.call("GET", "/api/report/leads")
            assert [x["name"] for x in tool["leads"]] == list(reversed(names(app)))
            for row, item in zip(tool["leads"], reversed(app["items"])):
                assert row["status"].split(" ")[0] == (item["status"] or "belgilanmagan")
                assert row.get("marked_by", "") == ", ".join(item["by"])
                assert row["phone"] == ", ".join(item["phones"])
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- lid kartasi va belgilash
def test_lead_card_history(tmp_path):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            reports = api.env.ctx.reports
            await reports.followups.sync()
            bobur = await api.call("GET", f"/api/report/leads/{await lead_id(api, 'Bobur')}")
            assert (bobur["status"], bobur["label"], bobur["by"]) == ("👎", "kelmaydi", ["Sardor"])
            assert bobur["phones"] == ["+998 93 765-43-21", "+998 97 111-22-33"]
            assert bobur["tel"] == ["+998937654321", "+998971112233"] and bobur["mine"] is None
            assert bobur["link"] == f"https://t.me/c/{str(LEADS)[4:]}/1002" and "YANGI ARIZA" in bobur["text"]
            assert [(h["at"], h["who"], h["status"], h["label"]) for h in bobur["history"]] == [
                ("20.10 11:20", "Sardor", "🆒", "ko'tarmadi"), ("21.10 12:00", "Sardor", "👎", "kelmaydi")]
            assert bobur["followups"] == []  # 🆒 dan keyingi va'da 👎 bilan yopilgan

            dilshod = await api.call("GET", f"/api/report/leads/{await lead_id(api, 'Dilshod')}")
            (note,) = dilshod["history"]
            assert note["kind"] == "comment" and note["text"].startswith("ko'tarmadi, keyin +998 99 888 77 66")
            assert (note["status"], note["callback"]) == ("🆒", "keyin") and "pending" not in note
            (waiting,) = dilshod["followups"]
            assert waiting["who"] == "Malika" and waiting["due"] == "21.10 12:45" and waiting["overdue"] is True

            # rahbar: raqamlar yashirilgan, qo'ng'iroq havolasi va «mening belgim» yo'q
            hidden = await api.call("GET", f"/api/report/leads/{await lead_id(api, 'Dilshod')}", user=BOSS)
            text = json.dumps(hidden, ensure_ascii=False)
            assert "888 77 66" not in text and "tel" not in hidden and "mine" not in hidden
            assert hidden["phones"] == ["+998 99 ***-**-66"] and "[raqam]" in hidden["history"][0]["text"]
            assert hidden["role"] == "leader"

            await api.call("GET", "/api/report/leads/999999", status=404)
            await api.call("GET", "/api/report/leads/abc", status=404)
        finally:
            await api.close()
    run(go())


def test_owner_marks_lead_from_app(tmp_path):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            reports, session = api.env.ctx.reports, api.env.session
            reports.now = lambda: local(THU, "15:00")
            nodira = await lead_id(api, "Nodira")
            before = await api.call("GET", "/api/report/overview")
            assert before["leads"]["unmarked"] == 1 and all(row["name"] != "Odam" for row in before["extras"])

            done = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": "🤔"})
            assert done["ok"] and done["posted"] and done["message"] == "Belgilandi: 🤔 o'ylayapti"
            card = done["lead"]
            assert (card["status"], card["by"], card["mine"]) == ("🤔", ["Odam"], "🤔")
            assert [(h["who"], h["status"]) for h in card["history"]] == [("Odam", "🤔")]
            reaction = session.of("SetMessageReaction")[-1]  # bot belgini guruhdagi postga ham qo'ydi
            post = (await reports.store.lead(nodira)).message_id
            assert (reaction.chat_id, reaction.message_id, reaction.reaction[0].emoji) == (LEADS, post, "🤔")
            assert names(await api.call("GET", "/api/report/leads?status=" + quote("🤔")))[0] == "Nodira"  # darrov
            reports.now = lambda: local(THU, "15:01")
            after = await api.call("GET", "/api/report/overview")  # hisobotda egasining qo'ng'irog'i bo'lib sanaladi
            assert after["leads"]["unmarked"] == 0
            assert [(row["name"], row["total"]) for row in after["extras"] if row["name"] == "Odam"] == [("Odam", 1)]
            assert (await api.call("GET", "/api/report/leads?status=unmarked"))["items"] == []
            await reports.followups.sync()  # 🤔 — ertasi kuni qayta qo'ng'iroq (egasining o'ziga)
            queue = await api.call("GET", "/api/report/callbacks")
            assert [(i["name"], i["who"]) for i in queue["items"] if i["lead_id"] == nodira] == [("Nodira", "Odam")]

            # boshqa natijaga o'zgartirish, keyin olib tashlash
            again = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": "👍"})
            assert again["lead"]["status"] == "👍" and again["message"] == "Belgilandi: 👍 keladi"
            off = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": None})
            assert off["message"] == "Belgingiz olib tashlandi" and off["lead"]["status"] is None and off["lead"]["mine"] is None
            assert session.of("SetMessageReaction")[-1].reaction == []
            assert off["lead"]["history"][-1].get("removed") is True
            nothing = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": ""}, status=409)
            assert nothing["error"] == "no_mark"

            wrong = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": "🔥"}, status=400)
            assert "status yo'q" in wrong["message"]
            await api.call("POST", "/api/report/leads/999999/status", {"status": "👍"}, status=404)
            denied = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": "👍"}, user=BOSS, status=403)
            assert "egasi" in denied["message"]

            # guruh reaksiyani qabul qilmasa — belgi hisobotda baribir bor
            original = session.make_request

            async def refuse(bot, method, timeout=None):
                if type(method).__name__ == "SetMessageReaction":
                    raise TelegramBadRequest(method=method, message="Bad Request: REACTION_INVALID")
                return await original(bot, method, timeout)

            session.make_request = refuse
            quiet = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": "👎"})
            assert quiet["posted"] is False and "qo'yib bo'lmadi" in quiet["message"] and quiet["lead"]["status"] == "👎"
            session.make_request = original

            # egasi «Istisnolar» ro'yxatida — belgisi sanalmaydi, shuning uchun qo'yilmaydi
            await reports.store.add_person("excluded", username=None, user_id=OWNER, name="Shohrux")
            excluded = await api.call("POST", f"/api/report/leads/{nodira}/status", {"status": "👍"}, status=409)
            assert excluded["error"] == "excluded" and "Istisnolar" in excluded["message"]
        finally:
            await api.close()
    run(go())


def test_mark_helper_validates_status(tmp_path):
    async def go():
        api = await week(tmp_path)
        try:
            reports = api.env.ctx.reports
            lead = await reports.store.lead(await lead_id(api, "Nodira"))
            try:
                await leadlist.mark(reports, api.env.bot, lead, OWNER, "🔥", reports.now())
            except leadlist.LeadError as exc:
                assert "status yo'q" in str(exc)
            else:
                raise AssertionError("LeadError kutilgan edi")
            assert await reports.store.lead_events(lead.id) == []  # hech narsa yozilmadi
            result = await leadlist.mark(reports, api.env.bot, lead, OWNER, "👍️", reports.now(), name="Shohrux")
            assert result == {"status": "👍", "posted": True}
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- operatorlarga eslatma
def test_remind_operators_now(tmp_path):
    async def go():
        api = await week(tmp_path)
        try:
            reports, session = api.env.ctx.reports, api.env.session
            reports.now = lambda: local(THU, "21:30")  # ish vaqtidan tashqari ham — egasi so'radi
            none = await api.call("POST", "/api/report/leads/remind", status=409)
            assert none["error"] == "no_operators" and "«Start»" in none["message"]
            await reports.store.set_dm_ok(MALIKA)
            await reports.store.mark_reminded([await lead_id(api, "Nodira")])  # avval eslatilgan bo'lsa ham
            session.clear()
            sent = await api.call("POST", "/api/report/leads/remind")
            assert (sent["sent"], sent["leads"]) == (1, 1) and sent["message"] == "1 ta lid haqida 1 ta operatorga eslatildi"
            (message,) = session.of("SendMessage")
            assert message.chat_id == MALIKA and "1 ta lid hali belgilanmagan" in message.text
            assert "rahbar eslatmoqda" in message.text and "Nodira" in message.text and "t.me/c/" in message.text
            fast = await api.call("POST", "/api/report/leads/remind", status=429)
            assert fast["error"] == "too_fast"
            await api.call("POST", "/api/report/leads/remind", user=BOSS, status=403)

            api.web.reports.leads._reminded_at = -1e9
            await reports.store.add_reaction(await reports.store.lead(await lead_id(api, "Nodira")), MALIKA, "👍", "👍",
                                             "2026-10-22T16:00:00")
            empty = await api.call("POST", "/api/report/leads/remind")
            assert empty["sent"] == 0 and empty["message"] == "Belgilanmagan lid yo'q"
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- qayta qo'ng'iroq navbati
def test_callbacks_queue_and_drop(tmp_path):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            data = await api.call("GET", "/api/report/callbacks")  # sync shu yerda: belgilardan navbat tuziladi
            assert data["enabled"] is True and data["total"] == 2 and data["role"] == "owner"
            assert data["counts"] == {"overdue": 1, "today": 0, "later": 1}
            first, second = data["items"]
            assert (first["name"], first["who"], first["state"], first["due"]) == ("Dilshod", "Malika", "overdue", "bugun 12:45")
            assert first["note"] == "🆒 ko'tarmadi" and first["kind"] == "retry" and first["course"] == "Kompyuter"
            assert (second["name"], second["who"], second["state"]) == ("Aziza Karimova", "Jasur", "later")
            assert data["week"]["due"] == 2 and data["week"]["done"] == 1  # Bobur: 🆒 → 👎 — bajarildi
            leads = await api.call("GET", "/api/report/leads")
            assert leads["callbacks"] == {"total": 2, "overdue": 1, "stale": 0}

            hidden = await api.call("GET", "/api/report/callbacks", user=BOSS)
            assert hidden["role"] == "leader" and [i["name"] for i in hidden["items"]] == ["Dilshod", "Aziza Karimova"]

            await api.call("DELETE", f"/api/report/callbacks/{first['id']}", user=BOSS, status=403)
            assert (await api.call("DELETE", f"/api/report/callbacks/{first['id']}"))["ok"] is True
            after = await api.call("GET", "/api/report/callbacks")
            assert [i["name"] for i in after["items"]] == ["Aziza Karimova"] and after["counts"]["overdue"] == 0
            await api.call("DELETE", f"/api/report/callbacks/{first['id']}", status=404)
            await api.call("DELETE", "/api/report/callbacks/abc", status=404)
        finally:
            await api.close()
    run(go())


def test_stale_followups_leave_the_queue(tmp_path):
    """v1.24.1: vaqti o'tganiga 7 kundan oshgan va'da — «eskirgan»: faol navbatda, belgida va /qayta da yo'q."""
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            reports = api.env.ctx.reports
            await reports.followups.sync()
            fresh = await api.call("GET", "/api/report/callbacks")  # chorshanba 20:00 — hammasi faol
            assert (fresh["view"], fresh["total"], fresh["active"], fresh["stale"], fresh["stale_days"]) == ("active", 2, 2, 0, 7)

            reports.now = lambda: local(date(2026, 10, 29), "20:00")  # Dilshod: 21.10 12:45 dan beri — 8 kun
            data = await api.call("GET", "/api/report/callbacks")
            assert [i["name"] for i in data["items"]] == ["Aziza Karimova"] and data["items"][0]["state"] == "overdue"
            assert (data["total"], data["active"], data["stale"]) == (1, 1, 1)
            assert data["counts"] == {"overdue": 1, "today": 0, "later": 0}
            old = await api.call("GET", "/api/report/callbacks?view=stale")
            assert (old["view"], old["total"], old["active"]) == ("stale", 1, 1)
            assert [(i["name"], i["state"], i["who"]) for i in old["items"]] == [("Dilshod", "stale", "Malika")]
            assert (await api.call("GET", "/api/report/leads"))["callbacks"] == {"total": 1, "overdue": 1, "stale": 1}
            assert (await api.call("GET", "/api/report/more"))["callbacks"] == {"total": 1, "overdue": 1, "stale": 1}
            text = await reports.followups.queue_text(reports.now())  # /qayta
            assert "Vaqti o'tgan: 1" in text and "Aziza Karimova" in text and "Dilshod" not in text
            assert "🗄 Eskirgan (7 kundan ortiq kutgan): 1 ta" in text

            # lid kartasida va'da ko'rinadi — egasi olib tashlay oladi
            card = await api.call("GET", f"/api/report/leads/{await lead_id(api, 'Dilshod')}")
            assert [f["overdue"] for f in card["followups"]] == [True]
            await api.call("DELETE", f"/api/report/callbacks/{card['followups'][0]['id']}")
            assert (await api.call("GET", "/api/report/callbacks"))["stale"] == 0

            # vaqti o'tganlar — eng yaqinda o'tgani tepada
            store = reports.followups.store
            aziza = await lead_id(api, "Aziza Karimova")
            for hours in (30, 2, 50):
                due = reports.now() - timedelta(hours=hours)
                await store.add(lead_id=aziza, user_id=SARDOR, event_id=None, kind="retry", note="🆒 ko'tarmadi",
                                created_at=leadlist.iso(due - timedelta(hours=3)), due_at=leadlist.iso(due))
            dues = [i["due"] for i in (await api.call("GET", "/api/report/callbacks"))["items"] if i["who"] == "Sardor"]
            assert dues == ["bugun 18:00", "kecha 14:00", "27.10 18:00"]
        finally:
            await api.close()
    run(go())


def test_unmarked_backlog(tmp_path):
    """v1.24.1: so'nggi 7 kunda tushgan, hali hech kim belgilamagan lidlar — kunlarga bo'linmagan bitta ro'yxat."""
    async def go():
        api = await week(tmp_path)
        try:
            reports = api.env.ctx.reports
            g = Group(api.env)
            g.mid = 5000
            await g.post("Ism: Eski lid\nTelefon: 90 111 00 01\nKurs: Excel", ts(date(2026, 10, 14), "12:00"))  # 8 kun oldin
            await g.post("Ism: Kechagi\nTelefon: 90 111 00 02\nKurs: Excel", ts(WED, "16:00"))
            reports.now = lambda: local(THU, "15:00")
            day = await api.call("GET", "/api/report/leads")
            assert day["mode"] == "day" and day["counts"]["unmarked"] == 1 and day["backlog"] == {"days": 7, "count": 2}

            data = await api.call("GET", "/api/report/leads?scope=backlog&status=" + quote("👍"))  # filtr qo'llanmaydi
            assert (data["mode"], data["status"], data["total"]) == ("backlog", "", 2)
            assert names(data) == ["Nodira", "Kechagi"] and all(item["status"] is None for item in data["items"])
            assert data["items"][1]["when"] == "21.10 16:00" and data["counts"] == {"all": 2, "unmarked": 2}
            assert (await api.call("GET", "/api/report/leads?scope=backlog&q=bobur"))["mode"] == "search"  # qidiruv ustun

            kechagi = await lead_id(api, "Kechagi")
            await api.call("POST", f"/api/report/leads/{kechagi}/status", {"status": "👍"})  # belgilandi — ro'yxatdan chiqadi
            after = await api.call("GET", "/api/report/leads?scope=backlog")
            assert names(after) == ["Nodira"] and after["backlog"]["count"] == 1
            hidden = await api.call("GET", "/api/report/leads?scope=backlog", user=BOSS)
            assert hidden["mode"] == "backlog" and hidden["items"][0]["phones"] == ["+998 95 ***-**-33"]
        finally:
            await api.close()
    run(go())


def test_reminder_reach(tmp_path):
    """v1.24.1: eslatmalar kimga yetadi — botni ochgan operatorlar soni (ilovadagi ogohlantirish uchun)."""
    async def go():
        api = await week(tmp_path)
        try:
            reports = api.env.ctx.reports
            none = {"operators": 2, "ready": 0, "bot": "claude_test_bot"}
            assert (await api.call("GET", "/api/report/leads"))["reach"] == none
            bot_name = reports.bot_info["username"]
            for path in ("/api/report/callbacks", "/api/report/more", "/api/report/people"):
                assert (await api.call("GET", path))["reach"] == none, path
            assert (await api.call("GET", "/api/report/more", user=BOSS))["reach"] == none  # rahbar ham ko'radi

            await reports.store.set_dm_ok(MALIKA)  # Malika botda «Start» bosdi
            assert (await api.call("GET", "/api/report/leads"))["reach"] == {"operators": 2, "ready": 1, "bot": bot_name}
            # ikkinchi akkaunt (bir xil ism) — o'sha odam: sanoq o'zgarmaydi
            await reports.store.add_person("operator", username="malika_ish", user_id=None, name="Malika")
            assert (await api.call("GET", "/api/report/people"))["reach"] == {"operators": 2, "ready": 1, "bot": bot_name}
            await reports.store.set_dm_ok(SARDOR)
            assert (await api.call("GET", "/api/report/more"))["reach"]["ready"] == 2
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- vaucherlar
def test_vouchers_screen_data(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env, reports = api.env, api.env.ctx.reports
            await reports.store.add_person("leader", username="rahbar_1", user_id=None, name="Rahbar")
            empty = await api.call("GET", "/api/report/vouchers")
            assert empty["summary"]["connected"] is False and empty["people"] == [] and empty["period"] == "this_month"
            v = Vouchers(env)
            await v.join()
            malika = person(MALIKA, "Malika", "malika_op")
            first = await v.say(malika, ts(WED, "10:00"), "Aziza Karimova, 90 123 45 67, Kompyuter")
            await v.say(person(SARDOR, "Sardor"), ts(WED, "11:00"), "Обидов Бобур — Massaj, 93 765 43 21")
            await v.say(person(SARDOR, "Sardor"), ts(WED, "12:00"), "tasdiqlandi", reply=first)
            await v.say(malika, ts(WED, "12:30"), "Faqat Ism")
            env.api.responses += [
                answer("voucher", {"name": "Aziza Karimova", "phone": "901234567", "course": "Kompyuter",
                                   "pinfl": "12345678901234"}),
                answer("voucher", {"name": "Обидов Бобур", "phone": "937654321", "course": "Massaj"}),
                answer("update", {"status": "approved"}),
                answer("voucher", {"name": "Faqat Ism"}),
            ]
            await reports.vouchers.drain(env.bot)
            reports.now = lambda: local(WED, "20:00")

            data = await api.call("GET", "/api/report/vouchers?period=today")
            assert data["period"] == "today" and data["total"] == 2 and data["role"] == "owner"
            assert data["totals"] == {"yuborildi": 2, "tasdiqlandi": 1}
            assert [p["name"] for p in data["people"]] == ["Обидов Бобур", "Aziza Karimova"]  # yangilari tepada
            aziza = data["people"][1]
            assert aziza["status"] == "✅ tasdiqlandi" and aziza["phone"] == "+998 90 123-45-67"
            assert aziza["pinfl"] == "12345678901234" and aziza["sent_by"] == "Malika" and aziza["link"].startswith("https://t.me/c/")
            today, this_week, month = data["summary"]["periods"]
            assert (today["key"], today["sent"], today["weak"]) == ("today", 2, 1)
            assert today["changes"] == [{"status": "approved", "label": "✅ tasdiqlandi", "count": 1}]
            assert (this_week["sent"], month["sent"]) == (2, 2)
            assert data["summary"]["total"] == 2 and data["summary"]["weak_total"] == 1 and data["summary"]["connected"]
            assert data["not_counted"]["count"] == 1 and data["weak_label"].startswith("⚠️")
            assert {s["name"]: s["sent"] for s in data["by_sender"]} == {"Malika": 1, "Sardor": 1}
            assert [s["key"] for s in data["statuses"]][:3] == ["sent", "approved", "rejected"]

            approved = await api.call("GET", "/api/report/vouchers?period=today&status=approved")
            assert [p["name"] for p in approved["people"]] == ["Aziza Karimova"] and approved["status"] == "approved"
            assert [p["name"] for p in (await api.call("GET", "/api/report/vouchers?q=bobur"))["people"]] == ["Обидов Бобур"]
            assert (await api.call("GET", "/api/report/vouchers?period=last_month"))["total"] == 0
            assert (await api.call("GET", "/api/report/vouchers?period=yil&status=xato"))["period"] == "this_month"

            hidden = await api.call("GET", "/api/report/vouchers?period=today", user=BOSS)
            text = json.dumps(hidden, ensure_ascii=False)
            assert "12345678901234" not in text and "123-45-67" not in text and hidden["role"] == "leader"
            assert hidden["people"][1]["phone"] == "+998 90 ***-**-67"
            # /vaucher matni shu xulosadan (raqamlar bir xil)
            page = await reports.vouchers.overview_text(reports.now())
            assert "Bugun: <b>2</b> ta yuborildi · ✅ tasdiqlandi 1 · ⚠️ ma'lumot yetarli emas: 1 ta" in page
            assert "Jami ro'yxatda: 2 ta odam" in page
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- reklama
def test_ads_screen_data(tmp_path):
    async def go():
        api = await week(tmp_path)
        try:
            reports = api.env.ctx.reports
            off = await api.call("GET", "/api/report/ads")
            assert off["connected"] is False and "periods" not in off and off["watch"]
            fake = FakeMeta()
            fake.segments = {"age": [], "gender": []}
            connect(api.env, fake)
            data = await api.call("GET", "/api/report/ads")
            assert data["connected"] and data["account"] == {"name": "TTA kabinet", "status": data["account"]["status"],
                                                             "active": True, "currency": "USD"}
            assert data["main"] == {"emoji": "👍", "label": "keladi"}
            assert [p["key"] for p in data["periods"]] == ["today", "yesterday", "7d", "30d"]
            week7 = data["periods"][2]
            assert week7["spend_text"] == "$50.00" and week7["meta_leads"] == 8 and week7["cost_per_meta_lead_text"] == "$6.25"
            assert week7["our_leads"] == 3 and week7["cost_per_our_lead_text"] == "$16.67"
            assert [(c["name"], c["spend_text"], c["meta_leads"], c["cost_text"]) for c in data["campaigns"]] == [
                ("Massaj", "$30.00", 5, "$6.00"), ("Dizayn", "$20.00", 3, "$6.67")]
            assert [p["name"] for p in data["problems"]] == ["Massaj video"] and data["problems"][0]["issue"]
            assert data["tz_note"] is None and "error" not in data

            segments = await api.call("GET", "/api/report/ads/segments?days=30")
            assert segments["days"] == 30 and segments["groups"] == [] and segments["min_leads"] == 3
            assert (await api.call("GET", "/api/report/ads/segments?days=5"))["days"] == 7  # faqat 7 yoki 30

            await api.call("GET", "/api/report/ads", user=BOSS, status=403)
            await api.call("GET", "/api/report/ads/segments", user=BOSS, status=403)

            from bot.meta_ads import MetaAdsError  # noqa: PLC0415

            fake.error = MetaAdsError("Meta token eskirgan", auth=True)
            reports.ads._cache.clear()
            broken = await api.call("GET", "/api/report/ads")
            assert broken["connected"] and broken["error"] == "Meta token eskirgan" and "periods" not in broken
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- «Yana» va tezkor amallar
def test_more_screen_and_quick_actions(tmp_path):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            reports, session = api.env.ctx.reports, api.env.session
            await reports.followups.sync()
            more = await api.call("GET", "/api/report/more")
            assert more["role"] == "owner" and more["operators"] == 2 and more["has_groups"] is True
            assert more["callbacks"] == {"total": 2, "overdue": 1, "stale": 0}
            assert more["vouchers"] == {"connected": False, "total": 0}
            assert more["ads"] == {"connected": False} and more["advice"]["busy"] is False and more["advice"]["model"]
            assert more["journal"]["time"] == "20:00" and more["today"] == "2026-10-21" and more["since"] == "2026-10-01"
            limited = await api.call("GET", "/api/report/more", user=BOSS)
            assert limited["role"] == "leader" and "ads" not in limited and "advice" not in limited

            # kundalik — hozirgi holat, egasining chatiga
            session.clear()
            sent = await api.call("POST", "/api/report/actions/journal")
            assert sent["message"] == "Kundalik chatga yuborildi"
            text = session.of("SendMessage")[-1].text
            assert session.of("SendMessage")[-1].chat_id == OWNER and "KUNDALIK · 21.10.2026" in text and "hozirgi holat" in text
            await api.call("POST", "/api/report/actions/journal", user=BOSS, status=403)

            # ixtiyoriy davr Excel
            session.documents.clear()
            done = await api.call("POST", "/api/report/actions/excel", {"from": "2026-10-20", "to": "2026-10-21"})
            assert done["ok"] and done["message"].startswith("Excel chatga yuborildi: ") and len(session.documents) == 1
            assert session.documents[0][0].endswith(".xlsx") and "To'liq nusxa" in session.documents[0][2]
            fast = await api.call("POST", "/api/report/actions/excel", {"from": "2026-10-20", "to": "2026-10-21"}, status=429)
            assert fast["error"] == "too_fast"
            api.web.reports._sent_at.clear()
            for body, part in (({"from": "", "to": "2026-10-21"}, "sanasini tanlang"),
                               ({"from": "2026-11-01", "to": "2026-11-05"}, "hali kelmagan"),
                               ({"from": "2026-01-01", "to": "2026-10-21"}, "100 kungacha"),
                               ({"from": "2026-09-01", "to": "2026-09-10"}, "01.10.2026 dan kuzatadi"),
                               ({"from": "2026-10-18", "to": "2026-10-18"}, "hisobot kuni yo'q")):
                bad = await api.call("POST", "/api/report/actions/excel", body, status=400)
                assert part in bad["message"], bad
            assert len(session.documents) == 1
            await api.call("POST", "/api/report/actions/excel", {"from": "2026-10-20", "to": "2026-10-21"}, user=BOSS, status=403)

            # AI tavsiya: fon vazifasi, natija chatga keladi; ikkinchi so'rov — «ketmoqda»
            api.env.api.responses.append(fakes.simple_answer("Bugun lidlar kam.\n\n=== OPERATORLARGA ===\nTezroq qo'ng'iroq qiling."))
            session.clear()
            started = await api.call("POST", "/api/report/actions/advice", {"when": "today"})
            assert started["started"] is True and "tahlil qilmoqda" in started["message"]
            busy = await api.call("POST", "/api/report/actions/advice", {"when": "today"}, status=409)
            assert busy["error"] == "busy"
            await asyncio.gather(*list(report_handlers._advice_tasks))
            texts = [m.text for m in session.of("SendMessage")]
            assert any("Kunlik tavsiya" in t and "Bugun lidlar kam" in t for t in texts), texts
            assert not report_handlers._advice_tasks
            saved = await api.call("POST", "/api/report/actions/advice", {"when": "today"})  # hozirgina tayyorlangani — bepul
            assert saved["started"] is False and saved["message"] == "Tayyor tavsiya chatga yuborildi"
            await api.call("POST", "/api/report/actions/advice", {}, user=BOSS, status=403)
        finally:
            await api.close()
    run(go())


def test_actions_need_leads_group(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            for path in ("/api/report/actions/advice", "/api/report/actions/excel"):
                data = await api.call("POST", path, {"from": "2026-10-20", "to": "2026-10-21"}, status=409)
                assert data["error"] == "no_groups"
            empty = await api.call("GET", "/api/report/leads")
            assert empty["has_groups"] is False and empty["items"] == []
            assert (await api.call("GET", "/api/report/callbacks"))["total"] == 0
        finally:
            await api.close()
    run(go())


# --------------------------------------------------------------------------- kichik birliklar
def test_fits_and_counts():
    from bot.reports.store import Lead  # noqa: PLC0415

    lead = Lead(id=1, chat_id=LEADS, message_id=5, source="post", created_at="2026-10-21T04:30:00", name="Aziza Karimova",
                phones="+998901234567,+998971112233", age="24", district="Chilonzor", course="Kompyuter savodxonligi",
                reminded=False)
    assert leadlist.fits(lead, masked=False) and leadlist.fits(lead, search="aziza", masked=True)
    assert leadlist.fits(lead, search="901234", masked=False) and not leadlist.fits(lead, search="901234", masked=True)
    assert not leadlist.fits(lead, search="90", masked=False)  # 3 tadan kam raqam — qidirilmaydi
    numbered = dataclasses.replace(lead, name="Aziza 901234567", phones="")  # ism ichidagi raqam ham rahbarga yopiq
    assert leadlist.fits(numbered, search="901234", masked=False) and not leadlist.fits(numbered, search="901234", masked=True)
    assert leadlist.fits(lead, course="kompyuter", masked=False) and not leadlist.fits(lead, course="massaj", masked=False)
    assert leadlist.phones_of(lead, masked=True) == ["+998 90 ***-**-67", "+998 97 ***-**-33"]
    assert leadlist.dial_numbers(lead) == ["+998901234567", "+998971112233"]
    assert leadlist.norm("@Aziza  KARIMOVA ʻ ") == "aziza karimova '"
    entries = [leadlist.Entry(lead, status, [], [], {}, None) for status in ("👍", None, "👍", leadlist.OTHER)]
    assert leadlist.counts(entries) == {"all": 4, "unmarked": 1, "👍": 2, leadlist.OTHER: 1}
    assert date(2026, 10, 19) == MON and TUE < WED < THU < SAT


# --------------------------------------------------------------------------- brauzerda (Chromium; bo'lmasa — o'tkaziladi)
TEXT = "() => document.querySelector('#screen').textContent.replace(/\\u00a0/g, ' ')"
SHEET = "() => (document.querySelector('.sheet') || {textContent: ''}).textContent"
ACTIVE = "() => (document.querySelector('#tabs .tab.active') || {dataset: {}}).dataset.tab"
CLOSED = "!document.querySelector('.sheet') && !document.querySelector('.skeleton')"


async def rows_are(page, box: str, want: list[str]) -> None:
    """Ro'yxatdagi ismlar (tartibi bilan) kutilgandek bo'lguncha kutadi."""
    await page.wait_for_function(
        """([box, want]) => {
            const got = Array.from(document.querySelectorAll(box + ' .row.lead .label')).map((x) => x.firstChild.textContent);
            return got.length === want.length && got.every((name, i) => name === want[i]);
        }""", arg=[box, want])


async def toast_has(page, part: str) -> None:
    await page.wait_for_function("(part) => document.querySelector('#toast').textContent.includes(part)", arg=part)


def test_leads_screen_in_browser(tmp_path):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            reports, session = api.env.ctx.reports, api.env.session
            reports.now = lambda: local(THU, "15:00")
            await reports.followups.sync()
            nodira, dilshod = await lead_id(api, "Nodira"), await lead_id(api, "Dilshod")
            async with chromium() as open_page:
                page, base = await open_page(api)

                # «Bugun» → «Belgilanmagan» ko'rsatkichi: shu kunning lidlari, filtr tanlangan holda
                await page.goto(base + "#r-today")
                await settled(page)
                await navigate(page, lambda: page.click(".hero .stat[data-action=r-leads-go][data-status=unmarked]"))
                assert await page.evaluate("location.hash") == "#r-leads/2026-10-22" and await page.evaluate(ACTIVE) == "r-leads"
                await rows_are(page, "#lead-body", ["Nodira"])
                assert await page.evaluate("document.querySelector('.fchip.on').dataset.key") == "unmarked"

                # hech bir operator botni ochmagan — ogohlantirish va bot havolasini ulashish (Telegram «ulashish» oynasi)
                note = await page.inner_text("#reach-note")
                assert "Eslatmalar operatorlarga yetmayapti: 2 tadan hech biri botda «Start» bosmagan" in note
                await page.evaluate("() => { window.__opened = []; window.open = (url) => { window.__opened.push(url); }; }")
                await page.click("#reach-note [data-action=rl-share]")
                shared = await page.evaluate("window.__opened[0]")
                assert shared.startswith("https://t.me/share/url?url=https%3A%2F%2Ft.me%2Fclaude_test_bot&text=Lidlar")

                # hammasi: sarlavha, davr, natijalar
                await page.click("[data-action=rl-filter][data-key='']")
                await rows_are(page, "#lead-body", ["Nodira", "Aziza Karimova"])
                sub = await page.inner_text("#lead-sub")
                assert "22-oktabr" in sub and "2 ta lid" in sub and "1 tasi belgilanmagan" in sub
                text = await page.evaluate(TEXT)
                assert "jonli" in text and "hali hech kim belgilamagan" in text and "Jasur · o'ylayapti" in text
                assert "Qayta qo'ng'iroq · 2" in text and "Operatorlarga eslatish" in text

                # qidiruv: maydon qayta chizilmaydi (fokus joyida), boshqa kunlardagi lid ham topiladi
                await page.fill("[data-search=r-leads]", "bobur")
                await rows_are(page, "#lead-body", ["Bobur"])
                assert await page.inner_text("#lead-sub") == "Qidiruv · 1 ta topildi"
                assert await page.evaluate("document.activeElement.dataset.search") == "r-leads"
                assert "Sardor · kelmaydi" in await page.evaluate(TEXT)
                await page.fill("[data-search=r-leads]", "")
                await rows_are(page, "#lead-body", ["Nodira", "Aziza Karimova"])

                # karta: telefon — qo'ng'iroq havolasi, ariza matni; natijani belgilash → ro'yxat darrov yangilanadi
                await page.click(f".row.lead[data-id='{nodira}']")
                await page.wait_for_selector(".sheet [data-action=rl-mark]")
                sheet = await page.evaluate(SHEET)
                assert "Nodira" in sheet and "hali belgilanmagan" in sheet and "Mobilografiya" in sheet
                assert "Natijani belgilash" in sheet and "Ariza matni" in sheet and "Postni guruhda ochish" in sheet
                assert await page.locator(".sheet a[href='tel:+998951112233']").inner_text() == "+998 95 111-22-33"
                async with page.expect_response(lambda r: r.url.endswith(f"/api/report/leads/{nodira}/status")):
                    await page.click(".sheet [data-action=rl-mark][data-status='👍']")
                await page.wait_for_function(CLOSED + " && document.querySelector('#lead-body').textContent.includes('Shohrux · keladi')")
                await toast_has(page, "Belgilandi: 👍 keladi")
                assert "belgilanmagan" not in await page.inner_text("#lead-sub")
                reaction = session.of("SetMessageReaction")[-1]
                assert (reaction.chat_id, reaction.reaction[0].emoji) == (LEADS, "👍")
                assert (await api.call("GET", "/api/report/leads?status=unmarked"))["items"] == []

                # o'z belgisi kartada belgilangan; olib tashlash
                await page.click(f".row.lead[data-id='{nodira}']")
                await page.wait_for_selector(".sheet [data-action=rl-mark][data-status='👍'] .mark")
                async with page.expect_response(lambda r: r.url.endswith(f"/api/report/leads/{nodira}/status")):
                    await page.click(".sheet [data-action=rl-mark][data-status='']")
                await page.wait_for_function(CLOSED + " && document.querySelector('#lead-sub').textContent.includes('1 tasi belgilanmagan')")
                assert session.of("SetMessageReaction")[-1].reaction == []

                # oldingi kun
                await navigate(page, lambda: page.click("[data-action=rl-day]"))
                assert await page.evaluate("location.hash") == "#r-leads/2026-10-21"
                await rows_are(page, "#lead-body", ["Dilshod", "Bobur"])
                text = await page.evaluate(TEXT)
                assert "jonli" not in text and "Operatorlarga eslatish" not in text and "Malika · «ko'tarmadi, keyin" in text

                # qayta qo'ng'iroq navbati: vaqti o'tgani tepada; kartadan navbatdan olib tashlash
                await navigate(page, lambda: page.click("#lead-queue-tab"))
                assert await page.evaluate("location.hash") == "#r-leads/queue" and await page.evaluate(ACTIVE) == "r-leads"
                await rows_are(page, "#screen", ["Dilshod", "Aziza Karimova"])
                text = await page.evaluate(TEXT)
                assert "Qayta qo'ng'iroq navbati · 2 ta" in text and "Vaqti o'tgan · 1" in text and "Keyingi kunlar · 1" in text
                assert "Malika · Kompyuter" in text and "🆒 ko'tarmadi" in text
                await page.click(f".row.lead[data-id='{dilshod}']")
                await page.wait_for_selector(".sheet [data-action=rl-drop]")
                sheet = await page.evaluate(SHEET)
                assert "Qayta qo'ng'iroq" in sheet and "vaqti o'tgan" in sheet and "Tarix" in sheet
                async with page.expect_response(lambda r: "/api/report/callbacks/" in r.url and r.request.method == "DELETE"):
                    await page.click(".sheet [data-action=rl-drop]")
                await page.wait_for_function(CLOSED + " && !document.querySelector('#screen').textContent.includes('Dilshod')")
                await rows_are(page, "#screen", ["Aziza Karimova"])
                await navigate(page, lambda: page.click("[data-action=rl-tab][data-tab=day]"))
                assert await page.evaluate("location.hash") == "#r-leads"

                # bitta operator «Start» bosdi: Lidlarda ogohlantirish yo'q, navbatda — kim olmayotgani haqida eslatma
                await reports.store.set_dm_ok(MALIKA)
                await page.reload()
                await settled(page)
                await rows_are(page, "#lead-body", ["Nodira", "Aziza Karimova"])
                assert await page.locator("#reach-note").count() == 0
                await navigate(page, lambda: page.click("#lead-queue-tab"))
                assert "2 ta operatordan 1 tasi eslatma oladi" in await page.inner_text("#reach-note")

                # bir haftadan keyin: va'da «eskirgan» — faol navbat bo'sh, alohida ko'rinishda turadi
                reports.now = lambda: local(date(2026, 10, 31), "10:00")
                await page.reload()
                await settled(page)
                text = await page.evaluate(TEXT)
                assert "Navbat bo'sh" in text and "Qayta qo'ng'iroq navbati · 0 ta" in text
                chips = [" ".join(text.split()) for text in await page.locator(".filters .fchip").all_inner_texts()]
                assert chips == ["Faol 0", "Eskirgan 1"]
                await page.click("[data-action=rl-qview][data-key=stale]")
                await rows_are(page, "#screen", ["Aziza Karimova"])
                assert "7 kundan oshgan" in await page.evaluate(TEXT)
                assert await page.evaluate("document.querySelector('.fchip.on').dataset.key") == "stale"
                await page.click("[data-action=rl-qview][data-key=active]")
                await page.wait_for_function("document.querySelector('#screen').textContent.includes(\"Navbat bo'sh\")")
                reports.now = lambda: local(THU, "15:00")

                # rahbar: raqamlar yashirilgan, qo'ng'iroq havolasi va belgilash yo'q
                page, base = await open_page(api, init=init_data(*BOSS))
                await page.goto(base + "#r-leads")
                await settled(page)
                await rows_are(page, "#lead-body", ["Nodira", "Aziza Karimova"])
                assert await page.get_attribute("[data-search=r-leads]", "placeholder") == "Ism bo'yicha qidirish…"
                assert "Operatorlarga eslatish" not in await page.evaluate(TEXT)
                await page.click(f".row.lead[data-id='{nodira}']")
                await page.wait_for_selector(".sheet .hist")
                sheet = await page.evaluate(SHEET)
                assert "+998 95 ***-**-33" in sheet and "111-22" not in sheet and "Natijani belgilash" not in sheet
                assert await page.locator(".sheet a[href^='tel:']").count() == 0
                assert await page.locator(".sheet [data-action=rl-mark]").count() == 0
        finally:
            await api.close()
    run(go())


def test_more_hub_and_quick_actions_in_browser(tmp_path):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            reports, session = api.env.ctx.reports, api.env.session
            await reports.followups.sync()
            async with chromium() as open_page:
                page, base = await open_page(api)
                await page.goto(base + "#r-more")
                await settled(page)
                text = await page.evaluate(TEXT)
                assert "2 ta operator" in text and "vaucher guruhi ulanmagan" in text and "Meta Ads ulanmagan" in text
                assert "navbatda 2 ta · 1 tasi vaqti o'tgan" in text and "Hozir olish" in text
                assert "Kundalik har ish kuni 20:00 da" in text and "20:30 da o'zi keladi" in text

                # kundalik — bir bosishda chatga
                session.clear()
                async with page.expect_response(lambda r: r.url.endswith("/api/report/actions/journal")):
                    await page.click("[data-action=rm-journal]")
                await toast_has(page, "Kundalik chatga yuborildi")
                sent = session.of("SendMessage")[-1]
                assert sent.chat_id == OWNER and "KUNDALIK · 21.10.2026" in sent.text

                # Excel — ixtiyoriy davr: sanalar kuzatuv boshidan bugungacha cheklangan
                await page.click("[data-action=rm-excel]")
                await page.wait_for_selector(".sheet form[data-form=rm-excel]")
                dates = await page.evaluate("Array.from(document.querySelectorAll('.sheet input[type=date]'))"
                                            ".map((i) => [i.name, i.value, i.min, i.max])")
                assert dates == [["from", "2026-10-01", "2026-10-01", "2026-10-21"], ["to", "2026-10-21", "2026-10-01", "2026-10-21"]]
                await page.fill(".sheet input[name=from]", "2026-10-20")
                session.documents.clear()
                async with page.expect_response(lambda r: r.url.endswith("/api/report/actions/excel")):
                    await page.click(".sheet button[type=submit]")
                await page.wait_for_function(CLOSED)
                await toast_has(page, "Excel chatga yuborildi")
                assert len(session.documents) == 1 and session.documents[0][0].endswith(".xlsx")

                # AI tavsiya: tanlov → fon vazifasi, natija chatga keladi
                api.env.api.responses.append(fakes.simple_answer("Bugun lidlar kam.\n\n=== OPERATORLARGA ===\nTezroq qo'ng'iroq qiling."))
                session.clear()
                await page.click("[data-action=rm-advice]")
                await page.wait_for_selector(".sheet [data-action=rm-advice-go]")
                assert "Hozirgi holat bo'yicha" in await page.evaluate(SHEET)
                async with page.expect_response(lambda r: r.url.endswith("/api/report/actions/advice")):
                    await page.click(".sheet [data-action=rm-advice-go][data-when=today]")
                await toast_has(page, "tahlil qilmoqda")
                await page.wait_for_function(CLOSED)
                await asyncio.gather(*list(report_handlers._advice_tasks))
                assert any("Bugun lidlar kam" in m.text for m in session.of("SendMessage"))

                # ichki ekranlar: pastki menyuda «Yana» yonib turadi; «‹ Yana» — orqaga (to'g'ridan ochilganda ham)
                await navigate(page, lambda: page.click("[data-action=rm-go][data-to=r-set]"))
                assert await page.evaluate("location.hash") == "#r-set" and await page.evaluate(ACTIVE) == "r-more"
                assert "Statuslar" in await page.evaluate(TEXT)
                await navigate(page, lambda: page.click("[data-action=rm-up]"))
                assert await page.evaluate("location.hash") == "#r-more"
                await page.goto(base + "#r-ops")
                await settled(page)
                await navigate(page, lambda: page.click("[data-action=rm-up]"))
                assert await page.evaluate("location.hash") == "#r-more"
                await navigate(page, lambda: page.click("[data-action=rm-go][data-to='r-leads/queue']"))
                assert await page.evaluate("location.hash") == "#r-leads/queue" and await page.evaluate(ACTIVE) == "r-leads"
        finally:
            await api.close()
    run(go())


def test_vouchers_and_ads_in_browser(tmp_path):
    async def go():
        api = await week(tmp_path)
        try:
            env, reports = api.env, api.env.ctx.reports
            v = Vouchers(env)
            await v.join()
            malika = person(MALIKA, "Malika", "malika_op")
            first = await v.say(malika, ts(WED, "10:00"), "Aziza Karimova, 90 123 45 67, Kompyuter")
            await v.say(person(SARDOR, "Sardor"), ts(WED, "11:00"), "Обидов Бобур — Massaj, 93 765 43 21")
            await v.say(person(SARDOR, "Sardor"), ts(WED, "12:00"), "tasdiqlandi", reply=first)
            await v.say(malika, ts(WED, "12:30"), "Faqat Ism")
            env.api.responses += [
                answer("voucher", {"name": "Aziza Karimova", "phone": "901234567", "course": "Kompyuter"}),
                answer("voucher", {"name": "Обидов Бобур", "phone": "937654321", "course": "Massaj"}),
                answer("update", {"status": "approved"}),
                answer("voucher", {"name": "Faqat Ism"}),
            ]
            await reports.vouchers.drain(env.bot)
            connect(env, SegFake())
            async with chromium() as open_page:
                page, base = await open_page(api)
                await page.goto(base + "#r-more")
                await settled(page)
                assert "ro'yxatda 2 ta odam" in await page.evaluate(TEXT)
                await navigate(page, lambda: page.click("[data-action=rm-go][data-to=r-vouchers]"))
                assert await page.evaluate(ACTIVE) == "r-more"
                await rows_are(page, "#v-body", ["Обидов Бобур", "Aziza Karimova"])
                assert await page.inner_text("#v-sub") != ""
                tiles = await page.locator("#v-top .stat-tile").all_inner_texts()
                assert len(tiles) == 3 and tiles[0].split() == ["Bugun", "2", "✅1", "⚠️1"]
                text = await page.evaluate(TEXT)
                assert "Kim yubordi" in text and "Kurslar" in text and "Kompyuter" in text and "ma'lumot yetarli emas: 1 ta" in text

                # davr va holat filtri; tanlov darhol belgilanadi
                await page.click("[data-action=rv-period][data-key=last_month]")
                await page.wait_for_function("document.querySelector('#v-body').textContent.includes(\"Bu davrda yozuv yo'q\")")
                assert await page.evaluate("document.querySelector('#v-top .seg .on').dataset.key") == "last_month"
                await page.click("[data-action=rv-period][data-key=today]")
                await rows_are(page, "#v-body", ["Обидов Бобур", "Aziza Karimova"])
                await page.click("[data-action=rv-status][data-key=approved]")
                await rows_are(page, "#v-body", ["Aziza Karimova"])
                await page.click("[data-action=rv-status][data-key='']")
                await rows_are(page, "#v-body", ["Обидов Бобур", "Aziza Karimova"])

                # qidiruv (maydon joyida qoladi) va odam kartasi
                await page.fill("[data-search=r-vouchers]", "bobur")
                await rows_are(page, "#v-body", ["Обидов Бобур"])
                assert await page.evaluate("document.activeElement.dataset.search") == "r-vouchers"
                await page.click("#v-body [data-action=rv-open]")
                await page.wait_for_selector(".sheet .hist")
                sheet = await page.evaluate(SHEET)
                assert "Обидов Бобур" in sheet and "Massaj" in sheet and "Sardor" in sheet and "Xabarni ochish" in sheet
                assert await page.locator(".sheet a[href='tel:+998937654321']").inner_text() == "+998 93 765-43-21"
                await page.click(".sheet", position={"x": 20, "y": 20})
                await page.wait_for_function(CLOSED)

                # reklama: sarf va natija, kampaniyalar, kesimlar (7 / 30 kun)
                await navigate(page, lambda: page.click("[data-action=rm-up]"))
                await navigate(page, lambda: page.click("[data-action=rm-go][data-to=r-ads]"))
                await page.wait_for_selector("#ads-seg .hbar")
                text = await page.evaluate(TEXT)
                assert "«TTA kabinet»" in text and "Sarf va natija" in text and "$50.00" in text and "Kampaniyalar · 7 kun" in text
                assert "Muammoli reklamalar · 1" in text and "Kimga arzon" in text and "25-34" in text and "eng arzon" in text
                assert "🔔" not in await page.inner_text(".callout")  # belgi yonida takrorlanmaydi
                async with page.expect_response(lambda r: r.url.endswith("/api/report/ads/segments?days=30")):
                    await page.click("[data-action=ra-days][data-days='30']")
                await page.wait_for_selector("#ads-seg .hbar")
                assert await page.evaluate("document.querySelector('[data-action=ra-days].on').dataset.days") == "30"

                # rahbar: vaucherlarda raqam yashirilgan; reklama yopiq
                page, base = await open_page(api, init=init_data(*BOSS))
                await page.goto(base + "#r-vouchers")
                await settled(page)
                await rows_are(page, "#v-body", ["Обидов Бобур", "Aziza Karimova"])
                assert await page.get_attribute("[data-search=r-vouchers]", "placeholder") == "F.I.Sh. bo'yicha qidirish…"
                await page.click("#v-body [data-action=rv-open]")
                await page.wait_for_selector(".sheet .hist")
                assert "+998 93 ***-**-21" in await page.evaluate(SHEET)
                assert await page.locator(".sheet a[href^='tel:']").count() == 0
                await page.click(".sheet", position={"x": 20, "y": 20})
                await page.wait_for_function(CLOSED)
                await go_hash(page, "#r-ads")
                assert await page.evaluate("location.hash") == "#r-today"
        finally:
            await api.close()
    run(go())


def test_backlog_view_in_browser(tmp_path):
    async def go():
        api = await week(tmp_path)
        try:
            reports = api.env.ctx.reports
            g = Group(api.env)
            g.mid = 5000
            await g.post("Ism: Kechagi\nTelefon: 90 111 00 02\nKurs: Excel", ts(WED, "16:00"))
            reports.now = lambda: local(THU, "15:00")
            await reports.store.set_dm_ok(MALIKA)
            kechagi = await lead_id(api, "Kechagi")
            async with chromium() as open_page:
                page, base = await open_page(api)
                await page.goto(base + "#r-leads")
                await settled(page)
                await rows_are(page, "#lead-body", ["Nodira", "Aziza Karimova"])
                more = page.locator("[data-action=rl-backlog][data-on='1']")  # boshqa kunda ham belgilanmagan lid bor
                label = await more.inner_text()
                assert "Belgilanmagan — so'nggi 7 kun" in label and "2 ta" in label
                await more.click()
                await rows_are(page, "#lead-body", ["Nodira", "Kechagi"])
                assert await page.inner_text("#lead-sub") == "So'nggi 7 kun · 2 ta lid belgilanmagan"
                text = await page.evaluate(TEXT)
                assert "Operatorlarga eslatish" in text and "jonli" not in text and "21.10 16:00" in text

                # kartadan belgilash — ro'yxatdan chiqadi (ko'rinish o'zgarmaydi)
                await page.click(f".row.lead[data-id='{kechagi}']")
                await page.wait_for_selector(".sheet [data-action=rl-mark]")
                async with page.expect_response(lambda r: r.url.endswith(f"/api/report/leads/{kechagi}/status")):
                    await page.click(".sheet [data-action=rl-mark][data-status='👎']")
                await page.wait_for_function(CLOSED)
                await rows_are(page, "#lead-body", ["Nodira"])
                assert await page.inner_text("#lead-sub") == "So'nggi 7 kun · 1 ta lid belgilanmagan"

                # kun bo'yicha ko'rinishga qaytish: boshqa kunlarda belgilanmagan qolmadi — havola ham yo'q
                await page.click("[data-action=rl-backlog][data-on='0']")
                await rows_are(page, "#lead-body", ["Nodira", "Kechagi", "Aziza Karimova"])  # Kechagi — bugun belgilandi
                assert await page.locator("[data-action=rl-backlog]").count() == 0
        finally:
            await api.close()
    run(go())

