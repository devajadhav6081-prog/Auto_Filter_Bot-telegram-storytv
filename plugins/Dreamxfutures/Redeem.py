import logging
import secrets
import string
from datetime import datetime, timedelta

import pytz
from pymongo import ReturnDocument
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, LinkPreviewOptions

from database.users_chats_db import db
from info import ADMINS, PREMIUM_LOGS, TZ
from utils import temp

logger = logging.getLogger(__name__)

GIVEAWAY_DURATION_DAYS = 7
GIVEAWAY_MAX_USES = 5


def generate_code(length=12):
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


@Client.on_message(filters.command("add_redeem") & filters.user(ADMINS))
async def add_redeem_code(client, message):
    """Create one persistent 7-day giveaway code usable by five different users."""
    code = generate_code()
    while await db.codes.find_one({"_id": code}):
        code = generate_code()

    await db.codes.insert_one({
        "_id": code,
        "duration_seconds": GIVEAWAY_DURATION_DAYS * 24 * 60 * 60,
        "duration_text": f"{GIVEAWAY_DURATION_DAYS} days",
        "max_uses": GIVEAWAY_MAX_USES,
        "used_count": 0,
        "used_by": [],
        "created_at": datetime.utcnow(),
    })

    text = (
        "<b>🎉 7-DAY PREMIUM GIVEAWAY CODE CREATED!</b>\n\n"
        f"🔑 <b>Code:</b> <code>{code}</code>\n"
        f"👥 <b>Allowed users:</b> <code>{GIVEAWAY_MAX_USES}</code>\n"
        f"⏳ <b>Premium per user:</b> <code>{GIVEAWAY_DURATION_DAYS} days</code>\n"
        f"📊 <b>Redeemed:</b> <code>0/{GIVEAWAY_MAX_USES}</code>\n\n"
        "Share this code with five different users. Each user should send:\n"
        f"<code>/redeem {code}</code>"
    )
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("🔑 Redeem Now", url=f"https://t.me/{temp.U_NAME}")
    ]])
    await message.reply_text(text, reply_markup=keyboard)


@Client.on_message(filters.command("redeem"))
async def redeem_code(client, message):
    if not message.from_user:
        return

    if len(message.command) != 2:
        return await message.reply_text("Usage: <code>/redeem CODE</code>")

    user_id = int(message.from_user.id)
    code = message.command[1].strip().upper()

    try:
        code_data = await db.codes.find_one({"_id": code})
        if not code_data:
            return await message.reply_text("❌ Invalid or expired redeem code.")

        # Do not allow users with an active Premium plan to consume a giveaway slot.
        user_data = await db.get_user(user_id)
        current_expiry = user_data.get("expiry_time") if user_data else None
        now_utc = datetime.utcnow()
        if isinstance(current_expiry, datetime):
            if current_expiry.tzinfo:
                active = current_expiry > datetime.now(current_expiry.tzinfo)
            else:
                active = current_expiry > now_utc
            if active:
                expiry_utc = (
                    current_expiry.astimezone(pytz.utc)
                    if current_expiry.tzinfo
                    else pytz.utc.localize(current_expiry)
                )
                expiry_text = expiry_utc.astimezone(TZ).strftime(
                    "%d-%m-%Y\n⏱️ Expiry Time: %I:%M:%S %p"
                )
                return await message.reply_text(
                    "🚫 <b>You already have active Premium access.</b>\n\n"
                    f"⏳ <b>Current expiry:</b> {expiry_text}\n\n"
                    "You cannot use this giveaway code while your Premium is active.",
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )

        # Atomically reserve one of the five uses and prevent the same user
        # from redeeming this code more than once, including concurrent requests.
        redeemed = await db.codes.find_one_and_update(
            {
                "_id": code,
                "used_count": {"$lt": GIVEAWAY_MAX_USES},
                "used_by": {"$ne": user_id},
            },
            {
                "$inc": {"used_count": 1},
                "$addToSet": {"used_by": user_id},
            },
            return_document=ReturnDocument.AFTER,
        )

        if not redeemed:
            latest_code = await db.codes.find_one({"_id": code})
            if not latest_code:
                return await message.reply_text("❌ Invalid or expired redeem code.")
            if user_id in latest_code.get("used_by", []):
                return await message.reply_text("⚠️ You have already used this redeem code.")
            return await message.reply_text("❌ This giveaway code has already been used by five users.")

        duration_seconds = int(redeemed.get("duration_seconds", GIVEAWAY_DURATION_DAYS * 86400))
        expiry_time = datetime.utcnow() + timedelta(seconds=duration_seconds)

        try:
            await db.update_user({"id": user_id, "expiry_time": expiry_time})
        except Exception:
            # Restore the reserved slot if Premium could not be saved.
            await db.codes.update_one(
                {"_id": code, "used_by": user_id},
                {"$pull": {"used_by": user_id}, "$inc": {"used_count": -1}},
            )
            raise

        expiry_text = pytz.utc.localize(expiry_time).astimezone(TZ).strftime(
            "%d-%m-%Y\n⏱️ Expiry Time: %I:%M:%S %p"
        )
        user = await client.get_users(user_id)
        remaining = max(0, int(redeemed.get("max_uses", GIVEAWAY_MAX_USES)) - int(redeemed.get("used_count", 1)))

        await message.reply_text(
            "🎉 <b>Premium activated successfully!</b>\n\n"
            f"👤 <b>User:</b> {user.mention}\n"
            f"⏳ <b>Premium duration:</b> <code>{GIVEAWAY_DURATION_DAYS} days</code>\n"
            f"⌛️ <b>Expiry:</b> {expiry_text}\n"
            f"🎟️ <b>Giveaway slots remaining:</b> <code>{remaining}/{GIVEAWAY_MAX_USES}</code>",
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )

        try:
            await client.send_message(
                PREMIUM_LOGS,
                text=(
                    "#Redeem_Premium_Giveaway 🎁\n\n"
                    f"👤 <b>User:</b> {user.mention}\n"
                    f"⚡ <b>User ID:</b> <code>{user_id}</code>\n"
                    f"⏳ <b>Duration:</b> <code>{GIVEAWAY_DURATION_DAYS} days</code>\n"
                    f"⌛️ <b>Expiry:</b> {expiry_text}\n"
                    f"🎟️ <b>Code uses:</b> <code>{redeemed.get('used_count', 1)}/{GIVEAWAY_MAX_USES}</code>"
                ),
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except Exception as log_error:
            logger.warning("Could not send redeem log for user %s: %s", user_id, log_error)

    except Exception as e:
        logger.exception("Redeem failed for user %s", user_id)
        await message.reply_text("⚠️ Redeem process failed. Please try again later.")
