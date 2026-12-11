import asyncio
import logging
import os
import random
from aiohttp import web
from google import genai
from google.genai.errors import APIError
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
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

# Track recently drawn cards per user so picking the same number again draws a different card
USER_SEEN_CARDS: dict[int, set[str]] = {}


def pick_fresh_card(user_id: int) -> str:
    seen = USER_SEEN_CARDS.setdefault(user_id, set())
    available = [c for c in TAROT_78 if c not in seen]
    if not available:
        # Reset after all 78 cards have been seen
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


async def generate_reading_with_retry(prompt: str) -> str:
    delays = [2, 5, 10]
    last_error = None

    for attempt in range(len(delays) + 1):
        try:
            response = await client.aio.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
            )
            if response.text:
                return response.text.strip()
        except APIError as e:
            last_error = e
            logger.warning("Gemini APIError (attempt %s): %s", attempt + 1, e)
            if getattr(e, "code", None) == 429 and attempt < len(delays):
                await asyncio.sleep(delays[attempt])
                continue
            break
        except Exception as e:
            last_error = e
            logger.exception("Unexpected error calling Gemini (attempt %s): %s", attempt + 1, e)
            if attempt < len(delays):
                await asyncio.sleep(delays[attempt])
                continue
            break

    if last_error and getattr(last_error, "code", None) == 429:
        return "⏳ ယခုအချိန် Free AI quota ခဏပြည့်သွားပါသည်။ ၁ မိနစ်ခန့်စောင့်ပြီး ထပ်မေးကြည့်ပါ။"
    return "⚠️ ယခုအချိန် AI ဘက်က ခဏနှောင့်နှေးနေပါသည်။ ခဏနေ ပြန်ရွေးကြည့်ပါ။"


async def tarot_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await update.message.reply_text(
        "🔮 *Tarot 78 Cards* ထဲက နံပါတ်တစ်ခု (၁ - ၇၈) ရွေးချယ်ပါ 👇",
        reply_markup=build_keyboard(page=0),
        parse_mode="Markdown",
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()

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
            f"စာကြောင်း ၄-၅ ကြောင်းခန့်ဖြင့် မြန်မာဘာသာဖြင့် ဖော်ဖော်ရွေရွေ အတိုချုံး ဟောပေးပါ။ "
            f"အဆုံးတွင် အပျော်တမ်းသာဖြစ်ကြောင်း တိုတိုထည့်ပါ။"
        )

        reading = await generate_reading_with_retry(prompt)
        final_text = f"✨ *{user_name}* ရွေးချယ်ခဲ့သော နံပါတ် *#{num}* → *{card_name}*\n\n{reading}"

        if query.message:
            await query.message.reply_text(text=final_text, parse_mode="Markdown")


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
