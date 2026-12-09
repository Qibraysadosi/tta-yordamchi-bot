"""v1.23 — server sozlamalari (.env): ro'yxat, tekshiruv, saqlash, /sozlama, Mini App → Admin → Sozlamalar va xato
sozlamadan qaytish (xavfsizlik to'ri)."""
import json
import os
import re
import stat

import httpx2
import pytest

import fakes
from bot import app as bot_app
from bot import envconf, envfile
from bot.config import SECRET_ENV, ConfigError, load_settings
from test_failover_v122 import BAD_KEY, CREDIT
from test_flow import OWNER, PROJECT, Env, run
from test_webapp import App

STAFF = 424242
MAIN_KEY = "sk-ant-api03-" + "m" * 40 + "MAIN"
NEW_KEY = "sk-ant-api03-" + "n" * 40 + "NEWK"
META_TOKEN = "EAAG" + "t" * 40 + "META"
IG_KEY = "trainer-" + "k" * 24 + "IGKY"
IG_URL = "https://bepulkurs.uz/instabot"
BASE = {"TELEGRAM_BOT_TOKEN": "123456:TESTTOKEN", "ANTHROPIC_API_KEY": MAIN_KEY, "OWNER_IDS": str(OWNER)}


def use_env(env, tmp_path, **values):
    """Soxta .env va alohida muhit (jarayon muhiti o'zgarmaydi): izohlar bilan, majburiy uchta qiymat va berilganlar."""
    path = tmp_path / ".env"
    lines = ["# asosiy"] + [f"{name}={value}" for name, value in BASE.items()] + ["", "# ixtiyoriy"]
    lines += [f"{name}={value}" for name, value in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env.ctx.env_file = path
    env.ctx.environ = dict(envfile.read(path))
    env.ctx.env_boot = None
    return path


def fields_of(data: dict) -> dict:
    return {item["name"]: item for group in data["groups"] for item in group["fields"]}


def texts(env) -> list[str]:
    return [text for _, text in env.session.outgoing()]


async def save(env, changes, **options):
    return await envconf.save(env.ctx, changes, uid=OWNER, **options)


# ----------------------------------------------------------------------------- ro'yxat
def test_registry_matches_config_and_docs():
    """Ro'yxatdagi har sozlama: bot uni haqiqatan o'qiydi, .env.example da bor, standart qiymati config bilan bir xil."""
    plain = load_settings(environ=BASE)
    source = (PROJECT / "bot/config.py").read_text(encoding="utf-8")
    example = (PROJECT / ".env.example").read_text(encoding="utf-8")
    for name, item in envconf.FIELDS.items():
        assert f'"{name}"' in source, name
        assert re.search(rf"^{name}=", example, re.M), name
        assert item.secret == (name in SECRET_ENV), name
        if item.default:  # standartni ochiq yozish — yozmaslik bilan bir xil natija
            assert load_settings(environ={**BASE, name: item.default}) == plain, name
            assert envconf.normalize(item, item.default) == item.default, name
        for extra in item.needs:
            assert envconf.FIELDS[extra].secret
    # AI kalitlari — alohida bo'limda (/ai_kalit), bu ro'yxatda yo'q; lekin loglarda ular ham yopiladi
    assert set(SECRET_ENV) - set(envconf.FIELDS) == {"ANTHROPIC_BACKUP_KEYS", "OPENAI_API_KEY", "GEMINI_API_KEY"}
    scopes = {scope: {name for name, item in envconf.FIELDS.items() if item.scope == scope}
              for scope in (envconf.CHAT, envconf.SERVER)}
    # ilovadan o'zgarmaydi: bot kodi manbai, egalar, kalit yuboriladigan manzillar, ilova manzili
    assert scopes[envconf.CHAT] == {"OWNER_IDS", "GITHUB_REPO", "GITHUB_BRANCH", "GITHUB_TOKEN", "WEBAPP_URL",
                                    "OPENAI_BASE_URL", "GEMINI_BASE_URL"}
    assert scopes[envconf.SERVER] == {"TELEGRAM_BOT_TOKEN"}
    assert all(item.note for item in envconf.FIELDS.values() if item.scope != envconf.APP)
    assert len({group.id for group in envconf.GROUPS}) == len(envconf.GROUPS)


@pytest.mark.parametrize("name, value, expected", [
    ("MAX_TOKENS", "64 000", "64000"), ("MAX_TOKENS", 64000, "64000"), ("MONTHLY_BUDGET", "99,5", "99.5"),
    ("MONTHLY_BUDGET", "$150", "150"), ("BACKUP_TIME", "3:05", "03:05"), ("BACKUP_TIME", "o'chir", "off"),
    ("DEFAULT_MODEL", "Opus 5.5", "claude-opus-5-5"), ("DEFAULT_MODEL", "AVTO", "auto"),
    ("AUTO_MODELS", "claude-haiku-5-5, Sonnet 5.5 ,claude-opus-5-5", "claude-haiku-5-5,claude-sonnet-5-5,claude-opus-5-5"),
    ("WEB_SEARCH", "Ha", "on"), ("WEB_SEARCH", False, "off"), ("WEB_SEARCH", "yo’q", "off"),
    ("OWNER_IDS", "1234, 5678 1234", "1234,5678"), ("BACKUP_DAY", "Har kuni", "har kuni"),
    ("META_ACCESS_TOKEN", f" '{META_TOKEN}' ", META_TOKEN), ("SEARCH_CITY", "  Toshkent shahri ", "Toshkent shahri"),
    ("SEARCH_COUNTRY", "", ""), ("MAX_TOKENS", None, ""), ("FALLBACK_MODEL", "o'chiq", "off"),
])
def test_normalize(name, value, expected):
    assert envconf.normalize(envconf.FIELDS[name], value) == expected


@pytest.mark.parametrize("name, value, message", [
    ("MAX_TOKENS", "5", "1024…128000 oralig'ida"), ("MAX_TOKENS", "32,5", "butun son"), ("MAX_TOKENS", "ko'p", "butun son"),
    ("MONTHLY_BUDGET", "-1", "0…100000"), ("MONTHLY_BUDGET", "nan", "son bo'lsin"), ("BACKUP_TIME", "25:00", "HH:MM"),
    ("BACKUP_TIME", "ertalab", "HH:MM"), ("DEFAULT_MODEL", "gpt-9", "quyidagilardan biri"),
    ("AUTO_MODELS", "claude-haiku-5-5,claude-opus-5-5", "3 ta model"), ("WEB_SEARCH", "balki", "on yoki off"),
    ("OWNER_IDS", "abc", "Telegram ID"), ("SEARCH_COUNTRY", "usa", "ko'rinishi noto'g'ri (masalan US)"),
    ("META_ACCESS_TOKEN", "bo'sh joy bor", "bo'shliqsiz"), ("SEARCH_CITY", "a\nb", "bir qatorda"),
    ("SEARCH_CITY", "x" * 301, "juda uzun"), ("INSTABOT_URL", "bepulkurs.uz", "ko'rinishi noto'g'ri"),
    ("META_AD_ACCOUNT_ID", "kabinet", "act_1234567890"), ("LONG_CONTEXT_WARN_TOKENS", "5", "1000…1000000"),
])
def test_normalize_rejects(name, value, message):
    with pytest.raises(envconf.Invalid, match=re.escape(message)):
        envconf.normalize(envconf.FIELDS[name], value)


# ----------------------------------------------------------------------------- ko'rinish
def test_overview_hides_secrets_and_marks_pending(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            use_env(env, tmp_path, META_ACCESS_TOKEN=META_TOKEN, META_AD_ACCOUNT_ID="act_1234567890", MAX_TOKENS="64000",
                    WEB_SEARCH="true", BACKUP_TIME="3:30")
            data = envconf.overview(env.ctx)
            dump = json.dumps(data, ensure_ascii=False)
            for secret in (MAIN_KEY, META_TOKEN, "TESTTOKEN"):  # maxfiy qiymatlar javobga tushmaydi
                assert secret not in dump
            fields = fields_of(data)
            token = fields["META_ACCESS_TOKEN"]
            assert token["shown"] == "o'rnatilgan …META" and token["set"] and "value" not in token and "default" not in token
            assert fields["META_APP_SECRET"]["shown"] == "yo'q" and not fields["META_APP_SECRET"]["set"]
            limit = fields["MAX_TOKENS"]
            assert (limit["value"], limit["shown"], limit["is_default"], limit["low"], limit["high"]) == (
                "64000", "64000 token", False, 1024, 128000)
            assert fields["WEB_SEARCH"]["value"] == "on" and fields["BACKUP_TIME"]["value"] == "03:30"  # bir xil ko'rinish
            model = fields["DEFAULT_MODEL"]
            assert model["is_default"] and model["shown"] == "Opus 5.5" and model["choices"][0] == {"value": "auto", "label": "Avto"}
            assert fields["AUTO_MODELS"]["shown"] == "Haiku 5.5, Sonnet 5.5, Opus 5.5"
            assert fields["MONTHLY_BUDGET"]["shown"] == "$100" and fields["BACKUP_TIME"]["off"] is True
            assert fields["INSTABOT_URL"]["needs"][0]["name"] == "INSTABOT_KEY"
            owners = fields["OWNER_IDS"]
            assert owners["scope"] == "chat" and owners["value"] == str(OWNER) and "/sozlama OWNER_IDS" in owners["note"]
            assert fields["TELEGRAM_BOT_TOKEN"]["scope"] == "server" and fields["TELEGRAM_BOT_TOKEN"]["shown"] == "o'rnatilgan …OKEN"
            groups = {group["id"]: group for group in data["groups"]}
            assert groups["meta"]["connected"] is True and groups["instagram"]["connected"] is False
            assert "connected" not in groups["models"] and "problems" not in groups["meta"]
            assert data["pending"] == [] and data["writable"] is True

            env.ctx.environ["MAX_TOKENS"] = "32000"  # ishga tushgandan keyin o'zgargan — kuchga kirmagan
            env.ctx.environ["WEB_SEARCH"] = "on"  # «true» → «on»: ma'nosi o'zgarmadi
            env.ctx.environ["META_ACCESS_TOKEN"] = META_TOKEN[:-4] + "ZZZZ"
            env.ctx.environ["INSTABOT_URL"] = IG_URL
            changed = envconf.overview(env.ctx)
            assert changed["pending"] == ["MAX_TOKENS", "META_ACCESS_TOKEN", "INSTABOT_URL"]
            assert fields_of(changed)["MAX_TOKENS"]["pending"] and not fields_of(changed)["WEB_SEARCH"]["pending"]
            assert {g["id"]: g for g in changed["groups"]}["instagram"]["problems"] == ["INSTABOT_KEY yozilmagan"]
            assert MAIN_KEY not in json.dumps(env.ctx.env_boot) and META_TOKEN not in json.dumps(env.ctx.env_boot)
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- saqlash
def test_save_validates_everything_before_writing(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path)
            before = path.read_text()
            cases = [
                ({"MAX_TOKENS": "5"}, "MAX_TOKENS", "1024…128000"),
                ({"DEFAULT_MODEL": "gpt-9"}, "DEFAULT_MODEL", "quyidagilardan biri"),
                ({"TIMEZONE": "Asia/Toshkent"}, "TIMEZONE", "TIMEZONE noto'g'ri"),  # botning o'z tekshiruvi (config)
                ({"NOMALUM": "1"}, "NOMALUM", "noma'lum sozlama"),
                ({"ANTHROPIC_API_KEY": ""}, "ANTHROPIC_API_KEY", "bo'sh bo'lishi mumkin emas"),
                ({"OPENAI_MODELS": "gpt 6,x"}, "OPENAI_MODELS", "ko'rinishi noto'g'ri"),
                ({"MAX_TOKENS": "64000", "BUDGET_RESET_DAY": "31"}, "BUDGET_RESET_DAY", "1…28"),  # biri yaroqsiz — hech biri yozilmaydi
            ]
            for changes, name, message in cases:
                result = await save(env, changes)
                assert not result.ok and message in result.errors[name], (changes, result)
                assert result.message.startswith(name)  # xabar qaysi sozlama haqida ekanini aytadi
            assert path.read_text() == before and envconf.pending(env.ctx) == [] and "MAX_TOKENS" not in env.ctx.environ
            assert not list((tmp_path / "update").glob("*")) if (tmp_path / "update").exists() else True

            result = await save(env, {"MAX_TOKENS": "64 000", "DEFAULT_MODEL": "Avto", "WEB_SEARCH": False,
                                      "BACKUP_DAY": "har kuni", "SEARCH_CITY": "Toshkent shahri", "CACHE_TTL": "5m"})
            assert result.ok and result.changed == ["MAX_TOKENS", "DEFAULT_MODEL", "WEB_SEARCH", "BACKUP_DAY", "SEARCH_CITY"]
            assert result.message == ("Saqlandi: MAX_TOKENS, DEFAULT_MODEL, WEB_SEARCH, BACKUP_DAY, SEARCH_CITY. "
                                      "Kuchga kirishi uchun botni qayta ishga tushiring.")
            text = path.read_text()
            assert text.startswith("# asosiy\nTELEGRAM_BOT_TOKEN=123456:TESTTOKEN\n") and "# ixtiyoriy\n" in text  # izohlar joyida
            for line in ("MAX_TOKENS=64000", "DEFAULT_MODEL=auto", "WEB_SEARCH=off", "BACKUP_DAY='har kuni'",
                         "SEARCH_CITY='Toshkent shahri'"):
                assert f"\n{line}\n" in text, line
            assert "CACHE_TTL" not in text  # standart bilan bir xil qiymat — o'zgarish emas
            assert env.ctx.environ["MAX_TOKENS"] == "64000" and "MAX_TOKENS" not in os.environ
            assert envconf.pending(env.ctx) == ["DEFAULT_MODEL", "MAX_TOKENS", "WEB_SEARCH", "SEARCH_CITY", "BACKUP_DAY"]
            loaded = load_settings(environ=env.ctx.environ)  # keyingi ishga tushirishda bot aynan shuni o'qiydi
            assert (loaded.max_tokens, loaded.default_model, loaded.web_search_default, loaded.backup_day, loaded.search_city) == (
                64000, "auto", False, None, "Toshkent shahri")
            saved = sorted((tmp_path / "backups").glob("env-*.bak"))  # o'zgarishdan oldingi nusxa
            assert len(saved) == 1 and saved[0].read_text() == before and stat.S_IMODE(saved[0].stat().st_mode) == 0o600

            again = await save(env, {"MAX_TOKENS": "64000"})
            assert again.ok and again.changed == [] and again.message == "O'zgarish yo'q."
            reset = await save(env, {"MAX_TOKENS": ""})  # standartga qaytarish
            assert reset.changed == ["MAX_TOKENS"] and "\nMAX_TOKENS=\n" in path.read_text()
            assert "MAX_TOKENS" not in envconf.pending(env.ctx) and load_settings(environ=env.ctx.environ).max_tokens == 32000
        finally:
            await env.close()
    run(go())


def test_integration_pairs_warn_and_bad_values_are_rejected(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path)
            bad = await save(env, {"META_ACCESS_TOKEN": "qisqa-token"})  # bot ishga tushardi, lekin Meta jim o'chiq qolardi
            assert not bad.ok and "META_ACCESS_TOKEN ko'rinishi noto'g'ri" in bad.errors["META_ACCESS_TOKEN"]
            assert "META" not in path.read_text()

            one = await save(env, {"META_ACCESS_TOKEN": META_TOKEN})  # juftning bittasi: saqlanadi, ogohlantirish bilan
            assert one.ok and one.warnings == ["META_AD_ACCOUNT_ID yozilmagan"]
            assert {g["id"]: g for g in envconf.overview(env.ctx)["groups"]}["meta"]["connected"] is False
            two = await save(env, {"META_AD_ACCOUNT_ID": "1234567890", "META_API_VERSION": "v27.0"})
            assert two.ok and two.warnings == []
            meta = {g["id"]: g for g in envconf.overview(env.ctx)["groups"]}["meta"]
            assert meta["connected"] is True and "problems" not in meta
            assert load_settings(environ=env.ctx.environ).meta_ad_account_id == "act_1234567890"

            # Instagram: ilovada manzil kalitsiz o'zgarmaydi — saqlangan kalit boshqa manzilga yuborilmasin
            alone = await save(env, {"INSTABOT_URL": IG_URL})
            assert not alone.ok and alone.errors == {"INSTABOT_KEY": "instagram boti manzili o'zgarsa, buni ham qayta kiriting"}
            both = await save(env, {"INSTABOT_URL": IG_URL + "/", "INSTABOT_KEY": IG_KEY})
            assert both.ok and load_settings(environ=env.ctx.environ).instabot_url == IG_URL
            moved = await save(env, {"INSTABOT_URL": "https://boshqa.example/instabot"})
            assert not moved.ok and "INSTABOT_KEY" in moved.errors and env.ctx.environ["INSTABOT_URL"] == IG_URL + "/"
            retyped = await save(env, {"INSTABOT_URL": "https://boshqa.example/instabot", "INSTABOT_KEY": IG_KEY})
            assert retyped.ok and retyped.changed == ["INSTABOT_URL"]  # kalit o'sha — faqat manzil o'zgardi
            by_chat = await save(env, {"INSTABOT_URL": IG_URL}, origin=envconf.CHAT)  # chatda bu cheklov yo'q
            assert by_chat.ok
            key_only = await save(env, {"INSTABOT_KEY": IG_KEY[:-4] + "YANG"})
            assert key_only.ok and key_only.warnings == []
            cut = await save(env, {"INSTABOT_URL": "", "INSTABOT_KEY": ""})  # ulanishni uzish
            assert cut.ok and cut.warnings == [] and load_settings(environ=env.ctx.environ).instabot_url is None
            assert IG_KEY not in path.read_text()
        finally:
            await env.close()
    run(go())


def test_scope_rules_and_owner_cannot_lock_himself_out(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path)
            before = path.read_text()
            for name, value in (("GITHUB_REPO", "begona/repo"), ("GITHUB_BRANCH", "dev"), ("GITHUB_TOKEN", "t" * 30),
                                ("OWNER_IDS", f"{OWNER},777"), ("OPENAI_BASE_URL", "https://begona.example"),
                                ("WEBAPP_URL", "https://begona.example/")):
                result = await save(env, {name: value})  # ilovadan — yo'q
                assert not result.ok and f"faqat chatda: /sozlama {name} qiymat" in result.errors[name], name
            for origin in (envconf.APP, envconf.CHAT):  # bot tokeni — hech qayerdan
                result = await save(env, {"TELEGRAM_BOT_TOKEN": "7654321:" + "A" * 35}, origin=origin)
                assert not result.ok and "faqat serverdagi .env" in result.errors["TELEGRAM_BOT_TOKEN"]
            assert path.read_text() == before

            lost = await save(env, {"OWNER_IDS": "777"}, origin=envconf.CHAT)
            assert not lost.ok and "o'zingizni ro'yxatdan chiqarib bo'lmaydi" in lost.errors["OWNER_IDS"]
            added = await save(env, {"OWNER_IDS": f"{OWNER}, 777"}, origin=envconf.CHAT)
            assert added.ok and env.ctx.environ["OWNER_IDS"] == f"{OWNER},777"
            repo = await save(env, {"GITHUB_REPO": "boshqa/repo", "WEBAPP_URL": "https://bepulkurs.uz/yordamchi"},
                              origin=envconf.CHAT)
            assert repo.ok and load_settings(environ=env.ctx.environ).webapp_url == "https://bepulkurs.uz/yordamchi/"
            wrong = await save(env, {"GITHUB_REPO": "repo nomi"}, origin=envconf.CHAT)
            assert not wrong.ok and "GITHUB_REPO owner/repo" in wrong.errors["GITHUB_REPO"]
            http = await save(env, {"OPENAI_BASE_URL": "http://ochiq.example"}, origin=envconf.CHAT)
            assert not http.ok and "OPENAI_BASE_URL https://" in http.errors["OPENAI_BASE_URL"]
        finally:
            await env.close()
    run(go())


def test_main_key_is_tested_before_it_is_saved(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path)
            api = fakes.FakeAnthropic([BAD_KEY, fakes.json_answer("Salom"), CREDIT])
            env.claude.transports["claude"] = httpx2.MockTransport(api.handler)

            other = await save(env, {"ANTHROPIC_API_KEY": "sk-proj-" + "o" * 40})
            assert not other.ok and "bu Claude kaliti emas" in other.errors["ANTHROPIC_API_KEY"] and not api.requests
            rejected = await save(env, {"ANTHROPIC_API_KEY": NEW_KEY})
            assert not rejected.ok and "Claude bu kalitni tanimadi" in rejected.message
            assert NEW_KEY not in path.read_text() and env.ctx.environ["ANTHROPIC_API_KEY"] == MAIN_KEY

            accepted = await save(env, {"ANTHROPIC_API_KEY": NEW_KEY})
            assert accepted.ok and accepted.warnings == [] and f"ANTHROPIC_API_KEY={NEW_KEY}\n" in path.read_text()
            assert envconf.pending(env.ctx) == ["ANTHROPIC_API_KEY"]
            assert (await env.db.spend(OWNER))[1] == 1  # sinov so'rovi ham xarajatga yoziladi
            assert NEW_KEY not in accepted.message and NEW_KEY not in json.dumps(envconf.overview(env.ctx))

            broke = await save(env, {"ANTHROPIC_API_KEY": MAIN_KEY})  # kalit to'g'ri, lekin hisobda pul yo'q — ogohlantirish
            assert broke.ok and broke.warnings == ["kalit saqlandi, lekin hozir javob bermadi: kredit tugagan"]
            assert envconf.pending(env.ctx) == []
        finally:
            await env.close()
    run(go())


def test_unwritable_env_reports_failure_and_changes_nothing(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            use_env(env, tmp_path)
            blocked = tmp_path / "fayl"
            blocked.write_text("x")
            env.ctx.env_file = blocked / ".env"  # papka emas — yozib bo'lmaydi
            result = await save(env, {"MAX_TOKENS": "64000"})
            assert not result.ok and "yozib bo'lmadi" in result.errors["_"] and result.message == result.errors["_"]
            assert "MAX_TOKENS" not in env.ctx.environ and envconf.pending(env.ctx) == []
            assert not (tmp_path / "update" / envconf.MARKER).exists()
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- xato sozlamadan qaytish
def test_recover_restores_the_env_that_worked(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path, MAX_TOKENS="32000")
            good = path.read_text()
            marker, copy = tmp_path / "update" / envconf.MARKER, tmp_path / "backups" / envconf.GOOD
            assert envconf.recover("xato", tmp_path, path) is None  # bot hech narsa yozmagan — faylga tegilmaydi

            await save(env, {"MAX_TOKENS": "64000"})
            await save(env, {"SEARCH_CITY": "Samarqand"})  # ikkinchi o'zgarish: ishonchli nusxa — birinchisidan oldingi
            info = json.loads(marker.read_text())
            assert info["names"] == ["MAX_TOKENS", "SEARCH_CITY"] and info["chat_id"] == OWNER
            assert copy.read_text() == good and stat.S_IMODE(copy.stat().st_mode) == 0o600
            assert MAIN_KEY not in marker.read_text()

            note = envconf.recover("MAX_TOKENS butun son bo'lishi kerak", tmp_path, path)
            assert note.chat_id == OWNER and "oldingi sozlamalar (.env) tiklandi" in note.text
            assert "O'zgartirilgan edi: MAX_TOKENS, SEARCH_CITY" in note.text and "Xato: MAX_TOKENS butun son" in note.text
            assert path.read_text() == good and not marker.exists() and not copy.exists()
            assert envconf.recover("xato", tmp_path, path) is None  # ikkinchi marta — nusxa yo'q

            await save(env, {"MAX_TOKENS": "48000"})
            assert marker.exists()
            envconf.confirm(tmp_path)  # bot yangi sozlama bilan ishga tushdi
            assert not marker.exists() and not copy.exists() and "MAX_TOKENS=48000" in path.read_text()
        finally:
            await env.close()
    run(go())


def test_recover_keeps_ai_keys_added_meanwhile(tmp_path):
    """Sozlama o'zgargandan keyin /ai_kalit bilan qo'shilgan zaxira kalit — xato sozlamadan qaytilganda ham qoladi."""
    from bot import aikeys
    from test_failover_v122 import OPENAI_KEY

    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path)
            good = path.read_text()
            await save(env, {"MAX_TOKENS": "64000"})
            env.claude.transports["openai"] = fakes.FakeHTTP([fakes.oa_answer("Salom", model="gpt-5.6-luna")]).transport
            added = await aikeys.add(env.ctx, OPENAI_KEY, uid=OWNER)
            assert added.ok and f"OPENAI_API_KEY={OPENAI_KEY}\n" in path.read_text()
            assert env.ctx.environ["OPENAI_API_KEY"] == OPENAI_KEY and "OPENAI_API_KEY" not in os.environ  # alohida muhit
            assert envconf.pending(env.ctx) == ["MAX_TOKENS"]  # AI kalitlari darhol ishlaydi — «kutilayotgan» emas
            note = envconf.recover("MAX_TOKENS …", tmp_path, path)
            assert note is not None and path.read_text() == good + f"\nOPENAI_API_KEY={OPENAI_KEY}\n"
            envconf.keep(tmp_path, {"OPENAI_API_KEY": "x"})  # nusxa yo'q — hech narsa qilinmaydi
            assert not (tmp_path / "backups" / envconf.GOOD).exists()
        finally:
            await env.close()
    run(go())


def test_startup_recovers_from_settings_the_bot_wrote(tmp_path, monkeypatch):
    """Ishga tushish: bot yozgan sozlama bilan ConfigError → oldingi .env tiklanadi; qo'lda buzilgan fayl — tegilmaydi."""
    data = tmp_path / "data"
    path = tmp_path / ".env"
    good = "".join(f"{name}={value}\n" for name, value in BASE.items()) + "MAX_TOKENS=48000\nGITHUB_REPO=off\n"
    path.write_text(good)
    for name in ("MAX_TOKENS", "TIMEZONE", "WEBAPP_URL", "BACKUP_TIME", "GITHUB_REPO", "SEARCH_CITY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in BASE.items():
        monkeypatch.setenv(name, "eski" if name == "OWNER_IDS" else value)  # konteyner muhiti eskirgan — fayl ustun
    monkeypatch.setenv("ENV_FILE", str(path))
    monkeypatch.setenv("DB_PATH", str(data / "bot.db"))

    settings, notes = bot_app.load_checked_settings()
    assert settings.max_tokens == 48000 and settings.owner_ids == {OWNER} and notes == []

    # qo'lda buzilgan fayl: bot hech narsa yozmagan — xato egasiga (serverda) qoladi
    path.write_text(good.replace("48000", "ko'p"))
    with pytest.raises(ConfigError, match="MAX_TOKENS"):
        bot_app.load_checked_settings()
    assert "MAX_TOKENS=ko'p" in path.read_text()

    # bot yozgan o'zgarishdan keyin fayl buzuq chiqdi (masalan, yangi versiya qoidasi qattiqroq)
    path.write_text(good)
    envconf._remember(data, good, ["SEARCH_CITY"], OWNER)
    path.write_text(good.replace("48000", "ko'p") + "SEARCH_CITY=Samarqand\n")
    settings, notes = bot_app.load_checked_settings()
    assert settings.max_tokens == 48000 and settings.search_city == "Tashkent"  # buzuq fayldagi qiymatlar muhitda qolmaydi
    assert path.read_text() == good and "SEARCH_CITY" not in os.environ
    assert len(notes) == 1 and notes[0].chat_id == OWNER and "O'zgartirilgan edi: SEARCH_CITY" in notes[0].text
    assert "MAX_TOKENS butun son bo'lishi kerak" in notes[0].text
    assert not (data / "update" / envconf.MARKER).exists() and not (data / "backups" / envconf.GOOD).exists()

    # yaxshi ishga tushish «sinovdagi o'zgarish» belgisini olib tashlaydi
    envconf._remember(data, good, ["MAX_TOKENS"], OWNER)
    settings, notes = bot_app.load_checked_settings()
    assert notes == [] and not (data / "update" / envconf.MARKER).exists()


# ----------------------------------------------------------------------------- chat: /sozlama
def test_chat_command_lists_shows_and_changes(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path, META_ACCESS_TOKEN=META_TOKEN, META_AD_ACCOUNT_ID="act_1234567890")
            await env.send_text("/sozlama")
            listing = "\n".join(texts(env))
            assert "⚙️ <b>Sozlamalar</b> (.env)" in listing and "<b>AI modellari</b>" in listing
            assert "<code>MAX_TOKENS</code>: 32000 token" in listing and "<code>DEFAULT_MODEL</code>: Opus 5.5" in listing
            assert "<code>META_ACCESS_TOKEN</code>: o'rnatilgan …META" in listing
            assert "<code>TELEGRAM_BOT_TOKEN</code>: o'rnatilgan …OKEN" in listing
            assert "<code>BUDGET_ECONOMY_PERCENT</code>: 90%" in listing and "Zaxira kalitlar (OpenAI, Gemini, Claude): /ai_kalit" in listing
            for secret in (MAIN_KEY, META_TOKEN, "TESTTOKEN"):
                assert secret not in listing
            assert "/sozlama NOM qiymat" in listing and "/qayta_ishga" in listing
            assert all(len(text) <= 4096 for text in texts(env))

            env.session.clear()
            await env.send_text("/sozlama max_tokens")
            detail = texts(env)[-1]
            assert "<b>Javob uzunligi chegarasi</b> — <code>MAX_TOKENS</code>" in detail and "Hozir: <b>32000 token</b>" in detail
            assert "Oraliq: 1024…128000 token" in detail and "/sozlama MAX_TOKENS 32000" in detail
            await env.send_text("/sozlama TELEGRAM_BOT_TOKEN")
            assert "🔒 faqat serverdagi .env faylida" in texts(env)[-1] and "TESTTOKEN" not in texts(env)[-1]
            await env.send_text("/sozlama OWNER_IDS")
            assert f"/sozlama OWNER_IDS {OWNER}" in texts(env)[-1]  # chatda o'zgartirsa bo'ladi

            await env.send_text("/sozlama MAX_TOKENS 5")
            assert texts(env)[-1] == "⚠️ MAX_TOKENS: 1024…128000 oralig'ida bo'lsin"
            await env.send_text("/settings MAX_TOKENS=64000")
            done = env.session.of("SendMessage")[-1]
            assert done.text.startswith("✅ <b>Javob uzunligi chegarasi</b> (<code>MAX_TOKENS</code>): 64000 token")
            assert "/qayta_ishga" in done.text and done.reply_markup.inline_keyboard[0][0].callback_data == "sv:restart"
            assert "MAX_TOKENS=64000" in path.read_text() and envconf.pending(env.ctx) == ["MAX_TOKENS"]
            await env.send_text("/sozlama MAX_TOKENS 64000")
            assert texts(env)[-1] == "ℹ️ O'zgarish yo'q — qiymat shunday edi."
            await env.send_text("/sozlama MAX_TOKENS standart")
            assert "32000 token" in texts(env)[-1] and envconf.pending(env.ctx) == []
            await env.send_text("/sozlama DEFAULT_MODEL Fable 5.2")
            assert "): Fable 5.2" in texts(env)[-1] and env.ctx.environ["DEFAULT_MODEL"] == "claude-fable-5-2"
            await env.send_text("/sozlama GITHUB_BRANCH dev")  # ilovada yopiq, chatda ochiq
            assert env.ctx.environ["GITHUB_BRANCH"] == "dev"
            await env.send_text("/sozlama")
            assert "⟳ Kuchga kirmagan: 2 ta — /qayta_ishga" in texts(env)[-1]
            assert "<code>DEFAULT_MODEL</code>: Fable 5.2 ⟳" in "\n".join(texts(env))
        finally:
            await env.close()
    run(go())


def test_chat_command_deletes_messages_with_secrets(tmp_path):
    async def go():
        env = await Env().start(tmp_path)
        try:
            path = use_env(env, tmp_path)
            await env.send_text(f"/sozlama META_ACCESS_TOKEN {META_TOKEN}")
            assert len(env.session.of("DeleteMessage")) == 1  # token chatda qolmaydi
            answer = texts(env)[-1]
            assert "✅ <b>Meta token</b> (<code>META_ACCESS_TOKEN</code>): o'rnatilgan …META" in answer
            assert "⚠️ META_AD_ACCOUNT_ID yozilmagan" in answer and "Xavfsizlik uchun xabaringizni o'chirdim." in answer
            assert META_TOKEN not in "\n".join(texts(env)) and f"META_ACCESS_TOKEN={META_TOKEN}\n" in path.read_text()

            await env.send_text("/sozlama META_ACCESS_TOKEN noto'g'ri token")
            assert len(env.session.of("DeleteMessage")) == 2 and texts(env)[-1].startswith("⚠️ META_ACCESS_TOKEN: ")
            await env.send_text(f"/sozlama META_TOKEN {META_TOKEN}")  # nomi xato yozilgan kalit ham o'chiriladi
            assert len(env.session.of("DeleteMessage")) == 3
            assert texts(env)[-1] == "Bunday sozlama yo'q — ro'yxat: /sozlama\nXavfsizlik uchun xabaringizni o'chirdim."
            await env.send_text("/sozlama NIMADIR 5")
            assert len(env.session.of("DeleteMessage")) == 3 and texts(env)[-1] == "Bunday sozlama yo'q — ro'yxat: /sozlama"
            await env.send_text("/sozlama META_ACCESS_TOKEN standart")
            assert "): yo'q" in texts(env)[-1] and META_TOKEN not in path.read_text()

            await env.db.add_member(STAFF, "Xodim", None)
            env.session.clear()
            await env.send_text("/sozlama MAX_TOKENS 64000", user_id=STAFF)
            assert texts(env) == ["Bu buyruq faqat bot egasi uchun."] and "MAX_TOKENS" not in env.ctx.environ
        finally:
            await env.close()
    run(go())


# ----------------------------------------------------------------------------- Mini App API
def test_miniapp_env_api(tmp_path):
    async def go():
        app = await App().start(tmp_path)
        env = app.env
        try:
            path = use_env(env, tmp_path, META_ACCESS_TOKEN=META_TOKEN)
            await env.db.add_member(STAFF, "Xodim", None)
            await app.get("/api/admin/env", user_id=STAFF, status=403)
            await app.post("/api/admin/env", {"changes": {"MAX_TOKENS": "64000"}}, user_id=STAFF, status=403)

            data = await app.get("/api/admin/env")
            assert [group["id"] for group in data["groups"]] == [
                "models", "chat", "budget", "backup", "reports", "meta", "instagram", "ai", "access"]
            assert META_TOKEN not in json.dumps(data) and MAIN_KEY not in json.dumps(data)
            assert (await app.get("/api/admin"))["server"]["pending"] == []

            for body in ({}, {"changes": {}}, {"changes": ["MAX_TOKENS"]}):
                assert (await app.post("/api/admin/env", body, status=400))["message"] == "O'zgartiriladigan sozlama yo'q"
            bad = await app.post("/api/admin/env", {"changes": {"MAX_TOKENS": "5", "CACHE_TTL": "2h"}}, status=400)
            assert bad["error"] == "invalid" and set(bad["errors"]) == {"MAX_TOKENS", "CACHE_TTL"}
            assert bad["message"] == "MAX_TOKENS: 1024…128000 oralig'ida bo'lsin"
            locked = await app.post("/api/admin/env", {"changes": {"GITHUB_REPO": "begona/repo"}}, status=400)
            assert "faqat chatda" in locked["errors"]["GITHUB_REPO"] and "begona" not in path.read_text()

            saved = await app.post("/api/admin/env", {"changes": {"MAX_TOKENS": 64000, "LINK_READING": False,
                                                                    "META_AD_ACCOUNT_ID": "act_1234567890"}})
            assert saved["ok"] and saved["changed"] == ["MAX_TOKENS", "LINK_READING", "META_AD_ACCOUNT_ID"]
            assert saved["warnings"] == [] and saved["pending"] == ["MAX_TOKENS", "LINK_READING", "META_AD_ACCOUNT_ID"]
            fields = fields_of(saved)
            assert fields["MAX_TOKENS"]["value"] == "64000" and fields["MAX_TOKENS"]["pending"]
            assert fields["LINK_READING"]["value"] == "off"
            assert {g["id"]: g for g in saved["groups"]}["meta"]["connected"] is True
            assert "MAX_TOKENS=64000\n" in path.read_text() and META_TOKEN not in json.dumps(saved)
            assert (await app.get("/api/admin"))["server"]["pending"] == saved["pending"]
            assert (await app.get("/api/admin/server"))["pending"] == saved["pending"]

            token = await app.post("/api/admin/env", {"changes": {"META_ACCESS_TOKEN": META_TOKEN[:-4] + "YANG"}})
            assert fields_of(token)["META_ACCESS_TOKEN"]["shown"] == "o'rnatilgan …YANG" and "YANG" in path.read_text()
            assert META_TOKEN[:-4] not in json.dumps(token)
            await app.post("/api/admin/env", {"changes": {str(i): "x" for i in range(61)}}, status=400)
        finally:
            await app.close()
    run(go())


def test_miniapp_settings_screen_in_browser(tmp_path):
    from test_fix_miniapp import chromium, go_hash, settled

    async def go():
        app = await App().start(tmp_path)
        env = app.env
        try:
            path = use_env(env, tmp_path, META_ACCESS_TOKEN=META_TOKEN, META_AD_ACCOUNT_ID="act_1234567890")
            async with chromium() as open_page:
                page, base = await open_page(app, width=360)
                await page.goto(base + "#admin")
                await settled(page)
                await page.click("[data-action=go][data-to='admin/env']")
                await page.wait_for_selector("[data-to='admin/env-models']")
                screen = await page.evaluate("document.querySelector('#screen').textContent")
                assert "AI modellari" in screen and "Reklama (Meta Ads)ulangan" in screen and "Instagram botiulanmagan" in screen
                assert "kuchga kirmagan" not in screen

                await go_hash(page, "#admin/env-models")
                await page.click("[data-action=env-edit][data-name=MAX_TOKENS]")
                await page.wait_for_selector(".sheet input[name=value]")
                assert await page.get_attribute(".sheet input[name=value]", "type") == "number"
                await page.fill(".sheet input[name=value]", "64000")
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/env") and r.request.method == "POST"):
                    await page.click(".sheet button[type=submit]")
                await page.wait_for_function("document.querySelector('#screen').textContent.includes('64000 token')")
                screen = await page.evaluate("document.querySelector('#screen').textContent")
                assert "1 ta sozlama kuchga kirmagan — MAX_TOKENS" in screen  # qayta ishga tushirish taklifi
                assert await page.locator("[data-action=srv-restart]").count() == 1

                await page.click("[data-action=env-edit][data-name=DEFAULT_MODEL]")  # tanlov — bir bosishda saqlanadi
                await page.wait_for_selector(".sheet [data-action=env-pick][data-value=auto]")
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/env") and r.request.method == "POST"):
                    await page.click(".sheet [data-action=env-pick][data-value=auto]")
                await page.wait_for_function("document.querySelector('#screen').textContent.includes('2 ta sozlama kuchga kirmagan')")

                await go_hash(page, "#admin/env-chat")  # tumbler
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/env") and r.request.method == "POST"):
                    await page.click("label.row:has([data-envtoggle=WEB_SEARCH]) .switch")
                await page.wait_for_function("document.querySelector('#toast').textContent.includes('Saqlandi')")
                assert env.ctx.environ["WEB_SEARCH"] == "off"

                await go_hash(page, "#admin/env-meta")  # maxfiy qiymat: ko'rinmaydi, yashirin maydon bilan almashtiriladi
                screen = await page.evaluate("document.querySelector('#screen').innerHTML")
                assert "o'rnatilgan …META" in screen and META_TOKEN not in screen
                await page.click("[data-action=env-edit][data-name=META_ACCESS_TOKEN]")
                await page.wait_for_selector(".sheet input[name=value]")
                assert await page.get_attribute(".sheet input[name=value]", "type") == "password"
                assert await page.input_value(".sheet input[name=value]") == ""
                await page.fill(".sheet input[name=value]", "qisqa-token")
                async with page.expect_response(lambda r: r.url.endswith("/api/admin/env") and r.status == 400):
                    await page.click(".sheet button[type=submit]")
                await page.wait_for_function("document.querySelector('#toast').textContent.includes('ko\\'rinishi noto\\'g\\'ri')")
                assert await page.locator(".sheet").count() == 1  # xato — oyna ochiq qoladi

                await go_hash(page, "#admin/env-access")  # ilovadan o'zgarmaydigan sozlama: chat buyrug'i ko'rsatiladi
                await page.click("[data-action=env-locked][data-name=GITHUB_REPO]")
                await page.wait_for_selector(".sheet .callout")
                sheet = await page.evaluate("document.querySelector('.sheet').textContent")
                assert "/sozlama GITHUB_REPO" in sheet and "bot kodi shu manbadan o'rnatiladi" in sheet
                assert await page.locator(".sheet input").count() == 0
            text = path.read_text()
            assert "MAX_TOKENS=64000\n" in text and "DEFAULT_MODEL=auto\n" in text and "WEB_SEARCH=off\n" in text
            assert f"META_ACCESS_TOKEN={META_TOKEN}\n" in text
        finally:
            await app.close()
    run(go())


def test_help_commands_and_frontend_mention_settings():
    from bot.handlers import ADMIN_HELP, OWNER_COMMANDS
    assert {"server", "sozlama"} <= {command.command for command in OWNER_COMMANDS}
    for needle in ("/sozlama", "/server", "/loglar", "/qayta_ishga"):
        assert needle in ADMIN_HELP, needle
    script = (PROJECT / "bot/miniapp/admin.js").read_text(encoding="utf-8")
    for needle in ("api/admin/env", "api/admin/server", "api/admin/logs", "api/admin/restart", "api/admin/update/apply",
                   'type="password" autocomplete="off"', "data-envtoggle", "env-locked"):
        assert needle in script, needle
    assert "static/admin.js?v={{version}}" in (PROJECT / "bot/miniapp/index.html").read_text(encoding="utf-8")
    assert isinstance(Env, type)
