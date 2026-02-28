# -*- coding: utf-8 -*-
import os
import sys
import asyncio
import json
import time
import glob
import subprocess
import logging
from datetime import datetime
from typing import List, Dict, Optional

# -----------------------------------------------------------------------------
# 🛠️ 0. SİSTEM BAŞLATMA VE KÜTÜPHANE KONTROLÜ
# -----------------------------------------------------------------------------
def sistem_kontrol():
    # Gerekli kütüphaneler
    libs = ['telethon', 'colorama']
    missing = []
    
    for lib in libs:
        try:
            __import__(lib)
        except ImportError:
            missing.append(lib)
            
    if missing:
        print(f"⚠️ Eksik kütüphaneler tespit edildi: {', '.join(missing)}")
        print("⏳ Otomatik yükleniyor, lütfen bekleyin...")
        try:
            subprocess.check_call([sys.executable, '-m', 'pip', 'install', *missing])
            print("✅ Yükleme tamamlandı. Sistem yeniden başlatılıyor...")
            os.execv(sys.executable, ['python'] + sys.argv)
        except Exception as e:
            print(f"❌ Kritik Hata: {e}")
            sys.exit(1)

sistem_kontrol()

from telethon import TelegramClient, events, Button, errors, types
from colorama import init, Fore, Style, Back

# Renklendirme başlat
init(autoreset=True)

# -----------------------------------------------------------------------------
# ⚙️ 1. GLOBAL YAPILANDIRMA (CONFIG)
# -----------------------------------------------------------------------------
CONFIG = {
    # Telegram API Bilgileri (my.telegram.org)
    "API_ID": 24179304,
    "API_HASH": "6fdbaf87f6fa54a1a8a51603bf38c2d1",
    
    # BotFather'dan alınan Token
    "BOT_TOKEN": "8237658148:AAF4PV3Cr5fg0WISqjDa-TBJVXXxoFlbD1Q",
    
    # Senin ID'n (Değişmez Yönetici)
    "OWNER_ID": 8464031312,
    
    # Dosya Yolları
    "DB_FILE": "atay_ultimate_db.json",
    "SESSION_DIR": "sessions",
    "LOG_FILE": "atay_system.log"
}

# Klasör kontrolü
if not os.path.exists(CONFIG["SESSION_DIR"]):
    os.makedirs(CONFIG["SESSION_DIR"])

# Loglama ayarları
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(CONFIG["LOG_FILE"]),
        logging.StreamHandler()
    ]
)

# -----------------------------------------------------------------------------
# 📝 2. LOGLAMA SINIFI
# -----------------------------------------------------------------------------
class Log:
    @staticmethod
    def info(msg):
        print(f"{Fore.CYAN}[INFO] {msg}{Style.RESET_ALL}")
        logging.info(msg)

    @staticmethod
    def success(msg):
        print(f"{Fore.GREEN}[BAŞARILI] {msg}{Style.RESET_ALL}")
        logging.info(f"SUCCESS: {msg}")

    @staticmethod
    def error(msg):
        print(f"{Fore.RED}[HATA] {msg}{Style.RESET_ALL}")
        logging.error(msg)

    @staticmethod
    def warning(msg):
        print(f"{Fore.YELLOW}[UYARI] {msg}{Style.RESET_ALL}")
        logging.warning(msg)

# -----------------------------------------------------------------------------
# 💾 3. VERİTABANI YÖNETİCİSİ (JSON)
# -----------------------------------------------------------------------------
class Database:
    def __init__(self):
        self.path = CONFIG["DB_FILE"]
        self.load()

    def load(self):
        if not os.path.exists(self.path):
            self.data = {
                "settings": {
                    "spam_delay": 0,
                    "auto_reply": False,
                    "reply_msg": "Şu an müsait değilim.",
                    "max_repeats": 5
                },
                "vip_users": [CONFIG["OWNER_ID"]],
                "accounts": {},
                "stats": {"total_sent": 0}
            }
            self.save()
        else:
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    self.data = json.load(f)
            except Exception:
                self.data = {} # Corrupt file reset
                self.save()

    def save(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=4, ensure_ascii=False)

    # VIP Kontrolü
    def is_vip(self, user_id):
        if user_id == CONFIG["OWNER_ID"]: return True
        return user_id in self.data.get("vip_users", [])

    def add_vip(self, user_id):
        if user_id not in self.data["vip_users"]:
            self.data["vip_users"].append(user_id)
            self.save()
            return True
        return False

    def remove_vip(self, user_id):
        if user_id in self.data["vip_users"]:
            self.data["vip_users"].remove(user_id)
            self.save()
            return True
        return False

db = Database()
active_clients = []     # Aktif Userbotlar
pending_logins = {}     # Giriş yapmaya çalışan geçici istemciler
user_states = {}        # Bot kullanıcı durumları

# -----------------------------------------------------------------------------
# 🤖 4. HESAP YÖNETİCİSİ (CORE ENGINE)
# -----------------------------------------------------------------------------
class AccountManager:
    @staticmethod
    async def load_all_sessions():
        """Tüm oturumları yükler ve bozuk olanları temizler."""
        files = glob.glob(f"{CONFIG['SESSION_DIR']}/*.session")
        Log.info(f"{len(files)} adet hesap bulundu, yükleniyor...")
        
        for filename in files:
            name = os.path.basename(filename).replace(".session", "")
            client = TelegramClient(os.path.join(CONFIG['SESSION_DIR'], name), CONFIG["API_ID"], CONFIG["API_HASH"])
            
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    Log.warning(f"{name} yetkisiz. Siliniyor.")
                    await client.disconnect()
                    os.remove(filename)
                    continue
                
                me = await client.get_me()
                if me.bot:
                    Log.error(f"{name} bir BOT hesabı! Userbot olarak kullanılamaz.")
                    await client.disconnect()
                    # Bot token ile girilen sessionları silmeyelim ama listeye de almayalım
                    continue

                # OTO YANIT HANDLER'I EKLE
                client.add_event_handler(global_autoreply_handler, events.NewMessage(incoming=True, func=lambda e: e.is_private))
                
                active_clients.append(client)
                
                # DB Güncelle
                db.data["accounts"][name] = {
                    "id": me.id,
                    "name": me.first_name,
                    "phone": me.phone,
                    "date": str(datetime.now())
                }
                Log.success(f"Yüklendi: {me.first_name} ({me.phone})")
                
            except Exception as e:
                Log.error(f"{name} yüklenirken hata: {e}")
        
        db.save()

    @staticmethod
    async def add_new_session(event, phone_number):
        """Yeni bir TelegramClient oluşturur ve kod ister."""
        session_id = f"sess_{int(time.time())}"
        client = TelegramClient(os.path.join(CONFIG["SESSION_DIR"], session_id), CONFIG["API_ID"], CONFIG["API_HASH"])
        await client.connect()
        
        try:
            send_code = await client.send_code_request(phone_number)
            pending_logins[event.sender_id] = {
                "client": client,
                "phone": phone_number,
                "hash": send_code.phone_code_hash,
                "session_id": session_id
            }
            return True, "Kod gönderildi."
        except errors.FloodWaitError as e:
            return False, f"Flood Wait! {e.seconds} saniye bekle."
        except Exception as e:
            return False, f"Hata: {e}"

# -----------------------------------------------------------------------------
# 🎮 5. CONTROLLER BOT (TELEGRAM ARAYÜZÜ)
# -----------------------------------------------------------------------------
bot = TelegramClient("Controller_Bot_Ultimate", CONFIG["API_ID"], CONFIG["API_HASH"])

async def get_menu(user_id):
    is_owner = user_id == CONFIG["OWNER_ID"]
    
    # Ana Menü Butonları
    btn = [
        [Button.inline(f"📨 Toplu Mesaj ({len(active_clients)})", b"bc_menu")],
        [Button.inline("🛡️ Spam Ayarı", b"spam_menu"), Button.inline("🤖 Oto Yanıt", b"ar_menu")],
        [Button.inline("➕ Hesap Ekle", b"add_acc_start"), Button.inline("➖ Hesap Sil", b"del_acc_list")],
        [Button.inline("📋 Hesaplar", b"list_acc"), Button.inline("📊 İstatistik", b"stats")],
        [Button.inline("♻️ Yenile", b"main")]
    ]
    
    # Sadece Sahip için VIP Menüsü
    if is_owner:
        btn.insert(3, [Button.inline("👑 VIP Yönetimi", b"vip_menu")])
        
    return btn

@bot.on(events.NewMessage(pattern='/start'))
async def start_handler(event):
    sender = event.sender_id
    if not db.is_vip(sender):
        return await event.respond("⛔ **Yetkisiz Erişim!**\nBu bot özel bir mülktür.")
    
    await event.respond(
        f"🚀 **ATAY OTOMATİK MESAJ BOTU**\n"
        f"👋 Hoşgeldin Patron!\n\n"
        f"✅ **Sistem:** Aktif\n"
        f"🔗 **Bağlı Hesap:** {len(active_clients)}",
        buttons=await get_menu(sender)
    )

@bot.on(events.CallbackQuery)
async def callback_handler(event):
    data = event.data.decode()
    sender = event.sender_id
    
    if not db.is_vip(sender): return

    # --- ANA MENÜ ---
    if data == "main":
        await event.edit("🚀 **ANA MENÜ**", buttons=await get_menu(sender))

    # --- HESAP LİSTELEME ---
    elif data == "list_acc":
        msg = "**🔗 BAĞLI HESAPLAR:**\n\n"
        for c in active_clients:
            try:
                me = await c.get_me()
                msg += f"👤 {me.first_name} | 📞 `{me.phone}`\n"
            except: pass
        if not active_clients: msg += "❌ Hiç hesap yok."
        await event.edit(msg, buttons=[Button.inline("🔙", b"main")])

    # --- HESAP EKLEME (LOGIN) ---
    elif data == "add_acc_start":
        user_states[sender] = "WAITING_PHONE"
        await event.edit("📱 **Telefon Numarası Girin:**\n\nFormat: `+905xxxxxxxxx`", buttons=[Button.inline("İptal", b"main")])

    # --- HESAP SİLME ---
    elif data == "del_acc_list":
        if not active_clients: return await event.answer("Hesap yok!", alert=True)
        btn = []
        for c in active_clients:
            try:
                me = await c.get_me()
                btn.append([Button.inline(f"🗑️ {me.first_name}", f"del_{me.id}".encode())])
            except: pass
        btn.append([Button.inline("🔙", b"main")])
        await event.edit("➖ **Silinecek Hesabı Seç:**", buttons=btn)
    
    elif data.startswith("del_"):
        target_id = int(data.split("_")[1])
        removed = False
        for c in active_clients:
            try:
                me = await c.get_me()
                if me.id == target_id:
                    await c.disconnect()
                    active_clients.remove(c)
                    # Dosyayı bul ve sil
                    for fname in glob.glob(f"{CONFIG['SESSION_DIR']}/*.session"):
                        if str(me.phone) in str(fname) or str(me.id) in str(fname): # Basit eşleşme deneniyor
                            try: os.remove(fname)
                            except: pass
                    removed = True
                    break
            except: pass
        
        # DB temizliği (basitçe yeniden yükle)
        msg = "✅ Hesap silindi." if removed else "❌ Bulunamadı."
        await event.answer(msg, alert=True)
        await callback_handler(event) # Refresh

    # --- VIP SİSTEMİ ---
    elif data == "vip_menu":
        if sender != CONFIG["OWNER_ID"]: return await event.answer("Yetkisiz!", alert=True)
        msg = "**👑 VIP KULLANICILAR:**\n"
        for u in db.data["vip_users"]: msg += f"- `{u}`\n"
        btn = [[Button.inline("➕ Ekle", b"vip_add"), Button.inline("➖ Sil", b"vip_del")], [Button.inline("🔙", b"main")]]
        await event.edit(msg, buttons=btn)

    elif data == "vip_add":
        user_states[sender] = "VIP_ADD"
        await event.edit("✍️ **Eklenecek ID'yi yazın:**", buttons=[Button.inline("İptal", b"main")])

    elif data == "vip_del":
        user_states[sender] = "VIP_DEL"
        await event.edit("✍️ **Silinecek ID'yi yazın:**", buttons=[Button.inline("İptal", b"main")])

    # --- OTO YANIT ---
    elif data == "ar_menu":
        st = "AÇIK" if db.data["settings"]["auto_reply"] else "KAPALI"
        btn = [[Button.inline("Değiştir", b"toggle_ar"), Button.inline("Mesaj Düzenle", b"edit_ar")], [Button.inline("🔙", b"main")]]
        await event.edit(f"🤖 **Oto Yanıt: {st}**\n📜 Mesaj: `{db.data['settings']['reply_msg']}`", buttons=btn)

    elif data == "toggle_ar":
        db.data["settings"]["auto_reply"] = not db.data["settings"]["auto_reply"]
        db.save()
        await callback_handler(event)

    elif data == "edit_ar":
        user_states[sender] = "EDIT_AR"
        await event.edit("📝 **Yeni oto yanıt mesajını gönderin:**", buttons=[Button.inline("İptal", b"main")])

    # --- SPAM / RATE LIMIT ---
    elif data == "spam_menu":
        curr = db.data["settings"]["spam_delay"]
        btn = [
            [Button.inline("0 sn", b"s_0"), Button.inline("5 sn", b"s_5"), Button.inline("10 sn", b"s_10")],
            [Button.inline("🔙", b"main")]
        ]
        await event.edit(f"🛡️ **Gecikme Süresi:** {curr} saniye", buttons=btn)

    elif data.startswith("s_"):
        val = int(data.split("_")[1])
        db.data["settings"]["spam_delay"] = val
        db.save()
        await event.answer("Kaydedildi!", alert=True)
        await callback_handler(event)

    # --- YAYIN (BROADCAST) ---
    elif data == "bc_menu":
        user_states[sender] = "WAITING_BC_MSG"
        await event.edit("📨 **ADIM 1:** Gönderilecek mesajı (Yazı/Medya) buraya atın.", buttons=[Button.inline("İptal", b"main")])

    elif data.startswith("target_"):
        # target_groups_5 (groups hedefine 5 tekrar)
        parts = data.split("_")
        target = parts[1]
        
        user_states[f"{sender}_target"] = target
        user_states[sender] = "WAITING_REPEAT"
        
        btn = [
            [Button.inline("1 Kere", b"rep_1"), Button.inline("5 Kere", b"rep_5")],
            [Button.inline("10 Kere", b"rep_10"), Button.inline("Manuel", b"rep_manual")],
            [Button.inline("🔙", b"main")]
        ]
        await event.edit("🔄 **ADIM 3:** Mesaj kaç kere gönderilsin? (Döngü)", buttons=btn)

    elif data.startswith("rep_"):
        if "manual" in data:
            user_states[sender] = "WAITING_REPEAT_INPUT"
            await event.edit("🔢 **Tekrar sayısını rakamla yazın:**")
        else:
            cnt = int(data.split("_")[1])
            await start_broadcast_task(sender, cnt, event)

# --- MESAJ DİNLEYİCİ (INPUT HANDLER) ---
@bot.on(events.NewMessage())
async def input_handler(event):
    if event.text.startswith('/'): return
    sender = event.sender_id
    state = user_states.get(sender)
    
    if not state: return

    # HESAP EKLEME: TELEFON
    if state == "WAITING_PHONE":
        phone = event.text.strip().replace(" ", "")
        await event.respond("⏳ Kod isteniyor...")
        success, msg = await AccountManager.add_new_session(event, phone)
        if success:
            user_states[sender] = "WAITING_CODE"
            await event.respond("📩 **Telegram Kodunu Girin:**", buttons=[Button.inline("İptal", b"main")])
        else:
            await event.respond(f"❌ {msg}", buttons=[Button.inline("🔙", b"main")])
            user_states[sender] = None

    # HESAP EKLEME: KOD
    elif state == "WAITING_CODE":
        login_data = pending_logins.get(sender)
        if not login_data: return await event.respond("Zaman aşımı.")
        
        code = event.text.strip()
        client = login_data["client"]
        
        try:
            await client.sign_in(login_data["phone"], code, phone_code_hash=login_data["hash"])
            await finalize_login(sender, client)
        except errors.SessionPasswordNeededError:
            user_states[sender] = "WAITING_2FA"
            await event.respond("🔒 **2FA Şifresi Gerekli:**\nLütfen şifrenizi yazın:", buttons=[Button.inline("İptal", b"main")])
        except Exception as e:
            await event.respond(f"❌ Hata: {e}")

    # HESAP EKLEME: 2FA
    elif state == "WAITING_2FA":
        login_data = pending_logins.get(sender)
        client = login_data["client"]
        try:
            await client.sign_in(password=event.text)
            await finalize_login(sender, client)
        except Exception as e:
            await event.respond(f"❌ Şifre Hatalı: {e}")

    # OTO YANIT
    elif state == "EDIT_AR":
        db.data["settings"]["reply_msg"] = event.text
        db.save()
        await event.respond("✅ Kaydedildi.", buttons=[Button.inline("🔙", b"main")])
        user_states[sender] = None

    # VIP EKLE/SİL
    elif state == "VIP_ADD":
        try: db.add_vip(int(event.text)); await event.respond("✅ VIP Eklendi.")
        except: await event.respond("❌ Hata.")
        user_states[sender] = None
    elif state == "VIP_DEL":
        try: db.remove_vip(int(event.text)); await event.respond("🗑️ VIP Silindi.")
        except: await event.respond("❌ Hata.")
        user_states[sender] = None

    # YAYIN MESAJI
    elif state == "WAITING_BC_MSG":
        user_states[f"{sender}_mid"] = event.id
        btn = [
            [Button.inline("📢 Gruplar", b"target_groups"), Button.inline("👤 DM", b"target_dm")],
            [Button.inline("🌐 Herkes", b"target_all"), Button.inline("🔙 İptal", b"main")]
        ]
        typ = "Medya" if event.media else "Metin"
        await event.respond(f"✅ {typ} alındı. Kime gönderilsin?", buttons=btn)
        user_states[sender] = None

    # MANUEL TEKRAR SAYISI
    elif state == "WAITING_REPEAT_INPUT":
        try:
            cnt = int(event.text)
            await start_broadcast_task(sender, cnt, event)
        except:
            await event.respond("❌ Rakam girin.")

async def finalize_login(sender, client):
    """Giriş işlemini tamamlar ve listeye ekler."""
    me = await client.get_me()
    
    # Bot kontrolü
    if me.bot:
        await client.disconnect()
        # Dosyayı sil
        session_id = pending_logins[sender]["session_id"]
        try: os.remove(os.path.join(CONFIG["SESSION_DIR"], f"{session_id}.session"))
        except: pass
        await bot.send_message(sender, "❌ Bot hesapları eklenemez!")
        user_states[sender] = None
        return

    # Dosya ismini sabitle (ID ile)
    old_path = os.path.join(CONFIG["SESSION_DIR"], f"{pending_logins[sender]['session_id']}.session")
    new_path = os.path.join(CONFIG["SESSION_DIR"], f"acc_{me.id}.session")
    
    # Telethon'un dosyayı serbest bırakması için disconnect
    await client.disconnect()
    os.rename(old_path, new_path)
    
    # Yeniden bağlan
    final_client = TelegramClient(new_path.replace(".session", ""), CONFIG["API_ID"], CONFIG["API_HASH"])
    await final_client.connect()
    final_client.add_event_handler(global_autoreply_handler, events.NewMessage(incoming=True, func=lambda e: e.is_private))
    
    active_clients.append(final_client)
    
    db.data["accounts"][f"acc_{me.id}"] = {"id": me.id, "name": me.first_name, "phone": me.phone}
    db.save()
    
    await bot.send_message(sender, f"✅ **BAŞARILI!**\nHesap Eklendi: {me.first_name}", buttons=[Button.inline("Menü", b"main")])
    user_states[sender] = None
    del pending_logins[sender]

# -----------------------------------------------------------------------------
# 🚀 6. YAYIN MOTORU (MULTICAST)
# -----------------------------------------------------------------------------
async def start_broadcast_task(sender, repeat_count, event_obj):
    mid = user_states.get(f"{sender}_mid")
    target = user_states.get(f"{sender}_target")
    
    if not mid: return await event_obj.respond("Zaman aşımı.")
    
    await event_obj.respond(f"🚀 **SALDIRI BAŞLATILIYOR...**\n\n🎯 Hedef: {target}\n🔄 Tekrar: {repeat_count}\n🔗 Hesap: {len(active_clients)}")
    
    msg = await bot.get_messages(sender, ids=mid)
    asyncio.create_task(run_broadcast_engine(sender, msg, target, repeat_count))
    user_states[sender] = None

async def run_broadcast_engine(admin_id, message, ttype, repeat):
    delay = db.data["settings"]["spam_delay"]
    total = 0
    
    # Medya Hazırlığı
    file = await bot.download_media(message, "temp_bc") if message.media else None
    text = message.text or ""
    
    # Her hesap için asenkron görev oluştur
    tasks = []
    
    async def worker(client):
        nonlocal total
        sent_local = 0
        try:
            # Diyalogları al
            targets = []
            async for d in client.iter_dialogs():
                if ttype == "groups" and d.is_group: targets.append(d)
                elif ttype == "dm" and d.is_user and not d.entity.bot: targets.append(d)
                elif ttype == "all" and (d.is_group or d.is_user): targets.append(d)
            
            # Döngü
            for _ in range(repeat):
                for t in targets:
                    try:
                        if file: await client.send_file(t.id, file, caption=text)
                        else: await client.send_message(t.id, text)
                        sent_local += 1
                        if delay: await asyncio.sleep(delay)
                    except errors.FloodWaitError as e:
                        await asyncio.sleep(e.seconds)
                    except: pass
        except: pass
        return sent_local

    for c in active_clients:
        tasks.append(worker(c))
    
    results = await asyncio.gather(*tasks)
    total = sum(results)
    
    if file: os.remove(file)
    db.data["stats"]["total_sent"] += total
    db.save()
    
    await bot.send_message(admin_id, f"🏁 **GÖREV TAMAMLANDI**\n\n✅ Toplam Gönderilen: {total}")

# -----------------------------------------------------------------------------
# 🤖 7. GLOBAL OTO YANIT
# -----------------------------------------------------------------------------
async def global_autoreply_handler(event):
    if not db.data["settings"]["auto_reply"]: return
    try:
        sender = await event.get_sender()
        me = await event.client.get_me()
        
        # Kendine, bota veya servis mesajına yanıt verme
        if sender.id == me.id or sender.bot or sender.id == 777000: return
        
        await event.reply(db.data["settings"]["reply_msg"])
    except: pass

# -----------------------------------------------------------------------------
# 🏁 8. BAŞLATICI
# -----------------------------------------------------------------------------
async def main():
    Log.info("Sistem başlatılıyor...")
    
    # 1. Kayıtlı Hesapları Yükle
    await AccountManager.load_all_sessions()
    
    # 2. Controller Botu Başlat
    await bot.start(bot_token=CONFIG["BOT_TOKEN"])
    me = await bot.get_me()
    
    Log.success(f"Controller Bot Aktif: @{me.username}")
    print(f"\n{Fore.GREEN}✅ SİSTEM HAZIR! Telegram'a gidip @{me.username} botuna '/start' yazın.{Style.RESET_ALL}\n")
    
    await bot.run_until_disconnected()

if __name__ == "__main__":
    try:
        loop = asyncio.get_event_loop()
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        print("\nÇıkış yapıldı.")