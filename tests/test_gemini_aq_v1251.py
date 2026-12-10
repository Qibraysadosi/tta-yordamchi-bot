"""v1.25.1 — Google AI Studio'ning yangi Gemini kalitlari (AQ.…): bot ularni o'zi taniydi — chatga yuborilsa ham,
/ai_kalit KALIT bilan ham; kalit Gemini'ga x-goog-api-key sarlavhasida ketadi, suhbatga va tarixga tushmaydi,
loglarda yopiladi."""
import fakes
from bot.handlers import looks_like_key
from bot.llm import detect_kind
from bot.logbuf import Masker
from test_aikeys_v122 import texts, use
from test_failover_v122 import start
from test_flow import OWNER, run

AQ_KEY = "AQ.Ab" + "FakeTestKey_-" * 4 + "GEMI"  # soxta, faqat ko'rinishi haqiqiyga o'xshaydi


def test_aq_key_is_recognized_as_gemini():
    assert detect_kind(AQ_KEY) == "gemini" and detect_kind("AIzaSyTest") == "gemini"
    assert looks_like_key(AQ_KEY) and looks_like_key(f"  {AQ_KEY}\n")
    assert not looks_like_key("AQ.qisqa") and not looks_like_key(f"mana kalit {AQ_KEY}")


def test_masker_hides_aq_key():
    masked = Masker()(f"Gemini kaliti {AQ_KEY} sinovdan o'tdi")
    assert AQ_KEY not in masked and "Gemini kaliti" in masked


def test_owner_sends_aq_key_in_chat(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-main\nGEMINI_API_KEY=\n")
            api = use(env, "gemini", [fakes.gm_answer("OK", model="gemini-3.5-flash-lite")])
            await env.send_text(AQ_KEY)
            deleted = env.session.of("DeleteMessage")
            assert len(deleted) == 1 and deleted[0].message_id == env.message_id  # kalit chatda qolmaydi
            out = texts(env)
            assert "Kalit qabul qilindi" in out[0] and "Gemini …GEMI</b> zaxira kalit sifatida qo'shildi" in out[-1]
            assert all(AQ_KEY not in text for text in out)
            assert api.headers[0]["x-goog-api-key"] == AQ_KEY and "authorization" not in api.headers[0]
            assert env.api.requests == [] and await env.db.history(OWNER, 1, 0) == []  # Claude'ga va tarixga ketmadi
            assert (tmp_path / ".env").read_text() == f"ANTHROPIC_API_KEY=sk-ant-main\nGEMINI_API_KEY={AQ_KEY}\n"
            assert [p.title for p in env.claude.chain.backups] == ["Gemini …GEMI"]
        finally:
            await env.close()
    run(go())


def test_ai_kalit_command_accepts_aq_key_without_kind(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-main\nGEMINI_API_KEY=\n")
            use(env, "gemini", [fakes.gm_answer("OK", model="gemini-3.5-flash-lite")])
            await env.send_text(f"/ai_kalit {AQ_KEY}")
            out = texts(env)
            assert "zaxira kalit sifatida qo'shildi" in out[-1] and all(AQ_KEY not in text for text in out)
            assert [p.kind for p in env.claude.chain.backups] == ["gemini"]
        finally:
            await env.close()
    run(go())
