import asyncio
import os
from aiohttp import web
from google import genai
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PORT = int(os.environ.get("PORT", "10000"))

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
        await query.edit_message_reply_markup(reply_markup=build_keyboard(page=page))
        return

    if data.startswith("pick:"):
        num = int(data.split(":")[1])
        card_name = TAROT_78[num - 1]
        user_name = query.from_user.first_name if query.from_user else "Member"

        prompt = (
            f"သင်သည် Telegram group ထဲတွင် အပျော်တမ်း Tarot ဗေဒင်ဟောပေးသူ ဖြစ်သည်။\n"
            f"မေးသူ: {user_name}\n"
            f"ရွေးချယ်ခဲ့သော နံပါတ်: #{num}\n"
            f"Tarot ကတ်: {card_name}\n"
            f"အဖြေကို မြန်မာဘာသာဖြင့် ဖော်ဖော်ရွေရွေ၊ အပျော်တမ်းဟန်ဖြင့် အတိုချုံး (စာပိုဒ် ၂-၃ ခုခန့်) ဟောပေးပါ။ "
            f"အဆုံးတွင် အပျော်တမ်းသာဖြစ်ကြောင်း တစ်ကြောင်းထည့်ပါ။"
        )

        try:
            response = await client.aio.models.generate_content(
                model="gemini-3.8-flash",
                contents=prompt,
            )
            reading = response.text or "ယခုအချိန် ဗေဒင်အဖြေ ထုတ်မရသေးပါ၊ ခဏနေ ပြန်ကြိုးစားကြည့်ပါ။"
        except Exception:
            reading = "⚠️ ယခုအချိန် AI quota သို့မဟုတ် network ကြောင့် ခဏနှောင့်နှေးနေပါသည်။ ခဏနေ ပြန်ရွေးကြည့်ပါ။"

        await query.edit_message_text(
            text=f"✨ *{user_name}* ရွေးချယ်ခဲ့သော နံပါတ် *#{num}* ({card_name})\n\n{reading}",
            parse_mode="Markdown",
        )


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
