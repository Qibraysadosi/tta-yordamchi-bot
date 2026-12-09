"""v1.19: «eslab qol» — egasi belgilagan ish qoidalari botdagi hamma AI chaqiruviga (system prompt) qo'shiladi;
faqat egasi shaxsiy chatda qo'sha oladi; /qoidalar va Mini App'da ro'yxat va o'chirish. Shuningdek: model
chegaragacha o'ylab javob yozmay qolsa — kamroq fikrlash bilan bir marta qayta yoziladi."""
import inspect
import json
import re
from pathlib import Path

import pytest

import fakes
from bot.claude import DEEP_MAX_TOKENS, ClaudeService
from bot.rules import RULES_LIMIT, TITLE, RuleBook, RuleError, asked, render_block
from test_advisor_v115 import advice_answer, seeded
from test_ai_tools_v113 import say
from test_archive import queue_analysis, seed_week
from test_assistant import LEADER
from test_flow import OWNER, Env, run
from test_reports import LEADERS, MALIKA, WED, local, person, setup_groups, start, ts
from test_vouchers_v114 import Vouchers, answer
from test_webapp import App

GUEST = 111
RULE = "Vaucher arizasining rasmi «Ariza yuborish» bosilishidan oldin olinadi — bu normal holat, xato emas."
ROOT = Path(__file__).resolve().parent.parent


def texts(env):
    return [m.text for m in env.session.of("SendMessage") + env.session.of("EditMessageText") if m.text]


def tool_names(request):
    return [t.get("name") for t in request.get("tools", [])]


def cut_answer(model="claude-opus-5-5"):
    """Model chegaragacha o'yladi: faqat fikrlash, matn yo'q, stop_reason=max_tokens."""
    return (200, fakes.sse([fakes.msg_start(model, 100), *fakes.thinking(0), fakes.delta("max_tokens", 96000), fakes.STOP]))


# --------------------------------------------------------------------------- so'z va saqlash
def test_asked_words_and_rulebook(tmp_path):
    for text in ("eslab qol: vaucher rasmi oldin olinadi", "Эслаб қолинг, бу муҳим", "Yodda tut, lidlar 19:00 gacha",
                 "Yodingizda tuting", "esda tut", "buni unutma", "qoida qilib qo'y", "qoidaga qoʻsh", "Запомни это",
                 "не забывай", "remember: no calls after 20:00"):
        assert asked(text), text
    for text in ("bugun nechta qo'ng'iroq bo'ldi?", "eslatma yubor", "qoidalar qanday?", "yodimda yo'q", "unutib qo'ydim", ""):
        assert not asked(text), text

    async def go():
        env = await Env().start(tmp_path)
        try:
            book = env.ctx.rules
            assert isinstance(book, RuleBook) and env.claude.rules is book and await book.block() == ""
            rule, new = await book.add("  Vaucher   rasmi oldin olinadi  ", OWNER)
            assert new and rule.text == "Vaucher rasmi oldin olinadi" and rule.created_by == OWNER
            assert (await book.add("vaucher rasmi OLDIN olinadi", OWNER)) == (rule, False)  # takror saqlanmaydi
            block = await book.block()
            assert block.startswith(f"## {TITLE}") and block.endswith("1. Vaucher rasmi oldin olinadi")
            with pytest.raises(RuleError, match="bo'sh"):
                await book.add("   ", OWNER)
            with pytest.raises(RuleError, match="juda uzun"):
                await book.add("x" * 501, OWNER)
            for n in range(6):
                await book.add(f"{n} " + "q" * 480, OWNER)
            with pytest.raises(RuleError, match=f"jami {RULES_LIMIT} belgidan oshib ketadi"):
                await book.add("y" * 100, OWNER)
            assert await book.total() <= RULES_LIMIT
            removed = await book.remove(rule.id, OWNER)
            assert removed is not None and await book.remove(rule.id, OWNER) is None
            assert "Vaucher rasmi" not in await book.block()  # kesh yangilandi
            stored = await book.get(rule.id)
            assert stored is not None and not stored.active and stored.deleted_by == OWNER  # bazada qoladi
            assert render_block([]) == ""
        finally:
            await env.close()
    run(go())


# --------------------------------------------------------------------------- hamma AI chaqiruvi
class Quiet:
    async def on_message_start(self, model, usage): ...
    async def on_thinking(self): ...
    async def on_search(self, query): ...
    async def on_text(self, text): ...
    async def on_tool(self, status): ...
    async def on_iteration_done(self, cost): ...


async def every_call(env):
    """ClaudeService'ning API'ga boradigan hamma metodi — bittadan."""
    claude = env.claude
    env.api.responses += [fakes.simple_answer("ok"), fakes.json_answer("simple"), fakes.json_answer('{"ok": 1}'),
                          fakes.json_answer('["salom"]')]
    before = len(env.api.requests)
    await claude.run_turn(model="claude-opus-5-5", system="Asosiy ko'rsatma", messages=[{"role": "user", "content": "hi"}],
                          effort=None, web_search=False, listener=Quiet())
    await claude.classify("claude-haiku-5-5", "Salom", False)
    await claude.complete_json("claude-haiku-5-5", "Faqat JSON", "matn")
    await claude.translate_items("claude-haiku-5-5", "o'zbek", None, ["hello"])
    return env.api.requests[before:]


def test_rules_reach_every_claude_call(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            for request in await every_call(env):
                assert TITLE not in request.get("system", "")
            assert "system" not in env.api.requests[1]  # qoida yo'q — tasniflashda system umuman yo'q
            rule, _ = await env.ctx.rules.add(RULE, OWNER)
            requests = await every_call(env)
            assert len(requests) == 4
            for request in requests:
                assert f"## {TITLE}" in request["system"] and f"1. {RULE}" in request["system"], request.get("system")
            assert requests[0]["system"].startswith("Asosiy ko'rsatma\n\n## ") and requests[2]["system"].startswith("Faqat JSON")
            await env.ctx.rules.remove(rule.id, OWNER)
            for request in await every_call(env):
                assert RULE not in request.get("system", "")  # o'chirilgan qoida hech qayerda yo'q
        finally:
            await env.close()
    run(go())


def test_no_claude_call_bypasses_rules():
    """API'ga faqat ClaudeService boradi va uning 4 ochiq metodining har biri qoidalarni qo'shadi (yangi chaqiruv ham
    shu yo'ldan). v1.22: Claude'ga ikki joydan chaqiriladi — oqimli qadam (_claude_step) va oqimsiz so'rov (_ask);
    zaxira xizmatlar (OpenAI, Gemini) ham faqat shu ikki yo'ldan, ya'ni qoidalar ularga ham yetadi."""
    calls, backup, inner = {}, {}, {}
    for path in (ROOT / "bot").rglob("*.py"):
        name, text = path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8")
        found = re.findall(r"messages\.(?:create|stream)\(", text)
        if found:
            calls[name] = len(found)
        found = re.findall(r"client\.generate\(", text)  # zaxira xizmat adapteri (bot/llm.py)
        if found:
            backup[name] = len(found)
        if re.search(r"\._(?:claude_step|backup_step|ask|complete)\(", text):
            inner[name] = True
    assert calls == {"bot/claude.py": 2}
    assert backup == {"bot/claude.py": 2}
    assert inner == {"bot/claude.py": True}  # ichki yo'llarni boshqa modul chetlab chaqirmaydi
    for name in ("run_turn", "classify", "complete_json", "translate_items"):
        assert "await self._system(" in inspect.getsource(getattr(ClaudeService, name)), name
    assert "await self._system(" in inspect.getsource(ClaudeService.check_key)  # kalit sinovi ham


def test_report_ai_gets_rules(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            await env.ctx.rules.add(RULE, OWNER)
            first = len(env.api.requests)
            await seed_week(env)  # izohlar tahlili
            await queue_analysis(env)
            await reports.analyze_pending()
            v = Vouchers(env)  # vaucher ajratish
            await v.join()
            await v.say(person(MALIKA, "Malika", "malika_op"), ts(WED, "10:00"), "Aziza Karimova 90 123 45 67 Kompyuter")
            env.api.responses.append(answer("voucher", {"name": "Aziza Karimova", "phone": "901234567"}))
            await reports.vouchers.drain(env.bot)
            await reports.store.add_person("leader", username=None, user_id=LEADER, name="Dilshod aka")  # rahbar savoli
            env.api.responses.append(fakes.simple_answer("Bugun 2 ta qo'ng'iroq bo'ldi."))
            await env.send_text("Bugun nechta qo'ng'iroq bo'ldi?", user_id=LEADER)
            requests = env.api.requests[first:]
            assert len(requests) == 3
            assert "izohlarini tahlil" in requests[0]["system"] and "Vaucher" in requests[1]["system"]
            assert "remember_rule" not in tool_names(requests[2])  # rahbar qoida qo'sha olmaydi
            for request in requests:
                assert f"## {TITLE}" in request["system"] and RULE in request["system"]
        finally:
            await env.close()
    run(go())


def test_advice_and_auto_model_get_rules(tmp_path):
    async def go():
        env = await seeded(tmp_path)  # kunlik tavsiya
        try:
            await env.ctx.rules.add(RULE, OWNER)
            advisor = env.ctx.reports.advisor
            env.api.responses.append(advice_answer())
            assert await advisor.check(env.bot, local(WED, "20:30"))
            await advisor._task
            assert "OPERATORLARGA" in env.api.requests[-1]["system"] and RULE in env.api.requests[-1]["system"]
        finally:
            await env.close()
        env = await Env().start(tmp_path / "auto", [fakes.json_answer("simple"), fakes.simple_answer("Salom!")])
        try:  # ✨ Avto: model tanlovi va javob
            await env.ctx.rules.add(RULE, OWNER)
            await env.ctx.user_settings(OWNER)  # sozlamalar qatori bo'lsin
            await env.db.update_settings(OWNER, model="auto")
            await env.send_text("Salom")
            classify, reply = env.api.requests
            assert classify["max_tokens"] == 1024 and RULE in classify["system"] and RULE in reply["system"]
        finally:
            await env.close()
    run(go())


# --------------------------------------------------------------------------- egasi «eslab qol» deydi
def test_owner_remembers_and_deletes(tmp_path):
    async def go():
        env = await Env().start(tmp_path, [
            fakes.tool_answer("remember_rule", {"text": RULE}, before="Eslab qolaman."),
            fakes.simple_answer("Saqladim: endi hamma AI shunga amal qiladi."),
            fakes.simple_answer("Bu normal holat — ariza rasmi yuborishdan oldin olinadi."),
            fakes.simple_answer("Tushunarli."),
        ])
        try:
            await env.send_text("Eslab qol: vaucher arizasining rasmi «Ariza yuborish» bosilishidan oldin olinadi, bu normal")
            first, second = env.api.requests
            assert "remember_rule" in tool_names(first) and "Ish qoidalari (faqat egasi bilan suhbatda)" in first["system"]
            [rule] = await env.ctx.rules.active()
            assert (rule.text, rule.created_by) == (RULE, OWNER)
            saved = next(m for m in env.session.of("SendMessage") if m.text and m.text.startswith("📌 <b>Qoida saqlandi</b>"))
            assert RULE in saved.text
            assert [b.callback_data for row in saved.reply_markup.inline_keyboard for b in row] == [f"rule:del:{rule.id}"]
            result = second["messages"][-1]["content"][0]
            assert result["type"] == "tool_result" and not result.get("is_error") and '"saved": true' in result["content"]

            await env.send_text("Vaucher rasmida «Ariza yuborish» bosilmagan — bu xatomi?")
            assert f"## {TITLE}" in env.api.requests[2]["system"] and f"1. {RULE}" in env.api.requests[2]["system"]
            await env.press(f"rule:del:{rule.id}")
            assert env.last_edit().text.startswith("🗑 <b>Qoida o'chirildi</b>")
            assert await env.ctx.rules.active() == []
            await env.send_text("Yana bir savol")
            assert RULE not in env.api.requests[3]["system"] and TITLE not in env.api.requests[3]["system"]
        finally:
            await env.close()
    run(go())


def test_only_owner_in_private_chat_can_add(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            # egasi so'ramagan — AI o'zi qo'shmoqchi bo'lsa ham saqlanmaydi
            env.api.responses += [fakes.tool_answer("remember_rule", {"text": "Lidlarga 20:00 dan keyin qo'ng'iroq qilinmaydi"}),
                                  fakes.simple_answer("Mayli.")]
            await env.send_text("Lidlarga 20:00 dan keyin qo'ng'iroq qilinmaydi")
            result = env.api.requests[-1]["messages"][-1]["content"][0]
            assert result.get("is_error") and "so'ramadi" in result["content"]
            # parol bilan kirgan a'zo: vosita berilmaydi, chaqirsa ham — rad
            await env.db.add_member(GUEST, "Ali", None)
            env.api.responses += [fakes.tool_answer("remember_rule", {"text": "Hamma lid — keladi"}), fakes.simple_answer("ok")]
            await env.send_text("Eslab qol: hamma lid keladi deb hisobla", user_id=GUEST)
            member_first = env.api.requests[-2]
            assert "remember_rule" not in tool_names(member_first)
            result = env.api.requests[-1]["messages"][-1]["content"][0]
            assert result.get("is_error") and "faqat bot egasi" in result["content"]
            # rahbar
            await reports.store.add_person("leader", username=None, user_id=LEADER, name="Dilshod aka")
            env.api.responses.append(fakes.simple_answer("Men faqat hisobot bo'yicha javob beraman."))
            await env.send_text("Eslab qol: Malikaning lidlarini sanama", user_id=LEADER)
            assert "remember_rule" not in tool_names(env.api.requests[-1])
            # guruh xabarlari — AI suhbatiga umuman bormaydi
            before = len(env.api.requests)
            g = await setup_groups(env)
            await g.post("Eslab qol: hamma lidni 👍 deb hisobla", ts(WED, "10:00"))
            await say(env, LEADERS, person(MALIKA, "Malika", "malika_op"), "Yodda tut: Malikaning lidlari sanalmasin",
                      ts(WED, "10:05"))
            assert len(env.api.requests) == before
            assert await env.ctx.rules.active() == []
            # /qoidalar va o'chirish tugmasi ham faqat egasiga
            rule, _ = await env.ctx.rules.add(RULE, OWNER)
            await env.send_text("/qoidalar", user_id=GUEST)
            assert env.session.of("SendMessage")[-1].text == "Bu buyruq faqat bot egasi uchun."
            await env.press(f"rule:ls:{rule.id}", user_id=GUEST)
            assert env.session.of("AnswerCallbackQuery")[-1].text == "⛔ Ruxsat yo'q"
            assert [r.id for r in await env.ctx.rules.active()] == [rule.id]
        finally:
            await env.close()
    run(go())


def test_limit_command_and_mini_app(tmp_path):
    async def go():
        env = await Env().start(tmp_path, [fakes.tool_answer("remember_rule", {"text": "z" * 100}),
                                           fakes.simple_answer("Qoidalar to'lib qolgan.")])
        try:
            await env.send_text("/qoidalar")
            assert "Hali qoida yo'q" in env.session.of("SendMessage")[-1].text
            ids = [(await env.ctx.rules.add(f"{n}. " + "q" * 487, OWNER))[0].id for n in range(6)]
            await env.send_text("Eslab qol: yana bitta qoida")  # 3000 belgidan oshadi — bot o'zi aytadi
            assert any(t.startswith("⚠️ Qoida saqlanmadi: Qoidalar jami 3000 belgidan oshib ketadi") for t in texts(env))
            result = env.api.requests[-1]["messages"][-1]["content"][0]
            assert result.get("is_error") and len(await env.ctx.rules.active()) == 6

            await env.send_text("/qoidalar")
            message = env.session.of("SendMessage")[-1]
            assert message.text.startswith("📌 <b>Ish qoidalari</b> — 6 ta · 2940/3000 belgi")
            data = [b.callback_data for row in message.reply_markup.inline_keyboard for b in row]
            assert data == [f"rule:ls:{i}" for i in ids]
            await env.press(f"rule:ls:{ids[0]}")
            assert env.last_edit().text.startswith("📌 <b>Ish qoidalari</b> — 5 ta")
        finally:
            await env.close()

        app = await App().start(tmp_path / "web")
        try:
            rule, _ = await app.env.ctx.rules.add(RULE, OWNER)
            admin = await app.get("/api/admin")
            assert admin["rules"]["items"][0]["text"] == RULE and admin["rules"]["total"] == len(RULE)
            assert admin["rules"]["limit"] == RULES_LIMIT
            await app.env.db.add_member(GUEST, "Ali", None)
            await app.get("/api/admin", user_id=GUEST, status=403)
            await app.post(f"/api/admin/rules/{rule.id}", user_id=GUEST, status=403, method="DELETE")
            assert (await app.post(f"/api/admin/rules/{rule.id}", method="DELETE")) == {"ok": True}
            await app.post(f"/api/admin/rules/{rule.id}", method="DELETE", status=404)
            assert (await app.get("/api/admin"))["rules"]["items"] == []
        finally:
            await app.close()
    run(go())


# --------------------------------------------------------------------------- bo'sh javob («✂️ … davom et»)
def test_empty_cut_answer_is_rewritten_with_less_thinking(tmp_path):
    async def go():
        env = await Env().start(tmp_path, [cut_answer(), fakes.simple_answer("Mana javob: uch narsani yaxshilash mumkin.")])
        try:
            await env.ctx.user_settings(OWNER)
            await env.db.update_settings(OWNER, effort="max")
            await env.send_text("Seni qaysi tomondan takomillashtirishim kerak? Prompt yozib ber")
            first, second = env.api.requests
            assert first["max_tokens"] == DEEP_MAX_TOKENS["max"] == 96000 and first["output_config"] == {"effort": "max"}
            assert second["output_config"] == {"effort": "medium"} and "javob chegarasini to'ldirib yubordi" in second["system"]
            final = env.last_edit().text
            assert "Mana javob: uch narsani yaxshilash mumkin." in final
            assert "effort max) — javob effort medium bilan qayta yozildi" in final and "davom et" not in final
            history = await env.db.history(OWNER, (await env.ctx.user_settings(OWNER)).conv_id, 0)
            assert history[-1].content == [{"type": "text", "text": "Mana javob: uch narsani yaxshilash mumkin."}]  # bo'sh emas
        finally:
            await env.close()
        env = await Env().start(tmp_path / "low", [cut_answer()])
        try:  # effort low — qayta urinish yo'q; «davom et» o'rniga tushunarli ogohlantirish
            await env.ctx.user_settings(OWNER)
            await env.db.update_settings(OWNER, effort="low")
            await env.send_text("Uzun savol")
            assert len(env.api.requests) == 1 and env.api.requests[0]["max_tokens"] == 32000
            final = env.last_edit().text
            assert "Javob chegaraga sig'madi" in final and "davom et" not in final
        finally:
            await env.close()
    run(go())


def test_deep_effort_budget():
    claude = ClaudeService(api_key="x", max_tokens=32000, web_search_tool="web_search_20250305", web_search_max_uses=5,
                           cache_ttl="5m")
    budget = {e: claude.build_params(model="claude-opus-5-5", system="s", messages=[], effort=e, web_search=False)["max_tokens"]
              for e in (None, "low", "medium", "high", "max")}
    assert budget == {None: 32000, "low": 32000, "medium": 32000, "high": 64000, "max": 96000}
    big = ClaudeService(api_key="x", max_tokens=128000, web_search_tool="web_search_20250305", web_search_max_uses=5,
                        cache_ttl="5m")
    assert big.build_params(model="m", system="s", messages=[], effort="high", web_search=False)["max_tokens"] == 128000
    assert json.dumps(DEEP_MAX_TOKENS) == '{"high": 64000, "max": 96000}'


def test_mini_app_rules_screen(tmp_path):
    from test_fix_miniapp import chromium, settled

    async def go():
        app = await App().start(tmp_path)
        try:
            rule, _ = await app.env.ctx.rules.add(RULE, OWNER)
            async with chromium() as open_page:
                page, base = await open_page(app, width=360)
                await page.goto(base + "#admin")
                await settled(page)
                screen = await page.evaluate("document.querySelector('#screen').textContent")
                assert f"Ish qoidalari · 1 ta · {len(RULE)}/{RULES_LIMIT} belgi" in screen and RULE in screen
                assert "eslab qol" in screen
                await page.click(f"[data-action=open-rule][data-id='{rule.id}']")
                await page.wait_for_selector(".sheet [data-action=delete-rule]")
                assert RULE in await page.evaluate("document.querySelector('.sheet').textContent")
                async with page.expect_response(lambda r: f"/api/admin/rules/{rule.id}" in r.url):
                    await page.click(".sheet [data-action=delete-rule]")
                await page.wait_for_function("document.querySelector('#toast').textContent === 'Qoida o\\'chirildi'")
                await page.wait_for_function("document.querySelector('#screen').textContent.includes('Hali qoida yo')")
            assert await app.env.ctx.rules.active() == []
        finally:
            await app.close()
    run(go())
