"""v1.22 — zaxira AI adapterlari (bot/llm.py): OpenAI Responses API va Gemini generateContent.

So'rov botning odatdagi (Claude Messages) ko'rinishida keladi va javob ham shu ko'rinishda qaytadi; bu yerda xizmatga
aynan nima ketishi va javob qanday o'qilishi tekshiriladi (rasmiy hujjatlardagi ko'rinish bo'yicha)."""
import asyncio
import base64
import json

import httpx2
import pytest

import fakes
from bot import llm
from bot.llm import Block, GeminiNative, OpenAIResponses, ProviderError, Request
from bot.models import cost_usd, usage_numbers

OPENAI_KEY = "sk-proj-" + "a" * 40
GEMINI_KEY = "AIzaSy" + "B" * 33
PDF = base64.b64encode(b"%PDF-1.4 sinov").decode()
PNG = base64.b64encode(b"\x89PNG sinov").decode()
TOOL = {
    "name": "create_document", "description": "Hujjat yaratadi",
    "input_schema": {"type": "object", "properties": {
        "title": {"type": "string"},
        "rows": {"type": "array", "items": {"type": "array", "items": {"type": ["string", "number", "null"]}}},
    }, "required": ["title"], "additionalProperties": False},
}
LOCATION = {"city": "Tashkent", "timezone": "Asia/Tashkent"}


def run(coro):
    return asyncio.run(coro)


async def no_sleep(seconds):
    return None


def openai(responses, **options):
    api = fakes.FakeHTTP(responses)
    adapter = OpenAIResponses(OPENAI_KEY, ("gpt-5.6-luna", "gpt-6.2-sol", "gpt-6.2-astra"), transport=api.transport,
                              **options)
    adapter._sleep = no_sleep
    return api, adapter


def gemini(responses, **options):
    api = fakes.FakeHTTP(responses)
    adapter = GeminiNative(GEMINI_KEY, ("gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-4-carbon"),
                           transport=api.transport, **options)
    adapter._sleep = no_sleep
    return api, adapter


class Recorder(llm.Sink):
    def __init__(self):
        self.events = []

    async def start(self, model):
        self.events.append(("start", model))

    async def thinking(self):
        self.events.append(("thinking",))

    async def search(self, query):
        self.events.append(("search", query))

    async def block(self, kind):
        self.events.append(("block", kind))

    async def text(self, piece):
        self.events.append(("text", piece))

    def texts(self):
        return "".join(e[1] for e in self.events if e[0] == "text")


def user(*blocks):
    return {"role": "user", "content": list(blocks)}


def text(value):
    return {"type": "text", "text": value}


IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}
PDF_BLOCK = {"type": "document", "title": "shartnoma.pdf",
             "source": {"type": "base64", "media_type": "application/pdf", "data": PDF}}
DOC_TEXT = {"type": "document", "title": "jadval.xlsx", "source": {"type": "text", "media_type": "text/plain", "data": "A;B"}}


# ----------------------------------------------------------------------------- umumiy
def test_key_helpers_never_reveal_the_key():
    assert llm.detect_kind("sk-ant-api03-xyz") == "claude" and llm.detect_kind(OPENAI_KEY) == "openai"
    assert llm.detect_kind(GEMINI_KEY) == "gemini" and llm.detect_kind("ghp_token") == ""
    assert llm.mask(OPENAI_KEY) == "…aaaa" and llm.mask("qisqa") == "…"
    ident = llm.key_id("openai", OPENAI_KEY)
    assert ident.startswith("openai-") and OPENAI_KEY[8:20] not in ident and len(ident) == 17
    assert llm.key_id("openai", OPENAI_KEY + "\n") == ident
    dirty = f"Incorrect API key provided: {OPENAI_KEY[:12]}***{OPENAI_KEY[-4:]}. Find it at…"
    assert "sk-proj" not in llm.scrub(dirty) and "Incorrect API key" in llm.scrub(dirty)
    assert GEMINI_KEY not in llm.scrub(f"key={GEMINI_KEY} is invalid")
    err = ProviderError(401, dirty, reason="auth")
    assert "sk-proj" not in err.message and "sk-proj" not in str(err)


# ----------------------------------------------------------------------------- OpenAI: so'rov
def test_openai_request_maps_everything():
    async def go():
        api, adapter = openai([fakes.oa_answer("Javob")])
        req = Request(
            system="Sen yordamchisan", effort="max", web_search=True, max_tokens=64000, search_max_uses=5,
            location=LOCATION, tools=[TOOL],
            messages=[
                {"role": "user", "content": "Salom"},
                {"role": "assistant", "content": [text("Vaalaykum")]},
                user(IMAGE, PDF_BLOCK, DOC_TEXT, text("Shularni ko'r")),
            ],
        )
        reply = await adapter.generate(req, tier=2, stream=False)
        body, url, headers = api.requests[0], api.urls[0], api.headers[0]
        assert url == "https://api.openai.com/v1/responses" and OPENAI_KEY not in url
        assert headers["authorization"] == f"Bearer {OPENAI_KEY}"
        assert body["model"] == "gpt-6.2-astra" and body["instructions"] == "Sen yordamchisan"
        assert body["store"] is False and body["include"] == ["reasoning.encrypted_content"]
        assert body["max_output_tokens"] == 64000 and body["reasoning"] == {"effort": "high"} and "stream" not in body
        assert body["max_tool_calls"] == 5
        search, function = body["tools"]
        assert search == {"type": "web_search", "user_location": {"type": "approximate", **LOCATION}}
        assert function == {"type": "function", "name": "create_document", "description": "Hujjat yaratadi",
                            "parameters": TOOL["input_schema"], "strict": False}
        first, second, third = body["input"]
        assert first == {"role": "user", "content": "Salom"} and second == {"role": "assistant", "content": "Vaalaykum"}
        image, pdf, doc, question = third["content"]
        assert image == {"type": "input_image", "image_url": f"data:image/png;base64,{PNG}"}
        assert pdf == {"type": "input_file", "filename": "shartnoma.pdf", "file_data": f"data:application/pdf;base64,{PDF}"}
        assert doc == {"type": "input_text", "text": "[Hujjat: jadval.xlsx]\nA;B"}
        assert question == {"type": "input_text", "text": "Shularni ko'r"}
        assert reply.stop_reason == "end_turn" and reply.content[0].text == "Javob" and reply.model == "gpt-6.2-astra"
        await adapter.close()
    run(go())


def test_openai_small_limit_and_default_effort():
    async def go():
        api, adapter = openai([fakes.oa_answer("simple")])
        await adapter.generate(Request(messages=[{"role": "user", "content": "x"}], max_tokens=1024), tier=0, stream=False)
        body = api.requests[0]
        assert body["model"] == "gpt-5.6-luna" and body["max_output_tokens"] == llm.MIN_OUTPUT_TOKENS
        assert "reasoning" not in body and "tools" not in body and "instructions" not in body
        await adapter.close()
    run(go())


# ----------------------------------------------------------------------------- OpenAI: javob
def test_openai_reply_text_sources_usage_and_price():
    async def go():
        output = [fakes.oa_reasoning(), fakes.oa_search("dollar kursi"), fakes.oa_search("cbu.uz kurs"),
                  fakes.oa_text("Kurs 12 500 so'm.", [("https://cbu.uz/kurs", "Markaziy bank"), ("https://kun.uz/a", "Kun.uz")])]
        api, adapter = openai([(200, fakes.oa_response(output, input_tokens=5000, cached=1000, output_tokens=400, reasoning=150))])
        reply = await adapter.generate(Request(messages=[{"role": "user", "content": "kurs?"}], web_search=True), tier=1,
                                       stream=False)
        assert [b.type for b in reply.content] == ["text"] and reply.stop_reason == "end_turn"
        assert reply.content[0].citations == [
            {"type": "web_search_result_location", "url": "https://cbu.uz/kurs", "title": "Markaziy bank"},
            {"type": "web_search_result_location", "url": "https://kun.uz/a", "title": "Kun.uz"},
        ]
        numbers = usage_numbers(reply.usage)
        assert numbers["input"] == 4000 and numbers["cache_read"] == 1000 and numbers["output"] == 400
        assert numbers["thinking"] == 150 and numbers["searches"] == 2 and numbers["cache_write"] == 0
        # gpt-6.2-sol: $2 / $10 / $0.10 (kesh) va $10 / 1000 qidiruv
        assert cost_usd(reply.model, numbers) == pytest.approx((4000 * 2 + 400 * 10 + 1000 * 0.10) / 1e6 + 2 * 0.01)
        assert reply.served.startswith("gpt-6.2-sol") and reply.degraded == ()
        await adapter.close()
    run(go())


def test_openai_stop_reasons():
    async def go():
        cut = fakes.oa_response([fakes.oa_text("Chala")], status="incomplete", incomplete="max_output_tokens")
        empty = fakes.oa_response([fakes.oa_reasoning()], status="incomplete", incomplete="max_output_tokens")
        refusal = fakes.oa_response([{"type": "message", "role": "assistant", "content": [{"type": "refusal", "refusal": "Yo'q"}]}])
        broken = fakes.oa_response([{"type": "function_call", "call_id": "c1", "name": "create_document", "arguments": '{"title": "x'}],
                                   status="incomplete", incomplete="max_output_tokens")
        policy = fakes.oa_response([], status="failed", error={"code": "invalid_prompt", "message": "Policy"})
        api, adapter = openai([(200, cut), (200, empty), (200, refusal), (200, broken), (200, policy)])
        req = Request(messages=[{"role": "user", "content": "x"}], tools=[TOOL])
        first = await adapter.generate(req, 1, stream=False)
        assert first.stop_reason == "max_tokens" and first.content[0].text == "Chala"
        second = await adapter.generate(req, 1, stream=False)
        assert second.stop_reason == "max_tokens" and second.content == []
        third = await adapter.generate(req, 1, stream=False)
        assert third.stop_reason == "refusal" and third.stop_details == {"category": None, "explanation": "Yo'q"}
        fourth = await adapter.generate(req, 1, stream=False)
        assert fourth.stop_reason == "max_tokens" and fourth.content == []  # chala chaqiruv bajarilmaydi
        fifth = await adapter.generate(req, 1, stream=False)
        assert fifth.stop_reason == "refusal" and fifth.stop_details["explanation"] == "Policy"
        await adapter.close()
    run(go())


def test_openai_tool_round_replays_native_items():
    async def go():
        first_output = [fakes.oa_reasoning("BLOB"), fakes.oa_text("Hozir yarataman."),
                        fakes.oa_call("create_document", {"title": "Hisobot"}, "call_9")]
        api, adapter = openai([(200, fakes.oa_response(first_output)), fakes.oa_answer("Tayyor.")])
        history = [{"role": "user", "content": "Word qilib ber"}]
        reply = await adapter.generate(Request(messages=history, tools=[TOOL]), 1, stream=False)
        assert reply.stop_reason == "tool_use" and [b.type for b in reply.content] == ["text", "tool_use"]
        call = reply.content[1]
        assert call.id == "call_9" and call.name == "create_document" and call.input == {"title": "Hisobot"}
        assert call.to_anthropic() == {"type": "tool_use", "id": "call_9", "name": "create_document", "input": {"title": "Hisobot"}}
        history += [{"role": "assistant", "content": reply.content},
                    user({"type": "tool_result", "tool_use_id": "call_9", "content": "Fayl yuborildi"})]
        final = await adapter.generate(Request(messages=history, tools=[TOOL]), 1, stream=False)
        assert final.content[0].text == "Tayyor."
        sent = api.requests[1]["input"]
        assert sent[0] == {"role": "user", "content": "Word qilib ber"}
        assert sent[1:4] == first_output  # fikrlash (shifrlangan) va chaqiruv aynan qaytarildi
        assert sent[4] == {"type": "function_call_output", "call_id": "call_9", "output": "Fayl yuborildi"}
        await adapter.close()
    run(go())


def test_openai_accepts_claude_and_gemini_history():
    """Suhbat o'rtasida kalit almashsa: boshqa xizmat yozgan vosita qadamlari ham tushunarli ko'rinishda ketadi."""
    async def go():
        api, adapter = openai([fakes.oa_answer("Davom")])
        foreign = Block("tool_use", id="toolu_g1", name="create_document", input={"title": "A"}, call_id="fc-1")
        intro = Block("text", text="Mana")
        intro.native = ("gemini", [{"text": "Mana"}, {"functionCall": {"name": "create_document"}}])
        history = [
            {"role": "user", "content": "1"},
            {"role": "assistant", "content": [{"type": "thinking", "thinking": "…", "signature": "s"}, text("Boshladim"),
                                              {"type": "tool_use", "id": "toolu_c1", "name": "create_document", "input": {"title": "B"}}]},
            user({"type": "tool_result", "tool_use_id": "toolu_c1", "content": [text("OK-1")], "is_error": False}),
            {"role": "assistant", "content": [intro, foreign]},
            user({"type": "tool_result", "tool_use_id": "toolu_g1", "content": "", "is_error": True}),
        ]
        await adapter.generate(Request(messages=history, tools=[TOOL]), 1, stream=False)
        sent = api.requests[0]["input"]
        assert sent[1] == {"role": "assistant", "content": "Boshladim"}
        assert sent[2] == {"type": "function_call", "call_id": "toolu_c1", "name": "create_document", "arguments": '{"title": "B"}'}
        assert sent[3] == {"type": "function_call_output", "call_id": "toolu_c1", "output": "OK-1"}
        assert sent[4] == {"role": "assistant", "content": "Mana"}
        assert sent[5]["type"] == "function_call" and sent[5]["call_id"] == "toolu_g1"
        assert sent[6] == {"type": "function_call_output", "call_id": "toolu_g1", "output": "Xato"}
        assert "thinking" not in json.dumps(sent)
        await adapter.close()
    run(go())


def test_openai_streaming_shows_text_live():
    async def go():
        response = fakes.oa_response([fakes.oa_reasoning(), fakes.oa_search("yangiliklar"), fakes.oa_text("Salom, dunyo!")])
        api, adapter = openai([fakes.oa_sse(response, ["Salom, ", "dunyo!"])])
        sink = Recorder()
        reply = await adapter.generate(Request(messages=[{"role": "user", "content": "x"}], web_search=True), 1, sink)
        assert api.requests[0]["stream"] is True
        assert sink.events[0] == ("start", "gpt-6.2-sol") and sink.texts() == "Salom, dunyo!"
        assert ("search", None) in sink.events and ("search", "yangiliklar") in sink.events
        assert sink.events.index(("block", "text")) < sink.events.index(("text", "Salom, "))
        assert reply.content[0].text == "Salom, dunyo!" and usage_numbers(reply.usage)["searches"] == 1
        await adapter.close()
    run(go())


def test_openai_stream_cut_and_stream_error():
    async def go():
        partial = "event: response.output_text.delta\ndata: " + json.dumps(
            {"type": "response.output_text.delta", "output_index": 0, "content_index": 0, "delta": "Sal"}) + "\n\n"
        failed = "event: error\ndata: " + json.dumps(
            {"type": "error", "error": {"type": "server_error", "code": "server_error", "message": "boom"}}) + "\n\n"
        api, adapter = openai([(200, partial.encode()), (200, partial.encode()), (200, partial.encode()),
                               (200, failed.encode()), (200, failed.encode()), (200, failed.encode())])
        with pytest.raises(ProviderError) as cut:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, Recorder())
        assert cut.value.reason == "network" and len(api.requests) == 3  # ikki marta qayta urinildi
        with pytest.raises(ProviderError) as err:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, Recorder())
        assert err.value.reason == "busy" and "boom" in err.value.message
        await adapter.close()
    run(go())


# ----------------------------------------------------------------------------- OpenAI: xatolar va moslashish
@pytest.mark.parametrize("response, reason", [
    (fakes.oa_error(401, "Incorrect API key provided: sk-proj-abc***xyz1.", code="invalid_api_key"), "auth"),
    (fakes.oa_error(429, "You exceeded your current quota, please check your plan and billing details.",
                    code="insufficient_quota", etype="insufficient_quota"), "credits"),
    (fakes.oa_error(429, "Rate limit reached for gpt-6.2-sol", code="rate_limit_exceeded", headers={"retry-after": "20"}), "rate"),
    (fakes.oa_error(403, "Country, region, or territory not supported", code="unsupported_country_region_territory"), "denied"),
    (fakes.oa_error(503, "The server is overloaded", etype="server_error"), "busy"),
    (fakes.oa_error(400, "This model's maximum context length is 1050000 tokens.", code="context_length_exceeded"), "request"),
])
def test_openai_error_reasons(response, reason):
    async def go():
        api, adapter = openai([response] * 4)
        with pytest.raises(ProviderError) as err:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}], effort="low"), 1, stream=False)
        assert err.value.reason == reason and "sk-proj" not in err.value.message
        if reason == "rate":
            assert err.value.retry_after == 20 and len(api.requests) == 1  # uzoq kutish — qayta urinilmaydi
        if reason == "busy":
            assert len(api.requests) == 3  # vaqtinchalik: ikki marta qayta
        if reason == "request":
            assert len(api.requests) == 1  # juda uzun so'rov — sozlamani olib tashlab qayta urinish foydasiz
        await adapter.close()
    run(go())


def test_openai_network_errors():
    async def go():
        def refuse():
            raise httpx2.ConnectError("no route")

        def slow():
            raise httpx2.ReadTimeout("slow")

        api, adapter = openai([refuse, refuse, refuse, slow])
        with pytest.raises(ProviderError) as err:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, stream=False)
        assert err.value.reason == "network" and len(api.requests) == 3
        with pytest.raises(ProviderError) as late:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, stream=False)
        assert late.value.reason == "network" and late.value.code == "timeout" and len(api.requests) == 4
        await adapter.close()
    run(go())


def test_openai_model_fallback_is_remembered():
    async def go():
        missing = fakes.oa_error(404, "The model `gpt-6.2-astra` does not exist or you do not have access to it.",
                                 code="model_not_found")
        api, adapter = openai([missing, fakes.oa_answer("Sol javobi", model="gpt-6.2-sol"), fakes.oa_answer("Yana")])
        req = Request(messages=[{"role": "user", "content": "x"}])
        reply = await adapter.generate(req, tier=2, stream=False)
        assert [r["model"] for r in api.requests] == ["gpt-6.2-astra", "gpt-6.2-sol"]
        assert reply.model == "gpt-6.2-sol" and reply.content[0].text == "Sol javobi"
        await adapter.generate(req, tier=2, stream=False)
        assert api.requests[2]["model"] == "gpt-6.2-sol"  # topilmagan model bir muddat qayta sinalmaydi
        assert adapter.candidates(2) == ["gpt-6.2-sol", "gpt-5.6-luna", "gpt-6.2-astra"]
        assert adapter.candidates(0) == ["gpt-5.6-luna", "gpt-6.2-sol", "gpt-6.2-astra"]
        await adapter.close()
    run(go())


def test_openai_all_models_missing():
    async def go():
        missing = fakes.oa_error(404, "The model does not exist", code="model_not_found")
        api, adapter = openai([missing, missing, missing])
        with pytest.raises(ProviderError) as err:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), tier=1, stream=False)
        assert err.value.reason == "model" and [r["model"] for r in api.requests] == ["gpt-6.2-sol", "gpt-5.6-luna", "gpt-6.2-astra"]
        await adapter.close()
    run(go())


def test_openai_drops_rejected_options_and_remembers():
    async def go():
        bad_effort = fakes.oa_error(400, "Unsupported value: 'reasoning.effort' does not support 'low'.", param="reasoning.effort")
        bad_include = fakes.oa_error(400, "Encrypted content is not supported with this model.", param="include")
        bad_search = fakes.oa_error(400, "Hosted tool 'web_search' is not supported with gpt-6.2-sol.", param="tools")
        api, adapter = openai([bad_effort, bad_include, bad_search, fakes.oa_answer("Qidiruvsiz javob"), fakes.oa_answer("2")])
        req = Request(messages=[{"role": "user", "content": "x"}], effort="low", web_search=True, location=LOCATION, tools=[TOOL])
        reply = await adapter.generate(req, 1, stream=False)
        assert len(api.requests) == 4 and reply.content[0].text == "Qidiruvsiz javob" and reply.degraded == ("search",)
        final = api.requests[3]
        assert "reasoning" not in final and "include" not in final and "max_tool_calls" not in final
        assert [t["type"] for t in final["tools"]] == ["function"]
        await adapter.generate(req, 1, stream=False)  # keyingi so'rov: rad etilgan sozlamalar darhol yuborilmaydi
        again = api.requests[4]
        assert "reasoning" not in again and "include" not in again and [t["type"] for t in again["tools"]] == ["function"]
        await adapter.close()
    run(go())


def test_openai_unverified_org_answers_without_streaming():
    """Tasdiqlanmagan tashkilot kuchli modelni oqimsiz ishlata oladi: model almashtirilmaydi, faqat oqim o'chadi."""
    async def go():
        unverified = fakes.oa_error(400, "Your organization must be verified to stream this model. Please go to "
                                         "https://platform.openai.com/settings/organization/general and click on Verify.",
                                    code="unsupported_value", param="stream")
        api, adapter = openai([unverified, fakes.oa_answer("Oqimsiz javob", model="gpt-6.2-astra"),
                               fakes.oa_answer("Yana", model="gpt-6.2-astra")])
        sink = Recorder()
        reply = await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 2, sink)
        assert [r["model"] for r in api.requests] == ["gpt-6.2-astra"] * 2 and reply.content[0].text == "Oqimsiz javob"
        assert api.requests[0]["stream"] is True and "stream" not in api.requests[1] and reply.degraded == ()
        assert "include" in api.requests[1] and adapter.candidates(2)[0] == "gpt-6.2-astra"  # boshqa sozlamalar joyida
        await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 2, sink)
        assert "stream" not in api.requests[2]  # eslab qolindi
        await adapter.close()
    run(go())


def test_output_limit_is_dropped_when_rejected():
    async def go():
        too_big = fakes.oa_error(400, "Invalid 'max_output_tokens': integer above maximum value. Expected a value <= 32768, "
                                      "but got 96000 instead.", param="max_output_tokens", code="integer_above_max_value")
        api, adapter = openai([too_big, fakes.oa_answer("Javob")])
        reply = await adapter.generate(Request(messages=[{"role": "user", "content": "x"}], max_tokens=96000), 1, stream=False)
        assert api.requests[0]["max_output_tokens"] == 96000 and "max_output_tokens" not in api.requests[1]
        assert reply.content[0].text == "Javob" and "include" in api.requests[1]
        gm_api, gm = gemini([fakes.gm_error(400, "Unable to submit request because it has a maxOutputTokens value of 65536 "
                                                 "but the supported range is from 1 (inclusive) to 32769 (exclusive)."),
                             fakes.gm_answer("Javob")])
        await gm.generate(Request(messages=[{"role": "user", "content": "x"}], effort="low", max_tokens=96000), 1, stream=False)
        assert gm_api.requests[0]["generationConfig"]["maxOutputTokens"] == 65536
        assert gm_api.requests[1]["generationConfig"] == {"thinkingConfig": {"thinkingLevel": "low"}}
        await adapter.close()
        await gm.close()
    run(go())


def test_openai_pdf_falls_back_to_text(monkeypatch):
    async def go():
        from bot import pdfs
        monkeypatch.setattr(pdfs, "text", lambda data, limit=0: "Shartnoma matni: 5 000 000 so'm")
        bad_file = fakes.oa_error(400, "Invalid input: file inputs (input_file) are not supported for this model.", param="input")
        api, adapter = openai([bad_file, fakes.oa_answer("5 mln")])
        reply = await adapter.generate(Request(messages=[user(PDF_BLOCK, text("Summa?"))]), 1, stream=False)
        assert reply.degraded == ("pdf",) and reply.content[0].text == "5 mln"
        parts = api.requests[1]["input"][0]["content"]
        assert parts[0] == {"type": "input_text", "text": "[PDF «shartnoma.pdf» matni]\nShartnoma matni: 5 000 000 so'm"}
        await adapter.close()
    run(go())


def test_openai_unknown_400_tries_soft_then_hard_options():
    async def go():
        vague = fakes.oa_error(400, "Invalid request.")
        api, adapter = openai([vague, vague, fakes.oa_answer("Oxiri javob")])
        req = Request(messages=[{"role": "user", "content": "x"}], effort="high", web_search=True)
        reply = await adapter.generate(req, 1, stream=False)
        assert reply.degraded == ("search",) and len(api.requests) == 3
        assert "reasoning" not in api.requests[1] and "tools" in api.requests[1]  # avval ixtiyoriy sozlamalar
        assert "tools" not in api.requests[2]  # keyin qidiruv
        # Aybdor qidiruv edi: keyingi so'rovda ixtiyoriy sozlamalar qaytadi, qidiruv esa yuborilmaydi
        api.responses.append(fakes.oa_answer("Yana"))
        await adapter.generate(req, 1, stream=False)
        assert api.requests[3]["reasoning"] == {"effort": "high"} and "include" in api.requests[3] and "tools" not in api.requests[3]
        api2, plain = openai([vague, vague])
        with pytest.raises(ProviderError) as err:  # olib tashlaydigan narsa qolmasa — xato o'zi
            await plain.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, stream=False)
        assert err.value.reason == "request" and len(api2.requests) == 2
        await adapter.close()
        await plain.close()
    run(go())


# ----------------------------------------------------------------------------- Gemini: so'rov
def test_gemini_schema_conversion():
    schema = llm.gemini_schema(TOOL["input_schema"])
    assert "additionalProperties" not in schema and schema["required"] == ["title"]
    cell = schema["properties"]["rows"]["items"]["items"]
    assert cell == {"type": "string", "nullable": True}  # matn yoki son — matn (bot sonni o'zi ajratadi)
    assert llm.gemini_schema({"type": ["integer", "number"]}) == {"type": "integer"}
    assert llm.gemini_schema({"type": ["string", "null"], "enum": [1, "a"], "default": "x"}) == {
        "type": "string", "nullable": True, "enum": ["1", "a"]}


def test_gemini_request_maps_everything():
    async def go():
        api, adapter = gemini([fakes.gm_answer("Javob")])
        empty_tool = {"name": "bot_status", "description": "Bot holati", "input_schema": {"type": "object", "properties": {}}}
        req = Request(
            system="Sen yordamchisan", effort="xhigh", web_search=True, max_tokens=96000, tools=[TOOL, empty_tool],
            messages=[
                {"role": "user", "content": "Salom"},
                {"role": "assistant", "content": [text("Vaalaykum")]},
                user(IMAGE, PDF_BLOCK, DOC_TEXT, text("Shularni ko'r")),
            ],
        )
        reply = await adapter.generate(req, tier=2, stream=False)
        body, url, headers = api.requests[0], api.urls[0], api.headers[0]
        assert url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-carbon:generateContent"
        assert headers["x-goog-api-key"] == GEMINI_KEY and GEMINI_KEY not in url
        assert body["systemInstruction"] == {"parts": [{"text": "Sen yordamchisan"}]}
        assert body["generationConfig"] == {"maxOutputTokens": 65536, "thinkingConfig": {"thinkingLevel": "high"}}
        search, functions = body["tools"]
        assert search == {"googleSearch": {}}
        declared = functions["functionDeclarations"]
        assert declared[0]["name"] == "create_document" and declared[0]["parameters"]["type"] == "object"
        assert declared[1] == {"name": "bot_status", "description": "Bot holati"}  # bo'sh sxema yuborilmaydi
        assert body["toolConfig"] == {"includeServerSideToolInvocations": True}
        first, second, third = body["contents"]
        assert first == {"role": "user", "parts": [{"text": "Salom"}]}
        assert second == {"role": "model", "parts": [{"text": "Vaalaykum"}]}
        assert third["parts"] == [
            {"inlineData": {"mimeType": "image/png", "data": PNG}},
            {"inlineData": {"mimeType": "application/pdf", "data": PDF}},
            {"text": "[Hujjat: jadval.xlsx]\nA;B"},
            {"text": "Shularni ko'r"},
        ]
        assert reply.content[0].text == "Javob" and reply.model == "gemini-4-carbon"
        await adapter.close()
    run(go())


def test_gemini_default_effort_and_plain_tools():
    async def go():
        api, adapter = gemini([fakes.gm_answer("a"), fakes.gm_answer("b")])
        await adapter.generate(Request(messages=[{"role": "user", "content": "x"}], web_search=True), 0, stream=False)
        body = api.requests[0]
        assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "medium"}
        assert body["tools"] == [{"googleSearch": {}}] and "toolConfig" not in body  # faqat qidiruv — bayroq shart emas
        await adapter.generate(Request(messages=[{"role": "user", "content": "x"}], tools=[TOOL]), 0, stream=False)
        assert "toolConfig" not in api.requests[1] and "googleSearch" not in json.dumps(api.requests[1])
        assert api.urls[1].endswith("/models/gemini-3.5-flash-lite:generateContent")
        await adapter.close()
    run(go())


# ----------------------------------------------------------------------------- Gemini: javob
def test_gemini_reply_text_sources_usage_and_price():
    async def go():
        grounding = fakes.gm_grounding(["dollar kursi", "cbu kurs"], [("https://cbu.uz/kurs", "cbu.uz")])
        response = fakes.gm_response([{"text": "Kurs "}, {"text": "12 500 so'm.", "thoughtSignature": "S"}],
                                     prompt=5000, cached=1000, output=300, thoughts=200, grounding=grounding)
        api, adapter = gemini([(200, response)])
        reply = await adapter.generate(Request(messages=[{"role": "user", "content": "kurs?"}], web_search=True), 1, stream=False)
        assert len(reply.content) == 1 and reply.content[0].text == "Kurs 12 500 so'm." and reply.stop_reason == "end_turn"
        assert reply.content[0].citations == [{"type": "web_search_result_location", "url": "https://cbu.uz/kurs", "title": "cbu.uz"}]
        numbers = usage_numbers(reply.usage)
        assert numbers["input"] == 4000 and numbers["cache_read"] == 1000 and numbers["output"] == 500
        assert numbers["thinking"] == 200 and numbers["searches"] == 2
        # gemini-4-hydrogen: $1.50 / $7.50 / $0.075 (kesh) va $14 / 1000 qidiruv; fikrlash chiqish narxida
        assert cost_usd(reply.model, numbers) == pytest.approx((4000 * 1.5 + 500 * 7.5 + 1000 * 0.075) / 1e6 + 2 * 0.014)
        await adapter.close()
    run(go())


def test_gemini_stop_reasons():
    async def go():
        blocked = {"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}, "usageMetadata": {"promptTokenCount": 10}}
        api, adapter = gemini([
            (200, fakes.gm_response([{"text": "Chala"}], finish="MAX_TOKENS")),
            (200, fakes.gm_response([], finish="SAFETY")),
            (200, blocked),
            (200, fakes.gm_response([], finish="MALFORMED_FUNCTION_CALL")),
            (200, fakes.gm_response([], finish="MALFORMED_FUNCTION_CALL")),
            (200, fakes.gm_response([], finish="MALFORMED_FUNCTION_CALL")),
        ])
        req = Request(messages=[{"role": "user", "content": "x"}])
        assert (await adapter.generate(req, 1, stream=False)).stop_reason == "max_tokens"
        safety = await adapter.generate(req, 1, stream=False)
        assert safety.stop_reason == "refusal" and "SAFETY" in safety.stop_details["explanation"]
        prompt = await adapter.generate(req, 1, stream=False)
        assert prompt.stop_reason == "refusal" and "PROHIBITED_CONTENT" in prompt.stop_details["explanation"]
        with pytest.raises(ProviderError) as err:  # buzuq vosita chaqiruvi — vaqtinchalik xato (qayta urinilgan)
            await adapter.generate(req, 1, stream=False)
        assert err.value.reason == "busy" and len(api.requests) == 6
        await adapter.close()
    run(go())


def test_gemini_tool_round_keeps_signatures_and_ids():
    async def go():
        parts = [{"text": "Yarataman.", "thoughtSignature": "SIG-0"},
                 fakes.gm_call("create_document", {"title": "A"}, "fc-1", "SIG-1"),
                 fakes.gm_call("create_document", {"title": "B"}, "fc/2", None)]
        api, adapter = gemini([(200, fakes.gm_response(parts)), fakes.gm_answer("Tayyor.")])
        history = [{"role": "user", "content": "Ikkita fayl"}]
        reply = await adapter.generate(Request(messages=history, tools=[TOOL]), 1, stream=False)
        assert reply.stop_reason == "tool_use" and [b.type for b in reply.content] == ["text", "tool_use", "tool_use"]
        one, two = reply.content[1], reply.content[2]
        assert one.id == "fc-1" and one.call_id == "fc-1" and one.input == {"title": "A"}
        assert two.id.startswith("toolu_") and two.call_id == "fc/2"  # Claude qabul qilmaydigan belgi — yangi id
        history += [{"role": "assistant", "content": reply.content},
                    user({"type": "tool_result", "tool_use_id": one.id, "content": "A tayyor"},
                         {"type": "tool_result", "tool_use_id": two.id, "content": "Xato: joy yo'q", "is_error": True})]
        await adapter.generate(Request(messages=history, tools=[TOOL]), 1, stream=False)
        contents = api.requests[1]["contents"]
        assert contents[1] == {"role": "model", "parts": parts}  # imzolar va tartib aynan qaytarildi
        assert contents[2] == {"role": "user", "parts": [
            {"functionResponse": {"name": "create_document", "response": {"result": "A tayyor"}, "id": "fc-1"}},
            {"functionResponse": {"name": "create_document", "response": {"error": "Xato: joy yo'q"}, "id": "fc/2"}},
        ]}
        await adapter.close()
    run(go())


def test_gemini_accepts_claude_history_with_dummy_signature():
    async def go():
        api, adapter = gemini([fakes.gm_answer("Davom")])
        history = [
            {"role": "user", "content": "1"},
            {"role": "assistant", "content": [text("Boshladim"),
                                              {"type": "tool_use", "id": "toolu_c1", "name": "create_document", "input": {"title": "B"}},
                                              {"type": "tool_use", "id": "toolu_c2", "name": "create_document", "input": {"title": "C"}}]},
            user({"type": "tool_result", "tool_use_id": "toolu_c1", "content": "OK-1"},
                 {"type": "tool_result", "tool_use_id": "toolu_c2", "content": "OK-2"}),
        ]
        await adapter.generate(Request(messages=history, tools=[TOOL]), 1, stream=False)
        model_turn, answers = api.requests[0]["contents"][1], api.requests[0]["contents"][2]
        assert model_turn["parts"] == [
            {"text": "Boshladim"},
            {"functionCall": {"name": "create_document", "args": {"title": "B"}}, "thoughtSignature": llm.SKIP_SIGNATURE},
            {"functionCall": {"name": "create_document", "args": {"title": "C"}}},  # faqat birinchisi imzoli
        ]
        assert answers["parts"] == [
            {"functionResponse": {"name": "create_document", "response": {"result": "OK-1"}}},
            {"functionResponse": {"name": "create_document", "response": {"result": "OK-2"}}},
        ]
        await adapter.close()
    run(go())


def test_gemini_streaming_and_search_steps():
    async def go():
        chunks = [
            {"candidates": [{"content": {"role": "model", "parts": [{"text": "x", "thought": True}]}}]},
            {"candidates": [{"content": {"role": "model", "parts": [
                {"toolCall": {"toolType": "GOOGLE_SEARCH_WEB", "args": {"queries": ["dollar kursi"]}, "id": "s1"}, "thoughtSignature": "T1"},
                {"toolResponse": {"toolType": "GOOGLE_SEARCH_WEB", "id": "s1",
                                  "response": {"results": [{"title": "Markaziy bank", "url": "https://cbu.uz/kurs"}]}}},
            ]}}]},
            {"candidates": [{"content": {"role": "model", "parts": [{"text": "Kurs "}]}}]},
            {"candidates": [{"content": {"role": "model", "parts": [{"text": "12 500."}]}}]},
            {"candidates": [{"content": {"role": "model", "parts": [fakes.gm_call("create_document", {"title": "K"}, "fc-7", "SIG-7")]},
                             "finishReason": "STOP"}],
             "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 20, "thoughtsTokenCount": 5},
             "modelVersion": "gemini-4-hydrogen"},
        ]
        api, adapter = gemini([fakes.gm_sse(chunks), fakes.gm_answer("Tayyor")])
        sink = Recorder()
        req = Request(messages=[{"role": "user", "content": "kurs va fayl"}], web_search=True, tools=[TOOL])
        reply = await adapter.generate(req, 1, sink)
        assert api.urls[0].endswith(":streamGenerateContent?alt=sse")
        assert sink.texts() == "Kurs 12 500." and ("search", "dollar kursi") in sink.events and ("thinking",) in sink.events
        assert reply.stop_reason == "tool_use" and [b.type for b in reply.content] == ["text", "tool_use"]
        assert reply.content[0].text == "Kurs 12 500."
        assert reply.content[0].citations == [{"type": "web_search_result_location", "url": "https://cbu.uz/kurs", "title": "Markaziy bank"}]
        assert usage_numbers(reply.usage) == {"input": 50, "output": 25, "thinking": 5, "cache_write": 0, "cache_write_5m": 0,
                                              "cache_write_1h": 0, "cache_read": 0, "searches": 1}
        history = [{"role": "user", "content": "kurs va fayl"}, {"role": "assistant", "content": reply.content},
                   user({"type": "tool_result", "tool_use_id": "fc-7", "content": "ok"})]
        await adapter.generate(Request(messages=history, web_search=True, tools=[TOOL]), 1, stream=False)
        replayed = api.requests[1]["contents"][1]["parts"]
        assert [next(iter(p)) for p in replayed] == ["text", "toolCall", "toolResponse", "text", "text", "functionCall"]
        assert replayed[1]["thoughtSignature"] == "T1" and replayed[5]["thoughtSignature"] == "SIG-7"
        await adapter.close()
    run(go())


# ----------------------------------------------------------------------------- Gemini: xatolar va moslashish
def quota(quota_id, delay="37s"):
    return [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
             "violations": [{"quotaMetric": "generativelanguage.googleapis.com/generate_content_requests", "quotaId": quota_id}]},
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]


@pytest.mark.parametrize("response, reason", [
    (fakes.gm_error(400, "API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT",
                    [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]), "auth"),
    (fakes.gm_error(403, "Your API key was reported as leaked. Please use another API key.", "PERMISSION_DENIED"), "auth"),
    (fakes.gm_error(429, "You exceeded your current quota.", "RESOURCE_EXHAUSTED",
                    quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier")), "limit"),
    (fakes.gm_error(429, "Resource has been exhausted.", "RESOURCE_EXHAUSTED",
                    quota("GenerateRequestsPerMinutePerProjectPerModel")), "rate"),
    (fakes.gm_error(429, "Your prepayment credits are depleted.", "RESOURCE_EXHAUSTED"), "credits"),
    (fakes.gm_error(400, "User location is not supported for the API use.", "FAILED_PRECONDITION"), "denied"),
    (fakes.gm_error(503, "The model is overloaded. Please try again later.", "UNAVAILABLE"), "busy"),
    (fakes.gm_error(400, "The input token count exceeds the maximum number of tokens allowed.", "INVALID_ARGUMENT"), "request"),
])
def test_gemini_error_reasons(response, reason):
    async def go():
        api, adapter = gemini([response] * 4)
        with pytest.raises(ProviderError) as err:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, stream=False)
        assert err.value.reason == reason and GEMINI_KEY not in err.value.message
        if reason == "rate":
            assert err.value.retry_after == 37
        await adapter.close()
    run(go())


def test_gemini_closed_model_falls_to_next_tier():
    async def go():
        closed = fakes.gm_error(429, "Quota exceeded for metric: generate_content_free_tier_requests, limit: 0, model: gemini-4-carbon",
                                "RESOURCE_EXHAUSTED", quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier"))
        gone = fakes.gm_error(404, "models/gemini-4-hydrogen is not found for API version v1beta", "NOT_FOUND")
        api, adapter = gemini([closed, gone, fakes.gm_answer("Lite javobi", model="gemini-3.5-flash-lite")])
        reply = await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), tier=2, stream=False)
        assert [u.split("/models/")[1].split(":")[0] for u in api.urls] == [
            "gemini-4-carbon", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]
        assert reply.model == "gemini-3.5-flash-lite" and reply.content[0].text == "Lite javobi"
        await adapter.close()
    run(go())


def test_gemini_drops_rejected_options():
    async def go():
        bad_level = fakes.gm_error(400, "Invalid value at 'generation_config.thinking_config.thinking_level'")
        bad_mix = fakes.gm_error(400, "Tool use with function calling is unsupported")
        api, adapter = gemini([bad_level, bad_mix, fakes.gm_answer("Qidiruvsiz")])
        req = Request(messages=[{"role": "user", "content": "x"}], effort="low", web_search=True, tools=[TOOL])
        reply = await adapter.generate(req, 1, stream=False)
        assert reply.degraded == ("search",) and reply.content[0].text == "Qidiruvsiz"
        final = api.requests[2]
        assert "thinkingConfig" not in final["generationConfig"] and "toolConfig" not in final
        assert [next(iter(t)) for t in final["tools"]] == ["functionDeclarations"]
        await adapter.close()
    run(go())


def test_gemini_stream_error_and_array_body():
    async def go():
        api, adapter = gemini([
            (500, [{"error": {"code": 500, "message": "Internal error", "status": "INTERNAL"}}]),
            (500, [{"error": {"code": 500, "message": "Internal error", "status": "INTERNAL"}}]),
            fakes.gm_sse([{"candidates": [{"content": {"parts": [{"text": "Sal"}]}}]},
                          {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}}]),
        ])
        sink = Recorder()
        with pytest.raises(ProviderError) as err:
            await adapter.generate(Request(messages=[{"role": "user", "content": "x"}]), 1, sink)
        assert err.value.reason == "busy" and len(api.requests) == 3
        assert [e for e in sink.events if e[0] == "start"] == [("start", "gemini-4-hydrogen")] * 3  # har urinish boshidan
        await adapter.close()
    run(go())


def test_ping_uses_cheapest_model():
    async def go():
        api, adapter = gemini([fakes.gm_answer("Salom")])
        reply = await adapter.ping()
        assert api.urls[0].endswith("/models/gemini-3.5-flash-lite:generateContent") and reply.content[0].text == "Salom"
        api2, other = openai([fakes.oa_error(401, "Incorrect API key", code="invalid_api_key")])
        with pytest.raises(ProviderError) as err:
            await other.ping()
        assert err.value.reason == "auth" and api2.requests[0]["model"] == "gpt-5.6-luna"
        await adapter.close()
        await other.close()
    run(go())
