"""Ringkas jadwal tuton dari forum elearning jadi info pendek siap kirim ke Telegram."""
import html
import re
from datetime import date

try:
    from . import ut_api, ut_browser as ub
except ImportError:  # self-check langsung: python ut/ut_tuton.py
    import ut_api
    import ut_browser as ub

FORUM_JADWAL = (
    ("FEB/FHISIP/FST/FKIP/VOKASI", "https://elearning.ut.ac.id/mod/forum/discuss.php?d=49"),
    ("Pascasarjana", "https://elearning.ut.ac.id/mod/forum/discuss.php?d=60"),
)
_TGL = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})")


def _tanggal(teks: str) -> list[date]:
    s = re.sub(r"([A-Za-z])(\d{4})", r"\1 \2", teks.replace("–", "-"))
    hasil = []
    for d, bulan, tahun in _TGL.findall(s):
        b = ut_api.BULAN.get(bulan.lower())
        if b:
            hasil.append(date(int(tahun), b, int(d)))
    return hasil


def potong_forum(isi: str) -> list[str]:
    """Ambil isi postingan forum saja (antara 'Jumlah balasan' dan 'Tautan permanen')."""
    m = re.search(r"Jumlah balasan:.*?\n(.*?)Tautan permanen", isi, re.S)
    return ub.baris_bersih(m.group(1) if m else isi)


def _baris(label: str, tgl: date | None, hari_ini: date) -> str:
    m = re.search(r"\s+(15\.00 WIB)$", label)
    jam = " " + m.group(1) if m else ""
    if m:
        label = label[:m.start()]
    if not tgl:
        return f"- {label}{jam}"
    sisa = (tgl - hari_ini).days
    status = "sudah lewat" if sisa < 0 else ("HARI INI" if sisa == 0 else f"{sisa} hari lagi")
    return f"- {label}: {tgl.strftime('%d/%m/%Y')}{jam} ({status})"


def ringkas_sarjana(isi: str, hari_ini: date) -> tuple[str, list[tuple[date | None, str]]]:
    baris = potong_forum(isi)
    semester = next((b for b in baris if b.lower().startswith("semester ")), "")
    i_penting = next((i for i, b in enumerate(baris) if b.lower().startswith("tanggal-tanggal penting")), None)
    badan = baris[:i_penting] if i_penting is not None else baris
    penting = baris[i_penting + 1:] if i_penting is not None else []

    items = []
    i = next((i + 1 for i, b in enumerate(badan) if b == "Jadwal Tugas"), 0)
    while i + 3 < len(badan) and badan[i].isdigit():
        kegiatan, rentang = badan[i + 1], badan[i + 3]
        m = re.search(r"Tugas\s+(\d+)", kegiatan)
        if m:
            tgl = _tanggal(rentang)
            jam = " 15.00 WIB" if "15.00" in rentang else ""
            items.append((tgl[-1] if tgl else None, f"Tugas {m.group(1)}{jam}"))
        i += 4

    for b in penting:
        tgl = _tanggal(b)
        if not tgl:
            continue
        label = _TGL.sub("", b).strip(" -–:,.").strip()
        for kunci, pendek in (("Aktivasi Tuton", "Aktivasi Tuton"), ("Bimbingan TAPS", "Bimbingan TAPS"),
                              ("Unggah TAPS", "Unggah TAPS"), ("Laporan Praktik", "Batas laporan praktik")):
            if kunci.lower() in label.lower():
                label = pendek
                break
        jam = " 15.00 WIB" if "15.00" in b else ""
        items.append((tgl[-1], label + jam))
    return semester, items


def ringkas_pascasarjana(isi: str, hari_ini: date) -> tuple[str, list[tuple[date | None, str]]]:
    baris = potong_forum(isi)
    semester = next((b for b in baris if "Tutorial SPs" in b), "")
    items = []
    for b in baris:
        m = re.match(r"Minggu\s+(\d+)\s+(.*)", b)
        if not m:
            continue
        minggu, sisa = m.group(1), m.group(2)
        for kind in ("Tugas", "Tuweb/TTM"):
            km = re.search(rf"{re.escape(kind)}\s*(\d+)\s+(.*)", sisa)
            if km:
                tgl = _tanggal(km.group(2))
                jam = " 15.00 WIB" if "15.00" in km.group(2) else ""
                items.append((tgl[-1] if tgl else None, f"M{minggu} · {kind} {km.group(1)}{jam}"))
    return semester, items


def ringkas(isi_sarjana: str, isi_pascasarjana: str, hari_ini: date | None = None) -> str:
    """Dua isi forum -> satu teks pendek siap kirim ke Telegram."""
    hari_ini = hari_ini or date.today()
    out = ["<b>Jadwal Tutorial Online</b>"]
    for (judul, _), isi, fn in zip(FORUM_JADWAL, (isi_sarjana, isi_pascasarjana),
                                   (ringkas_sarjana, ringkas_pascasarjana)):
        semester, items = fn(isi, hari_ini)
        out.append(f"\n<b>{html.escape(judul)}</b>")
        if semester:
            out.append(f"<i>{html.escape(semester[:90])}</i>")
        if not items:
            out.append("- Jadwal belum tersedia / format berubah.")
            continue
        items.sort(key=lambda x: (x[0] is None, x[0] or date.min))
        for tgl, label in items:
            out.append(_baris(html.escape(label), tgl, hari_ini))
    return "\n".join(out)[:3800]


async def jadwal_tuton(user_data_dir: str, login_url: str, nim: str = "") -> dict:
    """Ambil & ringkas jadwal tuton dari 2 forum elearning."""
    hasil = await ub.buka_tuton(user_data_dir, login_url, nim)
    if not hasil["login"]:
        return {"login": False, "url": hasil["url"], "teks": ""}

    async with ub._lock:
        ctx = await ub._buka_chrome(user_data_dir)
        page = next((p for p in reversed(ctx.pages) if "elearning.ut.ac.id" in p.url), ctx.pages[0])
        isi = []
        for _, url in FORUM_JADWAL:
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                isi.append(await page.inner_text("body"))
            except Exception as e:
                isi.append(f"Gagal ambil: {e}")
        return {"login": True, "url": FORUM_JADWAL[0][1], "teks": ringkas(*isi)}


if __name__ == "__main__":  # self-check: python ut/ut_tuton.py
    a = "Jumlah balasan: 0\nSemester 2026/2027 (Ganjil)\nJadwal Tugas\n3\nSesi 3 : Materi Inisiasi dan Tugas 1\n28 September 2026\n28 September –12 Oktober2026, Pukul 15.00 WIB\nTanggal-tanggal Penting:\nUnggah TAPS (Artikel Ilmiah, Skripsi) 26 Oktober – 29 November 2026\nTautan permanen\n"
    b = "Jumlah balasan: 0\nTutorial SPs 24 Agustus–22 November 2026\nMinggu 4 Inisiasi dan Diskusi 4 14 - 28 September 2026 Tugas 1 14 September - 29 September 2026 pukul 15.00 WIB\nTautan permanen\n"
    teks = ringkas(a, b, date(2026, 10, 1))
    assert "Tugas 1: 12/10/2026 15.00 WIB (11 hari lagi)" in teks, teks
    assert "Unggah TAPS: 29/11/2026 (59 hari lagi)" in teks, teks
    assert "M4 · Tugas 1: 29/09/2026 15.00 WIB (sudah lewat)" in teks, teks
    print("ut_tuton: ok")
