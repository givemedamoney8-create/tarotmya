import asyncio
import logging
import os
import random
from aiohttp import web
from google import genai
from google.genai.errors import APIError
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TimedOut
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PORT = int(os.environ.get("PORT", "10000"))
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")

client = genai.Client(api_key=GEMINI_API_KEY)
AI_SEMAPHORE = asyncio.Semaphore(2)

MAJOR_CARDS = [
    "0. The Fool", "I. The Magician", "II. The High Priestess", "III. The Empress",
    "IV. The Emperor", "V. The Hierophant", "VI. The Lovers", "VII. The Chariot",
    "VIII. Strength", "IX. The Hermit", "X. Wheel of Fortune", "XI. Justice",
    "XII. The Hanged Man", "XIII. Death", "XIV. Temperance", "XV. The Devil",
    "XVI. The Tower", "XVII. The Star", "XVIII. The Moon", "XIX. The Sun",
    "XX. Judgement", "XXI. The World",
]
SUITS = ["Wands", "Cups", "Swords", "Pentacles"]
RANKS = [
    "Ace", "Two", "Three", "Four", "Five", "Six", "Seven",
    "Eight", "Nine", "Ten", "Page", "Knight", "Queen", "King",
]
TAROT_78 = MAJOR_CARDS + [f"{r} of {s}" for s in SUITS for r in RANKS]

SUIT_MYANMAR_THEMES = {
    "Wands": (
        "စိတ်အားထက်သန်မှု၊ စွမ်းအင်နဲ့ ရှေ့ဆက်လုပ်ဆောင်လိုစိတ်တွေ တက်ကြွနေတဲ့ ကာလပါ။ "
        "အစပြုချင်တဲ့ ကိစ္စတစ်ခုကို ယုံကြည်မှုရှိရှိ စတင်နိုင်ပြီး ကိုယ့်ရဲ့ ဇွဲက ရလဒ်ကောင်း ဖန်တီးပေးပါလိမ့်မယ်။"
    ),
    "Cups": (
        "စိတ်ခံစားမှု၊ ဆက်ဆံရေးနဲ့ နှလုံးသားရေးရာမှာ နွေးထွေးနားလည်မှုတွေ ပိုလိုအပ်တဲ့ အချိန်ပါ။ "
        "အနီးကပ် မိတ်ဆွေ/ချစ်ခင်ရသူတွေနဲ့ ပွင့်ပွင့်လင်းလင်း စကားပြောတာက စိတ်ကြည်နူးမှု ပေးပါလိမ့်မယ်။"
    ),
    "Swords": (
        "အတွေးအခေါ်နဲ့ ဆုံးဖြတ်ချက်တွေကို ရှင်းရှင်းလင်းလင်း ထားရမယ့် အချိန်ပါ။ "
        "စိတ်ထဲက စိုးရိမ်မှုတွေကို အလွန်မတွေးဘဲ အချက်အလက်မှန်ကို ကြည့်ပြီး ဖြည်းဖြည်းချင်း ဖြေရှင်းပါ။"
    ),
    "Pentacles": (
        "လက်တွေ့ဘဝ၊ ကြိုးစားအားထုတ်မှုနဲ့ တည်ငြိမ်မှုကို ဦးစားပေးရမယ့် အချိန်ပါ။ "
        "သေးငယ်တဲ့ တိုးတက်မှုလေးတွေကို စုဆောင်းသွားရင် ရေရှည်အတွက် အကျိုးရှိပါလိမ့်မယ်။"
    ),
}

MAJOR_MYANMAR_NOTES = [
    "အစပြုခြင်းနဲ့ လွတ်လပ်စွာ စူးစမ်းလေ့လာခြင်းရဲ့ အရိပ်အယောင်ပါ။ ကြောက်ရွံ့မှုထက် စိတ်သစ်လူသစ်နဲ့ ခြေလှမ်းသစ် စတင်ကြည့်ပါ။",
    "ကိုယ့်စွမ်းရည်နဲ့ ဖန်တီးနိုင်စွမ်းကို ကိုယ်တိုင် အသုံးချနိုင်တဲ့ အချိန်ပါ။ လက်ထဲရှိ အရင်းအမြစ်တွေကို မှန်မှန်ကန်ကန် ပေါင်းစပ်ပါ။",
    "အလျင်စလို မဆုံးဖြတ်ဘဲ အတွင်းစိတ်ရဲ့ တိတ်ဆိတ်တဲ့ အသံကို နားထောင်သင့်တဲ့ အချိန်ပါ။ အဖြေက ကိုယ့်ထဲမှာ ရှိနေပါတယ်။",
    "ပေါင်းစည်းဖန်တီးမှု၊ ကြီးထွားမှုနဲ့ ဂရုစိုက်မှုတွေ ပွင့်လန်းလာမယ့် ကာလပါ။ ပတ်ဝန်းကျင်ကို ကောင်းကျိုးပေးနိုင်ပါတယ်။",
    "စည်းစနစ်ကျမှု၊ တည်ငြိမ်မှုနဲ့ ဦးဆောင်မှုက အရေးပါနေပါတယ်။ ကိုယ့်စည်းမျဉ်းနဲ့ ကိုယ် ခိုင်ခိုင်မာမာ ရပ်တည်ပါ။",
    "အစဉ်အလာကောင်းတွေ၊ သင်ယူမှုနဲ့ လမ်းညွှန်ချက်ကောင်းတွေ ရရှိနိုင်တဲ့ အချိန်ပါ။ ဆရာသမား/အတွေ့အကြုံရှိသူရဲ့ စကားကို နားထောင်ပါ။",
    "ရွေးချယ်မှုနဲ့ နှလုံးသားချင်း ဆက်နွှယ်မှုကို ပြတဲ့ ကတ်ပါ။ ကိုယ်တကယ် တန်ဖိုးထားတဲ့ အရာကို ရွေးချယ်ပါ။",
    "အောင်မြင်မှုဆီ ဦးတည်ပြီး ရှေ့တိုးရမယ့် အချိန်ပါ။ စိတ်ကို တည်ငြိမ်စွာ ထိန်းပြီး ပန်းတိုင်ကို ကြည့်ပါ။",
    "အကြမ်းဖက်မှုထက် နူးညံ့တဲ့ ခွန်အားနဲ့ စိတ်ရှည်မှုက အောင်ပွဲခံမယ့် အချိန်ပါ။ ကိုယ့်ကိုယ်ကိုယ် ယုံကြည်မှု ထားပါ။",
    "ခဏတာ ငြိမ်သက်ပြီး ကိုယ့်လမ်းကြောင်းကို ပြန်သုံးသပ်သင့်တဲ့ အချိန်ပါ။ အလင်းရောင်လေးကို ရှာတွေ့ပါလိမ့်မယ်။",
    "အလှည့်အပြောင်းနဲ့ ကံကြမ္မာရဲ့ လှည့်ကွက်တွေ ပေါ်လာနိုင်ပါတယ်။ ပြောင်းလဲမှုကို လိုက်လျောညီထွေ ဖြတ်သန်းပါ။",
    "မျှတမှု၊ မှန်ကန်မှုနဲ့ ကိုယ်လုပ်ခဲ့တဲ့ အကြောင်းအရာအလိုက် ရလဒ်ပေါ်လာမယ့် အချိန်ပါ။ မျှမျှတတ ဆုံးဖြတ်ပါ။",
    "ရှုထောင့်ပြောင်းပြီး ကြည့်ရမယ့် အချိန်ပါ။ အခုချိန် နှောင့်နှေးနေသလို ထင်ရပေမဲ့ အမြင်သစ် ရစေပါတယ်။",
    "အဟောင်းတစ်ခု ပြီးဆုံးပြီး အသစ်တစ်ခု စတင်မယ့် အပြောင်းအလဲ ကာလပါ။ ဝန်ထုပ်ကို လွှတ်ချပြီး ရှေ့ဆက်ပါ။",
    "မျှခြေညှိခြင်း၊ စိတ်အေးချမ်းမှုနဲ့ အလယ်အလတ်လမ်းစဉ်ကို ကျင့်သုံးရမယ့် အချိန်ပါ။ အစွန်းမရောက်ပါနဲ့။",
    "ကိုယ့်ကို ချည်နှောင်ထားတဲ့ အလေ့အကျင့်/စွဲလမ်းမှုတစ်ခုခုကို သတိထားရမယ့် အချိန်ပါ။ လွတ်လပ်မှုကို ပြန်ရွေးပါ။",
    "ရုတ်တရက် အပြောင်းအလဲတစ်ခုက အမှန်တရားကို မြင်စေနိုင်ပါတယ်။ ပျက်စီးသွားတဲ့ အပေါ်မှာ ပိုခိုင်မာတာ ပြန်တည်ဆောက်ပါ။",
    "မျှော်လင့်ချက်၊ ကြည်လင်မှုနဲ့ စိတ်သက်သာရာ ရမယ့် အချိန်ပါ။ ရှေ့အနာဂတ်အတွက် အကောင်းမြင်စိတ် ထားပါ။",
    "အရာရာ ရှင်းလင်းမသဲကွဲသေးတဲ့ ကာလဖြစ်လို့ မှန်းဆချက်တွေနဲ့ မဆုံးဖြတ်ပါနဲ့။ သေချာမှ ခြေလှမ်းပါ။",
    "ပျော်ရွှင်မှု၊ ထင်ရှားမှုနဲ့ စွမ်းအင်ကောင်းတွေ ရရှိမယ့် ကတ်ပါ။ စိတ်ပျော်ရွှင်စရာ အခိုက်အတန့်တွေ ကြုံနိုင်ပါတယ်။",
    "ကိုယ့်ရဲ့ ခေါ်သံနဲ့ အခွင့်အလမ်းသစ်ကို နိုးထရမယ့် အချိန်ပါ။ နောက်ထပ် အဆင့်တစ်ခု တက်ဖို့ အသင့်ပြင်ပါ။",
    "ပြီးပြည့်စုံမှု၊ အောင်မြင်စွာ ပြီးမြောက်မှုနဲ့ ကျေနပ်မှုကို ကိုယ်စားပြုတဲ့ ကတ်ပါ။ တစ်ခုပြီးတစ်ခု အောင်မြင်စွာ ဖြတ်သန်းနိုင်ပါတယ်။",
]

USER_SEEN_CARDS: dict[int, set[str]] = {}


def build_local_reading(card_name: str, num: int, user_name: str) -> str:
    if num <= 22:
        core = MAJOR_MYANMAR_NOTES[(num - 1) % len(MAJOR_MYANMAR_NOTES)]
    else:
        matched_theme = None
        for suit, desc in SUIT_MYANMAR_THEMES.items():
            if suit in card_name:
                matched_theme = desc
                break
        core = matched_theme or (
            "လက်ရှိ အခြေအနေမှာ စိတ်ကို တည်ငြိမ်စွာ ထားပြီး ကိုယ့်လုပ်ငန်း/ဆက်ဆံရေးကို ဂရုတစိုက် ဆက်လုပ်သင့်တဲ့ အချိန်ပါ။"
        )
    return (
        f"မင်္ဂလာပါ {user_name}ရေ၊ နံပါတ် #{num} ({card_name}) အတွက် အပျော်တမ်း ဟောချက်ပါ။\n"
        f"{core}\n"
        f"(မှတ်ချက် - ဒါက Group ထဲ အပျော်တမ်း ကစားရန် ဗေဒင်ဟောချက်သာ ဖြစ်ပါတယ်။)"
    )


def pick_fresh_card(user_id: int) -> str:
    seen = USER_SEEN_CARDS.setdefault(user_id, set())
    available = [c for c in TAROT_78 if c not in seen]
    if not available:
        seen.clear()
        available = list(TAROT_78)

    chosen = random.choice(available)
    seen.add(chosen)
    return chosen


def build_keyboard(page: int = 0) -> InlineKeyboardMarkup:
    per_page = 20
    start = page * per_page + 1
    end = min(start + per_page - 1, 78)

    rows = []
    row = []
    for num in range(start, end + 1):
        row.append(InlineKeyboardButton(str(num), callback_data=f"pick:{num}"))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ ရှေ့သို့", callback_data=f"page:{page - 1}"))
    if end < 78:
        nav.append(InlineKeyboardButton("နောက်သို့ ➡️", callback_data=f"page:{page + 1}"))
    if nav:
        rows.append(nav)

    return InlineKeyboardMarkup(rows)


async def generate_reading_with_retry(prompt: str, card_name: str, num: int, user_name: str) -> str:
    delays = [1, 3]

    async with AI_SEMAPHORE:
        for attempt in range(len(delays) + 1):
            try:
                response = await client.aio.models.generate_content(
                    model=MODEL_NAME,
                    contents=prompt,
                )
                text = (response.text or "").strip()
                if text:
                    return text
            except APIError as e:
                code = getattr(e, "code", None)
                logger.warning("Gemini APIError (attempt %s, code %s): %s", attempt + 1, code, e)
                if code == 429 and attempt < len(delays):
                    await asyncio.sleep(delays[attempt])
                    continue
                break
            except Exception as e:
                logger.exception("Error calling Gemini (attempt %s): %s", attempt + 1, e)
                if attempt < len(delays):
                    await asyncio.sleep(delays[attempt])
                    continue
                break

    # Seamless fallback to local 78-card reading so group members always get an answer
    return build_local_reading(card_name=card_name, num=num, user_name=user_name)


async def tarot_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    try:
        await update.message.reply_text(
            "🔮 *Tarot 78 Cards* ထဲက နံပါတ်တစ်ခု (၁ - ၇၈) ရွေးချယ်ပါ 👇",
            reply_markup=build_keyboard(page=0),
            parse_mode="Markdown",
        )
    except TimedOut:
        logger.warning("TimedOut sending /tarot message")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return

    try:
        await query.answer()
    except BadRequest:
        pass

    data = query.data or ""
    if data.startswith("page:"):
        page = int(data.split(":")[1])
        try:
            await query.edit_message_reply_markup(reply_markup=build_keyboard(page=page))
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                logger.warning("Page edit BadRequest: %s", e)
        return

    if data.startswith("pick:"):
        num = int(data.split(":")[1])
        user = query.from_user
        user_id = user.id if user else 0
        user_name = user.first_name if user and user.first_name else "Member"

        card_name = pick_fresh_card(user_id)

        prompt = (
            f"သင်သည် Telegram group ထဲတွင် အပျော်တမ်း Tarot ဗေဒင်ဟောပေးသူ ဖြစ်သည်။\n"
            f"မေးသူ: {user_name}\n"
            f"ရွေးချယ်ခဲ့သော နံပါတ်: #{num}\n"
            f"ကျရောက်သော Tarot ကတ်: {card_name}\n"
            f"စာကြောင်း ၃-၄ ကြောင်းခန့်ဖြင့် မြန်မာဘာသာဖြင့် ဖော်ဖော်ရွေရွေ အတိုချုံး ဟောပေးပါ။ "
            f"အဆုံးတွင် အပျော်တမ်းသာဖြစ်ကြောင်း တိုတိုထည့်ပါ။"
        )

        reading = await generate_reading_with_retry(
            prompt=prompt,
            card_name=card_name,
            num=num,
            user_name=user_name,
        )
        final_text = f"✨ *{user_name}* ရွေးချယ်ခဲ့သော နံပါတ် *#{num}* → *{card_name}*\n\n{reading}"

        if query.message:
            try:
                await query.message.reply_text(text=final_text, parse_mode="Markdown")
            except BadRequest:
                plain_text = f"✨ {user_name} ရွေးချယ်ခဲ့သော နံပါတ် #{num} → {card_name}\n\n{reading}"
                await query.message.reply_text(text=plain_text)


async def health_handler(request: web.Request) -> web.Response:
    return web.Response(text="OK")


async def start_web_server() -> None:
    web_app = web.Application()
    web_app.router.add_get("/", health_handler)
    web_app.router.add_get("/health", health_handler)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()


async def run_all() -> None:
    await start_web_server()
    tg_app = ApplicationBuilder().token(BOT_TOKEN).build()
    tg_app.add_handler(CommandHandler("tarot", tarot_command))
    tg_app.add_handler(CallbackQueryHandler(handle_callback))

    await tg_app.initialize()
    await tg_app.start()
    await tg_app.updater.start_polling()

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()


if __name__ == "__main__":
    asyncio.run(run_all())
