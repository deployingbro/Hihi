import asyncio
import logging
import random
import time
import re
from datetime import datetime
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler
)
from telegram.constants import ParseMode, ChatMemberStatus
import aiohttp

# ============ AYARLAR ============
BOT_TOKEN = "8805611364:AAGrJX1rPCt6m2GpF8VXuMNLZG9ADsi42KA" # Görseldeki yeni token
ADMIN_ID = 8913966694

CHANNEL_ID = -1003947388912
CHANNEL_LINK = "https://t.me/+3A7s7kVfaoMxYjM0"
CHANNEL_NAME = "Vantorium Team #krallik"

GROUP_ID = -1004443368027
GROUP_LINK = "https://t.me/vantoriumchat"
GROUP_NAME = "Vantorium Team #krallik Sohbet"

NUMBERS_API = "https://numberpanel.tech/api/lifetime"
SMS_API = "http://194.238.28.236:8000/container"

# ============ PREMIUM EMOJILER ============
PREMIUM = {
    "🇺🇿": "5451985980363906293", "👩‍🚀": "5429092129638980960", "👨‍💼": "5429546348200337444",
    "🏖": "5429254496582639310", "☺": "6298394017155516458", "👨‍💻": "5444965061749644170",
    "⚜": "6215194556397260680", "🤩": "6091119969192384900", "📷": "6269159312937981739",
    "🕊": "6120794284787502425", "📞": "5453965363286925977", "☀": "5274141151392179118",
    "❓": "6206306186002698906", "🎥": "5260291556899831755", "💦": "5260713314098362314",
    "🚨": "5260750418320836046", "🆕": "6271315261966520732", "😈": "6120806499674492772",
    "💞": "5260276176621943377", "🩵": "5321167461280662157", "🎤": "5321004106494526877",
    "❎": "6269355257935958587", "👀": "6120886321641689477", "🙂": "6296400014163838663",
    "🛍": "6269085044363498231", "❗": "6217519860281249464", "‼": "6269325223229658407",
    "⁉": "6269083884722328380", "🔽": "6293928470938390953", "🔼": "6269197658405999856",
    "💵": "6192940535540354545", "🫦": "6269230643754832867", "🤫": "6269420172071670681",
    "🆒": "6170120369274358018", "🔔": "6293903989624804646", "💯": "6296586935435530452",
    "🔜": "6271373175305540829", "🍽": "6244501154072368012", "📣": "6217507701228834325",
    "🌛": "6244609189679731707", "🔝": "6271295273188726314", "1⃣": "5305763715692377402",
    "2⃣": "5307907239380528763", "3⃣": "5305783000095537258", "🪶": "6242011198322119983",
    "🎩": "6240088109535467051", "❣": "6192825207078523687", "🔤": "6151958460113096778",
    "🔮": "6235361334817464637", "🕯": "6237680784661027514", "🇯🇴": "6237930648678440568",
    "🥃": "6120464813551260125", "⌚": "6237951208686886271", "🍭": "6237581029750610380",
    "🏡": "6239846277106898871", "🥚": "6237800150392119554", "🐍": "5765002595600963236",
    "🎇": "6239785052348095215", "🍏": "5350556204500263431", "🍎": "6271264890590073815",
    "💤": "5350404510550335262", "🏃‍♂": "5350710934992069206", "🌙": "5350494198057412369",
    "✈": "6120795006342009113", "🖼": "6269412303691585040", "⚙": "5039808285478224750",
    "✨": "6296199546565301986", "🏠": "6287333711864143316", "💻": "5350374755016909685",
    "🔇": "6296594765160910408", "🛌": "6269549532191682156", "🎮": "5319120041780726017",
    "😂": "6086977211242388100", "✍": "5350337715218949216", "🛡": "5197288647275071607",
    "🪫": "5370688996844249600", "🔋": "6269442699175139309", "💧": "5371058888017715839",
    "🌀": "6269225129016824906", "♾": "6120721519451574392", "🧠": "6120687391641440754",
    "🤔": "6122759597397643017", "❄": "5370862723976405092", "🟠": "5415911411878469764",
    "😎": "6217686187184754146", "🌟": "6086967775199238536", "😁": "6122648555313171965",
    "❤‍🔥": "6271496672795168606", "👍": "6122785564769915622", "😬": "6215060802525729284",
    "✔": "6217721388736712699", "🗓": "5274055917766202507", "🤑": "6149924939127329092",
    "🦁": "6237585380552480043", "➡": "6120393512799178325", "↪": "6235234890980269200",
    "☄": "6123040393769521180", "😒": "6120706182123360381", "🐬": "6237490543379619005",
    "🦖": "6235524376070984680", "👼": "6235332768989976110", "⏩": "6235307467337635626",
    "🤡": "6235447586350699315", "👻": "6120459079769919827", "🚦": "6235553568963696976",
    "🚬": "6120680030067495201", "👏": "6235289248086365655", "🔲": "6235285623133968567",
    "🟦": "6235439400143034173", "🟢": "5192812028632274956", "🐦": "5431900484199783449",
    "🟥": "6269407523392983630", "😶": "6235251284870435787", "🗿": "6122681197064623018",
    "🍂": "6120916334873153887", "🥂": "6235275083284223858", "🌕": "6237718408574539239",
    "🍾": "6235635353730946325", "📉": "6269516224720278809", "🌹": "6102617459204822706",
    "🔫": "6120482173809070536", "👆": "6161166474858730868", "🙏": "6120432682900918474",
    "🥳": "6217410570543435341", "🕐": "5814212947899059780", "#⃣": "6147910582285639579",
    "🌎": "5224450179368767019", "📤": "5445355530111437729", "📄": "6224161941305169199",
    "📥": "5433811242135331842", "📛": "5370695190187105084", "🌿": "5397610882647741167",
    "🎨": "5431456208487716895", "🛑": "6325507973896472524", "👋": "6026306335715365949",
    "🤕": "6325636152900453913", "❤": "5287446418909328171", "💙": "5285528007342058142",
    "💚": "5287724290408477329", "💛": "5287501467505161665", "💜": "5287590605256418477",
    "🧡": "5287614480979618146", "🖤": "5287447767529055897", "🤍": "5287767360340519834",
    "🤎": "5285242409196741959", "💕": "5284987172175246592", "💖": "5287448931465194557",
    "💗": "5287503091002794719", "💘": "5287249000737564644", "💔": "5285051678289063571",
    "💓": "5285273758163038115", "💎": "5042050649248760772", "⭐": "4981032847738406684",
    "🦋": "5287474383441390368", "☹": "5287450700991720181", "🍬": "5287389347383897591",
    "✅": "5039793437776282663", "❌": "6224185666704511761", "🔥": "6221958163520819301",
    "⚡": "5042334757040423886", "💳": "6192895915125116350", "💠": "6192532968913767492",
    "📝": "5444860552310457690", "🌐": "6217776222584179897", "📊": "5042290883949495533",
    "📦": "5854908544712707500", "📋": "5042050649248760772", "⏳": "5319190934510904031",
    "🚀": "6231283430873635587", "💡": "5301275719681190738", "📈": "6244492465353529537",
    "🔢": "6235257207630338543", "🔌": "5364052602357044385", "🆓": "6203750195130274981",
    "👑": "5039727497143387500", "🔍": "6206139863394162614", "⏱": "5303243514782443814",
    "💥": "6120742083754988398", "🆔": "6035239240625820254", "👤": "6102856637343600044",
    "📅": "6213192311363342410", "🔄": "5041837837914211014", "🏦": "5303159080020372094",
    "🥰": "6120953460570460166", "😱": "6120511091823874486", "🔷": "6150159998392472064",
    "🔑": "5454386656628991407", "📆": "5454074580010295588", "👥": "5372926953978341366",
    "🥕": "5116599934203724812", "🌳": "5305346287820895195", "🦉": "5123344136665039833",
    "🍑": "5258121851091043775", "💪": "6269240200057065969", "🌝": "5404494035891023578",
    "📁": "6147910582285639579", "ℹ": "5861792677208528033", "💀": "6122735807573789902",
    "📢": "5780405967527089720", "💰": "5039789890133296083", "🔘": "5219901967916084166",
    "🔗": "5042101437237036298", "👇": "6147439566107186310", "📌": "6147915796375935782",
    "💸": "6086742169157114816", "🎉": "5039529134078821602", "🎁": "5039823300683891773",
    "🚫": "5039671744172917707", "🛒": "6188026942629874549", "🔧": "4904936030232117798",
    "⛔": "5954107450138304985", "🥲": "6120844364106174811", "☠": "6120897827859075223",
    "📸": "6231107453178611892", "💬": "5447510826304959724", "😺": "5118590136149345664",
    "🌍": "5303440357428586778", "🔹": "6120653847946858913", "📹": "6294056533978256325",
    "📡": "5256134032852278918", "📍": "6235576525563895420", "🔐": "5350619413533958825",
    "🎯": "5350460637182993292", "🤖": "5355051922862653659", "🤵": "5445174334031166029",
    "⏸": "5258113901106580375", "▶": "6217462750101113987", "✉": "5444860552310457690",
    "🛰": "5447602197439218445", "🩺": "5444931419270839381", "🎚": "6122690796316529045",
    "📐": "5444931419270839381", "🏓": "5219943216781995020", "🔎": "5429571366384842791",
    "📭": "5444860552310457690", "📩": "5444860552310457690", "🔻": "6255738287462288807",
    "🏛": "5303159080020372094", "🏪": "5208573502046610594", "📖": "5444860552310457690",
    "🗂": "5447408120752013199", "🔁": "5454245266305604993", "🧭": "6233326134499477163",
    "🤬": "6122742804075515400", "🏏": "6120922936237887899", "🖐": "6120878569225719661",
    "😜": "6120564207684424205", "🥵": "6120823267226817240", "🏵": "6120660174433685452",
    "❔": "6123195798571192930", "🎂": "6120941035230072875", "🙋": "6217705961214185208",
    "💌": "6217662152547766453", "😋": "6217417515505553046", "😓": "6215201222186504195",
    "🤨": "6217585788029243171", "🌺": "6150216099255292006", "👛": "6152025410063306888",
    "©": "6149833649597453201", "☕": "6089065106514123273", "😢": "6296341890371422476",
    "😄": "6217259795716509492", "🗺": "6233101473350158283", "😊": "6217610733199299120",
    "😃": "6120586382600572861", "🔺": "6255793039705377676", "➕": "6120625823285251747",
    "✖": "6232982631605077725", "😀": "6298599647304746497", "🤠": "6298540449770506365",
    "🧐": "6122821423451869694", "👩‍🚒": "6298452746538321740", "🇮🇳": "6186109523200053022",
    "😑": "6104827683735078900", "😆": "6120822472657867538", "🕺": "6105135237753210602",
    "0⃣": "6217518129409429336", "6⃣": "6221746649266391336", "🫶": "6298454498884978957",
    "💫": "6255705323588290387", "😘": "6298321174510175872", "🍄": "6102848541330249485",
    "🧧": "6188124296653573591", "😉": "6122949727009902469", "🎟": "6190651597144461028",
    "💴": "6192643001680923894", "➿": "6192757110372044507", "🍼": "6122730271360946438",
    "😅": "6120952356763865136", "🚩": "6122772353450513089", "🤪": "6123154893302664652",
    "🤣": "6120503378062610525", "👹": "6120912366323372060", "😕": "6217489679546061357",
    "🫣": "6217448456449953075", "🥸": "6120403485713240823", "⛈": "6122784297754562671",
    "🔡": "6120918546781311412", "🐈‍⬛": "6122849095926157453", "👺": "6120915480174661950",
    "💊": "6120420098646741263", "🤟": "6122706550256570631", "🤯": "6120428916214600679",
    "😩": "6120457606596138064", "😐": "6120900718372066162", "📱": "6122883069117469256",
    "🥺": "6217351025116844106", "🙁": "6123077085675130174", "😠": "6120624852622642650",
    "🔸": "6120950917949820631", "✌": "6120576998097031526", "🔒": "5355051922862653659",
    "😮": "6217333213887467674", "🕷": "6271789847262794913", "🃏": "6269504804402238187",
    "🥇": "6269283970068779695", "🥈": "6269089377985500798", "🥉": "6269425154233734007",
    "👎": "6271521295842677109", "🆗": "6271322417382037300", "⬅": "6123107313654960925",
    "⬆": "6296484719508852786", "⬇": "6120575357419524440", "🤝": "6122854391620832944",
    "🗝": "6271515214168986339", "🎛": "6271285755541197273", "🗑": "6269406359456846873",
    "💍": "6102555792064386359", "🔛": "6271412787788910796", "☑": "6104973532234516855",
    "🪙": "6294131764625413083", "🎄": "6294224574573712379", "🏆": "6296443771290653086",
    "4⃣": "5305255243104138538", "5⃣": "5305288155438526869", "7⃣": "6220028211376425519",
    "9⃣": "6222084349659973777", "8⃣": "6222219718439209089", "👌": "6296466637696537883",
    "📧": "6296223684281504620", "📲": "6296511099197984944", "👾": "6294024630961184230",
    "💣": "6296470906894029416", "👈": "6293831782634624024", "😡": "6123030506754805624",
    "🥹": "6298817866003122559", "😍": "6086978121775456234", "😚": "6298298582982199311",
    "😥": "6298333093044422573", "👽": "6298566954013689358", "🌚": "6123069097035959979",
    "😔": "6123205406413033871", "👁": "6220029508456548253", "🐺": "6220014823963363136",
    "🐱": "6222091698349017452", "🐹": "6219810752887262728", "🐋": "6219882697884436514",
    "😴": "6217653060102001095", "😇": "6298292943690139437", "😭": "6122950087787155667",
    "🔵": "6256052494384760637", "🟣": "5415990168693776118", "🩷": "6123125485661591081",
    "🔴": "5042042652019655612", "🟡": "6152099532608901223", "⚪": "5415586905624420894",
    "⚫": "5418186099572874916", "🔂": "5415764425212698514",
}

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
log = logging.getLogger("otpbot")

# ============ HEADERS (API Korumasını Aşmak İçin) ============
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://numberpanel.tech/",
    "Origin": "https://numberpanel.tech"
}

# ============ PREMIUM EMOJI HELPER ============
def pe(emoji: str) -> str:
    eid = PREMIUM.get(emoji)
    if eid:
        return f'<tg-emoji emoji-id="{eid}">{emoji}</tg-emoji>'
    return emoji

# ============ STATE ============
used_numbers = set()      
numbers_pool = []         
user_sessions = {}        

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
        [InlineKeyboardButton(f"{CHANNEL_NAME} (Zorunlu)", url=CHANNEL_LINK)],
        [InlineKeyboardButton(f"{GROUP_NAME} (İsteksiz)", url=GROUP_LINK)],
        [InlineKeyboardButton(f"{pe('🔄')} Kontrol Et", callback_data="check_join")],
    ])

# ============ API ============
async def fetch_numbers():
    global numbers_pool
    try:
        async with aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20)) as s:
            async with s.get(NUMBERS_API) as r:
                data = await r.json(content_type=None)
            items = []
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                for k in ("numbers", "data", "result", "items"):
                    if k in data and isinstance(data[k], list):
                        items = data[k]
                        break
            parsed = []
            for it in items:
                if isinstance(it, str):
                    parsed.append({"number": it})
                elif isinstance(it, dict):
                    num = it.get("number") or it.get("phone") or it.get("msisdn")
                    if num:
                        parsed.append({"number": str(num), "raw": it})
            numbers_pool = [p for p in parsed if p["number"] not in used_numbers]
            log.info(f"API'den {len(numbers_pool)} numara çekildi")
    except Exception as e:
        log.error(f"Numara API hatası: {e}")

def pick_number():
    if not numbers_pool:
        return None
    n = random.choice(numbers_pool)
    numbers_pool.remove(n)
    return n

async def fetch_sms(number: str):
    try:
        async with aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.get(SMS_API, params={"number": number}) as r:
                data = await r.json(content_type=None)
            if isinstance(data, list):
                return data
            if isinstance(data, dict):
                for k in ("messages", "sms", "data", "result"):
                    if k in data and isinstance(data[k], list):
                        return data[k]
            return []
    except Exception as e:
        log.debug(f"SMS fetch: {e}")
        return []

def extract_code(text: str):
    if not text:
        return None
    m = re.search(r"\b(\d{4,8})\b", str(text))
    return m.group(1) if m else None

# ============ MENÜ ============
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not await check_membership(ctx.bot, user.id):
        await update.message.reply_text(
            f"{pe('🚨')} <b>Merhaba {user.first_name}!</b>\n\n"
            f"Botu kullanabilmek için aşağıdaki kanala katılman gerekiyor.\n"
            f"Grup isteğe bağlıdır.\n\n"
            f"{pe('📌')} Katıldıktan sonra <b>Kontrol Et</b> butonuna bas.",
            parse_mode=ParseMode.HTML,
            reply_markup=join_keyboard(),
        )
        return
    await main_menu(update, ctx)

async def main_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (
        f"{pe('👋')} <b>Vantorium OTP Servisi</b>\n\n"
        f"{pe('💎')} Sana özel numara veriyorum, SMS anında yakalanır.\n"
        f"{pe('⚡')} Her numara <b>tek kullanımlık</b> — aynı numara kimseye verilmez.\n\n"
        f"{pe('👇')} Aşağıdan bir işlem seç:"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"{pe('📞')} Numara Al", callback_data="get_number")],
        [InlineKeyboardButton(f"{pe('📊')} Hesabım", callback_data="my_account")],
        [InlineKeyboardButton(f"{pe('ℹ')} Yardım", callback_data="help")],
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
            f"{pe('🚨')} Önce kanala katılmalısın.",
            parse_mode=ParseMode.HTML,
            reply_markup=join_keyboard(),
        )
        return

    await q.edit_message_text(f"{pe('⏳')} Numara hazırlanıyor...", parse_mode=ParseMode.HTML)

    if not numbers_pool:
        await fetch_numbers()
    n = pick_number()
    if not n:
        await q.edit_message_text(
            f"{pe('😔')} Şu anda uygun numara kalmadı. Biraz sonra tekrar dene.",
            parse_mode=ParseMode.HTML,
        )
        return

    used_numbers.add(n["number"])
    user_sessions[user_id] = {
        "number": n["number"],
        "started": time.time(),
        "last_seen": set(),
    }

    text = (
        f"{pe('✅')} <b>Numaran hazır!</b>\n\n"
        f"{pe('📞')} Numara: <code>{n['number']}</code>\n"
        f"{pe('⏱')} Bu numara <b>sana özel</b> — 10 dakika boyunca SMS bekleyeceğim.\n\n"
        f"{pe('💬')} SMS geldiği anda buraya düşecek, beklemede kal."
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"{pe('🔄')} SMS Kontrol", callback_data="check_sms")],
        [InlineKeyboardButton(f"{pe('⬅')} Menü", callback_data="back_menu")],
    ])
    await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

    asyncio.create_task(watch_sms(ctx.bot, user_id, n["number"]))

async def watch_sms(bot, user_id: int, number: str):
    seen = user_sessions.get(user_id, {}).get("last_seen", set())
    deadline = time.time() + 600
    while time.time() < deadline:
        await asyncio.sleep(4)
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
                    f"{pe('🎉')} <b>SMS geldi!</b>\n\n"
                    f"{pe('📞')} Numara: <code>{number}</code>\n"
                    f"{pe('🔑')} Kod: <code>{code}</code>\n\n"
                    f"{pe('⚡')} Hemen kullan, süre işliyor!",
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                log.warning(f"push err: {e}")

async def check_sms(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer(f"{pe('🔄')} Kontrol ediliyor...", show_alert=False)
    user_id = q.from_user.id
    sess = user_sessions.get(user_id)
    if not sess:
        await q.edit_message_text(
            f"{pe('❗')} Önce numara al.",
            parse_mode=ParseMode.HTML,
        )
        return
    number = sess["number"]
    msgs = await fetch_sms(number)
    if not msgs:
        await q.answer(f"{pe('😔')} Henüz SMS yok, beklemede kal.", show_alert=True)
        return
    lines = [f"{pe('📩')} <b>Gelen mesajlar:</b>\n"]
    for m in msgs[-5:]:
        code = extract_code(str(m))
        lines.append(f"• {code if code else m}")
    await q.edit_message_text(
        "\n".join(lines),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(f"{pe('⬅')} Menü", callback_data="back_menu")]]),
    )

# ============ HESAP / YARDIM ============
async def my_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    sess = user_sessions.get(q.from_user.id)
    if sess:
        kalan = int(600 - (time.time() - sess["started"]))
        kalan = max(0, kalan)
        body = (
            f"{pe('👤')} <b>Hesabın</b>\n\n"
            f"{pe('📞')} Aktif numara: <code>{sess['number']}</code>\n"
            f"{pe('⏳')} Kalan süre: <b>{kalan} sn</b>"
        )
    else:
        body = f"{pe('👤')} <b>Hesabın</b>\n\n{pe('❗')} Aktif numaran yok."
    await q.edit_message_text(
        body, parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(f"{pe('⬅')} Menü", callback_data="back_menu")]]),
    )

async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q:
        await q.answer()
        target = q
    else:
        target = update.message
    text = (
        f"{pe('ℹ')} <b>Nasıl kullanılır?</b>\n\n"
        f"1⃣ {pe('📞')} <b>Numara Al</b> butonuna bas.\n"
        f"2⃣ Sana özel numara verilir.\n"
        f"3⃣ O numaraya SMS atılınca kod otomatik buraya gelir.\n"
        f"4⃣ Kodu kullan, işin biter.\n\n"
        f"{pe('⚠')} Her numara sadece 1 kişiye verilir, yeniden kullanılmaz.\n"
        f"{pe('💬')} Destek: {GROUP_LINK}"
    )
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"{pe('⬅')} Menü", callback_data="back_menu")]])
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
        await q.answer(f"{pe('✅')} Teşekkürler!", show_alert=True)
        await main_menu(update, ctx)
    else:
        await q.answer(f"{pe('❌')} Hâlâ kanala katılmamışsın.", show_alert=True)

# ============ ADMIN ============
async def admin_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(
        f"{pe('📊')} <b>İstatistik</b>\n\n"
        f"{pe('📦')} Havuzda: <b>{len(numbers_pool)}</b> numara\n"
        f"{pe('✅')} Verilmiş: <b>{len(used_numbers)}</b> numara\n"
        f"{pe('👥')} Aktif oturum: <b>{len(user_sessions)}</b>",
        parse_mode=ParseMode.HTML,
    )

async def refresh_pool(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await fetch_numbers()
    await update.message.reply_text(
        f"{pe('🔄')} Havuz yenilendi — <b>{len(numbers_pool)}</b> numara",
        parse_mode=ParseMode.HTML,
    )

# ============ PERİYODİK ============
async def refresh_job(ctx: ContextTypes.DEFAULT_TYPE):
    await fetch_numbers()

# ============ MAIN ============
def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("stats", admin_stats))
    app.add_handler(CommandHandler("refresh", refresh_pool))
    app.add_handler(CallbackQueryHandler(give_number, pattern="^get_number$"))
    app.add_handler(CallbackQueryHandler(check_sms, pattern="^check_sms$"))
    app.add_handler(CallbackQueryHandler(my_account, pattern="^my_account$"))
    app.add_handler(CallbackQueryHandler(help_cmd, pattern="^help$"))
    app.add_handler(CallbackQueryHandler(back_menu, pattern="^back_menu$"))
    app.add_handler(CallbackQueryHandler(check_join, pattern="^check_join$"))

    app.job_queue.run_repeating(refresh_job, interval=180, first=5)
    log.info("Bot başlıyor...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
