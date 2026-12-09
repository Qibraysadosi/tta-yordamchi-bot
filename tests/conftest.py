"""pytest sozlamasi: testlar `tests/` ichidagi yordamchilarni (fakes, test_flow) to'g'ridan-to'g'ri import qiladi."""
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for path in (HERE.parent, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


@pytest.fixture(autouse=True)
def _restore_environ():
    """Jarayon muhiti har testdan keyin asl holiga qaytadi: bot .env ni o'qiganda va yozganda (bot/envfile.py) os.environ
    ni to'g'ridan-to'g'ri o'zgartiradi — bir testdagi qiymat boshqasiga o'tib ketmasin."""
    saved = dict(os.environ)
    yield
    if dict(os.environ) != saved:
        os.environ.clear()
        os.environ.update(saved)
