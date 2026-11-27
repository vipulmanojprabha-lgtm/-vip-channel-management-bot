import os
import asyncio
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from aiohttp import web
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError, Forbidden
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ChatJoinRequestHandler, ChatMemberHandler, ContextTypes, filters
)

# ============================================================
# VIP CHANNEL MANAGEMENT BOT
# One Python file. Configure secrets in Render Environment.
# ============================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "6054005253"))
DATABASE_PATH = os.getenv("DATABASE_PATH", "bot_data.sqlite3")
PORT = int(os.getenv("PORT", "10000"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("vip-channel-bot")

DEFAULT_SETTINGS = {
    "channel_id": "",
    "welcome_text": (
        "👋 नमस्ते {first_name}!\n\n"
        "आपकी Join Request मिल गई है। VIP परिवार में आपका स्वागत है।\n"
        "नीचे दिए गए बटन से Panel खोलें, Register करें या Admin से संपर्क करें।"
    ),
    "leave_text": (
        "😔 नमस्ते {first_name}!\n\n"
        "आपने हमारा VIP Channel छोड़ दिया। क्या कोई परेशानी हुई?\n"
        "अगर आपको मदद चाहिए, तो नीचे Contact बटन दबाएँ।"
    ),
    "panel_url": "",
    "register_url": "",
    "contact_url": "",
    "panel_button": "📱 Open Panel",
    "register_button": "📝 Register",
    "contact_button": "💬 Contact Admin",
}

EDITABLE = {
    "channel_id": ("Main Channel ID", "Channel का @username या numeric ID (-100...) भेजें।"),
    "welcome_text": ("Welcome Message", "अपना Welcome Message भेजें। {first_name}, {username}, {user_id} placeholders इस्तेमाल कर सकते हैं।"),
    "leave_text": ("Leave Message", "अपना Leave Message भेजें। {first_name}, {username}, {user_id} placeholders इस्तेमाल कर सकते हैं।"),
    "panel_url": ("Panel Link", "पूरा Panel URL भेजें (https://...)।"),
    "register_url": ("Register Link", "पूरा Register URL भेजें (https://...)।"),
    "contact_url": ("Contact Link", "पूरा Contact URL भेजें (https://...)।"),
    "panel_button": ("Panel Button Text", "Panel button का नाम भेजें।"),
    "register_button": ("Register Button Text", "Register button का नाम भेजें।"),
    "contact_button": ("Contact Button Text", "Contact button का नाम भेजें।"),
}


# -------------------- DATABASE --------------------

def db_connect():
    return sqlite3.connect(DATABASE_PATH, timeout=30)


def init_db():
    with closing(db_connect()) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                added_at TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            )
        """)
        for key, value in DEFAULT_SETTINGS.items():
            con.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                (key, value),
            )
        con.commit()


def get_setting(key):
    with closing(db_connect()) as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
    return row[0] if row else DEFAULT_SETTINGS.get(key, "")


def set_setting(key, value):
    with closing(db_connect()) as con:
        con.execute(
            """INSERT INTO settings(key, value) VALUES(?, ?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
            (key, value),
        )
        con.commit()


def save_user(user):
    if not user:
        return
    with closing(db_connect()) as con:
        con.execute(
            """INSERT INTO users(user_id, username, first_name, updated_at)
               VALUES(?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 username=excluded.username,
                 first_name=excluded.first_name,
                 updated_at=excluded.updated_at""",
            (
                user.id,
                user.username or "",
                user.first_name or "",
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        con.commit()


def is_admin(user_id):
    if user_id == OWNER_ID:
        return True
    with closing(db_connect()) as con:
        row = con.execute(
            "SELECT 1 FROM admins WHERE user_id=?", (user_id,)
        ).fetchone()
    return row is not None


def add_admin(user_id):
    with closing(db_connect()) as con:
        con.execute(
            "INSERT OR IGNORE INTO admins(user_id, added_at) VALUES(?, ?)",
            (user_id, datetime.now(timezone.utc).isoformat()),
        )
        con.commit()


def remove_admin(user_id):
    if user_id == OWNER_ID:
        return
    with closing(db_connect()) as con:
        con.execute("DELETE FROM admins WHERE user_id=?", (user_id,))
        con.commit()


# -------------------- HELPERS / MENUS --------------------

async def admin_check(update: Update):
    user = update.effective_user
    if not user or not is_admin(user.id):
        if update.effective_message:
            await update.effective_message.reply_text("⛔ यह कमांड सिर्फ Bot Admin के लिए है।")
        return False
    return True


def settings_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Welcome Message", callback_data="edit:welcome_text")],
        [InlineKeyboardButton("🚪 Leave Message", callback_data="edit:leave_text")],
        [
            InlineKeyboardButton("📱 Panel Link", callback_data="edit:panel_url"),
            InlineKeyboardButton("📝 Register Link", callback_data="edit:register_url"),
        ],
        [InlineKeyboardButton("💬 Contact Link", callback_data="edit:contact_url")],
        [InlineKeyboardButton("📢 Main Channel ID", callback_data="edit:channel_id")],
        [InlineKeyboardButton("🔘 Button Names", callback_data="button_names")],
        [InlineKeyboardButton("📋 View Current Settings", callback_data="view_settings")],
    ])


def button_names_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Panel Button Name", callback_data="edit:panel_button")],
        [InlineKeyboardButton("Register Button Name", callback_data="edit:register_button")],
        [InlineKeyboardButton("Contact Button Name", callback_data="edit:contact_button")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_settings")],
    ])


def user_buttons():
    rows = []
    panel = get_setting("panel_url")
    register = get_setting("register_url")
    contact = get_setting("contact_url")

    if panel:
        rows.append([InlineKeyboardButton(get_setting("panel_button"), url=panel)])
    if register:
        rows.append([InlineKeyboardButton(get_setting("register_button"), url=register)])
    if contact:
        rows.append([InlineKeyboardButton(get_setting("contact_button"), url=contact)])

    return InlineKeyboardMarkup(rows) if rows else None


def format_message(template, user):
    # Do not use parse_mode here: admin-written text stays plain text and safe.
    try:
        return template.format(
            first_name=user.first_name or "दोस्त",
            username=("@" + user.username) if user.username else "username उपलब्ध नहीं",
            user_id=user.id,
        )
    except (KeyError, ValueError, IndexError):
        return template


def is_target_channel(chat):
    configured = get_setting("channel_id").strip()
    if not configured:
        return False
    if configured.startswith("@"):
        return (chat.username or "").lower() == configured[1:].lower()
    try:
        return str(chat.id) == configured
    except Exception:
        return False


# -------------------- BASIC COMMANDS --------------------

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user)
    if is_admin(user.id):
        text = (
            "👑 VIP Channel Bot Admin Panel\n\n"
            "/settings - Welcome, Leave और Links सेट करें\n"
            "/addadmin USER_ID - Admin जोड़ें\n"
            "/deladmin USER_ID - Admin हटाएँ\n"
            "/admins - Admin List\n"
            "/id - अपना Telegram ID देखें\n"
            "/cancel - चल रही Setting रद्द करें"
        )
    else:
        text = (
            "नमस्ते! 👋\n"
            "यह VIP Channel का official bot है।\n"
            "Channel की Join Request के Welcome Message और जरूरी Links यहाँ मिलेंगे।"
        )
    await update.effective_message.reply_text(text)


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        f"आपका Telegram User ID: {update.effective_user.id}"
    )


async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_check(update):
        return
    context.user_data.pop("editing_setting", None)
    await update.effective_message.reply_text(
        "⚙️ BOT SETTINGS\nजिस चीज़ को बदलना है, उसका बटन दबाएँ:",
        reply_markup=settings_keyboard(),
    )


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("editing_setting", None)
    await update.effective_message.reply_text("✅ Setting edit cancel कर दी गई।")


# -------------------- ADMIN SETTINGS CALLBACKS --------------------

async def settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not is_admin(query.from_user.id):
        await query.edit_message_text("⛔ सिर्फ Admin यह Settings बदल सकता है।")
        return

    data = query.data

    if data == "back_settings":
        context.user_data.pop("editing_setting", None)
        await query.edit_message_text(
            "⚙️ BOT SETTINGS", reply_markup=settings_keyboard()
        )
        return

    if data == "button_names":
        await query.edit_message_text(
            "🔘 किस Button का नाम बदलना है?",
            reply_markup=button_names_keyboard(),
        )
        return

    if data == "view_settings":
        summary = (
            "📋 CURRENT SETTINGS\n\n"
            f"Main Channel: {get_setting('channel_id') or 'Not set'}\n"
            f"Panel Link: {get_setting('panel_url') or 'Not set'}\n"
            f"Register Link: {get_setting('register_url') or 'Not set'}\n"
            f"Contact Link: {get_setting('contact_url') or 'Not set'}\n\n"
            "Welcome Message:\n" + get_setting("welcome_text")[:900] +
            "\n\nLeave Message:\n" + get_setting("leave_text")[:900]
        )
        await query.edit_message_text(summary, reply_markup=settings_keyboard())
        return

    if data.startswith("edit:"):
        field = data.split(":", 1)[1]
        if field not in EDITABLE:
            return
        context.user_data["editing_setting"] = field
        title, prompt = EDITABLE[field]
        await query.edit_message_text(
            f"🖊 {title}\n\n{prompt}\n\nबदलाव रद्द करने के लिए /cancel भेजें।"
        )


async def receive_setting(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    field = context.user_data.get("editing_setting")

    if not field or not user or not is_admin(user.id):
        return

    value = (update.effective_message.text or "").strip()
    if not value:
        await update.effective_message.reply_text("खाली Value स्वीकार नहीं है। दोबारा भेजें या /cancel करें।")
        return

    if field.endswith("_url"):
        if not value.startswith(("https://", "http://", "tg://")):
            await update.effective_message.reply_text(
                "कृपया पूरा URL भेजें जो https:// या http:// से शुरू हो।"
            )
            return

    if field == "channel_id":
        if not (value.startswith("@") or value.lstrip("-").isdigit()):
            await update.effective_message.reply_text(
                "Channel ID @username या numeric ID (-100...) होना चाहिए।"
            )
            return

    set_setting(field, value)
    context.user_data.pop("editing_setting", None)
    await update.effective_message.reply_text(
        f"✅ {EDITABLE[field][0]} सफलतापूर्वक Save हो गया।",
        reply_markup=settings_keyboard(),
    )


# -------------------- ADMIN MANAGEMENT --------------------

async def addadmin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_check(update):
        return
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text("उपयोग: /addadmin USER_ID")
        return
    new_id = int(context.args[0])
    add_admin(new_id)
    await update.effective_message.reply_text(f"✅ Admin add हो गया: {new_id}")


async def deladmin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_check(update):
        return
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text("उपयोग: /deladmin USER_ID")
        return
    target_id = int(context.args[0])
    remove_admin(target_id)
    await update.effective_message.reply_text(f"✅ Admin remove कर दिया: {target_id}")


async def admins_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_check(update):
        return
    with closing(db_connect()) as con:
        rows = con.execute("SELECT user_id FROM admins ORDER BY user_id").fetchall()
    lines = [f"Owner: {OWNER_ID}"] + [str(row[0]) for row in rows]
    await update.effective_message.reply_text("👮 ADMIN LIST\n" + "\n".join(lines))


# -------------------- CHANNEL EVENTS --------------------

async def join_request_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    request = update.chat_join_request
    if not request:
        return

    if not is_target_channel(request.chat):
        return

    user = request.from_user
    save_user(user)
    message = format_message(get_setting("welcome_text"), user)

    try:
        await context.bot.send_message(
            chat_id=user.id,
            text=message,
            reply_markup=user_buttons(),
            disable_web_page_preview=True,
        )
        logger.info("Welcome DM sent to user %s", user.id)
    except Forbidden:
        logger.warning(
            "Welcome DM not delivered to %s. User must open bot and press /start first.",
            user.id,
        )
    except TelegramError as exc:
        logger.warning("Welcome DM error for %s: %s", user.id, exc)


async def member_update_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    change = update.chat_member
    if not change or not is_target_channel(change.chat):
        return

    old_status = change.old_chat_member.status
    new_status = change.new_chat_member.status
    user = change.new_chat_member.user

    active_statuses = {"member", "administrator", "creator"}
    left_statuses = {"left", "kicked"}

    if old_status in active_statuses and new_status in left_statuses:
        message = format_message(get_setting("leave_text"), user)
        try:
            await context.bot.send_message(
                chat_id=user.id,
                text=message,
                reply_markup=user_buttons(),
                disable_web_page_preview=True,
            )
            logger.info("Leave DM sent to user %s", user.id)
        except Forbidden:
            logger.warning(
                "Leave DM not delivered to %s. User must have started bot first.",
                user.id,
            )
        except TelegramError as exc:
            logger.warning("Leave DM error for %s: %s", user.id, exc)


# -------------------- RENDER HEALTH ENDPOINT --------------------

async def health_handler(request):
    return web.json_response({
        "status": "ok",
        "service": "VIP Channel Management Bot",
    })


async def start_health_server(application: Application):
    web_app = web.Application()
    web_app.router.add_get("/", health_handler)
    web_app.router.add_get("/health", health_handler)

    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()

    application.bot_data["health_runner"] = runner
    logger.info("Health endpoint started on port %s", PORT)


async def stop_health_server(application: Application):
    runner = application.bot_data.get("health_runner")
    if runner:
        await runner.cleanup()


# -------------------- START BOT --------------------

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN Render Environment Variable में सेट नहीं है।")

    init_db()

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(start_health_server)
        .post_shutdown(stop_health_server)
        .build()
    )

    application.add_handler(CommandHandler("start", start_cmd))
    application.add_handler(CommandHandler("id", id_cmd))
    application.add_handler(CommandHandler("settings", settings_cmd))
    application.add_handler(CommandHandler("cancel", cancel_cmd))
    application.add_handler(CommandHandler("addadmin", addadmin_cmd))
    application.add_handler(CommandHandler("deladmin", deladmin_cmd))
    application.add_handler(CommandHandler("admins", admins_cmd))

    application.add_handler(CallbackQueryHandler(settings_callback))
    application.add_handler(ChatJoinRequestHandler(join_request_handler))
    application.add_handler(
        ChatMemberHandler(member_update_handler, ChatMemberHandler.CHAT_MEMBER)
    )
    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,
            receive_setting,
        )
    )

    logger.info("VIP Channel Management Bot starting...")

    async def run_bot():
        # Run the bot with an explicitly managed asyncio event loop.
        # This avoids the get_event_loop() issue on newer Python versions.
        await application.initialize()
        try:
            await application.start()
            await start_health_server(application)
            await application.updater.start_polling(
                allowed_updates=[
                    "message",
                    "callback_query",
                    "chat_member",
                    "chat_join_request",
                ]
            )
            logger.info("Bot polling started successfully.")

            # Keep the Render web service alive until it receives a shutdown.
            await asyncio.Event().wait()
        finally:
            if application.updater and application.updater.running:
                await application.updater.stop()
            if application.running:
                await application.stop()
            await stop_health_server(application)
            await application.shutdown()

    asyncio.run(run_bot())


if __name__ == "__main__":
    main()
