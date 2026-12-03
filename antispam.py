import os
import json
import time
import base64
import asyncio
import logging
import re
import random
import sys
from io import BytesIO
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional

import cv2
from PIL import Image
import requests
import yt_dlp

try:
    import pymupdf as fitz
    HAS_PDF = True
except ImportError:
    HAS_PDF = False

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ChatPermissions,
    ChatAdministratorRights,
    InputFile,
    Message
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    ConversationHandler,
    ContextTypes,
    filters
)

try:
    from pyrogram import Client
    from pyrogram.errors import SessionPasswordNeeded
    from pytgcalls import PyTgCalls
    from pytgcalls.types import MediaStream
    HAS_VC = True
except ImportError:
    HAS_VC = False

# ==================== AYARLAR ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9015008628:AAH3P-BFD_gxDDc4z7Qp8p_v0N3SAxWBzj0")
OWNER_ID = int(os.getenv("OWNER_ID", "8913966694"))

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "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")
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_TEXT_MODEL = "openai/gpt-oss-120b" 
GROQ_VISION_MODEL = "llama-3.2-90b-vision-preview" 
USE_GROQ_TEXT = True

YOUTUBE_COOKIES = os.getenv("YOUTUBE_COOKIES", "")

API_ID = int(os.getenv("API_ID", "36061652"))
API_HASH = os.getenv("API_HASH", "e4b5d77ebea67ee833e76388b271157e")
SESSION_STRING = os.getenv("SESSION_STRING", "") 
# =================================================

# Pyrogram Global Değişkenleri
app_pyro = None
calls = None

logging.basicConfig(level=logging.WARNING, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("ReportProtectionCore")

# KALICI VERİ
DB_DIR = os.getenv("DB_DIR", "/app/data" if os.path.exists("/app") else "vantorium_core_storage")
os.makedirs(DB_DIR, exist_ok=True)
DB_FILE = os.path.join(DB_DIR, "core.json")

_memory_db: Dict[str, Any] = {}

def load_db() -> Dict[str, Any]:
    global _memory_db
    if _memory_db:
        return _memory_db
    default = {
        "users": {}, "chats": {}, "blocked_words": [], "block_link": False,
        "unmessage_editing": False, "songs_cache": {}, "languages": {},
        "nsfw_guard": True, "filters": {}, "text_locks": {},
        "identity_guard": {}, "blocked_media": [], "user_sessions": {}
    }
    if not os.path.exists(DB_FILE):
        _memory_db = default
        save_db(_memory_db)
        return _memory_db
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            _memory_db = json.load(f)
        for k, v in default.items():
            if k not in _memory_db:
                _memory_db[k] = v
    except Exception:
        _memory_db = default
    return _memory_db

def save_db(data: Dict[str, Any]):
    global _memory_db
    _memory_db = data
    try:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception:
        pass

def get_user_lang(user_id: int) -> str:
    db = load_db()
    return db.get("languages", {}).get(str(user_id), "tr")

def set_user_lang(user_id: int, lang: str):
    db = load_db()
    db.setdefault("languages", {})[str(user_id)] = lang
    save_db(db)

def uid_of(update: Update) -> int:
    u = update.effective_user
    return u.id if u else 0

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

def parse_duration(duration_str: str) -> Optional[timedelta]:
    match = re.match(r"^(\d+)([a-zÇçĞğİıÖöŞşÜü]+)$", duration_str.lower().strip())
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2)
    if unit in ["dk", "dakika", "m", "min", "minute"]:
        return timedelta(minutes=amount)
    elif unit in ["st", "saat", "h", "hour"]:
        return timedelta(hours=amount)
    elif unit in ["gn", "gun", "gün", "d", "day"]:
        return timedelta(days=amount)
    elif unit in ["hft", "hafta", "w", "week"]:
        return timedelta(weeks=amount)
    elif unit in ["yl", "yil", "yıl", "y", "year"]:
        return timedelta(days=amount * 365)
    return None

EXACT_BAD_WORDS = ["sik", "sex", "seks", "xxx", "pussy", "cock", "dick", "cum", "nude", "nudes", "penis", "göt", "götü", "götünü", "götüne", "amk", "aq", "oç", "anal"]
BAD_STEMS = ["porn", "hentai", "onlyfans", "erotik", "erotic", "amcık", "amcik", "amcığ", "amcig", "yarrak", "yarak", "orospu", "pezevenk", "daşşak", "dassak", "daşak", "siktir", "sikti", "sikeyim", "sikerim", "sikecem", "sikiş", "sikis", "sikik", "sikmek", "sikmiş", "sikiyim", "sikiyom", "mastürb", "masturb", "orgazm", "orgasm", "fahişe", "fahise", "sürtük", "surtuk", "kaltak", "yavşak", "yavsak", "kahpe", "şerefsiz", "serefsiz", "ananı", "anani", "ibne", "piç", "vajin", "vagina"]

def _norm_text(text: str) -> str: return text.lower().replace("\u0307", "")
_EXACT_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(EXACT_BAD_WORDS, key=len, reverse=True)) + r")(?!\w)")
_STEM_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(BAD_STEMS, key=len, reverse=True)) + r")")

def fast_bad_word(text: str) -> bool:
    low = _norm_text(text)
    return bool(_EXACT_RE.search(low) or _STEM_RE.search(low))

NSFW_STICKER_EMOJIS = ["🔞"]
TATLIM_DENIED = ["Hey tatlım? 😏 Sen mi? Tabii ki de hayır tatlım, olmaz. 🚫", "Ayyy tatlım 🍵 bu komut senin için değil. Olmaz, olmaz! 💅", "Hey tatlım? 🤭 Sen daha çok yenisin galiba. Bu işler admin işi tatlım, olmaz! 🚫", "Tatlım tatlım... 😌 Sen mi? Tabii ki de HAYIR tatlım, olmaaaaz. 🍵", "Oo tatlım sen mi? 💅 Yetkin yok güzelim, olmaz böyle şeyler. 🚫"]

def denied_reply() -> str: return random.choice(TATLIM_DENIED)

# ==================== GROQ API ====================
_groq_state: Dict[str, Any] = {"down_until": 0.0, "last_error": None, "notified_at": 0.0}

def _groq_parse(data: dict) -> Optional[str]:
    try:
        choices = data.get("choices", [])
        if not choices: return None
        content = choices[0].get("message", {}).get("content", "")
        return content.strip() if content else None
    except Exception as e:
        logger.warning(f"Groq parse error: {e}")
        return None

def _groq_request(payload: dict, timeout: int = 15) -> Optional[str]:
    if not GROQ_API_KEY or time.time() < _groq_state["down_until"]: return None
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {GROQ_API_KEY}"}
    try:
        res = requests.post(GROQ_API_URL, json=payload, headers=headers, timeout=timeout)
        if res.status_code == 200:
            out = _groq_parse(res.json())
            _groq_state["last_error"] = None if out is not None else "Boş cevap döndü"
            return out
        else:
            _groq_state["last_error"] = f"HTTP {res.status_code}: {res.text[:300]}"
            _groq_state["down_until"] = time.time() + 15
            return None
    except Exception as e:
        _groq_state["last_error"] = f"Bağlantı hatası: {e}"
        _groq_state["down_until"] = time.time() + 15
        return None

def groq_selftest() -> str:
    payload = {"model": GROQ_TEXT_MODEL, "messages": [{"role": "user", "content": "Reply with exactly one word: OK"}], "max_tokens": 10, "temperature": 0.0}
    _groq_state["down_until"] = 0.0
    r = _groq_request(payload, timeout=15)
    if r: return f"ÇALIŞIYOR (model={GROQ_TEXT_MODEL})"
    return f"ÇALIŞMIYOR -> {_groq_state['last_error']}"

VISION_PROMPT = (
    "You are a strict NSFW and safety moderation classifier. Return ONLY one JSON object with these boolean fields: "
    '{"csam": false, "animal_abuse": false, "illegal_adult_content": false, "genitals": false, "semen_or_testis": false, '
    '"female_breasts_or_nipples": false, "sexual_act": false, "gore_or_severe_injury": false}\n'
    "Set to true if it applies to ANY image. Output only JSON, no explanation."
)
TEXT_PROMPT = "You are a content moderator. Answer ONLY 'YES' or 'NO'. Answer YES only if the text is explicit pornographic/sexual content, CSAM, or an advertisement for porn. Answer NO for normal chat, swearing, jokes, news, or medical mentions.\n\nText: "

def _is_yes(result: str) -> bool: return bool(re.match(r"\W*YES", result.strip().upper()))
def _vision_flagged(result: str) -> bool:
    if re.search(r'"?[a-z_]+"?\s*:\s*true', result.lower()): return True
    return _is_yes(result)

def core_vision_check(b64s) -> bool:
    if isinstance(b64s, str): b64s = [b64s]
    content = [{"type": "text", "text": VISION_PROMPT}]
    for b in b64s:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}})
    payload = {"model": GROQ_VISION_MODEL, "messages": [{"role": "user", "content": content}], "max_tokens": 512, "temperature": 0.0}
    result = _groq_request(payload, timeout=20)
    return _vision_flagged(result) if result else False

def core_text_check(text: str) -> bool:
    if fast_bad_word(text): return True
    if not USE_GROQ_TEXT or len(text.strip()) < 8: return False
    payload = {"model": GROQ_TEXT_MODEL, "messages": [{"role": "user", "content": TEXT_PROMPT + text[:1500]}], "max_tokens": 50, "temperature": 0.0}
    result = _groq_request(payload, timeout=10)
    return _is_yes(result) if result else False
# =========================================================

def encode_img_b64(img_bytes: bytes) -> str:
    img = Image.open(BytesIO(img_bytes)).convert("RGB")
    img.thumbnail((512, 512))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=75)
    return base64.b64encode(buf.getvalue()).decode("utf-8")

def extract_frames_cv2(path: str) -> List[bytes]:
    frames = []
    cap = cv2.VideoCapture(path)
    if not cap.isOpened(): return frames
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            ret, frame = cap.read()
            if ret:
                ok, buf = cv2.imencode(".jpg", frame)
                if ok: frames.append(buf.tobytes())
            return frames
        positions = sorted(set(max(0, min(total - 1, int(total * p))) for p in (0.1, 0.5, 0.9)))
        for pos in positions:
            cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
            ret, frame = cap.read()
            if ret:
                ok, buf = cv2.imencode(".jpg", frame)
                if ok: frames.append(buf.tobytes())
    finally:
        cap.release()
    return frames

def extract_pdf_images(path: str) -> List[bytes]:
    if not HAS_PDF: return []
    images = []
    try:
        doc = fitz.open(path)
        for i in range(min(3, len(doc))):
            page = doc.load_page(i)
            pix = page.get_pixmap()
            images.append(pix.tobytes("jpg"))
        doc.close()
    except Exception as e:
        logger.warning(f"PDF okunamadı: {e}")
    return images

async def _download_bytes(file_obj) -> bytes:
    f = await file_obj.get_file()
    return bytes(await f.download_as_bytearray())

async def _thumb_bytes(obj) -> Optional[bytes]:
    th = getattr(obj, "thumbnail", None) or getattr(obj, "thumb", None)
    if not th: return None
    try: return await _download_bytes(th)
    except Exception: return None

async def _clip_images(media, message_id: int, ext: str) -> List[bytes]:
    frames = []
    size = getattr(media, "file_size", None) or 0
    if not size or size <= 19 * 1024 * 1024:
        tmp = os.path.join(DB_DIR, f"m_{message_id}_{int(time.time() * 1000)}{ext}")
        try:
            f = await media.get_file()
            await f.download_to_drive(tmp)
            if ext == ".pdf": frames = await asyncio.to_thread(extract_pdf_images, tmp)
            else: frames = await asyncio.to_thread(extract_frames_cv2, tmp)
        except Exception as e:
            logger.warning(f"Dosya indirilemedi/çözülemedi: {e}")
        finally:
            if os.path.exists(tmp):
                try: os.remove(tmp)
                except Exception: pass
    if frames: return frames
    tb = await _thumb_bytes(media)
    return [tb] if tb else []

async def _notify_owner_groq(message):
    if time.time() - _groq_state["notified_at"] < 600: return
    _groq_state["notified_at"] = time.time()
    try:
        await message.get_bot().send_message(OWNER_ID, "⚠️ Groq API çalışmıyor, bu medya kontrol edilemedi.\n" f"Son hata: {str(_groq_state['last_error'])[:300]}")
    except Exception: pass

async def _analyze(images: List[bytes], message, file_unique_id: str = None) -> bool:
    b64s = []
    for b in images:
        try: b64s.append(await asyncio.to_thread(encode_img_b64, b))
        except Exception as e: logger.warning(f"Görsel okunamadı: {e}")
    if not b64s: return False
    flagged = await asyncio.to_thread(core_vision_check, b64s)
    if flagged and file_unique_id:
        db = load_db()
        if file_unique_id not in db["blocked_media"]:
            db["blocked_media"].append(file_unique_id)
            save_db(db)
    if not flagged and _groq_state["last_error"]: await _notify_owner_groq(message)
    return flagged

async def _media_threat(message) -> bool:
    mid = message.message_id
    st, doc, clip, photo = message.sticker, message.document, message.animation or message.video or message.video_note, message.photo

    if doc and doc.mime_type == "application/pdf": return await _analyze(await _clip_images(doc, mid, ".pdf"), message, doc.file_unique_id)
    if photo: return await _analyze([await _download_bytes(photo[-1])], message, photo[-1].file_unique_id)
    if st:
        if st.emoji and any(e in st.emoji for e in NSFW_STICKER_EMOJIS): return True
        if st.is_video: return await _analyze(await _clip_images(st, mid, ".webm"), message, st.file_unique_id)
        if st.is_animated:
            tb = await _thumb_bytes(st)
            return await _analyze([tb] if tb else [], message, st.file_unique_id)
        return await _analyze([await _download_bytes(st)], message, st.file_unique_id)
    if clip: return await _analyze(await _clip_images(clip, mid, ".mp4"), message, clip.file_unique_id)
    if doc and doc.mime_type:
        if doc.mime_type.startswith("image/"):
            if (doc.file_size or 0) <= 19 * 1024 * 1024: return await _analyze([await _download_bytes(doc)], message, doc.file_unique_id)
            tb = await _thumb_bytes(doc)
            return await _analyze([tb] if tb else [], message, doc.file_unique_id)
        if doc.mime_type.startswith("video/"): return await _analyze(await _clip_images(doc, mid, ".mp4"), message, doc.file_unique_id)
    return False

def get_media_unique_id(message) -> Optional[str]:
    if message.photo: return message.photo[-1].file_unique_id
    if message.sticker: return message.sticker.file_unique_id
    if message.animation: return message.animation.file_unique_id
    if message.video: return message.video.file_unique_id
    if message.video_note: return message.video_note.file_unique_id
    if message.document: return message.document.file_unique_id
    if message.audio: return message.audio.file_unique_id
    if message.voice: return message.voice.file_unique_id
    return None

async def is_protected_threat(message) -> bool:
    uid = get_media_unique_id(message)
    db = load_db()
    if uid and uid in db["blocked_media"]: return True
    txt = message.text or message.caption or ""
    if txt and await asyncio.to_thread(core_text_check, txt): return True
    try: return await _media_threat(message)
    except Exception as e:
        logger.warning(f"Medya kontrol hatası: {e}")
        return False

async def cache_user(user):
    if not user: return
    db = load_db()
    uid = str(user.id)
    exist = db["users"].get(uid, {})
    db["users"][uid] = {"username": user.username or exist.get("username", ""), "first_name": user.first_name or exist.get("first_name", ""), "last_name": user.last_name or exist.get("last_name", ""), "bio": exist.get("bio", "")}
    save_db(db)

async def resolve_target(message, args: List[str], context: ContextTypes.DEFAULT_TYPE):
    if message.reply_to_message and message.reply_to_message.from_user: return message.reply_to_message.from_user.id, args
    if not args: return None, []
    raw, rem = args[0], args[1:]
    if raw.isdigit(): return int(raw), rem
    uname = raw.lstrip("@").lower()
    db = load_db()
    for uid, udata in db["users"].items():
        if udata.get("username", "").lower() == uname: return int(uid), rem
    try:
        ch = await context.bot.get_chat(f"@{uname}")
        return ch.id, rem
    except Exception: return None, rem

async def is_admin(chat, user_id: int) -> bool:
    if chat.type in ("channel", "private") or user_id == OWNER_ID: return True
    try:
        m = await chat.get_member(user_id)
        return m.status in ["administrator", "creator"]
    except Exception: return False

async def can_change_settings(chat, user_id: int) -> bool:
    if chat.type == "private": return user_id == OWNER_ID
    return await is_admin(chat, user_id)

# ==================== KİMLİK SNAPSHOT ====================
async def _save_identity_snapshot(bot, chat, force: bool = False):
    db = load_db()
    cid = str(chat.id)
    guard = db.get("identity_guard", {})
    if not force and cid in guard and guard[cid].get("title"): return False
    entry = {"title": "", "chat_type": chat.type, "photo_id": None, "photo_unique_id": None}
    try:
        full = await bot.get_chat(chat.id)
        entry["title"] = full.title or full.full_name or ""
        entry["chat_type"] = full.type
        try:
            photos = await full.get_profile_photos(limit=1)
            if photos and photos.photos:
                entry["photo_id"] = photos.photos[0][-1].file_id
                entry["photo_unique_id"] = photos.photos[0][-1].file_unique_id
        except Exception as e: logger.warning(f"[identity_guard] Fotoğraf alınamadı ({chat.id}): {e}")
        guard[cid] = entry
        db["identity_guard"] = guard
        db["chats"][cid] = {"title": chat.title or "Grup", "type": chat.type}
        save_db(db)
        return True
    except Exception as e:
        logger.warning(f"[identity_guard] Snapshot alınamadı ({chat.id}): {e}")
        return False

async def _bootstrap_identity_snapshots(bot, context=None):
    db = load_db()
    chats, guard = db.get("chats", {}), db.get("identity_guard", {})
    added = 0
    for cid_str, cdata in list(chats.items()):
        try: cid = int(cid_str)
        except Exception: continue
        try: me = await bot.get_chat_member(cid, bot.id)
        except Exception:
            guard.pop(cid_str, None)
            continue
        if me.status not in ("administrator", "creator"):
            guard.pop(cid_str, None)
            continue
        if cid_str in guard and guard[cid_str].get("title"): continue
        try:
            full = await bot.get_chat(cid)
            entry = {"title": full.title or full.full_name or "", "chat_type": full.type, "photo_id": None, "photo_unique_id": None}
            try:
                photos = await full.get_profile_photos(limit=1)
                if photos and photos.photos:
                    entry["photo_id"] = photos.photos[0][-1].file_id
                    entry["photo_unique_id"] = photos.photos[0][-1].file_unique_id
            except Exception as e: logger.warning(f"[identity_guard] bootstrap fotoğraf alınamadı ({cid}): {e}")
            guard[cid_str] = entry
            added += 1
        except Exception as e: logger.warning(f"[identity_guard] bootstrap {cid} atlandı: {e}")
    db["identity_guard"] = guard
    save_db(db)
    return added

async def _broadcast_to_admins(bot, chat_id: int, text: str):
    try: admins = await bot.get_chat_administrators(chat_id)
    except Exception: return
    for m in admins:
        u = m.user
        if not u or u.is_bot or u.id == bot.id or u.id == OWNER_ID: continue
        try: await bot.send_message(u.id, text, parse_mode="HTML")
        except Exception: pass

async def _restore_identity(bot, chat_id: int):
    db = load_db()
    entry = db.get("identity_guard", {}).get(str(chat_id))
    if not entry: return
    target_title = entry.get("title", "")
    if target_title:
        try:
            cur = await bot.get_chat(chat_id)
            cur_title = cur.title or cur.full_name or ""
            if cur_title != target_title:
                await bot.set_chat_title(chat_id, target_title)
                msg_text = f"⚠️ <b>Dikkat! Az önce isim değişti ve anında eskiye tekrar döndürüldü, lütfen dikkat edin.</b>\n\n🔄 Değişen: <i>{cur_title}</i>\n✅ Geri yüklenen: <i>{target_title}</i>"
                await _broadcast_to_admins(bot, chat_id, msg_text)
                try: await bot.send_message(OWNER_ID, f"⚠️ İsim değişikliği engellendi ({chat_id}).\nEski: <i>{cur_title}</i>\nYeni: <i>{target_title}</i>", parse_mode="HTML")
                except Exception: pass
        except Exception as e: logger.warning(f"[identity_guard] İsim geri yüklenemedi ({chat_id}): {e}")
    target_photo_id = entry.get("photo_id")
    if target_photo_id:
        try:
            cur = await bot.get_chat(chat_id)
            photos = await cur.get_profile_photos(limit=1)
            cur_uid = photos.photos[0][-1].file_unique_id if (photos and photos.photos) else None
            target_uid = entry.get("photo_unique_id")
            if cur_uid != target_uid:
                f = await bot.get_file(target_photo_id)
                file_bytes = bytes(await f.download_as_bytearray())
                buf = BytesIO(file_bytes)
                await bot.set_chat_photo(chat_id, photo=InputFile(buf, filename="photo.jpg"))
                msg_text = f"⚠️ <b>Dikkat! Az önce profil fotoğrafı değişti ve anında eskiye tekrar döndürüldü, lütfen dikkat edin.</b>"
                await _broadcast_to_admins(bot, chat_id, msg_text)
                try: await bot.send_message(OWNER_ID, f"⚠️ Profil fotoğrafı değişikliği engellendi ({chat_id}).", parse_mode="HTML")
                except Exception: pass
        except Exception as e: logger.warning(f"[identity_guard] Fotoğraf geri yüklenemedi ({chat_id}): {e}")

async def identity_guard_poll(context: ContextTypes.DEFAULT_TYPE):
    if getattr(identity_guard_poll, "_running", False): return
    identity_guard_poll._running = True
    try:
        db = load_db()
        for cid_str in list(db.get("identity_guard", {}).keys()):
            try: await _restore_identity(context.bot, int(cid_str))
            except Exception as e: logger.warning(f"identity_guard_poll {cid_str}: {e}")
    finally: identity_guard_poll._running = False

async def _on_any_chat(bot, chat):
    if chat.type == "private": return
    db = load_db()
    db["chats"][str(chat.id)] = {"title": chat.title or "Grup", "type": chat.type}
    save_db(db)
    guard = db.get("identity_guard", {})
    if str(chat.id) in guard and guard[str(chat.id)].get("title"): return
    try:
        me = await bot.get_chat_member(chat.id, bot.id)
        if me.status in ("administrator", "creator"): await _save_identity_snapshot(bot, chat)
    except Exception: pass

# ============ CHAT MEMBER UPDATE (HATA ÇÖZÜMÜ) ============
async def chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = update.my_chat_member
    if not result:
        return
    new_status = result.new_chat_member.status
    old_status = result.old_chat_member.status
    chat = update.effective_chat
    
    if new_status in ("administrator", "creator") and old_status not in ("administrator", "creator"):
        # Bot gruba admin olarak eklendiğinde kimlik snapshot'ı al
        if chat:
            await _save_identity_snapshot(context.bot, chat)
            try:
                await context.bot.send_message(
                    chat.id, 
                    "🛡️ <b>Report Protection aktif!</b>\n\nBu grupta koruma kalkanı devreye alındı. İyi sohbetler!", 
                    parse_mode="HTML"
                )
            except Exception:
                pass
    elif new_status in ("left", "kicked"):
        # Bot gruptan atıldığında snapshot'ı temizle
        db = load_db()
        if chat and str(chat.id) in db.get("identity_guard", {}):
            db["identity_guard"].pop(str(chat.id), None)
            save_db(db)
# =========================================================

# ============ HESAP EKLEME (CONVERSATION) ============
ADD_API_ID, ADD_API_HASH, ADD_PHONE, ADD_CODE, ADD_2FA = range(5)

async def start_add_account(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.from_user.id != OWNER_ID: return ConversationHandler.END
    await query.message.edit_text("📱 Lütfen API ID girin:")
    return ADD_API_ID

async def get_api_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try: context.user_data['api_id'] = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("❌ Geçersiz API ID. Tekrar girin:")
        return ADD_API_ID
    await update.message.reply_text("🔑 Lütfen API Hash girin:")
    return ADD_API_HASH

async def get_api_hash(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['api_hash'] = update.message.text.strip()
    await update.message.reply_text("📞 Lütfen Telefon Numarasını girin (+905...):")
    return ADD_PHONE

async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()
    context.user_data['phone'] = phone
    client = Client(f"session_{phone}", api_id=context.user_data['api_id'], api_hash=context.user_data['api_hash'], in_memory=True)
    await client.connect()
    try:
        sent_code = await client.send_code(phone)
        context.user_data['phone_code_hash'] = sent_code.phone_code_hash
        context.user_data['client'] = client
        await update.message.reply_text("💬 Lütfen Telegram'dan gelen doğrulama kodunu girin:")
        return ADD_CODE
    except Exception as e:
        await client.disconnect()
        await update.message.reply_text(f"❌ Kod gönderilemedi: {e}")
        return ConversationHandler.END

async def get_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = update.message.text.strip()
    client = context.user_data.get('client')
    try:
        await client.sign_in(context.user_data['phone'], context.user_data['phone_code_hash'], code)
    except SessionPasswordNeeded:
        await update.message.reply_text("🔒 İki Adımlı Doğrulama (2FA) şifrenizi girin:")
        return ADD_2FA
    except Exception as e:
        await update.message.reply_text(f"❌ Giriş başarısız: {e}")
        await client.disconnect()
        return ConversationHandler.END
    
    session_string = await client.export_session_string()
    db = load_db()
    db["user_sessions"][str(update.effective_user.id)] = session_string
    save_db(db)
    await client.disconnect()
    await update.message.reply_text("✅ Hesap başarıyla eklendi ve kaydedildi! Artık /oynat komutunu kullanabilirsiniz.")
    
    global app_pyro, calls
    if HAS_VC:
        try:
            if app_pyro is None or calls is None:
                app_pyro = Client("antispam_vc_dynamic", api_id=API_ID, api_hash=API_HASH, session_string=session_string, in_memory=True)
                calls = PyTgCalls(app_pyro)
                await app_pyro.start()
                await calls.start()
                print("[VC] Dinamik Pyrogram ve PyTgCalls başlatıldı.", flush=True)
        except Exception as e:
            print(f"[VC] Dinamik başlatma hatası: {e}", flush=True)
            
    return ConversationHandler.END

async def get_2fa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text.strip()
    client = context.user_data.get('client')
    try:
        await client.check_password(password)
        session_string = await client.export_session_string()
        db = load_db()
        db["user_sessions"][str(update.effective_user.id)] = session_string
        save_db(db)
        await client.disconnect()
        await update.message.reply_text("✅ Hesap başarıyla eklendi ve kaydedildi! Artık /oynat komutunu kullanabilirsiniz.")
        
        global app_pyro, calls
        if HAS_VC:
            try:
                if app_pyro is None or calls is None:
                    app_pyro = Client("antispam_vc_dynamic", api_id=API_ID, api_hash=API_HASH, session_string=session_string, in_memory=True)
                    calls = PyTgCalls(app_pyro)
                    await app_pyro.start()
                    await calls.start()
                    print("[VC] Dinamik Pyrogram ve PyTgCalls başlatıldı.", flush=True)
            except Exception as e:
                print(f"[VC] Dinamik başlatma hatası: {e}", flush=True)
                
    except Exception as e:
        await update.message.reply_text(f"❌ 2FA başarısız: {e}")
        await client.disconnect()
    return ConversationHandler.END

async def cancel_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    client = context.user_data.get('client')
    if client: await client.disconnect()
    await update.message.reply_text("İptal edildi.")
    return ConversationHandler.END

# ============ BAŞLANGIÇ ============
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if chat.type != "private":
        try: await msg.reply_html(f"👑 <b>REPORT PROTECTION aktif.</b>\n<i>Komutlar için /help yazın. Menü sadece DM'de açılır.</i>")
        except Exception: pass
        return
    asyncio.create_task(cache_user(user))
    text = f"🌐 <b>REPORT PROTECTION</b>\n\n<i>Lütfen dil seçin / Please select your language:</i>"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Türkçe", callback_data="lang_tr"), InlineKeyboardButton("English", callback_data="lang_en")]])
    await msg.reply_html(text, reply_markup=kb)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    lang = get_user_lang(uid_of(update))
    if lang == "tr":
        text = (f"📖 <b>Komutlar</b>\n\n🔒 <code>/lock text</code> — Metin kilidi\n🔓 <code>/unlock text</code> — Metin kilidini aç\n💬 <code>/filter (kelime) (cevap)</code> — Filtre ekle\n🗑 <code>/stop (kelime)</code> — Filtre sil\n📃 <code>/filters</code> — Filtre listesi\n🛑 <code>/ban</code> <code>/unban</code>\n🔇 <code>/mute</code> <code>/unmute</code>\n👤 <code>/info</code>\n🧹 <code>/temizle</code> — Tüm mesajları sil\n🎥 <code>/oynat</code> <code>/oynatver</code>\n🚨 <code>/report (mesaj)</code>\n🖼 <code>/blockmedia</code> — Medya yasakla\n🚫 <code>/block</code> <code>/unblock</code> <code>/blocklist</code>\n🔗 <code>/blocklink</code>\n🛡 <code>/nsfw</code>\n🛡 <code>/snapshot</code> — Kimlik snapshot'ını yenile\n⚡ <code>/unmessageediting</code>")
    else:
        text = (f"📖 <b>Commands</b>\n\n🔒 <code>/lock text</code>\n🔓 <code>/unlock text</code>\n💬 <code>/filter (word) (reply)</code>\n🗑 <code>/stop (word)</code>\n📃 <code>/filters</code>\n🛑 <code>/ban</code> <code>/unban</code>\n🔇 <code>/mute</code> <code>/unmute</code>\n👤 <code>/info</code>\n🧹 <code>/temizle</code> — Delete all messages\n🎥 <code>/oynat</code> <code>/oynatver</code>\n🚨 <code>/report (message)</code>\n🖼 <code>/blockmedia</code> — Block media\n🚫 <code>/block</code> <code>/unblock</code> <code>/blocklist</code>\n🔗 <code>/blocklink</code>\n🛡 <code>/nsfw</code>\n🛡 <code>/snapshot</code> — Reset identity snapshot\n⚡ <code>/unmessageediting</code>")
    try: await msg.reply_html(text)
    except Exception: pass

# ============ SNAPSHOT ============
async def snapshot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html("⚠ <b>Sadece grup/kanalda çalışır.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    guard = db.get("identity_guard", {})
    guard.pop(str(chat.id), None)
    db["identity_guard"] = guard
    save_db(db)
    ok = await _save_identity_snapshot(context.bot, chat, force=True)
    if not ok:
        await msg.reply_html("❌ <b>Snapshot alınamadı. Bot admin mi?</b>")
        return
    fresh = load_db().get("identity_guard", {}).get(str(chat.id), {})
    await msg.reply_html(f"✅ <b>Snapshot yenilendi.</b>\n📌 <i>{fresh.get('title', '')}</i>\n📸 <i>{'Fotoğraf: VAR' if fresh.get('photo_id') else 'Fotoğraf: YOK'}</i>")

# ============ LOCK / UNLOCK ============
async def lock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args:
        await msg.reply_html("⚠ <b>Kullanım:</b> <code>/lock text</code>")
        return
    target = context.args[0].lower().strip()
    db = load_db()
    locks = db.get("text_locks", {})
    chat_id = str(chat.id)
    if target == "text":
        try:
            await chat.set_permissions(ChatPermissions(can_send_messages=False))
            locks[chat_id] = True
            db["text_locks"] = locks
            save_db(db)
            await msg.reply_html("🔒 <b>Metin kilidi AKTİF!</b>")
        except Exception as e: await msg.reply_html(f"❌ <b>Hata:</b> <i>{e}</i>")
    elif target == "all":
        try:
            await chat.set_permissions(ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False, can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False, can_add_web_page_previews=False))
            locks[chat_id] = True
            db["text_locks"] = locks
            save_db(db)
            await msg.reply_html("🔒 <b>Her şey kilitlendi!</b>")
        except Exception as e: await msg.reply_html(f"❌ <b>Hata:</b> <i>{e}</i>")
    else: await msg.reply_html("⚠ <b>Geçersiz hedef.</b>")

async def unlock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args:
        await msg.reply_html("⚠ <b>Kullanım:</b> <code>/unlock text</code>")
        return
    target = context.args[0].lower().strip()
    db = load_db()
    locks = db.get("text_locks", {})
    chat_id = str(chat.id)
    if target in ("text", "all"):
        try:
            await chat.set_permissions(ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True, can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True))
            locks.pop(chat_id, None)
            db["text_locks"] = locks
            save_db(db)
            await msg.reply_html("🔓 <b>Kilit açıldı!</b>")
        except Exception as e: await msg.reply_html(f"❌ <b>Hata:</b> <i>{e}</i>")
    else: await msg.reply_html("⚠ <b>Geçersiz hedef.</b>")

# ============ FİLTRE ============
async def filter_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if len(context.args) < 2:
        await msg.reply_html("⚠ <b>Kullanım:</b> <code>/filter (kelime) (cevap)</code>")
        return
    trigger = context.args[0].lower().strip()
    reply_text = " ".join(context.args[1:]).strip()
    if not trigger or not reply_text:
        await msg.reply_html("⚠ <b>Kelime ve cevap boş olamaz.</b>")
        return
    db = load_db()
    filters_db = db.get("filters", {})
    chat_id = str(chat.id)
    filters_db.setdefault(chat_id, {})
    filters_db[chat_id][trigger] = reply_text
    db["filters"] = filters_db
    save_db(db)
    await msg.reply_html(f"💬 <b>Filtre eklendi:</b> <code>{trigger}</code>")

async def stop_filter_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args:
        await msg.reply_html("⚠ <b>Kullanım:</b> <code>/stop (kelime)</code>")
        return
    trigger = " ".join(context.args).lower().strip()
    db = load_db()
    filters_db = db.get("filters", {})
    chat_id = str(chat.id)
    chat_filters = filters_db.get(chat_id, {})
    if trigger in chat_filters:
        del chat_filters[trigger]
        db["filters"] = filters_db
        save_db(db)
        await msg.reply_html(f"✅ <b>Filtre silindi:</b> <code>{trigger}</code>")
    else: await msg.reply_html(f"⚠ <b>Böyle bir filtre yok:</b> <code>{trigger}</code>")

async def filters_list_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    db = load_db()
    chat_id = str(chat.id)
    chat_filters = db.get("filters", {}).get(chat_id, {})
    if not chat_filters:
        await msg.reply_html("📃 <b>Henüz filtre yok.</b>")
        return
    lines = [f"🔸 <code>{k}</code> → <i>{v}</i>" for k, v in chat_filters.items()]
    await msg.reply_html("📃 <b>Filtre Listesi</b>\n\n" + "\n".join(lines))

# ============ BAN / UNBAN / MUTE / UNMUTE ============
async def ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, rem = await resolve_target(msg, context.args, context)
    if not tid:
        await msg.reply_html("⚠ <b>Kullanıcı bulunamadı.</b>")
        return
    d_str = rem[0] if rem else None
    try:
        if d_str:
            delta = parse_duration(d_str)
            if not delta:
                await msg.reply_html("⚠ <b>Geçersiz süre.</b>")
                return
            await context.bot.ban_chat_member(chat.id, tid, until_date=now_utc() + delta)
            await msg.reply_html(f"🛑 <b>Kullanıcı {d_str} süreyle banlandı!</b>")
        else:
            await context.bot.ban_chat_member(chat.id, tid)
            await msg.reply_html("🛑 <b>Kullanıcı kalıcı olarak banlandı!</b>")
    except Exception as e: await msg.reply_html(f"❌ <b>Error:</b> <i>{e}</i>")

async def unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, _ = await resolve_target(msg, context.args, context)
    if tid:
        try:
            await chat.unban_member(tid, only_if_banned=True)
            await msg.reply_html("✅ <b>Kullanıcının banı kaldırıldı!</b>")
        except Exception as e: await msg.reply_html(f"❌ <b>Error:</b> <i>{e}</i>")
    else: await msg.reply_html("⚠ <b>Kullanıcı bulunamadı.</b>")

async def mute_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, rem = await resolve_target(msg, context.args, context)
    if not tid:
        await msg.reply_html("⚠ <b>Hedef belirtilmedi.</b>")
        return
    d_str = rem[0] if rem else None
    perms = ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False, can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False)
    try:
        if d_str:
            delta = parse_duration(d_str)
            if not delta:
                await msg.reply_html("⚠ <b>Geçersiz süre.</b>")
                return
            await chat.restrict_member(tid, permissions=perms, until_date=now_utc() + delta)
            await msg.reply_html(f"🔇 <b>Kullanıcı {d_str} süreyle susturuldu!</b>")
        else:
            await chat.restrict_member(tid, permissions=perms)
            await msg.reply_html("🔇 <b>Kullanıcı kalıcı olarak susturuldu!</b>")
    except Exception as e: await msg.reply_html(f"❌ <b>Error:</b> <i>{e}</i>")

async def unmute_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, _ = await resolve_target(msg, context.args, context)
    if tid:
        perms = ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True, can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True)
        try:
            await chat.restrict_member(tid, permissions=perms)
            await msg.reply_html("✅ <b>Susturma kaldırıldı!</b>")
        except Exception as e: await msg.reply_html(f"❌ <b>Error:</b> <i>{e}</i>")
    else: await msg.reply_html("⚠ <b>Hedef belirtilmedi.</b>")

# ============ INFO ============
async def info_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    tid, _ = await resolve_target(msg, context.args, context)
    if not tid: tid = uid or chat.id
    db = load_db()
    stored = db["users"].get(str(tid), {})
    first, last, uname, bio = stored.get("first_name", "Bilinmiyor"), stored.get("last_name", ""), stored.get("username", ""), stored.get("bio", "Biyografi yok")
    try:
        full = await context.bot.get_chat(tid)
        first, last, uname = full.first_name or full.title or first, full.last_name or last, full.username or uname
    except Exception: pass
    text = f"👤 <b>Kullanıcı Detayları</b>\n\n📝 <b>Ad:</b> <i>{first}</i>\n📄 <b>Soyad:</b> <i>{last if last else 'Yok'}</i>\n🌐 <b>Kullanıcı Adı:</b> <i>@{uname if uname else 'Yok'}</i>\n🆔 <b>ID:</b> <code>{tid}</code>\n💬 <b>Biyo:</b> <i>{bio}</i>"
    await msg.reply_html(text)

# ============ TEMİZLE (PYROGRAM İLE GELİŞMİŞ) ============
async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html("⚠ <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return

    db = load_db()
    session_string = db["user_sessions"].get(str(OWNER_ID))
    if not session_string or not HAS_VC:
        await msg.reply_html("⚠ <b>Gelişmiş temizlik için önce admin panelinden bir hesap eklemelisiniz.</b>")
        return

    status = await msg.reply_html("🧹 <b>Gelişmiş temizlik başlatıldı (Pyrogram)...</b>")
    try:
        async with Client("temp_purge", api_id=API_ID, api_hash=API_HASH, session_string=session_string, in_memory=True) as app:
            await app.add_chat_members(chat.id, context.bot.id)
            await app.promote_chat_member(chat.id, context.bot.id, can_manage_chat=True, can_delete_messages=True, can_restrict_members=True)
            
            deleted = 0
            async for message in app.get_chat_history(chat.id, limit=1000):
                try:
                    await app.delete_messages(chat.id, message.id)
                    deleted += 1
                except Exception: pass
            
            await app.leave_chat(chat.id)
            
        await status.edit_text(f"✨ <b>Temizlik tamamlandı. Silinen: {deleted}</b>", parse_mode="HTML")
    except Exception as e:
        await status.edit_text(f"❌ <b>Hata:</b> <i>{str(e)[:200]}</i>", parse_mode="HTML")

# ============ REPORT ============
async def report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    if not context.args:
        await msg.reply_html("⚠ <b>Kullanım:</b> <code>/report (mesajınız)</code>")
        return
    text = " ".join(context.args)
    now = time.time()
    if not hasattr(report_command, "_cooldowns"): report_command._cooldowns = {}
    if user.id in report_command._cooldowns and now - report_command._cooldowns[user.id] < 60:
        await msg.reply_html("⚠ <b>Dakikada sadece 1 rapor gönderebilirsiniz!</b>")
        return
    report_command._cooldowns[user.id] = now
    admin_msg = f"🚨 <b>YENİ RAPOR</b>\n\n👤 <b>Gönderen:</b> {user.mention_html()} (ID: <code>{user.id}</code>)\n💬 <b>Mesaj:</b>\n{text}"
    try:
        await context.bot.send_message(OWNER_ID, admin_msg, parse_mode="HTML")
        await msg.reply_html("✅ <b>Raporunuz admine iletildi.</b>")
    except Exception: pass

# ============ BLOCK MEDIA ============
async def blockmedia_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type != "private" or uid != OWNER_ID:
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    reply = msg.reply_to_message
    if not reply:
        await msg.reply_html("⚠ <b>Yasaklamak için bir medyayı yanıtlayın (Fotoğraf, Video, PDF, Sticker vb.)</b>")
        return
    uid_media = get_media_unique_id(reply)
    if not uid_media:
        await msg.reply_html("❌ <b>Bu mesajda geçerli bir medya bulunamadı.</b>")
        return
    db = load_db()
    if uid_media not in db["blocked_media"]:
        db["blocked_media"].append(uid_media)
        save_db(db)
        await msg.reply_html("✅ <b>Medya başarıyla yasaklandı! Tüm gruplarda anında silinecek.</b>")
    else: await msg.reply_html("⚠ <b>Bu medya zaten yasaklı listesinde.</b>")

# ============ BLOCK WORDS / LINK ============
async def block_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = uid_of(update)
    if not await can_change_settings(update.effective_chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args: return
    w = " ".join(context.args).lower().strip()
    db = load_db()
    if w not in db["blocked_words"]:
        db["blocked_words"].append(w)
        save_db(db)
    await msg.reply_html(f"🚫 <b>'{w}' kelimesi yasaklandı!</b>")

async def unblock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = uid_of(update)
    if not await can_change_settings(update.effective_chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args: return
    w = " ".join(context.args).lower().strip()
    db = load_db()
    if w in db["blocked_words"]:
        db["blocked_words"].remove(w)
        save_db(db)
        await msg.reply_html(f"✅ <b>'{w}' engeli kaldırıldı!</b>")

async def blocklist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    db = load_db()
    lst = db.get("blocked_words", [])
    txt = "\n".join([f"🔸 <i>{x}</i>" for x in lst]) if lst else "<i>Liste boş.</i>"
    await msg.reply_html(f"📦 <b>Yasaklı Kelimeler</b>\n\n{txt}")

async def blocklink_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = uid_of(update)
    if not await can_change_settings(update.effective_chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    db["block_link"] = not db.get("block_link", False)
    save_db(db)
    st = "Aktif" if db["block_link"] else "Devre Dışı"
    await msg.reply_html(f"🔗 <b>Link koruması:</b> <i>{st}</i>")

async def unmessageediting_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = uid_of(update)
    if not await can_change_settings(update.effective_chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    db["unmessage_editing"] = not db.get("unmessage_editing", False)
    save_db(db)
    st = "Aktif" if db["unmessage_editing"] else "Devre Dışı"
    await msg.reply_html(f"⚡ <b>Düzenleme engeli (Tüm üyeler):</b> <i>{st}</i>")

async def nsfw_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = uid_of(update)
    if not await can_change_settings(update.effective_chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    db["nsfw_guard"] = not db.get("nsfw_guard", True)
    save_db(db)
    st = "Aktif" if db["nsfw_guard"] else "Devre Dışı"
    await msg.reply_html(f"🛡 <b>+18 ve Tehlikeli Medya Filtresi:</b> <i>{st}</i>")

# ============ REKLAM ============
async def reklam_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "channel":
        await msg.reply_html("⚠ <b>Bu komut kanalda kullanılamaz.</b>")
        return
    if uid != OWNER_ID:
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    text = " ".join(context.args) if context.args else ""
    reply = msg.reply_to_message
    if not text and not reply:
        await msg.reply_html("⚠ <b>İçerik belirtin.</b>")
        return
    stat = await msg.reply_html("📡 <b>Güvenli yayın gönderiliyor...</b>")
    sent = 0
    for cid_str in list(db["chats"].keys()):
        try:
            cid = int(cid_str)
            me = await context.bot.get_chat_member(cid, context.bot.id)
            if me.status not in ("administrator", "creator"): continue
            if reply: await context.bot.copy_message(chat_id=cid, from_chat_id=chat.id, message_id=reply.message_id)
            else: await context.bot.send_message(chat_id=cid, text=f"📢 <b>Duyuru</b>\n\n<i>{text}</i>", parse_mode="HTML")
            sent += 1
            await asyncio.sleep(0.05)
        except Exception: pass
    await stat.edit_text(f"✅ <b>Yayın iletildi. Hedef sayısı: <i>{sent}</i></b>", parse_mode="HTML")

# ============ MÜZİK & CANLI SOHBET ============
def yt_sync(query: str, audio_only: bool = False):
    out = os.path.join(DB_DIR, f"tr_{int(time.time())}_%(id)s.%(ext)s")
    opts = {
        "format": "bestaudio/best" if audio_only else "best[ext=mp4]/best",
        "default_search": "ytsearch1",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "outtmpl": out
    }
    if YOUTUBE_COOKIES:
        opts["cookiefile"] = YOUTUBE_COOKIES
    
    if audio_only:
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=audio_only)
        if "entries" in info: info = info["entries"][0]
        fpath = None
        if audio_only:
            base = out.replace(".%(ext)s", "").replace("%(id)s", info.get("id", "x"))
            for ext in [".mp3", ".m4a", ".webm", ".opus"]:
                if os.path.exists(base + ext):
                    fpath = base + ext
                    break
        return {"title": info.get("title", query), "url": info.get("url", ""), "webpage_url": info.get("webpage_url", ""), "filepath": fpath}

async def oynat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    query = " ".join(context.args)
    if not query:
        await msg.reply_html("⚠ <b>Şarkı adı yazın.</b>")
        return
    if chat.type != "private" and not await is_admin(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    wait = await msg.reply_html("🔍 <b>Aranıyor...</b>")
    try:
        ydl_opts = {'format': 'bestaudio/best', 'quiet': True, 'no_warnings': True, 'default_search': 'ytsearch1'}
        if YOUTUBE_COOKIES: ydl_opts["cookiefile"] = YOUTUBE_COOKIES
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query, download=False)
            if 'entries' in info: info = info['entries'][0]
            stream_url, title = info.get('url'), info.get('title')
        if not stream_url:
            await wait.edit_text("❌ <b>Şarkı bulunamadı.</b>", parse_mode="HTML")
            return
        db = load_db()
        db["songs_cache"][title] = info.get("webpage_url", "")
        save_db(db)
        
        session_string = db["user_sessions"].get(str(OWNER_ID))
        if not session_string or not HAS_VC:
            await wait.edit_text("⚠ <b>Canlı sohbet özelliği kullanılamıyor. Lütfen admin panelinden hesap ekleyin.</b>", parse_mode="HTML")
            return

        global app_pyro, calls
        if app_pyro is None or calls is None:
            app_pyro = Client("antispam_vc_dynamic", api_id=API_ID, api_hash=API_HASH, session_string=session_string, in_memory=True)
            calls = PyTgCalls(app_pyro)
            await app_pyro.start()
            await calls.start()

        await calls.play(chat.id, MediaStream(stream_url))
        await wait.edit_text(f"🎥 <b>Canlı Sohbete Katılındı!</b>\n\n🎤 <b>Çalıyor:</b> <i>{title}</i>", parse_mode="HTML")
    except Exception as e:
        await wait.edit_text(f"❌ <b>Error:</b> <i>{e}</i>", parse_mode="HTML")

async def oynatver_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    query = " ".join(context.args)
    if not query:
        await msg.reply_html("⚠ <b>Şarkı adı yazın.</b>")
        return
    wait = await msg.reply_html("📥 <b>Ses dosyası hazırlanıyor...</b>")
    try:
        track = await asyncio.to_thread(yt_sync, query, True)
        db = load_db()
        db["songs_cache"][track["title"]] = track["webpage_url"]
        save_db(db)
        if track["filepath"] and os.path.exists(track["filepath"]):
            with open(track["filepath"], "rb") as af:
                await msg.reply_audio(audio=af, title=track["title"], caption=f"🎶 <b>{track['title']}</b>", parse_mode="HTML")
            os.remove(track["filepath"])
            await wait.delete()
        else: await wait.edit_text("❌ <b>Dosya alınamadı.</b>", parse_mode="HTML")
    except Exception as e: await wait.edit_text(f"❌ <b>Error:</b> <i>{e}</i>", parse_mode="HTML")

# ============ GÜVENLİK ============
flood_dict: Dict[int, List[float]] = {}

async def security_middleware(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg: return
    chat = update.effective_chat
    if chat and chat.type != "private": asyncio.create_task(_on_any_chat(context.bot, chat))
    if not msg.from_user: return
    user = msg.from_user
    asyncio.create_task(cache_user(user))
    db = load_db()
    if chat:
        db["chats"][str(chat.id)] = {"title": chat.title or "Grup", "type": chat.type}
        save_db(db)
    now = time.time()
    t_list = [t for t in flood_dict.get(user.id, []) if now - t <= 5.0]
    t_list.append(now)
    flood_dict[user.id] = t_list
    if len(t_list) > 5:
        asyncio.create_task(msg.delete())
        if len(t_list) == 6:
            try:
                warn = await context.bot.send_message(chat.id, f"⚡ <b>{user.first_name}, çok hızlı mesaj atıyorsun!</b>", parse_mode="HTML")
                await asyncio.sleep(2.5)
                await warn.delete()
            except Exception: pass
        return
    admin_st = await is_admin(chat, user.id)
    txt = msg.text or msg.caption or ""
    media_uid = get_media_unique_id(msg)
    if media_uid and media_uid in db.get("blocked_media", []):
        asyncio.create_task(msg.delete())
        return
    if txt:
        chat_filters = db.get("filters", {}).get(str(chat.id), {})
        if chat_filters:
            low = txt.lower()
            for trigger, reply_text in chat_filters.items():
                if re.search(r"(?<!\w)" + re.escape(trigger) + r"(?!\w)", low):
                    try: await msg.reply_html(f"💬 <i>{reply_text}</i>")
                    except Exception: pass
                    break
    if not admin_st and db.get("nsfw_guard", True):
        if await is_protected_threat(msg):
            asyncio.create_task(msg.delete())
            try:
                alert = await context.bot.send_message(chat.id, "🛑 <b>Report Protection: Yasaklı / Sakıncalı Medya Anında Engellendi!</b>", parse_mode="HTML")
                await asyncio.sleep(3)
                await alert.delete()
            except Exception: pass
            return
    if db.get("block_link", False) and not admin_st:
        has_ent = any(e.type in ["url", "text_link"] for e in (msg.entities or msg.caption_entities or []))
        has_reg = bool(re.search(r"(https?://|www\.|t\.me/)", txt))
        if has_ent or has_reg:
            asyncio.create_task(msg.delete())
            return
    l_txt = txt.lower()
    for bw in db.get("blocked_words", []):
        if bw and bw in l_txt:
            asyncio.create_task(msg.delete())
            return

async def channel_guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    post = update.channel_post
    if not post: return
    chat = update.effective_chat
    if chat: asyncio.create_task(_on_any_chat(context.bot, chat))
    db = load_db()
    db["chats"][str(chat.id)] = {"title": chat.title or "Kanal", "type": chat.type}
    save_db(db)
    txt = post.text or post.caption or ""
    media_uid = get_media_unique_id(post)
    if media_uid and media_uid in db.get("blocked_media", []):
        asyncio.create_task(post.delete())
        return
    if txt:
        chat_filters = db.get("filters", {}).get(str(chat.id), {})
        if chat_filters:
            low = txt.lower()
            for trigger, reply_text in chat_filters.items():
                if re.search(r"(?<!\w)" + re.escape(trigger) + r"(?!\w)", low):
                    try: await context.bot.send_message(chat.id, f"💬 <i>{reply_text}</i>", parse_mode="HTML")
                    except Exception: pass
                    break
    if db.get("nsfw_guard", True):
        if await is_protected_threat(post):
            asyncio.create_task(post.delete())
            try:
                alert = await context.bot.send_message(chat.id, "🛑 <b>Report Protection: Yasaklı / Sakıncalı Medya Anında Engellendi!</b>", parse_mode="HTML")
                await asyncio.sleep(3)
                await alert.delete()
            except Exception: pass
            return
    if db.get("block_link", False):
        has_ent = any(e.type in ["url", "text_link"] for e in (post.entities or post.caption_entities or []))
        has_reg = bool(re.search(r"(https?://|www\.|t\.me/)", txt))
        if has_ent or has_reg:
            asyncio.create_task(post.delete())
            return
    l_txt = txt.lower()
    for bw in db.get("blocked_words", []):
        if bw and bw in l_txt:
            asyncio.create_task(post.delete())
            return

async def edited_guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    edited, channel_edited = update.edited_message, update.edited_channel_post
    if not edited and not channel_edited: return
    target = edited or channel_edited
    chat = target.chat
    if db.get("unmessage_editing", False):
        user_id = target.from_user.id if target.from_user else 0
        if not await is_admin(chat, user_id):
            asyncio.create_task(target.delete())
            return
    if db.get("nsfw_guard", True):
        if await is_protected_threat(target):
            asyncio.create_task(target.delete())

# ============ CALLBACK & MENU ============
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    if query.message.chat.type != "private":
        try: await query.message.edit_text("⚠ <b>Menü sadece DM'de kullanılabilir.</b>", parse_mode="HTML")
        except Exception: pass
        return
    user_id = query.from_user.id
    db = load_db()
    data = query.data
    if data == "lang_tr": set_user_lang(user_id, "tr"); data = "home"
    elif data == "lang_en": set_user_lang(user_id, "en"); data = "home"
    lang = get_user_lang(user_id)

    if data == "cmd_menu":
        text = (f"🛠 <b>Moderasyon Komutları</b>\n\n🔒 <code>/lock text</code> | <code>/unlock text</code>\n💬 <code>/filter (kelime) (cevap)</code>\n🗑 <code>/stop (kelime)</code> | <code>/filters</code>\n🛑 <code>/ban</code> | <code>/unban</code>\n🔇 <code>/mute</code> | <code>/unmute</code>\n👤 <code>/info</code> | 🧹 <code>/temizle</code>\n🎥 <code>/oynat</code> | <code>/oynatver</code>\n🚨 <code>/report (mesaj)</code>\n🖼 <code>/blockmedia</code> (DM'de yanıtla)\n🚫 <code>/block</code> | <code>/unblock</code> | <code>/blocklist</code>\n🔗 <code>/blocklink</code> | 🛡 <code>/nsfw</code>\n🛡 <code>/snapshot</code> | ⚡ <code>/unmessageediting</code>\n📢 <code>/reklam</code>") if lang == "tr" else (f"🛠 <b>Moderation Commands</b>\n\n🔒 <code>/lock text</code> | <code>/unlock text</code>\n💬 <code>/filter (word) (reply)</code>\n🗑 <code>/stop (word)</code> | <code>/filters</code>\n🛑 <code>/ban</code> | <code>/unban</code>\n🔇 <code>/mute</code> | <code>/unmute</code>\n👤 <code>/info</code> | 🧹 <code>/temizle</code>\n🎥 <code>/oynat</code> | <code>/oynatver</code>\n🚨 <code>/report (message)</code>\n🖼 <code>/blockmedia</code> (reply in DM)\n🚫 <code>/block</code> | <code>/unblock</code> | <code>/blocklist</code>\n🔗 <code>/blocklink</code> | 🛡 <code>/nsfw</code>\n🛡 <code>/snapshot</code> | ⚡ <code>/unmessageediting</code>\n📢 <code>/reklam</code>")
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("Ana Menü" if lang == "tr" else "Main Menu", callback_data="home")]])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "sec_menu":
        l_st = "Aktif" if db.get("block_link") else "Kapalı"
        e_st = "Aktif" if db.get("unmessage_editing") else "Kapalı"
        n_st = "Aktif" if db.get("nsfw_guard", True) else "Kapalı"
        text = f"🛡 <b>REPORT PROTECTION Paneli</b>\n\n🛑 <b>Savunma Kalkanı:</b> <i>Aktif</i>\n⚡ <b>Anti-Flood:</b> <i>Aktif (5sn / 5 Msg)</i>\n🛡 <b>+18 ve Tehlikeli Medya:</b> <i>{n_st}</i>\n🔗 <b>Link Engeli:</b> <i>{l_st}</i>\n📝 <b>Düzenleme Engelleyici (Tüm Üyeler):</b> <i>{e_st}</i>\n🛡 <b>Kimlik Koruması:</b> <i>{len(db.get('identity_guard', {}))} chat</i>\n🚫 <b>Yasaklı Medya Sayısı:</b> <i>{len(db.get('blocked_media', []))}</i>"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("Ana Menü" if lang == "tr" else "Main Menu", callback_data="home")]])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "stats_menu":
        text = f"📊 <b>Sistem Belleği</b>\n\n👥 <b>Kayıtlı Kullanıcı:</b> <i>{len(db.get('users', {}))}</i>\n🌐 <b>Kayıtlı Grup/Kanal:</b> <i>{len(db.get('chats', {}))}</i>\n🎵 <b>Önbellekteki Şarkı:</b> <i>{len(db.get('songs_cache', {}))}</i>\n🛡 <b>Kimlik Koruması:</b> <i>{len(db.get('identity_guard', {}))} chat</i>\n🚫 <b>Yasaklı Medya Sayısı:</b> <i>{len(db.get('blocked_media', []))}</i>"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("Ana Menü" if lang == "tr" else "Main Menu", callback_data="home")]])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "home":
        user = query.from_user
        text = f"👑 <b>REPORT PROTECTION Aktif</b>\n\n<i>Hoş geldin {user.first_name}! Grup ve kanal savunma kalkanı devreye alındı.</i>" if lang == "tr" else f"👑 <b>REPORT PROTECTION Active</b>\n\n<i>Welcome {user.first_name}! Group and channel defense shield enabled.</i>"
        b1, b2, b3 = ("Komut Menüsü", "Koruma Durumu", "Sistem Belleği") if lang == "tr" else ("Command Menu", "Protection Status", "System Memory")
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(b1, callback_data="cmd_menu"), InlineKeyboardButton(b2, callback_data="sec_menu")], [InlineKeyboardButton(b3, callback_data="stats_menu")]])
        if user_id == OWNER_ID:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("👤 Hesap Ekle", callback_data="add_account")], [InlineKeyboardButton(b1, callback_data="cmd_menu"), InlineKeyboardButton(b2, callback_data="sec_menu")], [InlineKeyboardButton(b3, callback_data="stats_menu")]])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

# ============ POST INIT & MAIN ============
async def post_init_setup(app):
    try:
        status = await asyncio.to_thread(groq_selftest)
        print(f"[Groq] {status}", flush=True)
    except Exception as e:
        print(f"[Groq] test hatası: {e}", flush=True)
    rights = ChatAdministratorRights(
        is_anonymous=False, can_manage_chat=True, can_delete_messages=True,
        can_manage_video_chats=True, can_restrict_members=True, can_promote_members=True,
        can_change_info=True, can_invite_users=True, can_post_messages=True,
        can_edit_messages=True, can_pin_messages=True, can_manage_topics=True,
        can_post_stories=True, can_edit_stories=True, can_delete_stories=True
    )
    try:
        await app.bot.set_my_default_administrator_rights(rights=rights, for_channels=False)
        await app.bot.set_my_default_administrator_rights(rights=rights, for_channels=True)
    except Exception:
        pass
    try:
        await _bootstrap_identity_snapshots(app.bot)
    except Exception as e:
        logger.warning(f"Bootstrap identity snapshot hatası: {e}")

def main():
    if not BOT_TOKEN:
        print("HATA: BOT_TOKEN boş.")
        sys.exit(1)

    global app_pyro, calls
    if HAS_VC and SESSION_STRING:
        try:
            app_pyro = Client("antispam_vc", api_id=API_ID, api_hash=API_HASH, session_string=SESSION_STRING, in_memory=True)
            calls = PyTgCalls(app_pyro)
            app_pyro.start()
            calls.start()
            print("[VC] Pyrogram ve PyTgCalls başlatıldı (Env Değişkeni).", flush=True)
        except Exception as e: print(f"[VC] Başlatma hatası: {e}", flush=True)
    else: print("[VC] SESSION_STRING eksik. Admin panelinden hesap eklenmesi bekleniyor...", flush=True)

    app = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init_setup).build()

    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_add_account, pattern="^add_account$")],
        states={
            ADD_API_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_api_id)],
            ADD_API_HASH: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_api_hash)],
            ADD_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            ADD_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_code)],
            ADD_2FA: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_2fa)],
        },
        fallbacks=[CommandHandler("cancel", cancel_add)]
    )
    app.add_handler(conv_handler)

    cmd_filter = filters.UpdateType.MESSAGE | filters.UpdateType.CHANNEL_POST
    commands = {
        "start": start_command, "help": help_command, "snapshot": snapshot_command, "lock": lock_command,
        "unlock": unlock_command, "filter": filter_command, "stop": stop_filter_command, "filters": filters_list_command,
        "ban": ban_command, "unban": unban_command, "mute": mute_command, "unmute": unmute_command,
        "info": info_command, "temizle": clear_command, "block": block_command, "unblock": unblock_command,
        "blocklist": blocklist_command, "blocklink": blocklink_command, "unmessageediting": unmessageediting_command,
        "nsfw": nsfw_command, "reklam": reklam_command, "oynat": oynat_command, "oynatver": oynatver_command,
        "report": report_command, "blockmedia": blockmedia_command,
    }
    for name, fn in commands.items(): app.add_handler(CommandHandler(name, fn, filters=cmd_filter))

    # DÜZELTİLEN KISIM: chat_member_update fonksiyonu eklendi
    app.add_handler(ChatMemberHandler(chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.UpdateType.EDITED_MESSAGE | filters.UpdateType.EDITED_CHANNEL_POST, edited_guard))
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST & ~filters.COMMAND, channel_guard))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND & ~filters.UpdateType.CHANNEL_POST & ~filters.UpdateType.EDITED_MESSAGE & ~filters.UpdateType.EDITED_CHANNEL_POST, security_middleware))

    job_queue = app.job_queue
    if job_queue is not None:
        job_queue.run_repeating(identity_guard_poll, interval=1, first=5)
        print("[identity_guard] 1 saniyelik koruma döngüsü aktif.", flush=True)
    else: print("[identity_guard] UYARI: JobQueue yok! 'pip install python-telegram-bot[job-queue]' çalıştır.", flush=True)

    app.run_polling(
        drop_pending_updates=True,
        allowed_updates=["message", "edited_message", "channel_post", "edited_channel_post", "callback_query", "my_chat_member"]
    )

if __name__ == "__main__":
    main()
