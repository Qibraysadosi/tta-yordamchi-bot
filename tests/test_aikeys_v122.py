"""v1.22 — zaxira AI kalitlarini boshqarish: /ai_kalit, kalitni chatga yuborish, Mini App → Admin → AI kalitlari,
.env ga yozish, chatdagi ko'rinish (javob ostidagi model, egasiga xabarlar) va to'liq sinov."""
import os
import stat

import httpx2
import pytest

import fakes
from bot import aikeys, envfile
from bot.handlers import looks_like_key
from test_failover_v122 import CLAUDE2_KEY, CREDIT, GEMINI_KEY, OPENAI_KEY, OVERLOADED, start
from test_flow import OWNER, Env, run
from test_webapp import App

STAFF = 424242


def texts(env) -> list[str]:
    return [text for _, text in env.session.outgoing()]


def use(env, kind, responses):
    """Shu turdagi yangi kalitlar uchun soxta xizmat (kalit sinovi va keyingi so'rovlar shunga boradi)."""
    if kind == "claude":
        api = fakes.FakeAnthropic(responses)
        env.claude.transports[kind] = httpx2.MockTransport(api.handler)
    else:
        api = fakes.FakeHTTP(responses)
        env.claude.transports[kind] = api.transport
    return api


# ----------------------------------------------------------------------------- .env fayli
def test_envfile_roundtrip_keeps_comments_and_mode(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# Telegram\nTELEGRAM_BOT_TOKEN=1:abc\n\n# zaxira AI\nOPENAI_API_KEY=\nSEARCH_CITY=\"Toshkent shahri\"\n"
                    "X=1 # izoh\nexport Y='a b'\nbuzuq qator\n", encoding="utf-8")
    os.chmod(path, 0o640)
    assert envfile.read(path) == {"TELEGRAM_BOT_TOKEN": "1:abc", "OPENAI_API_KEY": "", "SEARCH_CITY": "Toshkent shahri",
                                  "X": "1", "Y": "a b"}
    environ = {"X": "eski"}
    backups = tmp_path / "data" / "backups"
    envfile.update({"OPENAI_API_KEY": OPENAI_KEY, "GEMINI_API_KEY": GEMINI_KEY, "IZOH": "salom dunyo # x"}, path, environ,
                   backup_dir=backups)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Telegram\nTELEGRAM_BOT_TOKEN=1:abc\n\n# zaxira AI\n" + f"OPENAI_API_KEY={OPENAI_KEY}\n")
    assert "buzuq qator\n" in text and text.endswith(f"\nGEMINI_API_KEY={GEMINI_KEY}\nIZOH='salom dunyo # x'\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640  # ruxsatlar saqlanadi
    saved = list(backups.glob("env-*.bak"))  # oldingi nusxa — data/backups da, .env yonida emas
    assert len(saved) == 1 and "OPENAI_API_KEY=\n" in saved[0].read_text() and stat.S_IMODE(saved[0].stat().st_mode) == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == [".env", "data"]
    assert environ == {"X": "eski", "OPENAI_API_KEY": OPENAI_KEY, "GEMINI_API_KEY": GEMINI_KEY, "IZOH": "salom dunyo # x"}
    assert envfile.read(path)["IZOH"] == "salom dunyo # x"
    # Fayl ustun: bot ishga tushganda konteyner muhitidagi eski qiymat yangilanadi
    assert sorted(envfile.load(path, environ)) == ["SEARCH_CITY", "TELEGRAM_BOT_TOKEN", "X", "Y"] and environ["X"] == "1"
    envfile.update({"OPENAI_API_KEY": None}, path, environ, backup_dir=backups)
    assert "OPENAI_API_KEY=\n" in path.read_text() and environ["OPENAI_API_KEY"] == ""
    for index in range(8):  # faqat oxirgi 5 ta nusxa saqlanadi
        envfile.update({"X": str(index)}, path, environ, backup_dir=backups)
    assert len(list(backups.glob("env-*.bak"))) == envfile.BACKUP_KEEP
    before = path.stat().st_mtime_ns
    envfile.update({"X": "7"}, path, environ, backup_dir=backups)  # o'zgarish yo'q — fayl qayta yozilmaydi
    assert path.stat().st_mtime_ns == before


def test_envfile_creates_missing_file_and_reports_failure(tmp_path):
    path = tmp_path / "yangi" / ".env"
    envfile.update({"GEMINI_API_KEY": GEMINI_KEY}, path, {})
    assert path.read_text() == f"GEMINI_API_KEY={GEMINI_KEY}\n" and stat.S_IMODE(path.stat().st_mode) == 0o600
    assert envfile.read(tmp_path / "yoq") == {} and envfile.load(tmp_path / "yoq", {}) == []
    with pytest.raises(envfile.EnvFileError, match="nomi noto'g'ri"):
        envfile.update({"BAD NAME": "x"}, path, {})
    blocked = tmp_path / "fayl"
    blocked.write_text("x")
    with pytest.raises(envfile.EnvFileError, match="yozib bo'lmadi") as err:
        envfile.update({"GEMINI_API_KEY": GEMINI_KEY}, blocked / ".env", {})
    assert GEMINI_KEY not in str(err.value)


def test_envfile_default_path(monkeypatch, tmp_path):
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setenv("APP_DIR", str(tmp_path))
    assert envfile.env_path() == tmp_path / ".env"
    monkeypatch.setenv("ENV_FILE", str(tmp_path / "boshqa.env"))
    assert envfile.env_path() == tmp_path / "boshqa.env"


# ----------------------------------------------------------------------------- kalitni chatga yuborish
def test_looks_like_key():
    assert looks_like_key(OPENAI_KEY) and looks_like_key(f"  {GEMINI_KEY}\n") and looks_like_key(CLAUDE2_KEY)
    assert not looks_like_key("sk-qisqa") and not looks_like_key(f"mana kalit {OPENAI_KEY}")
    assert not looks_like_key("https://example.com/" + "a" * 40) and not looks_like_key(None)
    assert not looks_like_key("ghp_" + "a" * 40)  # boshqa xizmat tokeni — AI kaliti emas


def test_owner_sends_key_it_is_deleted_checked_and_saved(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-main\nOPENAI_API_KEY=\n")
            api = use(env, "openai", [fakes.oa_answer("Salom", model="gpt-5.6-luna", input_tokens=20, output_tokens=3)])
            await env.send_text(OPENAI_KEY)
            deleted = env.session.of("DeleteMessage")
            assert len(deleted) == 1 and deleted[0].message_id == env.message_id  # kalit chatda qolmaydi
            out = texts(env)
            assert "Kalit qabul qilindi" in out[0] and "<b>OpenAI …OPEN</b> zaxira kalit sifatida qo'shildi" in out[-1]
            assert all(OPENAI_KEY not in text for text in out)
            assert api.requests[0]["model"] == "gpt-5.6-luna" and api.headers[0]["authorization"] == f"Bearer {OPENAI_KEY}"
            assert env.api.requests == [] and await env.db.history(OWNER, 1, 0) == []  # Claude'ga va tarixga ketmadi
            assert (tmp_path / ".env").read_text() == f"ANTHROPIC_API_KEY=sk-ant-main\nOPENAI_API_KEY={OPENAI_KEY}\n"
            saved = list((tmp_path / "backups").glob("env-*.bak"))  # oldingi .env nusxasi baza yonidagi backups da
            assert len(saved) == 1 and saved[0].read_text() == "ANTHROPIC_API_KEY=sk-ant-main\nOPENAI_API_KEY=\n"
            assert [p.title for p in env.claude.chain.backups] == ["OpenAI …OPEN"]
            spent, count = await env.db.spend_all(backup=True)  # sinov so'rovi ham hisobda
            assert count == 1 and spent > 0
            # Darhol ishlaydi: asosiy kalit yiqilsa javob shu kalitdan
            env.api.responses.append(CREDIT)
            api.responses.append(fakes.oa_answer("Zaxiradan javob", model="gpt-6.2-astra"))
            await env.send_text("Salom")
            final = env.last_edit().text
            assert "Zaxiradan javob" in final and "🔁 GPT-6.2 Astra" in final
            # Takror yuborilsa — ikkinchi marta qo'shilmaydi
            await env.send_text(OPENAI_KEY)
            assert "allaqachon ishlatilmoqda" in texts(env)[-1] and len(env.claude.chain.backups) == 1
        finally:
            await env.close()
    run(go())


def test_bad_key_is_rejected_and_unpaid_key_is_kept(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            use(env, "gemini", [fakes.gm_error(400, "API key not valid. Please pass a valid API key.")])
            await env.send_text(GEMINI_KEY)
            assert "Gemini bu kalitni tanimadi" in texts(env)[-1] and env.claude.chain.backups == []
            assert not (tmp_path / ".env").exists()
            use(env, "openai", [fakes.oa_error(429, "You exceeded your current quota", code="insufficient_quota",
                                              etype="insufficient_quota")])
            await env.send_text(f"/ai_kalit openai {OPENAI_KEY}")
            last = texts(env)[-1]
            assert "<b>OpenAI …OPEN</b> qo'shildi" in last and "hozir javob bermadi: kredit tugagan" in last
            assert len(env.claude.chain.backups) == 1 and OPENAI_KEY in (tmp_path / ".env").read_text()
            await env.send_text("/ai_kalit qisqa")
            assert "Kalit ko'rinishi noto'g'ri" in texts(env)[-1]
            await env.send_text("/ai_kalit " + "x" * 40)
            assert "Kalit turini aniqlab bo'lmadi" in texts(env)[-1]
        finally:
            await env.close()
    run(go())


def test_key_from_staff_goes_to_chat_not_to_keys(tmp_path):
    """Faqat egasi kalit qo'sha oladi: boshqa foydalanuvchining xabari oddiy savol bo'lib qoladi."""
    async def go():
        env = await start(tmp_path, [fakes.simple_answer("Bu kalitga o'xshaydi")])
        try:
            await env.db.add_member(STAFF, "Xodim", None)
            await env.send_text(OPENAI_KEY, user_id=STAFF)
            assert env.session.of("DeleteMessage") == [] and env.claude.chain.backups == []
            assert len(env.api.requests) == 1
            await env.send_text("/ai_kalit", user_id=STAFF)
            assert texts(env)[-1] == "Bu buyruq faqat bot egasi uchun."
        finally:
            await env.close()
    run(go())


def test_env_write_failure_keeps_key_in_memory(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            blocked = tmp_path / "fayl"
            blocked.write_text("x")
            env.ctx.env_file = blocked / ".env"
            use(env, "gemini", [fakes.gm_answer("Salom")])
            await env.send_text(GEMINI_KEY)
            last = texts(env)[-1]
            assert "qo'shildi" in last and ".env fayliga yozib bo'lmadi" in last and "GEMINI_API_KEY=" in last
            assert GEMINI_KEY not in last and len(env.claude.chain.backups) == 1
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- /ai_kalit
def test_status_remove_prefer_and_recheck(tmp_path):
    async def go():
        env = await start(tmp_path, openai=[], gemini=[])
        try:
            (tmp_path / ".env").write_text(f"OPENAI_API_KEY={OPENAI_KEY}\nGEMINI_API_KEY={GEMINI_KEY}\n")
            await env.send_text("/ai_kalit")
            status = env.session.of("SendMessage")[-1]
            assert "1. <b>Claude (asosiy)</b> — 🟢 ishlayapti" in status.text
            assert "2. <b>OpenAI …OPEN</b> — ⚪️ tayyor (hali ishlatilmagan)" in status.text
            assert "GPT-5.6 Luna / GPT-6.2 Sol / GPT-6.2 Astra" in status.text
            assert "3. <b>Gemini …GEMI</b>" in status.text and "Gemini 3.5 Flash-Lite / Gemini 4 Hydrogen / Gemini 4 Carbon" in status.text
            assert OPENAI_KEY not in status.text and GEMINI_KEY not in status.text
            buttons = [b.callback_data for row in status.reply_markup.inline_keyboard for b in row]
            openai_id = env.claude.chain.backups[0].id
            assert buttons[:2] == ["ak:test", "ak:re"] and f"ak:del:{openai_id}" in buttons

            await env.send_text("/ai_kalit asosiy 3")
            assert "Endi birinchi bo'lib <b>Gemini …GEMI</b>" in texts(env)[-1]
            assert env.claude.chain.order()[0].kind == "gemini"
            assert await env.db.get_config(aikeys.CONFIG_PREFER) == env.claude.chain.order()[0].id
            await env.send_text("/ai_kalit")
            assert "1. <b>Gemini …GEMI</b> ⭐️" in env.session.of("SendMessage")[-1].text
            await env.send_text("/ai_kalit asosiy 2")  # endi ro'yxatda 2 — Claude (asosiy)
            assert "Standart tartib" in texts(env)[-1] and await env.db.get_config(aikeys.CONFIG_PREFER) is None

            await env.send_text("/ai_kalit ochir 1")
            assert "Asosiy Claude kaliti olib tashlanmaydi" in texts(env)[-1]
            await env.send_text("/ai_kalit ochir 9")
            assert "Bunday kalit yo'q" in texts(env)[-1]
            await env.press(f"ak:del:{openai_id}")
            confirm = env.last_edit()
            assert "kalitini olib tashlaymi" in confirm.text and len(env.claude.chain.backups) == 2
            assert confirm.reply_markup.inline_keyboard[0][0].callback_data == f"ak:yes:{openai_id}"
            await env.press(f"ak:yes:{openai_id}")
            assert [p.kind for p in env.claude.chain.backups] == ["gemini"]
            assert (tmp_path / ".env").read_text() == f"OPENAI_API_KEY=\nGEMINI_API_KEY={GEMINI_KEY}\n"
            assert "OpenAI …OPEN" not in env.last_edit().text

            main = env.claude.chain.main
            main.down_until, main.down_kind, main.down_short = env.clock.now + 600, "credits", "kredit tugagan"
            await env.send_text("/ai_kalit")
            assert "🔴 kredit tugagan · qayta sinov ≈10 daq" in env.session.of("SendMessage")[-1].text
            await env.press("ak:re")
            assert not main.down(env.clock.now) and "🟢 ishlayapti" in env.last_edit().text
            await env.press("ak:test", user_id=STAFF)
            assert env.ctx.ai_testing is False
        finally:
            await env.close()
    run(go())


def test_prefer_is_restored_after_restart(tmp_path):
    async def go():
        env = await start(tmp_path, openai=[])
        try:
            chosen = env.claude.chain.backups[0].id
            await env.db.set_config(aikeys.CONFIG_PREFER, chosen)
            await aikeys.restore_prefer(env.ctx)
            assert env.claude.chain.order()[0].id == chosen
            await env.db.set_config(aikeys.CONFIG_PREFER, "openai-yoqolgan00")  # kalit .env dan olib tashlangan
            await aikeys.restore_prefer(env.ctx)
            assert env.claude.chain.prefer is None and env.claude.chain.order()[0].main
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- chatdagi ko'rinish
def test_chat_shows_real_model_and_notifies_owner_once(tmp_path):
    async def go():
        env = await start(tmp_path, [CREDIT], openai=[
            fakes.oa_sse(fakes.oa_response([fakes.oa_text("Birinchi javob")], model="gpt-6.2-astra"), ["Birinchi ", "javob"]),
            fakes.oa_answer("Ikkinchi javob", model="gpt-6.2-astra"),
        ])
        try:
            await env.send_text("Salom")
            first = env.last_edit().text
            assert "Birinchi javob" in first and "🔁 GPT-6.2 Astra" in first and "Opus 5.5" not in first
            assert len(env.notes) == 1 and "Zaxira AI ishga tushdi" in env.notes[0]
            await env.send_text("Yana")
            assert "Ikkinchi javob" in env.last_edit().text and len(env.notes) == 1  # xabar takrorlanmaydi
            history = await env.db.history(OWNER, 1, 0)
            assert [m.role for m in history] == ["user", "assistant", "user", "assistant"]
            async with env.db._conn.execute("SELECT model, provider FROM usage_log ORDER BY id") as cur:
                assert [tuple(row) for row in await cur.fetchall()] == [("gpt-6.2-astra", "openai:OPEN")] * 2
            # Oylik kredit hisobiga kirmaydi; /xarajat alohida qatorda ko'rsatadi
            assert (await env.db.spend_all(backup=False))[1] == 0
            await env.send_text("/xarajat")
            report = env.session.of("SendMessage")[-1].text
            assert "🔁 Zaxira AI (kreditga kirmaydi), joriy davr:" in report and "GPT-6.2 Astra —" in report
            assert "joriy davr: <b>$0.00</b> / $100 (0%)" in report
        finally:
            await env.close()
    run(go())


def test_degraded_features_are_explained(tmp_path):
    async def go():
        no_search = fakes.oa_error(400, "Hosted tool 'web_search' is not supported with this model.", param="tools")
        env = await start(tmp_path, [CREDIT], openai=[no_search, fakes.oa_answer("Qidiruvsiz javob", model="gpt-6.2-astra")])
        try:
            await env.send_text("Bugungi yangiliklar?")
            final = env.last_edit().text
            assert "Qidiruvsiz javob" in final
            assert "Zaxira AI (GPT-6.2 Astra) internet qidiruvini ishlata olmadi" in final
        finally:
            await env.close()
    run(go())


def test_backup_refusal_does_not_retry_claude_fallback(tmp_path):
    async def go():
        refusal = fakes.oa_response([{"type": "message", "role": "assistant",
                                      "content": [{"type": "refusal", "refusal": "Bu so'rovga yordam bera olmayman."}]}],
                                    model="gpt-6.2-astra")
        env = await start(tmp_path, [CREDIT], openai=[(200, refusal)])
        try:
            await env.send_text("Xavfli savol")
            final = env.last_edit().text
            assert final.startswith("🚫 GPT-6.2 Astra bu so'rovga javob bermadi") and "Bu so'rovga yordam bera olmayman." in final
            assert len(env.openai.requests) == 1 and len(env.api.requests) == 1  # zaxira Claude modeliga o'tilmadi
        finally:
            await env.close()
    run(go())


def test_all_keys_failed_shows_every_reason(tmp_path):
    async def go():
        env = await start(tmp_path, [OVERLOADED], openai=[fakes.oa_error(401, "Incorrect API key", code="invalid_api_key")])
        try:
            await env.send_text("Salom")
            final = env.last_edit().text
            assert final.startswith("🛠 Anthropic serverlari hozir band.")
            assert "🔁 Zaxira AI ham javob bermadi:\n• OpenAI …OPEN — kalit noto'g'ri yoki bekor qilingan" in final
            assert env.notes == []  # asosiy sabab vaqtinchalik — egasi bezovta qilinmaydi
        finally:
            await env.close()
    run(go())


def test_budget_ignores_backup_spend(tmp_path):
    async def go():
        env = await start(tmp_path, [fakes.simple_answer("Javob")], monthly_budget=10.0)
        try:
            from bot.models import Usage
            # Zaxira AI $9.5 sarfladi — kredit ogohlantirishi ham, tejamkor rejim ham yoqilmasin
            await env.db.log_usage(OWNER, "x", Usage({"input": 1}, model="gpt-6.2-astra", provider="openai:OPEN"), 9.5)
            await env.send_text("Salom")
            final = env.last_edit().text
            assert "Opus 5.5" in final and "Tejamkor" not in final and "kredit" not in final
            assert not any("Kredit sarfi" in text for text in texts(env))
            assert env.api.requests[0]["model"] == "claude-opus-5-5"
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- to'liq sinov
def selftest_responses():
    """OpenAI kaliti sinovi: 3 ta matn (har daraja), qidiruv, vosita (2 qadam), PDF."""
    return [
        fakes.oa_answer("42", model="gpt-5.6-luna"),
        fakes.oa_answer("42", model="gpt-6.2-sol"),
        fakes.oa_error(404, "The model `gpt-6.2-astra` does not exist or you do not have access to it.", code="model_not_found"),
        fakes.oa_answer("42", model="gpt-6.2-sol"),
        (200, fakes.oa_response([fakes.oa_search("dollar kursi"),
                                 fakes.oa_text("Kurs 12 500 so'm.", [("https://cbu.uz", "Markaziy bank")])], model="gpt-6.2-sol")),
        (200, fakes.oa_response([fakes.oa_call("sinov_kodi", {"sabab": "sinov"}, "call_1")], model="gpt-6.2-sol")),
        fakes.oa_answer("Kod: KOD-7391", model="gpt-6.2-sol"),
        fakes.oa_answer("LOLA-5826", model="gpt-6.2-sol"),
    ]


def test_selftest_reports_each_capability(tmp_path):
    async def go():
        env = await start(tmp_path, openai=selftest_responses())
        try:
            await env.send_text("/ai_kalit sinov 2")
            out = texts(env)
            assert "Sinov boshlandi" in out[-2]
            report = out[-1]
            assert report.startswith("🧪 <b>AI kalitlari sinovi</b>\n\n<b>OpenAI …OPEN</b>\n")
            assert "✅ Matn — GPT-5.6 Luna" in report and "✅ Matn — GPT-6.2 Sol" in report
            assert "⚠️ Matn — GPT-6.2 Astra bu kalitda ishlamadi, o'rniga GPT-6.2 Sol javob berdi" in report
            assert "✅ Internet qidiruvi — 1 qidiruv, 1 manba" in report
            assert "✅ Vositalar (fayl yaratish, hisobotlar)" in report and "✅ PDF o'qish" in report
            assert "Sinov narxi: $" in report and "Claude (asosiy)" not in report  # faqat so'ralgan kalit
            requests = env.openai.requests
            assert [r["model"] for r in requests[:4]] == ["gpt-5.6-luna", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.2-sol"]
            assert requests[4]["tools"][0]["type"] == "web_search"
            assert requests[5]["tools"][0]["name"] == "sinov_kodi"
            assert requests[6]["input"][-1] == {"type": "function_call_output", "call_id": "call_1", "output": "KOD-7391"}
            pdf = requests[7]["input"][0]["content"][0]
            assert pdf["type"] == "input_file" and pdf["filename"] == "sinov.pdf" and pdf["file_data"].startswith("data:application/pdf;base64,")
            assert env.api.requests == []  # asosiy kalitga so'rov ketmadi
            assert (await env.db.spend_all(backup=True))[1] == 6  # har sinov (3 matn, qidiruv, vosita, PDF) usage_log da
        finally:
            await env.close()
    run(go())


def test_selftest_stops_on_dead_key_and_tests_all(tmp_path):
    async def go():
        haiku = "claude-haiku-5-5"
        claude_ok = [
            fakes.simple_answer("42", model=haiku),
            (200, fakes.sse([fakes.msg_start(haiku), *fakes.search(0, "kurs"),
                             *fakes.text(2, ["Kurs 12 500."], [{"type": "web_search_result_location", "url": "https://cbu.uz",
                                                               "title": "cbu", "cited_text": "x", "encrypted_index": "e"}]),
                             fakes.delta("end_turn", 30, searches=1), fakes.STOP])),
            fakes.tool_answer("sinov_kodi", {"sabab": "sinov"}, model=haiku),
            fakes.simple_answer("KOD-7391", model=haiku),
            fakes.simple_answer("LOLA-5826", model=haiku),
        ]
        env = await start(tmp_path, claude_ok, gemini=[fakes.gm_error(400, "API key not valid. Please pass a valid API key.")])
        try:
            await env.send_text("/ai_kalit sinov")
            report = texts(env)[-1]
            claude_part, gemini_part = report.split("<b>Gemini …GEMI</b>")
            assert "<b>Claude (asosiy)</b>\n✅ Matn — Haiku 5.5" in claude_part and "✅ Internet qidiruvi — 1 qidiruv, 1 manba" in claude_part
            assert "✅ Vositalar" in claude_part and "✅ PDF o'qish" in claude_part
            assert "❌ Matn — Gemini 3.5 Flash-Lite: 🔑 Gemini …GEMI: kalit noto'g'ri yoki bekor qilingan." in gemini_part
            assert "Qolgan sinovlar o'tkazilmadi" in gemini_part and len(env.gemini.requests) == 1
            assert env.claude.chain.snapshot()[1]["down"]  # sinov holatni ham yangilaydi
            assert env.api.requests[0]["model"] == haiku and env.api.requests[4]["messages"][0]["content"][0]["type"] == "document"
        finally:
            await env.close()
    run(go())


def test_selftest_runs_one_at_a_time(tmp_path):
    async def go():
        env = await start(tmp_path, openai=[])
        try:
            env.ctx.ai_testing = True
            outcome = await aikeys.selftest(env.ctx, OWNER)
            assert not outcome.ok and "allaqachon ketmoqda" in outcome.text
            env.ctx.ai_testing = False
            assert "Bunday kalit yo'q" in (await aikeys.selftest(env.ctx, OWNER, "7")).text
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- Mini App
def test_miniapp_ai_keys_api(tmp_path):
    async def go():
        app = await App().start(tmp_path)
        env = app.env
        env.ctx.env_file = tmp_path / ".env"
        try:
            await env.db.add_member(STAFF, "Xodim", None)
            await app.get("/api/admin/ai", user_id=STAFF, status=403)
            await app.post("/api/admin/ai/keys", {"key": OPENAI_KEY}, user_id=STAFF, status=403)

            empty = await app.get("/api/admin/ai")
            assert [p["title"] for p in empty["providers"]] == ["Claude (asosiy)"] and empty["backups"] == 0
            assert empty["limit"] == 8 and empty["retry_minutes"] == 30
            assert [k["id"] for k in empty["kinds"]] == ["claude", "openai", "gemini"]
            assert (await app.get("/api/admin"))["ai"] == {"backups": [], "kinds": [], "first_down": False, "reason": "",
                                                           "serving": "Claude (asosiy)"}

            assert (await app.post("/api/admin/ai/keys", {"key": ""}, status=400))["message"] == "Kalitni kiriting"
            use(env, "gemini", [fakes.gm_error(400, "API key not valid.")])
            bad = await app.post("/api/admin/ai/keys", {"key": GEMINI_KEY}, status=400)
            assert bad["message"].startswith("🔑 Gemini bu kalitni tanimadi") and "<" not in bad["message"]

            api = use(env, "openai", [fakes.oa_answer("Salom", model="gpt-5.6-luna")])
            added = await app.post("/api/admin/ai/keys", {"key": f"  {OPENAI_KEY} ", "kind": "openai"})
            assert added["ok"] and added["message"].startswith("✅ OpenAI …OPEN zaxira kalit sifatida qo'shildi")
            row = added["providers"][1]
            assert row["title"] == "OpenAI …OPEN" and row["mask"] == "…OPEN" and row["kind"] == "openai" and not row["down"]
            assert row["models"] == ["GPT-5.6 Luna", "GPT-6.2 Sol", "GPT-6.2 Astra"] and row["requests"] == 1
            assert OPENAI_KEY not in str(added) and OPENAI_KEY in (tmp_path / ".env").read_text()
            assert api.headers[0]["authorization"] == f"Bearer {OPENAI_KEY}"
            assert (await app.get("/api/admin"))["ai"]["backups"] == ["OpenAI …OPEN"]
            key_id = row["id"]

            preferred = await app.post("/api/admin/ai/prefer", {"id": key_id})
            assert preferred["providers"][0]["id"] == key_id and preferred["providers"][0]["preferred"]
            assert "birinchi bo'lib OpenAI …OPEN" in preferred["message"]
            back = await app.post("/api/admin/ai/prefer", {"id": ""})
            assert back["providers"][0]["main"] and not any(p["preferred"] for p in back["providers"])
            await app.post("/api/admin/ai/prefer", {"id": "2"}, status=404)  # tartib raqami — faqat chatda

            env.claude.chain.main.down_until = env.claude.chain.clock() + 900
            env.claude.chain.main.down_kind, env.claude.chain.main.down_short = "credits", "kredit tugagan"
            down = await app.get("/api/admin/ai")
            assert down["providers"][0]["down"] and 890 < down["providers"][0]["retry_in"] <= 900
            assert (await app.get("/api/admin"))["ai"] == {
                "backups": ["OpenAI …OPEN"], "kinds": ["OpenAI"], "first_down": True, "reason": "kredit tugagan",
                "serving": "OpenAI …OPEN"}
            rechecked = await app.post("/api/admin/ai/recheck")
            assert not rechecked["providers"][0]["down"]

            await app.post("/api/admin/ai/test", {"id": "yoq-kalit"}, status=404)
            env.ctx.ai_testing = True
            await app.post("/api/admin/ai/test", {}, status=409)
            env.ctx.ai_testing = False
            api.responses.extend(selftest_responses())
            started = await app.post("/api/admin/ai/test", {"id": key_id})
            assert "natija chatga yoziladi" in started["message"]
            for task in list(app.web._tasks):
                await task
            assert texts(env)[-1].startswith("🧪 <b>AI kalitlari sinovi</b>") and "✅ PDF o'qish" in texts(env)[-1]

            await app.post("/api/admin/ai/keys/main", status=404, method="DELETE")
            await app.post("/api/admin/ai/keys/2", status=404, method="DELETE")
            removed = await app.post(f"/api/admin/ai/keys/{key_id}", method="DELETE")
            assert removed["backups"] == 0 and (tmp_path / ".env").read_text() == "OPENAI_API_KEY=\n"
            await app.post(f"/api/admin/ai/keys/{key_id}", status=404, method="DELETE")
        finally:
            await app.close()
    run(go())


def test_miniapp_budget_counts_only_main_key(tmp_path):
    async def go():
        app = await App().start(tmp_path, monthly_budget=10.0)
        try:
            from bot.models import Usage
            await app.env.db.log_usage(OWNER, "claude-opus-5-5", {"input": 1}, 2.0)
            await app.env.db.log_usage(OWNER, "x", Usage({"input": 1}, model="gemini-4-carbon", provider="gemini:GEMI"), 5.0)
            me = await app.get("/api/me")
            assert me["budget"]["used_all"] == 2.0 and me["budget"]["percent"] == 20.0
            assert me["spend"]["cycle"] == 7.0  # foydalanuvchining o'z sarfi — hammasi
            stats = await app.get("/api/stats")
            assert stats["everyone"]["cycle"] == 2.0 and stats["everyone"]["backup"] == 5.0
            assert stats["everyone"]["backup_requests"] == 1
            assert {m["label"] for m in stats["by_model"]} == {"Opus 5.5", "Gemini 4 Carbon"}
            assert (await app.get("/api/admin"))["budget"]["used_all"] == 2.0
        finally:
            await app.close()
    run(go())


def test_miniapp_has_ai_keys_screen():
    """Frontend: Admin → AI kalitlari ekrani, kalit maydoni yashirin (password) va amallar API bilan mos."""
    from pathlib import Path
    script = (Path(__file__).resolve().parents[1] / "bot/miniapp/app.js").read_text(encoding="utf-8")
    for needle in ("renderAdminAI", "api/admin/ai/keys", "api/admin/ai/test", "api/admin/ai/prefer", "api/admin/ai/recheck",
                   'data-form="ai-key"', 'name="key" type="password" autocomplete="off"', 'data-to="admin/ai"'):
        assert needle in script, needle
    style = (Path(__file__).resolve().parents[1] / "bot/miniapp/app.css").read_text(encoding="utf-8")
    assert ".callout" in style and ".tile.ai-openai" in style


def test_commands_and_help_mention_ai_keys():
    from bot.handlers import ADMIN_HELP, OWNER_COMMANDS
    assert any(c.command == "ai_kalit" for c in OWNER_COMMANDS)
    assert "/ai_kalit" in ADMIN_HELP and "zaxira" in ADMIN_HELP.lower()
    assert isinstance(Env, type)
