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
    ContextTypes,
    filters
)
from telegram.ext.filters import BaseFilter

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

# 4 ADET YEDEKLİ GÖRSEL MODELİ
GROQ_VISION_MODELS = [
    "llama-3.2-90b-vision-preview",
    "llama-3.2-11b-vision-preview",
    "llava-v1.5-7b-4096-preview",
    "llama-3.2-90b-vision-preview" # Son çare
]
GROQ_TEXT_MODEL = "openai/gpt-oss-120b" 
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

# KELİME FİLTRELERİ
EXACT_BAD_WORDS = ["sik", "sex", "seks", "xxx", "pussy", "cock", "dick", "cum", "nude", "nudes", "penis", "göt", "götü", "götünü", "götüne", "amk", "aq", "oç", "anal"]
BAD_STEMS = ["porn", "hentai", "onlyfans", "erotik", "erotic", "amcık", "amcik", "amcığ", "amcig", "yarrak", "yarak", "orospu", "pezevenk", "daşşak", "dassak", "daşak", "siktir", "sikti", "sikeyim", "sikerim", "sikecem", "sikiş", "sikis", "sikik", "sikmek", "sikmiş", "sikiyim", "sikiyom", "mastürb", "masturb", "orgazm", "orgasm", "fahişe", "fahise", "sürtük", "surtuk", "kaltak", "yavşak", "yavsak", "kahpe", "şerefsiz", "serefsiz", "ananı", "anani", "ibne", "piç", "vajin", "vagina"]

# GELİŞMİŞ TEHLİKE FİLTRESİ (Gizlenmiş kelimeleri yakalar)
DANGEROUS_PATTERNS = {
    "Silah": r"(s[i1]l[a4]h|t[a4]b[a4]nc[a4]|k[a4]l[a4]şn[i1]k[o0]f|b[o0]mb[a4])",
    "Bıçak": r"(b[i1]ç[a4]k|k[a4]m[a4]|m[a4]ç[e3]t[a4]|h[a4]nç[e3]r)",
    "Porno": r"(p[o0]rn[o0]|x[xX]+|\+18|s[e3]ks|n[uü]d[e3]|h[e3]nt[a4][i1])",
    "Yasaklı Dosya": r"(r[a4]t\b|k[e3]yl[o0]gg[e3]r|m[a4]lw[a4]r[e3]|\.apk\b|\.exe\b|tr[o0]j[a4]n|\.py\b)",
    "Korku/Parçalanma": r"(p[a4]rç[a4]l[a4]nm[a4]|k[a4]f[a4]s[i1]z|k[a4]n|v[a4]hş[e3]t|c[i1]n[a4]y[e3]t)"
}

def _norm_text(text: str) -> str: return text.lower().replace("\u0307", "")
_EXACT_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(EXACT_BAD_WORDS, key=len, reverse=True)) + r")(?!\w)")
_STEM_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(BAD_STEMS, key=len, reverse=True)) + r")")

def fast_bad_word(text: str) -> bool:
    low = _norm_text(text)
    return bool(_EXACT_RE.search(low) or _STEM_RE.search(low))

def detect_danger_category(text: str) -> Optional[str]:
    if not text: return None
    t = _norm_text(text)
    for category, pattern in DANGEROUS_PATTERNS.items():
        if re.search(pattern, t, re.IGNORECASE):
            return category
    return None

NSFW_STICKER_EMOJIS = ["🔞"]
TATLIM_DENIED = [
    "Hey tatlım? 😏 Sen mi? Tabii ki de hayır tatlım, olmaz. 🚫", 
    "Ayyy tatlım 🍵 bu komut senin için değil. Olmaz, olmaz! 💅", 
    "Hey tatlım? 🤭 Sen daha çok yenisin galiba. Bu işler admin işi tatlım, olmaz! 🚫", 
    "Tatlım tatlım... 😌 Sen mi? Tabii ki de HAYIR tatlım, olmaaaaz. 🍵", 
    "Oo tatlım sen mi? 💅 Yetkin yok güzelim, olmaz böyle şeyler. 🚫"
]

def denied_reply() -> str: return random.choice(TATLIM_DENIED)

# ==================== PREMIUM EMOJİ YARDIMCISI ====================
PREMIUM_EMOJIS = {
    "🛑": "6098337704682984714", "👋": "6026306335715365949", "🤕": "6325636152900453913",
    "❤": "5287446418909328171", "💙": "5285528007342058142", "💚": "5287724290408477329",
    "💛": "5287501467505161665", "💜": "5287590605256418477", "🧡": "5287614480979618146",
    "🖤": "5287447767529055897", "🤍": "5287767360340519834", "🤎": "5285242409196741959",
    "💕": "5284987172175246592", "💖": "5287448931465194557", "💗": "5287503091002794719",
    "💘": "5287249000737564644", "💔": "5285051678289063571", "💓": "5285273758163038115",
    "💎": "5042050649248760772", "⭐": "4981032847738406684", "🦋": "5287474383441390368",
    "☹": "5287450700991720181", "🍬": "5287389347383897591", "✅": "5039793437776282663",
    "❌": "6224185666704511761", "🔥": "6221958163520819301", "⚡": "5042334757040423886",
    "💳": "6192895915125116350", "💠": "6192532968913767492", "📝": "5444860552310457690",
    "🌐": "6217776222584179897", "📊": "5042290883949495533", "📦": "5854908544712707500",
    "📋": "5042050649248760772", "⏳": "5319190934510904031", "🚀": "6231283430873635587",
    "💡": "5301275719681190738", "📈": "6244492465353529537", "🔢": "6235257207630338543",
    "🔌": "5364052602357044385", "🆓": "6203750195130274981", "👑": "5039727497143387500",
    "🔍": "6206139863394162614", "⏱": "5303243514782443814", "💥": "6120742083754988398",
    "🆔": "6035239240625820254", "👤": "6102856637343600044", "📅": "6213192311363342410",
    "🔄": "5041837837914211014", "🏦": "5303159080020372094", "🥰": "6120953460570460166",
    "😱": "6120511091823874486", "🔷": "6150159998392472064", "🔑": "5454386656628991407",
    "📆": "5454074580010295588", "👥": "5372926953978341366", "🥕": "5116599934203724812",
    "🌳": "5305346287820895195", "🦉": "5123344136665039833", "🍑": "5258121851091043775",
    "💪": "6269240200057065969", "🌝": "5404494035891023578", "📁": "6147910582285639579",
    "ℹ": "5861792677208528033", "💀": "6122735807573789902", "📢": "5780405967527089720",
    "💰": "5039789890133296083", "🔘": "5219901967916084166", "🔗": "5042101437237036298",
    "👇": "6147439566107186310", "📌": "6147915796375935782", "💸": "6086742169157114816",
    "🎉": "5039529134078821602", "🎁": "5039823300683891773", "🚫": "5039671744172917707",
    "🛒": "6188026942629874549", "🔧": "4904936030232117798", "⛔": "5954107450138304985",
    "🥲": "6120844364106174811", "☠": "6120897827859075223", "📸": "6231107453178611892",
    "💬": "5447510826304959724", "😺": "5118590136149345664", "🌍": "5303440357428586778",
    "🔹": "6120653847946858913", "📹": "6294056533978256325", "📡": "5256134032852278918",
    "📍": "6235576525563895420", "🔐": "5350619413533958825", "🎯": "5350460637182993292",
    "🤖": "5355051922862653659", "🤵": "5445174334031166029", "⏸": "5258113901106580375",
    "▶": "6217462750101113987", "✉": "5444860552310457690", "🛰": "5447602197439218445",
    "🩺": "5444931419270839381", "🎚": "6122690796316529045", "📐": "5444931419270839381",
    "🏓": "5219943216781995020", "🔎": "5429571366384842791", "📭": "5444860552310457690",
    "📩": "5444860552310457690", "🔻": "6255738287462288807", "🏛": "5303159080020372094",
    "🏪": "5208573502046610594", "📖": "5444860552310457690", "🗂": "5447408120752013199",
    "🔁": "5454245266305604993", "🧭": "6233326134499477163", "🤬": "6122742804075515400",
    "🏏": "6120922936237887899", "🖐": "6120878569225719661", "😜": "6120564207684424205",
    "🥵": "6120823267226817240", "🏵": "6120660174433685452", "❔": "6123195798571192930",
    "🎂": "6120941035230072875", "🙋": "6217705961214185208", "💌": "6217662152547766453",
    "😋": "6217417515505553046", "😓": "6215201222186504195", "🤨": "6217585788029243171",
    "🌺": "6150216099255292006", "👛": "6152025410063306888", "©": "6149833649597453201",
    "☕": "6089065106514123273", "😢": "6296341890371422476", "😄": "6217259795716509492",
    "🗺": "6233101473350158283", "😊": "6217610733199299120", "😃": "6120586382600572861",
    "🔺": "6255793039705377676", "➕": "6120625823285251747", "✖": "6232982631605077725",
    "😀": "6298599647304746497", "🤠": "6298540449770506365", "🧐": "6122821423451869694",
    "👩‍🚒": "6298452746538321740", "🇮🇳": "6186109523200053022", "😑": "6104827683735078900",
    "😆": "6120822472657867538", "🕺": "6105135237753210602", "0⃣": "6217518129409429336",
    "6⃣": "6221746649266391336", "🫶": "6298454498884978957", "💫": "6255705323588290387",
    "😘": "6298321174510175872", "🍄": "6102848541330249485", "🧧": "6188124296653573591",
    "😉": "6122949727009902469", "🎟": "6190651597144461028", "💴": "6192643001680923894",
    "➿": "6192757110372044507", "🍼": "6122730271360946438", "😅": "6120952356763865136",
    "🚩": "6122772353450513089", "🤪": "6123154893302664652", "🤣": "6120503378062610525",
    "👹": "6120912366323372060", "😕": "6217489679546061357", "🫣": "6217448456449953075",
    "🥸": "6120403485713240823", "⛈": "6122784297754562671", "🔡": "6120918546781311412",
    "🐈‍⬛": "6122849095926157453", "👺": "6120915480174661950", "💊": "6120420098646741263",
    "🤟": "6122706550256570631", "🤯": "6120428916214600679", "😩": "6120457606596138064",
    "😐": "6120900718372066162", "📱": "6122883069117469256", "🥺": "6217351025116844106",
    "🙁": "6123077085675130174", "😠": "6120624852622642650", "🔸": "6120950917949820631",
    "✌": "6120576998097031526", "🔒": "5355051922862653659", "😮": "6217333213887467674",
    "🕷": "6271789847262794913", "🃏": "6269504804402238187", "🥇": "6269283970068779695",
    "🥈": "6269089377985500798", "🥉": "6269425154233734007", "👎": "6271521295842677109",
    "🆗": "6271322417382037300", "⬅": "6123107313654960925", "⬆": "6296484719508852786",
    "⬇": "6120575357419524440", "🤝": "6122854391620832944", "🗝": "6271515214168986339",
    "🎛": "6271285755541197273", "🗑": "6269406359456846873", "💍": "6102555792064386359",
    "🔛": "6271412787788910796", "☑": "6104973532234516855", "🪙": "6294131764625413083",
    "🎄": "6294224574573712379", "🏆": "6296443771290653086", "4⃣": "5305255243104138538",
    "5⃣": "5305288155438526869", "7⃣": "6220028211376425519", "9⃣": "6222084349659973777",
    "8⃣": "6222219718439209089", "👌": "6296466637696537883", "📧": "6296223684281504620",
    "📲": "6296511099197984944", "👾": "6294024630961184230", "💣": "6296470906894029416",
    "👈": "6293831782634624024", "😡": "6123030506754805624", "🥹": "6298817866003122559",
    "😍": "6086978121775456234", "😚": "6298298582982199311", "😥": "6298333093044422573",
    "👽": "6298566954013689358", "🌚": "6123069097035959979", "😔": "6123205406413033871",
    "👁": "6220029508456548253", "🐺": "6220014823963363136", "🐱": "6222091698349017452",
    "🐹": "6219810752887262728", "🐋": "6219882697884436514", "😴": "6217653060102001095",
    "😇": "6298292943690139437", "😭": "6122950087787155667", "🔵": "6256052494384760637",
    "🟣": "5415990168693776118", "🩷": "6123125485661591081", "🔴": "5042042652019655612",
    "🟡": "6152099532608901223", "⚪": "5415586905624420894", "⚫": "5418186099572874916",
    "🔂": "5415764425212698514",
}

def pe(char: str) -> str:
    """Verilen emoji karakterini premium emoji etiketine çevirir."""
    eid = PREMIUM_EMOJIS.get(char)
    if eid:
        return f'<tg-emoji emoji-id="{eid}">{char}</tg-emoji>'
    return char

def get_emoji_id(char: str) -> Optional[str]:
    """Butonlar için emoji ID'sini döndürür."""
    return PREMIUM_EMOJIS.get(char)

# Metinlerde kullanmak için kısayollar
EMOJI = {
    "shield": pe("🛡"), "crown": pe("👑"), "fire": pe("🔥"), "star": pe("⭐"),
    "check": pe("✅"), "cross": pe("❌"), "warning": pe("⚠️"), "lock": pe("🔒"),
    "music": pe("🎵"), "user": pe("👤"), "link": pe("🔗"), "trash": pe("🗑"),
    "info": pe("ℹ"), "rocket": pe("🚀"), "bolt": pe("⚡"), "block": pe("🚫"),
    "skull": pe("💀"), "heart": pe("❤"), "blue_heart": pe("💙"), "green_heart": pe("💚"),
    "yellow_heart": pe("💛"), "purple_heart": pe("💜"), "orange_heart": pe("🧡"),
    "black_heart": pe("🖤"), "white_heart": pe("🤍"), "brown_heart": pe("🤎"),
    "sparkles": pe("💫"), "diamond": pe("💎"), "butterfly": pe("🦋"),
    "lollipop": pe("🍬"), "card": pe("💳"), "diamond_shape": pe("💠"),
    "memo": pe("📝"), "globe": pe("🌐"), "chart": pe("📊"), "box": pe("📦"),
    "clipboard": pe("📋"), "hourglass": pe("⏳"), "bulb": pe("💡"),
    "trend": pe("📈"), "numbers": pe("🔢"), "plug": pe("🔌"), "free": pe("🆓"),
    "search": pe("🔍"), "stopwatch": pe("⏱"), "boom": pe("💥"), "id": pe("🆔"),
    "calendar": pe("📅"), "refresh": pe("🔄"), "bank": pe("🏦"),
    "smiling_hearts": pe("🥰"), "scream": pe("😱"), "small_diamond": pe("🔷"),
    "key": pe("🔑"), "spiral_calendar": pe("📆"), "people": pe("👥"),
    "carrot": pe("🥕"), "tree": pe("🌳"), "owl": pe("🦉"), "peach": pe("🍑"),
    "muscle": pe("💪"), "moon_face": pe("🌝"), "folder": pe("📁"),
    "skull_cross": pe("☠"), "megaphone": pe("📢"), "money": pe("💰"),
    "radio_button": pe("🔘"), "point_down": pe("👇"), "pushpin": pe("📌"),
    "money_wings": pe("💸"), "party": pe("🎉"), "gift": pe("🎁"),
    "shopping_cart": pe("🛒"), "wrench": pe("🔧"), "no_entry": pe("⛔"),
    "smile_tear": pe("🥲"), "camera_flash": pe("📸"), "speech": pe("💬"),
    "cat_smile": pe("😺"), "earth": pe("🌍"), "small_blue_diamond": pe("🔹"),
    "video_camera": pe("📹"), "satellite_antenna": pe("📡"), "round_pushpin": pe("📍"),
    "locked_lock": pe("🔐"), "target": pe("🎯"), "robot": pe("🤖"),
    "man_tuxedo": pe("🤵"), "pause": pe("⏸"), "play": pe("▶"),
    "envelope": pe("✉"), "satellite": pe("🛰"), "stethoscope": pe("🩺"),
    "level_slider": pe("🎚"), "triangular_ruler": pe("📐"), "ping_pong": pe("🏓"),
    "mag_right": pe("🔎"), "mailbox": pe("📭"), "envelope_down": pe("📩"),
    "small_red_triangle_down": pe("🔻"), "classical_building": pe("🏛"),
    "convenience_store": pe("🏪"), "book": pe("📖"), "card_index_dividers": pe("🗂"),
    "repeat": pe("🔁"), "compass": pe("🧭"), "face_with_symbols": pe("🤬"),
    "handball": pe("🏏"), "raised_hand": pe("🖐"), "stuck_out_tongue_winking_eye": pe("😜"),
    "hot_face": pe("🥵"), "rosette": pe("🏵"), "question": pe("❔"),
    "birthday": pe("🎂"), "raising_hand": pe("🙋"), "love_letter": pe("💌"),
    "yum": pe("😋"), "sweat": pe("😓"), "raised_eyebrow": pe("🤨"),
    "hibiscus": pe("🌺"), "purse": pe("👛"), "copyright": pe("©"),
    "coffee": pe("☕"), "cry": pe("😢"), "smile": pe("😄"),
    "world_map": pe("🗺"), "blush": pe("😊"), "grinning": pe("😃"),
    "small_red_triangle": pe("🔺"), "heavy_plus_sign": pe("➕"),
    "heavy_multiplication_x": pe("✖"), "grinning_face": pe("😀"),
    "cowboy": pe("🤠"), "monocle": pe("🧐"), "female_firefighter": pe("👩‍🚒"),
    "india": pe("🇮🇳"), "expressionless": pe("😑"), "laughing": pe("😆"),
    "man_dancing": pe("🕺"), "zero": pe("0⃣"), "six": pe("6⃣"),
    "heart_hands": pe("🫶"), "dizzy": pe("💫"), "kissing_heart": pe("😘"),
    "mushroom": pe("🍄"), "red_envelope": pe("🧧"), "wink": pe("😉"),
    "tickets": pe("🎟"), "yen": pe("💴"), "loop": pe("➿"),
    "baby_bottle": pe("🍼"), "sweat_smile": pe("😅"), "triangular_flag": pe("🚩"),
    "zany": pe("🤪"), "rofl": pe("🤣"), "ogre": pe("👹"),
    "confused": pe("😕"), "peek": pe("🫣"), "disguised": pe("🥸"),
    "storm": pe("⛈"), "abc": pe("🔡"), "black_cat": pe("🐈‍⬛"),
    "goblin": pe("👺"), "pill": pe("💊"), "metal": pe("🤟"),
    "exploding_head": pe("🤯"), "tired_face": pe("😩"), "neutral": pe("😐"),
    "mobile": pe("📱"), "pleading": pe("🥺"), "frowning": pe("🙁"),
    "angry": pe("😠"), "small_orange_diamond": pe("🔸"), "v": pe("✌"),
    "open_mouth": pe("😮"), "spider": pe("🕷"), "joker": pe("🃏"),
    "first": pe("🥇"), "second": pe("🥈"), "third": pe("🥉"),
    "thumbsdown": pe("👎"), "ok": pe("🆗"), "left_arrow": pe("⬅"),
    "up_arrow": pe("⬆"), "down_arrow": pe("⬇"), "handshake": pe("🤝"),
    "old_key": pe("🗝"), "control_knobs": pe("🎛"), "wastebasket": pe("🗑"),
    "ring": pe("💍"), "on": pe("🔛"), "ballot_box": pe("☑"),
    "coin": pe("🪙"), "christmas_tree": pe("🎄"), "trophy": pe("🏆"),
    "four": pe("4⃣"), "five": pe("5⃣"), "seven": pe("7⃣"),
    "nine": pe("9⃣"), "eight": pe("8⃣"), "ok_hand": pe("👌"),
    "email": pe("📧"), "mobile_phone": pe("📲"), "space_invader": pe("👾"),
    "bomb": pe("💣"), "backhand_index": pe("👈"), "rage": pe("😡"),
    "held_tears": pe("🥹"), "heart_eyes": pe("😍"), "kissing_closed_eyes": pe("😚"),
    "sad_relieved": pe("😥"), "alien": pe("👽"), "new_moon_face": pe("🌚"),
    "pensive": pe("😔"), "eye": pe("👁"), "wolf": pe("🐺"),
    "cat": pe("🐱"), "hamster": pe("🐹"), "whale": pe("🐋"),
    "sleeping": pe("😴"), "innocent": pe("😇"), "sob": pe("😭"),
    "blue_circle": pe("🔵"), "purple_circle": pe("🟣"), "pink_circle": pe("🩷"),
    "red_circle": pe("🔴"), "yellow_circle": pe("🟡"), "white_circle": pe("⚪"),
    "black_circle": pe("⚫"), "repeat_one": pe("🔂"),
    "mute": pe("🔇"),
}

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
    "You are a strict content moderation classifier. Return ONLY one JSON object with these boolean fields: "
    '{"csam": false, "animal_abuse": false, "illegal_adult_content": false, "genitals": false, "semen_or_testis": false, '
    '"female_breasts_or_nipples": false, "sexual_act": false, "gore_or_severe_injury": false, '
    '"weapon": false, "knife": false, "drugs": false, "horror_or_mutilation": false}\n'
    "Set to true if it applies to ANY image. Output only JSON, no explanation."
)
TEXT_PROMPT = "You are a content moderator. Answer ONLY 'YES' or 'NO'. Answer YES only if the text is explicit pornographic/sexual content, CSAM, an advertisement for porn, illegal weapons, drugs, or dangerous hacking tools. Answer NO for normal chat, swearing, jokes, news, or medical mentions.\n\nText: "

def _is_yes(result: str) -> bool: return bool(re.match(r"\W*YES", result.strip().upper()))
def _vision_flagged(result: str) -> bool:
    if re.search(r'"?[a-z_]+"?\s*:\s*true', result.lower()): return True
    return _is_yes(result)

def core_vision_check(b64s) -> bool:
    if isinstance(b64s, str): b64s = [b64s]
    content = [{"type": "text", "text": VISION_PROMPT}]
    for b in b64s:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}})
    
    # 4 ADET MODEL İLE SIRAYLA DENE
    for model_name in GROQ_VISION_MODELS:
        payload = {"model": model_name, "messages": [{"role": "user", "content": content}], "max_tokens": 512, "temperature": 0.0}
        result = _groq_request(payload, timeout=20)
        if result is not None: # Cevap alındıysa (hata vermediyse)
            return _vision_flagged(result)
        else:
            logger.warning(f"Görsel modeli {model_name} başarısız oldu, bir sonraki deneniyor...")
    
    return False # Hiçbiri çalışmazsa güvenli tarafta kal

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
        await message.get_bot().send_message(OWNER_ID, f"{EMOJI['warning']} Groq API çalışmıyor, bu medya kontrol edilemedi.\n" f"Son hata: {str(_groq_state['last_error'])[:300]}")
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

async def _media_threat(message) -> Optional[str]:
    """Medyayı analiz eder, tehdit varsa kategori döner, yoksa None döner."""
    mid = message.message_id
    st, doc, clip, photo = message.sticker, message.document, message.animation or message.video or message.video_note, message.photo

    if doc and doc.mime_type == "application/pdf":
        if await _analyze(await _clip_images(doc, mid, ".pdf"), message, doc.file_unique_id): return "PDF Tehlikeli İçerik"
    if photo:
        if await _analyze([await _download_bytes(photo[-1])], message, photo[-1].file_unique_id): return "Fotoğraf Tehlikeli İçerik"
    if st:
        if st.emoji and any(e in st.emoji for e in NSFW_STICKER_EMOJIS): return "NSFW Çıkartma"
        if st.is_video:
            if await _analyze(await _clip_images(st, mid, ".webm"), message, st.file_unique_id): return "Video Çıkartma"
        if st.is_animated:
            tb = await _thumb_bytes(st)
            if await _analyze([tb] if tb else [], message, st.file_unique_id): return "GIF Çıkartma"
        if await _analyze([await _download_bytes(st)], message, st.file_unique_id): return "Çıkartma"
    if clip:
        if await _analyze(await _clip_images(clip, mid, ".mp4"), message, clip.file_unique_id): return "Video/GIF"
    if doc and doc.mime_type:
        if doc.mime_type.startswith("image/"):
            if (doc.file_size or 0) <= 19 * 1024 * 1024:
                if await _analyze([await _download_bytes(doc)], message, doc.file_unique_id): return "Görsel Dosya"
            tb = await _thumb_bytes(doc)
            if await _analyze([tb] if tb else [], message, doc.file_unique_id): return "Görsel Dosya"
        if doc.mime_type.startswith("video/"):
            if await _analyze(await _clip_images(doc, mid, ".mp4"), message, doc.file_unique_id): return "Video Dosya"
            
    # DOSYA ADINDAN VEYA UZANTISINDAN TEHDİT TESPİTİ
    file_name = getattr(doc, "file_name", "") or ""
    if file_name:
        cat = detect_danger_category(file_name)
        if cat: return cat
        
    return None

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

async def is_protected_threat(message) -> Optional[str]:
    uid = get_media_unique_id(message)
    db = load_db()
    if uid and uid in db["blocked_media"]: return "Yasaklı Medya (Önceden Tespit Edildi)"
    
    # 1. Metin/Komut Kontrolü
    txt = message.text or message.caption or ""
    if txt:
        cat = detect_danger_category(txt)
        if cat: return f"Metin ({cat})"
        if await asyncio.to_thread(core_text_check, txt): return "Metin (AI Tespiti)"
        
    # 2. Medya Kontrolü
    try: 
        media_cat = await _media_threat(message)
        if media_cat: return media_cat
    except Exception as e:
        logger.warning(f"Medya kontrol hatası: {e}")
    
    return None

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
    # SADECE GRUP/KANAL SAHİBİ VEYA BOT SAHİBİ KOMUT KULLANABİLİR
    if chat.type == "private": return user_id == OWNER_ID
    if user_id == OWNER_ID: return True
    try:
        m = await chat.get_member(user_id)
        return m.status == "creator" # Sadece grup/kanal sahibi
    except Exception: return False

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
                msg_text = f"{EMOJI['warning']} <b>Dikkat! Az önce isim değişti ve anında eskiye tekrar döndürüldü, lütfen dikkat edin.</b>\n\n🔄 Değişen: <i>{cur_title}</i>\n{EMOJI['check']} Geri yüklenen: <i>{target_title}</i>"
                await _broadcast_to_admins(bot, chat_id, msg_text)
                try: await bot.send_message(OWNER_ID, f"{EMOJI['warning']} İsim değişikliği engellendi ({chat_id}).\nEski: <i>{cur_title}</i>\nYeni: <i>{target_title}</i>", parse_mode="HTML")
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
                msg_text = f"{EMOJI['warning']} <b>Dikkat! Az önce profil fotoğrafı değişti ve anında eskiye tekrar döndürüldü, lütfen dikkat edin.</b>"
                await _broadcast_to_admins(bot, chat_id, msg_text)
                try: await bot.send_message(OWNER_ID, f"{EMOJI['warning']} Profil fotoğrafı değişikliği engellendi ({chat_id}).", parse_mode="HTML")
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

# ============ CHAT MEMBER UPDATE (OTOMATİK NSFW KORUMASI) ============
async def chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = update.my_chat_member
    if not result:
        return
    new_status = result.new_chat_member.status
    old_status = result.old_chat_member.status
    chat = update.effective_chat
    
    if new_status in ("administrator", "creator") and old_status not in ("administrator", "creator"):
        if chat:
            await _save_identity_snapshot(context.bot, chat)
            
            # OTOMATİK NSFW KORUMASINI AÇ
            db = load_db()
            db["nsfw_guard"] = True
            save_db(db)
            
            try:
                await context.bot.send_message(
                    chat.id, 
                    f"{EMOJI['shield']} <b>Report Protection aktif!</b>\n\n"
                    f"🛡 <b>+18, Silah, Korku ve Tehlikeli Medya Koruması otomatik olarak devreye alındı.</b>\n"
                    f"Bu grupta koruma kalkanı aktif. İyi sohbetler!", 
                    parse_mode="HTML"
                )
            except Exception:
                pass
    elif new_status in ("left", "kicked"):
        db = load_db()
        if chat and str(chat.id) in db.get("identity_guard", {}):
            db["identity_guard"].pop(str(chat.id), None)
            save_db(db)

# ============ BUTON YARDIMCISI ============
def make_button(text: str, callback_data: str, style: str = "primary", emoji: str = None):
    """
    Renkli ve premium emojili buton oluşturucu.
    style: 'primary' (mavi), 'success' (yeşil), 'danger' (kırmızı)
    emoji: Standart emoji karakteri (ör: '👤')
    """
    kwargs = {"text": text, "callback_data": callback_data, "style": style}
    if emoji:
        eid = get_emoji_id(emoji)
        if eid:
            kwargs["icon_custom_emoji_id"] = eid
    try:
        return InlineKeyboardButton(**kwargs)
    except TypeError:
        fallback_kwargs = {"text": f"{emoji} {text}" if emoji else text, "callback_data": callback_data}
        return InlineKeyboardButton(**fallback_kwargs)

# ============ HESAP EKLEME (TEK HANDLER) ============
async def handle_account_creation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Hesap ekleme akışını tek bir fonksiyonda yönetir."""
    global app_pyro, calls
    
    state = context.user_data.get('add_account_state')
    if not state:
        return # Bu bir hesap ekleme mesajı değil
    
    text = update.message.text.strip()
    
    if state == 'api_id':
        try: 
            context.user_data['api_id'] = int(text)
        except ValueError:
            await update.message.reply_html(f"{EMOJI['cross']} <b>Geçersiz API ID. Lütfen sadece rakam girin:</b>")
            return
        context.user_data['add_account_state'] = 'api_hash'
        await update.message.reply_html(f"{EMOJI['link']} <b>Lütfen API Hash girin:</b>")
        
    elif state == 'api_hash':
        context.user_data['api_hash'] = text
        context.user_data['add_account_state'] = 'phone'
        await update.message.reply_html(f"{EMOJI['user']} <b>Lütfen Telefon Numarasını girin (+905...):</b>")
        
    elif state == 'phone':
        phone = text
        context.user_data['phone'] = phone
        await update.message.reply_html(f"{EMOJI['hourglass']} <b>Bağlanıyor, lütfen bekleyin...</b>")
        client = Client(f"session_{phone}", api_id=context.user_data['api_id'], api_hash=context.user_data['api_hash'], in_memory=True)
        await client.connect()
        try:
            sent_code = await client.send_code(phone)
            context.user_data['phone_code_hash'] = sent_code.phone_code_hash
            context.user_data['client'] = client
            context.user_data['add_account_state'] = 'code'
            await update.message.reply_html(f"{EMOJI['speech']} <b>Lütfen Telegram'dan gelen doğrulama kodunu girin:</b>")
        except Exception as e:
            await client.disconnect()
            context.user_data['add_account_state'] = None
            await update.message.reply_html(f"{EMOJI['cross']} <b>Kod gönderilemedi:</b> <i>{e}</i>")
            
    elif state == 'code':
        code = text
        client = context.user_data.get('client')
        try:
            await client.sign_in(context.user_data['phone'], context.user_data['phone_code_hash'], code)
        except SessionPasswordNeeded:
            context.user_data['add_account_state'] = '2fa'
            await update.message.reply_html(f"{EMOJI['lock']} <b>İki Adımlı Doğrulama (2FA) şifrenizi girin:</b>")
            return
        except Exception as e:
            await update.message.reply_html(f"{EMOJI['cross']} <b>Giriş başarısız:</b> <i>{e}</i>")
            await client.disconnect()
            context.user_data['add_account_state'] = None
            return
        
        # Başarılı giriş
        session_string = await client.export_session_string()
        db = load_db()
        db["user_sessions"][str(update.effective_user.id)] = session_string
        save_db(db)
        await client.disconnect()
        context.user_data['add_account_state'] = None
        await update.message.reply_html(f"{EMOJI['check']} <b>Hesap başarıyla eklendi ve kaydedildi! Artık /oynat komutunu kullanabilirsiniz.</b>")
        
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

    elif state == '2fa':
        password = text
        client = context.user_data.get('client')
        try:
            await client.check_password(password)
            session_string = await client.export_session_string()
            db = load_db()
            db["user_sessions"][str(update.effective_user.id)] = session_string
            save_db(db)
            await client.disconnect()
            context.user_data['add_account_state'] = None
            await update.message.reply_html(f"{EMOJI['check']} <b>Hesap başarıyla eklendi ve kaydedildi! Artık /oynat komutunu kullanabilirsiniz.</b>")
            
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
            await update.message.reply_html(f"{EMOJI['cross']} <b>2FA başarısız:</b> <i>{e}</i>")
            await client.disconnect()
            context.user_data['add_account_state'] = None

# ============ YENİ EKLENEN FİLTRE SINIFI ============
class AddingAccountFilter(BaseFilter):
    """Veritabanı yerine context.user_data üzerinden hesap ekleme modunu kontrol eder."""
    async def filter(self, message: Message, context: ContextTypes.DEFAULT_TYPE) -> bool:
        if not context or not context.user_data:
            return False
        return context.user_data.get('add_account_state') is not None

is_adding_account = AddingAccountFilter()
# ======================================================

# ============ BAŞLANGIÇ ============
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if chat.type != "private":
        try: await msg.reply_html(f"{EMOJI['crown']} <b>REPORT PROTECTION aktif.</b>\n<i>Komutlar için /help yazın. Menü sadece DM'de açılır.</i>")
        except Exception: pass
        return
    asyncio.create_task(cache_user(user))
    text = f"{EMOJI['globe']} <b>REPORT PROTECTION</b>\n\n<i>Lütfen dil seçin / Please select your language:</i>"
    
    kb = InlineKeyboardMarkup([
        [
            make_button("Türkçe", "lang_tr", style="primary", emoji="🇹🇷"),
            make_button("English", "lang_en", style="success", emoji="🇬🇧")
        ]
    ])
    await msg.reply_html(text, reply_markup=kb)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    lang = get_user_lang(uid_of(update))
    if lang == "tr":
        text = (f"{EMOJI['info']} <b>Komutlar</b>\n\n"
                f"{EMOJI['lock']} <code>/lock text</code> — Metin kilidi\n"
                f"{EMOJI['key']} <code>/unlock text</code> — Metin kilidini aç\n"
                f"{EMOJI['speech']} <code>/filter (kelime) (cevap)</code> — Filtre ekle\n"
                f"{EMOJI['trash']} <code>/stop (kelime)</code> — Filtre sil\n"
                f"{EMOJI['clipboard']} <code>/filters</code> — Filtre listesi\n"
                f"{EMOJI['block']} <code>/ban</code> <code>/unban</code>\n"
                f"{EMOJI['mute']} <code>/mute</code> <code>/unmute</code>\n"
                f"{EMOJI['user']} <code>/info</code>\n"
                f"{EMOJI['trash']} <code>/temizle</code> — Tüm mesajları sil\n"
                f"{EMOJI['music']} <code>/oynat</code> <code>/oynatver</code>\n"
                f"{EMOJI['scream']} <code>/report (mesaj)</code>\n"
                f"{EMOJI['camera_flash']} <code>/blockmedia</code> — Medya yasakla\n"
                f"{EMOJI['block']} <code>/block</code> <code>/unblock</code> <code>/blocklist</code>\n"
                f"{EMOJI['link']} <code>/blocklink</code>\n"
                f"{EMOJI['bolt']} <code>/unmessageediting</code>")
    else:
        text = (f"{EMOJI['info']} <b>Commands</b>\n\n"
                f"{EMOJI['lock']} <code>/lock text</code>\n"
                f"{EMOJI['key']} <code>/unlock text</code>\n"
                f"{EMOJI['speech']} <code>/filter (word) (reply)</code>\n"
                f"{EMOJI['trash']} <code>/stop (word)</code>\n"
                f"{EMOJI['clipboard']} <code>/filters</code>\n"
                f"{EMOJI['block']} <code>/ban</code> <code>/unban</code>\n"
                f"{EMOJI['mute']} <code>/mute</code> <code>/unmute</code>\n"
                f"{EMOJI['user']} <code>/info</code>\n"
                f"{EMOJI['trash']} <code>/temizle</code> — Delete all messages\n"
                f"{EMOJI['music']} <code>/oynat</code> <code>/oynatver</code>\n"
                f"{EMOJI['scream']} <code>/report (message)</code>\n"
                f"{EMOJI['camera_flash']} <code>/blockmedia</code> — Block media\n"
                f"{EMOJI['block']} <code>/block</code> <code>/unblock</code> <code>/blocklist</code>\n"
                f"{EMOJI['link']} <code>/blocklink</code>\n"
                f"{EMOJI['bolt']} <code>/unmessageediting</code>")
    try: await msg.reply_html(text)
    except Exception: pass

# ============ SNAPSHOT ============
async def snapshot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html(f"{EMOJI['warning']} <b>Sadece grup/kanalda çalışır.</b>")
        return
    if not await is_admin(chat, uid): # snapshot için admin yeterli, creator şart değil
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    guard = db.get("identity_guard", {})
    guard.pop(str(chat.id), None)
    db["identity_guard"] = guard
    save_db(db)
    ok = await _save_identity_snapshot(context.bot, chat, force=True)
    if not ok:
        await msg.reply_html(f"{EMOJI['cross']} <b>Snapshot alınamadı. Bot admin mi?</b>")
        return
    fresh = load_db().get("identity_guard", {}).get(str(chat.id), {})
    await msg.reply_html(f"{EMOJI['check']} <b>Snapshot yenilendi.</b>\n📌 <i>{fresh.get('title', '')}</i>\n📸 <i>{'Fotoğraf: VAR' if fresh.get('photo_id') else 'Fotoğraf: YOK'}</i>")

# ============ LOCK / UNLOCK ============
async def lock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kullanım:</b> <code>/lock text</code>")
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
            await msg.reply_html(f"{EMOJI['lock']} <b>Metin kilidi AKTİF!</b>")
        except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Hata:</b> <i>{e}</i>")
    elif target == "all":
        try:
            await chat.set_permissions(ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False, can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False, can_add_web_page_previews=False))
            locks[chat_id] = True
            db["text_locks"] = locks
            save_db(db)
            await msg.reply_html(f"{EMOJI['lock']} <b>Her şey kilitlendi!</b>")
        except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Hata:</b> <i>{e}</i>")
    else: await msg.reply_html(f"{EMOJI['warning']} <b>Geçersiz hedef.</b>")

async def unlock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kullanım:</b> <code>/unlock text</code>")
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
            await msg.reply_html(f"{EMOJI['key']} <b>Kilit açıldı!</b>")
        except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Hata:</b> <i>{e}</i>")
    else: await msg.reply_html(f"{EMOJI['warning']} <b>Geçersiz hedef.</b>")

# ============ FİLTRE (REGEX DESTEKLİ) ============
async def filter_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if len(context.args) < 2:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kullanım:</b> <code>/filter (kelime) (cevap)</code>\n<i>Regex kullanabilirsiniz. Ör: <code>/filter ^/test.* test engellendi</code></i>")
        return
    trigger = context.args[0].strip()
    reply_text = " ".join(context.args[1:]).strip()
    if not trigger or not reply_text:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kelime ve cevap boş olamaz.</b>")
        return
    try:
        re.compile(trigger) # Regex kontrolü
    except re.error:
        await msg.reply_html(f"{EMOJI['warning']} <b>Geçersiz Regex deseni! Lütfen kontrol edin.</b>")
        return
    
    db = load_db()
    filters_db = db.get("filters", {})
    chat_id = str(chat.id)
    filters_db.setdefault(chat_id, {})
    filters_db[chat_id][trigger] = reply_text
    db["filters"] = filters_db
    save_db(db)
    await msg.reply_html(f"{EMOJI['speech']} <b>Regex Filtre eklendi:</b> <code>{trigger}</code>")

async def stop_filter_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    if not context.args:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kullanım:</b> <code>/stop (kelime)</code>")
        return
    trigger = " ".join(context.args).strip()
    db = load_db()
    filters_db = db.get("filters", {})
    chat_id = str(chat.id)
    chat_filters = filters_db.get(chat_id, {})
    if trigger in chat_filters:
        del chat_filters[trigger]
        db["filters"] = filters_db
        save_db(db)
        await msg.reply_html(f"{EMOJI['check']} <b>Filtre silindi:</b> <code>{trigger}</code>")
    else: await msg.reply_html(f"{EMOJI['warning']} <b>Böyle bir filtre yok:</b> <code>{trigger}</code>")

async def filters_list_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    db = load_db()
    chat_id = str(chat.id)
    chat_filters = db.get("filters", {}).get(chat_id, {})
    if not chat_filters:
        await msg.reply_html(f"{EMOJI['clipboard']} <b>Henüz filtre yok.</b>")
        return
    lines = [f"🔸 <code>{k}</code> → <i>{v}</i>" for k, v in chat_filters.items()]
    await msg.reply_html(f"{EMOJI['clipboard']} <b>Filtre Listesi (Regex Destekli)</b>\n\n" + "\n".join(lines))

# ============ BAN / UNBAN / MUTE / UNMUTE ============
async def ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, rem = await resolve_target(msg, context.args, context)
    if not tid:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kullanıcı bulunamadı.</b>")
        return
    d_str = rem[0] if rem else None
    try:
        if d_str:
            delta = parse_duration(d_str)
            if not delta:
                await msg.reply_html(f"{EMOJI['warning']} <b>Geçersiz süre.</b>")
                return
            await context.bot.ban_chat_member(chat.id, tid, until_date=now_utc() + delta)
            await msg.reply_html(f"{EMOJI['block']} <b>Kullanıcı {d_str} süreyle banlandı!</b>")
        else:
            await context.bot.ban_chat_member(chat.id, tid)
            await msg.reply_html(f"{EMOJI['block']} <b>Kullanıcı kalıcı olarak banlandı!</b>")
    except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Error:</b> <i>{e}</i>")

async def unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, _ = await resolve_target(msg, context.args, context)
    if tid:
        try:
            await chat.unban_member(tid, only_if_banned=True)
            await msg.reply_html(f"{EMOJI['check']} <b>Kullanıcının banı kaldırıldı!</b>")
        except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Error:</b> <i>{e}</i>")
    else: await msg.reply_html(f"{EMOJI['warning']} <b>Kullanıcı bulunamadı.</b>")

async def mute_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, rem = await resolve_target(msg, context.args, context)
    if not tid:
        await msg.reply_html(f"{EMOJI['warning']} <b>Hedef belirtilmedi.</b>")
        return
    d_str = rem[0] if rem else None
    perms = ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False, can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False)
    try:
        if d_str:
            delta = parse_duration(d_str)
            if not delta:
                await msg.reply_html(f"{EMOJI['warning']} <b>Geçersiz süre.</b>")
                return
            await chat.restrict_member(tid, permissions=perms, until_date=now_utc() + delta)
            await msg.reply_html(f"{EMOJI['mute']} <b>Kullanıcı {d_str} süreyle susturuldu!</b>")
        else:
            await chat.restrict_member(tid, permissions=perms)
            await msg.reply_html(f"{EMOJI['mute']} <b>Kullanıcı kalıcı olarak susturuldu!</b>")
    except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Error:</b> <i>{e}</i>")

async def unmute_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type in ("private", "channel"):
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    tid, _ = await resolve_target(msg, context.args, context)
    if tid:
        perms = ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True, can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True)
        try:
            await chat.restrict_member(tid, permissions=perms)
            await msg.reply_html(f"{EMOJI['check']} <b>Susturma kaldırıldı!</b>")
        except Exception as e: await msg.reply_html(f"{EMOJI['cross']} <b>Error:</b> <i>{e}</i>")
    else: await msg.reply_html(f"{EMOJI['warning']} <b>Hedef belirtilmedi.</b>")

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
    text = f"{EMOJI['user']} <b>Kullanıcı Detayları</b>\n\n📝 <b>Ad:</b> <i>{first}</i>\n📄 <b>Soyad:</b> <i>{last if last else 'Yok'}</i>\n🌐 <b>Kullanıcı Adı:</b> <i>@{uname if uname else 'Yok'}</i>\n🆔 <b>ID:</b> <code>{tid}</code>\n💬 <b>Biyo:</b> <i>{bio}</i>"
    await msg.reply_html(text)

# ============ TEMİZLE (PYROGRAM İLE GELİŞMİŞ) ============
async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "private":
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut sadece gruplarda/kanallarda kullanılabilir.</b>")
        return
    if not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return

    db = load_db()
    session_string = db["user_sessions"].get(str(OWNER_ID))
    if not session_string or not HAS_VC:
        await msg.reply_html(f"{EMOJI['warning']} <b>Gelişmiş temizlik için önce admin panelinden bir hesap eklemelisiniz.</b>")
        return

    status = await msg.reply_html(f"{EMOJI['trash']} <b>Gelişmiş temizlik başlatıldı (Pyrogram)...</b>")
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
            
        await status.edit_text(f"{EMOJI['sparkles']} <b>Temizlik tamamlandı. Silinen: {deleted}</b>", parse_mode="HTML")
    except Exception as e:
        await status.edit_text(f"{EMOJI['cross']} <b>Hata:</b> <i>{str(e)[:200]}</i>", parse_mode="HTML")

# ============ REPORT ============
async def report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    if not context.args:
        await msg.reply_html(f"{EMOJI['warning']} <b>Kullanım:</b> <code>/report (mesajınız)</code>")
        return
    text = " ".join(context.args)
    now = time.time()
    if not hasattr(report_command, "_cooldowns"): report_command._cooldowns = {}
    if user.id in report_command._cooldowns and now - report_command._cooldowns[user.id] < 60:
        await msg.reply_html(f"{EMOJI['warning']} <b>Dakikada sadece 1 rapor gönderebilirsiniz!</b>")
        return
    report_command._cooldowns[user.id] = now
    admin_msg = f"{EMOJI['scream']} <b>YENİ RAPOR</b>\n\n👤 <b>Gönderen:</b> {user.mention_html()} (ID: <code>{user.id}</code>)\n💬 <b>Mesaj:</b>\n{text}"
    try:
        await context.bot.send_message(OWNER_ID, admin_msg, parse_mode="HTML")
        await msg.reply_html(f"{EMOJI['check']} <b>Raporunuz admine iletildi.</b>")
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
        await msg.reply_html(f"{EMOJI['warning']} <b>Yasaklamak için bir medyayı yanıtlayın (Fotoğraf, Video, PDF, Sticker vb.)</b>")
        return
    uid_media = get_media_unique_id(reply)
    if not uid_media:
        await msg.reply_html(f"{EMOJI['cross']} <b>Bu mesajda geçerli bir medya bulunamadı.</b>")
        return
    db = load_db()
    if uid_media not in db["blocked_media"]:
        db["blocked_media"].append(uid_media)
        save_db(db)
        await msg.reply_html(f"{EMOJI['check']} <b>Medya başarıyla yasaklandı! Tüm gruplarda anında silinecek.</b>")
    else: await msg.reply_html(f"{EMOJI['warning']} <b>Bu medya zaten yasaklı listesinde.</b>")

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
    await msg.reply_html(f"{EMOJI['block']} <b>'{w}' kelimesi yasaklandı!</b>")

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
        await msg.reply_html(f"{EMOJI['check']} <b>'{w}' engeli kaldırıldı!</b>")

async def blocklist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    db = load_db()
    lst = db.get("blocked_words", [])
    txt = "\n".join([f"🔸 <i>{x}</i>" for x in lst]) if lst else "<i>Liste boş.</i>"
    await msg.reply_html(f"{EMOJI['box']} <b>Yasaklı Kelimeler</b>\n\n{txt}")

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
    await msg.reply_html(f"{EMOJI['link']} <b>Link koruması:</b> <i>{st}</i>")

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
    await msg.reply_html(f"{EMOJI['bolt']} <b>Düzenleme engeli (Tüm üyeler):</b> <i>{st}</i>")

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
    await msg.reply_html(f"{EMOJI['shield']} <b>+18, Silah, Korku ve Tehlikeli Medya Filtresi:</b> <i>{st}</i>")

# ============ REKLAM (İSTİSNA: SADECE BOT SAHİBİ) ============
async def reklam_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    if chat.type == "channel":
        await msg.reply_html(f"{EMOJI['warning']} <b>Bu komut kanalda kullanılamaz.</b>")
        return
    if uid != OWNER_ID:
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    db = load_db()
    text = " ".join(context.args) if context.args else ""
    reply = msg.reply_to_message
    if not text and not reply:
        await msg.reply_html(f"{EMOJI['warning']} <b>İçerik belirtin.</b>")
        return
    stat = await msg.reply_html(f"{EMOJI['satellite_antenna']} <b>Güvenli yayın gönderiliyor...</b>")
    sent = 0
    for cid_str in list(db["chats"].keys()):
        try:
            cid = int(cid_str)
            me = await context.bot.get_chat_member(cid, context.bot.id)
            if me.status not in ("administrator", "creator"): continue
            if reply: await context.bot.copy_message(chat_id=cid, from_chat_id=chat.id, message_id=reply.message_id)
            else: await context.bot.send_message(chat_id=cid, text=f"{EMOJI['megaphone']} <b>Duyuru</b>\n\n<i>{text}</i>", parse_mode="HTML")
            sent += 1
            await asyncio.sleep(0.05)
        except Exception: pass
    await stat.edit_text(f"{EMOJI['check']} <b>Yayın iletildi. Hedef sayısı: <i>{sent}</i></b>", parse_mode="HTML")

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
    global app_pyro, calls
    msg = update.effective_message
    chat = update.effective_chat
    uid = uid_of(update)
    query = " ".join(context.args)
    if not query:
        await msg.reply_html(f"{EMOJI['warning']} <b>Şarkı adı yazın.</b>")
        return
    if chat.type != "private" and not await can_change_settings(chat, uid):
        await msg.reply_html(f"😏 <b>{denied_reply()}</b>")
        return
    wait = await msg.reply_html(f"{EMOJI['search']} <b>Aranıyor...</b>")
    try:
        ydl_opts = {'format': 'bestaudio/best', 'quiet': True, 'no_warnings': True, 'default_search': 'ytsearch1'}
        if YOUTUBE_COOKIES: ydl_opts["cookiefile"] = YOUTUBE_COOKIES
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query, download=False)
            if 'entries' in info: info = info['entries'][0]
            stream_url, title = info.get('url'), info.get('title')
        if not stream_url:
            await wait.edit_text(f"{EMOJI['cross']} <b>Şarkı bulunamadı.</b>", parse_mode="HTML")
            return
        db = load_db()
        db["songs_cache"][title] = info.get("webpage_url", "")
        save_db(db)
        
        session_string = db["user_sessions"].get(str(OWNER_ID))
        if not session_string or not HAS_VC:
            await wait.edit_text(f"{EMOJI['warning']} <b>Canlı sohbet özelliği kullanılamıyor. Lütfen admin panelinden hesap ekleyin.</b>", parse_mode="HTML")
            return

        if app_pyro is None or calls is None:
            app_pyro = Client("antispam_vc_dynamic", api_id=API_ID, api_hash=API_HASH, session_string=session_string, in_memory=True)
            calls = PyTgCalls(app_pyro)
            await app_pyro.start()
            await calls.start()

        await calls.play(chat.id, MediaStream(stream_url))
        await wait.edit_text(f"{EMOJI['music']} <b>Canlı Sohbete Katılındı!</b>\n\n🎤 <b>Çalıyor:</b> <i>{title}</i>", parse_mode="HTML")
    except Exception as e:
        await wait.edit_text(f"{EMOJI['cross']} <b>Error:</b> <i>{e}</i>", parse_mode="HTML")

async def oynatver_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    query = " ".join(context.args)
    if not query:
        await msg.reply_html(f"{EMOJI['warning']} <b>Şarkı adı yazın.</b>")
        return
    wait = await msg.reply_html(f"{EMOJI['music']} <b>Ses dosyası hazırlanıyor...</b>")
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
        else: await wait.edit_text(f"{EMOJI['cross']} <b>Dosya alınamadı.</b>", parse_mode="HTML")
    except Exception as e: await wait.edit_text(f"{EMOJI['cross']} <b>Error:</b> <i>{e}</i>", parse_mode="HTML")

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
                warn = await context.bot.send_message(chat.id, f"{EMOJI['bolt']} <b>{user.first_name}, çok hızlı mesaj atıyorsun!</b>", parse_mode="HTML")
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
                try:
                    if re.search(trigger, low, re.IGNORECASE): # REGEX ARAMA
                        try: await msg.reply_html(f"{EMOJI['speech']} <i>{reply_text}</i>")
                        except Exception: pass
                        break
                except re.error:
                    pass
                    
    # İÇERİK ANALİZİ VE ANINDA SİLME
    if not admin_st and db.get("nsfw_guard", True):
        threat_cat = await is_protected_threat(msg)
        if threat_cat:
            user_name = user.first_name
            try:
                await msg.delete() # ANINDA SİL
                # KİŞİYİ İSMİYLE VE KATEGORİYLE UYAR
                alert = await context.bot.send_message(
                    chat.id, 
                    f"{EMOJI['block']} <b>Dikkat {user_name}!</b>\n\n"
                    f"Gönderdiğin medya/mesaj <b>{threat_cat}</b> kategorisinde yasaklı içerik barındırıyor. "
                    f"Lütfen kurallara uyunuz. (Bu mesaj 5 saniye içinde silinecek)", 
                    parse_mode="HTML"
                )
                await asyncio.sleep(5)
                await alert.delete()
            except Exception: 
                pass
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
                try:
                    if re.search(trigger, low, re.IGNORECASE):
                        try: await context.bot.send_message(chat.id, f"{EMOJI['speech']} <i>{reply_text}</i>", parse_mode="HTML")
                        except Exception: pass
                        break
                except re.error: pass
    if db.get("nsfw_guard", True):
        threat_cat = await is_protected_threat(post)
        if threat_cat:
            try:
                await post.delete()
                alert = await context.bot.send_message(
                    chat.id, 
                    f"{EMOJI['block']} <b>Yasaklı İçerik ({threat_cat}) silindi. Lütfen kurallara uyunuz.</b>", 
                    parse_mode="HTML"
                )
                await asyncio.sleep(5)
                await alert.delete()
            except Exception: 
                pass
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
        threat_cat = await is_protected_threat(target)
        if threat_cat:
            asyncio.create_task(target.delete())

# ============ OTOMATİK HATA DÜZELTİCİ ============
async def auto_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(msg="Exception while handling an update:", exc_info=context.error)
    try:
        if update and hasattr(update, 'effective_message') and update.effective_message:
            await update.effective_message.reply_text("⚠️ Bir hata oluştu ama bot çalışmaya devam ediyor. Hata otomatik olarak yönetildi.")
        elif update and hasattr(update, 'callback_query') and update.callback_query:
            await update.callback_query.answer("⚠️ Bir hata oluştu, lütfen tekrar deneyin.", show_alert=True)
    except Exception:
        pass

# ============ CALLBACK & MENU ============
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    if query.message.chat.type != "private":
        try: await query.message.edit_text(f"{EMOJI['warning']} <b>Menü sadece DM'de kullanılabilir.</b>", parse_mode="HTML")
        except Exception: pass
        return
    user_id = query.from_user.id
    db = load_db()
    data = query.data
    if data == "lang_tr": set_user_lang(user_id, "tr"); data = "home"
    elif data == "lang_en": set_user_lang(user_id, "en"); data = "home"
    lang = get_user_lang(user_id)

    if data == "cmd_menu":
        text = (f"{EMOJI['info']} <b>Moderasyon Komutları</b>\n\n"
                f"{EMOJI['lock']} <code>/lock text</code> | {EMOJI['key']} <code>/unlock text</code>\n"
                f"{EMOJI['speech']} <code>/filter (kelime) (cevap)</code>\n"
                f"{EMOJI['trash']} <code>/stop (kelime)</code> | {EMOJI['clipboard']} <code>/filters</code>\n"
                f"{EMOJI['block']} <code>/ban</code> | <code>/unban</code>\n"
                f"{EMOJI['mute']} <code>/mute</code> | <code>/unmute</code>\n"
                f"{EMOJI['user']} <code>/info</code> | {EMOJI['trash']} <code>/temizle</code>\n"
                f"{EMOJI['music']} <code>/oynat</code> | <code>/oynatver</code>\n"
                f"{EMOJI['scream']} <code>/report (mesaj)</code>\n"
                f"{EMOJI['camera_flash']} <code>/blockmedia</code> (DM'de yanıtla)\n"
                f"{EMOJI['block']} <code>/block</code> | <code>/unblock</code> | <code>/blocklist</code>\n"
                f"{EMOJI['link']} <code>/blocklink</code> | {EMOJI['shield']} <code>/nsfw</code>\n"
                f"{EMOJI['bolt']} <code>/unmessageediting</code>\n"
                f"{EMOJI['megaphone']} <code>/reklam</code>") if lang == "tr" else (f"{EMOJI['info']} <b>Moderation Commands</b>\n\n"
                f"{EMOJI['lock']} <code>/lock text</code> | {EMOJI['key']} <code>/unlock text</code>\n"
                f"{EMOJI['speech']} <code>/filter (word) (reply)</code>\n"
                f"{EMOJI['trash']} <code>/stop (word)</code> | {EMOJI['clipboard']} <code>/filters</code>\n"
                f"{EMOJI['block']} <code>/ban</code> | <code>/unban</code>\n"
                f"{EMOJI['mute']} <code>/mute</code> | <code>/unmute</code>\n"
                f"{EMOJI['user']} <code>/info</code> | {EMOJI['trash']} <code>/temizle</code>\n"
                f"{EMOJI['music']} <code>/oynat</code> | <code>/oynatver</code>\n"
                f"{EMOJI['scream']} <code>/report (message)</code>\n"
                f"{EMOJI['camera_flash']} <code>/blockmedia</code> (reply in DM)\n"
                f"{EMOJI['block']} <code>/block</code> | <code>/unblock</code> | <code>/blocklist</code>\n"
                f"{EMOJI['link']} <code>/blocklink</code> | {EMOJI['shield']} <code>/nsfw</code>\n"
                f"{EMOJI['bolt']} <code>/unmessageediting</code>\n"
                f"{EMOJI['megaphone']} <code>/reklam</code>")
        kb = InlineKeyboardMarkup([
            [make_button("Ana Menü", "home", style="danger", emoji="🏠")]
        ])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "sec_menu":
        l_st = "Aktif" if db.get("block_link") else "Kapalı"
        e_st = "Aktif" if db.get("unmessage_editing") else "Kapalı"
        n_st = "Aktif" if db.get("nsfw_guard", True) else "Kapalı"
        text = (f"{EMOJI['shield']} <b>REPORT PROTECTION Paneli</b>\n\n"
                f"🛑 <b>Savunma Kalkanı:</b> <i>Aktif</i>\n"
                f"⚡ <b>Anti-Flood:</b> <i>Aktif (5sn / 5 Msg)</i>\n"
                f"{EMOJI['shield']} <b>+18, Silah ve Tehlikeli Medya:</b> <i>{n_st}</i>\n"
                f"{EMOJI['link']} <b>Link Engeli:</b> <i>{l_st}</i>\n"
                f"📝 <b>Düzenleme Engelleyici (Tüm Üyeler):</b> <i>{e_st}</i>\n"
                f"{EMOJI['shield']} <b>Kimlik Koruması:</b> <i>{len(db.get('identity_guard', {}))} chat</i>\n"
                f"{EMOJI['block']} <b>Yasaklı Medya Sayısı:</b> <i>{len(db.get('blocked_media', []))}</i>")
        kb = InlineKeyboardMarkup([
            [make_button("Ana Menü", "home", style="danger", emoji="🏠")]
        ])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "stats_menu":
        text = (f"{EMOJI['chart']} <b>Sistem Belleği</b>\n\n"
                f"👥 <b>Kayıtlı Kullanıcı:</b> <i>{len(db.get('users', {}))}</i>\n"
                f"{EMOJI['globe']} <b>Kayıtlı Grup/Kanal:</b> <i>{len(db.get('chats', {}))}</i>\n"
                f"{EMOJI['music']} <b>Önbellekteki Şarkı:</b> <i>{len(db.get('songs_cache', {}))}</i>\n"
                f"{EMOJI['shield']} <b>Kimlik Koruması:</b> <i>{len(db.get('identity_guard', {}))} chat</i>\n"
                f"{EMOJI['block']} <b>Yasaklı Medya Sayısı:</b> <i>{len(db.get('blocked_media', []))}</i>")
        kb = InlineKeyboardMarkup([
            [make_button("Ana Menü", "home", style="danger", emoji="🏠")]
        ])
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "home":
        user = query.from_user
        text = f"{EMOJI['crown']} <b>REPORT PROTECTION Aktif</b>\n\n<i>Hoş geldin {user.first_name}! Grup ve kanal savunma kalkanı devreye alındı.</i>" if lang == "tr" else f"{EMOJI['crown']} <b>REPORT PROTECTION Active</b>\n\n<i>Welcome {user.first_name}! Group and channel defense shield enabled.</i>"
        
        b1_text = "Komut Menüsü" if lang == "tr" else "Command Menu"
        b2_text = "Koruma Durumu" if lang == "tr" else "Protection Status"
        b3_text = "Sistem Belleği" if lang == "tr" else "System Memory"
        
        b1 = make_button(b1_text, "cmd_menu", style="primary", emoji="🛠")
        b2 = make_button(b2_text, "sec_menu", style="success", emoji="🛡")
        b3 = make_button(b3_text, "stats_menu", style="danger", emoji="📊")
        
        kb_buttons = [
            [b1, b2],
            [b3]
        ]
        
        if user_id == OWNER_ID:
            kb_buttons.insert(0, [make_button("Hesap Ekle", "add_account", style="success", emoji="👤")])
            
        kb = InlineKeyboardMarkup(kb_buttons)
        try: await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception: pass

    elif data == "add_account":
        await query.message.edit_text(f"{EMOJI['user']} <b>Lütfen API ID girin:</b>", parse_mode="HTML")
        context.user_data['add_account_state'] = 'api_id'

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
    global app_pyro, calls
    if not BOT_TOKEN:
        print("HATA: BOT_TOKEN boş.")
        sys.exit(1)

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
    
    # OTOMATİK HATA DÜZELTİCİYİ EKLE
    app.add_error_handler(auto_error_handler)
    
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

    app.add_handler(ChatMemberHandler(chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(callback_handler))
    
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & is_adding_account, handle_account_creation))
    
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
