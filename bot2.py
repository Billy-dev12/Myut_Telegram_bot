import os
import requests
import json
import re
import subprocess
import asyncio
import html
from collections import Counter
from datetime import datetime
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from ddgs import DDGS
from telegram import BotCommand, Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

load_dotenv()

TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
UT_URL = os.getenv("UT_URL", "https://myut.ut.ac.id/auth/login")
UT_NIM = os.getenv("UT_NIM", "").strip()
CHROME_USER_DATA_DIR = os.getenv("CHROME_USER_DATA_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "chrome-ut-profile")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Hallo bro ini bot mu coba ketik 'halo' ")

async def balas_pesan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_user = update.message.text.lower()
    
    if "halo" in chat_user or "hai" in chat_user:
        await update.message.reply_text("Halo juga bro gimana kabarnya ?")
    elif "capek" in chat_user:
        await update.message.reply_text("Yo ah jangan cape bro semangat 😤")
    else:
        await update.message.reply_text("aku engga paham apa yang dimaksud coba ketik /start deh")

def _tutup_terminal():
    """Tutup shell/cmd induk yang menjalankan bot. Hanya shell, bukan explorer/IDE."""
    if os.name != "nt":
        return  # di Linux: bot sudah exit lewat os._exit; terminal biarkan
    skrip = (
        "$id = " + str(os.getppid()) + "; "
        "for ($i = 0; $i -lt 4 -and $id; $i++) { "
        "$p = Get-CimInstance Win32_Process -Filter \"ProcessId=$id\"; "
        "if (-not $p) { break }; "
        "if ($p.Name -match '^(cmd|powershell|pwsh|bash|wsl|mintty)\\.exe$') { "
        "Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; break }; "
        "if ($p.Name -match '^(python|py|pythonw)\\.exe$') { $id = $p.ParentProcessId } else { break } }"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", skrip],
                       capture_output=True, timeout=15)
    except Exception:
        pass  # gagal tutup terminal bukan alasan batal matikan bot

async def shutdown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text("Siap mematikan bot dari jarak jauh")
        print("\nBot Dimatikan dari jarak jauh")
        _tutup_terminal()
        os._exit(0)
    else:
        
        await update.message.reply_text("Siapalu ?? mau matiin gua pergi")
        
async def cariDiInternet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kataKunci = " ".join(context.args)
    if not kataKunci:
        await update.message.reply_text("Coba isi kata kunci nya dengan contoh: /cari siapa presiden indonesia sekarang")
        return
    
    await update.message.reply_text(f"Oke bro aku lagi cari info soal '{kataKunci}'...")
    
    # Kita coba maksimal 3 kali kalau gagal
    max_percobaan = 6
    hasil = None
    
    for percobaan_ke in range(max_percobaan):
        try:
            # Kita paksa time-out di 10 detik aja, biar bot nggak nunggu kelamaan
            hasil = DDGS(timeout=10).text(kataKunci, max_results=4)
            if hasil:
                break # Kalau dapet hasil, keluar dari loop percobaan
        except Exception as e:
            print(f"Percobaan ke-{percobaan_ke + 1} gagal: {e}")
            # Kalau gagal, kasih jeda 2 detik sebelum coba lagi
            await asyncio.sleep(2)
            
    # Kalau setelah 3 kali coba tetep kosong/error
    if not hasil:
        await update.message.reply_text("Waduh bro, server DuckDuckGo lagi ngadat (Timeout). Coba lagi nanti ya.")
        return
        
    # --- BAGIAN INI SAMA SEPERTI SEBELUMNYA ---
    pesanBalas = f"Hasil pencarian untuk <b>'{kataKunci}'</b>:\n\n"
    nomor = 1
    
    for item in hasil:
        link_asli = item['href']
        if link_asli.startswith("http") and "duckduckgo.com/go" not in link_asli:
            pesanBalas += f"{nomor}. <b>{item['title']}</b>\n{item['body']}\n<a href='{link_asli}'>Buka Link</a>\n\n"
            nomor += 1
            
    if nomor == 1:
        await update.message.reply_text("Hasilnya cuma link sampah bro. Coba pakai kata kunci lain.")
    else:
        await update.message.reply_text(pesanBalas, parse_mode='HTML', disable_web_page_preview=True)

async def bacaDiWeb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Kasih link web-nya bro! Contoh: /baca https://id.wikipedia.org kalo engga awas lu 😡")
        return

    url = context.args[0]
    if not url.startswith("http"):
        url = "https://" + url

    await update.message.reply_text(f"Oke bro, lagi masuk ke web:\n{url} ...")

    try:
        # ini adalah samaran python agar di sangka orang kkarena kalo engga akan di blokir oleh web yang akan di akses
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status() # Cek kalau web-nya error (misal 404 atau 403)

        # Ini kode untuk memfilter setiap web yang di baca agar tidak penuh oleh text html atau foto yang ada di dalam web
        # Parse HTML dan ambil judul + isi paragraf
        soup = BeautifulSoup(response.text, "html.parser")
        judul = soup.title.string.strip() if soup.title and soup.title.string else "Tanpa Judul"

        # Ambil semua teks dari tag <p> (paragraf)
        paragraf = [p.get_text(strip=True) for p in soup.find_all("p") if p.get_text(strip=True)]
        isi_teks = "\n\n".join(paragraf)

        if not isi_teks:
            await update.message.reply_text("Web-nya kebuka bro, tapi nggak ada teks paragraf yang bisa dibaca (mungkin web-nya pakai JavaScript penuh).")
            return

        dataBaru = {
            "Judul": judul,
            "Url": url,
            "IsiDariWeb": isi_teks,
            "TanggalScraping": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        
        namaFile = "HasilScrapt.json"
        
        if os.path.exists(namaFile):
            with open(namaFile, "r", encoding="utf-8") as f:
                semua_data = json.load(f)
        else:
            semua_data = []

        semua_data.append(dataBaru)

        with open(namaFile, "w", encoding="utf-8") as f:
            json.dump(semua_data, f, ensure_ascii=False, indent=4)

        await update.message.reply_text(f"Berhasil bro! Data dari <b>{judul}</b> sudah disimpan ke {namaFile}", parse_mode="HTML")

    except requests.exceptions.Timeout:
        await update.message.reply_text("Waduh bro, web-nya kelamaan responnya (Timeout).")
    except Exception as e:
        await update.message.reply_text(f"Gagal buka web bro. Error: {e}")

def ringkasCerdas(teks, jumlah_kalimat=5):
    stopwords = {
        "yang", "dan", "di", "ke", "dari", "ini", "itu", "adalah", "untuk",
        "dengan", "pada", "sebagai", "oleh", "dalam", "atau", "juga", "akan",
        "sudah", "bisa", "ada", "tidak", "tak", "saat", "jika", "karena",
        "the", "is", "in", "and", "of", "to", "a", "that", "it", "for", "on"
    }

    # Pecah kalimat berdasarkan titik, tanda seru, atau tanya
    kalimat_asli = [k.strip() for k in re.split(r'(?<=[.!?])\s+', teks) if len(k.split()) >= 5]
    if len(kalimat_asli) <= jumlah_kalimat:
        return "\n".join(kalimat_asli)

    # Hitung frekuensi kata penting (tanpa stopwords)
    semua_kata = [k for k in re.findall(r'\b\w+\b', teks.lower()) if k not in stopwords and len(k) > 2]
    frekuensi = Counter(semua_kata)

    # Hitung skor tiap kalimat (dibagi panjang kata biar adil)
    skor_kalimat = {}
    for idx, kalimat in enumerate(kalimat_asli):
        kata_kalimat = [k for k in re.findall(r'\b\w+\b', kalimat.lower()) if k not in stopwords]
        if not kata_kalimat:
            continue
        skor = sum(frekuensi[k] for k in kata_kalimat) / len(kata_kalimat)
        skor_kalimat[idx] = skor

    # Ambil index kalimat terbaik, lalu urutkan lagi sesuai urutan asli teks
    top_idx = sorted(sorted(skor_kalimat, key=skor_kalimat.get, reverse=True)[:jumlah_kalimat])
    return "\n\n".join(kalimat_asli[i] for i in top_idx)
     
async def ringkasJson(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nama_file = "HasilScrapt.json"
    if not os.path.exists(nama_file):
        await update.message.reply_text("Belum ada data scraping bro. Pakai /baca dulu.")
        return

    with open(nama_file, "r", encoding="utf-8") as f:
        semua_data = json.load(f)

    data_terakhir = semua_data[-1] # Ambil hasil scraping paling baru
    ringkasan = ringkasCerdas(data_terakhir["IsiDariWeb"], jumlah_kalimat=5)

    pesan = f"<b>Ringkasan: {data_terakhir['Judul']}</b>\n\n{ringkasan}\n\n🔗 {data_terakhir['Url']}"
    await update.message.reply_text(pesan, parse_mode="HTML", disable_web_page_preview=True)
   
async def loginUt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Khusus admin bro.")
        return

    if not UT_NIM:
        await update.message.reply_text("UT_NIM belum diisi di .env bro. Isi NIM dulu, baru /loginut.")
        return

    await update.message.reply_text(
        "Oke bro, aku coba login otomatis pakai NIM. Jendela Microsoft kusembunyikan; "
        "kalau 60 detik belum beres, jendelanya kumunculkan biar kamu isi manual."
    )
    try:
        from ut.ut_browser import auto_login_ut  # import di sini biar bot tetap jalan kalau playwright belum ada
        hasil = await auto_login_ut(UT_URL, CHROME_USER_DATA_DIR, UT_NIM)
    except ImportError:
        await update.message.reply_text("Playwright belum keinstall bro. Jalankan: pip install playwright")
        return
    except Exception as e:
        await update.message.reply_text(f"Gagal buka Chrome bro. Error: {html.escape(str(e))}", parse_mode="HTML")
        return

    if not hasil["login"]:
        if hasil["ada_form"]:
            await update.message.reply_text(
                f"❌ Belum berhasil login otomatis bro ({hasil['mode']}).\n"
                f"Halaman: {hasil['url']}\n"
                "Jendela login ada di layar — isi manual di situ, lalu ketik /loginut lagi."
            )
        else:
            await update.message.reply_text(
                "❌ Belum berhasil login bro, dan jendela login tidak muncul.\n"
                f"Halaman: {hasil['url']}\n"
                "Coba ketik /loginut sekali lagi. Kalau tetap begini, tutup Chrome UT lalu ulangi."
            )
        return

    pesan = {"sudah_login": "✅ SUDAH LOGIN bro (sesi lama masih jalan, NIM tidak dipakai).",
             "nim_otomatis": "✅ LOGIN OTOMATIS BERHASIL bro.",
             "manual": "✅ LOGIN BERHASIL bro (lewat jendela yang kamu isi manual)."}[hasil["mode"]]
    await update.message.reply_text(
        f"{pesan}\n{html.escape(hasil['url'])}"
        + ("" if hasil["ada_form"] else "\nNIM tidak dipakai — tidak perlu isi apa pun.")
        + "\nKetik /tuton buat buka elearning.",
        parse_mode="HTML", disable_web_page_preview=True,
    )


async def bukaUt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Perintah /buka <menu>. Data diambil lewat GraphQL MyUT, bukan scraping HTML."""
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Khusus admin bro.")
        return

    permintaan = " ".join(context.args).strip()
    if not permintaan:
        await update.message.reply_text(
            "Mau buka apa bro? Contoh:\n/buka matkul\n/buka akademik\n/buka billing\n/buka kalender\n/buka ujian"
        )
        return

    try:
        from ut import ut_api
    except ImportError:
        await update.message.reply_text("Modul ut_api belum ada bro.")
        return

    menu = ut_api.ke_menu(permintaan)
    if menu is None:
        daftar = ", ".join(f"/buka {m}" for m in ut_api.QUERY)
        await update.message.reply_text(
            f"Menu '{permintaan}' belum tersedia bro.\nTersedia: {daftar}\n"
            "Alias juga bisa: mk, mata kuliah, ipk, sks, semester, bayar, tagihan, deadline, uas."
        )
        return

    await update.message.reply_text(f"Oke, aku buka {ut_api.JUDUL[menu]}...")
    try:
        hasil = await ut_api.ambil(menu, CHROME_USER_DATA_DIR, UT_URL, UT_NIM)
    except Exception as e:
        await update.message.reply_text(f"Gagal buka {menu} bro. Error: {html.escape(str(e))}", parse_mode="HTML")
        return

    waktu = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    teks = ut_api.FORMAT[menu](hasil["data"])

    nama_file = "DataUT.json"
    semua_data = []
    if os.path.exists(nama_file):
        with open(nama_file, "r", encoding="utf-8") as f:
            semua_data = json.load(f)
    semua_data.append({"TanggalCek": waktu, "Menu": menu, "Url": hasil["url"],
                       "Judul": hasil["judul"], "Data": hasil["data"]})
    with open(nama_file, "w", encoding="utf-8") as f:
        json.dump(semua_data, f, ensure_ascii=False, indent=4)

    await update.message.reply_text(
        f"<b>{html.escape(hasil['judul'])}</b>\n{html.escape(teks)}\n\n"
        f"<i>{waktu} → {nama_file}</i>",
        parse_mode="HTML", disable_web_page_preview=True,
    )

async def tuton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/tuton buka dasbor elearning; /tuton jadwal kirim jadwal tuton langsung ke Telegram."""
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Khusus admin bro.")
        return

    sub = " ".join(context.args).strip().lower()
    if sub and sub != "jadwal":
        await update.message.reply_text("Perintah: /tuton (buka elearning) atau /tuton jadwal (lihat jadwal tuton).")
        return

    try:
        from ut.ut_browser import buka_tuton
        from ut.ut_tuton import jadwal_tuton
    except ImportError:
        await update.message.reply_text("Playwright belum keinstall bro. Jalankan: pip install playwright")
        return

    if sub == "jadwal":
        await update.message.reply_text("Oke, aku ambil jadwal tuton dari elearning...")
        try:
            hasil = await jadwal_tuton(CHROME_USER_DATA_DIR, UT_URL, UT_NIM)
        except Exception as e:
            await update.message.reply_text(f"Gagal ambil jadwal bro. Error: {html.escape(str(e))}", parse_mode="HTML")
            return
        if not hasil["login"]:
            await update.message.reply_text(
                "❌ Belum masuk elearning bro. Ketik /loginut dulu, lalu /tuton jadwal lagi.",
                parse_mode="HTML", disable_web_page_preview=True,
            )
            return
        await update.message.reply_text(
            f"<b>Jadwal Tutorial Online</b>\n\n{hasil['teks']}",
            parse_mode="HTML", disable_web_page_preview=True,
        )
        return

    await update.message.reply_text("Oke, aku buka Tutorial Online (elearning)...")
    try:
        hasil = await buka_tuton(CHROME_USER_DATA_DIR, UT_URL, UT_NIM)
    except Exception as e:
        await update.message.reply_text(f"Gagal buka elearning bro. Error: {html.escape(str(e))}", parse_mode="HTML")
        return

    if not hasil["login"]:
        await update.message.reply_text(
            "❌ Belum masuk elearning bro.\n"
            f"Halaman: {html.escape(hasil['url'] or '(tab ketutup)')}\n"
            "Ketik /loginut dulu, lalu /tuton lagi.",
            parse_mode="HTML", disable_web_page_preview=True,
        )
        return

    await update.message.reply_text(
        f"✅ Masuk elearning sebagai <b>{html.escape(hasil['akun'] or '-')}</b>\n"
        f"<i>{html.escape(hasil['url'])}</i>\n\n"
        + ("Ada kelas terdaftar." if hasil["ada_kelas"] else "Belum ada kelas terdaftar."),
        parse_mode="HTML", disable_web_page_preview=True,
    )


async def set_commands(app):
    await app.bot.set_my_commands([
        BotCommand("start", "Sapaan pembuka"),
        BotCommand("cari", "Cari di internet (DuckDuckGo)"),
        BotCommand("baca", "Baca & simpan isi halaman web"),
        BotCommand("ringkas", "Ringkas 5 kalimat dari bacaan terakhir"),
        BotCommand("loginut", "Login otomatis MyUT"),
        BotCommand("buka", "Buka menu MyUT (matkul/akademik/billing/kalender/ujian)"),
        BotCommand("tuton", "Buka elearning UT (/tuton jadwal untuk jadwal tuton)"),
        BotCommand("matikan", "Matikan bot"),
    ])

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).post_init(set_commands).build()
    
    # Handler didaftarin dengan bener
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("matikan", shutdown))
    app.add_handler(CommandHandler("cari", cariDiInternet)) # <--- INI YANG KURANG TADI
    app.add_handler(CommandHandler("baca", bacaDiWeb))
    app.add_handler(CommandHandler("ringkas", ringkasJson))
    app.add_handler(CommandHandler("loginut", loginUt))
    app.add_handler(CommandHandler("buka", bukaUt))
    app.add_handler(CommandHandler("tuton", tuton))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, balas_pesan))
    
    print("Bot sedang berjalan bro sans aja Tekan CTRL + C untuk keluar ")
    
    try:
        app.run_polling(drop_pending_updates=True)
    except KeyboardInterrupt:
        print("Keluar program dengan aman")
