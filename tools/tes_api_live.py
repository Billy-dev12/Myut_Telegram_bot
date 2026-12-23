"""Tes live ut_api: semua menu + skenario Chrome ditutup dulu (bug "/buka bilang belum login").
Jalankan: python tes_api_live.py
Butuh sesi Microsoft aktif di profil bot.
"""
import asyncio
import os
import sys

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # file ini di tools/, root project satu tingkat di atas
sys.path.insert(0, ROOT)

from ut import ut_api, ut_browser

load_dotenv()
LOGIN_URL = os.getenv("UT_URL", "https://myut.ut.ac.id/auth/login")
PROFIL = os.getenv("CHROME_USER_DATA_DIR") or os.path.join(ROOT, "chrome-ut-profile")
NIM = os.getenv("UT_NIM", "").strip()


async def main() -> int:
    ut_browser._matikan_chrome_profil(PROFIL)
    await asyncio.sleep(2)
    print("Chrome profil bot dimatikan. Panggil menu langsung tanpa /loginut...")

    gagal = 0
    for menu in ("perkembangan", "matkul", "billing", "kalender", "ujian"):
        try:
            r = await ut_api.ambil(menu, PROFIL, LOGIN_URL, NIM)
            print(f"===== {menu}\n{ut_api.FORMAT[menu](r['data'])}")
        except Exception as e:
            gagal += 1
            print(f"===== {menu} GAGAL: {e!r}")

    if ut_browser._pw is not None:  # tutup rapi biar tidak ada traceback saat keluar
        await ut_browser._pw.stop()
    print("HASIL:", "OK" if not gagal else f"{gagal} menu gagal")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
