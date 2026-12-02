"""v1.21.3: qolgan skrinshot tavsiflari («Ariza formasi skrinshoti: ma'lumotlar kiritilgan», «Ariza ma'lumotlari
kiritilgan», «yuborilish tasdiqlanmagan») va egasi 3-dekabrda tasdiqlagan ikki yozuv: «Yuborilganligi ("Ariza
yuborish") va manzil: …» → yuborildi (manzil izohda qoladi), «Ish haqqi ko'rinmayapti deb otkaz qildi» → rad etildi.
Faqat holati hali «boshqa» bo'lganlar; avval baza nusxasi, keyin egasiga ro'yxat (yangi kalit bilan yana bir marta)."""
import html
import json

from bot.reports.store import iso
from bot.reports.vouchers import OFERTA_FIX_KEY, OFERTA_FIX_VERSION, approved_fix, clean_note
from test_flow import OWNER, run
from test_reports import local, start
from test_voucher_oferta_v1211 import NOV5, NOV20, events_of, rows_of, seed
from test_vouchers_v114 import Vouchers

ADDRESS = 'Yuborilganligi ("Ariza yuborish") va manzil: 68-uy'
REFUSED = "Ish haqqi ko'rinmayapti deb atkaz qildi (avvalgi postga javob)"


def test_clean_note_v1213():
    cases = {
        "Ariza formasi skrinshoti: ma'lumotlar kiritilgan": "",
        "Ariza ma'lumotlari kiritilgan": "",
        "Ariza tizimga kiritilgan (sertifikat.mehnat.uz)": "",
        "Ariza ma'lumotlari kiritilgan (sertifikat.mehnat.uz), yuborilish tasdiqlanmagan": "",
        "Ariza ma'lumotlari kiritilgan, manzil: 17uy": "Manzil: 17uy",
        ADDRESS: "Manzil: 68-uy",
        # haqiqiy muammo yoki boshqa ma'lumot — o'zgarmaydi
        "Ma'lumotlar noto'g'ri kiritilgan": "Ma'lumotlar noto'g'ri kiritilgan",
        REFUSED: REFUSED,
        "Fuqaro bilan bog'lanish imkoni bo'lmadi": "Fuqaro bilan bog'lanish imkoni bo'lmadi",
        "Telefon raqami «Rus» deb izohlangan, ism va kurs ko'rsatilmagan":
            "Telefon raqami «Rus» deb izohlangan, ism va kurs ko'rsatilmagan",
        "Ariza yuborish sahifasi skrinshoti": "Ariza yuborish sahifasi skrinshoti",
        "Vaucherga ariza topshirilgan (sertifikat.mehnat.uz), skrinshot bo'yicha; tug'ilgan sana 2004-09-23":
            "Vaucherga ariza topshirilgan (sertifikat.mehnat.uz), skrinshot bo'yicha; tug'ilgan sana 2004-09-23",
    }
    for note, want in cases.items():
        assert clean_note(note) == want, note


def test_approved_fix_only_for_other():
    assert approved_fix("other", ADDRESS) == ("sent", "Manzil: 68-uy")
    assert approved_fix("other", REFUSED) == ("rejected", REFUSED)
    assert approved_fix("other", "Ish haqi ko'rinmayapti deb otkaz qildi") == (
        "rejected", "Ish haqi ko'rinmayapti deb otkaz qildi")
    for status in ("sent", "approved", "rejected"):
        assert approved_fix(status, REFUSED) is None
    assert approved_fix("other", "Hokimda qolgan") is None and approved_fix("other", "") is None


def test_third_pass(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            v = Vouchers(env)
            await v.join()
            store = reports.vouchers.store
            chat = v.chat()["id"]
            for key in ("report:oferta_fix", "report:oferta_fix2"):  # v1.21.1 va v1.21.2 bajarilgan server
                await env.db.set_config(key, json.dumps({"at": "2026-12-02T19:55:36", "changed": 20}))
            screenshot = await seed(store, chat, 300, "Anvarova Sevara", local(NOV5, "10:00"),
                                    "Ariza formasi skrinshoti: ma'lumotlar kiritilgan", "other")
            entered = await seed(store, chat, 301, "Bobojonova Zilola", local(NOV5, "10:10"),
                                 "Ariza ma'lumotlari kiritilgan", "other")
            address = await seed(store, chat, 302, "Karimova Dilnoza", local(NOV5, "10:20"), ADDRESS, "other")
            refused = await seed(store, chat, 303, "Aynaxanova Diana", local(NOV5, "10:30"), REFUSED, "other")
            street = await seed(store, chat, 304, "Rahimova Feruza", local(NOV5, "10:40"),
                                "Ariza ma'lumotlari kiritilgan, manzil: 17uy", "sent")
            unreachable = await seed(store, chat, 305, "Yo'ldoshev Oybek", local(NOV5, "10:50"),
                                     "Fuqaro bilan bog'lanish imkoni bo'lmadi", "other")
            page = await seed(store, chat, 306, "Sodiqova Malika", local(NOV5, "11:00"),
                              "Ariza yuborish sahifasi skrinshoti", "sent", "rejected")
            approved = await seed(store, chat, 307, "Toirova Nigora", local(NOV5, "11:10"),
                                  "Ish haqqi ko'rinmayapti deb otkaz qildi", "sent", "approved")
            before = {r["id"]: dict(r) for r in await rows_of(store)}
            events_before = await events_of(store)
            mark = len(env.session.of("SendMessage"))

            await reports.vouchers.tick(env.bot, local(NOV5, "12:00"))

            after = {r["id"]: dict(r) for r in await rows_of(store)}
            expected = {screenshot: ("sent", ""), entered: ("sent", ""), address: ("sent", "Manzil: 68-uy"),
                        refused: ("rejected", REFUSED), street: ("sent", "Manzil: 17uy"),
                        unreachable: ("other", "Fuqaro bilan bog'lanish imkoni bo'lmadi"),
                        page: ("rejected", "Ariza yuborish sahifasi skrinshoti"),
                        approved: ("approved", "Ish haqqi ko'rinmayapti deb otkaz qildi")}
            for voucher_id, state in expected.items():
                row = after[voucher_id]
                assert (row["status"], row["note"]) == state, row["name"]
                assert {k for k in row if row[k] != before[voucher_id][k]} <= {"status", "note"}, row["name"]

            # hodisalar o'chirilmaydi: «boshqa» sanalmaydi, rad etilgan — o'sha «boshqa» yozilgan paytga, o'sha xabar bilan
            events = await events_of(store)
            assert [e["id"] for e in events[:len(events_before)]] == [e["id"] for e in events_before]
            assert {(e["voucher_id"], e["status"]) for e in events if e["void"]} == {
                (screenshot, "other"), (entered, "other"), (address, "other"), (refused, "other")}
            assert [(e["voucher_id"], e["status"], e["at"], e["message_id"], e["void"])
                    for e in events[len(events_before):]] == [
                (refused, "rejected", before[refused]["status_at"], before[refused]["message_id"], 0)]
            found = await store.events_between(iso(local(NOV5, "00:00")), iso(local(NOV20, "00:00")), counted=None)
            assert sorted(e["id"] for e in found if e["event"] == "other") == [unreachable]
            assert sorted(e["id"] for e in found if e["event"] == "rejected") == sorted([refused, page])

            flag = json.loads(await env.db.get_config(OFERTA_FIX_KEY))
            assert flag["changed"] == 5 and OFERTA_FIX_KEY == "report:oferta_fix3"
            assert list((tmp_path / "backups").glob("oferta-fix-*.db"))
            sent = [m for m in env.session.of("SendMessage")[mark:] if m.chat_id == OWNER]
            assert len(sent) == 1
            text = html.unescape(sent[0].text)
            assert f"({OFERTA_FIX_VERSION})" in text and OFERTA_FIX_VERSION == "v1.21.3"
            assert "3 tasi «📝 boshqa» → «📤 yuborildi», 1 tasi «📝 boshqa» → «❌ rad etildi»" in text
            assert f"• Aynaxanova Diana (05.11): «{REFUSED}» · 📝 boshqa → ❌ rad etildi" in text  # izoh o'zgarmagan
            assert f"• Karimova Dilnoza (05.11): «{ADDRESS}» → «Manzil: 68-uy» · 📝 boshqa → 📤 yuborildi" in text
            assert "• Rahimova Feruza (05.11): «Ariza ma'lumotlari kiritilgan, manzil: 17uy» → «Manzil: 17uy»" in text
            for name in ("Yo'ldoshev Oybek", "Sodiqova Malika", "Toirova Nigora"):
                assert name not in text

            reports.vouchers._oferta_done = False  # qayta ishga tushganda takrorlanmaydi
            assert await reports.vouchers.fix_oferta_once(env.bot) is None
        finally:
            await env.close()
    run(go())
