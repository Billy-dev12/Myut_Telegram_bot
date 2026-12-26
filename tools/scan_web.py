"""Scan read-only halaman elearning UT, hasil disimpan ke folder scan-web/.
Pemakaian: ./venv/bin/python tools/scan_web.py
Hanya membuka link (GET), tidak mengklik tombol aksi/submit apa pun.
"""
import asyncio
import json
import os
import re
import sys
from datetime import datetime
from urllib.parse import urldefrag, urljoin, urlparse

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ut import ut_browser as ub

load_dotenv(os.path.join(ROOT, ".env"))
NIM = os.getenv("UT_NIM", "").strip()
LOGIN_URL = os.getenv("UT_URL", "https://myut.ut.ac.id/auth/login")
PROFIL = os.getenv("CHROME_USER_DATA_DIR") or os.path.join(ROOT, "chrome-ut-profile")
OUT = os.path.join(ROOT, "scan-web")

# Link yang mengubah data / keluar / login ulang tidak pernah dibuka
SKIP = ("logout", "login", "sesskey", "action=", "enrol=", "un enrol", "hapus",
        "delete", "simpan", "submit", "bayar", "upload", "keluar")

EVAL_LINK = """() => [...document.querySelectorAll('a[href]')].map(a => ({
    href: a.getAttribute('href'), teks: (a.innerText||'').trim().slice(0,80)
})).filter(x => x.href && x.teks)"""


def nama_file(url: str) -> str:
    p = urlparse(url)
    slug = re.sub(r"[^a-z0-9]+", "-", (p.path + " " + p.query).lower()).strip("-")[:60]
    return slug or "halaman"


def kunci(url: str) -> str:
    """Satukan varian bahasa/forceview supaya tidak scan halaman yang sama berulang."""
    p = urlparse(url)
    query = "&".join(k + "=" + v for k, v in (
        kv.split("=", 1) if "=" in kv else (kv, "") for kv in p.query.split("&") if kv
    ) if k not in ("lang", "forceview"))
    return p.netloc + p.path + ("?" + query if query else "")


def aman(url: str) -> bool:
    u = (url + " " + urlparse(url).query).lower()
    return "pluginfile.php" not in u and not any(k in u for k in SKIP)


async def simpan(page, tag: str, teks: str, links: list) -> dict:
    os.makedirs(OUT, exist_ok=True)
    dasar = os.path.join(OUT, tag)
    with open(dasar + ".txt", "w", encoding="utf-8") as f:
        f.write(f"{page.url}\n{await page.title()}\n\n" + "\n".join(ub.baris_bersih(teks)))
    with open(dasar + ".html", "w", encoding="utf-8") as f:
        f.write(await page.content())
    with open(dasar + ".json", "w", encoding="utf-8") as f:
        json.dump({"url": page.url, "judul": await page.title(), "link": links},
                  f, ensure_ascii=False, indent=1)
    return {"tag": tag, "url": page.url, "judul": await page.title(),
            "panjang_teks": len(teks), "jumlah_link": len(links)}


async def main() -> int:
    hasil_login = await ub.auto_login_ut(LOGIN_URL, PROFIL, NIM)
    print("LOGIN:", hasil_login["login"], hasil_login["mode"], hasil_login["url"])
    if not hasil_login["login"]:
        return 1

    async with ub._lock:
        ctx = await ub._buka_chrome(PROFIL)
        page = await ctx.new_page()
        try:
            # Endpoint SSO kadang 500 di percobaan pertama (sama seperti buka_tuton)
            for percobaan in range(3):
                try:
                    await page.goto(ub.TUTON_SSO, wait_until="commit", timeout=60_000)
                    break
                except Exception:
                    if percobaan == 2:
                        raise
                    await asyncio.sleep(3)
            for _ in range(30):
                ub._sentuh()
                try:
                    isi = (await page.inner_text("body")).strip()
                except Exception:
                    isi = ""
                if ub.TUTON_DASBOR in page.url and ("Anda masuk sebagai" in isi or "Anda belum masuk" in isi):
                    break
                await asyncio.sleep(2)

            sudah = set()
            antrean = [page.url]
            ringkasan = []
            indeks = 0
            while antrean and indeks < 40:
                url = antrean.pop(0)
                if kunci(url) in sudah or not aman(url):
                    continue
                sudah.add(kunci(url))
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    await asyncio.sleep(1)
                    ub._sentuh()
                    isi = (await page.inner_text("body")).strip()
                    mentah = await page.evaluate(EVAL_LINK)
                    links = []
                    for a in mentah:
                        penuh, _ = urldefrag(urljoin(page.url, a["href"]))
                        if urlparse(penuh).netloc == "elearning.ut.ac.id" and aman(penuh):
                            links.append({"teks": a["teks"], "url": penuh})
                            if kunci(penuh) not in sudah and penuh not in antrean:
                                antrean.append(penuh)
                    indeks += 1
                    r = await simpan(page, f"{indeks:02d}-{nama_file(url)}", isi, links)
                    ringkasan.append(r)
                    print("SCAN:", r["tag"], r["judul"])
                except Exception as e:
                    print("GAGAL:", url, repr(e)[:150])

            os.makedirs(OUT, exist_ok=True)
            with open(os.path.join(OUT, "ringkasan.json"), "w", encoding="utf-8") as f:
                json.dump({"waktu": datetime.now().isoformat(timespec="seconds"),
                           "halaman": ringkasan}, f, ensure_ascii=False, indent=1)
            print("SELESAI:", len(ringkasan), "halaman ->", OUT)
            return 0
        except Exception:
            try:
                await page.close()
            except Exception:
                pass
            raise


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
