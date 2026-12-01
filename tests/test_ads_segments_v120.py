"""v1.20: reklama kesimlari — yosh, jins, hudud, platforma, joylashuv, qurilma, soat (Meta `breakdowns`):
/reklama dagi «Kimga arzon» bloki, /reklama kesim [kunlar], kunlik tavsiya (segments_7d / 30d), ads_stats(breakdown)."""
import json
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot.meta_ads import BREAKDOWNS, GraphMetaAds, InsightRow, MetaAdsError, region_label, segment_label
from bot.reports.advisor import SYSTEM
from bot.reports.ads import SEGMENT_KINDS, cheapest, hour_blocks, segments
from test_ads_v116 import MEMBER, FakeMeta, connect
from test_ai_tools_v113 import ask, owner_tools
from test_archive import SAT, queue_analysis, seed_week
from test_flow import run
from test_reports import WED, local, start

HOUR = BREAKDOWNS["hour"]


def seg(name, spend, leads, *, impressions=1000, clicks=20):
    return InsightRow(level="account", id="act_1", name="TTA kabinet", campaign="", adset="", day=None, spend=spend,
                      impressions=impressions, reach=impressions // 2, clicks=clicks, leads=leads, frequency=1.5,
                      segment=name)


def hour(h, spend, leads):
    return seg(f"{h:02d}:00–{(h + 1) % 24:02d}:00", spend, leads)


SEGMENTS = {
    "age": [seg("18-24", 10.0, 5), seg("25-34", 30.0, 20), seg("35-44", 8.0, 2), seg("45-54", 2.0, 0)],
    "gender": [seg("ayol", 35.0, 22), seg("erkak", 15.0, 5)],
    "region": [seg("Toshkent shahri", 30.0, 15), seg("Samarqand viloyati", 20.0, 12)],
    "platform": [seg("Instagram", 40.0, 24), seg("Facebook", 10.0, 3)],
    "placement": [seg("Instagram Reels", 25.0, 18), seg("Instagram Stories", 15.0, 6), seg("Facebook lenta", 10.0, 3)],
    "device": [seg("Android telefon", 35.0, 20), seg("iPhone", 15.0, 7)],
    "hour": [hour(9, 4.0, 1), hour(10, 4.0, 2), hour(11, 4.0, 1), hour(18, 6.0, 4), hour(19, 6.0, 4), hour(20, 6.0, 4),
             hour(2, 1.0, 0)],
}


class SegFake(FakeMeta):
    """FakeMeta + kesimlar va so'rovlar jurnali (kesim, boshi, oxiri)."""

    def __init__(self):
        super().__init__()
        self.segments = {kind: list(rows) for kind, rows in SEGMENTS.items()}
        self.asked = []

    async def insights(self, level, since, until, *, by_day=False, breakdown=None):
        if breakdown:
            self.asked.append((breakdown, since, until))
        return await super().insights(level, since, until, by_day=by_day, breakdown=breakdown)


# --------------------------------------------------------------------------- Meta mijozi
def test_segment_labels_and_graph_breakdowns():
    assert segment_label("age", {"age": "25-34"}) == "25-34" and segment_label("age", {"age": "Unknown"}) == "noma'lum"
    assert [segment_label("gender", {"gender": g}) for g in ("female", "male", "unknown")] == ["ayol", "erkak", "noma'lum"]
    assert segment_label("platform", {"publisher_platform": "instagram"}) == "Instagram"
    assert segment_label("placement", {"publisher_platform": "instagram", "platform_position": "instagram_reels"}) == \
        "Instagram Reels"
    assert segment_label("placement", {"publisher_platform": "facebook", "platform_position": "feed"}) == "Facebook lenta"
    assert segment_label("placement", {"publisher_platform": "instagram", "platform_position": "new_place"}) == \
        "Instagram new place"  # notanish joylashuv — o'qiladigan ko'rinishda
    assert segment_label("device", {"impression_device": "android_smartphone"}) == "Android telefon"
    assert segment_label("hour", {HOUR: "09:00:00 - 09:59:59"}) == "09:00–10:00"
    assert segment_label("hour", {HOUR: "23:00:00 - 23:59:59"}) == "23:00–00:00"
    assert [region_label(n) for n in ("Tashkent", "Samarqand Region", "Fergana Region", "Bukhara Province",
                                      "Toshkent Viloyati", "Andijan", "Atlantis")] == [
        "Toshkent shahri", "Samarqand viloyati", "Farg'ona viloyati", "Buxoro viloyati", "Toshkent viloyati",
        "Andijon", "Atlantis"]

    async def go():
        log = []

        async def handle(request):
            query = dict(request.query)
            log.append(query)
            rows = {
                "age": [{"age": "25-34", "spend": "12.5", "impressions": "900", "clicks": "18",
                         "actions": [{"action_type": "lead", "value": "5"}]}],
                "publisher_platform,platform_position": [
                    {"publisher_platform": "instagram", "platform_position": "instagram_stories", "spend": "3",
                     "impressions": "400", "clicks": "4", "actions": [{"action_type": "lead", "value": "1"}]}],
                HOUR: [{HOUR: "18:00:00 - 18:59:59", "spend": "2", "impressions": "100", "clicks": "3",
                        "actions": [{"action_type": "onsite_conversion.lead_grouped", "value": "2"}]}],
            }.get(query.get("breakdowns", ""), [])
            return web.json_response({"data": rows})

        app = web.Application()
        app.router.add_get("/{tail:.*}", handle)
        server = TestServer(app)
        await server.start_server()
        try:
            client = GraphMetaAds("EAGtoken123", "123", base_url=str(server.make_url("")).rstrip("/"))
            rows = await client.insights("account", SAT - timedelta(days=6), SAT, breakdown="age")
            assert [(r.segment, r.spend, r.leads, r.impressions) for r in rows] == [("25-34", 12.5, 5, 900)]
            assert log[-1]["breakdowns"] == "age" and "reach" in log[-1]["fields"]
            assert "EAGtoken123" not in json.dumps(log[-1])  # token faqat sarlavhada

            rows = await client.insights("account", SAT, SAT, breakdown="placement")
            assert rows[0].segment == "Instagram Stories"
            assert log[-1]["breakdowns"] == "publisher_platform,platform_position"

            rows = await client.insights("account", SAT, SAT, breakdown="hour")
            assert (rows[0].segment, rows[0].leads) == ("18:00–19:00", 2)
            assert "reach" not in log[-1]["fields"] and "frequency" not in log[-1]["fields"]  # soatda yo'q

            await client.insights("campaign", SAT, SAT)
            assert "breakdowns" not in log[-1]  # kesimsiz so'rov o'zgarmadi
            with pytest.raises(ValueError):
                await client.insights("account", SAT, SAT, breakdown="zodiac")
        finally:
            await server.close()
    run(go())


def test_segment_helpers():
    items = segments(SEGMENTS["age"])
    assert [i["segment"] for i in items] == ["25-34", "18-24", "35-44", "45-54"]  # sarf bo'yicha
    assert items[0] == {"segment": "25-34", "spend": 30.0, "meta_leads": 20, "spend_share_pct": 60.0,
                        "cost_per_meta_lead": 1.5, "ctr_pct": 2.0, "cpm": 30.0, "impressions": 1000, "clicks": 20}
    assert "cost_per_meta_lead" not in items[3]  # lid yo'q
    best, worst = cheapest(items)
    assert (best["segment"], worst["segment"]) == ("25-34", "18-24")  # 35-44 — 2 ta lid, hisobga olinmaydi
    assert cheapest(segments(SEGMENTS["age"][2:])) == (None, None)

    blocks = segments(hour_blocks(SEGMENTS["hour"]), by_time=True, detailed=False)
    assert [(b["segment"], b["spend"], b["meta_leads"]) for b in blocks] == [
        ("00–03", 1.0, 0), ("09–12", 12.0, 4), ("18–21", 18.0, 12)]
    assert "impressions" not in blocks[0] and "cpm" not in blocks[0]


# --------------------------------------------------------------------------- /reklama
def test_reklama_block_and_kesim_command(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            await seed_week(env)
            reports = env.ctx.reports
            reports.now = lambda: local(SAT, "21:00")

            env.session.clear()
            await env.send_text("/reklama kesim")  # ulanmagan
            assert "Meta Ads ulanmagan" in env.session.of("SendMessage")[-1].text

            fake = connect(env, SegFake())
            env.session.clear()
            await env.send_text("/reklama")
            text = env.session.of("SendMessage")[-1].text
            assert "👥 <b>Kimga arzon (7 kun, Meta lid narxi)</b>" in text
            for part in ("• Yosh: <b>25-34 $1.50 (60%)</b> · 18-24 $2.00 (20%) · 35-44 $4.00 (16%) · 45-54 lid yo'q (4%)",
                         "• Jins: <b>ayol $1.59 (70%)</b> · erkak $3.00 (30%)",
                         "• Joylashuv: <b>Instagram Reels $1.39 (50%)</b> · Instagram Stories $2.50 (30%) · "
                         "Facebook lenta $3.33 (20%)",
                         "• Hudud: Toshkent shahri $2.00 (60%) · <b>Samarqand viloyati $1.67 (40%)</b>",
                         "• Soat: arzon <b>18–21 $1.50</b> · qimmat 09–12 $3.00",
                         "Batafsil: /reklama kesim"):
                assert part in text, part
            assert text.index("Kampaniyalar (7 kun)") < text.index("Kimga arzon") < text.index("Muammoli reklamalar")
            assert {b for b, _, _ in fake.asked} == {"age", "gender", "placement", "region", "hour"}
            assert {(s, u) for _, s, u in fake.asked} == {(SAT - timedelta(days=6), SAT)}

            env.session.clear()
            await env.send_text("/reklama kesim")
            assert env.session.of("SendMessage")[0].text == "👥 Kesimlar olinmoqda…"
            text = env.session.of("SendMessage")[-1].text
            assert "👥 <b>Reklama kesimlari — 7 kun</b> (18.10–24.10.2026, kalendar kunlar)" in text
            assert "«TTA kabinet» · jami $50.00 · 8 Meta lid ($6.25)" in text
            for part in ("<b>Yosh</b>", "• 25-34 — $30.00 (60%) · 20 lid · $1.50 · CTR 2.0% ✅",
                         "• 18-24 — $10.00 (20%) · 5 lid · $2.00 · CTR 2.0% 🔻", "• 45-54 — $2.00 (4%) · 0 lid · lid yo'q",
                         "<b>Platforma</b>", "<b>Qurilma</b>", "• Android telefon — $35.00 (70%) · 20 lid · $1.75",
                         "<b>Soat</b> (kabinet vaqti, 3 soatlik)", "• 00–03 — $1.00", "Boshqa davr: /reklama kesim 30"):
                assert part in text, part
            assert text.index("• 00–03") < text.index("• 09–12") < text.index("• 18–21")  # vaqt tartibida
            assert text.index("<b>Yosh</b>") < text.index("<b>Jins</b>") < text.index("<b>Soat</b>")

            fake.asked.clear()
            env.session.clear()
            await env.send_text("/ads kesim 30")
            assert "— 30 kun</b> (25.09–24.10.2026" in env.session.of("SendMessage")[-1].text
            assert {(s, u) for _, s, u in fake.asked} == {(SAT - timedelta(days=29), SAT)}
            assert {b for b, _, _ in fake.asked} == set(SEGMENT_KINDS)

            # bitta kesim olinmasa — qolganlari ko'rinadi; hammasi olinmasa — sababi
            fake.segments["region"] = MetaAdsError("Meta so'rovlar chegarasiga yetildi", retryable=True)
            reports.ads._cache.clear()
            env.session.clear()
            await env.send_text("/reklama")
            text = env.session.of("SendMessage")[-1].text
            assert "• Yosh:" in text and "• Hudud:" not in text and "Kesimlar: ⚠️" not in text
            fake.segments = {kind: MetaAdsError("Tokenga ruxsat yetmaydi", auth=True) for kind in SEGMENT_KINDS}
            reports.ads._cache.clear()
            env.session.clear()
            await env.send_text("/reklama")
            text = env.session.of("SendMessage")[-1].text
            assert "👥 Kesimlar: ⚠️ Tokenga ruxsat yetmaydi" in text and "<b>Bugun</b>" in text

            await env.db.add_member(MEMBER, "Ali", "ali")
            await env.send_text("/reklama kesim", user_id=MEMBER)
            assert env.session.of("SendMessage")[-1].text == "Bu buyruq faqat bot egasi uchun."
        finally:
            await env.close()
    run(go())


# --------------------------------------------------------------------------- tavsiya va AI suhbati
def test_advice_digest_and_ai_tool_breakdown(tmp_path):
    async def go():
        env = await start(tmp_path)
        try:
            await seed_week(env)
            await queue_analysis(env)
            reports = env.ctx.reports
            await reports.analyze_pending()
            fake = connect(env, SegFake())
            fake.segments["region"] = [seg(f"Hudud {n:02d}", 20.0 - n, 3) for n in range(15)]
            fake.segments["hour"] = [hour(h, 1.0, 1) for h in (20, 3, 11)] + fake.segments["hour"]

            data = (await reports.advisor.digest(WED, local(WED, "20:30")))["ads"]
            assert set(data["segments_7d"]) == set(SEGMENT_KINDS)
            assert set(data["segments_30d"]) == {"age", "gender", "region", "placement", "hour"}
            assert "Faqat Meta ma'lumoti" in data["segments_note"]
            assert data["segments_7d"]["age"][0] == {"segment": "25-34", "spend": 30.0, "meta_leads": 20,
                                                     "spend_share_pct": 60.0, "cost_per_meta_lead": 1.5, "ctr_pct": 2.0}
            assert len(data["segments_7d"]["region"]) == 12  # 15 tadan eng ko'p sarflangan 12 tasi
            hours = [h["segment"] for h in data["segments_7d"]["hour"]]
            assert hours == sorted(hours) and hours[0] == "02:00–03:00"  # soat — vaqt tartibida, bloklarsiz
            asked = {(b, s) for b, s, _ in fake.asked}
            assert ("age", WED - timedelta(days=6)) in asked and ("age", WED - timedelta(days=29)) in asked
            assert ("device", WED - timedelta(days=29)) not in asked  # 30 kunda — faqat asosiy kesimlar
            packed = reports.advisor.pack(await reports.advisor.digest(WED, local(WED, "20:30")))
            assert '"segments_7d":' in packed and "Instagram Reels" in packed
            assert "segments_7d" in SYSTEM and "3 tadan kam lidli kesimdan xulosa qilma" in SYSTEM

            fake.segments = {kind: MetaAdsError("Meta serveri vaqtincha javob bermayapti", retryable=True)
                             for kind in SEGMENT_KINDS}
            reports.ads._cache.clear()
            data = (await reports.advisor.digest(WED, local(WED, "20:30")))["ads"]
            assert data["segments_7d"] == {"unavailable": "Meta serveri vaqtincha javob bermayapti"}
            assert data["last_7_days"]["spend"] == 50.0  # qolgan reklama ma'lumoti joyida
            fake.segments = {kind: list(rows) for kind, rows in SEGMENTS.items()}
            reports.ads._cache.clear()

            reports.now = lambda: local(SAT, "21:00")
            tools = owner_tools(env)
            spec = next(s for s in tools.specs() if s["name"] == "ads_stats")
            assert spec["input_schema"]["properties"]["breakdown"]["enum"] == list(SEGMENT_KINDS)
            found = await ask(tools, "ads_stats", level="account", breakdown="placement", period="this_week")
            assert found["breakdown"] == "joylashuv" and "segments_note" in found
            assert [r["segment"] for r in found["rows"]] == ["Instagram Reels", "Instagram Stories", "Facebook lenta"]
            assert found["rows"][0]["spend_share_pct"] == 50.0 and found["rows"][0]["cost_per_meta_lead"] == 1.39
            assert found["totals"]["spend"] == 50.0  # jami — kesimsiz

            found = await ask(tools, "ads_stats", level="account", breakdown="hour", period="this_week")
            assert [r["segment"] for r in found["rows"]][:2] == ["02:00–03:00", "09:00–10:00"]  # vaqt tartibida
            assert len(found["rows"]) == 7 and "more_rows" not in found

            found = await ask(tools, "ads_stats", breakdown="gender", period="this_week")  # level=campaign
            assert found["level"] == "campaign" and found["rows"][0]["segment"] == "ayol"
            assert (await ask(tools, "ads_stats", breakdown="zodiac"))["error"].startswith("breakdown:")
            assert "breakdown" not in await ask(tools, "ads_stats", period="this_week")  # kesimsiz — avvalgidek
        finally:
            await env.close()
    run(go())
