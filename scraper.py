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
SOURCE_GROUP = 'BinanceArabic'

MAX_MEMBERS_TO_ADD = 5000
SESSION_FILE = 'telegram_session'

MIN_DELAY = 5
MAX_DELAY = 15

LOG_FILE = 'scraper.log'
PROGRESS_FILE = 'progress.json'
EXPORT_FILE = 'exported_members.txt'

# ══════════════════════════════════════════════════════════════
# 📝 نظام التسجيل
# ══════════════════════════════════════════════════════════════
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

added = 0
skipped = 0
failed = 0
processed_users = set()

# ══════════════════════════════════════════════════════════════
# 💾 حفظ التقدم
# ══════════════════════════════════════════════════════════════
def save_progress():
    progress_data = {
        'last_update': datetime.now().isoformat(),
        'added': added,
        'skipped': skipped,
        'failed': failed,
        'processed_users': list(processed_users),
    }
    with open(PROGRESS_FILE, 'w', encoding='utf-8') as f:
        json.dump(progress_data, f, ensure_ascii=False, indent=2)

def load_progress():
    global added, skipped, failed, processed_users
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            added = data.get('added', 0)
            skipped = data.get('skipped', 0)
            failed = data.get('failed', 0)
            processed_users = set(data.get('processed_users', []))
            logger.info(f"📂 تم تحميل التقدم - {added} عضو")
        except:
            pass

# ══════════════════════════════════════════════════════════════
# 📤 تصدير الأعضاء
# ══════════════════════════════════════════════════════════════
def export_member(member):
    try:
        with open(EXPORT_FILE, 'a', encoding='utf-8') as f:
            uname = getattr(member, 'username', '') or ''
            fname = getattr(member, 'first_name', '') or ''
            f.write(f"{member.id}|{uname}|{fname}\n")
    except:
        pass

# ══════════════════════════════════════════════════════════════
# 💓 إبقاء السكربت حياً
# ══════════════════════════════════════════════════════════════
async def keep_alive():
    while True:
        logger.info(f"💓 يعمل... | ✅ {added}/{MAX_MEMBERS_TO_ADD}")
        await asyncio.sleep(300)

# ══════════════════════════════════════════════════════════════
# 🚀 الدالة الرئيسية
# ══════════════════════════════════════════════════════════════
async def run_scraper():
    global added, skipped, failed

    client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
    await client.connect()

    if not await client.is_user_authorized():
        logger.error("❌ الجلسة غير صالحة!")
        return

    me = await client.get_me()
    logger.info(f"👤 الحساب: {me.first_name}")

    source = await client.get_entity(SOURCE_GROUP)
    target = await client.get_entity(TARGET_GROUP)

    logger.info(f"📥 السحب من: {source.title}")
    logger.info(f"🎯 الإضافة إلى: {target.title}")
    logger.info(f"📊 الحد الأقصى: {MAX_MEMBERS_TO_ADD}")

    start_time = datetime.now()

    async for member in client.iter_participants(source):
        if added >= MAX_MEMBERS_TO_ADD:
            break

        if member.id in processed_users:
            continue

        try:
            await client(InviteToChannelRequest(
                channel=target,
                users=[member]
            ))
            added += 1
            processed_users.add(member.id)
            export_member(member)

            if added % 10 == 0:
                elapsed = (datetime.now() - start_time).total_seconds()
                speed = added / (elapsed / 60) if elapsed > 0 else 0
                logger.info(
                    f"✅ {added}/{MAX_MEMBERS_TO_ADD} | "
                    f"السرعة: {speed:.1f} عضو/دقيقة"
                )
                save_progress()

        except errors.UserAlreadyParticipantError:
            skipped += 1
            processed_users.add(member.id)
        except errors.RightForbiddenError:
            skipped += 1
            processed_users.add(member.id)
        except errors.UserIdInvalidError:
            skipped += 1
            processed_users.add(member.id)
        except errors.FloodWaitError as e:
            logger.warning(f"⏳ انتظار {e.seconds} ثانية...")
            await asyncio.sleep(e.seconds)
        except errors.PeerFloodError:
            logger.warning("🚫 PeerFlood! انتظار 300 ثانية...")
            await asyncio.sleep(300)
        except Exception as e:
            failed += 1

        await asyncio.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    elapsed = datetime.now() - start_time
    logger.info(f"""
╔══════════════════════════════════════════════╗
║              📊 التقرير النهائي              ║
╠══════════════════════════════════════════════╣
║  ✅ تمت الإضافة: {added}
║  ⏭️  تم تجاهل: {skipped}
║  ❌ فشل: {failed}
║  ⏱️  الوقت: {str(elapsed).split('.')[0]}
╚══════════════════════════════════════════════╝
""")
    save_progress()
    await client.disconnect()

# ══════════════════════════════════════════════════════════════
# 🔄 الحلقة الرئيسية
# ══════════════════════════════════════════════════════════════
async def main():
    print("🤖 سكربت سحب أعضاء تيليجرام")
    print(f"📥 السحب من: {SOURCE_GROUP}")
    print(f"🎯 الإضافة إلى: {TARGET_GROUP}")
    print(f"📊 الحد الأقصى: {MAX_MEMBERS_TO_ADD} عضو")

    load_progress()

    asyncio.create_task(keep_alive())

    while True:
        if added >= MAX_MEMBERS_TO_ADD:
            logger.info("🎯 وصلنا الحد الأقصى! توقف السكربت")
            break
        try:
            await run_scraper()
        except Exception as e:
            logger.error(f"❌ خطأ: {e}")
        if added >= MAX_MEMBERS_TO_ADD:
            break
        logger.info("😴 انتظار 30 دقيقة...")
        await asyncio.sleep(1800)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⛔ تم الإيقاف")
        save_progress()
