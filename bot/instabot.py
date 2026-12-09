"""TTA Instagram boti bilan aloqa (v1.21) — uning veb API'si (/trainer/api/*) orqali.

Instagram boti — alohida xizmat (o'z konteynerida, masalan https://bepulkurs.uz/instabot): DM va kommentlarga Claude
bilan javob beradi, lid yig'adi, bilmagan savolini egasiga beradi (❓). TTA Yordamchi undan ma'lumot o'qiydi va egasi
Mini App'dan qilgan amallarni yuboradi: savolga javob, mijozga yozish, lid holati, avto-javobni to'xtatish / yoqish;
v1.25: javob navbati, bloklash, botni o'qitish (suhbat, sinov suhbati, takliflar, bilimlar bazasi), hisobot, tahlil,
maslahatchi, Instagram botining sozlamalari, loglari, zaxira nusxasi va lidlar Excel fayli.
Sozlamalar faqat .env da: INSTABOT_URL (bot manzili) va INSTABOT_KEY (Instagram botining TRAINER_WEB_KEY qiymati).
Kalit X-Trainer-Key sarlavhasida yuboriladi — URL va loglarga tushmaydi. Testda — soxta provayder (InstabotClient)."""
from __future__ import annotations

import asyncio
import logging
from typing import Protocol
from urllib.parse import quote

import aiohttp

log = logging.getLogger(__name__)

TIMEOUT = 15  # soniya (mijozga yozish — Instagram'ga yuborish bilan birga)
AI_TIMEOUT = 180  # soniya: Instagram botidagi AI amallari (o'qitish, sinov, tahlil, maslahat, tekshiruv) uzoq ishlaydi
TESTS_TIMEOUT = 420  # «Sinov savollari»: 10 tagacha savol ketma-ket, har biri — alohida AI chaqiruvi
FILE_TIMEOUT = 60  # zaxira nusxa va Excel fayli
FILE_MAX = 20 * 1024 * 1024  # lidlar Excel fayli (Telegram'ga hujjat bo'lib ketadi)
# Instagram botidagi lid holatlari (API o'zi ham qaytaradi — bu zaxira)
LEAD_STATUSES = {
    "new": "🆕 Yangi", "noanswer": "📵 Ko'tarmadi", "coming": "👍 Keladi", "thinking": "🤔 O'ylayapti",
    "refused": "👎 Rad etdi", "enrolled": "✅ Yozildi", "invalid": "💔 Raqam xato",
}


class InstabotError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato; auth — kalit mos emas, retryable — bot o'chiq yoki band."""

    def __init__(self, message: str, *, auth: bool = False, retryable: bool = False, status: int = 0) -> None:
        super().__init__(message)
        self.auth = auth
        self.retryable = retryable
        self.status = status


class InstabotClient(Protocol):
    async def overview(self) -> dict: ...
    async def daily(self, days: int) -> list[dict]: ...
    async def leads(self) -> dict: ...
    async def set_lead_status(self, lead_id: int, status: str) -> str: ...
    async def conversations(self) -> list[dict]: ...
    async def unanswered(self) -> list[dict]: ...
    async def conversation(self, ig_user_id: str) -> dict: ...
    async def send(self, ig_user_id: str, text: str) -> str: ...
    async def resume(self, ig_user_id: str) -> str: ...
    async def pending(self) -> list[dict]: ...
    async def answer(self, pending_id: int, text: str) -> str: ...
    async def handoff(self, pending_id: int) -> str: ...
    async def dismiss(self, pending_id: int) -> str: ...
    async def pause(self, paused: bool) -> dict: ...
    # v1.25: navbat, bloklash, o'qitish va tahlil
    async def queue_resume(self, answer: bool) -> str: ...
    async def budget_off(self) -> str: ...
    async def block(self, ig_user_id: str, blocked: bool) -> str: ...
    async def report(self, hours: float) -> str: ...
    async def analyze(self, days: int) -> str: ...
    async def suggestions(self) -> list[dict]: ...
    async def suggestions_apply(self, ids: list[int]) -> dict: ...
    async def suggestions_reject(self, ids: list[int]) -> dict: ...
    async def teach(self, message: str) -> str: ...
    async def teach_history(self) -> list[dict]: ...
    async def teach_clear(self) -> str: ...
    async def fill(self) -> str: ...
    async def undo(self) -> str: ...
    async def knowledge(self) -> dict: ...
    async def test_state(self) -> dict: ...
    async def test_start(self) -> str: ...
    async def test_message(self, message: str) -> dict: ...
    async def test_fix(self, correction: str) -> dict: ...
    async def tests(self) -> str: ...
    async def coach(self) -> list[dict]: ...
    async def coach_run(self, days: int | None) -> dict: ...
    async def diagnostics(self) -> str: ...
    async def settings(self) -> list[dict]: ...
    async def settings_set(self, key: str, value: str) -> dict: ...
    async def settings_reset(self, key: str) -> dict: ...
    async def logs(self) -> list[str]: ...
    async def backup(self) -> str: ...
    async def leads_xlsx(self, days: int) -> bytes: ...


def _segment(value: str) -> str:
    """URL yo'lidagi bitta bo'lak (Instagram foydalanuvchi ID'si): «/» va boshqa belgilar kodlanadi."""
    return quote(str(value), safe="")


class HttpInstabot:
    """Instagram botining veb API'si (aiohttp). Har so'rov — alohida qisqa sessiya: so'rovlar kam (egasi ochganda)."""

    def __init__(self, base_url: str, key: str, *, timeout: float = TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")
        self._key = key
        self._timeout = timeout

    async def _call(self, method: str, path: str, *, body: dict | None = None,
                    params: dict[str, str] | None = None, timeout: float | None = None) -> dict:
        url = f"{self.base_url}/trainer/api/{path}"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout or self._timeout)) as session:
                async with session.request(method, url, json=body if method == "POST" else None, params=params,
                                           headers={"X-Trainer-Key": self._key}) as res:
                    status = res.status
                    try:
                        data = await res.json(content_type=None)
                    except ValueError:
                        data = None
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("Instagram botiga ulanib bo'lmadi: %s", type(exc).__name__)
            raise InstabotError("Instagram botiga ulanib bo'lmadi — u o'chiq yoki INSTABOT_URL noto'g'ri. "
                                "Birozdan keyin qayta urinib ko'ring.", retryable=True) from None
        if status in (401, 403):
            raise InstabotError("Instagram boti kalitni qabul qilmadi — .env dagi INSTABOT_KEY uning TRAINER_WEB_KEY "
                                "qiymati bilan bir xil bo'lsin.", auth=True, status=status)
        message = data.get("error") if isinstance(data, dict) else None
        if status == 404:
            if message == "not found":  # marshrut yo'q — Instagram boti eski versiya
                raise InstabotError("Instagram botida bu amal yo'q — Instagram botini yangilang.", status=status)
            raise InstabotError(f"Instagram: {message or 'topilmadi'}", status=status)
        if status >= 400:
            raise InstabotError(f"Instagram boti xato qaytardi: {message or status}", retryable=status >= 500,
                                status=status)
        if not isinstance(data, dict):
            raise InstabotError("Instagram boti kutilmagan javob qaytardi — INSTABOT_URL ni tekshiring.",
                                retryable=True, status=status)
        return data

    async def _get(self, path: str, params: dict[str, str] | None = None) -> dict:
        return await self._call("GET", path, params=params)

    async def _post(self, path: str, body: dict | None = None, *, timeout: float | None = None) -> dict:
        return await self._call("POST", path, body=body or {}, timeout=timeout)

    async def _ai(self, path: str, body: dict | None = None, *, timeout: float = AI_TIMEOUT) -> dict:
        """Instagram botidagi AI amali: javob uzoqroq kutiladi."""
        return await self._post(path, body, timeout=max(self._timeout, timeout))

    async def _download(self, path: str, params: dict[str, str]) -> bytes:
        """Instagram boti yasagan fayl (Excel): /trainer/<path>. Kalit — sarlavhada, hajm FILE_MAX dan oshmaydi."""
        url = f"{self.base_url}/trainer/{path}"
        chunks: list[bytes] = []
        size = 0
        try:
            async with aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=max(self._timeout, FILE_TIMEOUT))) as session:
                async with session.get(url, params=params, headers={"X-Trainer-Key": self._key}) as res:
                    status = res.status
                    if status == 200:
                        async for chunk in res.content.iter_chunked(64 * 1024):
                            size += len(chunk)
                            if size > FILE_MAX:
                                break
                            chunks.append(chunk)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("Instagram botidan fayl olinmadi: %s", type(exc).__name__)
            raise InstabotError("Instagram botiga ulanib bo'lmadi — u o'chiq yoki INSTABOT_URL noto'g'ri. "
                                "Birozdan keyin qayta urinib ko'ring.", retryable=True) from None
        if status in (401, 403):
            raise InstabotError("Instagram boti kalitni qabul qilmadi — .env dagi INSTABOT_KEY uning TRAINER_WEB_KEY "
                                "qiymati bilan bir xil bo'lsin.", auth=True, status=status)
        if status == 404:
            raise InstabotError("Instagram botida bu amal yo'q — Instagram botini yangilang.", status=status)
        if status != 200:
            raise InstabotError(f"Instagram boti xato qaytardi: {status}", retryable=status >= 500, status=status)
        if size > FILE_MAX:
            raise InstabotError("Instagram boti yasagan fayl juda katta — qisqaroq davrni tanlang.", status=status)
        content = b"".join(chunks)
        if not content.startswith(b"PK"):  # .xlsx — zip arxiv; boshqa narsa (masalan, proksi sahifasi) — xato
            raise InstabotError("Instagram boti kutilmagan javob qaytardi — INSTABOT_URL ni tekshiring.",
                                retryable=True, status=status)
        return content

    @staticmethod
    def _items(data: dict) -> list[dict]:
        return [item for item in data.get("items") or [] if isinstance(item, dict)]

    async def overview(self) -> dict:
        return await self._get("overview")

    async def daily(self, days: int) -> list[dict]:
        return self._items(await self._get("daily", {"days": str(max(1, min(92, days)))}))

    async def leads(self) -> dict:
        data = await self._get("leads")
        return {"items": self._items(data), "statuses": data.get("statuses") or LEAD_STATUSES}

    async def set_lead_status(self, lead_id: int, status: str) -> str:
        return str((await self._post(f"lead/{int(lead_id)}/status", {"status": status})).get("message") or "")

    async def conversations(self) -> list[dict]:
        return self._items(await self._get("conversations"))

    async def unanswered(self) -> list[dict]:
        return self._items(await self._get("unanswered"))

    async def conversation(self, ig_user_id: str) -> dict:
        return await self._get(f"conversation/{_segment(ig_user_id)}")

    async def send(self, ig_user_id: str, text: str) -> str:
        return str((await self._post(f"conversation/{_segment(ig_user_id)}/send", {"text": text})).get("message") or "")

    async def resume(self, ig_user_id: str) -> str:
        return str((await self._post(f"conversation/{_segment(ig_user_id)}/resume")).get("message") or "")

    async def pending(self) -> list[dict]:
        return self._items(await self._get("pending"))

    async def answer(self, pending_id: int, text: str) -> str:
        return str((await self._post(f"pending/{int(pending_id)}/answer", {"answer": text})).get("message") or "")

    async def handoff(self, pending_id: int) -> str:
        return str((await self._post(f"pending/{int(pending_id)}/handoff")).get("message") or "")

    async def dismiss(self, pending_id: int) -> str:
        return str((await self._post(f"pending/{int(pending_id)}/dismiss")).get("message") or "")

    async def pause(self, paused: bool) -> dict:
        return await self._post("pause", {"paused": bool(paused)})

    # ------------------------------------------------------------------ v1.25: navbat va bloklash
    async def queue_resume(self, answer: bool) -> str:
        return str((await self._post("queue/resume", {"answer": bool(answer)})).get("message") or "")

    async def budget_off(self) -> str:
        return str((await self._post("queue/budget_off")).get("message") or "")

    async def block(self, ig_user_id: str, blocked: bool) -> str:
        data = await self._post(f"conversation/{_segment(ig_user_id)}/block", {"blocked": bool(blocked)})
        return str(data.get("message") or "")

    # ------------------------------------------------------------------ v1.25: hisobot, tahlil, o'qitish
    async def report(self, hours: float) -> str:
        return str((await self._post("report", {"hours": hours})).get("text") or "")

    async def analyze(self, days: int) -> str:
        return str((await self._ai("analyze", {"days": int(days)})).get("text") or "")

    async def suggestions(self) -> list[dict]:
        return self._items(await self._get("suggestions"))

    async def suggestions_apply(self, ids: list[int]) -> dict:
        data = await self._post("suggestions/apply", {"ids": [int(i) for i in ids]})
        return {"message": str(data.get("message") or ""), "items": self._items(data)}

    async def suggestions_reject(self, ids: list[int]) -> dict:
        data = await self._post("suggestions/reject", {"ids": [int(i) for i in ids]})
        return {"message": str(data.get("message") or ""), "items": self._items(data)}

    async def teach(self, message: str) -> str:
        return str((await self._ai("chat", {"message": message})).get("reply") or "")

    async def teach_history(self) -> list[dict]:
        return self._items(await self._get("history"))

    async def teach_clear(self) -> str:
        return str((await self._post("history/clear")).get("message") or "")

    async def fill(self) -> str:
        """To'ldirish rejimi: o'qituvchi AI bilimlar bazasidagi bo'sh joylarni o'zi so'rab chiqadi."""
        return str((await self._ai("fill")).get("reply") or "")

    async def undo(self) -> str:
        return str((await self._post("undo")).get("message") or "")

    async def knowledge(self) -> dict:
        data = await self._get("knowledge")
        return {"content": str(data.get("content") or ""),
                "placeholders": [str(x) for x in data.get("placeholders") or []]}

    async def coach(self) -> list[dict]:
        return self._items(await self._get("coach"))

    async def coach_run(self, days: int | None) -> dict:
        return await self._ai("coach/run", {"days": int(days or 0)})

    async def diagnostics(self) -> str:
        return str((await self._ai("diagnostics")).get("text") or "")

    # ------------------------------------------------------------------ v1.25: sinov suhbati (hech narsa yuborilmaydi)
    async def test_state(self) -> dict:
        data = await self._get("testchat/state")
        return {"active": bool(data.get("active")),
                "history": [m for m in data.get("history") or [] if isinstance(m, dict)]}

    async def test_start(self) -> str:
        return str((await self._post("testchat/start")).get("message") or "")

    async def test_message(self, message: str) -> dict:
        return await self._ai("testchat", {"message": message})

    async def test_fix(self, correction: str) -> dict:
        return await self._ai("testchat/fix", {"correction": correction})

    async def tests(self) -> str:
        return str((await self._ai("tests", timeout=TESTS_TIMEOUT)).get("text") or "")

    # ------------------------------------------------------------------ v1.25: sozlamalar, loglar, zaxira, Excel
    async def settings(self) -> list[dict]:
        return self._items(await self._get("settings"))

    async def settings_set(self, key: str, value: str) -> dict:
        # model o'zgarsa Instagram boti uni avval sinab ko'radi — javob uzoqroq kutiladi
        data = await self._ai("settings", {"key": key, "value": value})
        return {"message": str(data.get("message") or ""), "items": self._items(data)}

    async def settings_reset(self, key: str) -> dict:
        data = await self._post("settings", {"key": key, "reset": True})
        return {"message": str(data.get("message") or ""), "items": self._items(data)}

    async def logs(self) -> list[str]:
        return [str(line) for line in (await self._get("logs")).get("lines") or []]

    async def backup(self) -> str:
        return str((await self._post("backup", timeout=max(self._timeout, FILE_TIMEOUT))).get("message") or "")

    async def leads_xlsx(self, days: int) -> bytes:
        return await self._download("export.xlsx", {"days": str(max(1, min(366, int(days))))})
