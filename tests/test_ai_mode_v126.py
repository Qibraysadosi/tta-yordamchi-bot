"""v1.26 — egasi qaysi AI javob berishini o'zi tanlaydi: «/ai_kalit openai» (yoki gemini) — shu kalit ishlaydi, asosiy
Claude umuman chaqirilmaydi (pul tugaganda qayta-qayta tekshirilmaydi, xabarlar kelmaydi); «/ai_kalit claude» —
standart tartibga qaytish. Tanlov qayta ishga tushganda saqlanadi; chat tugmalari va Mini App ham shuni qiladi."""
import pytest

import fakes
from bot import aikeys
from bot.claude import ClaudeError
from test_aikeys_v122 import texts
from test_failover_v122 import CREDIT, OPENAI_KEY, start, turn
from test_flow import run
from test_webapp import App


def buttons(message) -> list[str]:
    return [b.callback_data for row in message.reply_markup.inline_keyboard for b in row]


def test_openai_mode_never_calls_claude(tmp_path):
    async def go():
        env = await start(tmp_path, [fakes.simple_answer("Claude javobi")], openai=[
            fakes.oa_answer("OpenAI: 1", model="gpt-6.2-astra"), fakes.oa_answer("OpenAI: 2", model="gpt-6.2-astra")])
        try:
            await env.send_text("/ai_kalit")
            status = env.session.of("SendMessage")[-1]
            assert "ak:use:openai" in buttons(status) and "ak:use:claude" not in buttons(status)
            assert "/ai_kalit openai — faqat shu AI javob bersin" in status.text

            await env.send_text("/ai_kalit openai")
            answer = texts(env)[-1]
            assert "Endi savollarga, hisobot va tahlillarga <b>OpenAI …OPEN</b> javob beradi" in answer
            assert "🎛 Rejim" in answer and "1. <b>OpenAI …OPEN</b> ⭐️" in answer
            assert "Claude (asosiy)</b> — ⏸ siz o'chirgansiz" in answer and OPENAI_KEY not in answer
            chain = env.claude.chain
            assert chain.main_disabled and await env.db.get_config(aikeys.CONFIG_MAIN_OFF) == "1"
            assert await env.db.get_config(aikeys.CONFIG_PREFER) == chain.backups[0].id

            first = await turn(env, "Salom")
            assert first.text == "OpenAI: 1" and first.provider == "OpenAI …OPEN"
            second = await turn(env, "Yana")
            assert second.text == "OpenAI: 2"
            assert env.api.requests == []  # asosiy Claude'ga bitta ham so'rov ketmadi
            assert env.notes == []  # «zaxiraga o'tildi» kabi xabarlar ham yo'q — egasi o'zi tanlagan

            # OpenAI ham ishlamasa — Claude baribir sinalmaydi; ogohlantirishda qaytish yo'li
            env.openai.responses.append(fakes.oa_error(429, "You exceeded your current quota", code="insufficient_quota",
                                                        etype="insufficient_quota"))
            with pytest.raises(ClaudeError):
                await turn(env, "Uchinchi")
            assert env.api.requests == []
            assert env.notes and "/ai_kalit claude" in env.notes[-1] and "• Claude" not in env.notes[-1]
        finally:
            await env.close()
    run(go())


def test_back_to_claude_and_restore_after_restart(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT, fakes.simple_answer("Claude qaytdi")], openai=[
            fakes.oa_answer("Zaxira javobi", model="gpt-6.2-astra")])
        try:
            await env.send_text("/ai_kalit openai")
            chain = env.claude.chain
            chosen = chain.backups[0].id
            # qayta ishga tushish: tanlov va Claude o'chirilgani tiklanadi
            chain.set_prefer(None)
            await aikeys.restore_prefer(env.ctx)
            assert chain.prefer == chosen and chain.main_disabled

            await env.send_text("/ai_kalit claude")
            answer = texts(env)[-1]
            assert "Endi yana <b>Claude (asosiy)</b> javob beradi" in answer and "ak:use:openai" in buttons(
                env.session.of("SendMessage")[-1])
            assert chain.prefer is None and not chain.main_disabled
            assert await env.db.get_config(aikeys.CONFIG_MAIN_OFF) is None
            # Claude'da hali pul yo'q — standart tartib: zaxira javob beradi
            assert (await turn(env, "Salom")).text == "Zaxira javobi"
            chain.main.down_until = 0.0  # pul to'ldirildi
            assert (await turn(env, "Yana")).text == "Claude qaytdi"

            # «birinchi» (/ai_kalit asosiy 2) — Claude zaxirada qoladi, o'chirilmaydi
            await env.send_text("/ai_kalit openai")
            await env.send_text("/ai_kalit asosiy 1")
            assert not chain.main_disabled and await env.db.get_config(aikeys.CONFIG_MAIN_OFF) is None
        finally:
            await env.close()
    run(go())


def test_mode_buttons_and_missing_kind(tmp_path):
    async def go():
        env = await start(tmp_path, openai=[])
        try:
            await env.send_text("/ai_kalit gemini")
            assert "Gemini kaliti yo'q" in texts(env)[-1] and not env.claude.chain.main_disabled
            await env.send_text("/ai_kalit")
            await env.press("ak:use:openai")
            edited = env.last_edit()
            assert "OpenAI …OPEN</b> javob beradi" in edited.text and "ak:use:claude" in buttons(edited)
            await env.press("ak:use:claude")
            edited = env.last_edit()
            assert "Endi yana <b>Claude (asosiy)</b>" in edited.text and "ak:use:openai" in buttons(edited)
        finally:
            await env.close()
    run(go())


def test_miniapp_use_endpoint(tmp_path):
    async def go():
        app = await App().start(tmp_path)
        env = app.env
        try:
            env.claude.add_backup("openai", OPENAI_KEY)
            key_id = env.claude.chain.backups[0].id
            on = await app.post("/api/admin/ai/use", {"id": key_id})
            assert on["ok"] and on["main_off"] and on["providers"][0]["id"] == key_id
            main = next(p for p in on["providers"] if p["main"])
            assert main["off"] and "OpenAI …OPEN" in on["message"] and "<" not in on["message"]
            back = await app.post("/api/admin/ai/use", {"id": ""})
            assert not back["main_off"] and back["providers"][0]["main"] and not back["providers"][0]["off"]
            await app.post("/api/admin/ai/use", {"id": "2"}, status=404)  # tartib raqami — faqat chatda
            await app.post("/api/admin/ai/use", {"id": "openai-yoq000"}, status=404)
        finally:
            await app.close()
    run(go())


def test_miniapp_screen_switches_mode():
    """Brauzer: Admin → AI kalitlari — «Faqat shu ishlasin» → banner va «Claude'ga qaytish»."""
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "bot/miniapp/app.js").read_text(encoding="utf-8")
    assert "api/admin/ai/use" in script and "'ai-use'" in script


def test_miniapp_mode_in_browser(tmp_path):
    from test_fix_miniapp import chromium, go_hash, settled

    async def go():
        app = await App().start(tmp_path)
        try:
            app.env.claude.add_backup("openai", OPENAI_KEY)
            async with chromium() as open_page:
                page, base = await open_page(app)
                await page.goto(base)
                await settled(page)
                await go_hash(page, "#admin/ai")
                await page.click("[data-action='ai-open'][data-id='" + app.env.claude.chain.backups[0].id + "']")
                await page.click("[data-action='ai-use']")
                await page.wait_for_selector("button[data-action='ai-use'][data-id='']")
                text = await page.inner_text("#screen")
                assert "Savollarga OpenAI" in text and "asosiy Claude ishlatilmaydi" in text and "o'chirilgan" in text
                assert app.env.claude.chain.main_disabled
                await page.click("button[data-action='ai-use'][data-id='']")
                await page.wait_for_function("!document.querySelector(\"button[data-action='ai-use'][data-id='']\")")
                assert not app.env.claude.chain.main_disabled
        finally:
            await app.close()
    run(go())
