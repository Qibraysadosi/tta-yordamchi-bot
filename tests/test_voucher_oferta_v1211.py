"""v1.21.1: vaucher guruhidagi to'ldirilgan forma rasmi ataylab «Oferta talablariga roziman» belgilanishidan va
«Ariza yuborish» bosilishidan OLDIN olinadi — bu «yuborildi». Izohda oferta / tugma haqida ogohlantirish qolmaydi,
shu sabab bilan «boshqa» qilinmaydi; haqiqiy muammo (rad, hokim, imzo, saytdagi xato) qoladi; holat o'zgarsa izoh ham
yangilanadi. Eski yozuvlar bir marta tuzatiladi: avval baza nusxasi, keyin egasiga o'zgargan yozuvlar ro'yxati."""
import html
import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from bot.reports import advisor, analysis, assistant
from bot.reports.store import iso
from bot.reports.vouchers import OFERTA_FIX_KEY, REPORT_PART, SYSTEM, VoucherService, clean_note
from test_flow import OWNER, run
from test_reports import MALIKA, TZ, local, person, start, ts
from test_vouchers_v114 import DILNOZA, answer, Vouchers

NOV5, NOV6, NOV20 = date(2026, 11, 5), date(2026, 11, 6), date(2026, 11, 20)
OFERTA_NOTE = "Oferta roziligi belgilanmagan, «Ariza yuborish» tugmasi bosilmagan"


def rows_of(store):
    return store._all("SELECT * FROM rp_vouchers ORDER BY id")


async def events_of(store):
    return [dict(r) for r in await store._all("SELECT * FROM rp_voucher_events ORDER BY id")]


async def seed(store, chat, mid, name, when, note, *statuses, kind="voucher", **extra):
    """Eski yozuv (v1.21.1 dan oldingi kod yozgandek): post → «yuborildi» (+ AI aytgan holat); keyingi holatlar —
    kunma-kun javob xabarlari bilan."""
    fields = {"name": name, "phone": "998901112233", "course": "Tikuvchilik", "district": "", "mahalla": "",
              "pinfl": "", "passport": "", "note": note, **extra}
    first, *later = statuses or ("sent",)
    voucher_id = await store.add_voucher(chat, mid, created_at=iso(when), sender_id=MALIKA, sender_name="Malika",
                                         fields=fields, status=first, status_msg=None if kind == "voucher" else mid)
    if kind == "voucher":
        await store.add_event(voucher_id, "sent", iso(when), chat, mid)
    if first != "sent":
        await store.add_event(voucher_id, first, iso(when), chat, mid)
    for n, status in enumerate(later, 1):
        at, msg = iso(when + timedelta(days=n)), mid + 100 * n
        await store.update_voucher(voucher_id, {"status": status, "status_at": at, "status_msg": msg})
        await store.add_event(voucher_id, status, at, chat, msg)
    return voucher_id


# --------------------------------------------------------------------------- izohni tozalash
def test_clean_note():
    cases = {
        OFERTA_NOTE: "",
        "Oferta roziligi belgilanmagan, ariza yuborish tugmasi bosilmagan": "",
        "Ariza yuborilmagan — oferta belgilanmagan": "",
        "Ariza yuborilgani aniq emas": "",
        "Oferta imzolanmagan": "",
        "«Oferta talablariga roziman» belgilanmagan, ariza hali yuborilmagan.": "",
        "Оферта белгиланмаган, ариза юборилмаган": "",
        "Vaucher № 261-190757, oferta belgilanmagan": "Vaucher № 261-190757",
        "Hokimda qoldi; oferta belgisi yo'q": "Hokimda qoldi",
        "Oferta belgilanmagan, lekin hokimda qoldi": "Hokimda qoldi",
        "Hokim imzolamagan, ariza yuborilmagan, oferta belgisi yo'q": "Hokim imzolamagan",
        "Rad etildi: oferta belgilanmagan": "Rad etildi",
        "ofertaga rozilik belgilanmagan, imzolanmagan": "imzolanmagan",
        "Ofertaga rozilik belgisi qo'yilmagan. Tasdiq kutilmoqda": "Tasdiq kutilmoqda",
        "Kasb: tikuvchi, oferta belgilanmagan": "Kasb: tikuvchi",
        # haqiqiy muammo yoki oferta haqida emas — o'zgarmaydi
        "Tugma bosilganda saytda xato chiqdi": "Tugma bosilganda saytda xato chiqdi",
        "Muhr bosilmagan": "Muhr bosilmagan",
        "Kurs belgilanmagan": "Kurs belgilanmagan",
        "Ariza yuborilmagan": "Ariza yuborilmagan",
        "Hokimda qoldi": "Hokimda qoldi",
        "  hujjat   yetishmaydi ": "hujjat yetishmaydi",
        "": "",
    }
    for note, want in cases.items():
        assert clean_note(note) == want, note
    assert clean_note(None) == ""


def test_prompts_explain_screenshot_timing():
    assert "«Oferta talablariga roziman» belgilanishidan va «Ariza yuborish» bosilishidan OLDIN" in SYSTEM
    assert "to'ldirilgan forma rasmi = shu fuqaro yuborildi (status sent)" in SYSTEM
    assert "status'ni other qilma" in SYSTEM and "hokimda qoldi" in SYSTEM  # haqiqiy muammo — avvalgidek
    for prompt in (advisor.SYSTEM, assistant.REPORT_GUIDE):
        assert "skrinshot vaqtini o'zgartirishni maslahat berma" in prompt and "/solishtir" in prompt, prompt[:60]
    assert "To'ldirilgan forma rasmi = yuborildi" in advisor.SYSTEM
    assert "Haqiqiy muammo — rad etildi, hokimda qoldi, imzolanmagan, saytdagi xato" in advisor.SYSTEM
    assert "«oferta belgilanmagan»" in analysis.CLASSIFY_SYSTEM and "reason bo'sh" in analysis.CLASSIFY_SYSTEM


# --------------------------------------------------------------------------- yangi postlar
def test_form_photo_without_oferta_is_sent(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            v = Vouchers(env)
            await v.join()
            store = reports.vouchers.store
            malika, dilnoza = person(MALIKA, "Malika", "malika_op"), person(DILNOZA, "Dilnoza")
            day = NOV5
            first = await v.say(malika, ts(day, "10:00"), photo="f1", caption="Davronova Nodira 90 123 45 67 Tikuvchi")
            second = await v.say(dilnoza, ts(day, "10:30"), photo="f2", caption="Zokirova Oygul")
            await v.say(malika, ts(day, "11:00"), photo="f3", caption="Nurmatova Maftuna")
            env.api.responses += [
                answer("voucher", {"name": "Davronova Nodira", "phone": "90 123 45 67", "course": "Tikuvchi",
                                   "status": "other", "note": OFERTA_NOTE}),
                answer("voucher", {"name": "Zokirova Oygul", "phone": "93 111 22 33", "status": "other",
                                   "note": "Hokimda qoldi; oferta belgisi yo'q"}),
                answer("voucher", {"name": "Nurmatova Maftuna", "pinfl": "41234567890123", "status": "sent",
                                   "note": "Ariza yuborilgani aniq emas"}),
            ]
            before = len(env.api.requests)
            assert await reports.vouchers.drain(env.bot) == 3
            calls = env.api.requests[before:]
            assert all("«Ariza yuborish» bosilishidan OLDIN" in json.dumps(c["system"], ensure_ascii=False)
                       for c in calls)
            rows = await rows_of(store)
            assert [(r["name"], r["status"], r["note"]) for r in rows] == [
                ("Davronova Nodira", "sent", ""),  # forma rasmi = yuborildi, izohda ogohlantirish yo'q
                ("Zokirova Oygul", "other", "Hokimda qoldi"),  # haqiqiy muammo qoladi
                ("Nurmatova Maftuna", "sent", ""),
            ]
            nodira, oygul, maftuna = (r["id"] for r in rows)
            events = await events_of(store)
            assert [(e["voucher_id"], e["status"]) for e in events] == [
                (nodira, "sent"), (oygul, "sent"), (oygul, "other"), (maftuna, "sent")]

            # holat o'zgarsa — izoh ham: eski «Hokimda qoldi» qolib ketmaydi
            await v.say(malika, ts(NOV6, "09:00"), "Tasdiqlandi ✅", reply=second)
            env.api.responses.append(answer("update", {"name": "", "status": "approved"}))
            assert await reports.vouchers.drain(env.bot) == 1
            oygul_row = next(r for r in await rows_of(store) if r["id"] == oygul)
            assert (oygul_row["status"], oygul_row["note"]) == ("approved", "")
            await v.say(malika, ts(NOV6, "10:00"), "Bekor qilindi, hujjat yetishmaydi", reply=second)
            env.api.responses.append(answer("update", {"name": "", "status": "rejected", "note": "hujjat yetishmaydi"}))
            assert await reports.vouchers.drain(env.bot) == 1
            oygul_row = next(r for r in await rows_of(store) if r["id"] == oygul)
            assert (oygul_row["status"], oygul_row["note"]) == ("rejected", "hujjat yetishmaydi")

            # javobdagi oferta gapi holatni ham, izohni ham o'zgartirmaydi
            await v.say(dilnoza, ts(NOV6, "11:00"), "Ofertasi belgilanmagan ekan", reply=first)
            env.api.responses.append(answer("update", {"name": "Davronova Nodira", "status": "other",
                                                       "note": "oferta belgilanmagan"}))
            assert await reports.vouchers.drain(env.bot) == 1
            nodira_row = next(r for r in await rows_of(store) if r["id"] == nodira)
            assert (nodira_row["status"], nodira_row["note"]) == ("sent", "")
            assert not [e for e in await events_of(store) if e["voucher_id"] == nodira and e["status"] == "other"]

            # yangi odam holat xabaridan (oldin yozilmagan): oferta gapi bilan — «yuborildi» deb sanaladi
            await v.say(dilnoza, ts(NOV6, "12:00"), "Anarmetova Lobar 90 765 43 21 — oferta belgilanmagan")
            env.api.responses.append(answer("update", {"name": "Anarmetova Lobar", "phone": "90 765 43 21",
                                                       "status": "other", "note": "oferta belgilanmagan"}))
            assert await reports.vouchers.drain(env.bot) == 1
            lobar = next(r for r in await rows_of(store) if r["name"] == "Anarmetova Lobar")
            assert (lobar["status"], lobar["note"]) == ("sent", "")
            assert [e["status"] for e in await events_of(store) if e["voucher_id"] == lobar["id"]] == ["sent"]

            found = await store.events_between(iso(local(NOV5, "00:00")), iso(local(NOV20, "00:00")), counted=None)
            assert "oferta" not in json.dumps(found, ensure_ascii=False).lower()
        finally:
            await env.close()
    run(go())


# --------------------------------------------------------------------------- eski yozuvlar
def test_old_records_fixed_once_with_backup(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            v = Vouchers(env)
            await v.join()
            store = reports.vouchers.store
            chat = v.chat()["id"]
            nodira = await seed(store, chat, 100, "Davronova Nodira", local(NOV5, "10:00"), OFERTA_NOTE, "other")
            oygul = await seed(store, chat, 101, "Zokirova Oygul", local(NOV5, "10:10"),  # holat xabaridan yozilgan
                               "Ariza yuborilmagan — oferta belgilanmagan", "other", kind="update")
            maftuna = await seed(store, chat, 102, "Nurmatova Maftuna", local(NOV5, "10:20"), "Oferta belgisi yo'q",
                                 "other", "approved")
            rozigul = await seed(store, chat, 103, "Noraliyeva Ro'zigul", local(NOV5, "10:30"),
                                 "Rad etildi: oferta belgilanmagan", "sent", "rejected")
            lobar = await seed(store, chat, 104, "Anarmetova Lobar", local(NOV5, "10:40"),
                               "ofertaga rozilik belgilanmagan, imzolanmagan", "other")
            akmal = await seed(store, chat, 105, "Sobirov Akmal", local(NOV5, "10:50"), "Hokimda qoldi", "other")
            madina = await seed(store, chat, 106, "Qodirova Madina", local(NOV5, "11:00"), "", "sent")
            bekzod = await seed(store, chat, 107, "Karimov Bekzod", local(NOV5, "11:10"),
                                "Vaucher № 261-190757 oferta belgilanmagan", "other", phone="")
            before = {r["id"]: dict(r) for r in await rows_of(store)}
            events_before = await events_of(store)
            mark = len(env.session.of("SendMessage"))

            reports._ready = False  # qayta ishga tushgandek: avval izohdagi raqam (fill_numbers), keyin tuzatish
            await reports.tick(env.bot)

            after = {r["id"]: dict(r) for r in await rows_of(store)}
            expected = {nodira: ("sent", ""), oygul: ("sent", ""), maftuna: ("approved", ""),
                        rozigul: ("rejected", "Rad etildi"), lobar: ("other", "imzolanmagan"),
                        akmal: ("other", "Hokimda qoldi"), madina: ("sent", ""), bekzod: ("sent", "")}
            for voucher_id, state in expected.items():
                row, old = after[voucher_id], before[voucher_id]
                assert (row["status"], row["note"]) == state, row["name"]
                allowed = {"status", "note"} | ({"voucher_no"} if voucher_id == bekzod else set())
                assert {k for k in row if row[k] != old[k]} <= allowed, row["name"]  # updated_at ham o'zgarmaydi
            assert after[bekzod]["voucher_no"] == "261-190757"  # raqam izohdan avval o'tkazildi

            # hodisalar o'chirilmaydi: «boshqa» — sanalmaydi (void), holat xabaridan yozilganga «yuborildi» qo'shiladi
            events = await events_of(store)
            assert [e["id"] for e in events[:len(events_before)]] == [e["id"] for e in events_before]
            assert {(e["voucher_id"], e["status"]) for e in events if e["void"]} == {
                (nodira, "other"), (oygul, "other"), (bekzod, "other")}
            assert [(e["voucher_id"], e["status"], e["at"], e["message_id"], e["void"])
                    for e in events[len(events_before):]] == [
                (oygul, "sent", before[oygul]["created_at"], before[oygul]["message_id"], 0)]
            found = await store.events_between(iso(local(NOV5, "00:00")), iso(local(NOV20, "00:00")), counted=None)
            assert sorted(e["id"] for e in found if e["event"] == "other") == sorted([maftuna, lobar, akmal])
            assert sorted(e["id"] for e in found if e["event"] == "sent") == sorted(expected)

            # baza nusxasi tuzatishdan oldin olingan
            backups = sorted((tmp_path / "backups").glob("oferta-fix-*.db"))
            assert len(backups) == 1
            with closing(sqlite3.connect(backups[0])) as con:
                saved = dict(con.execute("SELECT id, note FROM rp_vouchers").fetchall())
            assert saved == {k: r["note"] for k, r in before.items()}
            flag = json.loads(await env.db.get_config(OFERTA_FIX_KEY))
            assert (flag["changed"], flag["backup"]) == (6, backups[0].name)

            # egasiga — o'zgargan yozuvlar ro'yxati
            sent = [m for m in env.session.of("SendMessage")[mark:] if m.chat_id == OWNER]
            assert len(sent) == 1
            text = html.unescape(sent[0].text)
            assert "Vaucher yozuvlari tuzatildi" in text and "6 ta izohdan" in text
            assert "3 tasi «📝 boshqa» → «📤 yuborildi»" in text and backups[0].name in text
            assert f"• Davronova Nodira (05.11): «{OFERTA_NOTE}» → «—» · 📝 boshqa → 📤 yuborildi" in text
            assert "• Noraliyeva Ro'zigul (05.11): «Rad etildi: oferta belgilanmagan» → «Rad etildi»\n" in text
            assert "• Anarmetova Lobar (05.11): «ofertaga rozilik belgilanmagan, imzolanmagan» → «imzolanmagan»" in text
            for name in ("Zokirova Oygul", "Nurmatova Maftuna", "Karimov Bekzod"):
                assert f"• {name} (05.11)" in text
            assert "Sobirov Akmal" not in text and "Qodirova Madina" not in text

            # bir marta: qayta ishga tushganda ham takrorlanmaydi
            reports.vouchers._oferta_done = False
            mark = len(env.session.of("SendMessage"))
            assert await reports.vouchers.fix_oferta_once(env.bot) is None
            assert env.session.of("SendMessage")[mark:] == []
            assert {r["id"]: dict(r) for r in await rows_of(store)} == after
        finally:
            await env.close()
    run(go())


def test_old_records_untouched_without_backup(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            v = Vouchers(env)
            await v.join()
            store = reports.vouchers.store
            nodira = await seed(store, v.chat()["id"], 100, "Davronova Nodira", local(NOV5, "10:00"), OFERTA_NOTE,
                                "other")
            before = [dict(r) for r in await rows_of(store)]
            real = env.db.vacuum_into

            async def broken(target: Path) -> None:
                raise OSError("disk to'la")

            env.db.vacuum_into = broken
            mark = len(env.session.of("SendMessage"))
            assert await reports.vouchers.fix_oferta_once(env.bot) is None
            assert [dict(r) for r in await rows_of(store)] == before  # nusxasiz eski ma'lumotga tegilmaydi
            assert await env.db.get_config(OFERTA_FIX_KEY) is None
            assert env.session.of("SendMessage")[mark:] == []

            env.db.vacuum_into = real
            reports.vouchers._oferta_done = False  # keyingi ishga tushish
            changed = await reports.vouchers.fix_oferta_once(env.bot)
            assert [(c["id"], c["status"], c["note"]) for c in changed] == [(nodira, "sent", "")]
        finally:
            await env.close()
    run(go())


def test_nothing_to_fix(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            v = Vouchers(env)
            await v.join()
            await seed(reports.vouchers.store, v.chat()["id"], 100, "Sobirov Akmal", local(NOV5, "10:00"),
                       "Hokimda qoldi", "other")
            mark = len(env.session.of("SendMessage"))
            await reports.vouchers.tick(env.bot, local(NOV5, "12:00"))
            assert json.loads(await env.db.get_config(OFERTA_FIX_KEY))["changed"] == 0
            assert not (tmp_path / "backups").exists() or not list((tmp_path / "backups").glob("oferta-fix-*"))
            assert env.session.of("SendMessage")[mark:] == []
        finally:
            await env.close()
    run(go())


def test_long_report_is_split():
    service = VoucherService.__new__(VoucherService)  # oferta_report faqat vaqt mintaqasiga bog'liq
    service.reports = SimpleNamespace(tz=TZ)
    changed = [{"id": n, "name": f"Odam {n} <b>", "created_at": "2026-11-05T05:00:00", "old_note": OFERTA_NOTE * 2,
                "note": "", "old_status": "other", "status": "sent"} for n in range(60)]
    parts = service.oferta_report(changed, Path("data/backups/oferta-fix-20261202-090000.db"))
    assert len(parts) > 1 and all(len(p) <= REPORT_PART for p in parts)
    joined = "\n".join(parts)
    assert joined.count("• Odam ") == 60 and "Odam 0 &lt;b&gt; (05.11)" in joined
    assert service.oferta_report([], Path("x.db")) == []
