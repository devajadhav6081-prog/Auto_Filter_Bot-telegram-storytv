import datetime
import logging
import motor.motor_asyncio
from info import (
    DATABASE_NAME,DATABASE_URI,DATABASE_URI2, MULTIPLE_DB, MAINTENANCE, PM_SEARCH,
    BUTTON_MODE, P_TTI_SHOW_OFF, PROTECT_CONTENT, IMDB, SPELL_CHECK_REPLY, MELCOW_NEW_USERS, 
    AUTO_DELETE, AUTO_FFILTER, MAX_BTN, IMDB_TEMPLATE, LOG_VR_CHANNEL, TUTORIAL, TUTORIAL_2,
    TUTORIAL_3, SHORTENER_API, SHORTENER_API2, SHORTENER_API3, SHORTENER_WEBSITE, SHORTENER_WEBSITE2,
    SHORTENER_WEBSITE3, IS_VERIFY, TWO_VERIFY_GAP, THREE_VERIFY_GAP, CUSTOM_FILE_CAPTION, AUTH_CHANNELS,
    MOVIE_UPDATE_NOTIFICATION, TZ
)


logger = logging.getLogger(__name__)

class Database:    
    def __init__(self, uri, database_name):
        self._client = motor.motor_asyncio.AsyncIOMotorClient(uri)
        self.db = self._client[database_name]
        self._prem_cache = {}
        self._users_cache = set()
        # Collections
        self.col = self.db.users
        self.grp = self.db.groups
        self.users = self.db.uersz #Premium users
        self.req = self.db.requests
        self.botcol = self.db.bot_settings
        self.misc = self.db.misc
        self.verify_id = self.db.verify_id 
        self.codes = self.db.codes
        self.filename_col = self.db.filename
        self.movie_updates = self.db.movie_updates
        self.connection = self.db.connections

    async def add_name(self, filename):
        if await self.movie_updates.find_one({'_id': filename}):
            return False
        await self.movie_updates.insert_one({'_id': filename})
        return True

    async def delete_all_msg(self):
        await self.movie_updates.delete_many({})
        logger.info("All filenames notification have been deleted.")
        return True
 
     
    async def add_join_req(self, user_id: int, channel_id: int):
        # Store an explicit pending-request timestamp for each channel.
        # Legacy "channels" records are not treated as pending requests.
        await self.req.update_one(
            {'user_id': int(user_id)},
            {
                '$addToSet': {'channels': int(channel_id)},
                '$set': {f'pending_channels.{int(channel_id)}': datetime.datetime.utcnow()},
                '$setOnInsert': {'created_at': datetime.datetime.utcnow()}
            },
            upsert=True
        )

    async def has_joined_channel(self, user_id: int, channel_id: int):
        # Only a recent, explicit pending-request record is accepted.
        doc = await self.req.find_one({'user_id': int(user_id)})
        pending = (doc or {}).get('pending_channels', {}).get(str(int(channel_id)))
        if not isinstance(pending, datetime.datetime):
            return False
        return pending >= datetime.datetime.utcnow() - datetime.timedelta(days=30)

    async def remove_join_req(self, user_id: int, channel_id: int):
        await self.req.update_one(
            {'user_id': int(user_id)},
            {
                '$pull': {'channels': int(channel_id)},
                '$unset': {f'pending_channels.{int(channel_id)}': ""}
            }
        )
        await self.req.delete_one({'user_id': int(user_id), 'channels': {'$size': 0}})

    async def del_join_req(self):
        await self.req.drop()

    def new_user(self, id, name):
        return dict(
            id = id,
            name = name,
            ban_status=dict(
                is_banned=False,
                ban_reason="",
            ),
        )

    def new_group(self, id, title):
        return dict(
            id = id,
            title = title,
            chat_status=dict(
                is_disabled=False,
                reason="",
            ),
        )
    
    async def add_user(self, id, name):
        user = self.new_user(id, name)
        await self.col.insert_one(user)
        self._users_cache.add(int(id))
    
    async def is_user_exist(self, id):
        uid = int(id)
        if uid in self._users_cache:
            return True
        user = await self.col.find_one({'id': uid})
        res = bool(user)
        if res:
            if len(self._users_cache) > 10000:
                self._users_cache.clear()
            self._users_cache.add(uid)
        return res
    
    async def total_users_count(self):
        count = await self.col.count_documents({})
        return count
    
    async def remove_ban(self, id):
        ban_status = dict(
            is_banned=False,
            ban_reason=''
        )
        await self.col.update_one({'id': id}, {'$set': {'ban_status': ban_status}})
    
    async def ban_user(self, user_id, ban_reason="No Reason"):
        ban_status = dict(
            is_banned=True,
            ban_reason=ban_reason
        )
        await self.col.update_one({'id': user_id}, {'$set': {'ban_status': ban_status}})

    async def get_ban_status(self, id):
        default = dict(
            is_banned=False,
            ban_reason=''
        )
        user = await self.col.find_one({'id':int(id)})
        if not user:
            return default
        return user.get('ban_status', default)

    async def get_all_users(self):
        return self.col.find({})
    
    async def delete_user(self, user_id):
        self._users_cache.discard(int(user_id))
        await self.col.delete_many({'id': int(user_id)})
        
    async def delete_chat(self, id):
        await self.grp.delete_many({'id': int(id)})    

    async def get_banned(self):
        users = self.col.find({'ban_status.is_banned': True})
        chats = self.grp.find({'chat_status.is_disabled': True})
        b_chats = [chat['id'] async for chat in chats]
        b_users = [user['id'] async for user in users]
        return b_users, b_chats
    
    async def add_chat(self, chat, title):
        chat = self.new_group(chat, title)
        await self.grp.insert_one(chat)
    
    async def get_chat(self, chat):
        chat = await self.grp.find_one({'id':int(chat)})
        return False if not chat else chat.get('chat_status')
    
    async def re_enable_chat(self, id):
        chat_status=dict(
            is_disabled=False,
            reason="",
            )
        await self.grp.update_one({'id': int(id)}, {'$set': {'chat_status': chat_status}})
        
    async def update_settings(self, id, settings):
        await self.grp.update_one({'id': int(id)}, {'$set': {'settings': settings}}, upsert=True)
                                  
    async def get_settings(self, id):
        default = {
            'button': BUTTON_MODE,
            'botpm': P_TTI_SHOW_OFF,
            'file_secure': PROTECT_CONTENT,
            'imdb': IMDB,
            'spell_check': SPELL_CHECK_REPLY,
            'welcome': MELCOW_NEW_USERS,
            'auto_delete': AUTO_DELETE,
            'auto_ffilter': AUTO_FFILTER,
            'max_btn': MAX_BTN,
            'template': IMDB_TEMPLATE,
            'log': LOG_VR_CHANNEL,
            'tutorial': TUTORIAL,
            'tutorial_2': TUTORIAL_2,
            'tutorial_3': TUTORIAL_3,
            'shortner': SHORTENER_WEBSITE,
            'api': SHORTENER_API,
            'shortner_two': SHORTENER_WEBSITE2,
            'api_two': SHORTENER_API2,
            'shortner_three': SHORTENER_WEBSITE3,
            'api_three': SHORTENER_API3,
            'is_verify': IS_VERIFY,
            'verify_time': TWO_VERIFY_GAP,
            'third_verify_time': THREE_VERIFY_GAP,
            'caption': CUSTOM_FILE_CAPTION,
            'fsub': AUTH_CHANNELS,
        }
        chat = await self.grp.find_one({'id': int(id)})
        if chat and 'settings' in chat:
            saved = chat['settings']
            res = default.copy()
            res.update(saved)
            if not saved.get('custom_shortner'):
                res['shortner'] = SHORTENER_WEBSITE
                res['api'] = SHORTENER_API
            if not saved.get('custom_shortner_two'):
                res['shortner_two'] = SHORTENER_WEBSITE2
                res['api_two'] = SHORTENER_API2
            if not saved.get('custom_shortner_three'):
                res['shortner_three'] = SHORTENER_WEBSITE3
                res['api_three'] = SHORTENER_API3
            return res
        else:
            return default.copy()

    async def dreamx_reset_settings(self):
        try:
            result = await self.grp.update_many(
                {'settings': {'$exists': True}}, 
                {'$unset': {'settings': ""}}    
            )
            return result.modified_count
        except Exception as e:
            logger.error("Failed to reset group settings: %s", e)
            raise  

    async def disable_chat(self, chat, reason="No Reason"):
        chat_status=dict(
            is_disabled=True,
            reason=reason,
            )
        await self.grp.update_one({'id': int(chat)}, {'$set': {'chat_status': chat_status}})

    async def total_chat_count(self):
        count = await self.grp.count_documents({})
        return count
    
    async def get_all_chats(self):
        return self.grp.find({})

    async def get_user(self, user_id):
        user_data = await self.users.find_one({"id": user_id})
        return user_data
    async def update_user(self, user_data):
        self._prem_cache.pop(user_data.get("id"), None)
        user_data = dict(user_data)
        # Every new Prime activation/renewal starts a fresh 7-day allowance.
        if user_data.get("expiry_time") is not None:
            user_data["prime_started_at"] = datetime.datetime.now()
            user_data["prime_quota_period"] = 0
            user_data["prime_quota_count"] = 0
            user_data["prime_files_total"] = 0
        await self.users.update_one({"id": user_data["id"]}, {"$set": user_data}, upsert=True)

    async def create_redeem_code(self, code, created_by, max_uses=5, duration_days=7, daily_limit=5):
        await self.codes.insert_one({
            "code": str(code).upper(),
            "duration_days": int(duration_days),
            "daily_limit": int(daily_limit),
            "max_uses": int(max_uses),
            "uses": 0,
            "used_by": [],
            "created_by": int(created_by),
            "created_at": datetime.datetime.now()
        })
        return True

    async def expire_redeem_code(self, code):
        """Disable a redeem code and revoke Prime memberships granted by it."""
        code = str(code).strip().upper()
        code_doc = await self.codes.find_one({"code": code})
        if not code_doc:
            return None

        now = datetime.datetime.now()
        await self.codes.update_one(
            {"code": code},
            {"$set": {"disabled": True, "disabled_at": now}}
        )

        # Revoke every membership activated with this exact redeem code.
        matching_users = self.users.find(
            {"prime_redeem_code": code, "expiry_time": {"$ne": None}},
            {"id": 1}
        )
        user_ids = []
        async for user in matching_users:
            if user.get("id") is not None:
                user_ids.append(int(user["id"]))

        revoked = await self.users.update_many(
            {"prime_redeem_code": code, "expiry_time": {"$ne": None}},
            {"$set": {"expiry_time": None, "prime_revoked_at": now}}
        )
        for user_id in user_ids:
            self._prem_cache.pop(user_id, None)

        code_doc["revoked_users"] = revoked.modified_count
        code_doc["revoked_user_ids"] = user_ids
        return code_doc

    async def redeem_prime_code(self, code, user_id):
        """Redeem a normal limited code or a reusable-by-many DAY-FREE trial code."""
        code = str(code).strip().upper()
        code_doc = await self.codes.find_one({"code": code, "disabled": {"$ne": True}})

        # DAY-FREE codes are created automatically on first use. Each Telegram
        # user can redeem each exact code once, while different users can share it.
        is_day_free = False
        if not code_doc and code.endswith("DAY-FREE"):
            day_text = code[:-8]
            if day_text.isdigit() and 1 <= int(day_text) <= 365:
                duration_days = int(day_text)
                is_day_free = True
                await self.codes.update_one(
                    {"code": code},
                    {"$setOnInsert": {
                        "code": code,
                        "duration_days": duration_days,
                        "daily_limit": 5,
                        "max_uses": 2147483647,
                        "uses": 0,
                        "used_by": [],
                        "created_by": 0,
                        "created_at": datetime.datetime.now(),
                        "unlimited_uses": True
                    }},
                    upsert=True
                )
                code_doc = await self.codes.find_one({"code": code, "disabled": {"$ne": True}})
        elif code_doc:
            is_day_free = bool(code_doc.get("unlimited_uses", False))

        if not code_doc:
            return False

        max_uses = int(code_doc.get("max_uses", 5))
        duration_days = int(code_doc.get("duration_days", 7))
        result = await self.codes.update_one(
            {
                "code": code,
                "disabled": {"$ne": True},
                "max_uses": max_uses,
                "uses": {"$lt": max_uses},
                "used_by": {"$ne": int(user_id)}
            },
            {
                "$inc": {"uses": 1},
                "$addToSet": {"used_by": int(user_id)}
            }
        )
        if result.modified_count != 1:
            return False

        updated_code = await self.codes.find_one(
            {"code": code},
            {"uses": 1, "max_uses": 1}
        )
        used = int((updated_code or {}).get("uses", 0))
        current_max_uses = int((updated_code or {}).get("max_uses", max_uses))
        return {
            "duration_days": duration_days,
            "daily_limit": int(code_doc.get("daily_limit", 5)),
            "max_uses": current_max_uses,
            "remaining_uses": max(0, current_max_uses - used),
            "unlimited_uses": is_day_free
        }

    async def set_prime_daily_limit(self, user_id, daily_limit, total_limit):
        await self.users.update_one(
            {"id": int(user_id)},
            {"$set": {
                "prime_daily_limit": int(daily_limit),
                "prime_total_limit": int(total_limit)
            }}
        )
        self._prem_cache.pop(int(user_id), None)
        return True

    async def consume_prime_file_quota(self, user_id):
        """Enforce a per-user daily cap and a duration-scaled total Prime allowance."""
        user_id = int(user_id)
        user = await self.get_user(user_id)
        if not user:
            return False, 0, 5

        expiry = user.get("expiry_time")
        if not isinstance(expiry, datetime.datetime):
            return False, 0, int(user.get("prime_daily_limit", 5))
        now = datetime.datetime.now(expiry.tzinfo) if expiry.tzinfo else datetime.datetime.now()
        daily_limit = max(1, int(user.get("prime_daily_limit", 5)))
        duration_days = max(1, int(user.get("prime_duration_days", 7)))
        total_limit = max(1, int(user.get("prime_total_limit", daily_limit * duration_days)))
        if now > expiry:
            return False, int(user.get("prime_quota_count", 0)), daily_limit

        started = user.get("prime_started_at")
        if not isinstance(started, datetime.datetime):
            started = now
            await self.users.update_one(
                {"id": user_id, "prime_started_at": {"$exists": False}},
                {"$set": {
                    "prime_started_at": started,
                    "prime_quota_period": 0,
                    "prime_quota_count": 0,
                    "prime_files_total": 0
                }}
            )
            user = await self.get_user(user_id)
            started = user.get("prime_started_at", started)

        now = datetime.datetime.now(started.tzinfo) if started.tzinfo else datetime.datetime.now()
        period = max(0, int((now - started).total_seconds() // 86400))
        if "prime_files_total" not in user:
            await self.users.update_one(
                {"id": user_id, "prime_files_total": {"$exists": False}},
                {"$set": {"prime_files_total": 0}}
            )
            user = await self.get_user(user_id)
        total = int((user or {}).get("prime_files_total", 0))
        if period >= duration_days or total >= total_limit:
            return False, int(user.get("prime_quota_count", 0)), daily_limit

        await self.users.update_one(
            {"id": user_id, "prime_quota_period": {"$ne": period}},
            {"$set": {"prime_quota_period": period, "prime_quota_count": 0}}
        )
        result = await self.users.update_one(
            {
                "id": user_id,
                "prime_quota_period": period,
                "prime_quota_count": {"$lt": daily_limit},
                "prime_files_total": {"$lt": total_limit}
            },
            {"$inc": {"prime_quota_count": 1, "prime_files_total": 1}}
        )
        current = await self.get_user(user_id)
        used = int((current or {}).get("prime_quota_count", 0))
        return bool(result.modified_count), used, daily_limit

    async def get_notcopy_user(self, user_id):
        user_id = int(user_id)
        user = await self.misc.find_one({"user_id": user_id})
        if not user:
            res = {
                "user_id": user_id,
                "last_verified": datetime.datetime(2020, 5, 17, 0, 0, 0, tzinfo=TZ),
                "second_time_verified": datetime.datetime(2019, 5, 17, 0, 0, 0, tzinfo=TZ),
            }
            await self.misc.insert_one(res)
            return res
        return user

    async def update_notcopy_user(self, user_id, value:dict):
        user_id = int(user_id)
        myquery = {"user_id": user_id}
        newvalues = {"$set": value}
        return await self.misc.update_one(myquery, newvalues)

    async def is_user_verified(self, user_id):
        user = await self.get_notcopy_user(user_id)
        try:
            pastDate = user["last_verified"]
        except Exception:
            user = await self.get_notcopy_user(user_id)
            pastDate = user["last_verified"]
        pastDate = pastDate.astimezone(TZ)
        current_time = datetime.datetime.now(tz=TZ)
        seconds_since_midnight = (current_time - datetime.datetime(current_time.year, current_time.month, current_time.day, 0, 0, 0, tzinfo=TZ)).total_seconds()
        time_diff = current_time - pastDate
        total_seconds = time_diff.total_seconds()
        return total_seconds <= seconds_since_midnight

    async def get_daily_file_count(self, user_id):
        """Return files delivered to this user today in the configured timezone."""
        user_id = int(user_id)
        today = datetime.datetime.now(TZ).date().isoformat()
        user = await self.misc.find_one(
            {"user_id": user_id},
            {"daily_file_date": 1, "daily_file_count": 1}
        )
        if not user or user.get("daily_file_date") != today:
            return 0
        return int(user.get("daily_file_count", 0))

    async def increment_daily_file_count(self, user_id, amount=1):
        """Increment today's delivered-file count."""
        user_id = int(user_id)
        today = datetime.datetime.now(TZ).date().isoformat()
        await self.misc.update_one(
            {"user_id": user_id},
            {"$setOnInsert": {"user_id": user_id}},
            upsert=True
        )
        await self.misc.update_one(
            {"user_id": user_id, "daily_file_date": {"$ne": today}},
            {"$set": {"daily_file_date": today, "daily_file_count": 0}}
        )
        await self.misc.update_one(
            {"user_id": user_id, "daily_file_date": today},
            {"$inc": {"daily_file_count": int(amount)}}
        )
        return await self.get_daily_file_count(user_id)

    async def mark_daily_verified(self, user_id):
        user_id = int(user_id)
        today = datetime.datetime.now(TZ).date().isoformat()
        await self.misc.update_one(
            {"user_id": user_id},
            {"$set": {"daily_verified_date": today}},
            upsert=True
        )

    async def is_daily_verified_today(self, user_id):
        user_id = int(user_id)
        today = datetime.datetime.now(TZ).date().isoformat()
        user = await self.misc.find_one(
            {"user_id": user_id},
            {"daily_verified_date": 1}
        )
        return bool(user and user.get("daily_verified_date") == today)

    async def user_verified(self, user_id):
        user = await self.get_notcopy_user(user_id)
        try:
            pastDate = user["second_time_verified"]
        except Exception:
            user = await self.get_notcopy_user(user_id)
            pastDate = user["second_time_verified"]
        pastDate = pastDate.astimezone(TZ)
        current_time = datetime.datetime.now(tz=TZ)
        seconds_since_midnight = (current_time - datetime.datetime(current_time.year, current_time.month, current_time.day, 0, 0, 0, tzinfo=TZ)).total_seconds()
        time_diff = current_time - pastDate
        total_seconds = time_diff.total_seconds()
        return total_seconds <= seconds_since_midnight

    async def use_second_shortener(self, user_id, time):
        user = await self.get_notcopy_user(user_id)
        if not user.get("second_time_verified"):
            await self.update_notcopy_user(user_id, {"second_time_verified":datetime.datetime(2019, 5, 17, 0, 0, 0, tzinfo=TZ)})
            user = await self.get_notcopy_user(user_id)
        if await self.is_user_verified(user_id):
            try:
                pastDate = user["last_verified"]
            except Exception:
                user = await self.get_notcopy_user(user_id)
                pastDate = user["last_verified"]
            pastDate = pastDate.astimezone(TZ)
            current_time = datetime.datetime.now(tz=TZ)
            time_difference = current_time - pastDate
            if time_difference > datetime.timedelta(seconds=time):
                pastDate = user["last_verified"].astimezone(TZ)
                second_time = user["second_time_verified"].astimezone(TZ)
                return second_time < pastDate
        return False

    async def use_third_shortener(self, user_id, time):
        user = await self.get_notcopy_user(user_id)
        if not user.get("third_time_verified"):
            await self.update_notcopy_user(user_id, {"third_time_verified":datetime.datetime(2018, 5, 17, 0, 0, 0, tzinfo=TZ)})
            user = await self.get_notcopy_user(user_id)
        if await self.user_verified(user_id):
            try:
                pastDate = user["second_time_verified"]
            except Exception:
                user = await self.get_notcopy_user(user_id)
                pastDate = user["second_time_verified"]
            pastDate = pastDate.astimezone(TZ)
            current_time = datetime.datetime.now(tz=TZ)
            time_difference = current_time - pastDate
            if time_difference > datetime.timedelta(seconds=time):
                pastDate = user["second_time_verified"].astimezone(TZ)
                second_time = user["third_time_verified"].astimezone(TZ)
                return second_time < pastDate
        return False
   
    async def create_verify_id(self, user_id: int, hash):
        res = {"user_id": user_id, "hash":hash, "verified":False}
        return await self.verify_id.insert_one(res)

    async def get_verify_id_info(self, user_id: int, hash):
        return await self.verify_id.find_one({"user_id": user_id, "hash": hash})

    async def update_verify_id_info(self, user_id, hash, value: dict):
        myquery = {"user_id": user_id, "hash": hash}
        newvalues = { "$set": value }
        return await self.verify_id.update_one(myquery, newvalues)
        
    async def has_premium_access(self, user_id):
        now_ts = datetime.datetime.now().timestamp()
        cached = self._prem_cache.get(user_id)
        # Cache negative results only. A cached True must never keep an expired
        # Prime user bypassing the normal daily verification gate.
        if cached and cached[0] is False and (now_ts - cached[1]) < 60:
            return False

        user_data = await self.get_user(user_id)
        has_access = False
        if user_data:
            expiry_time = user_data.get("expiry_time")
            if isinstance(expiry_time, datetime.datetime):
                now = datetime.datetime.now(expiry_time.tzinfo) if expiry_time.tzinfo else datetime.datetime.now()
                if now <= expiry_time:
                    has_access = True
                else:
                    await self.users.update_one({"id": user_id}, {"$set": {"expiry_time": None}})
            elif expiry_time is not None:
                await self.users.update_one({"id": user_id}, {"$set": {"expiry_time": None}})

        if len(self._prem_cache) > 300:
            self._prem_cache.clear()
        self._prem_cache[user_id] = (has_access, now_ts)
        return has_access
        
    

    async def update_one(self, filter_query, update_data):
        try:
            result = await self.users.update_one(filter_query, update_data)
            return result.matched_count == 1
        except Exception as e:
            logger.error("Error updating document: %s", e)
            return False

    async def get_expired(self, current_time):
        expired_users = []
        if data := self.users.find({"expiry_time": {"$lt": current_time}}):
            async for user in data:
                expired_users.append(user)
        return expired_users

    async def remove_premium_access(self, user_id):
        self._prem_cache.pop(int(user_id), None)
        return await self.update_one(
            {"id": int(user_id)}, {"$set": {"expiry_time": None}}
        )

    async def check_trial_status(self, user_id):
        user_data = await self.get_user(user_id)
        if user_data:
            return user_data.get("has_free_trial", False)
        return False

    async def give_free_trial(self, user_id):
        user_id = user_id
        seconds = 5*60         
        expiry_time = datetime.datetime.now() + datetime.timedelta(seconds=seconds)
        user_data = {"id": user_id, "expiry_time": expiry_time, "has_free_trial": True}
        await self.users.update_one({"id": user_id}, {"$set": user_data}, upsert=True)

    async def reset_free_trial(self, user_id=None):
        if user_id is None:
            update_data = {"$set": {"has_free_trial": False}}
            result = await self.users.update_many({}, update_data)  
            return result.modified_count
        else:
            update_data = {"$set": {"has_free_trial": False}}
            result = await self.users.update_one({"id": user_id}, update_data)
            return 1 if result.modified_count > 0 else 0  
        
    async def all_premium_users(self):
        count = await self.users.count_documents({
        "expiry_time": {"$gt": datetime.datetime.now()}
        })
        return count
        
    async def get_all_premium_user_data(self):
        return self.users.find({
            "expiry_time": {"$gt": datetime.datetime.now()}
        })
    
    async def get_bot_setting(self, bot_id, setting_key, default_value):
        bot = await self.botcol.find_one({'id': int(bot_id)}, {setting_key: 1, '_id': 0})
        return bot[setting_key] if bot and setting_key in bot else default_value
        
    async def update_bot_setting(self, bot_id, setting_key, value):
        await self.botcol.update_one(
            {'id': int(bot_id)}, 
            {'$set': {setting_key: value}}, 
            upsert=True
        )

    async def connect_group(self, group_id, user_id):
        user= await self.connection.find_one({'_id': user_id})
        if user:
            if group_id not in user["group_ids"]:
                await self.connection.update_one({'_id': user_id}, {"$push": {"group_ids": group_id}})
        else:
            await self.connection.insert_one({'_id': user_id, 'group_ids': [group_id]})

    async def get_connected_grps(self, user_id):
        user = await self.connection.find_one({'_id': user_id})
        if user:
            return user["group_ids"]
        else:
            return []
        
    async def remove_group_connection(self, group_id, user_id):
        await self.connection.update_one(
            {'_id': user_id},
            {'$pull': {'group_ids': group_id}}
        )

    async def pm_search_status(self, bot_id):
        return await self.get_bot_setting(bot_id, 'PM_SEARCH', PM_SEARCH)

    async def update_pm_search_status(self, bot_id, enable):
        await self.update_bot_setting(bot_id, 'PM_SEARCH', enable)

    async def movie_update_status(self, bot_id):
        return await self.get_bot_setting(bot_id, 'MOVIE_UPDATE_NOTIFICATION', MOVIE_UPDATE_NOTIFICATION)

    async def update_movie_update_status(self, bot_id, enable):
        await self.update_bot_setting(bot_id, 'MOVIE_UPDATE_NOTIFICATION', enable)

    async def maintenance_status(self, bot_id):
        return await self.get_bot_setting(bot_id, 'MAINTENANCE', MAINTENANCE)

    async def update_maintenance_status(self, bot_id, enable):
        await self.update_bot_setting(bot_id, 'MAINTENANCE', enable)
     
db = Database(DATABASE_URI, DATABASE_NAME)    
if MULTIPLE_DB and DATABASE_URI2:
    db2 = Database(DATABASE_URI2, DATABASE_NAME)
else:
    db2 = db


