"""Ambil data MyUT lewat GraphQL langsung (bukan scraping HTML).

Kenapa begini: semua data beranda datang dari satu endpoint GraphQL.
HTML-nya cuma kerangka kosong, jadi scraping teks tidak pernah dapat data.
Token diambil sekali dari header request aplikasi sendiri, lalu dipakai ulang
di dalam halaman (fetch), jadi tidak ada token yang ditulis ke disk.
"""
import re
from datetime import date

try:
    from .ut_browser import _buka_chrome, _lock, _sentuh, auto_login_ut
except ImportError:  # self-check langsung: python ut/ut_api.py
    from ut_browser import _buka_chrome, _lock, _sentuh, auto_login_ut

ENDPOINT = "https://api-sia.ut.ac.id/backend-sia/api/graphql"
BERANDA = "https://myut.ut.ac.id/dashboard/beranda/v2"
PENGUMUMAN = "https://myut.ut.ac.id/dashboard/pengumuman"  # kalender akademik cuma ada di halaman ini, tidak lewat GraphQL

# Query yang sudah terverifikasi (nama field persis dari aplikasi MyUT)
QUERY = {
    "matkul": """query { getMataKuliahBerjalan { id kodeMataKuliah namaMataKuliah redaksiHeader }
                         getMataKuliahTutonBerjalan { id kodeMataKuliah namaMataKuliah redaksiHeader } }""",
    "perkembangan": """query { getPerkembanganAkademik { ipk ips masaKurikulum masaRegistrasiAwal
                            masaRegistrasiAkhir jumlahSksAmbil jumlahSksLulus jumlahSksSisa }
                            getSemesterMhs { semester } }""",
    "billing": """query { getAllBillMhs { data { masa ketmasa nobilling keteranganjenisbayar totalbayar
                        keteranganstatusbilling keteranganstatusbayar tanggallunas
                        countdownstart countdownfinish }
                        totalTagihanLunas tagihanSaatIni } }""",
    # Kalender akademik hanya ada di halaman /dashboard/pengumuman (bukan GraphQL)
    "kalender": None,
    # getInfoUjianMhs rusak di server UT (selalu error 500 'id_masa' undefined, tanpa argumen)
    "ujian": """query { getStatusUjianUaop { isUaop idMasa }
                          getMasaPenjadwalan { id_masa masa masa_keterangan }
                          getJadwalUjianOnline { id tanggalUjian masa { id masa } } }""",
}

JUDUL = {"matkul": "Mata Kuliah", "perkembangan": "Perkembangan Akademik",
         "billing": "Billing & Pembayaran", "kalender": "Kalender Akademik",
         "ujian": "Jadwal Ujian"}

# alias Indonesia santai -> menu
ALIAS = {
    "matkul": "matkul", "mk": "matkul", "mata kuliah": "matkul", "matakuliah": "matkul",
    "akademik": "perkembangan", "perkembangan": "perkembangan", "ipk": "perkembangan",
    "sks": "perkembangan", "semester": "perkembangan",
    "billing": "billing", "bayar": "billing", "tagihan": "billing", "pembayaran": "billing",
    "kalender": "kalender", "kalender akademik": "kalender", "jadwal": "kalender",
    "deadline": "kalender", "tenggat": "kalender",
    "ujian": "ujian", "uas": "ujian", "jadwal ujian": "ujian",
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


async def _teks_pengumuman(page) -> str:
    """Buka halaman pengumuman dan kembalikan teks body-nya (kalender akademik)."""
    await page.goto(PENGUMUMAN, wait_until="domcontentloaded", timeout=30_000)
    isi = ""
    for _ in range(15):
        _sentuh()
        try:
            isi = (await page.inner_text("body")).strip()
        except Exception:
            isi = ""
        if "Keterangan" in isi:
            break
        await page.wait_for_timeout(2000)
    return isi


BULAN = {"januari": 1, "februari": 2, "maret": 3, "april": 4, "mei": 5, "juni": 6,
         "juli": 7, "agustus": 8, "september": 9, "oktober": 10, "november": 11, "desember": 12}
_TANGGAL = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})")


def _tgl(teks: str) -> date | None:
    m = _TANGGAL.search(teks)
    b = BULAN.get(m.group(2).lower()) if m else None
    return date(int(m.group(3)), b, int(m.group(1))) if m else None


def parse_kalender(teks: str) -> list[dict]:
    """Ambil baris keterangan kalender: judul diikuti rentang '5 Oktober 2026 - 20 Januari 2027'.

    Halaman mengulang judul di grid kalender, jadi hanya pasangan judul+rentang yang dipakai.
    """
    hasil = []
    baris = [" ".join(b.split()) for b in teks.splitlines()]
    for i, b in enumerate(baris):
        if i + 1 >= len(baris) or " - " not in baris[i + 1]:
            continue
        rentang = baris[i + 1]
        awal, _, akhir = rentang.partition(" - ")
        tgl_awal, tgl_akhir = _tgl(awal), _tgl(akhir)
        if not (tgl_awal and tgl_akhir):
            continue
        # judul bisa baris di atasnya kalau kosong; ambil baris terakhir yang bukan angka/rentang
        judul = b if b and not b[0].isdigit() else ""
        if not judul and i > 0:
            judul = baris[i - 1]
        if judul:
            hasil.append({"judul": judul, "mulai": tgl_awal.isoformat(),
                          "selesai": tgl_akhir.isoformat()})
    return hasil


def format_kalender(data: dict) -> str:
    """Teks siap kirim: tiap agenda + sisa hari menuju batas akhir."""
    daftar = data.get("agenda") or []
    if not daftar:
        return "Kalender akademik tidak ditemukan."
    hari_ini = date.fromisoformat(data["hari_ini"]) if data.get("hari_ini") else date.today()
    baris = []
    for a in daftar:
        akhir = date.fromisoformat(a["selesai"])
        sisa = (akhir - hari_ini).days
        if sisa < 0:
            status = "sudah lewat"
        elif sisa == 0:
            status = "HARI INI batas akhir"
        else:
            status = f"{sisa} hari lagi"
        baris.append(f"- {a['judul']}: sampai {akhir.strftime('%d/%m/%Y')} ({status})")
    return "\n".join(baris)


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

        if QUERY.get(menu) is None:
            isi = await _teks_pengumuman(page)
            return {"data": {"agenda": parse_kalender(isi), "hari_ini": date.today().isoformat()},
                    "url": PENGUMUMAN, "judul": JUDUL[menu]}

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
    for no, r in enumerate(b.get("data") or [], 1):
        baris.append(f"{no}. {r.get('masa', '?')} | {r.get('keteranganjenisbayar', '?')} | "
                     f"Rp {_rupiah(r.get('totalbayar'))}")
        status = [s for s in (r.get("keteranganstatusbilling"), r.get("keteranganstatusbayar")) if s]
        if r.get("tanggallunas"):
            status.append(f"lunas {str(r['tanggallunas'])[:10]}")
        elif r.get("countdownfinish"):
            status.append(f"batas {str(r['countdownfinish'])[:10]}")
        if status:
            baris.append("   " + " | ".join(status))
    return "\n".join(baris)


def format_ujian(data: dict) -> str:
    """Ringkas status ujian mahasiswa: masa aktif, UAOP, jadwal ujian online."""
    status = data.get("getStatusUjianUaop") or {}
    masa = data.get("getMasaPenjadwalan") or {}
    jadwal = data.get("getJadwalUjianOnline") or []
    baris = []
    if masa:
        baris.append(f"Masa aktif: {masa.get('masa_keterangan') or masa.get('masa') or '?'}")
    baris.append("Ujian Online (UAOP): " + ("ya" if status.get("isUaop") else "tidak"))
    # idMasa kadang angka, kadang null; hanya tampilkan kalau ada
    if status.get("idMasa") not in (None, ""):
        baris.append(f"ID masa ujian: {status['idMasa']}")
    if not jadwal:
        baris.append("Jadwal ujian online: belum ada")
    else:
        baris.append(f"Jadwal ujian online ({len(jadwal)}):")
        for j in jadwal:
            m = j.get("masa") or {}
            baris.append(f"- {j.get('tanggalUjian') or '?'} | {m.get('masa') or '?'}")
    return "\n".join(baris)


FORMAT = {"matkul": format_matkul, "perkembangan": format_perkembangan,
          "billing": format_billing, "kalender": format_kalender, "ujian": format_ujian}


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
    teks_bill = format_billing({"getAllBillMhs": {"tagihanSaatIni": None, "totalTagihanLunas": "1840275",
        "data": [{"masa": "2026 Ganjil", "keteranganjenisbayar": "SPP", "totalbayar": "1840275",
                  "keteranganstatusbilling": "Aktif", "keteranganstatusbayar": "Sudah Terbayar",
                  "tanggallunas": "2026-07-19T17:00:00.000Z"}]}})
    assert "1. 2026 Ganjil | SPP | Rp 1.840.275" in teks_bill, teks_bill
    assert "Aktif | Sudah Terbayar | lunas 2026-07-19" in teks_bill, teks_bill
    assert "batas 2026-08-01" in format_billing({"getAllBillMhs": {"data": [
        {"countdownfinish": "2026-08-01T00:00:00.000Z"}]}})
    assert "getDropDownMtkBerjalan" not in QUERY["matkul"]
    assert "getStatusUjianUaop" in QUERY["ujian"] and "getJadwalUjianOnline" in QUERY["ujian"]
    assert ke_menu("ujian") == "ujian" and ke_menu("UAS") == "ujian" and ke_menu("jadwal ujian") == "ujian"
    u = format_ujian({"getStatusUjianUaop": {"isUaop": False, "idMasa": 183},
                      "getMasaPenjadwalan": {"id_masa": 183, "masa": "20261",
                                             "masa_keterangan": "20261 - Ganjil"},
                      "getJadwalUjianOnline": []})
    assert "Masa aktif: 20261 - Ganjil" in u and "Ujian Online (UAOP): tidak" in u, u
    assert "belum ada" in u and "ID masa ujian: 183" in u, u
    u2 = format_ujian({"getJadwalUjianOnline": [{"tanggalUjian": "2027-05-29",
                                                  "masa": {"masa": "20261"}}]})
    assert "- 2027-05-29 | 20261" in u2, u2
    agg = parse_kalender("Keterangan\nBATAS REGISTRASI MATAKULIAH\n5 Oktober 2026 - 20 Januari 2027\n"
                         "Ujian Akhir Semester (UAS)\n29 Mei 2027 - 30 Mei 2027\n")
    assert [a["judul"] for a in agg] == ["BATAS REGISTRASI MATAKULIAH", "Ujian Akhir Semester (UAS)"], agg
    assert agg[0]["selesai"] == "2027-01-20" and agg[1]["mulai"] == "2027-05-29", agg
    assert ke_menu("kalender") == "kalender" and ke_menu("deadline") == "kalender"
    assert "hari lagi" in format_kalender({"agenda": agg, "hari_ini": "2027-01-10"})
    assert "sudah lewat" in format_kalender({"agenda": agg, "hari_ini": "2027-06-01"})
    assert "tidak ditemukan" in format_kalender({"agenda": []})
    print("ut_api: ok")
