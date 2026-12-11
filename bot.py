import asyncio
import io
import logging
import os
import textwrap
from aiohttp import web
from google import genai
from google.genai.errors import APIError
from PIL import Image, ImageDraw, ImageFont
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
FONT_PATH = os.environ.get("MYANMAR_FONT_PATH", "fonts/NotoSansMyanmar-Regular.ttf")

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

# Distinct visual themes per card/suit so every card looks unique
THEMES = [
    {"bg": (24, 18, 48), "accent": (235, 190, 85), "sub": (165, 145, 220), "sigil": "☀"},
    {"bg": (18, 36, 48), "accent": (95, 215, 200), "sub": (135, 195, 210), "sigil": "◈"},
    {"bg": (48, 18, 34), "accent": (240, 125, 155), "sub": (215, 150, 175), "sigil": "❖"},
    {"bg": (42, 28, 16), "accent": (245, 165, 75), "sub": (215, 180, 130), "sigil": "✦"},
    {"bg": (20, 42, 28), "accent": (125, 220, 140), "sub": (155, 205, 165), "sigil": "❖"},
]


def load_font(size: int):
    if os.path.exists(FONT_PATH):
        try:
            return ImageFont.truetype(FONT_PATH, size=size)
        except Exception as e:
            logger.warning("Failed to load font %s: %s", FONT_PATH, e)
    return ImageFont.load_default()


def ascii_fallback(text: str, default: str = "Member") -> str:
    cleaned = "".join(ch if ord(ch) < 128 else " " for ch in text)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned if cleaned else default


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


def create_tarot_card_image(num: int, card_name: str, user_name: str) -> io.BytesIO:
    width, height = 720, 1020
    theme = THEMES[(num - 1) % len(THEMES)]

    bg_color = theme["bg"]
    border_color = theme["accent"]
    sub_color = theme["sub"]
    sigil = theme["sigil"]
    white_text = (245, 244, 250)

    img = Image.new("RGB", (width, height), color=bg_color)
    draw = ImageDraw.Draw(img)

    # Outer and inner frames
    draw.rectangle([28, 28, width - 28, height - 28], outline=border_color, width=5)
    draw.rectangle([46, 46, width - 46, height - 46], outline=sub_color, width=2)

    font_small = load_font(22)
    font_num = load_font(62)
    font_card = load_font(36)
    font_sigil = load_font(72)

    arcana_label = "MAJOR ARCANA" if num <= 22 else "MINOR ARCANA"
    safe_picker = ascii_fallback(user_name, "Member")

    draw.text((width // 2, 100), arcana_label, fill=sub_color, font=font_small, anchor="mm")
    draw.text((width // 2, 180), f"CARD #{num}", fill=border_color, font=font_num, anchor="mm")

    # Unique geometric emblem per card number
    cx, cy, r = width // 2, 355, 110
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=border_color, width=4)
    if num % 3 == 0:
        draw.rectangle([cx - 68, cy - 68, cx + 68, cy + 68], outline=sub_color, width=2)
    elif num % 3 == 1:
        draw.polygon([(cx, cy - 78), (cx + 78, cy), (cx, cy + 78), (cx - 78, cy)], outline=sub_color)
    else:
        draw.ellipse([cx - 72, cy - 72, cx + 72, cy + 72], outline=sub_color, width=2)

    draw.text((cx, cy), sigil, fill=border_color, font=font_sigil, anchor="mm")

    wrapped_card = "\n".join(textwrap.wrap(card_name, width=24))
    draw.multiline_text(
        (width // 2, 545),
        wrapped_card,
        fill=white_text,
        font=font_card,
        anchor="mm",
        align="center",
        spacing=10,
    )

    draw.line([(95, 645), (width - 95, 645)], fill=sub_color, width=2)
    draw.text((width // 2, 710), f"Selected by: {safe_picker}", fill=border_color, font=font_small, anchor="mm")
    draw.text((width // 2, 760), f"Number: {num} / 78", fill=white_text, font=font_small, anchor="mm")
    draw.text((width // 2, height - 85), "Tarot 78 • Group Fun", fill=sub_color, font=font_small, anchor="mm")

    buf = io.BytesIO()
    buf.name = f"tarot_{num}.png"
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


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
        card_name = TAROT_78[num - 1]
        user_name = query.from_user.first_name if query.from_user else "Member"

        prompt = (
            f"သင်သည် Telegram group ထဲတွင် အပျော်တမ်း Tarot ဗေဒင်ဟောပေးသူ ဖြစ်သည်။\n"
            f"မေးသူ: {user_name}\n"
            f"ရွေးချယ်ခဲ့သော နံပါတ်: #{num}\n"
            f"Tarot ကတ်: {card_name}\n"
            f"စာကြောင်း ၃-၄ ကြောင်းထက် မပိုဘဲ မြန်မာဘာသာဖြင့် ဖော်ဖော်ရွေရွေ အတိုချုံး ဟောပေးပါ။ "
            f"စာလုံးရေ ၇၀၀ အတွင်းသာ ရေးပါ။ အဆုံးတွင် အပျော်တမ်းသာဖြစ်ကြောင်း တိုတိုထည့်ပါ။"
        )

        reading = await generate_reading_with_retry(prompt)
        photo_buf = create_tarot_card_image(
            num=num,
            card_name=card_name,
            user_name=user_name,
        )

        caption_text = (
            f"✨ *{user_name}* ရွေးချယ်ခဲ့သော နံပါတ် *#{num}* ({card_name})\n\n{reading}"
        )[:1020]

        if query.message:
            await query.message.reply_photo(
                photo=photo_buf,
                caption=caption_text,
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
