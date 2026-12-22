# AGENTS.md

## Bot ini apa
Bot Telegram pribadi (admin saja) untuk melihat data MyUT Universitas Terbuka: mata kuliah,
IPK/SKS, tagihan, nilai, dan jadwal ujian. Plus buka elearning (`/tuton`) dan utilitas kecil:
cari di internet, baca web, ringkas.

## Cara jalanin
```
python bot2.py                 # start bot (dari folder root project)
python ut/ut_browser.py        # self-check helper browser (tidak buka Chrome)
python ut/ut_api.py            # self-check formatter /buka (tidak buka Chrome)
python tools/tes_api_live.py   # tes live ke MyUT (Chrome profil bot dimatikan dulu)
```
Semua dijalankan dari folder root. Jangan dari dalam `ut/` atau `tools/`.

## Isi folder
| Path | Isi |
|---|---|
| `bot2.py` | Entry point. Semua perintah Telegram. |
| `ut/ut_browser.py` | Buka Chrome, login otomatis, buka elearning (`/tuton`). |
| `ut/ut_api.py` | Ambil data MyUT via GraphQL + format jadi teks. |
| `tools/scan_ut.py` | Alat debug: rekam halaman MyUT ke `scan_ut/` (untuk cari query baru). |
| `tools/tes_api_live.py` | Tes semua menu `/buka` ke MyUT beneran. |
| `DataUT.json` | Arsip hasil `/buka` (append). |
| `HasilScrapt.json` | Arsip hasil `/baca` (append). |
| `chrome-ut-profile/` | Profil Chrome bot = sesi login. Perlakukan seperti password. |
| `scan_ut/` | Hasil dump / screenshot debug. Boleh dihapus kapan saja. |

## Konfigurasi (`.env`)
`TELEGRAM_TOKEN`, `ADMIN_ID`, `UT_URL`, `UT_NIM`, `UT_IDLE_CLOSE_MIN`, `CHROME_USER_DATA_DIR` (opsional).

## Kenapa pakai GraphQL, bukan baca teks halaman
Halaman MyUT itu SPA: teks yang kelihatan di layar hampir kosong (contoh: halaman `tugas-ujian`
cuma 51 karakter). Angka IPK, SKS, tagihan, nilai dikirim ke browser lewat GraphQL, tidak pernah
ditulis ke HTML. Jadi bot mengambil JSON-nya langsung, bukan mengorek teks.

**Login tetap butuh browser.** GraphQL baru bisa dipanggil setelah sesi Microsoft aktif di
`chrome-ut-profile/`. Alurnya: buka Chrome → login otomatis → tangkap token dari request
aplikasi sendiri → pakai token itu untuk `fetch` GraphQL di dalam halaman. Token tidak disimpan.

## Perintah
| Perintah | Fungsi | Akses |
|---|---|---|
| `/start` | Sapaan | semua |
| `/cari <kata>` | Cari via DuckDuckGo | semua |
| `/baca <url>` | Simpan judul + paragraf ke `HasilScrapt.json` | semua |
| `/ringkas` | Ringkas 5 kalimat dari bacaan terakhir | semua |
| `/loginut` | Login otomatis MyUT | admin |
| `/buka <menu>` | Data MyUT: `matkul`, `akademik` (IPK/SKS/registrasi), `billing` | admin |
| `/tuton` | Buka dasbor elearning UT (`elearning.ut.ac.id/my`) pakai sesi Microsoft yang sama | admin |
| `/matikan` | Matikan bot | admin |

Pesan teks biasa dibalas keyword: `halo`/`hai`, `capek`.

## Aturan yang penting
1. `/buka` dan `/tuton` selalu lewat `auto_login_ut()` dulu. Jangan cek URL login sendiri — tab
   baru mulai di `about:blank` dan SPA butuh beberapa detik redirect. Cek terlalu cepat = bot
   salah bilang "belum login".
2. Menambah menu `/buka`: tambah entri di `QUERY`, `JUDUL`, `FORMAT`, `ALIAS` (`ut/ut_api.py`),
   lalu tambah assert di `__main__`. Rekam query-nya dulu dengan `tools/scan_ut.py`.
3. Data dari web wajib `html.escape()` sebelum masuk pesan ber-`parse_mode="HTML"`.
4. JSON arsip selalu append (baca → tambah → tulis), jangan overwrite.
5. `/buka` read-only. Jangan tambah aksi yang mengubah data (aktivasi, bayar, registrasi, upload).
   Ini juga berlaku untuk `/tuton`: cuma buka dasbor, jangan klik menu di dalam elearning.
6. Rahasia hanya dari `.env` via `os.getenv`. Jangan hardcode, jangan tulis nilainya di dokumen ini.
7. Matikan Chrome hanya lewat `_matikan_chrome_profil()` (menyasar profil bot saja). Jangan `taskkill /IM chrome.exe`.
8. Playwright async. Jangan tambahkan Selenium atau Playwright sync.
9. Jangan hapus kode/file tanpa tanya dulu ke user: mana yang dihapus dan kenapa.

## Elearning (Tutorial Online)
Satu Chrome, banyak tab. `/tuton` membuka tab baru ke `https://elearning.ut.ac.id/apput/sso/`.
Alamat itu yang melempar ke Microsoft; dari situ sesi di profil bot menyelesaikan login sendiri,
lalu mendarat di `elearning.ut.ac.id/my` dengan teks "Anda masuk sebagai ...".

Jangan ganti ke `elearning.ut.ac.id/my` langsung — alamat mentah tidak membawa parameter SSO
dan elearning menganggapnya orang asing. Kalau `/apput/sso/` berhenti bekerja, jalur cadangannya
mengklik menu: tombol expand sidebar (`angle-double-right`) → "Tutorial / Pembimbingan / Praktikum"
→ "Tutorial Online".

`/tuton` memanggil `auto_login_ut()` dulu, jadi **tidak wajib** `/loginut` sebelumnya.
Kalau sesi mati, `auto_login_ut` sendiri yang mengisi NIM atau memunculkan jendela manual.

`belum_login(url)` mencocokkan kata "login" di mana saja. URL elearning
`elearning.ut.ac.id/apput/sso/` **tidak** mengandung kata itu, jadi jangan pakai fungsi ini untuk
menilai apakah halaman elearning sudah login — pakai teks halaman ("Anda masuk sebagai").

## Status terakhir (ringkasan untuk sesi berikutnya)
Semua yang di bawah ini sudah dikerjakan & diuji; baca sebelum mengubah apa pun.

### Perapian struktur & kode
- Folder `ut/` (`ut_browser.py`, `ut_api.py`) dan `tools/` (`scan_ut.py`, `tes_api_live.py`).
  Import di `bot2.py`/`ut_api.py` sudah pakai `from ut...`; jalankan semua perintah dari root.
- **Dihapus (atas izin user)**: `max.py` (skrip API key hardcoded, bukan bagian bot);
  `tools/ringkas.py` (duplikat `ringkasCerdas`); `/bacaut` + `daftar_tab()`, `baca_tab()`,
  `_pilih_tab()`, `parse_dashboard()`, `FIELD`, `SEMUA_LABEL`, `re` import; `getDropDownMtkBerjalan`
  dari `QUERY["matkul"]` — semuanya sudah tergantikan GraphQL (`/buka`) dan `/tuton`.
- **Sengaja TIDAK dihapus**: `QUERY["matkul"]` (user bilang mungkin berguna nanti),
  `HasilUT.json`, `scan_ut/`, `NOISE` (masih dipakai `baris_bersih`).
- `.gitignore`: `.env`, `chrome-ut-profile/`, `__pycache__/`, `scan_ut/`, `HasilUT.json`, `DataUT.json`.
- `bot2.py`: `time.sleep` di `/cari` diganti `await asyncio.sleep` (tidak memblokir event loop).

### Bug yang sudah diperbaiki (`ut/ut_browser.py`)
- `auto_login_ut` dulu hanya menunggu 10 detik redirect "sudah login"; Chrome baru butuh ~15 detik
  → sekarang 20 detik.
- Jendela Microsoft **tidak lagi digeser ke luar layar** (`-3000,-3000` dihapus). Dulu itu bikin
  user melihat jendela "invisible" yang tidak bisa diklik. Sekarang selalu tampak; kalau berupa
  pemilih akun, bot mengklik tile akun (`[data-testid="tile"]`) otomatis.
- Kalau jendela Microsoft tidak terdeteksi (keburu tertutup/pindah), bot tetap menunggu halaman
  MyUT sampai hijau (dulu langsung menyerah).
- `buka_tuton` dulu berhenti begitu URL mengandung `/my` lalu membaca teks yang belum dirender
  → bot melapor "❌ Belum masuk elearning" padahal masuk. Sekarang menunggu sampai `/my` **dan**
  teks `"Anda masuk sebagai"` / `"Anda belum masuk"` muncul.
- `buka_tuton` mencoba `goto(/apput/sso/)` sampai 3× (endpoint SSO kadang membalas status error
  di percobaan pertama) dengan `wait_until="commit"`, dan menutup tab yang gagal di tengah jalan.
- `buka_tuton` mengembalikan field `mode` & `ada_form` dari `auto_login_ut`.

### Alur `/tuton` yang terbukti jalan
`auto_login_ut` (login MyUT via NIM + sesi Microsoft) → tab baru → `goto /apput/sso/` →
redirect Microsoft (`login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=29cc87bb-...`)
→ `oauth2callback` → `elearning.ut.ac.id/my/` → tunggu teks `"Anda masuk sebagai"` → kirim
ringkasan ke Telegram. Satu Chrome, banyak tab — tidak ada browser kedua.
- `/tuton` TIDAK wajib didahului `/loginut`; dia panggil `auto_login_ut` sendiri.
- Diuji lolos: (a) Chrome dimatikan lalu `/tuton`, (b) logout MyUT → isi NIM+Enter → popup
  Microsoft balik sendiri → dashboard, (c) logout elearning (hapus cookie `elearning.ut.ac.id`,
  MyUT tetap login) → `/tuton` login lagi otomatis.
- Belum diuji: logout elearning lewat tombol "Keluar" Moodle yang asli, dan kasus Microsoft
  benar-benar minta password (itu harus diisi manual di jendela Chrome yang sekarang terlihat).

### Batasan yang masih ada
- Deteksi sukses elearning bergantung pada teks `"Anda masuk sebagai"` — rapuh kalau UT ganti kalimat.
- Belum ada pesan progres ke Telegram selama login manual (bot diam sampai selesai).
- Kalau Microsoft minta password (berlaku setelah logout penuh), user harus mengisi sekali di
  jendela Chrome yang tampak di layar; bot tidak menyimpan password.

## Rencana berikutnya
- `/buka ujian`: nilai + jadwal UAS. Nama query sudah ketemu (`getInfoUjianMhs`), tapi butuh
  variabel `id_masa` (tersedia dari `getStatusUjianUaop`).
- Notifikasi otomatis ke Telegram kalau ada data berubah. Bukan realtime sungguhan: bot mengecek
  sendiri tiap X jam selama bot hidup.
