"""v1.21.2: v1.21.1 tuzatishidan keyin qolgan skrinshot tavsiflari («Tasdiqlash skrinshotda yo'q», «Tasdiqlanishi
noma'lum», «Ariza formasi to'ldirilgan») ham muammo emas — izohdan olinadi; sababi faqat shu bo'lgan «boshqa» —
«yuborildi». v1.21.1 bajarilgan serverda ham tuzatish yana bir marta (yangi kalit bilan, avval baza nusxasi) ishlaydi."""
import html
import json

from bot.reports.vouchers import OFERTA_FIX_KEY, OFERTA_FIX_VERSION, SYSTEM, clean_note
from test_flow import OWNER, run
from test_reports import local, start
from test_voucher_oferta_v1211 import NOV5, events_of, rows_of, seed
from test_vouchers_v114 import Vouchers


def test_clean_note_screenshot_descriptions():
    cases = {
        # 2-dekabr hisobotida qolib ketganlar
        "Tasdiqlash skrinshotda yo'q": "",
        "Tasdiqlanishi noma'lum": "",
        "Ariza formasi to'ldirilgan": "",
        "Ariza portalda to'ldirilgan (ariza yuborish tugmasi ko'rsatilgan), tasdiqlash skrinshotda yo'q": "",
        "Ariza yuborish tugmasi bosilgan skrinshot; tasdiqlanishi noma'lum": "",
        "Ariza formasi to'ldirilgan, «Ariza yuborish» tugmasi hali bosilmagan ko'rinadi (oferta roziligi belgilanmagan)": "",
        "Tasdig'i ko'rinmaydi": "",
        # haqiqiy muammo yoki boshqa ma'lumot — qoladi
        "Ariza formasi to'ldirilgan, lekin hokimda qoldi": "Hokimda qoldi",
        "Tasdiqlanishi noma'lum, imzolanmagan": "Imzolanmagan",
        "Pasport rasmi yo'q": "Pasport rasmi yo'q",
        "Tasdiqlovchi hujjat yo'q": "Tasdiqlovchi hujjat yo'q",
        "Forma to'liq to'ldirilmagan": "Forma to'liq to'ldirilmagan",
        "Tasdiqlangan, hujjat yo'q": "Tasdiqlangan, hujjat yo'q",
        "Telefon raqami yo'q": "Telefon raqami yo'q",
    }
    for note, want in cases.items():
        assert clean_note(note) == want, note


def test_prompt_forbids_screenshot_descriptions():
    assert "«ariza formasi to'ldirilgan», «tasdiqlash skrinshotda yo'q», «tasdiqlanishi noma'lum»" in SYSTEM
    assert "tasdiq rasmda bo'lmaydi, bu odatiy holat" in SYSTEM


def test_second_pass_after_v1211(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            reports = env.ctx.reports
            v = Vouchers(env)
            await v.join()
            store = reports.vouchers.store
            chat = v.chat()["id"]
            # v1.21.1 bajarilgan server: eski kalit yozilgan, izohlarda skrinshot tavsifi qolgan
            await env.db.set_config("report:oferta_fix", json.dumps({"at": "2026-12-02T07:09:00", "changed": 30}))
            bahodir = await seed(store, chat, 200, "Mirsodiqov Bahodir", local(NOV5, "10:00"),
                                 "Tasdiqlash skrinshotda yo'q", "other")
            gulbahor = await seed(store, chat, 201, "Ahmadjonova Gulbahor", local(NOV5, "10:10"),
                                  "Tasdiqlanishi noma'lum", "sent")
            zarina = await seed(store, chat, 202, "Muminova Zarina", local(NOV5, "10:20"), "Ariza formasi to'ldirilgan",
                                "other", "approved")
            nurayyo = await seed(store, chat, 203, "Qo'shmanova Nurayyo", local(NOV5, "10:30"),
                                 "Ariza formasi to'ldirilgan, lekin hokimda qoldi", "other")
            akmal = await seed(store, chat, 204, "Sobirov Akmal", local(NOV5, "10:40"), "Pasport rasmi yo'q", "other")
            before = {r["id"]: dict(r) for r in await rows_of(store)}
            mark = len(env.session.of("SendMessage"))

            await reports.vouchers.tick(env.bot, local(NOV5, "12:00"))

            after = {r["id"]: dict(r) for r in await rows_of(store)}
            expected = {bahodir: ("sent", ""), gulbahor: ("sent", ""), zarina: ("approved", ""),
                        nurayyo: ("other", "Hokimda qoldi"), akmal: ("other", "Pasport rasmi yo'q")}
            for voucher_id, state in expected.items():
                row = after[voucher_id]
                assert (row["status"], row["note"]) == state, row["name"]
                assert {k for k in row if row[k] != before[voucher_id][k]} <= {"status", "note"}, row["name"]
            voided = {(e["voucher_id"], e["status"]) for e in await events_of(store) if e["void"]}
            assert voided == {(bahodir, "other")}  # tasdiqlangan Zarinaning tarixi o'zgarmaydi

            flag = json.loads(await env.db.get_config(OFERTA_FIX_KEY))
            assert flag["changed"] == 4 and OFERTA_FIX_KEY != "report:oferta_fix"
            assert list((tmp_path / "backups").glob("oferta-fix-*.db"))
            sent = [m for m in env.session.of("SendMessage")[mark:] if m.chat_id == OWNER]
            assert len(sent) == 1
            text = html.unescape(sent[0].text)
            assert f"({OFERTA_FIX_VERSION})" in text  # v1.21.2 dan keyingi versiyalarda ham shu ro'yxat
            assert "• Mirsodiqov Bahodir (05.11): «Tasdiqlash skrinshotda yo'q» → «—» · 📝 boshqa → 📤 yuborildi" in text
            assert "• Qo'shmanova Nurayyo (05.11): «Ariza formasi to'ldirilgan, lekin hokimda qoldi» → «Hokimda qoldi»" in text
            assert "Sobirov Akmal" not in text

            reports.vouchers._oferta_done = False  # qayta ishga tushganda takrorlanmaydi
            assert await reports.vouchers.fix_oferta_once(env.bot) is None
        finally:
            await env.close()
    run(go())
