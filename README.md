# Myut Telegram Bot

Bot Telegram pribadi untuk cek info UT (Universitas Terbuka) dari akun sendiri, tanpa perlu buka web terus.

## Bisa apa
- `/loginut` — login MyUT
- `/buka matkul|akademik|billing|kalender|ujian` — ambil data MyUT (alias: `mk`, `ipk/sks/semester`, `bayar`, `deadline`, `uas`)
- `/tuton` — buka dashboard elearning UT
- `/tuton jadwal` — kirim ringkasan tenggat tuton (tugas, Tuweb/TTM, TAPS) ke Telegram
- `/cari <kata kunci>` — cari info dari DuckDuckGo
- `/baca <url>` — ambil isi teks halaman web (disimpan ke `HasilScrapt.json`)
- `/ringkas` — ringkas hasil `/baca` terakhir
- `/matikan` — matikan bot (admin)

## Struktur folder
```text
.
├── bot2.py            # bot Telegram (semua command)
├── ut/
│   ├── ut_api.py      # ambil + format data MyUT (menu /buka)
│   ├── ut_browser.py  # buka Chrome, login UT, buka elearning
│   └── ut_tuton.py    # ringkas tenggat jadwal tuton (/tuton jadwal)
├── tools/
│   ├── scan_ut.py     # cek halaman MyUT (debug, read-only)
│   ├── scan_web.py    # scan halaman elearning (debug, read-only)
│   └── tes_api_live.py
├── requirements.txt
├── .env.example       # contoh config (salin jadi .env)
└── README.md
```

Folder/data lokal (tidak ikut ke Git): `.env`, `venv/`, `chrome-ut-profile/`, `DataUT.json`, `HasilScrapt.json`, `scan_ut/`, `scan-web/`.

## Cara install

Butuh: Python 3.10+ dan Google Chrome (atau Chromium).

### Linux / macOS
```bash
git clone https://github.com/Billy-dev12/Myut_Telegram_bot.git
cd Myut_Telegram_bot
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### Windows (PowerShell)
```powershell
git clone https://github.com/Billy-dev12/Myut_Telegram_bot.git
cd Myut_Telegram_bot
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Lalu isi `.env`:
- `TELEGRAM_TOKEN` = token bot Telegram
- `ADMIN_ID` = ID Telegram kamu (angka)
- `UT_NIM` = NIM UT

## Jalankan
```bash
# Linux / macOS
./venv/bin/python bot2.py

# Windows
venv\Scripts\python bot2.py
```

## Catatan
- Login UT pakai Playwright + Chrome (jendela Chrome akan terbuka, `headless` dimatikan). Sesi Microsoft disimpan di folder `chrome-ut-profile/`.
- Pertama kali biasanya perlu login Microsoft manual di jendela yang muncul. Setelah sesi tersimpan, berikutnya bisa otomatis.
- Ini bot pribadi yang jalan lokal (polling), bukan layanan publik. Jangan commit `.env` atau folder `chrome-ut-profile/`.
