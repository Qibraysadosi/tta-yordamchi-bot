"""v1.22 — zaxira AI: asosiy Claude kaliti ishlamasa bot zaxira Claude kaliti, OpenAI yoki Gemini bilan ishlab ketadi.

Kalitlar navbati (bot/providers.py), ClaudeService'ning yo'naltirishi (bot/claude.py), xarajat yozuvi va chatdagi
ko'rinish. Xizmatlar soxta (tests/fakes.py): haqiqiy API'ga so'rov ketmaydi."""
import asyncio

import httpx2
import pytest

import fakes
from bot.claude import ClaudeError, ClaudeService
from bot.config import load_settings
from bot.db import Database
from bot.models import Usage, cost_usd
from bot.providers import Failed, Failure, Provider, ProviderChain, tag_title
from test_flow import OWNER, Env, run

OPENAI_KEY = "sk-proj-" + "a" * 36 + "OPEN"
GEMINI_KEY = "AIzaSy" + "B" * 29 + "GEMI"
CLAUDE2_KEY = "sk-ant-api03-" + "c" * 40 + "SECO"
CREDIT = (400, {"type": "error", "error": {"type": "invalid_request_error", "message":
          "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing."}})
OVERLOADED = (529, {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
BAD_KEY = (401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})
TOO_LONG = (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "prompt is too long: 1200000 tokens"}})
TOOL = {"name": "sinov", "description": "Sinov vositasi",
        "input_schema": {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


async def no_sleep(seconds):
    return None


class Quiet:
    def __init__(self):
        self.texts, self.models, self.cost = [], [], 0.0

    async def on_message_start(self, model, usage):
        self.models.append(model)
        self.usage = usage

    async def on_thinking(self): ...
    async def on_search(self, query): ...
    async def on_tool(self, status): ...

    async def on_text(self, text):
        self.texts.append(text)

    async def on_iteration_done(self, cost):
        self.cost += cost


async def start(tmp_path, responses=None, *, openai=None, gemini=None, claude2=None, **over):
    """Env + zaxira kalitlar (soxta xizmatlar bilan), boshqariladigan soat va egasiga xabarlar ro'yxati."""
    env = await Env().start(tmp_path, responses, **over)
    env.ctx.env_file = tmp_path / ".env"
    env.clock = Clock()
    env.claude.chain.clock = env.clock
    env.notes = []

    async def notify(text):
        env.notes.append(text)

    env.claude.chain.notify = notify
    if claude2 is not None:
        env.api2 = fakes.FakeAnthropic(claude2)
        env.claude.transports["claude"] = httpx2.MockTransport(env.api2.handler)
        env.claude.add_backup("claude", CLAUDE2_KEY)
    for kind, key, responses_ in (("openai", OPENAI_KEY, openai), ("gemini", GEMINI_KEY, gemini)):
        if responses_ is not None:
            api = fakes.FakeHTTP(responses_)
            setattr(env, kind, api)
            env.claude.transports[kind] = api.transport
            env.claude.add_backup(kind, key).client._sleep = no_sleep
    return env


async def turn(env, text="Salom", **options):
    listener = options.pop("listener", None) or Quiet()
    options.setdefault("model", "claude-opus-5-5")
    return await env.claude.run_turn(
        system="Tizim", messages=[{"role": "user", "content": text}], effort=options.pop("effort", None),
        web_search=options.pop("web_search", False), listener=listener, **options)


# ----------------------------------------------------------------------------- navbat qoidalari
def chain_of(*kinds, clock=None):
    providers = [Provider("claude", "sk-ant-main-key-0000MAIN", None, main=True)]
    providers += [Provider(kind, f"{kind}-key-000000000000{kind[:4].upper()}", None) for kind in kinds]
    return ProviderChain(providers, retry_seconds=1800, clock=clock or Clock())


def failing(plan, seen=None):
    """call: plan[kalit turi] — Failure (xato) yoki qiymat (javob)."""
    async def call(provider):
        if seen is not None:
            seen.append(provider.kind)
        outcome = plan[provider.kind]
        if isinstance(outcome, Failure):
            raise Failed(outcome)
        return outcome
    return call


def test_chain_order_titles_and_tags():
    chain = chain_of("gemini", "openai", "claude")
    assert [p.title for p in chain.order()] == [
        "Claude (asosiy)", "Claude (zaxira …CLAU)", "OpenAI …OPEN", "Gemini …GEMI"]
    main, second, openai, gemini = chain.order()
    assert main.id == "main" and main.tag == "" and openai.tag == "openai:OPEN" and second.tag == "claude:CLAU"
    assert openai.id.startswith("openai-") and "key" not in openai.id
    assert tag_title("") == "Claude (asosiy)" and tag_title("openai:OPEN") == "OpenAI …OPEN"
    assert tag_title("claude:CLAU") == "Claude (zaxira) …CLAU"
    chain.set_prefer(gemini.id)
    assert chain.order()[0] is gemini and chain.order()[1] is main
    chain.set_prefer("main")
    assert chain.prefer is None and chain.order()[0] is main
    assert chain.remove("main") is None and chain.remove(openai.id) is openai and len(chain.providers) == 3


def test_chain_fails_over_and_rests_the_broken_key():
    async def go():
        clock = Clock()
        chain = chain_of("openai", clock=clock)
        notes = []

        async def notify(text):
            notes.append(text)

        chain.notify = notify
        seen = []
        plan = {"claude": Failure("credits", "💳 API kredit tugadi."), "openai": "javob"}
        provider, result = await chain.run(failing(plan, seen))
        assert (provider.kind, result, seen) == ("openai", "javob", ["claude", "openai"])
        assert len(notes) == 1 and "Zaxira AI ishga tushdi" in notes[0] and "OpenAI …OPEN" in notes[0]
        assert "kredit tugagan" in notes[0] and "30 daqiqada" in notes[0]
        seen.clear()
        await chain.run(failing(plan, seen))
        assert seen == ["openai"] and len(notes) == 1  # asosiy kalit dam olmoqda — so'ralmaydi, xabar takrorlanmaydi
        row = chain.snapshot()[0]
        assert row["down"] and row["reason"] == "kredit tugagan" and row["retry_in"] == 1800
        clock.now += 1801  # muddat o'tdi: asosiy kalit qayta sinaladi, hali ham ishlamaydi
        seen.clear()
        await chain.run(failing(plan, seen))
        assert seen == ["claude", "openai"] and len(notes) == 1
        clock.now += 1801  # kredit to'ldirildi
        plan["claude"] = "claude javobi"
        seen.clear()
        provider, result = await chain.run(failing(plan, seen))
        assert provider.main and seen == ["claude"]
        assert len(notes) == 2 and notes[1] == "✅ <b>Claude (asosiy)</b> yana ishlayapti — bot unga qaytdi."
        assert not chain.snapshot()[0]["down"]
    run(go())


def test_chain_transient_failures_are_quiet_and_short():
    async def go():
        clock = Clock()
        chain = chain_of("openai", clock=clock)
        notes = []

        async def notify(text):
            notes.append(text)

        chain.notify = notify
        plan = {"claude": Failure("rate", "⏳ Limit", retry_after=20), "openai": "javob"}
        await chain.run(failing(plan))
        assert notes == [] and chain.snapshot()[0]["retry_in"] == 20  # vaqtinchalik — egasi bezovta qilinmaydi
        clock.now += 21
        plan["claude"] = Failure("busy", "🛠 Band")
        await chain.run(failing(plan))
        assert chain.snapshot()[0]["retry_in"] == 60
        clock.now += 61
        plan["claude"] = Failure("denied", "🚫 Ruxsat yo'q")
        seen = []
        await chain.run(failing(plan, seen))
        await chain.run(failing(plan, seen))
        assert seen == ["claude", "openai"] * 2 and not chain.snapshot()[0]["down"]  # faqat shu so'rov o'tkazildi
        # Zaxira xizmatda «ruxsat yo'q» — odatda hudud yoki tarif cheklovi: har savolda qayta so'ralmaydi
        blocked = chain_of("openai", "gemini", clock=clock)
        plan = {"claude": Failure("busy", "🛠 Band"), "openai": Failure("denied", "🚫 Hudud qo'llab-quvvatlanmaydi"), "gemini": "g"}
        await blocked.run(failing(plan))
        rows = blocked.snapshot()
        assert rows[1]["down"] and rows[1]["retry_in"] == 600 and rows[1]["reason"] == "bu kalitga ruxsat berilmagan"
    run(go())


def test_chain_request_errors_do_not_fail_over():
    async def go():
        chain = chain_of("openai")
        seen = []
        bad = Failure("request", "📚 Suhbat model chegarasidan uzun bo'lib ketdi. /new bosing.", stop=True)
        with pytest.raises(Failed) as err:
            await chain.run(failing({"claude": bad, "openai": "javob"}, seen))
        assert err.value.failure is bad and seen == ["claude"]
        row = chain.snapshot()[0]
        assert not row["down"] and row["fails"] == 0 and row["last_error"] == ""  # kalit aybdor emas
    run(go())


def test_chain_all_failed_summary_and_alert():
    async def go():
        clock = Clock()
        chain = chain_of("openai", "gemini", clock=clock)
        notes = []

        async def notify(text):
            notes.append(text)

        chain.notify = notify
        plan = {"claude": Failure("credits", "💳 API kredit tugadi. Oylik kredit yangilanishini kuting."),
                "openai": Failure("auth", "🔑 OpenAI …OPEN: kalit noto'g'ri yoki bekor qilingan."),
                "gemini": Failure("limit", "💸 Gemini …GEMI: kunlik yoki oylik limit tugagan.")}
        with pytest.raises(Failed) as err:
            await chain.run(failing(plan))
        failure = err.value.failure
        assert failure.message == (
            "💳 API kredit tugadi. Oylik kredit yangilanishini kuting.\n\n🔁 Zaxira AI ham javob bermadi:\n"
            "• OpenAI …OPEN — kalit noto'g'ri yoki bekor qilingan\n• Gemini …GEMI — xarajat limitiga yetilgan")
        assert failure.kind == "credits" and failure.retryable is False
        assert len(notes) == 1 and "AI kalitlari ishlamayapti" in notes[0] and "• Claude (asosiy) — kredit tugagan" in notes[0]
        seen = []
        with pytest.raises(Failed) as again:  # hammasi dam olmoqda — baribir sinab ko'riladi, xabar takrorlanmaydi
            await chain.run(failing(plan, seen))
        assert seen == ["claude", "openai", "gemini"] and len(notes) == 1
        assert again.value.failure.message == failure.message
        # Biri vaqtinchalik sabab bilan yiqilsa — qayta urinsa bo'ladi, egasiga xabar yo'q
        chain.reset()
        clock.now += 7 * 3600
        plan["gemini"] = Failure("busy", "🛠 Gemini serverlari band.")
        with pytest.raises(Failed) as mixed:
            await chain.run(failing(plan))
        assert mixed.value.failure.retryable is True and len(notes) == 1
    run(go())


def test_chain_single_key_keeps_its_own_error_and_hints_backup():
    async def go():
        chain = chain_of()
        notes = []

        async def notify(text):
            notes.append(text)

        chain.notify = notify
        credits = Failure("credits", "💳 API kredit tugadi.")
        with pytest.raises(Failed) as err:
            await chain.run(failing({"claude": credits}))
        assert err.value.failure is credits
        assert len(notes) == 1 and "/ai_kalit orqali zaxira kalit qo'shing" in notes[0]
    run(go())


def test_chain_only_and_first():
    async def go():
        chain = chain_of("openai", "gemini")
        main, openai, gemini = chain.order()
        seen = []
        ok = {"claude": "c", "openai": "o", "gemini": "g"}
        provider, _ = await chain.run(failing(ok, seen), first=gemini.id)
        assert provider is gemini and seen == ["gemini"]  # javobning oldingi qadamini bergan kalit — birinchi
        openai.down_until, openai.down_kind = chain.clock() + 500, "auth"
        seen.clear()
        provider, _ = await chain.run(failing(ok, seen), only=openai.id)
        assert provider is openai and seen == ["openai"] and openai.down_until == 0  # sinov: dam olayotgan bo'lsa ham
        with pytest.raises(Failed) as err:
            await chain.run(failing({"gemini": Failure("auth", "🔑 xato")}, seen), only=gemini.id)
        assert err.value.failure.kind == "auth" and seen[-1] == "gemini"
        with pytest.raises(Failed):
            await chain.run(failing(ok), only="yoq-kalit")
    run(go())


# ----------------------------------------------------------------------------- ClaudeService: javob zaxiradan
def test_credit_error_answer_comes_from_openai(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT], openai=[
            fakes.oa_sse(fakes.oa_response([fakes.oa_text("Salom, men zaxiraman.")], model="gpt-6.2-astra",
                                           input_tokens=1000, output_tokens=200), ["Salom, ", "men zaxiraman."]),
            fakes.oa_answer("Ikkinchi javob", model="gpt-6.2-astra"),
        ])
        try:
            listener = Quiet()
            result = await turn(env, listener=listener)
            assert result.text == "Salom, men zaxiraman." and result.stop_reason == "end_turn"
            assert result.model == "claude-opus-5-5" and result.served == "gpt-6.2-astra"
            assert result.provider == "OpenAI …OPEN" and result.backup
            assert isinstance(result.numbers, Usage) and result.numbers.model == "gpt-6.2-astra"
            assert result.numbers.provider == "openai:OPEN" and result.numbers["input"] == 1000
            assert result.cost == pytest.approx((1000 * 8 + 200 * 40) / 1e6) == listener.cost
            assert listener.models == ["gpt-6.2-astra"] and listener.texts[-1] == "Salom, men zaxiraman."
            request = env.openai.requests[0]
            assert request["model"] == "gpt-6.2-astra" and request["instructions"] == "Tizim"
            assert request["input"] == [{"role": "user", "content": "Salom"}] and request["max_output_tokens"] == 32000
            assert len(env.notes) == 1 and "Zaxira AI ishga tushdi" in env.notes[0]
            # Keyingi savol: asosiy kalit dam olmoqda — Anthropic'ga so'rov ketmaydi
            again = await turn(env, "Yana")
            assert again.text == "Ikkinchi javob" and len(env.api.requests) == 1 and len(env.openai.requests) == 2
        finally:
            await env.close()
    run(go())


def test_main_recovers_after_cooldown(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT, fakes.simple_answer("Men Claude")], openai=[fakes.oa_answer("Zaxira")])
        try:
            assert (await turn(env)).backup
            env.clock.now += 30 * 60 + 1
            back = await turn(env)
            assert back.text == "Men Claude" and not back.backup and back.provider == "" and back.served == "claude-opus-5-5"
            assert back.numbers.provider == "" and back.numbers.model == "claude-opus-5-5"
            assert len(env.notes) == 2 and "yana ishlayapti" in env.notes[1]
        finally:
            await env.close()
    run(go())


def test_backup_claude_key_keeps_the_same_model(tmp_path):
    async def go():
        env = await start(tmp_path, [BAD_KEY], claude2=[fakes.simple_answer("Ikkinchi akkaunt")], openai=[])
        try:
            result = await turn(env)
            assert result.text == "Ikkinchi akkaunt" and result.served == "claude-opus-5-5"
            assert result.provider == "Claude (zaxira …SECO)" and result.numbers.provider == "claude:SECO"
            assert env.api2.requests[0]["model"] == "claude-opus-5-5" and env.openai.requests == []
            assert "kalit noto'g'ri yoki bekor qilingan" in env.notes[0]
        finally:
            await env.close()
    run(go())


def test_tier_follows_the_requested_claude_model(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT], openai=[fakes.oa_answer("1", model="gpt-5.6-luna"),
                                                        fakes.oa_answer("2", model="gpt-6.2-sol")],
                          gemini=[])
        try:
            await turn(env, model="claude-haiku-5-5")
            await turn(env, model="claude-sonnet-5-5", effort="max")
            assert [r["model"] for r in env.openai.requests] == ["gpt-5.6-luna", "gpt-6.2-sol"]
            assert env.openai.requests[1]["reasoning"] == {"effort": "high"} and env.openai.requests[1]["max_output_tokens"] == 96000
            assert "reasoning" not in env.openai.requests[0]
        finally:
            await env.close()
    run(go())


def test_openai_down_then_gemini(tmp_path):
    async def go():
        quota = fakes.oa_error(429, "You exceeded your current quota", code="insufficient_quota", etype="insufficient_quota")
        env = await start(tmp_path, [CREDIT], openai=[quota], gemini=[fakes.gm_answer("Gemini javobi", model="gemini-4-carbon")])
        try:
            result = await turn(env)
            assert result.text == "Gemini javobi" and result.provider == "Gemini …GEMI" and result.served == "gemini-4-carbon"
            assert result.numbers.provider == "gemini:GEMI"
            rows = {row["kind"]: row for row in env.claude.chain.snapshot()}
            assert rows["claude"]["down"] and rows["openai"]["down"] and not rows["gemini"]["down"]
            assert rows["openai"]["reason"] == "kredit tugagan"
        finally:
            await env.close()
    run(go())


def test_web_search_and_sources_on_backup(tmp_path):
    async def go():
        output = [fakes.oa_search("dollar kursi"), fakes.oa_text("Kurs 12 500.", [("https://cbu.uz/kurs", "Markaziy bank")])]
        env = await start(tmp_path, [CREDIT], openai=[(200, fakes.oa_response(output, model="gpt-6.2-astra"))])
        try:
            result = await turn(env, "Dollar kursi?", web_search=True)
            assert result.searches == 1 and result.sources == [("Markaziy bank", "https://cbu.uz/kurs")]
            tool = env.openai.requests[0]["tools"][0]
            assert tool["type"] == "web_search" and tool["user_location"] == {"type": "approximate", "city": "Tashkent",
                                                                               "timezone": "Asia/Tashkent"}
            assert result.cost == pytest.approx(cost_usd("gpt-6.2-astra", result.numbers)) and result.degraded == ()
        finally:
            await env.close()
    run(go())


def test_tool_loop_runs_on_backup(tmp_path):
    async def go():
        first = fakes.oa_response([fakes.oa_reasoning("R1"), fakes.oa_call("sinov", {"n": 7}, "call_7")], model="gpt-6.2-astra")
        env = await start(tmp_path, [CREDIT], openai=[(200, first), fakes.oa_answer("Natija: 49", model="gpt-6.2-astra")])
        try:
            calls = []

            async def runner(name, args):
                calls.append((name, args))
                return "49"

            result = await turn(env, "7 kvadrati?", tools=[TOOL], tool_runner=runner)
            assert calls == [("sinov", {"n": 7})] and result.tool_calls == 1 and result.text == "Natija: 49"
            second = env.openai.requests[1]["input"]
            assert second[1]["type"] == "reasoning" and second[1]["encrypted_content"] == "R1"
            assert second[2]["type"] == "function_call" and second[2]["call_id"] == "call_7"
            assert second[3] == {"type": "function_call_output", "call_id": "call_7", "output": "49"}
            assert result.numbers["input"] == 200 and len(env.api.requests) == 1  # ikkala qadam ham zaxirada
        finally:
            await env.close()
    run(go())


def test_mid_turn_failover_claude_to_gemini_and_back(tmp_path):
    """Claude vositani chaqirdi, keyingi qadamda band bo'ldi — Gemini davom ettirdi (Claude chaqiruvi unga tushunarli
    ko'rinishda ketadi); keyingi suhbatda Gemini boshlagan vosita qadamini Claude davom ettiradi."""
    async def go():
        env = await start(
            tmp_path,
            [fakes.tool_answer("sinov", {"n": 3}, before="Hisoblayman."), OVERLOADED],
            gemini=[fakes.gm_answer("Gemini: 9", model="gemini-4-carbon"),
                    (200, fakes.gm_response([fakes.gm_call("sinov", {"n": 4}, "fc-4", "SIG")], model="gemini-4-carbon"))],
        )
        try:
            async def runner(name, args):
                return str(args["n"] ** 2)

            listener = Quiet()
            result = await turn(env, "3 kvadrati?", tools=[TOOL], tool_runner=runner, listener=listener)
            assert result.text == "Hisoblayman.\n\nGemini: 9" and result.provider == "Gemini …GEMI"
            assert listener.texts[-1] == "Hisoblayman.\n\nGemini: 9"
            sent = env.gemini.requests[0]["contents"]
            assert sent[1]["parts"][0] == {"text": "Hisoblayman."}
            assert sent[1]["parts"][1]["functionCall"] == {"name": "sinov", "args": {"n": 3}}
            assert sent[2]["parts"] == [{"functionResponse": {"name": "sinov", "response": {"result": "9"}}}]
            # Narx: 1-qadam Claude (Opus), 2-qadam Gemini — har biri o'z narxida
            claude_part = (100 * 4 + 80 * 20) / 1e6
            gemini_part = (100 * 4 + 50 * 20) / 1e6
            assert result.cost == pytest.approx(claude_part + gemini_part)
            # Endi teskarisi: Gemini boshlaydi (Claude hali dam olmoqda), o'rtada Claude tuzaladi
            env.api.responses.append(fakes.simple_answer("Claude: 16"))
            env.claude.chain.get("main").down_until = 0  # sinov uchun: keyingi qadamgacha tuzaldi deb olamiz
            env.claude.chain.set_prefer(env.claude.chain.backups[0].id)
            env.gemini.responses.append(fakes.gm_error(503, "overloaded", "UNAVAILABLE"))
            env.gemini.responses += [fakes.gm_error(503, "overloaded", "UNAVAILABLE")] * 2
            result = await turn(env, "4 kvadrati?", tools=[TOOL], tool_runner=runner)
            assert result.text == "Claude: 16" and not result.backup
            messages = env.api.requests[-1]["messages"]
            assert messages[1] == {"role": "assistant", "content": [
                {"type": "tool_use", "id": "fc-4", "name": "sinov", "input": {"n": 4}}]}
            assert messages[2]["content"] == [{"type": "tool_result", "tool_use_id": "fc-4", "content": "16"}]
        finally:
            await env.close()
    run(go())


def test_paused_search_is_restarted_by_backup(tmp_path):
    """pause_turn: Claude javobni to'xtatib turgan edi, davomida ishlamay qoldi — zaxira AI javobni boshidan yozadi."""
    async def go():
        paused = (200, fakes.sse([fakes.msg_start(input_tokens=500), *fakes.text(0, ["Qidiryapman… "]),
                                  *fakes.search(1, "yangiliklar"), fakes.delta("pause_turn", 100, searches=1), fakes.STOP]))
        env = await start(tmp_path, [paused, CREDIT], openai=[fakes.oa_answer("To'liq javob zaxiradan", model="gpt-6.2-astra")])
        try:
            listener = Quiet()
            result = await turn(env, "Yangiliklar?", web_search=True, listener=listener)
            assert result.text == "To'liq javob zaxiradan" and result.backup
            assert "Qidiryapman" in listener.texts[0] and listener.texts[-1] == "To'liq javob zaxiradan"
            assert "" in listener.texts  # chala matn ekrandan olib tashlangan
            assert env.openai.requests[0]["input"] == [{"role": "user", "content": "Yangiliklar?"}]
            assert result.numbers["searches"] == 1 and result.cost > cost_usd("gpt-6.2-astra", {"input": 100, "output": 50})
        finally:
            await env.close()
    run(go())


def test_backup_stream_failure_rolls_back_partial_text(tmp_path):
    async def go():
        cut = fakes.gm_sse([{"candidates": [{"content": {"parts": [{"text": "Chala mat"}]}}]},
                            {"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT"}}])
        env = await start(tmp_path, [CREDIT, fakes.simple_answer("x")], gemini=[cut])
        try:
            env.claude.chain.set_prefer(env.claude.chain.backups[0].id)  # Gemini birinchi, Claude — zaxirada
            env.api.responses.pop(0)
            listener = Quiet()
            result = await turn(env, listener=listener)
            assert result.text == "x" and not result.backup
            assert listener.texts[0] == "Chala mat" and listener.texts[1] == "" and listener.texts[-1] == "x"
        finally:
            await env.close()
    run(go())


def test_request_errors_stay_with_claude(tmp_path):
    async def go():
        tool_err = (400, {"type": "error", "error": {"type": "invalid_request_error",
                    "message": "tools.0: web_search_20250305 is not supported for this model"}})
        env = await start(tmp_path, [TOO_LONG, tool_err], openai=[])
        try:
            with pytest.raises(ClaudeError) as err:
                await turn(env)
            assert "chegarasidan uzun" in err.value.user_message and err.value.kind == "request" and not err.value.retryable
            with pytest.raises(ClaudeError) as search:
                await turn(env, web_search=True)
            assert search.value.search_problem  # handler qidiruvsiz qayta uradi — zaxiraga o'tilmaydi
            assert env.openai.requests == [] and env.notes == []
            assert not env.claude.chain.snapshot()[0]["down"]
        finally:
            await env.close()
    run(go())


def test_all_keys_fail_message_and_spent(tmp_path):
    async def go():
        env = await start(
            tmp_path, [fakes.tool_answer("sinov", {"n": 2}), CREDIT],
            openai=[fakes.oa_error(401, "Incorrect API key provided: sk-proj-***", code="invalid_api_key")],
            gemini=[fakes.gm_error(503, "overloaded", "UNAVAILABLE")] * 3,
        )
        try:
            async def runner(name, args):
                return "4"

            with pytest.raises(ClaudeError) as err:
                await turn(env, tools=[TOOL], tool_runner=runner)
            exc = err.value
            assert exc.user_message.startswith("💳 API kredit tugadi.") and "🔁 Zaxira AI ham javob bermadi:" in exc.user_message
            assert "• OpenAI …OPEN — kalit noto'g'ri yoki bekor qilingan" in exc.user_message
            assert "• Gemini …GEMI — serverlari band" in exc.user_message and "sk-proj" not in exc.user_message
            assert exc.retryable and exc.kind == "credits"  # Gemini vaqtinchalik band — qayta urinsa bo'ladi
            # Birinchi (to'langan) qadam sarfi yo'qolmaydi: Claude nomiga yoziladi
            assert exc.cost == pytest.approx((100 * 4 + 80 * 20) / 1e6) and exc.numbers.provider == ""
            assert exc.numbers.model == "claude-opus-5-5"
        finally:
            await env.close()
    run(go())


def test_quick_calls_fail_over_too(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT], openai=[
            fakes.oa_answer("complex", model="gpt-5.6-luna", input_tokens=120, output_tokens=2),
            fakes.oa_answer('```json\n[{"id": 1, "ok": true}]\n```', model="gpt-5.6-luna"),
            fakes.oa_answer('["salom", "dunyo"]', model="gpt-6.2-sol"),
        ])
        try:
            level, numbers, cost = await env.claude.classify("claude-haiku-5-5", "Murakkab tahlil qil", False)
            assert level == "complex" and numbers.model == "gpt-5.6-luna" and numbers.provider == "openai:OPEN"
            assert cost == pytest.approx((120 * 0.20 + 2 * 1.20) / 1e6)
            request = env.openai.requests[0]
            assert request["reasoning"] == {"effort": "low"} and request["max_output_tokens"] == 2048 and "stream" not in request
            parsed, numbers, cost = await env.claude.complete_json("claude-haiku-5-5", "Faqat JSON", "ma'lumot", 800)
            assert parsed == [{"id": 1, "ok": True}] and numbers.provider == "openai:OPEN" and cost > 0
            assert env.openai.requests[1]["instructions"] == "Faqat JSON"
            items, numbers, _ = await env.claude.translate_items("claude-sonnet-5-5", "o'zbek", None, ["hello", "world"])
            assert items == ["salom", "dunyo"] and numbers.model == "gpt-6.2-sol"
            assert "reasoning" not in env.openai.requests[2] and env.openai.requests[2]["max_output_tokens"] == 16000
            assert len(env.api.requests) == 1  # asosiy kalit faqat bir marta so'raldi
        finally:
            await env.close()
    run(go())


def test_quick_calls_all_failed(tmp_path):
    async def go():
        env = await start(tmp_path, [OVERLOADED, OVERLOADED], openai=[fakes.oa_error(500, "boom", etype="server_error")] * 6)
        try:
            assert await env.claude.classify("claude-haiku-5-5", "x", False) == ("medium", {}, 0.0)
            env.clock.now += 300
            with pytest.raises(ClaudeError) as err:
                await env.claude.complete_json("claude-haiku-5-5", "Faqat JSON", "x")
            assert err.value.retryable and "serverlari hozir band" in err.value.user_message
        finally:
            await env.close()
    run(go())


def test_check_key(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            good = fakes.FakeHTTP([fakes.oa_answer("Salom", model="gpt-5.6-luna", input_tokens=20, output_tokens=3)])
            env.claude.transports["openai"] = good.transport
            check = await env.claude.check_key("openai", OPENAI_KEY, "claude-haiku-5-5")
            assert check.failure is None and check.numbers.provider == "openai:OPEN" and check.cost > 0
            assert good.requests[0]["model"] == "gpt-5.6-luna" and len(env.claude.chain.providers) == 1  # navbatga qo'shilmaydi
            bad = fakes.FakeHTTP([fakes.gm_error(400, "API key not valid.", "INVALID_ARGUMENT")])
            env.claude.transports["gemini"] = bad.transport
            check = await env.claude.check_key("gemini", GEMINI_KEY, "claude-haiku-5-5")
            assert check.failure.kind == "auth" and check.cost == 0
            second = fakes.FakeAnthropic([fakes.json_answer("Salom")])
            env.claude.transports["claude"] = httpx2.MockTransport(second.handler)
            check = await env.claude.check_key("claude", CLAUDE2_KEY, "claude-haiku-5-5")
            assert check.failure is None and second.requests[0]["thinking"] == {"type": "disabled"}
            assert second.requests[0]["max_tokens"] == 256 and check.numbers.provider == "claude:SECO"
        finally:
            await env.close()
    run(go())


def test_estimate_partial_knows_who_was_answering(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            claude = env.claude
            started = Usage({"input": 1000, "output": 1}, model="gpt-6.2-sol", provider="openai:OPEN")
            numbers, cost = claude.estimate_partial("claude-opus-5-5", started, "x" * 300)
            assert numbers.model == "gpt-6.2-sol" and numbers.provider == "openai:OPEN" and numbers["output"] == 100
            assert cost == pytest.approx((1000 * 2 + 100 * 10) / 1e6)
            numbers, cost = claude.estimate_partial("claude-opus-5-5", None, "x" * 300)
            assert numbers.model == "claude-opus-5-5" and numbers.provider == "" and cost == pytest.approx(100 * 20 / 1e6)
            raw = {"input_tokens": 500, "output_tokens": 1}
            numbers, _ = claude.estimate_partial("claude-opus-5-5", raw, "")
            assert numbers["input"] == 500 and numbers.model == "claude-opus-5-5"
        finally:
            await env.close()
    run(go())


def test_service_builds_backups_from_settings():
    service = ClaudeService(
        api_key="sk-ant-main", max_tokens=1000, web_search_tool="web_search_20250305", web_search_max_uses=3,
        cache_ttl="5m", backups=(("gemini", GEMINI_KEY), ("claude", CLAUDE2_KEY), ("openai", OPENAI_KEY)),
        openai_models=("a", "b", "c"), retry_minutes=5, backup_stream=False,
        base_urls={"openai": "https://proxy.example/v1"},
    )
    order = service.chain.order()
    assert [p.kind for p in order] == ["claude", "claude", "openai", "gemini"] and order[0].main
    assert service.client is order[0].client and service.chain.retry_seconds == 300
    openai = order[2].client
    assert openai.models == ("a", "b", "c") and openai.base == "https://proxy.example/v1" and openai.stream is False
    assert order[3].client.models == ("gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-4-carbon")
    asyncio.run(service.close())


# ----------------------------------------------------------------------------- xarajat va byudjet
def test_usage_log_keeps_model_and_key_of_the_answer(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT], openai=[fakes.oa_answer("Zaxira", model="gpt-6.2-astra", input_tokens=1000,
                                                                       output_tokens=500)])
        try:
            await env.db.log_usage(OWNER, "claude-opus-5-5", {"input": 100000, "output": 10000}, 0.60)  # asosiy kalit
            result = await turn(env)
            await env.db.log_usage(OWNER, "claude-opus-5-5", result.numbers, result.cost)  # chaqiruvchi eski usulda yozadi
            async with env.db._conn.execute("SELECT model, provider, cost FROM usage_log ORDER BY id") as cur:
                rows = [tuple(row) for row in await cur.fetchall()]
            assert rows == [("claude-opus-5-5", "", 0.6), ("gpt-6.2-astra", "openai:OPEN", 0.028)]
            assert (await env.db.spend_all())[0] == pytest.approx(0.628)
            assert await env.db.spend_all(backup=False) == (0.6, 1)  # oylik kredit — faqat asosiy kalit
            assert await env.db.spend_all(backup=True) == (0.028, 1)
            assert await env.db.spend_by_provider() == {"": (0.6, 1), "openai:OPEN": (0.028, 1)}
            by_model = dict((model, cost) for model, cost, _ in await env.db.spend_by_model(None, env.ctx.now().replace(year=2000)))
            assert by_model == {"claude-opus-5-5": 0.6, "gpt-6.2-astra": 0.028}
        finally:
            await env.close()
    run(go())


def test_old_database_gets_provider_column(tmp_path):
    async def go():
        import aiosqlite
        path = tmp_path / "old.db"
        async with aiosqlite.connect(path) as conn:  # v1.21 dagi jadval: provider ustuni yo'q
            await conn.execute(
                "CREATE TABLE usage_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, model TEXT NOT NULL,"
                " input INTEGER NOT NULL DEFAULT 0, output INTEGER NOT NULL DEFAULT 0, thinking INTEGER NOT NULL DEFAULT 0,"
                " cache_write INTEGER NOT NULL DEFAULT 0, cache_read INTEGER NOT NULL DEFAULT 0, searches INTEGER NOT NULL DEFAULT 0,"
                " cost REAL NOT NULL, estimated INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)")
            await conn.execute("INSERT INTO usage_log (user_id, model, cost, created_at) VALUES (1, 'claude-opus-5-5', 1.5, '2026-12-01T00:00:00+00:00')")
            await conn.commit()
        db = await Database.open(path)
        try:
            assert await db.spend_all(backup=False) == (1.5, 1) and await db.spend_all(backup=True) == (0.0, 0)
            # Orqaga qaytish: eski kod provider'siz yozadi — standart qiymat bilan o'tadi
            await db._conn.execute("INSERT INTO usage_log (user_id, model, cost, created_at) VALUES (1, 'claude-opus-5-5', 0.5, '2026-12-02T00:00:00+00:00')")
            assert (await db.spend_all(backup=False))[0] == 2.0
        finally:
            await db.close()
    run(go())


# ----------------------------------------------------------------------------- sozlamalar
def test_settings_read_backup_keys(monkeypatch):
    base = {"TELEGRAM_BOT_TOKEN": "123456:" + "A" * 35, "ANTHROPIC_API_KEY": "sk-ant-main-" + "m" * 30, "OWNER_IDS": "1"}
    for name in ("ANTHROPIC_BACKUP_KEYS", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_MODELS", "GEMINI_MODELS",
                 "AI_FAILOVER_RETRY_MIN", "AI_BACKUP_STREAM", "OPENAI_BASE_URL", "GEMINI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in base.items():
        monkeypatch.setenv(name, value)
    plain = load_settings()
    assert plain.ai_backups == () and plain.ai_problem is None and plain.ai_retry_minutes == 30 and plain.ai_backup_stream
    assert plain.openai_models == ("gpt-5.6-luna", "gpt-6.2-sol", "gpt-6.2-astra")
    assert plain.gemini_models == ("gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-4-carbon")

    monkeypatch.setenv("ANTHROPIC_BACKUP_KEYS", f"{base['ANTHROPIC_API_KEY']}, {CLAUDE2_KEY}")
    monkeypatch.setenv("OPENAI_API_KEY", f"{OPENAI_KEY};{OPENAI_KEY}")
    monkeypatch.setenv("GEMINI_API_KEY", f"{GEMINI_KEY} qisqa")
    monkeypatch.setenv("OPENAI_MODELS", "gpt-5.6-luna, models/gpt-6.3-sol")
    monkeypatch.setenv("GEMINI_MODELS", "gemini 4!")
    monkeypatch.setenv("AI_FAILOVER_RETRY_MIN", "10")
    monkeypatch.setenv("AI_BACKUP_STREAM", "off")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://ochiq.example")
    settings = load_settings()
    assert settings.ai_backups == (("claude", CLAUDE2_KEY), ("openai", OPENAI_KEY), ("gemini", GEMINI_KEY))
    assert settings.openai_models == ("gpt-5.6-luna", "gpt-6.3-sol", "gpt-6.3-sol")
    assert settings.gemini_models == plain.gemini_models  # xato yozilgan — standart qoladi
    assert settings.ai_retry_minutes == 10 and settings.ai_backup_stream is False and settings.openai_base_url is None
    problem = settings.ai_problem
    assert "GEMINI_API_KEY ichidagi kalit" in problem and "GEMINI_MODELS" in problem and "OPENAI_BASE_URL" in problem
    assert GEMINI_KEY not in problem and OPENAI_KEY not in problem  # xato matnida kalit yo'q
