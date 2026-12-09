"""Loglar xotirada va faylda (v1.23) — Mini App → Admin → Server → Loglar va /loglar uchun.

- Oxirgi yozuvlar xotirada turadi (halqa bufer): ekran tez ochiladi, serverga kirish shart emas.
- Xuddi shu qatorlar `data/logs/bot.log` ga ham yoziladi (aylanma: 2 × 512 KB, faqat egasiga ochiq): bot qayta ishga
  tushgandan keyin ham oldingi ishga tushirishning oxirgi qatorlari ko'rinadi («nega bot o'chib yondi?»).
- Har yozuv saqlanishdan OLDIN maxfiy qiymatlardan tozalanadi (`Masker`): .env dagi kalit va tokenlarning o'zi hamda
  ko'rinishidan tanilganlari (Telegram tokeni, sk-…, AIza…, «Bearer …», `?token=…`). Bufer va faylda kalit turmaydi —
  shuning uchun ekranga ham, chatga ham chiqmaydi."""
from __future__ import annotations

import contextlib
import logging
import os
import re
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Iterable, Mapping
from zoneinfo import ZoneInfo

from .config import SECRET_ENV

CAPACITY = 2000  # xotiradagi yozuvlar
MAX_TEXT = 4000  # bitta yozuv (xato izi bilan) shundan uzun bo'lmaydi
FILE_BYTES = 512 * 1024
FILE_NAME = "bot.log"
TAIL_BYTES = 96 * 1024  # ishga tushganda oldingi fayldan shuncha o'qiladi
TAIL_ENTRIES = 300
MIN_SECRET = 8  # bundan qisqa qiymat «maxfiy» deb almashtirilmaydi (oddiy so'zlarni buzmaslik uchun)
# Har yangilanishda yoziladigan, egasiga foydasiz qatorlar: buferga tushmaydi (docker loglarida qoladi)
NOISY = frozenset({"aiogram.event"})
LEVELS = {"all": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}
LEVEL_NAMES = {logging.DEBUG: "debug", logging.INFO: "info", logging.WARNING: "warning", logging.ERROR: "error",
               logging.CRITICAL: "error"}

_WHOLE = (  # butunicha yopiladigan ko'rinishlar
    re.compile(r"\d{6,12}:[A-Za-z0-9_-]{30,}"),  # Telegram bot tokeni (api.telegram.org/bot<token>/… ichida ham)
    re.compile(r"sk-[A-Za-z0-9_.\-]{8,}"),  # Anthropic, OpenAI
    re.compile(r"AIza[A-Za-z0-9_\-]{10,}"),  # Google
    re.compile(r"AQ\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}"),  # GitHub
    re.compile(r"EAA[A-Za-z0-9]{30,}"),  # Meta
)
_KEEP_PREFIX = (  # nomi qoladi, qiymati yopiladi
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=\-]{12,}"),
    # nom = qiymat / nom: qiymat — qo'shtirnoq ichidagisi butunicha, aks holda bo'shliq yoki ajratgichgacha
    re.compile(r"(?i)((?:access_token|appsecret_proof|api[_-]?key|x-trainer-key|token|secret|password|parol|sig|key)"
               r"\s*[=:]\s*)(?:\"[^\"]{6,}\"|'[^']{6,}'|[^&\s\"',;][^&\s\",;]{5,})"),
)
_FILE_LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:[+-]\d\d:\d\d|Z)?) (DEBUG|INFO|WARNING|ERROR|CRITICAL) (\S+): (.*)$")


class Masker:
    """Matndagi maxfiy qiymatlarni «…» bilan almashtiradi."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self.secrets: tuple[str, ...] = ()
        self.learn(secrets)

    def learn(self, secrets: Iterable[str]) -> None:
        """Aynan shu qiymatlar ham yopiladi (ko'rinishi oddiy bo'lgan kalitlar: Instagram boti kaliti kabi)."""
        known = set(self.secrets)
        for value in secrets:
            for part in re.split(r"[\s,;]+", value or ""):  # vergul bilan yozilgan bir nechta kalit
                if len(part) >= MIN_SECRET:
                    known.add(part)
        self.secrets = tuple(sorted(known, key=len, reverse=True))  # uzuni oldin: biri ikkinchisining ichida bo'lsa

    def refresh(self, environ: Mapping[str, str] | None = None) -> None:
        """Muhitdagi (yangi qo'shilgan yoki almashtirilgan) maxfiy sozlamalarni ham yopadigan qiladi."""
        environ = os.environ if environ is None else environ
        self.learn(environ.get(name, "") for name in SECRET_ENV)

    def __call__(self, text: str) -> str:
        for secret in self.secrets:
            if secret in text:
                text = text.replace(secret, "…")
        for pattern in _WHOLE:
            text = pattern.sub("…", text)
        for pattern in _KEEP_PREFIX:
            text = pattern.sub(lambda match: match.group(1) + "…", text)
        return text


@dataclass(frozen=True)
class Entry:
    id: int
    time: float  # epoch soniya
    level: int
    name: str
    text: str
    old: bool = False  # oldingi ishga tushirishdan qolgan (fayldan o'qilgan)

    @property
    def level_name(self) -> str:
        return LEVEL_NAMES.get(self.level, "error" if self.level > logging.ERROR else "info")


class _PrivateFile(RotatingFileHandler):
    """Aylanma log fayli — faqat egasiga ochiq (0600), yangi fayl ochilganda ham."""

    def _open(self):
        stream = super()._open()
        with contextlib.suppress(OSError):
            os.chmod(self.baseFilename, 0o600)
        return stream

    def handleError(self, record: logging.LogRecord) -> None:
        """Faylga yozib bo'lmadi (disk to'lgan): jim o'tkaziladi — har qator uchun stderr'ga iz chiqmasin."""


class LogBuffer(logging.Handler):
    """Ildiz loggerga ulanadigan tinglovchi: yozuvlarni tozalab, xotirada (va faylda) saqlaydi."""

    def __init__(self, capacity: int = CAPACITY, masker: Masker | None = None) -> None:
        super().__init__(level=logging.INFO)
        self.masker = masker or Masker()
        self.entries: deque[Entry] = deque(maxlen=capacity)
        self.tz: timezone | ZoneInfo = timezone.utc
        self.path: Path | None = None
        self._file: _PrivateFile | None = None
        self._seq = 0
        self._formatter = logging.Formatter()

    # ------------------------------------------------------------------ yozish
    def emit(self, record: logging.LogRecord) -> None:
        if record.name in NOISY and record.levelno < logging.WARNING:
            return
        try:
            text = record.getMessage()
            if record.exc_info:
                text += "\n" + self._formatter.formatException(record.exc_info)
            elif record.exc_text:
                text += "\n" + record.exc_text
            entry = self._add(record.created, record.levelno, record.name, self.masker(text))
            self._write(entry)
        except Exception:  # noqa: BLE001 — log yozish xatosi botni to'xtatmasin
            self.handleError(record)

    def _add(self, created: float, level: int, name: str, text: str, old: bool = False) -> Entry:
        text = text.rstrip()
        if len(text) > MAX_TEXT:
            text = text[: MAX_TEXT - 1] + "…"
        self._seq += 1
        entry = Entry(self._seq, created, level, name, text, old)
        self.entries.append(entry)
        return entry

    def _line(self, entry: Entry) -> str:
        stamp = datetime.fromtimestamp(entry.time, self.tz).isoformat(timespec="seconds")
        body = entry.text.replace("\n", "\n\t")  # davom qatorlari tab bilan — qayta o'qishda ajratiladi
        return f"{stamp} {logging.getLevelName(entry.level)} {entry.name}: {body}"

    def _write(self, entry: Entry) -> None:
        if self._file is None:
            return
        try:
            self._file.emit(logging.makeLogRecord({"msg": self._line(entry), "levelno": entry.level}))
        except Exception:  # noqa: BLE001 — disk to'lgan bo'lishi mumkin: xotiradagi bufer ishlayveradi
            pass

    # ------------------------------------------------------------------ fayl
    def attach(self, folder: Path, tz_name: str = "UTC") -> None:
        """Faylga yozishni boshlaydi: avval oldingi ishga tushirishning oxirgi qatorlari o'qiladi, keyin shu
        paytgacha xotirada yig'ilganlar faylga tushadi. Papka ochilmasa — faqat xotira bilan ishlaydi."""
        with contextlib.suppress(Exception):
            self.tz = ZoneInfo(tz_name)
        self.acquire()
        try:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / FILE_NAME
                handler = _PrivateFile(path, maxBytes=FILE_BYTES, backupCount=1, encoding="utf-8")  # ochilmasa — OSError
            except OSError:
                return  # disk yoki ruxsat muammosi: bufer faqat xotirada ishlayveradi
            handler.setFormatter(logging.Formatter("%(message)s"))
            current = list(self.entries)
            self.entries.clear()
            for created, level, name, text in _read_tail(path):
                self._add(created, level, name, text, old=True)
            self._file, self.path = handler, path
            for entry in current:
                self._write(self._add(entry.time, entry.level, entry.name, entry.text))
        finally:
            self.release()

    def close(self) -> None:
        if self._file is not None:
            with contextlib.suppress(Exception):
                self._file.close()
            self._file = None
        super().close()

    # ------------------------------------------------------------------ o'qish
    def snapshot(self) -> list[Entry]:
        self.acquire()
        try:
            return list(self.entries)
        finally:
            self.release()

    def select(self, level: str = "all", query: str = "", limit: int = 200) -> list[Entry]:
        """Oxirgi `limit` ta mos yozuv (eskidan yangiga). level: all | warn | error; query — matn bo'yicha qidiruv."""
        minimum = LEVELS.get(level, logging.INFO)
        needle = query.strip().lower()
        found = [
            entry for entry in self.snapshot()
            if entry.level >= minimum and (not needle or needle in entry.text.lower() or needle in entry.name.lower())
        ]
        return found[-max(limit, 1):]

    def counts(self, since: float | None = None) -> dict[str, int]:
        """Shu ishga tushirishdagi ogohlantirish va xatolar soni (since — shu vaqtdan keyingilari)."""
        warnings = errors = 0
        for entry in self.snapshot():
            if entry.old or (since is not None and entry.time < since):
                continue
            if entry.level >= logging.ERROR:
                errors += 1
            elif entry.level >= logging.WARNING:
                warnings += 1
        return {"warnings": warnings, "errors": errors}

    def when(self, entry: Entry) -> str:
        return datetime.fromtimestamp(entry.time, self.tz).strftime("%Y-%m-%dT%H:%M:%S")

    def text(self, entries: Iterable[Entry] | None = None) -> str:
        """Oddiy matn (fayl qilib yuborish uchun) — bot vaqt zonasida."""
        lines = []
        was_old = False
        for entry in (self.snapshot() if entries is None else entries):
            if was_old and not entry.old:
                lines.append("----- bot qayta ishga tushdi -----")
            was_old = entry.old
            stamp = datetime.fromtimestamp(entry.time, self.tz).strftime("%Y-%m-%d %H:%M:%S")
            lines.append(f"{stamp} {logging.getLevelName(entry.level):<7} {entry.name}: {entry.text}")
        return "\n".join(lines) + ("\n" if lines else "")


def _read_tail(path: Path) -> list[tuple[float, int, str, str]]:
    """Log faylining oxiridan yozuvlar: (vaqt, daraja, logger, matn). O'qib bo'lmasa — bo'sh."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as handle:
            if size > TAIL_BYTES:
                handle.seek(size - TAIL_BYTES)
                handle.readline()  # yarim qator
            raw = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    found: list[list] = []
    for line in raw.splitlines():
        match = _FILE_LINE.match(line)
        if match is None:
            if found and line.startswith("\t"):
                found[-1][3] += "\n" + line[1:]
            continue
        try:
            created = datetime.fromisoformat(match.group(1).replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        found.append([created, logging.getLevelName(match.group(2)), match.group(3), match.group(4)])
    return [tuple(item) for item in found[-TAIL_ENTRIES:] if isinstance(item[1], int)]


def install(capacity: int = CAPACITY, logger: logging.Logger | None = None) -> LogBuffer:
    """Buferni ildiz loggerga ulaydi (bir marta) va muhitdagi maxfiy qiymatlarni yopadigan qiladi."""
    root = logger or logging.getLogger()
    for handler in root.handlers:
        if isinstance(handler, LogBuffer):
            return handler
    buffer = LogBuffer(capacity)
    buffer.masker.refresh()
    root.addHandler(buffer)
    return buffer
