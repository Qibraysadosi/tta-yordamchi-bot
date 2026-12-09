"""Serverda Telegram'siz yangilash (zaxira yo'l): GitHub'dagi so'nggi versiyani botning o'z yangilagichi bilan o'rnatadi.

Odatdagi yo'l — botda /yangilash github yoki Mini App → Admin → Server. Bu skript Telegram'ga kirib bo'lmaganda
kerak: konteyner ichida, ishlab turgan versiyaning kodi bilan ishlaydi (bot.github, bot.updater), shuning uchun
xavfsizlik to'ri o'sha: kod zaxirasi, ishga tushmasa — launcher eski versiyani tiklaydi, egasiga xabar boradi.

Serverda (bot papkasida), fayl data/ ichiga qo'yilgan bo'lsa:
    docker compose exec -T claude-bot python - check < data/server_update.py   # faqat tekshiradi
    docker compose exec -T claude-bot python - < data/server_update.py         # o'rnatadi
    docker compose restart claude-bot                                          # yangi versiya ishga tushadi

Bajaradigani: yuklash → tekshirish (stage) → yangi kod haqiqiy .env ni o'qiy olishini sinash → baza nusxasi
(data/backups/pre-v<versiya>-<vaqt>.db) → o'rnatish. Maxfiy qiymatlar ekranga chiqmaydi (faqat sozlama nomlari)."""
import asyncio
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import bot
from bot.config import load_settings
from bot.github import GitHubClient
from bot.updater import UpdateManager

CHECK = (  # yangi versiya kodi bilan (staging papkasida) ishga tushadi
    "from pathlib import Path\n"
    "from bot import envfile\n"
    "from bot.config import load_settings\n"
    "changed = envfile.load(Path('/app/.env'))\n"
    "load_settings()\n"
    "print('preflight ok; .env != konteyner muhiti:', ', '.join(sorted(changed)) or 'farq yoq')\n"
)


async def main() -> int:
    settings = load_settings()
    db = settings.db_path.resolve()
    data_dir = db.parent
    app_dir = Path(bot.__file__).resolve().parent.parent
    github = GitHubClient(settings.github_repo, settings.github_token, settings.github_branch)
    release = await github.latest()
    print("github:", release.version, release.source)
    archive = await github.download(release)
    updater = UpdateManager(app_dir=app_dir, data_dir=data_dir)
    staged = updater.stage(archive)
    print("staged:", staged.current_version, "->", staged.version, "| files", len(staged.files),
          "| changed", len(staged.changed), "| req", staged.requirements_changed)
    pre = subprocess.run([sys.executable, "-c", CHECK], cwd=str(staged.path), capture_output=True, text=True, timeout=120)
    print((pre.stdout + pre.stderr).strip()[-1500:])
    if pre.returncode != 0:
        updater.discard(staged)
        print("PREFLIGHT FAILED - hech narsa o'zgarmadi")
        return 1
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        updater.discard(staged)
        print("CHECK ONLY - hech narsa o'zgarmadi")
        return 0
    backups = data_dir / "backups"
    backups.mkdir(exist_ok=True)
    copy = backups / ("pre-v" + staged.version + "-" + time.strftime("%Y%m%d-%H%M%S") + ".db")
    source = sqlite3.connect(str(db))
    target = sqlite3.connect(str(copy))
    source.backup(target)  # ishlab turgan bazadan izchil nusxa
    target.close()
    source.close()
    print("db backup:", copy.name, copy.stat().st_size // 1024, "KB")
    owners = sorted(settings.owner_ids)
    code_backup = updater.apply(staged, chat_id=owners[0])  # natija xabari birinchi egasiga boradi
    print("APPLIED; code backup:", code_backup.name, "| endi: docker compose restart claude-bot")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
