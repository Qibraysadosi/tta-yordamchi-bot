"""Mini App ekranlarining skrinshotlari: haqiqiy server + soxta Telegram WebApp obyekti (Playwright).

Ishlatish: pip install playwright && playwright install chromium; python scripts/miniapp_shots.py [chiqish papkasi]
Natija: docs/screens/{light,dark}-<ekran>.png, overview-{light,dark}.png (AI bo'limi),
overview-report-{light,dark}.png (bo'lim tanlovi + Hisobotlar bo'limi), overview-admin-{light,dark}.png
(Admin → Server, Loglar, Sozlamalar — v1.23), overview-leads-{light,dark}.png (v1.24) va
overview-instagram-{light,dark}.png, overview-instagram-bot-{light,dark}.png (Instagram bo'limi — v1.21, v1.25)"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import random
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from aiohttp import web  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

from bot import files as filebuild  # noqa: E402
from bot.filestore import FileStore  # noqa: E402
from bot.webapp import WebApp  # noqa: E402
from test_flow import OWNER, Env  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "docs" / "screens"))
TOKEN = "123456:TESTTOKEN"

LIGHT = {
    "bg_color": "#ffffff", "secondary_bg_color": "#efeff4", "section_bg_color": "#ffffff", "text_color": "#000000",
    "hint_color": "#8e8e93", "link_color": "#3390ec", "button_color": "#3390ec", "button_text_color": "#ffffff",
    "section_header_text_color": "#6d6d72", "subtitle_text_color": "#8e8e93", "destructive_text_color": "#ff3b30",
    "section_separator_color": "#c8c7cc", "header_bg_color": "#efeff4",
}
DARK = {
    "bg_color": "#1c1c1d", "secondary_bg_color": "#000000", "section_bg_color": "#1c1c1d", "text_color": "#ffffff",
    "hint_color": "#98989e", "link_color": "#3e88f7", "button_color": "#3e88f7", "button_text_color": "#ffffff",
    "section_header_text_color": "#8d8e93", "subtitle_text_color": "#98989e", "destructive_text_color": "#ef5b5b",
    "section_separator_color": "#3d3d3f", "header_bg_color": "#1c1c1d",
}


def init_data(user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())), "query_id": "AAEqq",
        "user": json.dumps({"id": user_id, "first_name": "Shohrux", "username": "shohrux"}, separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def mock_script(scheme: str) -> str:
    params = DARK if scheme == "dark" else LIGHT
    return f"""
    (() => {{
      const params = {json.dumps(params)};
      const apply = () => {{ const root = document.documentElement; for (const [k, v] of Object.entries(params)) root.style.setProperty('--tg-theme-' + k.replace(/_/g, '-'), v); }};
      if (document.documentElement) apply(); else document.addEventListener('DOMContentLoaded', apply);
      const noop = () => {{}};
      window.Telegram = {{ WebApp: {{
        initData: {json.dumps(init_data(OWNER))}, colorScheme: {json.dumps(scheme)}, themeParams: params,
        ready: noop, expand: noop, close: noop, onEvent: noop, offEvent: noop, setHeaderColor: noop, setBackgroundColor: noop,
        disableVerticalSwipes: noop, openLink: noop, downloadFile: noop,
        BackButton: {{ show: noop, hide: noop, onClick: noop }},
        HapticFeedback: {{ impactOccurred: noop, notificationOccurred: noop }},
      }} }};
    }})();
    """


async def seed(env: Env, store: FileStore) -> None:
    db = env.db
    questions = [
        ("Hokimiyatga xat: o'quv markazi uchun bino ajratish so'rovi", "Hurmatli Abdullayev! ..."),
        ("Instagram post: Excel kursi 15-oktabrdan boshlanadi", "📊 Excel kursiga yozilish boshlandi! ..."),
        ("Shartnoma bo'yicha tomonlar majburiyatlarini tushuntir", "Shartnomaga ko'ra ..."),
        ("Sentabr oyi hisobotini Word qilib ber", "Hisobot tayyor — faylda 4 bo'lim bor."),
        ("Bandlik bo'limi uchun oylik hisobot jadvali", "Jadval Excel ko'rinishida yuborildi."),
        ("Meta reklama matni: bepul kompyuter savodxonligi kursi", "Variant 1: ..."),
    ]
    conv = 1
    for i, (q, a) in enumerate(questions, 1):
        await db.add_turn(OWNER, conv, [{"type": "text", "text": q}], a)
        if i in (1, 3):
            await db.add_turn(OWNER, conv, [{"type": "text", "text": "Rahmat, qisqaroq variant ham ber"}], "Qisqa variant: ...")
        conv += 1
    await env.ctx.user_settings(OWNER)
    await db.update_settings(OWNER, conv_id=4, mode="rasmiy_xat", effort="high")
    # xarajat: oxirgi 30 kun
    rnd = random.Random(7)
    now = datetime.now(timezone.utc)
    for day in range(30):
        stamp = now - timedelta(days=29 - day)
        for _ in range(rnd.randint(0, 6) if day % 7 else rnd.randint(0, 2)):
            model = rnd.choice(["claude-opus-5-5", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-1"])
            cost = {"claude-opus-5-5": 0.32, "claude-sonnet-5-5": 0.09, "claude-haiku-5-5": 0.01, "claude-fable-5-1": 0.9}[model] * rnd.uniform(0.3, 2.2)
            await db._conn.execute(
                "INSERT INTO usage_log (user_id, model, input, output, cost, created_at) VALUES (?, ?, 3000, 800, ?, ?)",
                (OWNER, model, round(cost, 5), stamp.strftime("%Y-%m-%dT%H:%M:%S")),
            )
    await db._conn.commit()
    await db.add_member(555, "Dilnoza", "dilnoza_a")
    await db.add_member(556, "Jasur", None)
    await db.log_usage(555, "claude-sonnet-5-5", {"input": 2000, "output": 500}, 0.41)
    await db.log_usage(556, "claude-haiku-5-5", {"input": 2000, "output": 500}, 0.05)
    await db.add_template(OWNER, "Instagram post", "Shu mavzuda Instagram post yoz: sarlavha, matn, 5 ta heshteg")
    await db.add_template(OWNER, "Rasmiy xat", "TKHTA nomidan rasmiy xat yoz. Mavzu: ")
    await db.set_config("password_hash", "x")
    docx = filebuild.build_docx("# Hisobot\n\nSentabr", "Sentabr hisoboti")
    xlsx = filebuild.build_xlsx([{"name": "Hisobot", "columns": ["Kurs", "Soni"], "rows": [["Excel", 24], ["Kompyuter", 31]]}])
    pptx = filebuild.build_pptx([{"title": "Kirish", "bullets": ["bir", "ikki"]}], "Taqdimot")
    pdf = filebuild.build_pdf("Matn", "Bildirishnoma")
    png = filebuild.build_chart({"type": "bar", "title": "Sotuv", "labels": ["Yan", "Fev"], "series": [{"values": [1, 2]}]})
    for name, data, cid in [("Sentabr_hisoboti.docx", docx, 4), ("Bandlik_hisobot_jadvali.xlsx", xlsx, 5), ("Excel_kursi_taqdimot.pptx", pptx, 2),
                            ("Bildirishnoma.pdf", pdf, 1), ("Kurslar_dinamikasi.png", png, 5)]:
        await store.save(OWNER, cid, name, data, None)
    # ikkinchi kundagi fayl
    await db._conn.execute("UPDATE files SET created_at = ? WHERE id <= 2", ((now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S"),))
    await db._conn.commit()
    backups = env.ctx.updater.backups_dir
    backups.mkdir(parents=True, exist_ok=True)
    import shutil
    target = backups / "20261011-031500-v1.4.0"
    shutil.copytree(env.app_dir / "bot", target / "bot")
    shutil.copytree(env.app_dir / "prompts", target / "prompts")
    shutil.copy2(env.app_dir / "requirements.txt", target / "requirements.txt")
    (target / "VERSION").write_text("1.4.0\n")
    (env.app_dir / "VERSION").write_text("1.5.0\n")
    # v1.22: zaxira AI kalitlari (soxta — hech qayerga so'rov ketmaydi) va ularning sarfi
    from bot.models import Usage
    import fakes
    for kind, key in (("openai", "sk-proj-" + "x" * 36 + "7Q2k"), ("gemini", "AIzaSy" + "y" * 29 + "Mx4d")):
        env.claude.transports[kind] = fakes.FakeHTTP([]).transport
        env.claude.add_backup(kind, key)
    openai = env.claude.chain.backups[0]
    openai.ok, openai.last_ok_at = 12, time.time() - 3600
    for cost in (0.21, 0.08, 0.34):
        await db.log_usage(OWNER, "x", Usage({"input": 9000, "output": 1200}, model="gpt-6.2-sol", provider=openai.tag), cost)


async def seed_admin(env: Env, tmp: Path) -> None:
    """v1.23 — Admin → Server, Loglar, Sozlamalar: soxta .env (qiymatlar o'ylab topilgan), loglar buferi."""
    import logging
    from zoneinfo import ZoneInfo

    from bot import envconf, envfile, logbuf

    env_file = tmp / ".env"
    env_file.write_text(
        "TELEGRAM_BOT_TOKEN=123456:TESTTOKEN\nANTHROPIC_API_KEY=" + "sk-ant-" + "a" * 30 + "Kp3w" + f"\nOWNER_IDS={OWNER}\n"
        "DEFAULT_MODEL=auto\nMONTHLY_BUDGET=100\nBUDGET_ECONOMY_PERCENT=85\nADVICE_EFFORT=medium\n"
        "META_ACCESS_TOKEN=" + "EAAG" + "m" * 40 + "x9Tz" + "\nMETA_AD_ACCOUNT_ID=act_1234567890\n"
        "INSTABOT_URL=https://bepulkurs.uz/instabot\nINSTABOT_KEY=" + "k" * 28 + "b7Qe" + "\n"
        "WEBAPP_URL=https://bepulkurs.uz/yordamchi/\nGITHUB_REPO=Qibraysadosi/tta-yordamchi-bot\n", encoding="utf-8")
    env.ctx.env_file = env_file
    env.ctx.environ = dict(envfile.read(env_file))
    env.ctx.env_boot = envconf.snapshot(env.ctx.environ)
    logs = logbuf.LogBuffer()
    logs.tz = ZoneInfo("Asia/Tashkent")
    now = time.time()
    samples = [
        (-9000, logging.WARNING, "bot.reports.ads", "Meta Ads: so'rov chegarasi — 60 soniyadan keyin qayta uriniladi", True),
        (-8700, logging.INFO, "bot.handlers", "Qayta ishga tushirish so'raldi (213370688): MAX_TOKENS", True),
        (-8640, logging.INFO, "bot", "Bot ishga tushdi: @TTA_yordamchi_bot · v1.5.0 · standart model: Avto · egalari: 213370688", False),
        (-8639, logging.INFO, "bot", "Zaxira AI: OpenAI …7Q2k, Gemini …Mx4d", False),
        (-7200, logging.INFO, "bot.reports.service", "Kunlik hisobot yuborildi: 2 ta guruh, 26 ta lid", False),
        (-5400, logging.WARNING, "bot.providers", "Claude (asosiy) javob bermadi: server band (529) — OpenAI …7Q2k ga o'tildi", False),
        (-5330, logging.INFO, "bot.providers", "Claude (asosiy) yana ishlayapti — bot unga qaytdi", False),
        (-2400, logging.ERROR, "bot.reports.vouchers",
         "Vaucher rasmini o'qishda xato\nTraceback (most recent call last):\n  File \"/app/bot/reports/vouchers.py\", line 412, in _read\n"
         "    data = json.loads(text)\njson.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)", False),
        (-900, logging.WARNING, "bot.links", "Havolani o'qib bo'lmadi (403): https://example.uz/yangilik/1284", False),
        (-120, logging.INFO, "bot.scheduler", "GitHub tekshiruvi: yangi versiya yo'q (v1.5.0)", False),
    ]
    for offset, level, name, text, old in samples:
        logs._add(now + offset, level, name, text, old)
    env.ctx.logs = logs
    from bot.github import GitHubClient
    env.ctx.github = GitHubClient("Qibraysadosi/tta-yordamchi-bot", None, "main")  # so'rov yuborilmaydi — faqat ko'rinish


async def seed_reports(env: Env) -> None:
    """Hisobotlar bo'limi: lidlar va rahbarlar guruhi, operatorlar, bir kunlik lidlar, reaksiyalar, tahlil qilingan izohlar."""
    from bot.reports.store import iso
    from test_reports import LEADERS, LEADS, WED, AdminSession, Group, local, person, ts

    env.session = AdminSession()
    env.bot.session = env.session
    reports = env.ctx.reports
    reports.now = lambda: local(WED, "16:40")
    await reports.ensure()
    await env.db.set_config("report:since", "2026-10-01T00:00:00")
    await reports.followups.sync()  # v1.24: shundan keyingi belgilar qayta qo'ng'iroq navbatiga tushadi
    store = reports.store
    g = Group(env)
    await g.join(LEADS, "KOMMENTARIYA TA LIDLAR", status="administrator")
    await g.join(LEADERS, "TTA rahbarlar")
    await store.set_group_roles(LEADS, ["leads"])
    await store.set_group_admin(LEADS, True)
    await store.set_group_roles(LEADERS, ["leaders"])
    team = [(601, "Malika", "malika_op"), (602, "Sardor", "sardor_op"), (603, "Nilufar", "nilufar_op"), (604, "Jasur", "jasur_op")]
    for _, name, username in team:  # Nilufar — administrator (v1.11)
        await store.add_person("operator", username=username, user_id=None, name=name,
                               title="admin" if username == "nilufar_op" else "")
    await store.add_person("leader", username="dilshod_tta", user_id=None, name="Dilshod aka")
    await store.add_person("staff", username="baxtiyor_smm", user_id=None, name="Baxtiyor", title="Marketing")  # v1.12
    await store.add_person("excluded", username="shohrux", user_id=None, name="Shohrux")
    extra = (605, "Aziz", "aziz_admin")  # ro'yxatda yo'q, lekin qo'ng'iroq qilgan
    boss = (606, "Dilshod", "dilshod_tta")  # rahbar ham lidni belgilagan — alohida qatorda sanaladi
    smm = (607, "Baxtiyor", "baxtiyor_smm")  # boshqa bo'lim (Marketing)
    courses = ["Kompyuter savodxonligi", "Massaj", "Ingliz tili", "Excel", "Grafik dizayn", "Buxgalteriya"]
    names = ["Aziza", "Bobur", "Dilnoza", "Eldor", "Feruza", "G'ayrat", "Hilola", "Islom", "Jamshid", "Kamola", "Laziz",
             "Madina", "Nodir", "Oydin", "Rustam", "Sevara", "Tohir", "Umida", "Xurshid", "Yulduz", "Zafar", "Shahnoza",
             "Sardorbek", "Mohira", "Behruz", "Gulnoza"]
    districts = ["Chilonzor", "Yunusobod", "Sergeli", "Olmazor", "Qibray", "Yashnobod"]
    statuses = ["👍", "👍", "👍", "👎", "👎", "🆒", "🆒", "🆒", "🤔", "🤝"]
    notes = {"👎": [("Narxi qimmat ekan dedi", "narxi qimmat"), ("Uzoq ekan, yaqinroq filial so'radi", "uzoq"),
                    ("Hozir vaqti yo'q", "vaqti yo'q"), ("Narxini eshitib o'ylanib qoldi, qimmat dedi", "narxi qimmat")],
             "🤔": [("Oilasi bilan maslahatlashib aytaman dedi", None)]}
    rnd = random.Random(11)
    for i, name in enumerate(names):
        day, minutes = (WED, 8 * 60 + 25 + i * 17) if i > 2 else (WED - timedelta(days=1), 19 * 60 + 20 + i * 25)
        when = ts(day, f"{minutes // 60:02d}:{minutes % 60:02d}")
        card = (f"Ism: {name} {rnd.choice(['Karimova', 'Toshmatov', 'Rahimova', 'Aliyev', 'Yusupova'])}\n"
                f"Telefon raqami: +998 9{rnd.randint(0, 9)} {rnd.randint(100, 999)}-{rnd.randint(10, 99)}-{rnd.randint(10, 99)}\n"
                f"Yoshi: {rnd.randint(17, 45)}\nTumani: {rnd.choice(districts)}\nKurs: {rnd.choice(courses)}")
        lead = await g.post(card, when)
        if i >= len(names) - 3:
            continue  # oxirgi lidlar hali belgilanmagan
        uid, op_name, username = (extra if i in (5, 14) else boss if i in (9, 17) else smm if i == 11
                                  else rnd.choice(team))
        status = rnd.choice(statuses)
        user = person(uid, op_name, username)
        await g.react(lead["message_id"], user, status, when + rnd.randint(4, 40) * 60)
        if status in notes and rnd.random() < 0.8:
            text, reason = rnd.choice(notes[status])
            await g.comment(lead, user, text, when + 45 * 60)
            row = await store._one("SELECT MAX(id) AS id FROM rp_events WHERE kind = 'comment'")
            callback = "ertaga 10:00" if status == "🤔" else None
            await store.save_analysis(row["id"], is_call=True, status=status, reason=reason, callback=callback)
    for i, name in enumerate(("Otabek Salimov", "Zarina Qodirova")):  # oldingi kunlarda tushib, hali belgilanmagan (v1.24.1)
        await g.post(f"Ism: {name}\nTelefon raqami: +998 9{i} 555-0{i}-1{i}\nYoshi: 2{i + 3}\nTumani: Sergeli\nKurs: Excel",
                     ts(WED - timedelta(days=2), f"1{i}:15"))
    await store.commit()
    await reports.followups.sync()
    for uid in (601, 602, 604):  # botni ochgan operatorlar (Nilufar hali «Start» bosmagan — v1.24.1 eslatmasi ko'rinsin)
        await store.set_dm_ok(uid)
    await seed_leads_extras(env)
    # vazifalar: turli holatlar (kutilmoqda, so'raldi, «Yo'q», javobsiz, muddati o'tgan, bajarilgan)
    office = -1004444444444
    await g.join(office, "TTA jamoasi")
    await store.set_group_roles(office, ["tasks"])
    tasks = reports.tasks
    now = local(WED, "16:40")
    plan = [
        ("Malika", "malika_op", 601, "Oylik hisobotni Word'da topshirish", local(WED, "18:00"), None, {}),
        ("Sardor", "sardor_op", 602, "Yangi lidlar bazasini Excel'ga ko'chirish", local(WED, "12:00"), None, {"asks": 1}),
        ("Nilufar", "nilufar_op", 603, "Shartnomalarni tekshirib, imzoga tayyorlash", local(WED, "10:00"), None, {"no_count": 2}),
        ("Jasur", "jasur_op", 604, "Kurs jadvalini yangilash", local(WED, "09:30"), None, {"asks": 3, "escalated": 1}),
        ("Malika", "malika_op", 601, "Har dushanba lidlar ro'yxatini tekshirish", local(WED - timedelta(days=2), "10:00"),
         "weekly:0", {}),
        ("Dilshod aka", "dilshod_tta", None, "Hamkorlik shartnomasi bo'yicha uchrashuv", local(WED + timedelta(days=2), "15:00"), None, {}),
    ]
    from bot.reports.tasks import Assignee
    for name, username, uid, text, due, repeat, extra in plan:
        task = await tasks.store.create(
            poll_chat=office, creator_id=OWNER, assignee_id=uid, assignee_username=username, assignee_name=name,
            text=text, due_at=iso(due), due_set=1, repeat=repeat, next_ask_at=iso(due),
        )
        if extra:
            await tasks.store.update(task.id, **extra)
    done = await tasks.create(creator_id=OWNER, assignee=Assignee(602, "sardor_op", "Sardor"), text="Zalni seminar uchun tayyorlash",
                              due=local(WED, "11:00"), repeat=None, poll_chat=office, now=now)
    await tasks.store.update(done.id, status="done", done_at=iso(local(WED, "10:40")), done_by=602)
    # arxiv (v1.9): o'tgan haftalar yuborilgan, kechagi kundalik va kunlik hisobot
    from bot.reports.archive import WEEK, Period
    await env.db.set_config("report:archive_since", "2026-10-01T00:00:00")
    archive = reports.archive
    for monday, calls, positive, new, unmarked in ((date(2026, 10, 12), 286, 79, 301, 14), (date(2026, 10, 5), 251, 64, 270, 22)):
        summary = {"calls": calls, "positive": positive, "positive_pct": round(positive * 100 / calls), "positive_emoji": "👍",
                   "positive_label": "keladi", "new_leads": new, "unmarked": unmarked, "tasks_due": 9, "tasks_done": 7,
                   "tasks_on_time": 6, "tasks_open": 2, "top": [["Malika", 88, 27], ["Sardor", 74, 19]], "period": ""}
        await archive.store.save_export(Period(WEEK, monday, monday + timedelta(days=6), None, None, False), summary, sent=True)
    tuesday = WED - timedelta(days=1)
    await archive.store.save_journal(tuesday.isoformat(), await archive.journal_text(local(tuesday, "20:00")))
    await reports.check_daily(env.bot, local(tuesday, "19:05"))


async def seed_leads_extras(env: Env) -> None:
    """v1.24: vaucher guruhi (AI ajratgan odamlar) va Meta Ads (soxta provayder, kesimlar bilan)."""
    from test_ads_segments_v120 import SegFake
    from test_ads_v116 import connect
    from test_reports import WED, person, ts
    from test_vouchers_v114 import Vouchers, answer

    reports = env.ctx.reports
    v = Vouchers(env)
    g_title = "TTA vaucherlar"
    from test_reports import Group
    from test_vouchers_v114 import VOUCHERS
    await Group(env).join(VOUCHERS, g_title, status="administrator")
    await reports.store.set_group_roles(VOUCHERS, ["vouchers"])
    await reports.store.set_group_admin(VOUCHERS, True)
    malika, sardor, nilufar = person(601, "Malika", "malika_op"), person(602, "Sardor", "sardor_op"), person(603, "Nilufar", "nilufar_op")
    people = [
        (malika, "10:05", {"name": "Karimova Aziza Baxtiyor qizi", "phone": "901234567", "course": "Kompyuter savodxonligi",
                           "district": "Chilonzor", "pinfl": "31203851230045", "voucher_no": "261-190757"}),
        (sardor, "10:40", {"name": "Toshmatov Bobur Anvar o'g'li", "phone": "937654321", "course": "Massaj", "district": "Yunusobod"}),
        (malika, "11:20", {"name": "Rahimova Dilnoza", "phone": "998887766", "course": "Ingliz tili", "district": "Sergeli"}),
        (nilufar, "12:10", {"name": "Aliyev Eldor Sobir o'g'li", "phone": "951112233", "course": "Excel", "district": "Olmazor"}),
        (sardor, "13:30", {"name": "Yusupova Feruza", "phone": "909990011", "course": "Grafik dizayn", "district": "Qibray"}),
        (malika, "14:15", {"name": "Hilola"}),
    ]
    posts = []
    for user, hhmm, data in people:
        posts.append(await v.say(user, ts(WED, hhmm), f"{data['name']} — vaucherga yuborildi"))
        env.api.responses.append(answer("voucher", data))
    await v.say(nilufar, ts(WED, "15:00"), "tasdiqlandi", reply=posts[0])
    env.api.responses.append(answer("update", {"status": "approved"}))
    await v.say(nilufar, ts(WED, "15:20"), "rad etildi, ish haqi ko'rinmayapti", reply=posts[1])
    env.api.responses.append(answer("update", {"status": "rejected", "note": "ish haqi ko'rinmayapti"}))
    await reports.vouchers.drain(env.bot)
    connect(env, SegFake())


class DemoInstabot:
    """Skrinshotlar uchun soxta Instagram boti: testdagi FakeInstabot + ko'rgazmali ma'lumot (hammasi o'ylab topilgan)."""

    def __new__(cls):
        from test_instagram_v121 import TS, FakeInstabot
        from test_reports import WED, local

        class Demo(FakeInstabot):
            async def logs(self):
                return ["21.10 09:12:40 WARN instagram: Meta chegarasi yaqin: so'rovlarning 80% i ishlatildi",
                        "21.10 11:05:17 ERRO handlers: javob yuborilmadi | ClientError: ulanish uzildi (qayta uriniladi)",
                        "21.10 11:05:49 WARN resilience: Claude javobi 28 soniya kechikdi",
                        "21.10 14:31:02 WARN poller: komment tekshiruvi kechikdi (Instagram 12 soniya javob bermadi)"]

            async def daily(self, days):
                rows = [(4, 1), (6, 2), (9, 2), (7, 1), (11, 3), (5, 1), (3, 0), (8, 2), (12, 4), (10, 3), (14, 5), (9, 2), (8, 2), (12, 4)]
                first = WED.toordinal() - len(rows) + 1
                return [{"day": type(WED).fromordinal(first + i).strftime("%d.%m"), "conversations": c, "leads": n,
                         "comments": c // 2, "bot_messages": c * 3, "operator_messages": 1} for i, (c, n) in enumerate(rows)]

            async def conversations(self):
                rows = await super().conversations()
                return rows + [
                    {"ig_user_id": "555", "username": "dilnoza.r", "name": "Dilnoza", "last_seen": TS - 9000,
                     "last_message": "Kompyuter kursi qachon boshlanadi?", "last_role": "user", "waiting": False,
                     "human": False, "lead": False},
                    {"ig_user_id": "666", "username": "", "name": "Bekzod", "last_seen": TS - 20000, "blocked": True,
                     "last_message": "Reklama joylaysizmi?", "last_role": "user", "waiting": False, "human": False,
                     "lead": False}]

        demo = Demo()
        demo.waiting = 2  # pauza paytida yozgan mijozlar — «Umumiy» ekranidagi eslatma
        at = local(WED, "16:40").timestamp()
        demo.suggest[0]["created_at"] = at - 5400
        demo.suggest.append({"id": 14, "kind": "fact", "section": "Hujjatlar", "created_at": at - 900, "source": "eski suhbatlar",
                             "text": "Ro'yxatdan o'tish uchun pasport va ishsizlik ma'lumotnomasi kerak", "why": "5 ta mijoz so'radi"})
        demo.history = [
            {"role": "user", "content": "Massaj kursi 3 oy davom etadi, haftada 3 marta", "created_at": at - 3600},
            {"role": "assistant", "content": "✅ «Kurslar» bo'limini yangiladim: massaj — 3 oy, haftada 3 marta.", "created_at": at - 3580},
            {"role": "user", "content": "Narx so'rashsa, avval qaysi kurs kerakligini aniqlashtir", "created_at": at - 1200},
            {"role": "assistant", "content": "✅ «Uslub» bo'limiga qo'shdim: narx savolida avval kurs aniqlanadi, keyin bepul "
                                             "ekanligi (vaucher bilan) aytiladi.", "created_at": at - 1180}]
        demo.kb = ("# TTA bilimlar bazasi\n\n## Kurslar\n- Buxgalteriya — 3 oy, haftada 3 marta\n- Massaj — 3 oy, haftada 3 marta\n"
                   "- Kompyuter savodxonligi — TO'LDIRING\n\n## Narx\n- Kurslar bepul: davlat vaucheri bilan\n"
                   "- Vaucher bandlik bo'limidan olinadi\n\n## Manzil\n- Toshkent, Yashnobod tumani\n- Ish vaqti: 9:00–18:00\n\n"
                   "## Uslub\n- Qisqa va samimiy yozing\n- Narx savolida avval kurs aniqlanadi")
        demo.coach_reports = [
            {"id": 2, "kind": "weekly", "days": 7, "created_at": at - 86400,
             "text": "📈 Haftalik maslahat\n\n1. Narx savoliga javob 4 daqiqada ketmoqda — «Tayyor javoblar»ga qisqa javob qo'shing.\n"
                     "2. 12 ta suhbatda mijoz telefon qoldirmadi: javob oxirida raqam so'ralsin.\n"
                     "3. «Kompyuter kursi qachon?» savoli 6 marta keldi — bazada sana yo'q."},
            {"id": 1, "kind": "manual", "days": 14, "created_at": at - 6 * 86400,
             "text": "1. Kechki 20:00–23:00 da yozganlar ertalabgacha javob olmayapti.\n2. Lidlarning 40% i «ko'tarmadi» holatida."}]
        demo.test = [
            {"role": "user", "content": "Assalomu alaykum, massaj kursi qancha turadi?"},
            {"role": "assistant", "content": "Va alaykum assalom! Massaj kursimiz bepul — davlat vaucheri bilan o'qiysiz. "
                                             "Kurs 3 oy davom etadi. Telefon raqamingizni qoldirasizmi?"}]

        def setting(key, label, group, kind, value, default=None, changed=False):
            return {"key": key, "label": label, "group": group, "kind": kind, "value": value, "raw": value == "ha" if kind == "bool" else value,
                    "default": value if default is None else default, "changed": changed}
        demo.rt = [
            setting("model", "Mijozlarga javob beradigan Claude modeli", "Claude", "model", "claude-sonnet-5-5"),
            setting("zaxira_model", "Asosiy model band/limitda bo'lsa ishlatiladigan model (bo'sh — yo'q)", "Claude", "model", "claude-haiku-5-5", "—", True),
            setting("kunlik_limit", "Kuniga eng ko'p AI javob (0 — cheklovsiz)", "Limitlar", "int", "300"),
            setting("mijoz_limiti", "Bitta mijozga kuniga eng ko'p javob", "Limitlar", "int", "30"),
            setting("ish_vaqti", "Ish vaqti (masalan 09:00-18:00; bo'sh — ko'rsatilmagan)", "Ish tartibi", "hours", "09:00-18:00", "—", True),
            setting("ish_kunlari", "Ish kunlari (1-6 yoki 1,2,3,4,5; Du=1 … Ya=7)", "Ish tartibi", "str", "1-6"),
            setting("operator_pauza", "Operator yozgach bot shuncha soat jim turadi", "Ish tartibi", "float", "4"),
            setting("hisobot_soati", "Kunlik hisobot soati (-1 — o'chiq)", "Hisobot", "int", "20"),
            setting("tugmalar", "Javob ostida tez tanlov tugmalari", "Imkoniyatlar", "bool", "ha"),
            setting("rasm", "Mijoz yuborgan rasmni ko'rish", "Imkoniyatlar", "bool", "ha"),
            setting("bolib_yozish", "Uzun javobni 2–3 ta alohida xabar qilib yuborish", "Imkoniyatlar", "bool", "yo'q", "ha", True),
            setting("spam_yashirish", "Spam/haqorat kommentlarni yashirish", "Imkoniyatlar", "bool", "ha")]
        return demo


async def seed_instagram(env: Env) -> None:
    """Instagram bo'limi (v1.21, v1.25): soxta Instagram boti ulanadi."""
    ig = env.ctx.reports.instagram
    ig.provider = DemoInstabot()
    ig.forget()


async def main() -> None:
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="miniapp-shots-"))
    env = await Env().start(tmp, webapp_url="https://bepulkurs.uz/yordamchi/")
    store = FileStore(env.db, tmp / "data" / "files", 50 * 1024 * 1024)
    env.ctx.files = store
    await seed(env, store)
    await seed_admin(env, tmp)
    await seed_reports(env)
    await seed_instagram(env)
    webapp = WebApp(env.ctx, env.bot)
    runner = web.AppRunner(webapp.app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}/"
    OUT.mkdir(parents=True, exist_ok=True)

    screens = [("home", "#home"), ("history", "#history"), ("conversation", "#history/1"), ("files", "#files"), ("stats", "#stats"),
               ("admin", "#admin"), ("admin-ai", "#admin/ai")]
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch()
        except Exception:  # noqa: BLE001 — Playwright brauzeri o'rnatilmagan: tizimdagi Chrome (CHROME_PATH)
            import os
            browser = await pw.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/google-chrome"))
        for scheme in ("light", "dark"):
            context = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, bypass_csp=True)
            await context.route("**/telegram.org/**", lambda route: asyncio.ensure_future(route.abort()))
            await context.add_init_script(mock_script(scheme))
            page = await context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            for name, route_hash in screens:
                print(scheme, name, flush=True)
                await page.goto(base + route_hash, timeout=15000)
                await page.wait_for_timeout(600)
                await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
                await page.wait_for_timeout(250)
                await page.screenshot(path=str(OUT / f"{scheme}-{name}.png"))
            # sheet: model tanlash
            await page.goto(base + "#home")
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("[data-action='pick-model']")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-model.png"))
            # AI kalitlari (v1.22): asosiy kalit ishlamayotgan holat, kalit paneli va kalit qo'shish
            main = env.claude.chain.main
            main.down_until, main.down_kind = env.claude.chain.clock() + 1500, "credits"
            main.down_short = "kredit tugagan"
            await page.goto(base + "#admin/ai")
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.wait_for_timeout(250)
            await page.screenshot(path=str(OUT / f"{scheme}-admin-ai-down.png"))
            await page.click("[data-action='ai-open'] >> nth=1")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-ai-key.png"))
            await page.goto(base + "#admin")
            await page.goto(base + "#admin/ai")
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("[data-action='ai-add']")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-ai-add.png"))
            main.down_until, main.down_kind, main.down_short = 0.0, "", ""
            # v1.23 — Admin → Server, Loglar, Sozlamalar
            for name, route_hash in ADMIN_SCREENS:
                print(scheme, name, flush=True)
                await page.goto(base + "#admin")
                await page.goto(base + route_hash, timeout=15000)
                await page.wait_for_timeout(500)
                await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
                await page.wait_for_timeout(250)
                await page.screenshot(path=str(OUT / f"{scheme}-{name}.png"))
            await page.click("[data-action='env-edit'][data-name='DEFAULT_MODEL']")  # sozlamani tahrirlash oynasi
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-env.png"))
            env.ctx.environ["MAX_TOKENS"] = "64000"  # saqlangan, lekin kuchga kirmagan sozlama
            await page.goto(base + "#admin")
            await page.goto(base + "#admin/env", timeout=15000)
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.wait_for_timeout(250)
            await page.screenshot(path=str(OUT / f"{scheme}-admin-env.png"))
            env.ctx.environ.pop("MAX_TOKENS")
            # yangilanishni ilovada tasdiqlash
            from test_admin import release_zip
            notes = ("v1.6.0 — Mini App'da server boshqaruvi\n• Server: holat, loglar, qayta ishga tushirish\n"
                     "• Sozlamalar: .env qiymatlari ilovadan\n• Yangilanish shu yerda tasdiqlanadi")
            staged = env.ctx.updater.stage(release_zip(env.app_dir, "1.6.0", marker="shots", extra={"UPDATE_NOTES.md": notes}))
            staged.source = "GitHub: main tarmog'i (v1.6.0)"
            env.ctx.staged[OWNER] = staged
            await page.goto(base + "#admin")
            await page.goto(base + "#admin/server", timeout=15000)
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("[data-action='srv-staged']")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-update.png"))
            env.ctx.updater.discard(env.ctx.staged.pop(OWNER))
            # Hisobotlar bo'limi: tanlov ekrani hash'siz ochilishda chiqadi
            await page.goto(base, timeout=15000)
            for name, route_hash in REPORT_SCREENS:
                print(scheme, name, flush=True)
                if route_hash:
                    await page.goto(base + route_hash, timeout=15000)
                await page.wait_for_timeout(600)
                await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
                await page.wait_for_timeout(250)
                await page.screenshot(path=str(OUT / f"{scheme}-{name}.png"))
            # v1.24 — Lidlar (lid kartasi), «Yana» (Excel oynasi)
            await page.goto(base + "#r-leads", timeout=15000)
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("button.row.lead >> nth=4")
            await page.wait_for_selector(".sheet [data-action=rl-mark]")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-lead.png"))
            await page.goto(base + "#r-more", timeout=15000)
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("[data-action=rm-excel]")
            await page.wait_for_selector(".sheet form[data-form=rm-excel]")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-excel.png"))
            # arxiv: haftalik davr paneli
            await page.goto(base + "#r-arch", timeout=15000)
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("[data-action=r-period][data-key='week:2026-10-19']")
            await page.wait_for_selector(".sheet [data-action=r-xl-send]")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-period.png"))
            # operatorlar: administrator tumbleri (v1.11)
            await page.goto(base + "#r-ops", timeout=15000)
            await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
            await page.click("button.row.op[data-action=r-edit] >> text=Nilufar")
            await page.wait_for_selector(".sheet input[name=admin]", state="attached")  # tumbler — yashirin checkbox
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-operator.png"))
            # v1.21, v1.25 — Instagram bo'limi
            for name, route_hash in IG_SCREENS:
                print(scheme, name, flush=True)
                await page.goto(base + "#ig-leads", timeout=15000)
                await page.goto(base + route_hash, timeout=15000)
                await page.wait_for_timeout(500)
                await page.wait_for_function("!document.querySelector('.skeleton')", timeout=5000)
                await page.wait_for_timeout(250)
                await page.screenshot(path=str(OUT / f"{scheme}-{name}.png"))
            await page.click("[data-action=ig-set][data-key=ish_vaqti]")  # oxirgi ekran — sozlamalar: tahrirlash oynasi
            await page.wait_for_selector(".sheet form[data-form=ig-set]")
            await page.wait_for_timeout(350)
            await page.screenshot(path=str(OUT / f"{scheme}-sheet-ig-setting.png"))
            print(scheme, "errors:", errors)
            await context.close()
        await browser.close()
    await runner.cleanup()
    await env.close()
    compose_overview(AI_NAMES, "overview")
    compose_overview(REPORT_NAMES, "overview-report")
    compose_overview(LEADS_NAMES, "overview-leads")
    compose_overview(ADMIN_NAMES, "overview-admin")
    compose_overview(IG_NAMES, "overview-instagram")
    compose_overview(IG_BOT_NAMES, "overview-instagram-bot")
    print("saved to", OUT)


REPORT_SCREENS = [("choose", None), ("r-today", "#r-today"), ("r-tasks", "#r-tasks"), ("r-ops", "#r-ops"), ("r-arch", "#r-arch"),
                  ("r-set", "#r-set"), ("r-leads", "#r-leads"), ("r-queue", "#r-leads/queue"), ("r-more", "#r-more"),
                  ("r-vouchers", "#r-vouchers"), ("r-ads", "#r-ads")]
AI_NAMES = [("home", "Bosh sahifa"), ("sheet-model", "Model tanlash"), ("history", "Tarix"), ("conversation", "Suhbat"),
            ("files", "Fayllar"), ("stats", "Xarajat"), ("admin", "Admin panel"), ("admin-ai", "AI kalitlari"),
            ("admin-ai-down", "AI · zaxirada"), ("sheet-ai-key", "AI · kalit"), ("sheet-ai-add", "AI · qo'shish")]
ADMIN_SCREENS = [("admin-server", "#admin/server"), ("admin-logs", "#admin/logs"), ("admin-env-meta", "#admin/env-meta"),
                 ("admin-env-models", "#admin/env-models")]
ADMIN_NAMES = [("admin", "Admin panel"), ("admin-server", "Server"), ("sheet-update", "Yangilanish tasdig'i"),
               ("admin-logs", "Loglar"), ("admin-env", "Sozlamalar"), ("admin-env-models", "Sozlamalar · modellar"),
               ("sheet-env", "Sozlama · tahrir"), ("admin-env-meta", "Sozlamalar · Meta Ads")]
REPORT_NAMES = [("choose", "Bo'lim tanlovi"), ("r-today", "Hisobot · Bugun"), ("r-tasks", "Vazifalar"), ("r-ops", "Operatorlar"),
                ("sheet-operator", "Operator · admin"), ("r-arch", "Arxiv"), ("sheet-period", "Arxiv · hafta"),
                ("r-set", "Sozlamalar")]
LEADS_NAMES = [("r-leads", "Lidlar"), ("sheet-lead", "Lid kartasi"), ("r-queue", "Qayta qo'ng'iroq"), ("r-more", "Yana"),
               ("sheet-excel", "Excel · ixtiyoriy davr"), ("r-vouchers", "Vaucherlar"), ("r-ads", "Reklama")]
IG_SCREENS = [("ig-home", "#ig-home"), ("ig-chats", "#ig-chats"), ("ig-chat", "#ig-chats/111"), ("ig-ask", "#ig-ask"),
              ("ig-leads", "#ig-leads"), ("ig-bot", "#ig-bot"), ("ig-teach", "#ig-bot/teach"), ("ig-test", "#ig-bot/test"),
              ("ig-suggestions", "#ig-bot/suggestions"), ("ig-knowledge", "#ig-bot/knowledge"), ("ig-coach", "#ig-bot/coach"),
              ("ig-logs", "#ig-bot/logs"), ("ig-settings", "#ig-bot/settings")]  # sozlamalar oxirida: undan oyna ochiladi
IG_NAMES = [("ig-home", "Instagram · Umumiy"), ("ig-chats", "Suhbatlar"), ("ig-chat", "Suhbat"), ("ig-ask", "Savollar"),
            ("ig-leads", "Lidlar"), ("ig-bot", "Bot")]
IG_BOT_NAMES = [("ig-teach", "O'qitish suhbati"), ("ig-test", "Sinov suhbati"), ("ig-suggestions", "Takliflar"),
                ("ig-knowledge", "Bilimlar bazasi"), ("ig-coach", "Maslahatchi"), ("ig-settings", "Sozlamalar"),
                ("sheet-ig-setting", "Sozlama · tahrir"), ("ig-logs", "Loglar")]


def compose_overview(names: list[tuple[str, str]], out_name: str) -> None:
    """Ekranlarni bitta rasmga yig'adi (ko'rib chiqish uchun)."""
    from PIL import Image, ImageDraw, ImageFont

    cell_w, cell_h, pad, label_h = 390, 844, 18, 34
    font_path = ROOT / "bot" / "assets" / "fonts" / "DejaVuSans-Bold.ttf"
    font = ImageFont.truetype(str(font_path), 15) if font_path.exists() else ImageFont.load_default()
    for scheme, bg, fg in (("light", (238, 240, 245), (30, 30, 40)), ("dark", (12, 12, 16), (235, 235, 240))):
        canvas = Image.new("RGB", (pad + len(names) * (cell_w + pad), pad + label_h + cell_h + pad), bg)
        draw = ImageDraw.Draw(canvas)
        for i, (name, label) in enumerate(names):
            path = OUT / f"{scheme}-{name}.png"
            if not path.exists():
                continue
            img = Image.open(path).convert("RGB").resize((cell_w, cell_h), Image.LANCZOS)
            x = pad + i * (cell_w + pad)
            draw.text((x + 4, pad + 6), label, fill=fg, font=font)
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.size[0] - 1, img.size[1] - 1), radius=28, fill=255)
            canvas.paste(img, (x, pad + label_h), mask)
        canvas.save(OUT / f"{out_name}-{scheme}.png", optimize=True)


if __name__ == "__main__":
    asyncio.run(main())
