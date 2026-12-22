"""Ambil data MyUT lewat GraphQL langsung (bukan scraping HTML).

Kenapa begini: semua data beranda datang dari satu endpoint GraphQL.
HTML-nya cuma kerangka kosong, jadi scraping teks tidak pernah dapat data.
Token diambil sekali dari header request aplikasi sendiri, lalu dipakai ulang
di dalam halaman (fetch), jadi tidak ada token yang ditulis ke disk.
"""
try:
    from .ut_browser import _buka_chrome, _lock, _sentuh, auto_login_ut
except ImportError:  # self-check langsung: python ut/ut_api.py
    from ut_browser import _buka_chrome, _lock, _sentuh, auto_login_ut

ENDPOINT = "https://api-sia.ut.ac.id/backend-sia/api/graphql"
BERANDA = "https://myut.ut.ac.id/dashboard/beranda/v2"

# Query yang sudah terverifikasi (nama field persis dari aplikasi MyUT)
QUERY = {
    "matkul": """query { getMataKuliahBerjalan { id kodeMataKuliah namaMataKuliah redaksiHeader }
                         getMataKuliahTutonBerjalan { id kodeMataKuliah namaMataKuliah redaksiHeader } }""",
    "perkembangan": """query { getPerkembanganAkademik { ipk ips masaKurikulum masaRegistrasiAwal
                            masaRegistrasiAkhir jumlahSksAmbil jumlahSksLulus jumlahSksSisa }
                            getSemesterMhs { semester } }""",
    "billing": """query { getAllBillMhs { data { masa ketmasa nobilling keteranganjenisbayar totalbayar
                        keteranganstatusbilling keteranganstatusbayar tanggallunas }
                        totalTagihanLunas tagihanSaatIni } }""",
}

JUDUL = {"matkul": "Mata Kuliah", "perkembangan": "Perkembangan Akademik", "billing": "Billing & Pembayaran"}

# alias Indonesia santai -> menu
ALIAS = {
    "matkul": "matkul", "mk": "matkul", "mata kuliah": "matkul", "matakuliah": "matkul",
    "akademik": "perkembangan", "perkembangan": "perkembangan", "ipk": "perkembangan",
    "sks": "perkembangan", "semester": "perkembangan",
    "billing": "billing", "bayar": "billing", "tagihan": "billing", "pembayaran": "billing",
}

JS_AMBIL = """async ([endpoint, beranda, query]) => {
    // token diambil dari request aplikasi sendiri (header Authorization)
    const tok = window.__utToken;
    if (!tok) return {error: 'token belum ketangkap'};
    const r = await fetch(endpoint, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + tok,
                  'Referer': beranda},
        body: JSON.stringify({query})
    });
    const j = await r.json();
    return {status: r.status, data: j.data, errors: j.errors};
}"""


async def _token(page) -> str | None:
    """Tangkap Bearer token dari request GraphQL yang dikirim aplikasi."""
    kotak = {}

    def ambil(req):
        if "graphql" in req.url and "token" not in kotak:
            a = (req.headers or {}).get("authorization") or ""
            if a.lower().startswith("bearer "):
                kotak["token"] = a[7:]

    page.on("request", ambil)
    try:
        await page.reload(wait_until="domcontentloaded", timeout=30_000)
        for _ in range(30):
            _sentuh()
            if "token" in kotak:
                break
            await page.wait_for_timeout(1000)
    finally:
        page.remove_listener("request", ambil)
    return kotak.get("token")


async def ambil(menu: str, user_data_dir: str, login_url: str, nim: str = "") -> dict:
    """Ambil satu menu. Hasil: {"data", "url", "judul"} atau raise kalau gagal."""
    # Chrome baru dibuka di about:blank dan SPA butuh beberapa detik untuk redirect
    # pakai sesi Microsoft tersimpan. auto_login_ut sudah menangani jeda itu
    # (termasuk isi NIM kalau perlu), jadi jangan cek URL sendiri lebih dulu.
    hasil_login = await auto_login_ut(login_url, user_data_dir, nim)
    if not hasil_login["login"]:
        raise RuntimeError("gagal login otomatis. Coba /loginut dulu, atau isi manual di jendela Chrome.")

    async with _lock:
        ctx = await _buka_chrome(user_data_dir)
        page = next((p for p in ctx.pages if "myut.ut.ac.id" in p.url), None)
        if page is None:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        await page.goto(BERANDA, wait_until="domcontentloaded", timeout=30_000)
        for _ in range(15):
            _sentuh()
            if len((await page.inner_text("body")).strip()) > 200:
                break
            await page.wait_for_timeout(2000)

        tok = await _token(page)
        if not tok:
            raise RuntimeError("token MyUT tidak didapat (sesi mungkin kedaluwarsa, coba /loginut)")
        await page.evaluate("t => { window.__utToken = t; }", tok)

        hasil = await page.evaluate(JS_AMBIL, [ENDPOINT, BERANDA, QUERY[menu]])
        if hasil.get("error"):
            raise RuntimeError(hasil["error"])
        if hasil.get("errors"):
            raise RuntimeError(str(hasil["errors"])[:300])
        return {"data": hasil.get("data") or {}, "url": BERANDA, "judul": JUDUL[menu]}


def ke_menu(teks: str) -> str | None:
    """Alias santai -> nama menu; None kalau tidak dikenal."""
    return ALIAS.get(" ".join(teks.lower().split()))


def format_matkul(data: dict) -> str:
    """Teks siap kirim. Akun tanpa MK aktif = array kosong, bukan error."""
    baris = []
    berjalan = data.get("getMataKuliahBerjalan") or []
    tuton = data.get("getMataKuliahTutonBerjalan") or []
    for judul, daftar in (("Mata kuliah berjalan", berjalan), ("Tuton berjalan", tuton)):
        if not daftar:
            baris.append(f"{judul}: (kosong)")
            continue
        baris.append(f"{judul} ({len(daftar)}):")
        for mk in daftar:
            baris.append(f"- {mk.get('kodeMataKuliah') or '?'} {mk.get('namaMataKuliah') or '?'}")
    return "\n".join(baris)


def format_perkembangan(data: dict) -> str:
    p = data.get("getPerkembanganAkademik") or {}
    sem = (data.get("getSemesterMhs") or {}).get("semester")
    if not p:
        return "Data perkembangan akademik tidak tersedia."
    baris = []
    if sem:
        baris.append(f"Semester: {sem}")
    for kunci, label in (("ipk", "IPK"), ("ips", "IPS"), ("masaKurikulum", "Masa kurikulum"),
                         ("jumlahSksAmbil", "SKS diambil"), ("jumlahSksLulus", "SKS lulus"),
                         ("jumlahSksSisa", "SKS sisa"), ("masaRegistrasiAwal", "Registrasi awal"),
                         ("masaRegistrasiAkhir", "Registrasi akhir")):
        if p.get(kunci) not in (None, ""):
            baris.append(f"{label}: {p[kunci]}")
    return "\n".join(baris)


def _rupiah(n) -> str:
    """Angka rupiah. API kadang kirim string atau null, jadi jangan percaya tipenya."""
    try:
        return f"{int(n):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(n) if n not in (None, "") else "0"


def format_billing(data: dict) -> str:
    b = data.get("getAllBillMhs") or {}
    # API mengirim null kalau tidak ada tagihan aktif; itu artinya Rp 0, bukan data hilang
    baris = [f"Tagihan saat ini: Rp {_rupiah(b.get('tagihanSaatIni'))}",
             f"Total lunas: Rp {_rupiah(b.get('totalTagihanLunas'))}"]
    for r in b.get("data") or []:
        baris.append(f"- {r.get('masa', '?')} | {r.get('keteranganjenisbayar', '?')} | "
                     f"Rp {_rupiah(r.get('totalbayar'))} | {r.get('keteranganstatusbayar', '?')}")
    return "\n".join(baris)


FORMAT = {"matkul": format_matkul, "perkembangan": format_perkembangan, "billing": format_billing}


if __name__ == "__main__":  # self-check: python ut_api.py
    assert ke_menu("matkul") == "matkul"
    assert ke_menu("Mata Kuliah") == "matkul"
    assert ke_menu("  SKS ") == "perkembangan"
    assert ke_menu("tugas") is None
    assert format_matkul({"getMataKuliahBerjalan": [], "getMataKuliahTutonBerjalan": []}) == \
        "Mata kuliah berjalan: (kosong)\nTuton berjalan: (kosong)"
    assert "STSI4101" in format_matkul(
        {"getMataKuliahBerjalan": [{"kodeMataKuliah": "STSI4101", "namaMataKuliah": "PSI"}]})
    assert "IPK: 0" in format_perkembangan({"getPerkembanganAkademik": {"ipk": "0"}})
    assert "Rp 0" in format_billing({"getAllBillMhs": {"tagihanSaatIni": None, "totalTagihanLunas": 1840275}})
    # API asli mengirim string, bukan int — ini yang dulu bikin ValueError
    assert "Rp 1.840.275" in format_billing(
        {"getAllBillMhs": {"totalTagihanLunas": "1840275", "tagihanSaatIni": "0"}})
    assert "Rp 1.840.275" in format_billing(
        {"getAllBillMhs": {"data": [{"totalbayar": "1840275"}]}})
    assert "getDropDownMtkBerjalan" not in QUERY["matkul"]
    print("ut_api: ok")
