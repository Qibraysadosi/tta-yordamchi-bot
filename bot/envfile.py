""".env faylini o'qish va yangilash (v1.22).

Bot sozlamani o'zi yozib qo'ya oladi (masalan, /ai_kalit bilan qo'shilgan zaxira AI kaliti): maxfiy ma'lumot faqat
.env da turadi — bazaga, logga yoki kodga tushmaydi. Konteyner muhiti .env dan faqat yaratilganda o'qiladi, shuning uchun
bot ishga tushganda faylni o'zi qayta o'qiydi (`load`): fayldagi qiymat ustun — qayta ishga tushirish (docker compose
up shart emas) yangi qiymatni oladi.

Yozish: izohlar, tartib, fayl egasi va ruxsatlari saqlanadi; o'zgarishdan oldingi nusxa `data/backups/` ga olinadi
(.env yoniga emas: u yerdan Docker tasviriga yoki sinov nusxasiga tushib qolishi mumkin)."""
from __future__ import annotations

import contextlib
import logging
import os
import re
import stat
import time
from pathlib import Path
from typing import Mapping, MutableMapping

log = logging.getLogger(__name__)

KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLAIN = re.compile(r"^[A-Za-z0-9_./:@,+=\-]*$")  # qo'shtirnoqsiz yozsa bo'ladigan qiymat
MAX_BYTES = 256 * 1024  # .env bundan katta bo'lmaydi — boshqa fayl ko'rsatilgan bo'lsa o'qilmaydi
BACKUP_PREFIX = "env-"
BACKUP_KEEP = 5  # oxirgi shuncha nusxa saqlanadi


class EnvFileError(RuntimeError):
    """.env ni o'qib yoki yozib bo'lmadi (matni foydalanuvchiga ko'rsatiladi)."""


def env_path() -> Path:
    """.env joyi: ENV_FILE, aks holda ilova papkasidagi .env (konteynerda /app/.env)."""
    custom = os.environ.get("ENV_FILE", "").strip()
    if custom:
        return Path(custom)
    return Path(os.environ.get("APP_DIR", "").strip() or Path(__file__).resolve().parent.parent) / ".env"


def _split(line: str) -> tuple[str, str] | None:
    """Bitta qator → (kalit, qiymat); izoh, bo'sh yoki tushunarsiz qator — None."""
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    if text.startswith("export "):
        text = text[7:].lstrip()
    name, sep, value = text.partition("=")
    name = name.strip()
    if not sep or not KEY.match(name):
        return None
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        quote, value = value[0], value[1:-1]
        if quote == '"':
            value = value.replace('\\"', '"').replace("\\\\", "\\")
    else:
        value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()  # qator oxiridagi izoh
    return name, value


def parse(text: str) -> dict[str, str]:
    """KEY=VALUE qatorlari (docker compose env_file kabi): bir kalit takrorlansa — oxirgisi."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        pair = _split(line)
        if pair is not None:
            values[pair[0]] = pair[1]
    return values


def read(path: Path | None = None) -> dict[str, str]:
    """Fayldagi qiymatlar; fayl yo'q bo'lsa — bo'sh lug'at."""
    path = path or env_path()
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return {}
        return parse(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        log.warning(".env o'qilmadi (%s): %s", path, type(exc).__name__)
        return {}


def load(path: Path | None = None, environ: MutableMapping[str, str] | None = None) -> list[str]:
    """Fayldagi qiymatlarni muhitga yozadi (fayl ustun) va o'zgargan kalitlar nomini qaytaradi (qiymatlarsiz)."""
    environ = os.environ if environ is None else environ
    changed = []
    for name, value in read(path).items():
        if environ.get(name) != value:
            environ[name] = value
            changed.append(name)
    return changed


def _format(value: str) -> str:
    if PLAIN.match(value):
        return value
    if "'" not in value and "\n" not in value:
        return f"'{value}'"
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{escaped}"'


def render(text: str, changes: Mapping[str, str | None]) -> str:
    """Matnda kalitlarni yangilaydi: bor qator joyida almashadi (takrorlansa — oxirgisi), yo'g'i oxiriga qo'shiladi.
    Qiymat None yoki bo'sh — `KEY=` (o'chirilgan); izohlar va boshqa qatorlar o'zgarmaydi."""
    for name in changes:
        if not KEY.match(name):
            raise EnvFileError(f"Sozlama nomi noto'g'ri: {name!r}")
    lines = text.splitlines()
    last: dict[str, int] = {}
    for index, line in enumerate(lines):
        pair = _split(line)
        if pair is not None and pair[0] in changes:
            last[pair[0]] = index
    added: list[str] = []
    for name, value in changes.items():
        row = f"{name}={_format(value or '')}"
        if name in last:
            lines[last[name]] = row
        else:
            added.append(row)
    if added:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(added)
    return "\n".join(lines) + "\n"


def update(changes: Mapping[str, str | None], path: Path | None = None,
           environ: MutableMapping[str, str] | None = None, backup_dir: Path | None = None) -> None:
    """Faylga yozadi (yo'q bo'lsa — yaratadi) va muhitni ham yangilaydi. backup_dir — o'zgarishdan oldingi nusxa
    shu papkaga olinadi. Yozib bo'lmasa — EnvFileError (fayl o'zgarmay qoladi)."""
    path = path or env_path()
    environ = os.environ if environ is None else environ
    try:
        old = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
        if len(old.encode("utf-8")) > MAX_BYTES:
            raise EnvFileError(".env juda katta — qo'lda tahrirlang")
        new = render(old, changes)
        if new == old:
            return _apply(changes, environ)
        # Egasi va ruxsatlari saqlanadi: serverda `docker compose` faylni o'sha foydalanuvchi nomidan o'qiydi
        info = path.stat() if path.is_file() else None
        mode = stat.S_IMODE(info.st_mode) if info is not None else 0o600
        path.parent.mkdir(parents=True, exist_ok=True)
        if old and backup_dir is not None:
            _backup(old, backup_dir)
        temp = path.with_name(path.name + ".tmp")
        _write(temp, new, mode, info)
        os.replace(temp, path)
    except OSError as exc:
        raise EnvFileError(f".env fayliga yozib bo'lmadi ({type(exc).__name__}: {exc.strerror or exc})") from exc
    _apply(changes, environ)


def restore(text: str, path: Path | None = None) -> None:
    """Faylni berilgan matn bilan butunlay almashtiradi (v1.23: xato sozlamadan keyin oldingi .env ni qaytarish).
    Egasi va ruxsatlari saqlanadi, yozish atomik; yozib bo'lmasa — EnvFileError."""
    path = path or env_path()
    try:
        info = path.stat() if path.is_file() else None
        mode = stat.S_IMODE(info.st_mode) if info is not None else 0o600
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        _write(temp, text, mode, info)
        os.replace(temp, path)
    except OSError as exc:
        raise EnvFileError(f".env fayliga yozib bo'lmadi ({type(exc).__name__}: {exc.strerror or exc})") from exc


def _apply(changes: Mapping[str, str | None], environ: MutableMapping[str, str]) -> None:
    for name, value in changes.items():
        environ[name] = value or ""


def _backup(text: str, folder: Path) -> None:
    """Oldingi .env nusxasi (faqat egasiga ochiq); eskilari tozalanadi. Nusxa olinmasa — yozish to'xtamaydi."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = folder / f"{BACKUP_PREFIX}{stamp}.bak"
        index = 1
        while target.exists():
            index += 1
            target = folder / f"{BACKUP_PREFIX}{stamp}-{index}.bak"
        _write(target, text, 0o600)
        for old in sorted(folder.glob(f"{BACKUP_PREFIX}*.bak"), key=lambda p: p.stat().st_mtime)[:-BACKUP_KEEP]:
            old.unlink(missing_ok=True)
    except OSError as exc:
        log.warning(".env zaxira nusxasi olinmadi: %s", type(exc).__name__)


def _write(path: Path, text: str, mode: int, like: os.stat_result | None = None) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(path, mode)
        if like is not None and hasattr(os, "chown"):
            with contextlib.suppress(OSError):  # root bo'lmasak egasini o'zgartira olmaymiz — shart emas
                os.chown(path, like.st_uid, like.st_gid)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
