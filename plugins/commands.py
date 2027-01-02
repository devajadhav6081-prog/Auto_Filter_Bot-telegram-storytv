import os
import re
import base64
import logging
import random
import asyncio
import string
import sys
import secrets
import html
from .pmfilter import auto_filter 
from Script import script
from datetime import datetime, timedelta
from database.refer import referdb
from database.config_db import mdb
from pyrogram.types import LinkPreviewOptions, InlineKeyboardButton, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup, CopyTextButton
from pyrogram import Client, filters, enums, StopPropagation
from pyrogram.errors import FloodWait, MediaEmpty, UserNotParticipant, ChannelInvalid, PeerIdInvalid, UserIsBlocked, InputUserDeactivated
from database.ia_filterdb import Media, Media2, get_file_details, unpack_new_file_id, get_bad_files, save_file
from database.users_chats_db import db
from info import (
    LOG_CHANNEL, IMDB_TEMPLATE, IS_VERIFY, TUTORIAL, TUTORIAL_2, TUTORIAL_3, EMOJI_MODE, REACTIONS,
    VERIFY_IMG, TWO_VERIFY_GAP, UPDATE_CHNL_LNK, PICS, PICS_URL, ADMINS, SUBSCRIPTION, OWNER_LNK , 
    OWNER_UPI_ID, QR_CODE, AUTH_CHANNELS, AUTH_REQ_CHANNELS, FSUB_PICS, THREE_VERIFY_GAP, CUSTOM_FILE_CAPTION,
    COVERX, PROTECT_CONTENT, DELETE_TIME, PREMIUM_STREAM_MODE, STREAM_MODE, SUPPORT_CHAT_ID, REQST_CHANNEL,
    LOG_CHANNEL, SHORTENER_API, SHORTENER_API2, SHORTENER_API3, SHORTENER_WEBSITE, SHORTENER_WEBSITE2, SHORTENER_WEBSITE3,
    TZ, PREMIUM_LOGS
)
from utils import get_settings, save_group_settings, is_subscribed, is_req_subscribed, get_size, get_shortlink, is_check_admin, temp, get_readable_time, get_time, generate_settings_text, clean_filename, get_random_mix_id

logger = logging.getLogger(__name__)

BATCH_FILES = {}
REQUEST_INVITE_LINK_CACHE: dict[int, str] = {}


@Client.on_message(filters.command("expire_redeem") & filters.user(ADMINS))
async def expire_redeem_code(client, message):
    if len(message.command) != 2:
        return await message.reply_text(
            "Usage: /expire_redeem CODE\nExample: /expire_redeem HAPPYNEWYEAR2027"
        )
    code = message.command[1].strip().upper()
    try:
        expired = await db.expire_redeem_code(code)
        if not expired:
            return await message.reply_text("❌ Code nahi mila, ya pehle hi disable hai.")

        used_users = list(dict.fromkeys(int(uid) for uid in expired.get("used_by", []) if str(uid).isdigit()))
        notice = (
            "<b>⚠️ Your Premium membership has expired</b>\n\n"
            f"🎟️ Redeem code: <code>{code}</code>\n\n"
            "This redeem code was expired by the bot admin, so the Premium plan activated with it has also been ended.\n"
            "Your normal verification and file limits now apply."
        )
        sent = 0
        failed = 0
        for user_id in used_users:
            try:
                await client.send_message(chat_id=user_id, text=notice, parse_mode=enums.ParseMode.HTML)
                sent += 1
            except Exception as notify_error:
                failed += 1
                logger.warning("Could not notify user %s about expired redeem code %s: %s", user_id, code, notify_error)

        uses = int(expired.get("uses", len(used_users)))
        max_uses = int(expired.get("max_uses", 0))
        users_label = "Unlimited" if max_uses >= 2147483647 else str(max_uses)
        await message.reply_text(
            "<b>✅ Redeem Code Disabled</b>\n\n"
            f"🔑 Code: <code>{code}</code>\n"
            f"📊 Redeemed: {uses}/{users_label}\n"
            f"📨 User notifications sent: {sent}\n"
            f"⚠️ Failed to notify: {failed}\n"
            f"🚫 Premium revoked: {int(expired.get('revoked_users', 0))} users."
        )
    except Exception:
        logger.exception("Could not expire Prime redeem code")
        await message.reply_text("⚠️ Code disable nahi ho paya. Dobara try karein.")

async def check_prime_download_quota(client, user_id: int):
    allowed, used, limit = await db.consume_prime_file_quota(user_id)
    if not allowed:
        await client.send_message(
            chat_id=user_id,
            text=f"⭐ Prime daily limit complete ({used}/{limit} today). Your current plan allows {limit} files per day."
        )
    return allowed


async def notify_daily_file_status(client, user_id: int):
    count = await db.increment_daily_file_count(user_id)
    if count <= 3:
        remaining = 3 - count
        text = (
            f"🎁 ꜰʀᴇᴇ ꜰɪʟᴇ {count}/3 — ɴᴏ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ ɴᴇᴇᴅᴇᴅ!\n"
            f"{remaining} ꜰʀᴇᴇ ꜰɪʟᴇ(s) ʟᴇꜰᴛ ʙᴇꜰᴏʀᴇ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ ꜱᴛᴀʀᴛꜱ."
        )
    elif count < 7:
        remaining = 7 - count
        text = (
            f"🎁 ꜰʀᴇᴇ ꜰɪʟᴇ {count}/7 — ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ ᴄᴏᴍᴘʟᴇᴛᴇ!\n"
            f"{remaining} ꜰɪʟᴇ(s) ʟᴇꜰᴛ ᴛᴏᴅᴀʏ."
        )
    else:
        text = (
            "🎁 ꜰʀᴇᴇ ꜰɪʟᴇ 7/7 — ᴛᴏᴅᴀʏ'ꜱ ʟɪᴍɪᴛ ᴄᴏᴍᴘʟᴇᴛᴇ!\n"
            "ɴᴇxᴛ ғʀᴇᴇ ғɪʟᴇꜱ ᴡɪʟʟ ʙᴇ ᴀᴠᴀɪʟᴀʙʟᴇ ᴛᴏᴍᴏʀʀᴏᴡ."
        )
    await client.send_message(chat_id=user_id, text=text)


@Client.on_message(filters.command("start") & filters.incoming)
async def start(client, message):
    try:
        if EMOJI_MODE:
            try:
                asyncio.create_task(message.react(emoji=random.choice(REACTIONS), big=True))
            except Exception:
                asyncio.create_task(message.react(emoji="⚡️"))
                pass
        m = message
        if len(m.command) == 2 and m.command[1].startswith(('notcopy', 'sendall')):
            _, userid, verify_id, file_id = m.command[1].split("_", 3)
            user_id = int(userid)
            grp_id = temp.VERIFICATIONS.get(user_id, 0)
            settings = await get_settings(grp_id)         
            verify_id_info = await db.get_verify_id_info(user_id, verify_id)
            if not verify_id_info or verify_id_info["verified"]:
                return await message.reply(script.LINK_EXPIRED_TXT)  

            if await db.user_verified(user_id):
                key = "third_time_verified"
            else:
                key = "second_time_verified" if await db.is_user_verified(user_id) else "last_verified"
            current_time = datetime.now(tz=TZ)
            await db.update_notcopy_user(user_id, {key:current_time})
            await db.update_verify_id_info(user_id, verify_id, {"verified":True})
            await db.mark_daily_verified(user_id)
            if key == "third_time_verified": 
                num = 3 
            else: 
                num =  2 if key == "second_time_verified" else 1 
            if key == "third_time_verified": 
                msg = script.THIRDT_VERIFY_COMPLETE_TEXT
            else:
                msg = script.SECOND_VERIFY_COMPLETE_TEXT if key == "second_time_verified" else script.VERIFY_COMPLETE_TEXT
            await client.send_message(settings['log'], script.VERIFIED_LOG_TEXT.format(m.from_user.mention, user_id, datetime.now(TZ).strftime('%d %B %Y'), num))
            await m.reply_photo(
                photo=(VERIFY_IMG),
                caption=msg.format(message.from_user.mention, get_readable_time(TWO_VERIFY_GAP)),
                parse_mode=enums.ParseMode.HTML
            )

            # Verification is complete: continue this same request into the
            # normal delivery flow instead of asking the user to press Try Again.
            delivery_data = (
                f"allfiles_{grp_id}_{file_id}"
                if message.command[1].startswith('sendall')
                else f"file_{grp_id}_{file_id}"
            )
            message.command = ["start", delivery_data]         
        if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
            buttons = [[
                        InlineKeyboardButton('❤️ ᴀᴅᴅ ᴍᴇ ᴛᴏ ʏᴏᴜʀ ɢʀᴏᴜᴘ ❤️', url=f'http://t.me/{temp.U_NAME}?startgroup=true')
                    ],[
                        InlineKeyboardButton('✧ Uᴘᴅᴀᴛᴇs Cʜᴀɴɴᴇʟ ✧', url=UPDATE_CHNL_LNK)
                      ]]
            reply_markup = InlineKeyboardMarkup(buttons)
            await message.reply(script.GSTART_TXT.format(message.from_user.mention if message.from_user else message.chat.title, temp.U_NAME, temp.B_NAME), reply_markup=reply_markup, link_preview_options=LinkPreviewOptions(is_disabled=True))

            await asyncio.sleep(2) 
            if not await db.get_chat(message.chat.id):
                total=await client.get_chat_members_count(message.chat.id)
                await client.send_message(LOG_CHANNEL, script.LOG_TEXT_G.format(message.chat.title, message.chat.id, total, "Unknown"))       
                await db.add_chat(message.chat.id, message.chat.title)
            return 
        if not await db.is_user_exist(message.from_user.id):
            await db.add_user(message.from_user.id, message.from_user.first_name)
            await client.send_message(LOG_CHANNEL, script.LOG_TEXT_P.format(message.from_user.id, message.from_user.mention))
        if len(message.command) != 2:
            buttons = [[
                        InlineKeyboardButton('✧ Hᴇʟᴘ ✧', callback_data='help'),
                        InlineKeyboardButton('✧ Uᴘɢʀᴀᴅᴇ ✧', callback_data="premium_info"),
                    ],[
                        InlineKeyboardButton('✧ Uᴘᴅᴀᴛᴇs Cʜᴀɴɴᴇʟ ✧', url=UPDATE_CHNL_LNK)
                    ]]
            reply_markup = InlineKeyboardMarkup(buttons)
            current_time = datetime.now(TZ)
            curr_time = current_time.hour        
            if curr_time < 12:
                gtxt = "ɢᴏᴏᴅ ᴍᴏʀɴɪɴɢ 🌞" 
            elif curr_time < 17:
                gtxt = "ɢᴏᴏᴅ ᴀғᴛᴇʀɴᴏᴏɴ 🌓" 
            elif curr_time < 21:
                gtxt = "ɢᴏᴏᴅ ᴇᴠᴇɴɪɴɢ 🌘"
            else:
                gtxt = "ɢᴏᴏᴅ ɴɪɢʜᴛ 🌑"
            if len(PICS) == 1:
                PIC = PICS[0]
            else:
                try:      
                    PIC = f"{random.choice(PICS_URL)}?r={get_random_mix_id()}"
                except Exception:
                    PIC = random.choice(PICS)
            try:
                await message.reply_photo(
                    photo=PIC,
                    caption=script.START_TXT.format(message.from_user.mention, gtxt, temp.U_NAME, temp.B_NAME),
                    reply_markup=reply_markup,
                    parse_mode=enums.ParseMode.HTML
                )
            except Exception:
                await message.reply_text(
                    text=script.START_TXT.format(message.from_user.mention, gtxt, temp.U_NAME, temp.B_NAME),
                    reply_markup=reply_markup,
                    parse_mode=enums.ParseMode.HTML
                )
            return

        if len(message.command) == 2 and message.command[1] in ["subscribe", "error", "okay", "help"]:
            buttons = [[
                        InlineKeyboardButton('✧ Hᴇʟᴘ ✧', callback_data='help'),
                        InlineKeyboardButton('✧ Uᴘɢʀᴀᴅᴇ ✧', callback_data="premium_info"),
                    ],[
                        InlineKeyboardButton('✧ Uᴘᴅᴀᴛᴇs Cʜᴀɴɴᴇʟ ✧', url=UPDATE_CHNL_LNK)
                    ]]
            reply_markup = InlineKeyboardMarkup(buttons)
            current_time = datetime.now(TZ)
            curr_time = current_time.hour        
            if curr_time < 12:
                gtxt = "ɢᴏᴏᴅ ᴍᴏʀɴɪɴɢ 🌞" 
            elif curr_time < 17:
                gtxt = "ɢᴏᴏᴅ ᴀғᴛᴇʀɴᴏᴏɴ 🌓" 
            elif curr_time < 21:
                gtxt = "ɢᴏᴏᴅ ᴇᴠᴇɴɪɴɢ 🌘"
            else:
                gtxt = "ɢᴏᴏᴅ ɴɪɢʜᴛ 🌑"
            if len(PICS) == 1:
                PIC = PICS[0]
            else:
                try:
                    PIC = f"{random.choice(PICS_URL)}?r={get_random_mix_id()}"
                except Exception:
                    PIC = random.choice(PICS)
            try:
                await message.reply_photo(
                    photo=PIC,
                    caption=script.START_TXT.format(message.from_user.mention, gtxt, temp.U_NAME, temp.B_NAME),
                    reply_markup=reply_markup,
                    parse_mode=enums.ParseMode.HTML
                )
            except Exception:
                await message.reply_text(
                    text=script.START_TXT.format(message.from_user.mention, gtxt, temp.U_NAME, temp.B_NAME),
                    reply_markup=reply_markup,
                    parse_mode=enums.ParseMode.HTML
                )
            return
        if message.command[1].startswith("reff_"):
            try:
                user_id = int(message.command[1].split("_")[1])
            except ValueError:
                await message.reply_text("<b>‼️ ɪɴᴠᴀʟɪᴅ ʀᴇꜰᴇʀ!</b>")
                return
            if user_id == message.from_user.id:
                await message.reply_text(script.REFER_SELF_ALRT)
                return
            if referdb.is_user_in_list(message.from_user.id):
                await message.reply_text(script.REFER_ALREADY_ALRT)
                return
            if await db.is_user_exist(message.from_user.id): 
                await message.reply_text(script.REFER_ALREADY_JOINED_ALRT)
                return 
            try:
                uss = await client.get_users(user_id)
            except Exception:
                return 	    
            referdb.add_user(message.from_user.id)
            fromuse = referdb.get_refer_points(user_id) + 10
            if fromuse == 100:
                referdb.add_refer_points(user_id, 0) 
                await message.reply_text(script.REFER_INVITED_ALRT.format(uss.mention))		    
                await client.send_message(chat_id=user_id, text=script.REFER_CONGRATS_ALRT.format(message.from_user.mention)) 	
                seconds = 2592000
                if seconds > 0:
                    expiry_time = datetime.now() + timedelta(seconds=seconds)
                    user_data = {"id": user_id, "expiry_time": expiry_time}  # Using "id" instead of "user_id"  
                    await db.update_user(user_data)  # Use the update_user method to update or insert user data		    
                    await client.send_message(
                        chat_id=user_id,
                        text=f"<b>Hᴇʏ {uss.mention}\n\nYᴏᴜ ɢᴏᴛ 1 ᴍᴏɴᴛʜ ᴘʀᴇᴍɪᴜᴍ sᴜʙsᴄʀɪᴘᴛɪᴏɴ ʙʏ ɪɴᴠɪᴛɪɴɢ 10 ᴜsᴇʀs ❗</b>",
                        link_preview_options=LinkPreviewOptions(is_disabled=True)              
                    )
                for admin in ADMINS:
                    await client.send_message(chat_id=admin, text=f"Sᴜᴄᴄᴇss ғᴜʟʟʏ ᴛᴀsᴋ ᴄᴏᴍᴘʟᴇᴛᴇᴅ ʙʏ ᴛʜɪs ᴜsᴇʀ:\n\nuser Nᴀᴍᴇ: {uss.mention}\n\nUsᴇʀ ɪᴅ: {uss.id}!")	
            else:
                referdb.add_refer_points(user_id, fromuse)
                await message.reply_text(script.REFER_INVITED_ALRT.format(uss.mention))
                await client.send_message(user_id, script.REFER_CONGRATS_ALRT.format(message.from_user.mention))
            return

        if len(message.command) == 2 and message.command[1] in ["premium"]:
            buttons = [[
                        InlineKeyboardButton('📲 ꜱᴇɴᴅ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ', url=OWNER_LNK)
                      ],[
                        InlineKeyboardButton('UPI ID Copy Karein ??', copy_text=CopyTextButton(text=OWNER_UPI_ID), style=enums.ButtonStyle.PRIMARY)
                      ],[
                        InlineKeyboardButton('❌ ᴄʟᴏꜱᴇ ❌', callback_data='close_data', style=enums.ButtonStyle.DANGER)
                      ]]
            reply_markup = InlineKeyboardMarkup(buttons)
            await message.reply_photo(
                photo=(SUBSCRIPTION),
                caption=script.PREPLANS_TXT.format(message.from_user.mention, OWNER_UPI_ID, QR_CODE),
                reply_markup=reply_markup,
                parse_mode=enums.ParseMode.HTML
            )
            return  

        if len(message.command) == 2 and message.command[1].startswith('getfile'):
            movies = message.command[1].split("-", 1)[1] 
            movie = movies.replace('-',' ')
            message.text = movie 
            await auto_filter(client, message)
            raise StopPropagation

        data = message.command[1]
        # The retry deep-link is accepted only after verification (or for premium users).
        # It then continues through the same normal file-delivery and force-join checks.
        if data.startswith(("retry_", "retryall_")):
            retry_all = data.startswith("retryall_")
            retry_payload = data[len("retryall_"):] if retry_all else data[len("retry_"):]
            try:
                retry_grp_id, retry_file_id = retry_payload.split("_", 1)
                retry_user_id = message.from_user.id
                retry_premium = await db.has_premium_access(retry_user_id)
                retry_verified = await db.is_daily_verified_today(retry_user_id)
                if not retry_premium and not retry_verified:
                    return await message.reply_text(
                        "⚠️ ᴘᴇʜʟᴇ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ ᴘᴜʀᴀ ᴋᴀʀᴇɪɴ, ᴘʜɪʀ ᴛʀʏ ᴀɢᴀɪɴ ᴅᴀʙᴀʏᴇɪɴ."
                    )
                await message.reply_text(
                    "🎉 ᴄᴏɴɢʀᴀᴛᴜʟᴀᴛɪᴏɴs! ᴀᴀᴘᴋɪ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ ᴄᴏᴍᴘʟᴇᴛᴇ ʜᴏ ɢᴀʏɪ. ʏᴇ ʟᴏ ᴀᴀᴘᴋɪ ꜰɪʟᴇ/ᴍᴏᴠɪᴇ! 🎬"
                )
                data = f"{'allfiles' if retry_all else 'file'}_{retry_grp_id}_{retry_file_id}"
            except Exception:
                return await message.reply_text("⚠️ ɪɴᴠᴀʟɪᴅ ᴛʀʏ ᴀɢᴀɪɴ ʟɪɴᴋ. ᴘʟᴇᴀsᴇ ʀᴇǫᴜᴇsᴛ ᴛʜᴇ ꜰɪʟᴇ ᴀɢᴀɪɴ.")
        try:
            _, grp_id, file_id = data.split("_", 2)
            grp_id = int(grp_id)
        except Exception:
            grp_id = 0
            file_id = data

        decoded_file_id = file_id
        if not data.startswith("allfiles"):
            try:
                raw = base64.urlsafe_b64decode(file_id + "=" * (-len(file_id) % 4))
                sep = raw.find(b"_")
                if sep != -1:
                    decoded_file_id = raw[sep + 1:].decode("latin1")
            except Exception:
                pass

        file_details_task = asyncio.create_task(get_file_details(decoded_file_id))

        # Force-join is checked fresh for EVERY file request, including premium users.
        try:
            settings = await get_settings(grp_id)
            req_channel_ids = {int(ch) for ch in AUTH_REQ_CHANNELS}
            configured_fsub = (settings.get('fsub', []) if settings else []) + AUTH_CHANNELS
            fsub_channels = [
                ch for ch in dict.fromkeys(configured_fsub)
                if int(ch) not in req_channel_ids
            ]
            btn = []
            if fsub_channels:
                btn += await is_subscribed(client, message.from_user.id, fsub_channels)
            if AUTH_REQ_CHANNELS:
                btn += await is_req_subscribed(client, message.from_user.id, AUTH_REQ_CHANNELS)

            if btn:
                if len(message.command) > 1 and "_" in message.command[1]:
                    kk, original_file_id = message.command[1].split("_", 1)
                    btn.append([
                        InlineKeyboardButton("♻️ ᴛʀʏ ᴀɢᴀɪɴ ♻️", callback_data=f"checksub#{kk}#{original_file_id}")
                    ])
                await message.reply_photo(
                    photo=random.choice(FSUB_PICS) if FSUB_PICS else "https://graph.org/file/7478ff3eac37f4329c3d8.jpg",
                    caption=script.FORCESUB_TXT.format(message.from_user.mention),
                    reply_markup=InlineKeyboardMarkup(btn),
                    parse_mode=enums.ParseMode.HTML
                )
                file_details_task.cancel()
                return
        except Exception as e:
            logger.exception("Force-subscription verification failed; blocking file delivery: %s", e)
            file_details_task.cancel()
            await message.reply_text(
                "⚠️ Channel membership check abhi complete nahi ho paaya. Kripya thodi der baad dobara Try Again karein."
            )
            return

        user_id = m.from_user.id
        is_premium = await db.has_premium_access(user_id)
        daily_file_count = 0
        verified_today = False
        if not is_premium:
            daily_file_count = await db.get_daily_file_count(user_id)
            verified_today = await db.is_daily_verified_today(user_id)
            if daily_file_count >= 7:
                return await message.reply_text(
                    "🎁 ᴀᴀᴊ ᴋɪ 7/7 ꜰʀᴇᴇ ꜰɪʟᴇ ʟɪᴍɪᴛ ᴘᴜʀɪ ʜᴏ ɢᴀʏɪ ʜᴀɪ.\nᴋʀɪᴘʏᴀ ᴋᴀʟ ᴅᴏʙᴀʀᴀ ᴛʀʏ ᴋᴀʀᴇɪɴ."
                )
            try:
                grp_id = int(grp_id)
                settings = await get_settings(grp_id)
                if (IS_VERIFY or settings.get("is_verify", False)) and daily_file_count >= 3:
                    if not verified_today:
                        verify_id = ''.join(random.choices(string.ascii_uppercase + string.digits, k=7))
                        await db.create_verify_id(user_id, verify_id)
                        temp.VERIFICATIONS[user_id] = grp_id
                        if message.command[1].startswith('allfiles'):
                            verify = await get_shortlink(f"https://telegram.me/{temp.U_NAME}?start=sendall_{user_id}_{verify_id}_{file_id}", grp_id, False, False)
                        else:
                            verify = await get_shortlink(f"https://telegram.me/{temp.U_NAME}?start=notcopy_{user_id}_{verify_id}_{file_id}", grp_id, False, False)
                        # Shortener may fail or return an invalid URL when its API/domain
                        # is not configured. Keep verification usable with the original deep link.
                        original_verify_link = (
                            f"https://telegram.me/{temp.U_NAME}?start=sendall_{user_id}_{verify_id}_{file_id}"
                            if message.command[1].startswith('allfiles')
                            else f"https://telegram.me/{temp.U_NAME}?start=notcopy_{user_id}_{verify_id}_{file_id}"
                        )
                        if not isinstance(verify, str) or not verify.startswith(("https://", "http://")):
                            logger.error("Shortener returned an invalid verification URL; using bot deep link.")
                            verify = original_verify_link
                        buttons = [[
                            InlineKeyboardButton(text="♻️ ᴄʟɪᴄᴋ ʜᴇʀᴇ ᴛᴏ ᴠᴇʀɪꜰʏ ♻️", url=verify)
                        ], [
                            InlineKeyboardButton(
                                text="⁉️ ʜᴏᴡ ᴛᴏ ᴠᴇʀɪꜰʏ ⁉️",
                                url="https://t.me/verify_kaise_kare_storyTV/3"
                            )
                        ]]
                        n=await m.reply_text(
                            text=(
                                "🎁 3/3 ғʀᴇᴇ ꜰɪʟᴇꜱ ᴜꜱᴇᴅ!\n"
                                "ᴀɢʟɪ 4 ꜰɪʟᴇꜱ ᴘᴀᴀɴᴇ ᴋᴇ ʟɪʏᴇ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ ᴘᴜʀᴀ ᴋᴀʀᴇɪɴ."
                            ),
                            protect_content=True,
                            reply_markup=InlineKeyboardMarkup(buttons),
                            parse_mode=enums.ParseMode.HTML
                        )
                        await asyncio.sleep(300)
                        await n.delete()
                        await m.delete()
                        return
            except Exception as e:
                logger.exception("Error in daily verification gate: %s", e)
                return await message.reply_text("⚠️ Verification abhi complete nahi ho paaya. Kripya thodi der baad dobara try karein.")

        files_ = await file_details_task
        if data.startswith("allfiles"):
            try:
                files = temp.GETALL.get(file_id)
                if not files:
                    return await message.reply('<b><i>ɴᴏ ꜱᴜᴄʜ ꜰɪʟᴇ ᴇxɪꜱᴛꜱ !</b></i>')
                if not is_premium:
                    remaining_slots = max(0, (7 if verified_today else 3) - await db.get_daily_file_count(user_id))
                    files = files[:remaining_slots]
                    if not files:
                        return await message.reply_text("🎁 ᴀᴀᴊ ᴋɪ 7/7 ꜰʀᴇᴇ ꜰɪʟᴇ ʟɪᴍɪᴛ ᴘᴜʀɪ ʜᴏ ɢᴀʏɪ ʜᴀɪ. ᴋᴀʟ ᴅᴏʙᴀʀᴀ ᴛʀʏ ᴋᴀʀᴇɪɴ.")
                send_allfiles = []
                cover = None
                for file in files:
                    if is_premium and not await check_prime_download_quota(client, user_id):
                        break
                    file_id = file.file_id
                    files_ = await get_file_details(file_id)
                    files1 = files_[0]
                    title = clean_filename(files1.file_name)
                    cover = files1.cover
                    size = get_size(files1.file_size)
                    f_caption = files1.caption
                    settings = await get_settings(int(grp_id))
                    DREAMX_CAPTION = settings.get('caption', CUSTOM_FILE_CAPTION)
                    if DREAMX_CAPTION:
                        try:
                            f_caption=DREAMX_CAPTION.format(file_name= '' if title is None else title, file_size='' if size is None else size, file_caption='' if f_caption is None else f_caption)
                        except Exception as e:
                            logger.warning("Failed to format caption: %s", e)
                            f_caption = clean_filename(files1.file_name)
                    if f_caption is None:
                        f_caption = f"{clean_filename(files1.file_name)}"
                    btn = await stream_buttons(message.from_user.id, file_id)
                    if files1.file_type == 'video':
                        msg = await client.send_video(
                            chat_id=message.from_user.id,
                            video=file_id,
                            caption=f_caption,
                            video_cover=cover,
                            protect_content=not is_premium,
                            reply_markup=InlineKeyboardMarkup(btn)
                        )
                    else:
                        msg = await client.send_cached_media(
                            chat_id=message.from_user.id,
                            file_id=file_id,
                            caption=f_caption,
                            protect_content=not is_premium,
                            reply_markup=InlineKeyboardMarkup(btn)
                        )
                    send_allfiles.append(msg)
                    if not is_premium:
                        await notify_daily_file_status(client, user_id)
                k = await client.send_message(chat_id=message.from_user.id, text=script.DEL_MSG.format(get_time(DELETE_TIME)), parse_mode=enums.ParseMode.HTML)

                await asyncio.sleep(DELETE_TIME)
                if send_allfiles:
                    await client.delete_messages(chat_id=message.from_user.id, message_ids=[x.id for x in send_allfiles])
                await k.edit_text("<b>ʏᴏᴜʀ ᴀʟʟ ᴠɪᴅᴇᴏꜱ/ꜰɪʟᴇꜱ ᴀʀᴇ ᴅᴇʟᴇᴛᴇᴅ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ !\nᴋɪɴᴅʟʏ ꜱᴇᴀʀᴄʜ ᴀɢᴀɪɴ</b>")
                return
            except MediaEmpty:
                await message.reply('<b>⚠️ ꜰɪʟᴇ ɪꜱ ᴄᴜʀʀᴇɴᴛʟʏ ᴜɴᴀᴠᴀɪʟᴀʙʟᴇ. ᴘʟᴇᴀꜱᴇ ᴛʀʏ ᴀɢᴀɪɴ ʟᴀᴛᴇʀ!</b>')
                return
            except Exception as e:
                logger.exception("Error in allfiles handler: %s", e)
                return

        settings = await get_settings(int(grp_id))
        if not files_:
            file_id = decoded_file_id
            try:
                details = await get_file_details(file_id)
                cover = None
                is_video = False
                if details:
                    if COVERX:
                        cover = details[0].cover if details[0].cover else None
                    is_video = details[0].file_type == 'video'
                if is_premium and not await check_prime_download_quota(client, user_id):
                    return
                btn = await stream_buttons(message.from_user.id, file_id)
                if is_video:
                    msg = await client.send_video(
                        chat_id=message.from_user.id,
                        video=file_id,
                        video_cover=cover,
                        protect_content=not is_premium,
                        reply_markup=InlineKeyboardMarkup(btn)
                    )
                else:
                    msg = await client.send_cached_media(
                        chat_id=message.from_user.id,
                        file_id=file_id,
                        protect_content=not is_premium,
                        reply_markup=InlineKeyboardMarkup(btn)
                    )

                filetype = msg.media
                file = getattr(msg, filetype.value)
                title = clean_filename(file.file_name)
                size=get_size(file.file_size)
                f_caption = f"<code>{title}</code>"
                settings = await get_settings(int(grp_id))
                DREAMX_CAPTION = settings.get('caption', CUSTOM_FILE_CAPTION)
                if DREAMX_CAPTION:
                    try:
                        f_caption=DREAMX_CAPTION.format(file_name= '' if title is None else title, file_size='' if size is None else size, file_caption='')
                    except Exception as e:
                        logger.warning("Failed to format caption: %s", e)
                        f_caption = f"<code>{title}</code>"
                await msg.edit_caption(f_caption, reply_markup=InlineKeyboardMarkup(btn))
                if not is_premium:
                    await notify_daily_file_status(client, user_id)
                k = await msg.reply(script.DEL_MSG.format(get_time(DELETE_TIME)), parse_mode=enums.ParseMode.HTML)
                await asyncio.sleep(DELETE_TIME)
                await msg.delete()
                await k.edit_text("<b>ʏᴏᴜʀ ᴠɪᴅᴇᴏ / ꜰɪʟᴇ ɪꜱ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴅᴇʟᴇᴛᴇᴅ !!</b>")
                return
            except MediaEmpty:
                return await message.reply('<b>⚠️ ꜰɪʟᴇ ɪꜱ ᴄᴜʀʀᴇɴᴛʟʏ ᴜɴᴀᴠᴀɪʟᴀʙʟᴇ. ᴘʟᴇᴀꜱᴇ ᴛʀʏ ᴀɢᴀɪɴ ʟᴀᴛᴇʀ!</b>')
            except Exception as e:
                logger.exception("Error in file details: %s", e)
                pass
            return await message.reply('<b>❌ ɴᴏ ꜱᴜᴄʜ ꜰɪʟᴇ ᴇxɪꜱᴛꜱ !</b>')

        files = files_[0]
        title = clean_filename(files.file_name)
        size = get_size(files.file_size)
        cover = files.cover if files.cover else None
        f_caption = files.caption
        settings = await get_settings(int(grp_id))            
        DREAMX_CAPTION = settings.get('caption', CUSTOM_FILE_CAPTION)
        if DREAMX_CAPTION:
            try:
                f_caption=DREAMX_CAPTION.format(file_name= '' if title is None else title, file_size='' if size is None else size, file_caption='' if f_caption is None else f_caption)
            except Exception as e:
                logger.warning("Failed to format caption: %s", e)
                f_caption = clean_filename(files.file_name)
        if f_caption is None:
            f_caption = clean_filename(files.file_name)
        if is_premium and not await check_prime_download_quota(client, user_id):
            return
        btn = await stream_buttons(message.from_user.id, file_id)
        if files.file_type == 'video':
            msg = await client.send_video(
                chat_id=message.from_user.id,
                video=file_id,
                caption=f_caption,
                video_cover=cover,
                protect_content=not is_premium,
                reply_markup=InlineKeyboardMarkup(btn)
            )
        else:
            msg = await client.send_cached_media(
                chat_id=message.from_user.id,
                file_id=file_id,
                caption=f_caption,
                protect_content=not is_premium,
                reply_markup=InlineKeyboardMarkup(btn)
            )
        
        if not is_premium:
            await notify_daily_file_status(client, user_id)
        k = await msg.reply(script.DEL_MSG.format(get_time(DELETE_TIME)), parse_mode=enums.ParseMode.HTML)
        await asyncio.sleep(DELETE_TIME)
        await msg.delete()
        await k.edit_text("<b>ʏᴏᴜʀ ᴠɪᴅᴇᴏ / ꜰɪʟᴇ ɪꜱ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴅᴇʟᴇᴛᴇᴅ !!</b>")
        return
    except StopPropagation:
        raise
    except MediaEmpty:
        return await message.reply('<b>⚠️ ꜰɪʟᴇ ɪꜱ ᴄᴜʀʀᴇɴᴛʟʏ ᴜɴᴀᴠᴀɪʟᴀʙʟᴇ. ᴘʟᴇᴀꜱᴇ ᴛʀʏ ᴀɢᴀɪɴ ʟᴀᴛᴇʀ!</b>')
    except Exception as e:
        logger.exception(f"Error In /start command - {e}")
        pass

async def stream_buttons(user_id: int, file_id: str):
    if STREAM_MODE and not PREMIUM_STREAM_MODE:
        return [
            [InlineKeyboardButton('🚀 ꜰᴀꜱᴛ ᴅᴏᴡɴʟᴏᴀᴅ / ᴡᴀᴛᴄʜ ᴏɴʟɪɴᴇ 🖥️', callback_data=f'generate_stream_link:{file_id}')],
            [InlineKeyboardButton('ℹ️ ᴠɪᴇᴡ ᴀᴜᴅɪᴏ & ꜱᴜʙꜱ ɪɴꜰᴏ ℹ️', callback_data=f'extract_data:{file_id}')],
            [InlineKeyboardButton('📌 ᴊᴏɪɴ ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ 📌', url=UPDATE_CHNL_LNK)]
        ]
    elif STREAM_MODE and PREMIUM_STREAM_MODE:
        if not await db.has_premium_access(user_id):
            return [
                [InlineKeyboardButton('🚀 ꜰᴀꜱᴛ ᴅᴏᴡɴʟᴏᴀᴅ / ᴡᴀᴛᴄʜ ᴏɴʟɪɴᴇ 🖥️', callback_data='prestream')],
                [InlineKeyboardButton('ℹ️ ᴠɪᴇᴡ ᴀᴜᴅɪᴏ & ꜱᴜʙꜱ ɪɴꜰᴏ ℹ️', callback_data='prestream')],
                [InlineKeyboardButton('📌 ᴊᴏɪɴ ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ 📌', url=UPDATE_CHNL_LNK)]
            ]
        else:
            return [
                [InlineKeyboardButton('🚀 ꜰᴀꜱᴛ ᴅᴏᴡɴʟᴏᴀᴅ / ᴡᴀᴛᴄʜ ᴏɴʟɪɴᴇ 🖥️', callback_data=f'generate_stream_link:{file_id}')],
                [InlineKeyboardButton('ℹ️ ᴠɪᴇᴡ ᴀᴜᴅɪᴏ & ꜱᴜʙꜱ ɪɴꜰᴏ ℹ️', callback_data=f'extract_data:{file_id}')],
                [InlineKeyboardButton('📌 ᴊᴏɪɴ ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ 📌', url=UPDATE_CHNL_LNK)]
            ]
    else:
        return [[InlineKeyboardButton('📌 ᴊᴏɪɴ ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ 📌', url=UPDATE_CHNL_LNK)]]
    
@Client.on_message(filters.command('logs') & filters.user(ADMINS))
async def log_file(client, message):
    """Send log file"""
    try:
        await message.reply_document('DreamXlogs.txt', caption="📑 **ʟᴏɢꜱ**")
    except Exception as e:
        await message.reply(str(e))

@Client.on_message(filters.command('save') & filters.user(ADMINS))
async def save_file_handler(client, message):
    """Save file to database"""
    reply = message.reply_to_message
    if reply and reply.media:
        msg = await message.reply("Pʀᴏᴄᴇssɪɴɢ...⏳")
    else:
        await message.reply('Rᴇᴘʟʏ ᴛᴏ ғɪʟᴇ ᴡɪᴛʜ /save ᴡʜɪᴄʜ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ sᴀᴠᴇ')
        return

    try:
        for file_type in ("document", "video", "audio"):
            media = getattr(reply, file_type, None)
            if media is not None:
                break
        else:
            await msg.edit('Tʜɪs ɪs ɴᴏᴛ sᴜᴘᴘᴏʀᴛᴇᴅ ғɪʟᴇ ғᴏʀᴍᴀᴛ')
            return
        
        file_id, file_ref = unpack_new_file_id(media.file_id)
        media.file_type = file_type
        media.caption = reply.caption
        success, status = await save_file(media)
        if success:
            await msg.edit('Fɪʟᴇ ɪs sᴜᴄᴄᴇssғᴜʟʟʏ sᴀᴠᴇᴅ ᴛᴏ ᴅᴀᴛᴀʙᴀsᴇ ✅')
        elif status == 0:
            await msg.edit('Fɪʟᴇ ᴀʟʀᴇᴀᴅʏ ᴇxɪsᴛs ɪɴ ᴅᴀᴛᴀʙᴀsᴇ ⚠️')
        elif status == 2:
            await msg.edit('Eʀʀᴏʀ: Fɪʟᴇ ᴠᴀʟɪᴅᴀᴛɪᴏɴ ғᴀɪʟᴇᴅ ❌')
        else:
            await msg.edit('Eʀʀᴏʀ: Fᴀɪʟᴇᴅ ᴛᴏ sᴀᴠᴇ ғɪʟᴇ ❌')
    except Exception as e:
        logger.exception("Error saving file: %s", e)
        await msg.edit(f'Aɴ ᴜɴᴇxᴘᴇᴄᴛᴇᴅ ᴇʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {e} ❌')


@Client.on_message(filters.command('delete') & filters.user(ADMINS))
async def delete(client, message):
    """Delete a file from the file database and sync its auto-post record."""
    reply = message.reply_to_message
    if not reply or not reply.media:
        await message.reply('Rᴇᴘʟʏ ᴛᴏ ғɪʟᴇ ᴡɪᴛʜ /delete ᴡʜɪᴄʜ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ ᴅᴇʟᴇᴛᴇ')
        return

    msg = await message.reply("Pʀᴏᴄᴇssɪɴɢ...⏳")
    for file_type in ("document", "video", "audio"):
        media = getattr(reply, file_type, None)
        if media is not None:
            break
    else:
        await msg.edit('Tʜɪs ɪs ɴᴏᴛ sᴜᴘᴘᴏʀᴛᴇᴅ ғɪʟᴇ ғᴏʀᴍᴀᴛ')
        return

    try:
        file_id, file_ref = unpack_new_file_id(media.file_id)
        deleted_count = 0

        if await Media.count_documents({'file_id': file_id}):
            result = await Media.collection.delete_one({'_id': file_id})
        else:
            result = await Media2.collection.delete_one({'_id': file_id})
        deleted_count = result.deleted_count

        if not deleted_count:
            file_name = re.sub(r"(_|\-|\.|\+)", " ", str(media.file_name))
            criteria = {
                'file_name': file_name,
                'file_size': media.file_size,
                'mime_type': media.mime_type
            }
            result = await Media.collection.delete_many(criteria)
            deleted_count = result.deleted_count
            if not deleted_count:
                result = await Media2.collection.delete_many(criteria)
                deleted_count = result.deleted_count
            if not deleted_count:
                criteria['file_name'] = media.file_name
                result = await Media.collection.delete_many(criteria)
                deleted_count = result.deleted_count
            if not deleted_count:
                result = await Media2.collection.delete_many(criteria)
                deleted_count = result.deleted_count

        if not deleted_count:
            await msg.edit('Fɪʟᴇ ɴᴏᴛ ғᴏᴜɴᴅ ɪɴ ᴅᴀᴛᴀʙᴀsᴇ ❌')
            return

        # Keep the movie auto-post database in sync with the deleted file.
        try:
            if not hasattr(db, 'movie_updates'):
                db.movie_updates = db.db.movie_updates

            matching_movies = await db.movie_updates.find(
                {'files.filename': media.file_name}
            ).to_list(length=None)

            for movie_doc in matching_movies:
                await db.movie_updates.update_one(
                    {'_id': movie_doc['_id']},
                    {'$pull': {'files': {'filename': media.file_name}}}
                )
                updated_doc = await db.movie_updates.find_one({'_id': movie_doc['_id']})

                if updated_doc and not updated_doc.get('files'):
                    # No indexed files remain: remove the stale auto-post as well.
                    message_id = updated_doc.get('message_id')
                    if message_id:
                        try:
                            from plugins.channel import MOVIE_UPDATE_CHANNEL
                            await client.delete_messages(
                                chat_id=MOVIE_UPDATE_CHANNEL,
                                message_ids=message_id
                            )
                        except Exception:
                            logger.exception(
                                "Could not delete empty movie auto-post for %s",
                                movie_doc['_id']
                            )
                    await db.movie_updates.delete_one({'_id': movie_doc['_id']})
                elif updated_doc:
                    # Refresh the channel caption/quality list after removing one file.
                    try:
                        from plugins.channel import update_movie_message
                        await update_movie_message(client, movie_doc['_id'])
                    except Exception:
                        logger.exception(
                            "Could not refresh movie auto-post after deleting %s",
                            media.file_name
                        )
        except Exception:
            logger.exception(
                "File deleted, but movie_updates cleanup failed for %s",
                media.file_name
            )

        await msg.edit('Fɪʟᴇ ɪs sᴜᴄᴄᴇssғᴜʟʟʏ ᴅᴇʟᴇᴛᴇᴅ ғʀᴏᴍ ᴅᴀᴛᴀʙᴀsᴇ ✅')
    except Exception as e:
        logger.exception("Error deleting indexed file: %s", e)
        await msg.edit('Fɪʟᴇ ᴅᴇʟᴇᴛᴇ ᴋᴀʀᴛᴇ ᴡᴀᴋᴛ ᴇʀʀᴏʀ ᴀᴀʏᴀ ❌')

@Client.on_message(filters.command('deleteall') & filters.user(ADMINS))
async def delete_all_index(client, message):
    await message.reply_text(
        'ᴛʜɪꜱ ᴡɪʟʟ ᴅᴇʟᴇᴛᴇ ᴀʟʟ ʏᴏᴜʀ ɪɴᴅᴇxᴇᴅ ꜰɪʟᴇꜱ !\nᴅᴏ ʏᴏᴜ ꜱᴛɪʟʟ ᴡᴀɴᴛ ᴛᴏ ᴄᴏɴᴛɪɴᴜᴇ ?',
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        text="⚠️ ʏᴇꜱ ⚠️", callback_data="autofilter_delete", style=enums.ButtonStyle.DANGER
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="❌ ɴᴏ ❌", callback_data="close_data"
                    )
                ],
            ]
        ),
    )

@Client.on_message(filters.command('settings'))
async def settings(client, message):
    user_id = message.from_user.id if message.from_user else None
    if not user_id:
        return await message.reply("ʏᴏᴜ'ʀᴇ ᴀɴᴏɴʏᴍᴏᴜꜱ ᴀᴅᴍɪɴ.")
    chat_type = message.chat.type
    if chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        grp_id = message.chat.id
        if not await is_check_admin(client, grp_id, message.from_user.id):
            return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
        await db.connect_group(grp_id, user_id)
        btn = [[
                InlineKeyboardButton("👤 ᴏᴘᴇɴ ɪɴ ᴘʀɪᴠᴀᴛᴇ ᴄʜᴀᴛ 👤", callback_data=f"opnsetpm#{grp_id}")
              ],[
                InlineKeyboardButton("👥 ᴏᴘᴇɴ ʜᴇʀᴇ 👥", callback_data=f"opnsetgrp#{grp_id}")
              ]]
        await message.reply_text(
                text="<b>ᴡʜᴇʀᴇ ᴅᴏ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ ᴏᴘᴇɴ ꜱᴇᴛᴛɪɴɢꜱ ᴍᴇɴᴜ ? ⚙️</b>",
                reply_markup=InlineKeyboardMarkup(btn),
                link_preview_options=LinkPreviewOptions(is_disabled=True),
                parse_mode=enums.ParseMode.HTML
        )
    elif chat_type == enums.ChatType.PRIVATE:
        connected_groups = await db.get_connected_grps(user_id)
        if not connected_groups:
            return await message.reply_text("Nᴏ Cᴏɴɴᴇᴄᴛᴇᴅ Gʀᴏᴜᴘs Fᴏᴜɴᴅ .")
        group_list = []
        for group in connected_groups:
            try:
                Chat = await client.get_chat(group)
                group_list.append([ InlineKeyboardButton(text=Chat.title, callback_data=f"grp_pm#{Chat.id}") ])
            except Exception:
                pass
        await message.reply_text(
                    "⚠️ ꜱᴇʟᴇᴄᴛ ᴛʜᴇ ɢʀᴏᴜᴘ ᴡʜᴏꜱᴇ ꜱᴇᴛᴛɪɴɢꜱ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ ᴄʜᴀɴɢᴇ.\n\n"
                    "ɪꜰ ʏᴏᴜʀ ɢʀᴏᴜᴘ ɪꜱ ɴᴏᴛ ꜱʜᴏᴡɪɴɢ ʜᴇʀᴇ,\n"
                    "ᴜꜱᴇ /reload ɪɴ ᴛʜᴀᴛ ɢʀᴏᴜᴘ ᴀɴᴅ ɪᴛ ᴡɪʟʟ ᴀᴘᴘᴇᴀʀ ʜᴇʀᴇ.",
                    reply_markup=InlineKeyboardMarkup(group_list)
                )

@Client.on_message(filters.command('reload'))
async def connect_group(client, message):
    user_id = message.from_user.id
    if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        await db.connect_group(message.chat.id, user_id)
        await message.reply_text("Gʀᴏᴜᴘ Rᴇʟᴏᴀᴅᴇᴅ ✅ Nᴏᴡ Yᴏᴜ Cᴀɴ Mᴀɴᴀɢᴇ Tʜɪs Gʀᴏᴜᴘ Fʀᴏᴍ PM.")
    elif message.chat.type == enums.ChatType.PRIVATE:
        if len(message.command) < 2:
            await message.reply_text("Example: /reload 123456789")
            return
        try:
            group_id = int(message.command[1])
            if not await is_check_admin(client, group_id, user_id):
                await message.reply_text(script.NT_ADMIN_ALRT_TXT)
                return
            chat = await client.get_chat(group_id)
            await db.connect_group(group_id, user_id)
            await message.reply_text(f"Lɪɴᴋᴇᴅ sᴜᴄᴄᴇssғᴜʟʟʏ ✅ {chat.title} ᴛᴏ PM.")
        except Exception:
            await message.reply_text("Invalid group ID or error occurred.")

@Client.on_message(filters.command('set_template'))
async def save_template(client, message):
    sts = await message.reply("ᴄʜᴇᴄᴋɪɴɢ ᴛᴇᴍᴘʟᴀᴛᴇ...")
    user_id = message.from_user.id if message.from_user else None
    if not user_id:
        return await message.reply("ʏᴏᴜ'ʀᴇ ᴀɴᴏɴʏᴍᴏᴜꜱ ᴀᴅᴍɪɴ.")

    if message.chat.type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await sts.edit("⚠️ ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ɪɴ ᴀ ɢʀᴏᴜᴘ ᴄʜᴀᴛ.")

    group_id = message.chat.id
    title = message.chat.title
    if not await is_check_admin(client, group_id, user_id):
        await message.reply_text(script.NT_ADMIN_ALRT_TXT)
        return
    if len(message.command) < 2:
        return await sts.edit("⚠️ ɴᴏ ᴛᴇᴍᴘʟᴀᴛᴇ ᴘʀᴏᴠɪᴅᴇᴅ!")

    template = message.text.split(" ", 1)[1]
    await save_group_settings(group_id, 'template', template)
    await sts.edit(
        f"✅ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴜᴘᴅᴀᴛᴇᴅ ᴛᴇᴍᴘʟᴀᴛᴇ ꜰᴏʀ <code>{title}</code> ᴛᴏ:\n\n{template}"
    )


# Must add REQST_CHANNEL and SUPPORT_CHAT_ID to use this feature
@Client.on_message((filters.command("request") | filters.regex(r"(?i)#request")) & filters.group)
async def requests(client, message):
    if message.chat.id != SUPPORT_CHAT_ID:
        return
    if not message.from_user:
        return await message.reply_text("<b>⚠️ ᴜɴᴀʙʟᴇ ᴛᴏ ɪᴅᴇɴᴛɪꜰʏ ʏᴏᴜ.</b>")
    
    reporter = str(message.from_user.id)
    mention = message.from_user.mention

    if message.reply_to_message:
        target_msg = message.reply_to_message
        content = target_msg.text or target_msg.caption or ""
        msg_link = target_msg.link
    else:
        content = message.text or message.caption or ""
        content = re.sub(r"(?i)[#/]?request", "", content).strip()
        msg_link = message.link

    content = content.strip()
    if len(content) < 3:
        return await message.reply_text("<b>ʏᴏᴜ ᴍᴜꜱᴛ ᴛʏᴘᴇ ᴀʙᴏᴜᴛ ʏᴏᴜʀ ʀᴇǫᴜᴇꜱᴛ [ᴍɪɴɪᴍᴜᴍ 3 ᴄʜᴀʀᴀᴄᴛᴇʀꜱ]. ʀᴇǫᴜᴇꜱᴛꜱ ᴄᴀɴ'ᴛ ʙᴇ ᴇᴍᴘᴛʏ.</b>")
    
    reported_post: Message | None = None
    try:
        btn = [[
            InlineKeyboardButton('ᴠɪᴇᴡ ʀᴇǫᴜᴇꜱᴛ', url=msg_link),
            InlineKeyboardButton('ꜱʜᴏᴡ ᴏᴘᴛɪᴏɴꜱ', callback_data=f'show_option#{reporter}')
        ]]
        req_text = f"<b>📝 ʀᴇǫᴜᴇꜱᴛ : <u>{content}</u>\n\n📚 ʀᴇᴘᴏʀᴛᴇᴅ ʙʏ : {mention}\n📖 ʀᴇᴘᴏʀᴛᴇʀ ɪᴅ : {reporter}\n\n</b>"
        warning_text = "<b>⚠️ ʀᴇǫᴜᴇꜱᴛ ᴄʜᴀɴɴᴇʟ ɪꜱ ɴᴏᴛ ꜱᴇᴛ.</b>"
        if REQST_CHANNEL is not None:
            try:
                reported_post = await client.send_message(chat_id=REQST_CHANNEL, text=req_text, reply_markup=InlineKeyboardMarkup(btn))
            except Exception:
                for admin in ADMINS:
                    await client.send_message(chat_id=admin, text=warning_text)
                    reported_post = await client.send_message(chat_id=admin, text=req_text, reply_markup=InlineKeyboardMarkup(btn))
        else:
            for admin in ADMINS:
                await client.send_message(chat_id=admin, text=warning_text)
                reported_post = await client.send_message(chat_id=admin, text=req_text, reply_markup=InlineKeyboardMarkup(btn))
    except Exception:
        logger.exception("Request failed")
        return await message.reply_text( "<b>⚠️ ꜱᴏᴍᴇᴛʜɪɴɢ ᴡᴇɴᴛ ᴡʀᴏɴɢ. ᴛʀʏ ᴀɢᴀɪɴ ʟᴀᴛᴇʀ.</b>")

    if reported_post and REQST_CHANNEL is not None:
        try:
            invite_link = REQUEST_INVITE_LINK_CACHE.get(REQST_CHANNEL)
            if not invite_link:
                try:
                    link = await client.create_chat_invite_link(int(REQST_CHANNEL))
                    invite_link = link.invite_link
                    REQUEST_INVITE_LINK_CACHE[REQST_CHANNEL] = invite_link
                except Exception:
                    logger.exception("Failed to create invite link")
                    invite_link = None
            if invite_link:
                btn = [[InlineKeyboardButton('ᴊᴏɪɴ ᴄʜᴀɴɴᴇʟ', url=invite_link)]]
                if getattr(reported_post, "link", None):
                    btn[0].append(InlineKeyboardButton('ᴠɪᴇᴡ ʀᴇǫᴜᴇꜱᴛ', url=reported_post.link))
                await message.reply_text("<b>ʏᴏᴜʀ ʀᴇǫᴜᴇꜱᴛ ʜᴀꜱ ʙᴇᴇɴ ᴀᴅᴅᴇᴅ! ᴘʟᴇᴀꜱᴇ ᴡᴀɪᴛ ꜰᴏʀ ꜱᴏᴍᴇ ᴛɪᴍᴇ.\n\nᴊᴏɪɴ ᴄʜᴀɴɴᴇʟ ꜰɪʀꜱᴛ & ᴠɪᴇᴡ ʀᴇǫᴜᴇꜱᴛ.</b>", reply_markup=InlineKeyboardMarkup(btn))
            else:
                await message.reply_text("<b>ʏᴏᴜʀ ʀᴇǫᴜᴇꜱᴛ ʜᴀꜱ ʙᴇᴇɴ ᴀᴅᴅᴇᴅ! ᴘʟᴇᴀꜱᴇ ᴡᴀɪᴛ ꜰᴏʀ ꜱᴏᴍᴇ ᴛɪᴍᴇ.</b>")
        except Exception:
            logger.exception("Failed to send request confirmation")
            await message.reply_text("<b>⚠️ ꜱᴏᴍᴇᴛʜɪɴɢ ᴡᴇɴᴛ ᴡʀᴏɴɢ. ᴛʀʏ ᴀɢᴀɪɴ ʟᴀᴛᴇʀ.</b>")

@Client.on_message(filters.command("send") & filters.user(ADMINS))
async def send_msg(client, message):
    if message.reply_to_message:
        parts = message.text.split(" ", 1)
        if len(parts) < 2:
            return await message.reply_text("<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ᴀꜱ ᴀ ʀᴇᴘʟʏ ᴛᴏ ᴀɴʏ ᴍᴇꜱꜱᴀɢᴇ ᴜꜱɪɴɢ ᴛʜᴇ ᴛᴀʀɢᴇᴛ ᴄʜᴀᴛ ɪᴅ. ꜰᴏʀ ᴇɢ:  /send ᴜꜱᴇʀɪᴅ</b>")
        try:
            target_id = int(parts[1])
        except ValueError:
            target_id = parts[1]
        try:
            user = await client.get_users(target_id)
            if await db.is_user_exist(user.id):
                await message.reply_to_message.copy(int(user.id))
                await message.reply_text(f"<b>ʏᴏᴜʀ ᴍᴇꜱꜱᴀɢᴇ ʜᴀꜱ ʙᴇᴇɴ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ꜱᴇɴᴛ ᴛᴏ {user.mention}.</b>")
            else:
                await message.reply_text("<b>ᴛʜɪꜱ ᴜꜱᴇʀ ʜᴀꜱɴ'ᴛ ꜱᴛᴀʀᴛᴇᴅ ᴛʜɪꜱ ʙᴏᴛ ʏᴇᴛ !</b>")
        except UserIsBlocked:
            await message.reply_text("<b>ᴛʜɪꜱ ᴜꜱᴇʀ ʜᴀꜱ ʙʟᴏᴄᴋᴇᴅ ᴛʜᴇ ʙᴏᴛ !</b>")
        except PeerIdInvalid:
            await message.reply_text("<b>ɪɴᴠᴀʟɪᴅ ᴜꜱᴇʀ ɪᴅ, ᴏʀ ᴛʜᴇ ʙᴏᴛ ʜᴀꜱɴ'ᴛ ᴍᴇᴛ ᴛʜɪꜱ ᴜꜱᴇʀ ʏᴇᴛ !</b>")
        except InputUserDeactivated:
            await message.reply_text("<b>ᴛʜɪꜱ ᴜꜱᴇʀ ᴀᴄᴄᴏᴜɴᴛ ɪꜱ ᴅᴇʟᴇᴛᴇᴅ / ᴅᴇᴀᴄᴛɪᴠᴀᴛᴇᴅ !</b>")
        except Exception as e:
            await message.reply_text(f"<b>Error: {e}</b>")
    else:
        await message.reply_text("<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ᴀꜱ ᴀ ʀᴇᴘʟʏ ᴛᴏ ᴀɴʏ ᴍᴇꜱꜱᴀɢᴇ ᴜꜱɪɴɢ ᴛʜᴇ ᴛᴀʀɢᴇᴛ ᴄʜᴀᴛ ɪᴅ. ꜰᴏʀ ᴇɢ:  /send ᴜꜱᴇʀɪᴅ</b>")

@Client.on_message(filters.command("deletefiles") & filters.user(ADMINS))
async def deletemultiplefiles(client, message):
    chat_type = message.chat.type
    if chat_type != enums.ChatType.PRIVATE:
        return await message.reply_text(f"<b>Hey {message.from_user.mention}, This command won't work in groups. It only works on my PM !</b>")

    try:
        keyword = message.text.split(" ", 1)[1]
    except Exception:
        return await message.reply_text(f"<b>Hey {message.from_user.mention}, Give me a keyword along with the command to delete files.</b>")
    k = await client.send_message(chat_id=message.chat.id, text=f"<b>Fetching Files for your query {keyword} on DB... Please wait...</b>")
    files, total = await get_bad_files(keyword)
    total = len(files)
    if total == 0:
        await k.edit_text(f"<b>No files found for your query {keyword} !</b>")
        await asyncio.sleep(DELETE_TIME)
        await k.delete()
        return
    await k.delete()
    btn = [[
       InlineKeyboardButton("⚠️ Yes, Continue ! ⚠️", callback_data=f"killfilesdq#{keyword}")
       ],[
       InlineKeyboardButton("❌ No, Abort operation ! ❌", callback_data="close_data", style=enums.ButtonStyle.DANGER)
    ]]
    await message.reply_text(
        text=f"<b>Found {total} files for your query {keyword} !\n\nDo you want to delete?</b>",
        reply_markup=InlineKeyboardMarkup(btn),
        parse_mode=enums.ParseMode.HTML
    )


@Client.on_callback_query(filters.regex("topsearch"))
async def topsearch_callback(client, callback_query):
    def is_alphanumeric(string):
        return bool(re.match('^[a-zA-Z0-9 ]*$', string))

    limit = 20
    top_messages = await mdb.get_top_messages(limit)
    seen_messages = set()
    truncated_messages = []
    for msg in top_messages:
        msg_lower = msg.lower()
        if msg_lower not in seen_messages and is_alphanumeric(msg):
            seen_messages.add(msg_lower)
            if len(msg) > 35:
                truncated_messages.append(msg[:32] + "...")
            else:
                truncated_messages.append(msg)
    keyboard = [truncated_messages[i:i+2] for i in range(0, len(truncated_messages), 2)]
    reply_markup = ReplyKeyboardMarkup(
        keyboard,
        one_time_keyboard=True,
        resize_keyboard=True,
        placeholder="Most searches of the day"
    )
    await callback_query.message.reply_text(
        "<b>Tᴏᴘ Sᴇᴀʀᴄʜᴇs Oғ Tʜᴇ Dᴀʏ 👇</b>",
        reply_markup=reply_markup
    )
    await callback_query.answer()

@Client.on_message(filters.command('top_search'))
async def top(_, message):
    def is_alphanumeric(string):
        return bool(re.match('^[a-zA-Z0-9 ]*$', string))
    try:
        limit = int(message.command[1])
    except (IndexError, ValueError):
        limit = 20
    top_messages = await mdb.get_top_messages(limit)
    seen_messages = set()
    truncated_messages = []
    for msg in top_messages:
        msg_lower = msg.lower()
        if msg_lower not in seen_messages and is_alphanumeric(msg):
            seen_messages.add(msg_lower)
            if len(msg) > 35:
                truncated_messages.append(msg[:32] + "...")
            else:
                truncated_messages.append(msg)
    keyboard = [truncated_messages[i:i+2] for i in range(0, len(truncated_messages), 2)]
    reply_markup = ReplyKeyboardMarkup(
        keyboard,
        one_time_keyboard=True,
        resize_keyboard=True,
        placeholder="Most searches of the day"
    )
    await message.reply_text(
        "<b>Tᴏᴘ Sᴇᴀʀᴄʜᴇs Oғ Tʜᴇ Dᴀʏ 👇</b>",
        reply_markup=reply_markup
    )

@Client.on_message(filters.command('trendlist'))
async def trendlist(client, message):
    def is_alphanumeric(string):
        return bool(re.match('^[a-zA-Z0-9 ]*$', string))
    limit = 31
    if len(message.command) > 1:
        try:
            limit = int(message.command[1])
        except ValueError:
            await message.reply_text(
                "Invalid number format.\nPlease provide a valid number after the /trendlist command."
            )
            return
    try:
        top_messages = await mdb.get_top_messages(limit)
    except Exception as e:
        await message.reply_text(f"Error retrieving messages: {str(e)}")
        return

    if not top_messages:
        await message.reply_text("No top messages found.")
        return
    seen_messages = set()
    truncated_messages = []

    for msg in top_messages:
        msg_lower = msg.lower()
        if msg_lower not in seen_messages and is_alphanumeric(msg):
            seen_messages.add(msg_lower)
            truncated_messages.append(msg[:32] + '...' if len(msg) > 35 else msg)

    if not truncated_messages:
        await message.reply_text("No valid top messages found.")
        return
    formatted_list = "\n".join([f"{i+1}. <b>{msg}</b>" for i, msg in enumerate(truncated_messages)])
    additional_message = (
        "⚡️ 𝑨𝒍𝒍 𝒕𝒉𝒆 𝒓𝒆𝒔𝒖𝒍𝒕𝒔 𝒂𝒃𝒐𝒗𝒆 𝒄𝒐𝒎𝒆 𝒇𝒓𝒐𝒎 𝒘𝒉𝒂𝒕 𝒖𝒔𝒆𝒓𝒔 𝒉𝒂𝒗𝒆 𝒔𝒆𝒂𝒓𝒄𝒉𝒆𝒅 𝒇𝒐𝒓. "
        "𝑻𝒉𝒆𝒚'𝒓𝒆 𝒔𝒉𝒐𝒘𝒏 𝒕𝒐 𝒚𝒐𝒖 𝒆𝒙𝒂𝒄𝒕𝒍𝒚 𝒂𝒔 𝒕𝒉𝒆𝒚 𝒘𝒆𝒓𝒆 𝒔𝒆𝒂𝒓𝒄𝒉𝒆𝒅, "
        "𝒘𝒊𝒕𝒉𝒐𝒖𝒕 𝒂𝒏𝒚 𝒄𝒉𝒂𝒏𝒈𝒆𝒔 𝒃𝒚 𝒕𝒉𝒆 𝒐𝒘𝒏𝒆𝒓."
    )
    formatted_list += f"\n\n{additional_message}"
    reply_text = f"<b>Top {len(truncated_messages)} Tʀᴀɴᴅɪɴɢ ᴏғ ᴛʜᴇ ᴅᴀʏ 👇:</b>\n\n{formatted_list}"
    await message.reply_text(reply_text)

@Client.on_message(filters.private & filters.command("pm_search") & filters.user(ADMINS))
async def set_pm_search(client, message):
    bot_id = client.me.id
    try:
        option = message.text.split(" ", 1)[1].strip().lower()
        enable_status = option in ['on', 'true']
    except (IndexError, ValueError):
        await message.reply_text("<b>💔 Invalid option. Please send 'on' or 'off' after the command..</b>")
        return
    try:
        await db.update_pm_search_status(bot_id, enable_status)
        response_text = (
            "<b> ᴘᴍ ꜱᴇᴀʀᴄʜ ᴇɴᴀʙʟᴇᴅ ✅</b>" if enable_status
            else "<b> ᴘᴍ ꜱᴇᴀʀᴄʜ ᴅɪꜱᴀʙʟᴇᴅ ❌</b>"
        )
        await message.reply_text(response_text)
    except Exception as e:
        logger.error(f"Error in set_pm_search: {e}")
        await message.reply_text(f"<b>❗ An error occurred: {e}</b>")

@Client.on_message(filters.private & filters.command("movie_update") & filters.user(ADMINS))
async def set_movie_update_notification(client, message):
    bot_id = client.me.id
    try:
        option = message.text.split(" ", 1)[1].strip().lower()
        enable_status = option in ['on', 'true']
    except (IndexError, ValueError):
        await message.reply_text("<b>💔 Invalid option. Please send 'on' or 'off' after the command.</b>")
        return
    try:
        await db.update_movie_update_status(bot_id, enable_status)
        response_text = (
            "<b>ᴍᴏᴠɪᴇ ᴜᴘᴅᴀᴛᴇ ɴᴏᴛɪꜰɪᴄᴀᴛɪᴏɴ ᴇɴᴀʙʟᴇᴅ ✅</b>" if enable_status
            else "<b>ᴍᴏᴠɪᴇ ᴜᴘᴅᴀᴛᴇ ɴᴏᴛɪꜰɪᴄᴀᴛɪᴏɴ ᴅɪꜱᴀʙʟᴇᴅ ❌</b>"
        )
        await message.reply_text(response_text)
    except Exception as e:
        logger.error(f"Error in set_movie_update_notification: {e}")
        await message.reply_text(f"<b>❗ An error occurred: {e}</b>")

@Client.on_message(filters.command("restart") & filters.user(ADMINS))
async def stop_button(client, message):
    msg = await client.send_message(text="<b><i>ʙᴏᴛ ɪꜱ ʀᴇꜱᴛᴀʀᴛɪɴɢ</i></b>", chat_id=message.chat.id)
    await asyncio.sleep(3)
    await msg.edit("<b><i><u>ʙᴏᴛ ɪꜱ ʀᴇꜱᴛᴀʀᴛᴇᴅ</u> ✅</i></b>")
    os.execl(sys.executable, sys.executable, *sys.argv)

@Client.on_message(filters.command("del_msg") & filters.user(ADMINS))
async def del_msg(client, message):
    confirm_markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("Yes", callback_data="confirm_del_yes"),
        InlineKeyboardButton("No", callback_data="confirm_del_no")
    ]])
    sent_message = await message.reply_text(
        "⚠️ Aʀᴇ ʏᴏᴜ sᴜʀᴇ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ ᴄʟᴇᴀʀ ᴛʜᴇ ᴜᴘᴅᴀᴛᴇs ᴄʜᴀɴɴᴇʟ ʟɪsᴛ ?\n\n ᴅᴏ ʏᴏᴜ ꜱᴛɪʟʟ ᴡᴀɴᴛ ᴛᴏ ᴄᴏɴᴛɪɴᴜᴇ ?",
        reply_markup=confirm_markup
    )
    await asyncio.sleep(60)
    try:
        await sent_message.delete()
    except Exception as e:
        logger.error("Error deleting the message: %s", e)

@Client.on_callback_query(filters.regex('^confirm_del_'))
async def confirmation_handler(client, callback_query):
    action = callback_query.data.split("_")[-1]
    if action == "yes":
        await db.delete_all_msg()
        await callback_query.message.edit_text('🧹 ᴜᴘᴅᴀᴛᴇꜱ ᴄʜᴀɴɴᴇʟ ʟɪsᴛ ʜᴀs ʙᴇᴇɴ ᴄʟᴇᴀʀᴇᴅ sᴜᴄᴄᴇssғᴜʟʟʏ ✅')
    elif action == "no":
        await callback_query.message.delete()
    await callback_query.answer()

@Client.on_message(filters.command('set_caption'))
async def save_caption(client, message):
    chat_type = message.chat.type
    if chat_type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await message.reply_text("<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...</b>")
    grp_id = message.chat.id
    title = message.chat.title
    if not await is_check_admin(client, grp_id, message.from_user.id):
        return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
    try:
        invite_link = await client.export_chat_invite_link(grp_id)
    except Exception:
        invite_link = "No Link Available"
    try:
        caption = message.text.split(" ", 1)[1]
    except Exception:
        return await message.reply_text("<code>ɢɪᴠᴇ ᴍᴇ ᴀ ᴄᴀᴘᴛɪᴏɴ ᴀʟᴏɴɢ ᴡɪᴛʜ ɪᴛ.\n\nᴇxᴀᴍᴘʟᴇ -\n\nꜰᴏʀ ꜰɪʟᴇ ɴᴀᴍᴇ ꜱᴇɴᴅ <code>{file_name}</code>\nꜰᴏʀ ꜰɪʟᴇ ꜱɪᴢᴇ ꜱᴇɴᴅ <code>{file_size}</code>\n\n<code>/set_caption {file_name}</code></code>")
    await save_group_settings(grp_id, 'caption', caption)
    await message.reply_text(f"ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴄʜᴀɴɢᴇᴅ ᴄᴀᴘᴛɪᴏɴ ꜰᴏʀ {title}\n\nᴄᴀᴘᴛɪᴏɴ - {caption}", link_preview_options=LinkPreviewOptions(is_disabled=True))
    await client.send_message(LOG_CHANNEL, f"#Set_Caption\n\nɢʀᴏᴜᴘ ɴᴀᴍᴇ : {title}\n\nɢʀᴏᴜᴘ ɪᴅ: {grp_id}\nɪɴᴠɪᴛᴇ ʟɪɴᴋ : {invite_link}\n\nᴜᴘᴅᴀᴛᴇᴅ ʙʏ : {message.from_user.username}")


@Client.on_message(filters.command(["set_tutorial", "set_tutorial_2", "set_tutorial_3"]))
async def set_tutorial(client, message: Message):
    grp_id = message.chat.id
    title = message.chat.title
    chat_type = message.chat.type
    if chat_type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await message.reply_text(
            f"<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...\n\nGroup Name: {title}\nGroup ID: {grp_id}</b>"
        )
    if not await is_check_admin(client, grp_id, message.from_user.id):
        return await message.reply_text(script.NT_ADMIN_ALRT_TXT)

    try:
        tutorial_link = message.text.split(" ", 1)[1]
    except IndexError:
        return await message.reply_text(
            f"<b>ᴄᴏᴍᴍᴀɴᴅ ɪɴᴄᴏᴍᴘʟᴇᴛᴇ !!\n\nᴜꜱᴇ ʟɪᴋᴇ ᴛʜɪꜱ -</b>\n\n"
            f"<code>/{message.command[0]} https://t.me/dreamxbotz</code>"
        )
    if message.command[0] == "set_tutorial":
        tutorial_key = "tutorial"
    else:
        tutorial_key = f"tutorial_{message.command[0].split('_', 2)[2]}"

    await save_group_settings(grp_id, tutorial_key, tutorial_link)
    invite_link = await client.export_chat_invite_link(grp_id)
    await message.reply_text(
        f"<b>ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴄʜᴀɴɢᴇᴅ {tutorial_key.replace('_', ' ').title()} ꜰᴏʀ {title}</b>\n\n"
        f"ʟɪɴᴋ - {tutorial_link}",
        link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    await client.send_message(
        LOG_CHANNEL,
        f"#Set_{tutorial_key.title()}_Video\n\n"
        f"ɢʀᴏᴜᴘ ɴᴀᴍᴇ : {title}\n"
        f"ɢʀᴏᴜᴘ ɪᴅ : {grp_id}\n"
        f"ɪɴᴠɪᴛᴇ ʟɪɴᴋ : {invite_link}\n"
        f"ᴜᴘᴅᴀᴛᴇᴅ ʙʏ : {message.from_user.mention()}"
    )


async def handle_shortner_command(c, m, shortner_key, api_key, log_prefix, fallback_url, fallback_api):
    grp_id = m.chat.id
    if not await is_check_admin(c, grp_id, m.from_user.id):
        return await m.reply_text(script.NT_ADMIN_ALRT_TXT)
    if len(m.command) != 3:
        return await m.reply(
            f"<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ʟɪᴋᴇ -\n\n`/{m.command[0]} your-shortener-domain.com your_api_key_here`</b>"
        )
    sts = await m.reply("<b>♻️ ᴄʜᴇᴄᴋɪɴɢ...</b>")
    await asyncio.sleep(1.2)
    await sts.delete()
    if m.chat.type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await m.reply_text("<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...</b>")
    custom_flag = 'custom_shortner' if shortner_key == 'shortner' else f'custom_{shortner_key}'
    try:
        URL = m.command[1]
        API = m.command[2]
        await save_group_settings(grp_id, shortner_key, URL)
        await save_group_settings(grp_id, api_key, API)
        await save_group_settings(grp_id, custom_flag, True)
        await m.reply_text(f"<b><u>✅ sʜᴏʀᴛɴᴇʀ ᴀᴅᴅᴇᴅ</u>\n\nꜱɪᴛᴇ - `{URL}`\nᴀᴘɪ - `{API}`</b>")
        user_id = m.from_user.id
        user_info = f"@{m.from_user.username}" if m.from_user.username else f"{m.from_user.mention}"
        link = (await c.get_chat(m.chat.id)).invite_link
        grp_link = f"[{m.chat.title}]({link})"
        log_message = (
            f"#{log_prefix}\n\nɴᴀᴍᴇ - {user_info}\n\nɪᴅ - `{user_id}`"
            f"\n\nꜱɪᴛᴇ - {URL}\n\nᴀᴘɪ - `{API}`"
            f"\n\nɢʀᴏᴜᴘ - {grp_link}\nɢʀᴏᴜᴘ ɪᴅ - `{grp_id}`"
        )
        await c.send_message(LOG_CHANNEL, log_message, link_preview_options=LinkPreviewOptions(is_disabled=True))
    except Exception as e:
        await save_group_settings(grp_id, shortner_key, fallback_url)
        await save_group_settings(grp_id, api_key, fallback_api)
        await save_group_settings(grp_id, custom_flag, False)
        await m.reply_text(
            f"<b><u>💢 ᴇʀʀᴏʀ ᴏᴄᴄᴜʀᴇᴅ!</u>\n\n"
            f"ᴅᴇꜰᴀᴜʟᴛ ꜱʜᴏʀᴛɴᴇʀ ᴀᴘᴘʟɪᴇᴅ\n"
            f"ɪꜰ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ ᴄʜᴀɴɢᴇ ᴛʀʏ ᴀ ᴠᴀʟɪᴅ ꜱɪᴛᴇ ᴀɴᴅ ᴀᴘɪ ᴋᴇʏ.\n\n"
            f"ʟɪᴋᴇ:\n\n`/{m.command[0]} your-shortener-domain.com your_api_key_here`\n\n"
            f"💔 ᴇʀʀᴏʀ - <code>{e}</code></b>"
        )

@Client.on_message(filters.command('set_shortner'))
async def set_shortner(c, m):
    await handle_shortner_command(c, m, 'shortner', 'api', 'New_Shortner_Set_For_1st_Verify', SHORTENER_WEBSITE, SHORTENER_API)

@Client.on_message(filters.command('set_shortner_2'))
async def set_shortner_2(c, m):
    await handle_shortner_command(c, m, 'shortner_two', 'api_two', 'New_Shortner_Set_For_2nd_Verify', SHORTENER_WEBSITE2, SHORTENER_API2)

@Client.on_message(filters.command('set_shortner_3'))
async def set_shortner_3(c, m):
    await handle_shortner_command(c, m, 'shortner_three', 'api_three', 'New_Shortner_Set_For_3rd_Verify', SHORTENER_WEBSITE3, SHORTENER_API3)

@Client.on_message(filters.command('set_log_channel'))
async def set_log(client, message):
    grp_id = message.chat.id
    title = message.chat.title
    if not await is_check_admin(client, grp_id, message.from_user.id):
        return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
    if len(message.text.split()) == 1:
        await message.reply("<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ʟɪᴋᴇ ᴛʜɪꜱ - \n\n`/set_log_channel -100******`</b>")
        return
    sts = await message.reply("<b>♻️ ᴄʜᴇᴄᴋɪɴɢ...</b>")
    await asyncio.sleep(1.2)
    await sts.delete()
    chat_type = message.chat.type
    if chat_type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await message.reply_text("<b>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...</b>")
    try:
        log = int(message.text.split(" ", 1)[1])
    except IndexError:
        return await message.reply_text("<b><u>ɪɴᴠᴀɪʟᴅ ꜰᴏʀᴍᴀᴛ!!</u>\n\nᴜsᴇ ʟɪᴋᴇ ᴛʜɪs - `/set_log_channel -100xxxxxxxx`</b>")
    except ValueError:
        return await message.reply_text('<b>ᴍᴀᴋᴇ sᴜʀᴇ ɪᴅ ɪs ɪɴᴛᴇɢᴇʀ...</b>')
    try:
        t = await client.send_message(chat_id=log, text="<b>ʜᴇʏ ᴡʜᴀᴛ's ᴜᴘ!!</b>")
        await asyncio.sleep(3)
        await t.delete()
    except Exception as e:
        return await message.reply_text(f'<b><u>😐 ᴍᴀᴋᴇ sᴜʀᴇ ᴛʜɪs ʙᴏᴛ ᴀᴅᴍɪɴ ɪɴ ᴛʜᴀᴛ ᴄʜᴀɴɴᴇʟ...</u>\n\n💔 ᴇʀʀᴏʀ - <code>{e}</code></b>')
    await save_group_settings(grp_id, 'log', log)
    await message.reply_text(f"<b>✅ sᴜᴄᴄᴇssꜰᴜʟʟʏ sᴇᴛ ʏᴏᴜʀ ʟᴏɢ ᴄʜᴀɴɴᴇʟ ꜰᴏʀ {title}\n\nɪᴅ - `{log}`</b>", link_preview_options=LinkPreviewOptions(is_disabled=True))
    user_id = message.from_user.id
    user_info = f"@{message.from_user.username}" if message.from_user.username else f"{message.from_user.mention}"
    link = (await client.get_chat(message.chat.id)).invite_link
    grp_link = f"[{message.chat.title}]({link})"
    log_message = f"#New_Log_Channel_Set\n\nɴᴀᴍᴇ - {user_info}\n\nɪᴅ - `{user_id}`\n\nʟᴏɢ ᴄʜᴀɴɴᴇʟ ɪᴅ - `{log}`\nɢʀᴏᴜᴘ ʟɪɴᴋ - `{grp_link}`\n\nɢʀᴏᴜᴘ ɪᴅ : `{grp_id}`"
    await client.send_message(LOG_CHANNEL, log_message, link_preview_options=LinkPreviewOptions(is_disabled=True)) 


@Client.on_message(filters.command('set_time'))
async def set_time(client, message):
    chat_type = message.chat.type
    if chat_type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await message.reply_text("<b>ᴜsᴇ ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...</b>")       
    grp_id = message.chat.id
    title = message.chat.title
    invite_link = await client.export_chat_invite_link(grp_id)
    if not await is_check_admin(client, grp_id, message.from_user.id):
        return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
    try:
        time = int(message.text.split(" ", 1)[1])
    except Exception:
        return await message.reply_text("<b>ᴄᴏᴍᴍᴀɴᴅ ɪɴᴄᴏᴍᴘʟᴇᴛᴇ\n\nᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ʟɪᴋᴇ ᴛʜɪꜱ - <code>/set_time 600</code> [ ᴛɪᴍᴇ ᴍᴜꜱᴛ ʙᴇ ɪɴ ꜱᴇᴄᴏɴᴅꜱ ]</b>")   
    await save_group_settings(grp_id, 'verify_time', time)
    await message.reply_text(f"<b>✅️ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ꜱᴇᴛ 2ɴᴅ ᴠᴇʀɪꜰʏ ᴛɪᴍᴇ ꜰᴏʀ {title}\n\nᴛɪᴍᴇ - <code>{time}</code></b>")
    await client.send_message(LOG_CHANNEL, f"#Set_2nd_Verify_Time\n\nɢʀᴏᴜᴘ ɴᴀᴍᴇ : {title}\n\nɢʀᴏᴜᴘ ɪᴅ : {grp_id}\n\nɪɴᴠɪᴛᴇ ʟɪɴᴋ : {invite_link}\n\nᴜᴘᴅᴀᴛᴇᴅ ʙʏ : {message.from_user.username}")
@Client.on_message(filters.command('set_time_2'))
async def set_time_2(client, message):
    chat_type = message.chat.type
    if chat_type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await message.reply_text("<b>ᴜsᴇ ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...</b>")       
    grp_id = message.chat.id
    title = message.chat.title
    invite_link = await client.export_chat_invite_link(grp_id)
    if not await is_check_admin(client, grp_id, message.from_user.id):
        return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
    try:
        time = int(message.text.split(" ", 1)[1])
    except Exception:
        return await message.reply_text("<b>ᴄᴏᴍᴍᴀɴᴅ ɪɴᴄᴏᴍᴘʟᴇᴛᴇ\n\nᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ʟɪᴋᴇ ᴛʜɪꜱ - <code>/set_time 3600</code> [ ᴛɪᴍᴇ ᴍᴜꜱᴛ ʙᴇ ɪɴ ꜱᴇᴄᴏɴᴅꜱ ]</b>")   
    await save_group_settings(grp_id, 'third_verify_time', time)
    await message.reply_text(f"<b>✅️ ꜱᴜᴄᴄESꜱꜰᴜʟʟʏ ꜱᴇᴛ 3ʀᴅ ᴠᴇʀɪꜰʏ ᴛɪᴍᴇ ꜰᴏʀ {title}\n\nᴛɪᴍᴇ - <code>{time}</code></b>")
    await client.send_message(LOG_CHANNEL, f"#Set_3rd_Verify_Time\n\nɢʀᴏᴜᴘ ɴᴀᴍᴇ : {title}\n\nɢʀᴏᴜᴘ ɪᴅ : {grp_id}\n\nɪɴᴠɪᴛᴇ ʟɪɴᴋ : {invite_link}\n\nᴜᴘᴅᴀᴛᴇᴅ ʙʏ : {message.from_user.username}")


@Client.on_message(filters.command('details'))
async def all_settings(client, message):
    if message.chat.type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        return await message.reply_text("<b>ᴜsᴇ ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪɴ ɢʀᴏᴜᴘ...</b>")
    grp_id = message.chat.id
    title = message.chat.title
    if not await is_check_admin(client, grp_id, message.from_user.id):
        return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
    try:
        settings = await get_settings(grp_id)
    except Exception as e:
        return await message.reply_text(f"<b>⚠️ ᴇʀʀᴏʀ ꜰᴇᴛᴄʜɪɴɢ ꜱᴇᴛᴛɪɴɢꜱ:</b>\n<code>{e}</code>")
    text = generate_settings_text(settings, title)
    btn = [
        [InlineKeyboardButton("♻️ ʀᴇꜱᴇᴛ ꜱᴇᴛᴛɪɴɢꜱ", callback_data=f"reset_group_{grp_id}")],
        [InlineKeyboardButton("🚫 ᴄʟᴏꜱᴇ", callback_data="close_data", style=enums.ButtonStyle.DANGER)]
    ]
    dlt = await message.reply_text(text, reply_markup=InlineKeyboardMarkup(btn), link_preview_options=LinkPreviewOptions(is_disabled=True))
    await asyncio.sleep(300)
    await dlt.delete()

@Client.on_callback_query(filters.regex(r"^reset_group_(\-\d+)$"))
async def reset_group_callback(client, callback_query):
    grp_id = int(callback_query.matches[0].group(1))
    user_id = callback_query.from_user.id
    if not await is_check_admin(client, grp_id, user_id):
        return await callback_query.answer(script.NT_ADMIN_ALRT_TXT, show_alert=True)
    await callback_query.answer("♻️ ʀᴇꜱᴇᴛᴛɪɴɢ ꜱᴇᴛᴛɪɴɢꜱ...")
    defaults = {
        'shortner': SHORTENER_WEBSITE,
        'api': SHORTENER_API,
        'shortner_two': SHORTENER_WEBSITE2,
        'api_two': SHORTENER_API2,
        'shortner_three': SHORTENER_WEBSITE3,
        'api_three': SHORTENER_API3,
        'custom_shortner': False,
        'custom_shortner_two': False,
        'custom_shortner_three': False,
        'verify_time': TWO_VERIFY_GAP,
        'third_verify_time': THREE_VERIFY_GAP,
        'template': IMDB_TEMPLATE,
        'tutorial': TUTORIAL,
        'tutorial_2': TUTORIAL_2,
        'tutorial_3': TUTORIAL_3,
        'caption': CUSTOM_FILE_CAPTION,
        'log': LOG_CHANNEL,
        'is_verify': IS_VERIFY,
        'fsub': AUTH_CHANNELS
    }
    current = await get_settings(grp_id)
    if current == defaults:
        return await callback_query.answer("✅ ꜱᴇᴛᴛɪɴɢꜱ ᴀʟʀᴇᴀᴅʏ ᴅᴇꜰᴀᴜʟᴛ.", show_alert=True)
    for key, value in defaults.items():
        await save_group_settings(grp_id, key, value)
    updated = await get_settings(grp_id)
    title = callback_query.message.chat.title
    text = generate_settings_text(updated, title, reset_done=True)
    buttons = [
        [InlineKeyboardButton("♻️ ʀᴇꜱᴇᴛ ꜱᴇᴛᴛɪɴɢꜱ", callback_data=f"reset_group_{grp_id}")],
        [InlineKeyboardButton("🚫 ᴄʟᴏꜱᴇ", callback_data="close_data", style=enums.ButtonStyle.DANGER)]
    ]
    await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(buttons), link_preview_options=LinkPreviewOptions(is_disabled=True))

@Client.on_message(filters.command("verify") & filters.user(ADMINS))
async def verify(client, message):
    try:
        chat_type = message.chat.type
        if chat_type == enums.ChatType.PRIVATE:
            return await message.reply_text("ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ ᴡᴏʀᴋs ᴏɴʟʏ ɪɴ ɢʀᴏᴜᴘs!")
        if chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
            grpid = message.chat.id
            command_text = message.text.split(' ')[1] if len(message.text.split(' ')) > 1 else None
            if command_text == "off":
                await save_group_settings(grpid, 'is_verify', False)
                return await message.reply_text("✓ ᴠᴇʀɪꜰʏ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴅɪsᴀʙʟᴇᴅ.")
            elif command_text == "on":
                await save_group_settings(grpid, 'is_verify', True)
                return await message.reply_text("✗ ᴠᴇʀɪꜰʏ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴇɴᴀʙʟᴇᴅ.")
            else:
                return await message.reply_text("ʜɪ, ᴛᴏ ᴇɴᴀʙʟᴇ ᴠᴇʀɪꜰʏ, ᴜsᴇ <code>/verify on</code> ᴀɴᴅ ᴛᴏ ᴅɪsᴀʙʟᴇ ᴠᴇʀɪꜰʏ, ᴜsᴇ <code>/verify off</code>.")
    except Exception as e:
        logger.error("Error: %s", e)
        await message.reply_text(f"Error: {e}")

@Client.on_message(filters.command('set_fsub'))
async def set_fsub(client, message):
    try:
        userid = message.from_user.id if message.from_user else None
        if not userid:
            return await message.reply("<b>You are Anonymous admin you can't use this command !</b>")
        if message.chat.type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
            return await message.reply_text("ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ ᴄᴀɴ ᴏɴʟʏ ʙᴇ ᴜsᴇᴅ ɪɴ ɢʀᴏᴜᴘs")
        grp_id = message.chat.id
        title = message.chat.title
        if not await is_check_admin(client, grp_id, userid):
            return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
        args = message.text.split(maxsplit=1)
        if len(args) < 2:
            return await message.reply_text(
                "ᴄᴏᴍᴍᴀɴᴅ ɪɴᴄᴏᴍᴘʟᴇᴛᴇ!\n\n"
                "ᴄᴀɴ ᴀᴅᴅ ᴍᴜʟᴛɪᴘʟᴇ ᴄʜᴀɴɴᴇʟs sᴇᴘᴀʀᴀᴛᴇᴅ ʙʏ sᴘᴀᴄᴇs. ʟɪᴋᴇ: /sᴇᴛ_ғsᴜʙ ɪᴅ1 ɪᴅ2 ɪᴅ3\n"
            )
        option = args[1].strip()
        try:
            fsub_ids = [int(x) for x in option.split()]
        except ValueError:
            return await message.reply_text('ᴍᴀᴋᴇ sᴜʀᴇ ᴀʟʟ ɪᴅs ᴀʀᴇ ɪɴᴛᴇɢᴇʀs.')
        if len(fsub_ids) > 5:
            return await message.reply_text("ᴍᴀxɪᴍᴜᴍ 5 ᴄʜᴀɴɴᴇʟs ᴀʟʟᴏᴡᴇᴅ.")
        channels = "ᴄʜᴀɴɴᴇʟs:\n"
        channel_titles = []
        for id in fsub_ids:
            try:
                chat = await client.get_chat(id)
            except Exception as e:
                return await message.reply_text(
                    f"{id} ɪs ɪɴᴠᴀʟɪᴅ!\nᴍᴀᴋᴇ sᴜʀᴇ ᴛʜɪs ʙᴏᴛ ɪs ᴀᴅᴍɪɴ ɪɴ ᴛʜᴀᴛ ᴄʜᴀɴɴᴇʟ.\n\nError - {e}"
                )
            if chat.type != enums.ChatType.CHANNEL:
                return await message.reply_text(f"{id} ɪs ɴᴏᴛ ᴀ ᴄʜᴀɴɴᴇʟ.")
            channel_titles.append(f"{chat.title} (`{id}`)")
            channels += f'{chat.title}\n'
        await save_group_settings(grp_id, 'fsub', fsub_ids)
        await message.reply_text(f"sᴜᴄᴄᴇssғᴜʟʟʏ sᴇᴛ ꜰꜱᴜʙ ᴄʜᴀɴɴᴇʟ(ꜱ) ғᴏʀ {title} ᴛᴏ\n\n{channels}")
        mention = message.from_user.mention if message.from_user else "Unknown"
        await client.send_message(
            LOG_CHANNEL,
            f"#Fsub_Channel_set\n\n"
            f"ᴜꜱᴇʀ - {mention} ꜱᴇᴛ ᴛʜᴇ ꜰᴏʀᴄᴇ ᴄʜᴀɴɴᴇʟ(ꜱ) ꜰᴏʀ {title}:\n\n"
            f"ꜰꜱᴜʙ ᴄʜᴀɴɴᴇʟ(ꜱ):\n" + '\n'.join(channel_titles)
        )
    except Exception as e:
        err_text = f"⚠️ Error in set_fSub :\n{e}"
        logger.error(err_text)
        await client.send_message(LOG_CHANNEL, err_text)

@Client.on_message(filters.private & filters.command("resetallgroup") & filters.user(ADMINS))
async def reset_all_settings(client, message):
    try:
        reset_count = await db.dreamx_reset_settings()
        await message.reply_text(
            f"<b>ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ᴅᴇʟᴇᴛᴇᴅ ꜱᴇᴛᴛɪɴɢꜱ ꜰᴏʀ  <code>{reset_count}</code> ɢʀᴏᴜᴘꜱ. ᴅᴇꜰᴀᴜʟᴛ ᴠᴀʟᴜᴇꜱ ᴡɪʟʟ ʙᴇ ᴜꜱᴇᴅ ✅</b>"
        )
    except Exception as e:
        logger.error("reset_all_settings: %s", e)
        await message.reply_text(
            "<b>🚫 An error occurred while resetting group settings.\nPlease try again later.</b>"
        )

@Client.on_message(filters.command("trial_reset"))
async def reset_trial(client, message):
    user_id = message.from_user.id
    if user_id not in ADMINS:
        await message.reply("ʏᴏᴜ ᴅᴏɴ'ᴛ ʜᴀᴠᴇ ᴀɴʏ ᴘᴇʀᴍɪꜱꜱɪᴏɴ ᴛᴏ ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ.")
        return
    try:
        if len(message.command) > 1:
            target_user_id = int(message.command[1])
            updated_count = await db.reset_free_trial(target_user_id)
            message_text = f"ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ʀᴇꜱᴇᴛ ꜰʀᴇᴇ ᴛʀᴀɪʟ ꜰᴏʀ ᴜꜱᴇʀꜱ {target_user_id}." if updated_count else f"ᴜꜱᴇʀ {target_user_id} ɴᴏᴛ ꜰᴏᴜɴᴅ ᴏʀ ᴅᴏɴ'ᴛ ᴄʟᴀɪᴍ ꜰʀᴇᴇ ᴛʀᴀɪʟ ʏᴇᴛ."
        else:
            updated_count = await db.reset_free_trial()
            message_text = f"ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ ʀᴇꜱᴇᴛ ꜰʀᴇᴇ ᴛʀᴀɪʟ ꜰᴏʀ {updated_count} ᴜꜱᴇʀꜱ."
        await message.reply_text(message_text)
    except Exception as e:
        await message.reply_text(f"An error occurred: {e}")


@Client.on_message(filters.command('remove_fsub'))
async def remove_fsub(client, message):
    try:
        user = message.from_user
        if not user:
            return await message.reply("ʏᴏᴜ ᴀʀᴇ ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ — ʏᴏᴜ ᴄᴀɴ'ᴛ ᴜsᴇ ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ!")
        if message.chat.type not in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
            return await message.reply_text("ᴛʜɪs ᴄᴏᴍᴍᴀɴᴅ ᴄᴀɴ ᴏɴʟʏ ʙᴇ ᴜsᴇᴅ ɪɴ ɢʀᴏᴜᴘs.")
        grp_id = message.chat.id
        title = message.chat.title
        if not await is_check_admin(client, grp_id, user.id):
            return await message.reply_text(script.NT_ADMIN_ALRT_TXT)
        args = message.text.split(maxsplit=1)
        if len(args) < 2:
            return await message.reply_text(
                "ᴜsᴀɢᴇ:\n"
                "• /remove_fsub ᴀʟʟ → ʀᴇᴍᴏᴠᴇ ᴀʟʟ ғsᴜʙ ᴄʜᴀɴɴᴇʟs\n"
                "• /remove_fsub ɪᴅ1 ɪᴅ2 ... → ʀᴇᴍᴏᴠᴇ sᴘᴇᴄɪғɪᴄ ᴄʜᴀɴɴᴇʟ ɪᴅs"
            )
        option = args[1].strip()
        settings = await get_settings(grp_id)
        cr_fsubs = settings.get("fsub", []) if settings else []
        if not cr_fsubs:
            return await message.reply_text("ɴᴏ ғsᴜʙ ᴄʜᴀɴɴᴇʟs ᴀʀᴇ sᴇᴛ ғᴏʀ ᴛʜɪs ɢʀᴏᴜᴘ.")
        if option.lower() == "all":
            await save_group_settings(grp_id, 'fsub', [])
            await message.reply_text(f"✅ ᴀʟʟ ғsᴜʙ ᴄʜᴀɴɴᴇʟs ʀᴇᴍᴏᴠᴇᴅ ғᴏʀ {title}")
            return await client.send_message(
                LOG_CHANNEL,
                f"#ғsᴜʙ_ʀᴇᴍᴏᴠᴇᴅ\n\n👤 {user.mention} ʀᴇᴍᴏᴠᴇᴅ ᴀʟʟ ғsᴜʙ ᴄʜᴀɴɴᴇʟs ғᴏʀ {title}."
            )
        try:
            remove_ids = [int(x) for x in option.split()]
        except ValueError:
            return await message.reply_text("ᴍᴀᴋᴇ sᴜʀᴇ ᴀʟʟ ɪᴅs ᴀʀᴇ ᴠᴀʟɪᴅ ɪɴᴛᴇɢᴇʀs.")

        new_fsubs = [cid for cid in cr_fsubs if cid not in remove_ids]
        r_id = [cid for cid in cr_fsubs if cid in remove_ids]
        if not r_id:
            return await message.reply_text("ɴᴏɴᴇ ᴏғ ᴛʜᴇ ɢɪᴠᴇɴ ɪᴅs ᴡᴇʀᴇ ғᴏᴜɴᴅ ɪɴ ᴛʜᴇ ᴄᴜʀʀᴇɴᴛ ғsᴜʙ ʟɪsᴛ.")
        await save_group_settings(grp_id, 'fsub', new_fsubs)
        r_t = []
        for cid in r_id:
            try:
                chat = await client.get_chat(cid)
                r_t.append(f"• {chat.title} ({cid})")
            except Exception:
                r_t.append(f"• ᴜɴᴋɴᴏᴡɴ ({cid})")

        await message.reply_text(
            f"✅ ʀᴇᴍᴏᴠᴇᴅ {len(r_id)} ғsᴜʙ ᴄʜᴀɴɴᴇʟ(s) ғʀᴏᴍ {title}:\n" +
            "\n".join(r_t)
        )
        await client.send_message(
            LOG_CHANNEL,
            f"#ғsᴜʙ_ᴄʜᴀɴɴᴇʟ_ʀᴇᴍᴏᴠᴇᴅ\n\n👤 {user.mention} ʀᴇᴍᴏᴠᴇᴅ ғsᴜʙ ᴄʜᴀɴɴᴇʟ(s) ғʀᴏᴍ {title}:\n" +
            "\n".join(r_t)
        )
    except Exception as e:
        logger.error("remove_fsub: %s", e)
        await message.reply_text(f"⚠️ ᴀɴ ᴇʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {e}")

@Client.on_message(filters.command('clean_groups') & filters.user(ADMINS))
async def clean_groups_handler(client, message):
    msg = await message.reply('Cleaning groups... This may take a while.')
    deleted_count = 0
    total_groups = await db.total_chat_count()
    processed = 0
    batch_size = 100
    chats = await db.get_all_chats()
    async for chat in chats:
        try:
            processed += 1
            chat_id = chat['id']
            try:
                await client.get_chat_member(chat_id, client.me.id)
            except FloodWait as e:
                await asyncio.sleep(e.value)
                try:
                    await client.get_chat_member(chat_id, client.me.id)
                except (UserNotParticipant, PeerIdInvalid, ChannelInvalid):
                    await db.delete_chat(chat_id)
                    deleted_count += 1
                except Exception:
                    pass
            except (UserNotParticipant, PeerIdInvalid, ChannelInvalid):
                await db.delete_chat(chat_id)
                deleted_count += 1
            except Exception as e:
                logger.error("Error checking chat %s: %s", chat_id, e)
                pass
            if processed % batch_size == 0:
                try:
                    await msg.edit(f'Progress: {processed}/{total_groups}\nDeleted: {deleted_count}')
                    await asyncio.sleep(2)
                except FloodWait as e:
                    await asyncio.sleep(e.value)
                    await msg.edit(f'Progress: {processed}/{total_groups}\nDeleted: {deleted_count}')
        except Exception as e:
            logger.error("Error in clean_groups loop: %s", e)
    await msg.edit(f'**Clean Groups Complete**\n\nTotal Processed: {processed}\nDeleted: {deleted_count}')


@Client.on_message(filters.command("add_redeem") & filters.user(ADMINS))
async def add_redeem_code(client, message):
    # Named custom code: /add_redeem CODE USERS DAYS FILES_PER_DAY
    # Use "unlimited" for an unlimited number of distinct users.
    if len(message.command) == 5:
        code = message.command[1].strip().upper()
        users_arg = message.command[2].strip().lower()
        try:
            if not re.fullmatch(r"[A-Z0-9_-]{3,64}", code):
                raise ValueError("Code mein 3-64 letters, numbers, _ ya - use karein.")
            max_uses = 2147483647 if users_arg in ("unlimited", "all", "0") else int(users_arg)
            duration_days = int(message.command[3])
            daily_limit = int(message.command[4])
            if not (1 <= max_uses <= 2147483647 and 1 <= duration_days <= 3650 and 1 <= daily_limit <= 1000):
                raise ValueError("Users 1+ (ya unlimited), days 1-3650, daily files 1-1000 dein.")
            unlimited = users_arg in ("unlimited", "all", "0")
            created = await db.create_day_free_code(
                code, message.from_user.id, duration_days,
                daily_limit=daily_limit, max_uses=max_uses
            )
            if not created:
                return await message.reply_text("⚠️ Code create nahi hua. Please dobara try karein.")
            total_limit = duration_days * daily_limit
            users_label = "Unlimited" if unlimited else str(max_uses)
            return await message.reply_text(
                "<b>🎉 CUSTOM REDEEM CODE CREATED!</b>\n\n"
                f"🔑 <b>Code:</b> <code>{code}</code>\n"
                f"👥 <b>Allowed users:</b> {users_label}\n"
                f"⏳ <b>Premium duration:</b> {duration_days} days per user\n"
                f"📥 <b>Daily file limit:</b> {daily_limit}\n"
                f"📦 <b>Total file allowance:</b> {total_limit} per user\n\n"
                f"Redeem: <code>/redeem {code}</code>\n"
                f"Disable: <code>/expire_redeem {code}</code>"
            )
        except ValueError as e:
            return await message.reply_text(f"⚠️ Invalid values: {e}")
        except Exception:
            logger.exception("Could not create custom redeem code")
            return await message.reply_text("⚠️ Code create nahi hua. Dobara try karein.")

    # Backward-compatible named DAY-FREE command: /add_redeem 1DAY-FREE
    if len(message.command) == 2:
        trial_code = message.command[1].strip().upper()
        match = re.fullmatch(r"(\d{1,3})DAY-FREE", trial_code)
        if not match:
            return await message.reply_text(
                "Usage:\n/add_redeem CODE USERS DAYS FILES_PER_DAY\n"
                "Example: /add_redeem HAPPYNEWYEAR2027 100 7 10\n"
                "Unlimited users: /add_redeem HAPPYNEWYEAR2027 unlimited 7 10\n"
                "Old format: /add_redeem 1DAY-FREE"
            )
        duration_days = int(match.group(1))
        if not 1 <= duration_days <= 365:
            return await message.reply_text("⚠️ DAY-FREE duration 1 se 365 days ke beech honi chahiye.")
        try:
            created = await db.create_day_free_code(
                trial_code, message.from_user.id, duration_days, daily_limit=5
            )
            if not created:
                return await message.reply_text("⚠️ Code create nahi ho paya.")
            return await message.reply_text(
                "<b>🎉 DAY-FREE CODE CREATED!</b>\n\n"
                f"🔑 <b>Code:</b> <code>{trial_code}</code>\n"
                f"⏳ <b>Duration:</b> {duration_days} day(s) per user\n"
                "👥 <b>Allowed users:</b> Unlimited\n"
                "📥 <b>Daily file limit:</b> 5\n\n"
                f"Redeem: <code>/redeem {trial_code}</code>\n"
                f"Disable: <code>/expire_redeem {trial_code}</code>"
            )
        except Exception:
            logger.exception("Could not create DAY-FREE redeem code")
            return await message.reply_text("⚠️ Code create nahi hua. Dobara try karein.")

    if len(message.command) not in (3, 4):
        return await message.reply_text(
            "Usage:\n/add_redeem CODE USERS DAYS FILES_PER_DAY\n"
            "Example: /add_redeem HAPPYNEWYEAR2027 100 7 10\n"
            "Unlimited users: /add_redeem HAPPYNEWYEAR2027 unlimited 7 10\n"
            "Old random-code format: /add_redeem USERS DAYS [FILES_PER_DAY]"
        )
    try:
        max_uses, duration_days = int(message.command[1]), int(message.command[2])
        daily_limit = int(message.command[3]) if len(message.command) == 4 else 5
        if not (1 <= max_uses <= 10000 and 1 <= duration_days <= 365 and 1 <= daily_limit <= 1000):
            raise ValueError("USERS 1-10000, DAYS 1-365 aur daily videos 1-1000 ke beech hone chahiye.")
        code = "FilmsChor-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(10))
        await db.create_redeem_code(code, message.from_user.id, max_uses, duration_days, daily_limit)
        total_limit = duration_days * daily_limit
        await message.reply_text(
            f"<b>🎉 {duration_days}-DAY PREMIUM CODE CREATED!</b>\n\n"
            f"🔑 <b>Code:</b> <code>{code}</code>\n"
            f"👥 <b>Allowed users:</b> <code>{max_uses}</code>\n"
            f"⏳ <b>Premium per user:</b> <code>{duration_days} days</code>\n"
            f"📥 <b>Daily video limit:</b> <code>{daily_limit}</code>\n"
            f"📦 <b>Total possible videos per user:</b> <code>{total_limit}</code>\n"
            f"📊 <b>Redeemed:</b> <code>0/{max_uses}</code>\n\n"
            f"🔗 <b>Redeem:</b> <code>/redeem {code}</code>\n"
            f"🚫 <b>Disable:</b> <code>/expire_redeem {code}</code>\n\n"
            f"Each user can redeem once per code."
        )
    except ValueError as e:
        await message.reply_text(f"⚠️ Invalid values: {e}")
    except Exception as e:
        logger.exception("Could not create Prime redeem code")
        await message.reply_text(f"⚠️ Code create nahi hua: {e}")


@Client.on_message(filters.command("setprimelimit") & filters.user(ADMINS))
async def set_prime_daily_limit(client, message):
    if len(message.command) != 3:
        return await message.reply_text("Usage: /setprimelimit USER_ID FILES_PER_DAY\nExample: /setprimelimit 123456789 10")
    try:
        target_id, daily_limit = int(message.command[1]), int(message.command[2])
        if target_id <= 0 or not 1 <= daily_limit <= 1000:
            raise ValueError("Valid user ID aur daily limit 1-1000 dein.")
        target = await db.get_user(target_id)
        if not target or not isinstance(target.get("expiry_time"), datetime):
            return await message.reply_text("❌ Is user ka active Prime record nahi mila.")
        duration_days = int(target.get("prime_duration_days", 7))
        total_limit = duration_days * daily_limit
        await db.set_prime_daily_limit(target_id, daily_limit, total_limit)
        await message.reply_text(
            f"✅ User <code>{target_id}</code> ka Prime limit update ho gaya.\n"
            f"Daily: {daily_limit} files\nTotal membership: {total_limit} files."
        )
    except ValueError as e:
        await message.reply_text(f"⚠️ {e}")
    except Exception:
        logger.exception("Could not update Prime daily limit")
        await message.reply_text("⚠️ Limit update nahi ho payi.")


@Client.on_message(filters.command("redeem") & filters.private)
async def redeem_prime_code(client, message):
    if len(message.command) != 2:
        return await message.reply_text("Usage: <code>/redeem YOUR-CODE</code>")
    user = message.from_user
    user_id = user.id
    if await db.has_premium_access(user_id):
        return await message.reply_text(
            "⭐ Aapke account par Prime pehle se active hai. Current membership expire hone ke baad code redeem karein."
        )
    code = message.command[1].strip().upper()
    try:
        redeemed = await db.redeem_prime_code(code, user_id)
        if not redeemed:
            return await message.reply_text(
                "❌ Invalid, already used, or fully redeemed code. Please check the code."
            )
        duration_days = int(redeemed["duration_days"])
        now = datetime.now(TZ)
        expiry = now + timedelta(days=duration_days)
        daily_limit = int(redeemed.get("daily_limit", 5))
        total_limit = daily_limit * duration_days
        unlimited_uses = bool(redeemed.get("unlimited_uses", False))
        remaining_slots = int(redeemed["remaining_uses"])
        max_slots = int(redeemed["max_uses"])
        slot_status = (
            "Unlimited users (one redemption per user)"
            if unlimited_uses else f"{remaining_slots}/{max_slots}"
        )
        code_access_text = (
            "Unlimited users, one use each"
            if unlimited_uses else f"{remaining_slots}/{max_slots} slots left"
        )
        display_name = html.escape(user.first_name or "User")
        await db.update_user({
            "id": user_id,
            "expiry_time": expiry,
            "prime_started_at": now,
            "prime_duration_days": duration_days,
            "prime_daily_limit": daily_limit,
            "prime_total_limit": total_limit,
            "prime_quota_period": 0,
            "prime_quota_count": 0,
            "prime_files_total": 0,
            "prime_activation_source": "redeem",
            "prime_redeem_code": code
        })
        await message.reply_text(
            "<b>🎉 Premium activated successfully!</b>\n\n"
            f"👤 <b>User:</b> {display_name}\n"
            f"⏳ <b>Premium duration:</b> {duration_days} days\n"
            f"⌛️ <b>Expiry:</b> {expiry.strftime('%d-%m-%Y')}\n"
            f"⏱️ <b>Expiry Time:</b> {expiry.strftime('%I:%M:%S %p')}\n"
            f"📥 <b>Daily file limit:</b> {daily_limit} files\n"
            f"📦 <b>Total files:</b> {total_limit}"
        )
        await client.send_message(
            PREMIUM_LOGS,
            "<b>⭐ PRIME REDEEM ACTIVATED</b>\n\n"
            f"User: {user.mention}\n"
            f"User ID: <code>{user_id}</code>\n"
            f"Username: @{user.username if user.username else 'N/A'}\n"
            f"Code: <code>{code}</code>\n"
            f"Activated: {now.strftime('%d-%m-%Y %H:%M:%S')}\n"
            f"Expires: {expiry.strftime('%d-%m-%Y %H:%M:%S')}\n"
            f"Plan: {duration_days} days | {daily_limit} files/day | {total_limit} files total\n"
            f"Code access: {code_access_text}"
        )
    except Exception as e:
        logger.exception("Prime redeem failed for user %s", user_id)
        await message.reply_text("⚠️ Code redeem karte waqt error aaya. Please try again later.")
