import asyncio
import logging
import random
import time
import re
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ContextTypes
)
from telegram.constants import ParseMode, ChatMemberStatus
import aiohttp

# ============ AYARLAR ============
BOT_TOKEN = "8805611364:AAGrJX1rPCt6m2GpF8VXuMNLZG9ADsi42KA" 
ADMIN_ID = 8913966694

CHANNEL_ID = -1003947388912
CHANNEL_LINK = "https://t.me/+3A7s7kVfaoMxYjM0"
CHANNEL_NAME = "Vantorium Team #krallik"

GROUP_ID = -1004443368027
GROUP_LINK = "https://t.me/vantoriumchat"
GROUP_NAME = "Vantorium Team #krallik Sohbet"

NUMBERS_API = "https://numberpanel.tech/api/lifetime"
SMS_API = "http://194.238.28.236:8000/container"
PROXY_LIST_URL = "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt"

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
log = logging.getLogger("otpbot")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://numberpanel.tech/",
    "Origin": "https://numberpanel.tech"
}

# ============ STATE ============
used_numbers = set()      
user_sessions = {}        
working_proxies = []

# ============ ZORUNLULUK ============
async def check_membership(bot, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(CHANNEL_ID, user_id)
        if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
            return False
    except Exception as e:
        log.warning(f"Kanal kontrol hatası: {e}")
    return True

def join_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"📣 {CHANNEL_NAME} (Zorunlu)", url=CHANNEL_LINK)],
        [InlineKeyboardButton(f"💬 {GROUP_NAME} (İsteksiz)", url=GROUP_LINK)],
        [InlineKeyboardButton(f"🔄 Kontrol Et", callback_data="check_join")],
    ])

# ============ PROXY YÖNETİMİ ============
async def load_proxies():
    global working_proxies
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(PROXY_LIST_URL, timeout=5) as resp:
                if resp.status == 200:
                    text = await resp.text()
                    proxies = [f"http://{line.strip()}" for line in text.splitlines() if line.strip()]
                    working_proxies = random.sample(proxies, min(len(proxies), 200))
                    log.info(f"{len(working_proxies)} adet proxy yüklendi.")
    except Exception as e:
        log.error(f"Proxy listesi yüklenemedi: {e}")

async def fetch_numbers_with_proxy():
    global working_proxies
    if not working_proxies:
        await load_proxies()
    
    for proxy in working_proxies:
        try:
            # Timeout süresini 3 saniyeye düşürdük, hızlıca geçsin
            async with aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=3)) as session:
                async with session.get(NUMBERS_API, proxy=proxy) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        items = data if isinstance(data, list) else data.get("data", []) or data.get("numbers", [])
                        
                        parsed = []
                        for it in items:
                            # JSON Yapısını tamamen çözdük, sadece numarayı ve ülkeyi alıyoruz
                            if isinstance(it, dict):
                                num = it.get("number") or it.get("phone") or it.get("msisdn")
                                country = it.get("country") or "Bilinmiyor"
                                if num:
                                    parsed.append({"number": str(num), "country": str(country)})
                            elif isinstance(it, str):
                                # Eğer direkt string listesi gelirse
                                parsed.append({"number": str(it), "country": "Bilinmiyor"})
                                
                        if parsed:
                            log.info(f"Başarılı proxy: {proxy}")
                            return parsed
        except Exception:
            continue 
    return []

# ============ MENÜ ============
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not await check_membership(ctx.bot, user.id):
        await update.message.reply_text(
            f"Selam {user.first_name}! 👋\n\n"
            f"Sistemi kullanabilmen için önce aşağıdaki kanala katılman lazım. "
            f"Grup tamamen isteğine bağlı, istersen katılabilirsin.\n\n"
            f"📌 Katıldıktan sonra 'Kontrol Et' butonuna basman yeterli.",
            parse_mode=ParseMode.HTML,
            reply_markup=join_keyboard(),
        )
        return
    await main_menu(update, ctx)

async def main_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (
        f"Merhaba! Sisteme hoş geldin. 🚀\n\n"
        f"Sanırım SMS koduna ihtiyacın var. Sana özel, sadece senin kullanabileceğin bir numara ayarlayabilirim. "
        f"Numarayı aldıktan sonra o numaraya gelen SMS anında buraya düşecek.\n\n"
        f"👇 Aşağıdan ne yapmak istediğini seç:"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"📞 Numara Al", callback_data="get_number")],
        [InlineKeyboardButton(f"👤 Hesabım", callback_data="my_account"), InlineKeyboardButton(f"❓ Yardım", callback_data="help")],
    ])
    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

# ============ NUMARA VER ============
async def give_number(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    user_id = q.from_user.id
    if not await check_membership(ctx.bot, user_id):
        await q.edit_message_text(
            f"⚠️ Önce kanala katılman gerekiyor. Katıldıktan sonra tekrar dener misin?",
            parse_mode=ParseMode.HTML,
            reply_markup=join_keyboard(),
        )
        return

    await q.edit_message_text(f"⏳ Hemen senin için uygun numaraları ayarlıyorum, bir saniye...", parse_mode=ParseMode.HTML)

    numbers = await fetch_numbers_with_proxy()
    
    if not numbers:
        await q.edit_message_text(
            f"😔 Şu an sistemde geçici bir yoğunluk var, numara çekemedim. Lütfen biraz sonra tekrar dene.",
            parse_mode=ParseMode.HTML,
        )
        return

    available_numbers = [n for n in numbers if n["number"] not in used_numbers]
    
    if not available_numbers:
        await q.edit_message_text(
            f"😔 Havuzda tüm numaralar tükenmiş. Biraz sonra tekrar dener misin?",
            parse_mode=ParseMode.HTML,
        )
        return

    selected_numbers = random.sample(available_numbers, min(3, len(available_numbers)))
    
    for n in selected_numbers:
        used_numbers.add(n["number"])
    
    # ESKİ SMS'LERİ TEMİZLEME KISMI: Numara atandığı an o numaradaki eski mesajları çekip "görüldü" olarak işaretliyoruz.
    # Böylece eski kodları göndermeyecek.
    for n in selected_numbers:
        old_msgs = await fetch_sms(n["number"])
        seen_set = set(str(m) for m in old_msgs)
        n["last_seen"] = seen_set # Her numaranın kendi geçmişini session'a kaydediyoruz

    user_sessions[user_id] = {
        "numbers": selected_numbers,
        "started": time.time(),
    }

    lines = []
    for n in selected_numbers:
        num_str = n['number']
        if num_str.startswith("+"):
            num_str = num_str[1:] # + işaretini kaldır
            
        country = n.get("country", "Bilinmiyor").capitalize()
        line = f"📞 Ülke: <b>{country}</b> | Numara: <span class='tg-spoiler'><code>{num_str}</code></span>"
        lines.append(line)
    
    numbers_text = "\n".join(lines)

    text = (
        f"✅ Tamamdır, numaralarını ayarladım!\n\n"
        f"{numbers_text}\n\n"
        f"⏱ Bu numaralar 10 dakika boyunca senin. Sadece <b>yeni gelen</b> SMS'ler anında buraya düşecek.\n"
        f"💬 Şimdi git bu numaralara SMS at, ben burada bekliyorum."
    )
    
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🔄 SMS Kontrol", callback_data="check_sms")],
        [InlineKeyboardButton(f"⬅ Menü", callback_data="back_menu")],
    ])
    await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

    # Her numara için arka plan dinleyicisi başlat
    for n in selected_numbers:
        asyncio.create_task(watch_sms(ctx.bot, user_id, n["number"], n["last_seen"]))

async def watch_sms(bot, user_id: int, number: str, initial_seen: set):
    seen = initial_seen.copy()
    deadline = time.time() + 600
    while time.time() < deadline:
        await asyncio.sleep(3) # 3 saniyede bir kontrol et (daha hızlı)
        msgs = await fetch_sms(number)
        for m in msgs:
            key = str(m)
            if key in seen:
                continue
            seen.add(key)
            code = extract_code(m.get("text") if isinstance(m, dict) else m) or \
                   extract_code(m.get("message") if isinstance(m, dict) else "") or \
                   extract_code(str(m))
            if not code:
                continue
            try:
                await bot.send_message(
                    user_id,
                    f"🎉 Kanka SMS düştü!\n\n"
                    f"📞 Numara: <code>{number}</code>\n"
                    f"🔑 Gelen Kod: <code>{code}</code>\n\n"
                    f"⚡ Hemen kullan, süresi var!",
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                log.warning(f"push err: {e}")

async def check_sms(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer(f"🔄 Hemen kontrol ediyorum...", show_alert=False)
    user_id = q.from_user.id
    sess = user_sessions.get(user_id)
    if not sess:
        await q.edit_message_text(
            f"❗ Önce bir numara alman gerekiyor.",
            parse_mode=ParseMode.HTML,
        )
        return
    
    lines = [f"📩 <b>Gelen mesajlar:</b>\n"]
    found_any = False
    
    for n in sess["numbers"]:
        number = n["number"]
        initial_seen = n["last_seen"]
        msgs = await fetch_sms(number)
        
        for m in msgs:
            key = str(m)
            if key in initial_seen:
                continue # Eski mesajları atla
            
            found_any = True
            code = extract_code(m.get("text") if isinstance(m, dict) else m) or \
                   extract_code(m.get("message") if isinstance(m, dict) else "") or \
                   extract_code(str(m))
            
            lines.append(f"📞 {number} -> Kod: <code>{code if code else m}</code>")
            initial_seen.add(key) # Aynı mesajı tekrar gösterme
    
    if not found_any:
        await q.answer(f"😔 Henüz yeni bir SMS gelmemiş. Biraz bekle, gelince hemen haber vereceğim.", show_alert=True)
        return
        
    await q.edit_message_text(
        "\n".join(lines),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(f"⬅ Menü", callback_data="back_menu")]]),
    )

# ============ HESAP / YARDIM ============
async def my_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    sess = user_sessions.get(q.from_user.id)
    if sess:
        kalan = int(600 - (time.time() - sess["started"]))
        kalan = max(0, kalan)
        nums = "\n".join([f"<code>{n['number']}</code> ({n.get('country', 'Bilinmiyor')})" for n in sess["numbers"]])
        body = (
            f"👤 <b>Hesap Durumun</b>\n\n"
            f"📞 Aktif Numaraların:\n{nums}\n\n"
            f"⏳ Kalan Süre: <b>{kalan} saniye</b>"
        )
    else:
        body = f"👤 <b>Hesap Durumun</b>\n\n❗ Şu an aktif bir numaran yok."
    await q.edit_message_text(
        body, parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(f"⬅ Menü", callback_data="back_menu")]]),
    )

async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q:
        await q.answer()
        target = q
    else:
        target = update.message
    text = (
        f"❓ <b>Nasıl Kullanılır?</b>\n\n"
        f"1️⃣ <b>Numara Al</b> butonuna tıkla.\n"
        f"2️⃣ Sana özel 3 adet numara vereceğim.\n"
        f"3️⃣ O numaralara SMS atıldığında, gelen kod otomatik olarak buraya düşecek.\n"
        f"4️⃣ Kodu kullan ve işini hallet.\n\n"
        f"⚠️ Unutma, her numara sadece 1 kişiye verilir. Aynı numara tekrar kullanılmaz.\n"
        f"💬 Bir sorun olursa buradan destek alabilirsin: {GROUP_LINK}"
    )
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"⬅ Menü", callback_data="back_menu")]])
    if q:
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

async def back_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await main_menu(update, ctx)

async def check_join(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if await check_membership(ctx.bot, q.from_user.id):
        await q.answer(f"✅ Teşekkürler, işlem tamam!", show_alert=True)
        await main_menu(update, ctx)
    else:
        await q.answer(f"❌ Görünüşe göre hâlâ kanala katılmamışsın.", show_alert=True)

# ============ ADMIN ============
async def admin_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(
        f"📊 <b>İstatistikler</b>\n\n"
        f"✅ Verilen Numara: <b>{len(used_numbers)}</b>\n"
        f"👥 Aktif Oturum: <b>{len(user_sessions)}</b>",
        parse_mode=ParseMode.HTML,
    )

# ============ MAIN ============
def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("stats", admin_stats))
    app.add_handler(CallbackQueryHandler(give_number, pattern="^get_number$"))
    app.add_handler(CallbackQueryHandler(check_sms, pattern="^check_sms$"))
    app.add_handler(CallbackQueryHandler(my_account, pattern="^my_account$"))
    app.add_handler(CallbackQueryHandler(help_cmd, pattern="^help$"))
    app.add_handler(CallbackQueryHandler(back_menu, pattern="^back_menu$"))
    app.add_handler(CallbackQueryHandler(check_join, pattern="^check_join$"))

    log.info("Bot başlıyor...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
