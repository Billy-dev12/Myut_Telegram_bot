"""Logika browser myUT: buka Chrome, login otomatis, buka elearning. Playwright async supaya bot tidak nge-freeze."""
import asyncio
import os
import subprocess

from playwright.async_api import async_playwright

# URL yang masih mengandung salah satu ini = belum login
PENANDA_LOGIN = ("login", "microsoftonline", "signin")
TUNGGU_LOGIN_DETIK = 120  # waktu login manual di jendela Chrome
TUNGGU_SSO_DETIK = 60  # waktu menunggu jendela Microsoft hilang sendiri (login otomatis)
IDLE_DETIK = int(os.getenv("UT_IDLE_CLOSE_MIN", "10")) * 60  # tutup Chrome kalau didiamkan
SEMPAT_KECIL_DETIK = 5  # kecilkan jendela Chrome setelah bot diam sebentar
BATAS_TEKS = 5000  # shortcut: teks halaman dipotong 5000 karakter, naikkan kalau perlu data lebih lengkap

NOISE = {
    "end - modal agenda", "edit", "keluar", "tanya myra", "muat ulang",
    "pengumuman & kalender akademik", "memuat halaman", "memuat halaman...",
    "beranda", "lihat semua", "selengkapnya", "batal", "tutup",
}

_pw = None
_ctx = None
_dir = None
_lock = asyncio.Lock()
_idle_task = None
_terakhir_aktif = 0.0


def belum_login(url: str) -> bool:
    return any(penanda in url.lower() for penanda in PENANDA_LOGIN)


def baris_bersih(teks: str) -> list[str]:
    """Buang baris kosong, baris sampah, dan duplikat berurutan dari menu."""
    hasil = []
    for baris in teks.splitlines():
        b = " ".join(baris.split())
        if not b or b.lower() in NOISE or (hasil and b == hasil[-1]):
            continue
        hasil.append(b)
    return hasil


def ringkas_tuton(teks: str) -> dict:
    """Ambil yang berguna dari teks dasbor elearning: identitas + status kelas.

    Semua menu Moodle (Bookmarks, Cari kelas, Navigasi, ...) dibuang, bukan dipilih satu-satu.
    shortcut: daftar nama kelas belum diambil, tambahkan setelah ada kelas terdaftar untuk diuji.
    """
    akun = ""
    for baris in baris_bersih(teks):
        if baris.lower().startswith("anda masuk sebagai"):
            akun = baris[len("Anda masuk sebagai"):].replace("(Keluar)", "").strip()
    # Blok "Ikhtisar kelas" berisi kalimat sambutan ini selama belum ada kelas terdaftar
    return {"akun": akun, "ada_kelas": "selamat jumpa pengguna ut-online" not in teks.lower()}


def _matikan_chrome_profil(user_data_dir: str) -> None:
    """Matikan HANYA Chrome yang memakai profil bot. Chrome biasa tidak disentuh."""
    nama = os.path.basename(user_data_dir.rstrip("\\/")) or "chrome-ut-profile"
    try:
        if os.name == "nt":
            skrip = (
                "$p = Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' OR Name='chromium.exe'\" | "
                f"Where-Object {{ $_.CommandLine -like '*{nama}*' }}; "
                "$p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
            )
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", skrip],
                           capture_output=True, timeout=20)
        else:
            subprocess.run(["pkill", "-f", nama], capture_output=True, timeout=20)
    except Exception:
        pass  # gagal matikan bukan alasan batal; launch berikutnya akan lapor error sendiri


def _sentuh():
    """Catat aktivitas terakhir, supaya auto-tutup Chrome tidak jalan saat kamu masih pakai."""
    global _terakhir_aktif
    _terakhir_aktif = asyncio.get_running_loop().time()


async def _idle_watch():
    """Kecilkan jendela Chrome saat bot diam, kembalikan saat kerja lagi, tutup kalau terlalu lama."""
    kecil = False
    while _ctx is not None:
        await asyncio.sleep(5)
        ctx = _ctx
        if ctx is None:
            return
        diam = asyncio.get_running_loop().time() - _terakhir_aktif
        if diam > IDLE_DETIK:
            try:
                await ctx.browser.close()
            except Exception:
                pass
            return
        halaman = ctx.pages[0] if ctx.pages else None
        if halaman is None:
            continue
        if diam > SEMPAT_KECIL_DETIK and not kecil:
            kecil = True  # gagal pun jangan dicoba berulang; jendela tampak bukan kerusakan
            await _kecilkan_jendela(ctx, halaman)
        elif diam <= SEMPAT_KECIL_DETIK and kecil:
            await _kecilkan_jendela(ctx, halaman, kecil=False)  # perlu isi manual -> tampilkan
            kecil = False


def _lupakan(*_):
    """Dipanggil saat jendela Chrome ditutup, supaya panggilan berikutnya buka Chrome baru."""
    global _ctx
    _ctx = None


async def _buka_chrome(user_data_dir: str):
    """Buka Chrome pakai profil khusus sekali saja, lalu dipakai ulang. Jendela tidak ditutup."""
    global _pw, _ctx, _dir, _idle_task
    if _ctx is not None and _ctx.browser and _ctx.browser.is_connected() and _dir == user_data_dir:
        _sentuh()
        return _ctx
    if _ctx is not None:  # profil diminta berbeda -> jangan pakai Chrome profil lama
        try:
            await _ctx.browser.close()
        except Exception:
            pass
        _ctx = None
    _dir = user_data_dir

    os.makedirs(user_data_dir, exist_ok=True)
    _matikan_chrome_profil(user_data_dir)  # bersihkan Chrome yatim yang mengunci profil
    opsi = {"user_data_dir": user_data_dir, "headless": False, "viewport": {"width": 1280, "height": 900}}
    if _pw is None:
        _pw = await async_playwright().start()
    try:
        _ctx = await _pw.chromium.launch_persistent_context(channel="chrome", **opsi)
    except Exception:
        # kalau Chrome asli tidak ketemu, pakai Chromium bawaan Playwright
        _ctx = await _pw.chromium.launch_persistent_context(**opsi)
    _ctx.on("close", _lupakan)
    _sentuh()
    if _idle_task is None or _idle_task.done():
        _idle_task = asyncio.create_task(_idle_watch())
    return _ctx


async def _tab_login(ctx, login_url: str):
    """Tab myUT yang sudah terbuka, atau tab baru ke halaman login."""
    for page in ctx.pages:
        if "myut.ut.ac.id" in page.url:
            return page
    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
    await page.goto(login_url, wait_until="domcontentloaded", timeout=30_000)
    return page


async def _geser_jendela(ctx, page, left: int, top: int, lebar=800, tinggi=700) -> bool:
    """Pindahkan jendela Chrome lewat CDP. Gagal = False, pemanggil urus sendiri."""
    try:
        cdp = await ctx.new_cdp_session(page)
        win = await cdp.send("Browser.getWindowForTarget")
        await cdp.send("Browser.setWindowBounds", {
            "windowId": win["windowId"],
            "bounds": {"left": left, "top": top, "width": lebar, "height": tinggi, "windowState": "normal"},
        })
        return True
    except Exception:
        return False


async def _kecilkan_jendela(ctx, page, kecil=True) -> bool:
    """Kecilkan jendela Chrome ke taskbar (atau kembalikan). Gagal = False; kerja tetap jalan."""
    try:
        cdp = await ctx.new_cdp_session(page)
        win = await cdp.send("Browser.getWindowForTarget")
        state = "minimized" if kecil else "normal"
        await cdp.send("Browser.setWindowBounds",
                       {"windowId": win["windowId"], "bounds": {"windowState": state}})
        return True
    except Exception:
        return False


async def _cari_jendela_sso(ctx, popup: list, detik: int):
    """Cari tab Microsoft (bisa berupa popup baru atau tab yang sama), tunggu maksimal `detik`."""
    for _ in range(detik * 2):
        for p in popup + ctx.pages:
            try:
                if "microsoftonline" in p.url:
                    return p
            except Exception:
                continue  # tab keburu ditutup
        await asyncio.sleep(0.5)
    return None


async def auto_login_ut(login_url: str, user_data_dir: str, nim: str,
                        batas_sso: int = TUNGGU_SSO_DETIK, batas_manual: int = TUNGGU_LOGIN_DETIK) -> dict:
    """Isi NIM, klik Masuk, tunggu jendela Microsoft selesai sendiri (atau diisi manual).

    Login berhasil karena sesi Microsoft ("jangan tanya lagi") tersimpan di profil Chrome,
    jadi NIM hanya pemicu. Jangan hapus cookie profil atau login otomatis ini mati.
    Jendela Microsoft dibiarkan kelihatan: kalau dia minta pilih akun, bot klik tile-nya;
    kalau dia minta password, user bisa langsung mengisi di jendela yang tampak.
    """
    async with _lock:
        ctx = await _buka_chrome(user_data_dir)
        page = await _tab_login(ctx, login_url)

        # Halaman login yang sesinya masih aktif akan redirect sendiri ke beranda. Chrome yang
        # baru dibuka butuh ~15 detik untuk itu (SPA + sesi Microsoft), jadi jangan cek 10 detik saja.
        for _ in range(20):
            _sentuh()
            if not belum_login(page.url):
                return {"login": True, "url": page.url, "mode": "sudah_login", "ada_form": False}
            await asyncio.sleep(1)

        popup = []

        def _catat_jendela_baru(p):
            popup.append(p)

        ctx.on("page", _catat_jendela_baru)  # dengarkan jendela SSO baru

        # Isi NIM hanya kalau form-nya benar-benar ada; kalau tidak, jangan tunggu 15 detik.
        field = page.locator('input[placeholder*="NIM" i]').first
        try:
            await field.wait_for(state="visible", timeout=5_000)
            await field.fill(nim)
            await field.press("Enter")
            mode = "nim_otomatis"
        except Exception:
            mode = "manual"  # form beda dari dugaan -> jangan tebak, biarkan user isi

        ms = await _cari_jendela_sso(ctx, popup, 10)
        if ms is None and mode == "nim_otomatis":
            # Enter tidak memicu SSO -> klik tombol Masuk lalu cari lagi
            try:
                await page.get_by_role("button", name="Masuk").first.click(timeout=5_000)
            except Exception:
                pass
            ms = await _cari_jendela_sso(ctx, popup, 10)

        loop = asyncio.get_running_loop()
        mulai = loop.time()
        deadline = mulai + batas_sso

        # Jendela Microsoft TIDAK lagi digeser ke luar layar: kalau Microsoft minta pilih akun
        # atau minta password, jendela itu harus kelihatan supaya bisa diklik manual.
        # Yang otomatis di sini: klik tile akun kalau yang muncul pemilih akun.
        while ms is not None and loop.time() < deadline and belum_login(page.url):
            _sentuh()
            if ms.is_closed():  # jendela SSO hilang = login selesai
                break
            try:
                tile = ms.locator('[data-testid="tile"]').first
                if await tile.count() and await tile.is_visible():
                    await tile.click(timeout=3000)
                    print("  [login] klik tile akun Microsoft")
            except Exception:
                pass
            await asyncio.sleep(2)

        # Kalau jendela Microsoft tidak terdeteksi (mis. keburu tertutup/pindah tab) atau masih
        # terbuka setelah batas waktu, tetap tunggu halaman utama sampai hijau atau user isi manual.
        perlu_manual = ms is not None and not ms.is_closed()
        if perlu_manual:
            mode = "manual"
        batas_akhir = mulai + batas_sso + (batas_manual if perlu_manual else 0)
        while belum_login(page.url) and loop.time() < batas_akhir:
            _sentuh()
            await asyncio.sleep(2)

        return {"login": not belum_login(page.url), "url": page.url, "mode": mode,
                "ada_form": perlu_manual or mode == "manual"}


TUTON_SSO = "https://elearning.ut.ac.id/apput/sso/"
TUTON_DASBOR = "elearning.ut.ac.id/my"


async def buka_tuton(user_data_dir: str, login_url: str, nim: str = "") -> dict:
    """Buka elearning di tab baru lewat pintu SSO-nya, login otomatis kalau perlu.

    Kalau sesi MyUT sudah aktif, auto_login_ut langsung lolos. Kalau belum, auto_login_ut
    sendiri yang mengisi NIM / memunculkan jendela manual — jadi /tuton tidak bergantung
    pada /loginut dijalankan dulu.

    Kenapa bukan goto /my langsung: alamat mentah tidak membawa parameter SSO, jadi
    elearning melempar ke Microsoft tanpa hasil. /apput/sso/ yang membuat dia redirect
    ke Microsoft, lalu sesi Microsoft di profil bot menyelesaikannya sendiri.
    """
    hasil_login = await auto_login_ut(login_url, user_data_dir, nim)
    if not hasil_login["login"]:
        return {"url": hasil_login["url"], "judul": "", "isi_bersih": "",
                "login": False, "mode": hasil_login["mode"], "ada_form": hasil_login["ada_form"]}

    async with _lock:
        ctx = await _buka_chrome(user_data_dir)
        page = await ctx.new_page()
        try:
            # Endpoint SSO kadang membalas status error di percobaan pertama (cookie baru disegarkan).
            # wait_until="commit" supaya redirect Microsoft tidak menunggu DOM selesai.
            for percobaan in range(3):
                try:
                    await page.goto(TUTON_SSO, wait_until="commit", timeout=60_000)
                    break
                except Exception:
                    if percobaan == 2:
                        raise
                    await asyncio.sleep(3)

            # Tunggu sampai dasbor benar-benar ada isinya, bukan cuma URL /my yang muncul lebih dulu.
            # Setelah logout elearning, /apput/sso/ bisa mendarat di /my walau halamannya masih kosong
            # atau baru saja redirect ke /login/index.php — cek teks, jangan cek URL saja.
            isi = ""
            akun = ""
            ada_kelas = False
            for _ in range(30):
                _sentuh()
                try:
                    isi = (await page.inner_text("body")).strip()
                except Exception:
                    isi = ""
                if TUTON_DASBOR in page.url and ("Anda masuk sebagai" in isi or "Anda belum masuk" in isi):
                    break
                await asyncio.sleep(2)

            ringkas = ringkas_tuton(isi)
            # "Anda masuk sebagai" hanya muncul di dasbor kalau sesi benar-benar jadi
            return {
                "url": page.url,
                "judul": await page.title(),
                "akun": ringkas["akun"],
                "ada_kelas": ringkas["ada_kelas"],
                "isi_bersih": "\n".join(baris_bersih(isi))[:BATAS_TEKS],
                "login": "Anda masuk sebagai" in isi,
                "mode": hasil_login["mode"],
                "ada_form": False,
            }
        except Exception:
            # gagal di tengah (timeout/koneksi) -> jangan biarkan tab setengah jadi menumpuk
            try:
                await page.close()
            except Exception:
                pass
            raise


if __name__ == "__main__":  # self-check: python ut/ut_browser.py
    assert "Beranda" not in NOISE
    assert baris_bersih("  End - Modal Agenda \n\nEdit\nEdit\nHalo  Dunia\n") == ["Halo Dunia"]
    assert belum_login("https://myut.ut.ac.id/auth/login")
    assert belum_login("https://login.microsoftonline.com/x")
    assert not belum_login("https://myut.ut.ac.id/dashboard/beranda/v2")
    assert not belum_login("https://elearning.ut.ac.id/my/")
    contoh = ("Bookmarks\nCari kelas\nSelamat jumpa pengguna UT-Online.\nNavigasi\n"
              "Anda masuk sebagai NAMA MAHASISWA 000000000 (Keluar)\n")
    assert ringkas_tuton(contoh) == {"akun": "NAMA MAHASISWA 000000000", "ada_kelas": False}
    assert ringkas_tuton("Anda masuk sebagai BUDI (Keluar)\nKelas A")["ada_kelas"]
    print("ut_browser: ok")