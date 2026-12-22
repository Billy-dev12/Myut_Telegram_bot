"""Scan read-only MyUT untuk tuning parser. Pemakaian:
  python scan_ut.py                       -> login + dump beranda + daftar menu
  python scan_ut.py "Mata Kuliah" "Ujian" -> klik menu itu (teks persis), dump halamannya
Hasil ke folder scan_ut/ (teks, html, png, json). Tombol aksi (aktivasi/upload/registrasi/...) ditolak.
"""
import asyncio
import json
import os
import re
import sys
from datetime import datetime

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # file ini di tools/, root project satu tingkat di atas
sys.path.insert(0, ROOT)

from ut import ut_browser as ub

load_dotenv()
NIM = os.getenv("UT_NIM", "").strip()
LOGIN_URL = os.getenv("UT_URL", "https://myut.ut.ac.id/auth/login")
PROFIL = os.getenv("CHROME_USER_DATA_DIR") or os.path.join(ROOT, "chrome-ut-profile")
OUT = os.path.join(ROOT, "scan_ut")

# Teks yang menandakan tombol berbahaya: read-only dulu, jangan pernah diklik
TOMBOL_AKSI = ("aktivasi", "upload", "registrasi", "keluar", "hapus", "simpan",
               "kirim", "bayar", "edit", "batal", "tanya myra")

EVAL_MENU = """() => [...document.querySelectorAll('a,button,[role=button],[role=link]')]
    .map(e => ({tag: e.tagName, text: (e.innerText||'').trim().slice(0,80),
                href: e.getAttribute('href')||'', cls: (e.className||'').toString().slice(0,80)}))
    .filter(x => x.text)"""


def aman(label: str) -> bool:
    return not any(k in label.lower() for k in TOMBOL_AKSI)


def nama_file(teks: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", teks.lower()).strip("-")[:50] or "halaman"


async def tunggu_render(page, detik=30) -> str:
    isi = ""
    for _ in range(max(1, detik // 2)):
        try:
            isi = (await page.inner_text("body")).strip()
        except Exception:
            isi = ""
        if len(isi) > 200 and "memuat halaman" not in isi.lower():
            break
        await asyncio.sleep(2)
    return isi


async def simpan(page, tag: str, isi: str) -> dict:
    os.makedirs(OUT, exist_ok=True)
    dasar = os.path.join(OUT, tag)
    with open(dasar + ".txt", "w", encoding="utf-8") as f:
        f.write(f"{page.url}\n{await page.title()}\n\n" + "\n".join(ub.baris_bersih(isi)))
    with open(dasar + ".html", "w", encoding="utf-8") as f:
        f.write(await page.content())
    try:
        await page.screenshot(path=dasar + ".png", full_page=True)
    except Exception:
        pass  # screenshot gagal bukan alasan batal scan
    return {"tag": tag, "url": page.url, "judul": await page.title(), "panjang_teks": len(isi)}


async def main() -> int:
    hasil = await ub.auto_login_ut(LOGIN_URL, PROFIL, NIM)
    print("LOGIN:", hasil["login"], hasil["mode"], hasil["url"])
    if not hasil["login"]:
        return 1

    ctx = ub._ctx
    page = next((p for p in ctx.pages if "myut.ut.ac.id" in p.url), ctx.pages[0])
    ringkas = [await simpan(page, "00-beranda", await tunggu_render(page))]

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "menu.json"), "w", encoding="utf-8") as f:
        json.dump(await page.evaluate(EVAL_MENU), f, ensure_ascii=False, indent=1)

    for no, label in enumerate([a for a in sys.argv[1:] if a], 1):
        if not aman(label):
            print("SKIP (tombol aksi):", label)
            continue
        try:
            await page.get_by_text(label, exact=True).first.click(timeout=8000)
        except Exception as e:
            print("GAGAL klik", label, repr(e)[:150])
            continue
        ringkas.append(await simpan(page, f"{no:02d}-{nama_file(label)}", await tunggu_render(page)))

    with open(os.path.join(OUT, "ringkasan.json"), "w", encoding="utf-8") as f:
        json.dump({"waktu": datetime.now().isoformat(timespec="seconds"), "halaman": ringkas},
                  f, ensure_ascii=False, indent=1)
    for r in ringkas:
        print(r)
    await ctx.browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
