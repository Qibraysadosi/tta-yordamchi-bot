"""TTA Instagram boti bilan aloqa (v1.21) — uning veb API'si (/trainer/api/*) orqali.

Instagram boti — alohida xizmat (o'z konteynerida, masalan https://bepulkurs.uz/instabot): DM va kommentlarga Claude
bilan javob beradi, lid yig'adi, bilmagan savolini egasiga beradi (❓). TTA Yordamchi undan ma'lumot o'qiydi va egasi
Mini App'dan qilgan amallarni yuboradi: savolga javob, mijozga yozish, lid holati, avto-javobni to'xtatish / yoqish.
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
                    params: dict[str, str] | None = None) -> dict:
        url = f"{self.base_url}/trainer/api/{path}"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=self._timeout)) as session:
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

    async def _post(self, path: str, body: dict | None = None) -> dict:
        return await self._call("POST", path, body=body or {})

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
