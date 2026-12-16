"""
🤖 سكربت سحب أعضاء من مجموعات تيليجرام العامة
"""

import asyncio
import json
import os
import random
import logging
from datetime import datetime
from telethon import TelegramClient, errors
from telethon.tl.functions.channels import InviteToChannelRequest

# ══════════════════════════════════════════════════════════════
# ⚙️ الإعدادات
# ══════════════════════════════════════════════════════════════
API_ID = int(os.environ['API_ID'])
API_HASH = os.environ['API_HASH']
PHONE = os.environ['PHONE']

TARGET_GROUP = 'lli4lh'
SOURCE_GROUPS = ['BinanceArabic']

MAX_MEMBERS_TO_ADD = 5000
MAX_ADDS_PER_HOUR = 50
BATCH_SIZE = 10
MAX_FAILURES_BEFORE_PAUSE = 5

MIN_DELAY = 20
MAX_DELAY = 40
DELAY_BETWEEN_BATCHES = 180
PAUSE_DURATION = 900

FILTER_DELETED_ACCOUNTS = False
FILTER_BOTS = False
FILTER_NEW_ACCOUNTS = False

SESSION_FILE = 'mysession'
LOG_FILE = 'scraper.log'
PROGRESS_FILE = 'progress.json'
EXPORT_FILE = 'exported_members.txt'

# ══════════════════════════════════════════════════════════════
# 📝 نظام التسجيل
# ══════════════════════════════════════════════════════════════
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════
# 📊 الإحصائيات
# ══════════════════════════════════════════════════════════════
class Stats:
    def __init__(self):
        self.total_extracted = 0
        self.total_added = 0
        self.total_skipped = 0
        self.total_failed = 0
        self.total_filtered = 0
        self.start_time = None
        self.adds_this_hour = 0
        self.hour_start = None

    def reset_hour_counter(self):
        self.adds_this_hour = 0
        self.hour_start = datetime.now()

    def can_add_more(self):
        now = datetime.now()
        if self.hour_start is None or (now - self.hour_start).total_seconds() >= 3600:
            self.reset_hour_counter()
            return True
        return self.adds_this_hour < MAX_ADDS_PER_HOUR

    def record_add(self):
        self.adds_this_hour += 1
        self.total_added += 1

    def elapsed_time(self):
        if self.start_time:
            return str(datetime.now() - self.start_time).split('.')[0]
        return "00:00:00"

    def report(self):
        return f"""
╔══════════════════════════════════════════════════════╗
║              📊 التقرير النهائي                      ║
╠══════════════════════════════════════════════════════╣
║  ⏱️  الوقت المنقضي: {self.elapsed_time()}
║  📥 إجمالي مستخرج: {self.total_extracted}
║  ✅ تم إضافتهم: {self.total_added}
║  ⏭️  تم تجاهلهم: {self.total_skipped}
║  ❌ فشل: {self.total_failed}
╚══════════════════════════════════════════════════════╝
"""

stats = Stats()
processed_users = set()
processed_groups = set()

# ══════════════════════════════════════════════════════════════
# 💾 حفظ التقدم
# ══════════════════════════════════════════════════════════════
def save_progress():
    progress_data = {
        'last_update': datetime.now().isoformat(),
        'stats': {
            'total_extracted': stats.total_extracted,
            'total_added': stats.total_added,
            'total_skipped': stats.total_skipped,
            'total_failed': stats.total_failed,
            'total_filtered': stats.total_filtered,
        },
        'added_user_ids': list(processed_users),
        'processed_groups': list(processed_groups),
    }
    with open(PROGRESS_FILE, 'w', encoding='utf-8') as f:
        json.dump(progress_data, f, ensure_ascii=False, indent=2)
    logger.info(f"💾 تم حفظ التقدم - {len(processed_users)} عضو")

def load_progress():
    global processed_users, processed_groups
    processed_users = set()
    processed_groups = set()
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            processed_users = set(data.get('added_user_ids', []))
            processed_groups = set(data.get('processed_groups', []))
            s = data.get('stats', {})
            stats.total_extracted = s.get('total_extracted', 0)
            stats.total_added = s.get('total_added', 0)
            stats.total_skipped = s.get('total_skipped', 0)
            stats.total_failed = s.get('total_failed', 0)
            stats.total_filtered = s.get('total_filtered', 0)
            logger.info(f"📂 تم تحميل التقدم - {len(processed_users)} عضو")
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(f"⚠️ ملف التقدم تالف: {e}")
    else:
        logger.info("📂 لا يوجد تقدم سابق")

# ══════════════════════════════════════════════════════════════
# 🔍 تصفية الأعضاء
# ══════════════════════════════════════════════════════════════
def filter_member(user):
    if FILTER_DELETED_ACCOUNTS and getattr(user, 'deleted', False):
        return False
    if FILTER_BOTS and getattr(user, 'bot', False):
        return False
    return True

# ══════════════════════════════════════════════════════════════
# 📥 سحب الأعضاء
# ══════════════════════════════════════════════════════════════
async def get_members_from_group(client, group_id, max_members=None, _retry=0):
    members = []
    if _retry > 3:
        return members
    try:
        entity = await client.get_entity(group_id)
        logger.info(f"🔍 جارٍ السحب من: {entity.title}")
        count = 0
        async for user in client.iter_participants(entity):
            if user.id in processed_users:
                stats.total_skipped += 1
                continue
            if not filter_member(user):
                stats.total_filtered += 1
                continue
            members.append(user)
            count += 1
            if max_members and count >= max_members:
                break
            if count % 100 == 0:
                logger.info(f"   📊 تم استخراج {count} عضو...")
        stats.total_extracted += len(members)
        logger.info(f"✅ تم استخراج {len(members)} عضو")
    except errors.ChannelPrivateError:
        logger.error(f"❌ المجموعة {group_id} خاصة")
    except errors.UsernameNotOccupiedError:
        logger.error(f"❌ المعرف {group_id} غير موجود")
    except errors.FloodWaitError as e:
        logger.warning(f"⏳ FloodWait: {e.seconds} ثانية...")
        await asyncio.sleep(e.seconds + 10)
        return await get_members_from_group(client, group_id, max_members, _retry + 1)
    except Exception as e:
        logger.error(f"❌ خطأ: {type(e).__name__}: {e}")
    return members

# ══════════════════════════════════════════════════════════════
# ➕ إضافة الأعضاء
# ══════════════════════════════════════════════════════════════
async def invite_members_to_group(client, members, target_id):
    consecutive_failures = 0
    try:
        target = await client.get_entity(target_id)
        logger.info(f"🎯 المجموعة الهدف: {target.title}")
    except Exception as e:
        logger.error(f"❌ لم يتم العثور على المجموعة: {e}")
        return

    total_batches = (len(members) + BATCH_SIZE - 1) // BATCH_SIZE
    for batch_num in range(total_batches):
        start_idx = batch_num * BATCH_SIZE
        end_idx = min(start_idx + BATCH_SIZE, len(members))
        batch = members[start_idx:end_idx]
        logger.info(f"\n📦 الدفعة {batch_num + 1}/{total_batches} ({len(batch)} عضو)")
        added_in_batch = 0
        for i, member in enumerate(batch):
            if not stats.can_add_more():
                wait_time = 3600 - (datetime.now() - stats.hour_start).total_seconds()
                if wait_time > 0:
                    logger.warning(f"⏰ الحد الساعي! انتظار {int(wait_time)} ثانية...")
                    await asyncio.sleep(wait_time)
                stats.reset_hour_counter()
            try:
                peer = await client.get_input_entity(member.id)
                await client(InviteToChannelRequest(channel=target, users=[peer]))
                processed_users.add(member.id)
                stats.record_add()
                added_in_batch += 1
                consecutive_failures = 0
                if added_in_batch % 5 == 0:
                    logger.info(f"   ✅ {stats.total_added}/{MAX_MEMBERS_TO_ADD}")
            except errors.UserAlreadyParticipantError:
                stats.total_skipped += 1
                processed_users.add(member.id)
            except errors.RightForbiddenError:
                stats.total_skipped += 1
                processed_users.add(member.id)
            except errors.UserIdInvalidError:
                stats.total_skipped += 1
                processed_users.add(member.id)
            except errors.FloodWaitError as e:
                logger.warning(f"⏳ FloodWait! {e.seconds} ثانية...")
                await asyncio.sleep(e.seconds + 5)
                consecutive_failures += 1
            except errors.PeerFloodError:
                logger.warning("🚫 PeerFlood! انتظار 600 ثانية...")
                await asyncio.sleep(600)
                consecutive_failures += 1
            except errors.InviteHashExpiredError:
                stats.total_failed += 1
                consecutive_failures += 1
            except Exception as e:
                stats.total_failed += 1
                consecutive_failures += 1
                logger.debug(f"⚠️ خطأ: {type(e).__name__}: {e}")
            if consecutive_failures >= MAX_FAILURES_BEFORE_PAUSE:
                logger.warning(f"🛑 {consecutive_failures} أخطاء متتالية!")
                await asyncio.sleep(PAUSE_DURATION)
                consecutive_failures = 0
            await asyncio.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
        save_progress()
        export_members(batch)
        if batch_num < total_batches - 1:
            logger.info(f"😴 انتظار {DELAY_BETWEEN_BATCHES} ثانية...")
            await asyncio.sleep(DELAY_BETWEEN_BATCHES)
        if stats.total_added >= MAX_MEMBERS_TO_ADD:
            logger.info(f"🎯 وصلنا الحد الأقصى: {MAX_MEMBERS_TO_ADD}")
            break

# ══════════════════════════════════════════════════════════════
# 📤 تصدير الأعضاء
# ══════════════════════════════════════════════════════════════
def export_members(members):
    try:
        with open(EXPORT_FILE, 'a', encoding='utf-8') as f:
            for m in members:
                uname = getattr(m, 'username', '') or ''
                fname = getattr(m, 'first_name', '') or ''
                lname = getattr(m, 'last_name', '') or ''
                f.write(f"{m.id}|{uname}|{fname}|{lname}\n")
    except Exception as e:
        logger.error(f"❌ خطأ في التصدير: {e}")

# ══════════════════════════════════════════════════════════════
# 💓 إبقاء السكربت حياً
# ══════════════════════════════════════════════════════════════
async def keep_alive():
    while True:
        logger.info(f"💓 السكربت يعمل... | المضاف: {stats.total_added}/{MAX_MEMBERS_TO_ADD}")
        await asyncio.sleep(300)

# ══════════════════════════════════════════════════════════════
# 🚀 تشغيل السكربت
# ══════════════════════════════════════════════════════════════
async def run_scraper():
    load_progress()
    stats.start_time = datetime.now()
    stats.reset_hour_counter()

    client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
    await client.connect()

    if not await client.is_user_authorized():
        logger.error("❌ الجلسة غير صالحة!")
        return

    me = await client.get_me()
    logger.info(f"👤 تسجيل الدخول كـ: {me.first_name}")

    try:
        target = await client.get_entity(TARGET_GROUP)
        logger.info(f"✅ مجموعتك: {target.title}")

        all_members = []
        for group in SOURCE_GROUPS:
            if stats.total_added >= MAX_MEMBERS_TO_ADD:
                break
            remaining = MAX_MEMBERS_TO_ADD - stats.total_added
            members = await get_members_from_group(client, group, max_members=remaining)
            if members:
                all_members.extend(members)
                processed_groups.add(group)
                save_progress()
            await asyncio.sleep(random.uniform(5, 15))

        logger.info(f"\n📊 إجمالي المستخرجين: {len(all_members)}")

        if not all_members:
            logger.warning("⚠️ لا يوجد أعضاء جدد!")
            return

        await invite_members_to_group(client, all_members, TARGET_GROUP)
        print(stats.report())
        logger.info("🎉 اكتمل بنجاح!")

    except Exception as e:
        logger.error(f"❌ خطأ: {type(e).__name__}: {e}", exc_info=True)
    finally:
        save_progress()
        await client.disconnect()

# ══════════════════════════════════════════════════════════════
# 🔄 الحلقة الرئيسية
# ══════════════════════════════════════════════════════════════
async def main():
    print("🤖 سكربت سحب أعضاء تيليجرام")
    print(f"📋 السحب من: {SOURCE_GROUPS}")
    print(f"🎯 الإضافة إلى: {TARGET_GROUP}")
    print(f"📊 الحد الأقصى: {MAX_MEMBERS_TO_ADD} عضو")

    asyncio.create_task(keep_alive())

    while True:
        if stats.total_added >= MAX_MEMBERS_TO_ADD:
            logger.info("🎯 وصلنا الحد الأقصى! توقف السكربت")
            break
        try:
            await run_scraper()
        except Exception as e:
            logger.error(f"❌ خطأ: {e}")
        if stats.total_added >= MAX_MEMBERS_TO_ADD:
            break
        logger.info("😴 انتظار 30 دقيقة قبل إعادة المحاولة...")
        await asyncio.sleep(1800)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⛔ تم الإيقاف")
        save_progress()
