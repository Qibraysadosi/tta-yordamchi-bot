"""v1.21: Instagram boti (alohida xizmat) — TTA'da faqat egasiga: /instagram, kundalik, kunlik tavsiya, AI vositasi
instagram_info, Mini App «Instagram» bo'limi (savolga javob, mijozga yozish, lid holati, avto-javob)."""
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot.config import load_settings
from bot.instabot import LEAD_STATUSES, HttpInstabot, InstabotError
from test_ai_tools_v113 import ask, owner_tools
from test_assistant import LEADER
from test_fix_miniapp import chromium, go_hash, settled
from test_flow import run
from test_reports import WED, local, start
from test_reports_api import Api

MEMBER = 777
TS = local(WED, "10:15").timestamp()


FAKE_KEY = "sk-ant-api03-" + "q" * 40  # tekshiruv matnidagi kalitga o'xshagan qiymat — yopilishi kerak


class FakeInstabot:
    """Soxta Instagram boti (InstabotClient): javoblar — haqiqiy /trainer/api/* shaklida."""

    def __init__(self):
        self.calls = []
        self.error = None
        self.paused = False
        # v1.25: navbat, bloklash, o'qitish
        self.hint = False  # ogohlantirishda Instagram botining o'z buyrug'iga ishora («/toldir bilan to'ldiring»)
        self.waiting = 0  # pauza paytida yozib, javob kutayotganlar
        self.budget = False  # kunlik javob limiti tugagan
        self.ai_down = False
        self.blocked = set()
        self.gate = None  # asyncio.Event — uzoq AI amali (tahlil, maslahat) shu ochilguncha kutadi
        self.kb = "# TTA bilimlar bazasi\n\n## Kurslar\n- Buxgalteriya — 3 oy\n- Massaj — TO'LDIRING\n\n## Narx\n- Kurslar bepul <vaucher bilan>"
        self.suggest = [
            {"id": 11, "kind": "fact", "section": "Narx", "text": "Massaj kursi ham bepul (vaucher bilan)",
             "why": "3 ta mijoz so'radi", "source": "eski suhbatlar", "created_at": TS - 7200},
            {"id": 12, "kind": "style", "section": "Uslub", "text": "Javob oxirida telefon so'ralsin", "why": "",
             "source": "maslahatchi", "created_at": TS - 3600},
            {"id": 13, "kind": "fact", "section": "", "text": "Filial: Chilonzor 9-kvartal", "why": "operator shunday yozdi",
             "source": "operator javobi", "created_at": TS - 60}]
        self.history = [
            {"role": "user", "content": "Massaj kursi 3 oy davom etadi", "created_at": TS - 900},
            {"role": "assistant", "content": "✅ <b>Kurslar</b> bo'limiga qo'shdim: massaj — 3 oy.", "created_at": TS - 890},
            {"role": "system", "content": "kb saved", "created_at": TS - 889}]
        self.coach_reports = [
            {"id": 2, "kind": "weekly", "days": 7, "text": "📈 <b>Haftalik maslahat</b>\n1. Narx savoliga tezroq javob bering",
             "created_at": TS - 86400},
            {"id": 1, "kind": "manual", "days": 14, "text": "Eski maslahat", "created_at": TS - 5 * 86400}]
        self.test = None  # sinov suhbati tarixi (None — boshlanmagan)
        self.rt = [  # Instagram botining sozlamalari (settings_rt.items() shaklida)
            {"key": "model", "label": "Mijozlarga javob beradigan Claude modeli", "group": "Claude", "kind": "model",
             "value": "claude-sonnet-5-5", "raw": "claude-sonnet-5-5", "default": "claude-sonnet-5-5", "changed": False},
            {"key": "zaxira_model", "label": "Asosiy model band bo'lsa ishlatiladigan model (bo'sh — yo'q)", "group": "Claude",
             "kind": "model", "value": "—", "raw": "", "default": "—", "changed": False},
            {"key": "kunlik_limit", "label": "Kuniga eng ko'p AI javob (0 — cheklovsiz)", "group": "Limitlar", "kind": "int",
             "value": "300", "raw": 300, "default": "300", "changed": False},
            {"key": "ish_vaqti", "label": "Ish vaqti (masalan 09:00-18:00; bo'sh — ko'rsatilmagan)", "group": "Ish tartibi",
             "kind": "hours", "value": "09:00-18:00", "raw": "09:00-18:00", "default": "—", "changed": True},
            {"key": "operator_pauza", "label": "Operator yozgach bot shuncha soat jim turadi", "group": "Ish tartibi",
             "kind": "float", "value": "4", "raw": 4.0, "default": "4", "changed": False},
            {"key": "tugmalar", "label": "Javob ostida tez tanlov tugmalari", "group": "Imkoniyatlar", "kind": "bool",
             "value": "ha", "raw": True, "default": "ha", "changed": False},
            {"key": "rasm", "label": "Mijoz yuborgan rasmni ko'rish", "group": "Imkoniyatlar", "kind": "bool",
             "value": "yo'q", "raw": False, "default": "ha", "changed": True}]

    def _hit(self, *call):
        self.calls.append(call)
        if self.error:
            raise self.error

    async def overview(self):
        self._hit("overview")
        return {"version": "4.0.0", "account": "talim_akademiyasi", "paused": self.paused,
                "paused_waiting": 0 if self.paused else self.waiting, "budget_exceeded": self.budget,
                "queue": {"ai_down": self.ai_down, "kind": "credits" if self.ai_down else None, "deferred": self.waiting,
                          "by_reason": {"paused": self.waiting} if self.waiting else {}, "outbox": 0, "jobs": 0,
                          "replies_today": 35, "daily_reply_limit": 300},
                "queue_text": ("🔴 <b>Claude ishlamayapti</b>: hisobda mablag' tugagan (12 daqiqa dan beri)" if self.ai_down
                               else "🟢 Claude ishlayapti") + "\n⏳ Navbat bo'sh\n📊 Bugun: 35 / 300 javob &amp; 4 lid",
                "placeholders": self.kb.count("TO'LDIRING"),
                "stats": {"conversations": 120, "leads_total": 40, "comments_total": 300, "pending_open": 2,
                          "learned_answers": 5, "usage_24h": {"cost": 0.42}, "suggestions_new": len(self.suggest)},
                "statuses": {"new": 3, "coming": 2, "noanswer": 1}, "status_labels": dict(LEAD_STATUSES),
                "alerts": ["Kecha 3 ta savolga javob berilmadi"] + (
                    ["Bilimlar bazasida 1 ta to'ldirilmagan joy bor — /toldir bilan to'ldiring"] if self.hint else []),
                "today": {"new_conversations": 5, "active_conversations": 12, "user_messages": 40, "bot_messages": 35,
                          "operator_messages": 3, "leads": 4, "comments": 10, "interested_comments": 2,
                          "pending_answered": 1, "handoffs": 1}}

    async def daily(self, days):
        self._hit("daily", days)
        return [{"day": "20.10", "conversations": 8, "leads": 2, "comments": 4, "bot_messages": 20, "operator_messages": 1},
                {"day": "21.10", "conversations": 12, "leads": 4, "comments": 10, "bot_messages": 35, "operator_messages": 3}]

    async def leads(self):
        self._hit("leads")
        return {"items": [
            {"id": 7, "ig_user_id": "111", "username": "malika_01", "name": "Malika Karimova", "phone": "+998901234567",
             "course": "Buxgalteriya", "district": "Chilonzor", "age": "24", "status": "new", "created_at": TS,
             "is_update": 0},
            {"id": 6, "ig_user_id": "222", "username": "", "name": "Aziz", "phone": "+998935554433", "course": "Massaj",
             "district": "", "age": "", "status": "coming", "status_by": "Dilnoza", "created_at": TS - 3600,
             "is_update": 0}], "statuses": dict(LEAD_STATUSES)}

    async def set_lead_status(self, lead_id, status):
        self._hit("status", lead_id, status)
        return f"{LEAD_STATUSES[status]} — Malika Karimova"

    async def conversations(self):
        self._hit("conversations")
        return [{"ig_user_id": "111", "username": "malika_01", "name": "Malika", "last_seen": TS,
                 "last_message": "Narxi qancha?", "last_role": "user", "waiting": True, "human": False, "lead": True},
                {"ig_user_id": "333", "username": "sardor_t", "name": "Sardor", "last_seen": TS - 7200,
                 "last_message": "Rahmat!", "last_role": "assistant", "waiting": False, "human": True, "lead": False}]

    async def unanswered(self):
        self._hit("unanswered")
        return [{"ig_user_id": "111", "username": "malika_01", "name": "Malika", "last_message": "Narxi qancha?",
                 "last_at": TS, "waiting": True}]

    async def conversation(self, ig_user_id):
        self._hit("conversation", ig_user_id)
        if ig_user_id != "111":
            raise InstabotError("Instagram: topilmadi", status=404)
        return {"conversation": {"ig_user_id": "111", "username": "malika_01", "name": "Malika", "human_until": 0,
                                 "blocked": "111" in self.blocked},
                "lead": {"name": "Malika Karimova", "phone": "+998901234567", "course": "Buxgalteriya"},
                "messages": [
                    {"role": "user", "content": "Salom, buxgalteriya kursi bormi?", "created_at": TS - 600, "author": "customer"},
                    {"role": "assistant", "content": "Ha, bor! Kurs bepul.", "created_at": TS - 590, "author": "bot"},
                    {"role": "system", "content": "lead saved", "created_at": TS - 300},
                    {"role": "user", "content": "Narxi qancha?", "created_at": TS, "author": "customer"}]}

    async def send(self, ig_user_id, text):
        self._hit("send", ig_user_id, text)
        return "✅ @malika_01 ga yuborildi."

    async def resume(self, ig_user_id):
        self._hit("resume", ig_user_id)
        return "🤖 Bot qaytdi"

    async def pending(self):
        self._hit("pending")
        return [{"id": 3, "ig_user_id": "111", "username": "malika_01", "question": "Sertifikat davlat namunasidami? 901234567",
                 "context": "Mijoz: buxgalteriya", "minutes": 25},
                {"id": 4, "ig_user_id": "444", "username": "", "question": "Yotoqxona bormi?", "minutes": 5}]

    async def answer(self, pending_id, text):
        self._hit("answer", pending_id, text)
        return "✅ Javob yuborildi va eslab qolindi"

    async def handoff(self, pending_id):
        self._hit("handoff", pending_id)
        return "👤 Operatorga uzatildi"

    async def dismiss(self, pending_id):
        self._hit("dismiss", pending_id)
        return "🚫 O'tkazib yuborildi"

    async def pause(self, paused):
        self._hit("pause", paused)
        self.paused = paused
        return {"message": "⏸ Bot to'xtatildi" if paused else "▶️ Bot yoqildi", "paused": paused,
                "waiting": 0 if paused else self.waiting}

    # ---- v1.25: navbat, bloklash, o'qitish va tahlil (matnlar — Instagram botidagidek Telegram HTML'ida)
    async def queue_resume(self, answer):
        self._hit("queue_resume", answer)
        count, self.waiting = self.waiting, 0
        return f"✅ {count} ta mijozga javob berishni boshladim." if answer else f"🚫 {count} ta suhbat o'tkazib yuborildi."

    async def budget_off(self):
        self._hit("budget_off")
        self.budget = False
        return "♾ Bugungi kunlik limit olib tashlandi."

    async def block(self, ig_user_id, blocked):
        self._hit("block", ig_user_id, blocked)
        (self.blocked.add if blocked else self.blocked.discard)(ig_user_id)
        return "🚫 Bloklandi" if blocked else "✅ Blokdan chiqarildi"

    async def report(self, hours):
        self._hit("report", hours)
        return f"📊 <b>Hisobot</b> — oxirgi {int(hours)} soat\n💬 Suhbatlar: 12 &amp; lidlar: 4\n<i>Bot javoblari: 35</i>"

    async def analyze(self, days):
        self._hit("analyze", days)
        if self.gate is not None:
            await self.gate.wait()
        if self.error:
            raise self.error
        return f"🔎 <b>Suhbatlar tahlili</b> ({days} kun)\n1. Narx haqida ko'p so'rashadi &lt;bazada yo'q&gt;"

    async def suggestions(self):
        self._hit("suggestions")
        return [dict(x) for x in self.suggest]

    async def suggestions_apply(self, ids):
        self._hit("apply", list(ids))
        done = [x for x in self.suggest if x["id"] in ids]
        self.suggest = [x for x in self.suggest if x["id"] not in ids]
        self.kb += "".join(f"\n- {x['text']}" for x in done)
        message = (f"✅ {len(done)} ta taklif bilimlar bazasiga qo'shildi. Qaytarish: /bekor" if done
                   else "Qo'shiladigan yangi taklif yo'q.")
        return {"message": message, "items": [dict(x) for x in self.suggest]}

    async def suggestions_reject(self, ids):
        self._hit("reject", list(ids))
        done = [x for x in self.suggest if x["id"] in ids]
        self.suggest = [x for x in self.suggest if x["id"] not in ids]
        return {"message": f"🚫 {len(done)} ta taklif rad etildi.", "items": [dict(x) for x in self.suggest]}

    async def teach(self, message):
        self._hit("teach", message)
        if self.gate is not None:
            await self.gate.wait()
        reply = f"✅ Yozib qo'ydim: <i>{message}</i>"
        self.history += [{"role": "user", "content": message, "created_at": TS},
                         {"role": "assistant", "content": reply, "created_at": TS}]
        self.kb += f"\n- {message}"
        return reply

    async def teach_history(self):
        self._hit("teach_history")
        return [dict(x) for x in self.history]

    async def teach_clear(self):
        self._hit("teach_clear")
        self.history = []
        return "🧹 O'qitish suhbati tozalandi."

    async def undo(self):
        self._hit("undo")
        return "↩️ Oxirgi o'zgarish qaytarildi. Bazadan chiqib ketgan 2 ta taklif yana /takliflar ro'yxatiga qaytdi."

    async def knowledge(self):
        self._hit("knowledge")
        return {"content": self.kb, "placeholders": [ln.strip() for ln in self.kb.splitlines() if "TO'LDIRING" in ln]}

    async def coach(self):
        self._hit("coach")
        return [dict(x) for x in self.coach_reports]

    async def coach_run(self, days):
        self._hit("coach_run", days)
        if self.gate is not None:
            await self.gate.wait()
        if self.error:
            raise self.error
        if days == 30:
            return {"ok": False, "message": "Maslahat uchun ma'lumot kam."}
        text = f"📈 <b>Maslahat</b> ({days} kun)\n1. Javob tezligini oshiring"
        self.coach_reports.insert(0, {"id": 3, "kind": "manual", "days": days, "text": text, "created_at": TS})
        return {"ok": True, "text": text, "suggestions": 2}

    async def diagnostics(self):
        self._hit("diagnostics")
        return ("🩺 <b>Tekshiruv</b> — TTA Instagram bot v4.5.0\n\n✅ Instagram: ulangan\n✅ Claude: ishlayapti\n"
                "Kalit: " + FAKE_KEY)

    async def fill(self):
        self._hit("fill")
        if self.gate is not None:
            await self.gate.wait()
        reply = "🧩 Bazada 1 ta bo'sh joy bor. <b>1-savol:</b> Kompyuter kursi qancha davom etadi?"
        self.history += [{"role": "user", "content": "[To'ldirish rejimi]", "created_at": TS},
                         {"role": "assistant", "content": reply, "created_at": TS}]
        return reply

    # ---- sinov suhbati
    async def test_state(self):
        self._hit("test_state")
        return {"active": self.test is not None, "history": [dict(m) for m in self.test or []]}

    async def test_start(self):
        self._hit("test_start")
        self.test = []
        return "🧪 Sinov chati boshlandi. Endi o'zingiz MIJOZ bo'lib yozing. Tugatish: /test_tugat"

    async def test_message(self, message):
        self._hit("test_message", message)
        if self.gate is not None:
            await self.gate.wait()
        if self.ai_down:
            return {"ok": False, "text": "⚠️ <b>Claude ishlamayapti</b>: hisobda mablag' tugagan", "reply": "", "actions": []}
        reply = "Kurslarimiz bepul — vaucher bilan. Telefon raqamingizni qoldirasizmi?"
        self.test = (self.test or []) + [{"role": "user", "content": message}, {"role": "assistant", "content": reply}]
        return {"ok": True, "text": f"🤖 {reply}\n\n⚙️ Lid saqlanadi", "reply": reply,
                "actions": ["Mijozdan <b>telefon</b> so'raladi", ""]}

    async def test_fix(self, correction):
        self._hit("test_fix", correction)
        if not self.test:
            return {"ok": False, "again": "",
                    "text": "Sinov chatida hali xabar yo'q. Avval mijoz sifatida biror narsa yozing."}
        reply = f"Tuzatilgan javob: {correction}"
        self.test[-1] = {"role": "assistant", "content": reply}
        self.kb += f"\n- {correction}"
        note = "✅ <b>Narx</b> bo'limini yangiladim."
        self.history += [
            {"role": "user", "created_at": TS,
             "content": f"[Sinov chati]\nMijoz xabari: «Narxi?»\nBot javobi: «…»\nEgasining tuzatishi: {correction}"},
            {"role": "assistant", "content": note, "created_at": TS}]
        return {"ok": True, "text": note, "again": f"🔁 Endi o'sha savolga bot shunday javob beradi:\n\n🤖 {reply}"}

    async def tests(self):
        self._hit("tests")
        if self.gate is not None:
            await self.gate.wait()
        if self.error:
            raise self.error
        return ("🧪 Sinov: 2 ta savol\n\n1. 👤 Narxi qancha?\n   🤖 Kurslar bepul\n\n2. 👤 Manzil?\n   🤖 Yashnobod\n\n"
                "Javob yoqmasa — to'g'risini shu yerga yozing, bazaga kiritaman.")

    # ---- sozlamalar, loglar, zaxira, Excel
    def _rt(self):
        return [dict(x) for x in self.rt]

    async def settings(self):
        self._hit("settings")
        return self._rt()

    async def settings_set(self, key, value):
        self._hit("setting", key, value)
        item = next((x for x in self.rt if x["key"] == key), None)
        if item is None:
            return {"message": f"Bunday sozlama yo'q: {key}. Ro'yxat: /sozlama", "items": self._rt()}
        if item["kind"] == "bool":
            if value not in ("ha", "yo'q"):
                return {"message": f"⚠️ {key}: «ha» yoki «yo'q» yozing", "items": self._rt()}
            raw, shown = value == "ha", value
        elif item["kind"] == "int":
            if not value.lstrip("-").isdigit():
                return {"message": f"⚠️ {key}: butun son yozing", "items": self._rt()}
            if not 0 <= int(value) <= 100000:
                return {"message": f"⚠️ {key}: 0 dan 100000 gacha bo'lishi kerak", "items": self._rt()}
            raw, shown = int(value), value
        else:
            raw, shown = value, value or "—"
        item.update(raw=raw, value=shown, changed=True)
        return {"message": f"✅ {key} = {shown}\n{item['label']}", "items": self._rt()}

    async def settings_reset(self, key):
        self._hit("setting_reset", key)
        item = next((x for x in self.rt if x["key"] == key), None)
        if item is None:
            return {"message": f"Bunday sozlama yo'q: {key}", "items": self._rt()}
        item.update(value=item["default"], changed=False,
                    raw=item["default"] == "ha" if item["kind"] == "bool" else item["default"].replace("—", ""))
        return {"message": f"↩️ {key} standart qiymatga qaytdi: {item['default']}", "items": self._rt()}

    async def logs(self):
        self._hit("logs")
        return ["21.10 10:14:02 WARN instagram: Meta chegarasi yaqin: 80%",
                "21.10 10:15:40 ERRO handlers: javob yuborilmadi | ClientError: token=EAAGm0PX4ZCpsBAKZCtest",
                "tartibsiz qator " + "x" * 700]

    async def backup(self):
        self._hit("backup")
        return "💾 Zaxira nusxa olindi: data/backups/instabot-20261021-1015.db"

    async def leads_xlsx(self, days):
        self._hit("xlsx", days)
        return b"PK\x03\x04" + b"lidlar" * 20


def connect(env, fake=None):
    fake = fake or FakeInstabot()
    env.ctx.reports.instagram.provider = fake
    env.ctx.reports.instagram.forget()
    return fake


def buttons(message):
    return [b.callback_data or b.url or (b.web_app and b.web_app.url) for row in message.reply_markup.inline_keyboard
            for b in row]


# --------------------------------------------------------------------------- HTTP mijoz va sozlamalar
def instabot_app(log):
    async def handle(request):
        body = await request.json() if request.method == "POST" else None
        log.append((request.method, request.raw_path, dict(request.query), request.headers.get("X-Trainer-Key"), body))
        if request.headers.get("X-Trainer-Key") != "kalit-123456":
            return web.json_response({"error": "forbidden"}, status=403)
        path = request.raw_path.split("?")[0].removeprefix("/instabot/trainer/api/")
        if path == "overview":
            return web.json_response({"account": "talim_akademiyasi", "paused": False})
        if path == "daily":
            return web.json_response({"items": [{"day": "21.10", "leads": 2}, "buzuq"]})
        if path == "leads":
            return web.json_response({"items": [{"id": 1, "name": "Ali"}], "statuses": {"new": "🆕 Yangi"}})
        if path == "conversation/111/send":
            return web.json_response({"message": "✅ yuborildi"})
        if path == "conversation/nobody":
            return web.json_response({"error": "topilmadi"}, status=404)
        if path == "pending/3/answer":
            return web.json_response({"message": "✅ javob"})
        if path == "pause":
            return web.json_response({"message": "⏸", "paused": body["paused"], "waiting": 0})
        if path == "pending":
            return web.json_response({"error": "database is locked"}, status=500)
        if path == "unanswered":
            return web.Response(text="<html>Caddy</html>", content_type="text/html")
        return web.json_response({"error": "not found"}, status=404)

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handle)
    return app


def test_http_client_paths_key_and_errors():
    async def go():
        log = []
        server = TestServer(instabot_app(log))
        await server.start_server()
        try:
            base = str(server.make_url("/instabot/")).rstrip("/")
            client = HttpInstabot(base, "kalit-123456")
            assert (await client.overview())["account"] == "talim_akademiyasi"
            assert log[-1][1] == "/instabot/trainer/api/overview" and log[-1][3] == "kalit-123456"
            assert "kalit" not in log[-1][1] and not log[-1][2]  # kalit faqat sarlavhada
            assert await client.daily(500) == [{"day": "21.10", "leads": 2}] and log[-1][2] == {"days": "92"}
            assert (await client.leads())["statuses"] == {"new": "🆕 Yangi"}
            assert await client.send("111", "Salom") == "✅ yuborildi" and log[-1][4] == {"text": "Salom"}
            assert await client.answer(3, "Ha") == "✅ javob" and log[-1][4] == {"answer": "Ha"}
            assert (await client.pause(True))["paused"] is True and log[-1][4] == {"paused": True}

            with pytest.raises(InstabotError) as err:  # ID dagi «/» yo'lni o'zgartirmaydi
                await client.conversation("a/b")
            assert log[-1][1] == "/instabot/trainer/api/conversation/a%2Fb" and "yangilang" in str(err.value)
            with pytest.raises(InstabotError) as err:
                await client.conversation("nobody")
            assert str(err.value) == "Instagram: topilmadi" and not err.value.retryable
            with pytest.raises(InstabotError) as err:
                await client.pending()
            assert err.value.retryable and "database is locked" in str(err.value)
            with pytest.raises(InstabotError) as err:
                await client.unanswered()
            assert err.value.retryable and "INSTABOT_URL" in str(err.value)
            with pytest.raises(InstabotError) as err:
                await HttpInstabot(base, "boshqa-kalit").overview()
            assert err.value.auth and "INSTABOT_KEY" in str(err.value)
            with pytest.raises(InstabotError) as err:
                await HttpInstabot("http://127.0.0.1:9", "kalit-123456", timeout=3).overview()
            assert err.value.retryable
        finally:
            await server.close()
    run(go())


def test_instabot_settings(monkeypatch):
    for name in ("INSTABOT_URL", "INSTABOT_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:abc")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    monkeypatch.setenv("OWNER_IDS", "5591487950")
    s = load_settings()
    assert (s.instabot_url, s.instabot_key, s.instabot_problem) == (None, None, None)
    monkeypatch.setenv("INSTABOT_URL", "https://bepulkurs.uz/instabot/trainer/")
    monkeypatch.setenv("INSTABOT_KEY", "k" * 32)
    s = load_settings()
    assert (s.instabot_url, s.instabot_key, s.instabot_problem) == ("https://bepulkurs.uz/instabot", "k" * 32, None)
    monkeypatch.setenv("INSTABOT_URL", "ftp://bepulkurs.uz")
    s = load_settings()
    assert s.instabot_url is None and "INSTABOT_URL" in s.instabot_problem
    monkeypatch.setenv("INSTABOT_URL", "http://127.0.0.1:8096")
    monkeypatch.setenv("INSTABOT_KEY", "bo sh")
    s = load_settings()
    assert s.instabot_url is None and "INSTABOT_KEY ko'rinishi" in s.instabot_problem
    monkeypatch.delenv("INSTABOT_KEY")
    s = load_settings()
    assert s.instabot_key is None and s.instabot_problem == "INSTABOT_KEY yozilmagan"


# --------------------------------------------------------------------------- /instagram, kundalik, tavsiya, AI
def test_command_journal_advice_and_ai_tool(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            reports.now = lambda: local(WED, "21:00")
            await env.db.add_member(MEMBER, "Ali", "ali")
            tools = owner_tools(env)

            # ulanmagan
            env.session.clear()
            await env.send_text("/instagram")
            text = env.session.of("SendMessage")[-1].text
            assert "Instagram boti ulanmagan" in text and "INSTABOT_URL" in text and "INSTABOT_KEY" in text
            assert "Instagram" not in await reports.archive.journal_text(local(WED, "20:00"))
            assert "instagram" not in await reports.advisor.digest(WED, local(WED, "20:30"))
            assert "ulanmagan" in (await ask(tools, "instagram_info"))["error"]

            fake = connect(env)
            env.session.clear()
            await env.send_text("/ig")
            sent = env.session.of("SendMessage")
            assert sent[0].text == "📷 Instagram ma'lumoti olinmoqda…" and env.session.of("DeleteMessage")
            text = sent[-1].text
            for part in ("📷 <b>Instagram</b> · @talim_akademiyasi", "▶️ Avto-javob yoqiq", "💬 Suhbatlar: 12 (yangi 5)",
                         "🤖 Bot javoblari: 35 · 👤 operator: 3", "📋 Lidlar: 4 · 💭 kommentlar: 10",
                         "❓ <b>Bot bilmagan savollar: 2</b>", "«Yotoqxona bormi?» — 5 daq",
                         "⏳ <b>Javob kutayotgan suhbatlar: 1</b>", "@malika_01 — 10 soat: «Narxi qancha?»",
                         "Lidlar holati (30 kun): 🆕 Yangi 3 · 📵 Ko'tarmadi 1 · 👍 Keladi 2",
                         "⚠️ Kecha 3 ta savolga javob berilmadi"):
                assert part in text, part
            assert buttons(sent[-1])[:3] == ["ig:q", "ig:u", "ig:l"]

            env.session.clear()
            await env.press("ig:q")
            assert "Sertifikat davlat namunasidami?" in env.session.of("SendMessage")[-1].text
            await env.press("ig:l")
            leads = env.session.of("SendMessage")[-1].text
            assert "<b>Malika Karimova</b> +998901234567 · Buxgalteriya, Chilonzor · 🆕 Yangi" in leads
            assert "21.10 10:15" in leads and "👍 Keladi" in leads  # egasiga — to'liq raqam
            await env.press("ig:u")
            assert "@malika_01" in env.session.of("SendMessage")[-1].text
            await env.press("ig:q", user_id=MEMBER)
            assert env.session.of("AnswerCallbackQuery")[-1].text == "⛔ Faqat bot egasi uchun"
            await env.send_text("/instagram", user_id=MEMBER)
            assert env.session.of("SendMessage")[-1].text == "Bu buyruq faqat bot egasi uchun."

            # kundalik
            journal = await reports.archive.journal_text(local(WED, "20:00"))
            for part in ("📷 <b>Instagram</b>",
                         "Bugun: 💬 12 suhbat · 📋 4 lid · 🤖 35 bot javobi · 👤 3 operator · 💭 10 komment",
                         "7 kun: 💬 20 suhbat · 📋 6 lid", "❓ Ochiq savollar: 2 · ⏳ javob kutayotgan suhbatlar: 1"):
                assert part in journal, part

            # kunlik tavsiya: ism va telefonsiz
            digest = await reports.advisor.digest(WED, local(WED, "20:30"))
            data = digest["instagram"]
            assert data["auto_reply"] == "yoqiq" and data["last_24h"]["lid"] == 4 and data["waiting_conversations"] == 1
            assert len(data["days_14"]) == 14 and data["days_14"][-1] == {
                "date": "2026-10-21", "conversations": 12, "leads": 4, "comments": 10, "bot_messages": 35,
                "operator_messages": 3}
            assert data["days_14"][0]["conversations"] == 0  # Instagram botida yo'q kun — nol
            assert data["open_questions"][0] == {"question": "Sertifikat davlat namunasidami? [raqam]", "minutes": 25}
            assert data["lead_statuses_30d"] == {"🆕 Yangi": 3, "📵 Ko'tarmadi": 1, "👍 Keladi": 2}
            packed = reports.advisor.pack(digest)
            assert '"instagram":' in packed and "malika" not in packed.lower() and "998" not in packed

            # AI vositasi (faqat egasi)
            found = await ask(tools, "instagram_info")
            assert found["account"] == "talim_akademiyasi" and found["last_24h"]["lid"] == 4
            assert found["totals"]["pending_open"] == 2 and found["claude_24h"] == {"cost": 0.42}
            leads = await ask(tools, "instagram_info", section="leads", search="malika")
            assert leads["total"] == 1 and leads["items"][0]["phone"] == "+998901234567"
            assert leads["items"][0]["status"] == "🆕 Yangi" and leads["items"][0]["instagram"] == "@malika_01"
            assert [x["name"] for x in (await ask(tools, "instagram_info", section="leads", status="keladi"))["items"]] == ["Aziz"]
            conv = await ask(tools, "instagram_info", section="conversation", user="@Malika_01")
            assert [m["from"] for m in conv["messages"]] == ["customer", "bot", "customer"]  # tizim yozuvi yo'q
            assert conv["lead"]["phone"] == "+998901234567" and ("conversation", "111") in fake.calls
            assert "topilmadi" in (await ask(tools, "instagram_info", section="conversation", user="hech_kim"))["error"]
            questions = await ask(tools, "instagram_info", section="questions", limit=1)
            assert questions["total"] == 2 and len(questions["items"]) == 1 and questions["items"][0]["id"] == 3
            daily = await ask(tools, "instagram_info", section="daily", days=7)
            assert len(daily["days"]) == 7 and daily["totals"]["leads"] == 6
            waiting = await ask(tools, "instagram_info", section="unanswered")
            assert waiting["items"][0]["user"] == "@malika_01" and waiting["items"][0]["waiting"] is True
            assert (await ask(tools, "instagram_info", section="nima"))["error"].startswith("section:")
            assert "instagram_info" not in reports.ai_tools(masked=True).names  # rahbarlarga — yo'q

            # Instagram boti javob bermasa
            fake.error = InstabotError("Instagram botiga ulanib bo'lmadi — u o'chiq", retryable=True)
            reports.instagram.forget()
            assert "📷 <b>Instagram</b>\n⚠️ Instagram botiga ulanib bo'lmadi" in await reports.archive.journal_text(
                local(WED, "20:00"))
            assert (await reports.advisor.digest(WED, local(WED, "20:30")))["instagram"] == {
                "unavailable": "Instagram botiga ulanib bo'lmadi — u o'chiq"}
            assert (await ask(tools, "instagram_info"))["error"].startswith("Instagram botiga ulanib")
            env.session.clear()
            await env.send_text("/instagram")
            assert "⚠️ Instagram botiga ulanib bo'lmadi" in env.session.of("SendMessage")[-1].text
        finally:
            await env.close()
    run(go())


# --------------------------------------------------------------------------- Mini App
def test_instagram_api(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            env = api.env
            data = await api.call("GET", "/api/ig/overview", status=409)
            assert data["error"] == "not_connected" and "INSTABOT_URL" in data["message"]
            me = await api.call("GET", "/api/me")
            assert "instagram" not in me["access"] and me["instagram"] is None

            fake = connect(env)
            me = await api.call("GET", "/api/me")
            assert me["access"]["instagram"] is True
            assert me["instagram"] == {"connected": True, "problem": None, "account": "talim_akademiyasi", "paused": False,
                                       "questions": 2, "leads_24h": 4}
            ov = await api.call("GET", "/api/ig/overview")
            assert ov["today"]["leads"] == 4 and ov["questions"] == 2 and ov["unanswered"] == 1
            assert len(ov["days"]) == 14 and ov["days"][-1] == {"date": "2026-10-21", "label": "21.10",
                                                                "conversations": 12, "leads": 4}
            assert ov["statuses"][0] == {"code": "new", "label": "🆕 Yangi", "count": 3}

            chats = await api.call("GET", "/api/ig/chats")
            assert chats["kind"] == "waiting" and chats["items"][0]["title"] == "@malika_01"
            everyone = await api.call("GET", "/api/ig/chats?kind=all")
            assert [c["id"] for c in everyone["items"]] == ["111", "333"] and everyone["items"][1]["human"] is True
            chat = await api.call("GET", "/api/ig/chats/111")
            assert chat["title"] == "@malika_01" and chat["lead"]["phone"] == "+998901234567"
            assert [m["mine"] for m in chat["messages"]] == [False, True, False] and chat["human"] is False
            assert (await api.call("GET", "/api/ig/chats/999", status=400))["message"] == "Instagram: topilmadi"
            await api.call("GET", "/api/ig/chats/bad%20id!", status=400)

            res = await api.call("POST", "/api/ig/chats/111/send", {"text": "  Salom!  "})
            assert res == {"ok": True, "message": "✅ @malika_01 ga yuborildi."} and fake.calls[-1] == ("send", "111", "Salom!")
            await api.call("POST", "/api/ig/chats/111/send", {"text": "   "}, status=400)
            await api.call("POST", "/api/ig/chats/111/send", {"text": "x" * 2001}, status=400)
            await api.call("POST", "/api/ig/chats/111/resume", {})
            assert fake.calls[-1] == ("resume", "111")

            questions = await api.call("GET", "/api/ig/questions")
            assert [q["id"] for q in questions["items"]] == [3, 4] and questions["items"][1]["who"] == "444"
            await api.call("POST", "/api/ig/questions/3/answer", {"text": "Ha, davlat namunasida"})
            assert fake.calls[-1] == ("answer", 3, "Ha, davlat namunasida")
            await api.call("POST", "/api/ig/questions/3/answer", {"text": ""}, status=400)
            await api.call("POST", "/api/ig/questions/4/handoff", {})
            await api.call("POST", "/api/ig/questions/4/dismiss", {})
            assert fake.calls[-2:] == [("handoff", 4), ("dismiss", 4)]
            await api.call("POST", "/api/ig/questions/x/answer", {"text": "a"}, status=400)
            await api.call("POST", "/api/ig/questions/3/delete", {}, status=404)

            leads = await api.call("GET", "/api/ig/leads")
            assert leads["items"][0]["status_label"] == "🆕 Yangi" and {"code": "coming", "label": "👍 Keladi"} in leads["statuses"]
            await api.call("POST", "/api/ig/leads/7/status", {"status": "coming"})
            assert fake.calls[-1] == ("status", 7, "coming")
            await api.call("POST", "/api/ig/leads/7/status", {"status": "DROP TABLE"}, status=400)
            res = await api.call("POST", "/api/ig/pause", {"paused": True})
            assert res["paused"] is True and fake.paused is True
            await api.call("POST", "/api/ig/pause", {"paused": "ha"}, status=400)

            # faqat egasi
            await env.ctx.reports.store.add_person("leader", username="rahbar_1", user_id=None, name="Rahbar")
            await api.call("GET", "/api/ig/overview", user=(LEADER, "rahbar_1"), status=403)
            await env.db.add_member(MEMBER, "Ali", "ali")
            await api.call("POST", "/api/ig/chats/111/send", {"text": "salom"}, user=(MEMBER, "ali"), status=403)
            member_me = await api.call("GET", "/api/me", user=(MEMBER, "ali"))
            assert "instagram" not in member_me["access"] and member_me["instagram"] is None

            # Instagram boti javob bermasa
            fake.error = InstabotError("Instagram botiga ulanib bo'lmadi", retryable=True)
            env.ctx.reports.instagram.forget()
            assert (await api.call("GET", "/api/ig/overview", status=502))["error"] == "instagram"
            me = await api.call("GET", "/api/me")
            assert me["access"]["instagram"] is True and me["instagram"]["error"] == "Instagram botiga ulanib bo'lmadi"
        finally:
            await api.close()
    run(go())


def test_instagram_in_mini_app(tmp_path):
    async def go():
        api = await Api().start(tmp_path)
        try:
            fake = connect(api.env)
            async with chromium() as open_page:
                page, base = await open_page(api, width=360)
                await page.goto(base + "#choose")
                await settled(page)
                text = await page.evaluate("document.querySelector('#screen').textContent")
                assert "Instagram" in text and "❓ 2 ta savol" in text and "▶️ avto-javob yoqiq" in text

                await go_hash(page, "#ig-home")
                text = await page.evaluate("document.querySelector('#screen').textContent")
                assert "@talim_akademiyasi" in text and "12 ta suhbat" in text and "Lidlar holati" in text
                tabs = await page.evaluate("[...document.querySelectorAll('.tab')].map((t) => t.dataset.tab)")
                assert tabs == ["ig-home", "ig-chats", "ig-ask", "ig-leads", "ig-bot", "choose"]
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/pause")):
                    await page.evaluate("document.querySelector('[data-igtoggle=pause]').click()")
                await page.wait_for_function("document.querySelector('#toast').textContent.includes('to\\'xtatildi')")
                assert fake.paused is True

                await go_hash(page, "#ig-ask")
                await page.click("[data-action=ig-answer][data-id='3']")
                await page.fill(".sheet textarea[name=text]", "Ha, davlat namunasida")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/questions/3/answer")):
                    await page.click(".sheet form button")
                assert ("answer", 3, "Ha, davlat namunasida") in fake.calls

                await go_hash(page, "#ig-chats")
                await page.click("[data-action=ig-chat][data-id='111']")
                await page.wait_for_selector(".msgs .msg")
                assert await page.evaluate("document.querySelectorAll('.msgs .msg').length") == 3
                await page.fill("form[data-form=ig-send] textarea", "Assalomu alaykum!")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/chats/111/send")):
                    await page.click("form[data-form=ig-send] button")
                assert ("send", "111", "Assalomu alaykum!") in fake.calls

                await go_hash(page, "#ig-leads")
                await page.click("[data-action=ig-lead][data-id='7']")
                await page.wait_for_selector(".sheet [data-status=coming]")
                async with page.expect_response(lambda r: r.url.endswith("/api/ig/leads/7/status")):
                    await page.click(".sheet [data-status=coming]")
                assert ("status", 7, "coming") in fake.calls
        finally:
            await api.close()
    run(go())
