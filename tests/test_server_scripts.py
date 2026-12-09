"""scripts/server_smoke.py — serverdagi tezkor tekshiruv skripti API shakllariga mos (xato yoki «shakl kutilmagan» yo'q)."""
import asyncio
import importlib.util
import sys
from pathlib import Path

from test_flow import OWNER, run
from test_instagram_v121 import connect
from test_leads_v124 import week
from test_webapp import TOKEN

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "server_smoke.py"


def load():
    spec = importlib.util.spec_from_file_location("server_smoke", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_smoke_script_matches_api(tmp_path, monkeypatch, capsys):
    async def go():
        api = await week(tmp_path, followups=True)
        try:
            await api.env.ctx.reports.followups.sync()
            smoke = load()
            smoke.BASE = str(api.client.make_url("")).rstrip("/")
            monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
            monkeypatch.setenv("OWNER_IDS", str(OWNER))
            monkeypatch.delenv("WEBAPP_URL", raising=False)
            code = await asyncio.to_thread(smoke.main)
            out = capsys.readouterr().out
            sys.stdout.write(out)
            assert code == 0 and "XULOSA: hammasi joyida" in out, out
            assert "XATO" not in out and "shakl kutilmagan" not in out
            assert "/api/report/leads | mode:day" in out and "/api/report/callbacks | view:active total:2 active:2 stale:0" in out
            for secret in (TOKEN, "+998", "Aziza", "Nodira"):  # maxfiy qiymat, telefon va ismlar chiqmaydi
                assert secret not in out
            assert "Instagram bo'limi yopiq" in out

            # Instagram boti ulangan: v1.25 manzillari ham — faqat sonlar va uzunliklar
            connect(api.env)
            smoke.problems.clear()
            code = await asyncio.to_thread(smoke.main)
            out = capsys.readouterr().out
            sys.stdout.write(out)
            assert code == 0 and "XATO" not in out and "shakl kutilmagan" not in out, out
            for line in ("/api/ig/bot | account~17 version~5 paused:False ai_down:False suggestions:3 placeholders:1",
                         "/api/ig/suggestions | items[3]", "/api/ig/teach | placeholders:1 items[2]",
                         "/api/ig/coach | busy:False items[2]", "/api/ig/knowledge | content~",
                         "/api/ig/test | active:False items[0]", "/api/ig/settings | groups[4] total:7 changed:2",
                         "/api/ig/logs | items[3] errors:1 warnings:1"):
                assert line in out, line
            for secret in (TOKEN, "+998", "Malika", "malika_01", "Massaj", "talim_akademiyasi", "chegarasi", "claude-sonnet"):
                assert secret not in out
        finally:
            await api.close()
    run(go())
