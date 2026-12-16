"""
🤖 لوحة تحكم تيليجرام الشاملة
أزرار تفاعلية + سحب أعضاء
"""

import asyncio
import json
import os
import random
import logging
from datetime import datetime
from telethon import TelegramClient, events, Button, errors
from telethon.tl.functions.channels import InviteToChannelRequest

# ══════════════════════════════════════════════════════════════
# ⚙️ الإعدادات
# ══════════════════════════════════════════════════════════════
API_ID = int(os.environ['API_ID'])
API_HASH = os.environ['API_HASH']
PHONE = os.environ['PHONE']
BOT_TOKEN = os.environ['BOT_TOKEN']
ADMIN_ID = int(os.environ['ADMIN_ID'])

CONFIG_FILE = 'bot_config.json'
SESSION_FILE = 'telegram_session'

# ══════════════════════════════════════════════════════════════
# 📝 نظام التسجيل
# ══════════════════════════════════════════════════════════════
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════
# 🌐 المتغيرات العامة
# ══════════════════════════════════════════════════════════════
client = None
bot_client = None
is_running = False
added = 0
skipped = 0
failed = 0
processed_users = set()

# ══════════════════════════════════════════════════════════════
# ⚙️ الإعدادات الافتراضية
# ══════════════════════════════════════════════════════════════
default_config = {
    'target_group': '',
    'source_groups': [],
    'max_members': 5000,
    'min_delay': 5,
    'max_delay': 15,
    'is_running': False,
}

config = default_config.copy()

# ══════════════════════════════════════════════════════════════
# 💾 حفظ وتحميل الإعدادات
# ══════════════════════════════════════════════════════════════
def save_config():
    config['is_running'] = is_running
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

def load_config():
    global config, added, skipped, failed, processed_users
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                saved = json.load(f)
            config.update(saved)
            added = config.get('added', 0)
            skipped = config.get('skipped', 0)
            failed = config.get('failed', 0)
            processed_users = set(config.get('processed_users', []))
            is_running = config.get('is_running', False)
            logger.info(f"📂 تم تحميل الإعدادات - {added} عضو")
        except Exception as e:
            logger.warning(f"⚠️ ملف الإعدادات تالف: {e}")

def save_stats():
    config['added'] = added
    config['skipped'] = skipped
    config['failed'] = failed
    config['processed_users'] = list(processed_users)
    save_config()

# ══════════════════════════════════════════════════════════════
# 🔘 أزرار لوحة التحكم
# ══════════════════════════════════════════════════════════════
def main_menu():
    status = "🟢 يعمل" if is_running else "🔴 متوقف"
    return [
        [
            Button.inline("📊 الإحصائيات", b"stats"),
            Button.inline("⚙️ الإعدادات", b"settings"),
        ],
        [
            Button.inline("▶️ تشغيل", b"start_bot"),
            Button.inline("⏸️ إيقاف", b"stop_bot"),
        ],
        [
            Button.inline("🔄 تغيير السرعة", b"speed"),
            Button.inline("📋 المجموعات", b"groups"),
        ],
        [
            Button.inline("🔢 تغيير الحد", b"set_limit"),
            Button.inline("🗑️ إعادة تعيين", b"reset"),
        ],
    ]

def settings_menu():
    return [
        [
            Button.inline("🎯 المجموعة الهدف", b"set_target"),
            Button.inline("➕ إضافة مصدر", b"add_source_btn"),
        ],
        [
            Button.inline("🔢 الحد الأقصى", b"set_max"),
            Button.inline("⏱️ التأخير", b"set_delay"),
        ],
        [
            Button.inline("🔙 رجوع", b"back"),
        ],
    ]

def groups_menu():
    buttons = []
    for g in config.get('source_groups', []):
        buttons.append([Button.inline(f"❌ حذف {g}", f"del_source_{g}".encode())])
    buttons.append([Button.inline("➕ إضافة مصدر", b"add_source_btn")])
    buttons.append([Button.inline("🔙 رجوع", b"back")])
    return buttons

def speed_menu():
    return [
        [
            Button.inline("🐢 بطيء (15-30 ثانية)", b"speed_slow"),
        ],
        [
            Button.inline("⚡ عادي (5-15 ثانية)", b"speed_normal"),
        ],
        [
            Button.inline("🚀 سريع (2-5 ثوانٍ)", b"speed_fast"),
        ],
        [
            Button.inline("🔙 رجوع", b"back"),
        ],
    ]

# ══════════════════════════════════════════════════════════════
# 📊 تقرير الإحصائيات
# ══════════════════════════════════════════════════════════════
def get_stats_text():
    status = "🟢 يعمل" if is_running else "🔴 متوقف"
    sources = '\n'.join([f"  • {g}" for g in config.get('source_groups', [])]) or "  • غير محدد"
    return f"""
╔══════════════════════════════════════════╗
║        📊 إحصائيات السكربت              ║
╠══════════════════════════════════════════╣
║  الحالة: {status}
║  ✅ تمت الإضافة: {added}
║  ⏭️  تم تجاهل: {skipped}
║  ❌ فشل: {failed}
║  🎯 الهدف: {config.get('target_group', 'غير محدد')}
║  📊 الحد الأقصى: {config.get('max_members', 5000)}
║  📥 المصادر:
{sources}
╚══════════════════════════════════════════╝
"""

# ══════════════════════════════════════════════════════════════
# 🚀 محرك السحب
# ══════════════════════════════════════════════════════════════
async def run_scraper():
    global added, skipped, failed, is_running

    is_running = True
    config['is_running'] = True
    save_config()

    target_id = config.get('target_group', '')
    source_groups = config.get('source_groups', [])
    max_members = config.get('max_members', 5000)
    min_delay = config.get('min_delay', 5)
    max_delay = config.get('max_delay', 15)

    if not target_id:
        logger.error("❌ لم تحدد المجموعة الهدف!")
        is_running = False
        return

    if not source_groups:
        logger.error("❌ لم تحدد مصادر السحب!")
        is_running = False
        return

    try:
        target = await client.get_entity(target_id)
        logger.info(f"🎯 الهدف: {target.title}")
    except Exception as e:
        logger.error(f"❌ خطأ في المجموعة الهدف: {e}")
        is_running = False
        return

    for source_id in source_groups:
        if added >= max_members:
            break

        try:
            source = await client.get_entity(source_id)
            logger.info(f"📥 السحب من: {source.title}")
        except Exception as e:
            logger.error(f"❌ خطأ في المجموعة المصدر: {e}")
            continue

        async for member in client.iter_participants(source):
            if added >= max_members:
                break
            if not is_running:
                logger.info("⏸️ تم الإيقاف")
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

                if added % 10 == 0:
                    logger.info(f"✅ {added}/{max_members}")
                    save_stats()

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

            await asyncio.sleep(random.uniform(min_delay, max_delay))

        save_stats()

    is_running = False
    config['is_running'] = False
    save_stats()
    logger.info(f"🎉 اكتمل! تمت إضافة {added} عضو")

# ══════════════════════════════════════════════════════════════
# 🤖 أوامر البوت النصية
# ══════════════════════════════════════════════════════════════
@events.register(events.NewMessage(pattern='/start'))
async def cmd_start(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply(
        "🎛️ لوحة التحكم\n\nاختر من الأزرار:",
        buttons=main_menu()
    )

@events.register(events.NewMessage(pattern='/help'))
async def cmd_help(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply(
        """📋 الأوامر:
/start - لوحة التحكم
/stats - الإحصائيات
/add_source اسم - إضافة مصدر
/set_target اسم - المجموعة الهدف
/set_max رقم - الحد الأقصى
/start_bot - تشغيل
/stop_bot - إيقاف""",
        buttons=main_menu()
    )

@events.register(events.NewMessage(pattern=r'/add_source\s+(.+)'))
async def cmd_add_source(event):
    global config
    if event.sender_id != ADMIN_ID:
        return
    source = event.pattern_match.group(1).strip()
    if source not in config['source_groups']:
        config['source_groups'].append(source)
        save_config()
        await event.reply(f"✅ تمت إضافة: {source}", buttons=main_menu())
    else:
        await event.reply(f"⚠️ موجودة بالفعل", buttons=main_menu())

@events.register(events.NewMessage(pattern=r'/set_target\s+(.+)'))
async def cmd_set_target(event):
    global config
    if event.sender_id != ADMIN_ID:
        return
    config['target_group'] = event.pattern_match.group(1).strip()
    save_config()
    await event.reply(f"✅ الهدف: {config['target_group']}", buttons=main_menu())

@events.register(events.NewMessage(pattern=r'/set_max\s+(\d+)'))
async def cmd_set_max(event):
    global config
    if event.sender_id != ADMIN_ID:
        return
    config['max_members'] = int(event.pattern_match.group(1))
    save_config()
    await event.reply(f"✅ الحد: {config['max_members']}", buttons=main_menu())

@events.register(events.NewMessage(pattern='/stats'))
async def cmd_stats(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply(get_stats_text(), buttons=main_menu())

@events.register(events.NewMessage(pattern='/start_bot'))
async def cmd_start_bot(event):
    if event.sender_id != ADMIN_ID:
        return
    if is_running:
        await event.reply("⚠️ يعمل بالفعل!", buttons=main_menu())
        return
    await event.reply("🚀 بدأ السحب...", buttons=main_menu())
    asyncio.create_task(run_scraper())

@events.register(events.NewMessage(pattern='/stop_bot'))
async def cmd_stop_bot(event):
    global is_running
    if event.sender_id != ADMIN_ID:
        return
    is_running = False
    config['is_running'] = False
    save_stats()
    await event.reply("⏸️ تم الإيقاف", buttons=main_menu())

# ══════════════════════════════════════════════════════════════
# 🔘 معالج الأزرار
# ══════════════════════════════════════════════════════════════
@events.register(events.CallbackQuery)
async def handle_button(event):
    global added, skipped, failed, is_running, config

    if event.sender_id != ADMIN_ID:
        return

    data = event.data.decode('utf-8')

    if data == 'back':
        await event.edit("🎛️ لوحة التحكم:", buttons=main_menu())

    elif data == 'stats':
        await event.edit(get_stats_text(), buttons=main_menu())

    elif data == 'settings':
        await event.edit("⚙️ الإعدادات:", buttons=settings_menu())

    elif data == 'start_bot':
        if is_running:
            await event.answer("⚠️ يعمل بالفعل!", alert=True)
        else:
            await event.answer("🚀 بدأ السحب!", alert=True)
            asyncio.create_task(run_scraper())

    elif data == 'stop_bot':
        is_running = False
        config['is_running'] = False
        save_stats()
        await event.answer("⏸️ تم الإيقاف", alert=True)

    elif data == 'speed':
        await event.edit("🔄 اختر السرعة:", buttons=speed_menu())

    elif data == 'speed_slow':
        config['min_delay'] = 15
        config['max_delay'] = 30
        save_config()
        await event.answer("🐢 بطيء (15-30 ثانية)", alert=True)

    elif data == 'speed_normal':
        config['min_delay'] = 5
        config['max_delay'] = 15
        save_config()
        await event.answer("⚡ عادي (5-15 ثانية)", alert=True)

    elif data == 'speed_fast':
        config['min_delay'] = 2
        config['max_delay'] = 5
        save_config()
        await event.answer("🚀 سريع (2-5 ثوانٍ)", alert=True)

    elif data == 'groups':
        await event.edit("📋 المجموعات:", buttons=groups_menu())

    elif data == 'add_source_btn':
        await event.answer("📝 أرسل: /add_source اسم_المجموعة", alert=True)

    elif data == 'set_target':
        await event.answer("📝 أرسل: /set_target اسم_المجموعة", alert=True)

    elif data == 'set_max':
        await event.answer("📝 أرسل: /set_max رقم", alert=True)

    elif data == 'set_delay':
        await event.edit("⏱️ اختر السرعة:", buttons=speed_menu())

    elif data == 'set_limit':
        await event.answer("📝 أرسل: /set_max رقم", alert=True)

    elif data == 'reset':
        added = 0
        skipped = 0
        failed = 0
        processed_users.clear()
        is_running = False
        config['is_running'] = False
        save_config()
        await event.answer("🗑️ تم إعادة التعيين", alert=True)

    elif data.startswith('del_source_'):
        source = data.replace('del_source_', '')
        if source in config['source_groups']:
            config['source_groups'].remove(source)
            save_config()
        await event.edit("📋 المجموعات:", buttons=groups_menu())

# ══════════════════════════════════════════════════════════════
# 🚀 التشغيل
# ══════════════════════════════════════════════════════════════
async def main():
    global client, bot_client

    load_config()

    # ✅ عميل الحساب العادي (للسحب)
    client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
    await client.connect()

    if not await client.is_user_authorized():
        logger.error("❌ الجلسة غير صالحة!")
        logger.error("📁 تأكد من رفع telegram_session.session")
        return

    me = await client.get_me()
    logger.info(f"👤 الحساب: {me.first_name}")

    # ✅ عميل البوت (لوحة التحكم)
    bot_client = TelegramClient('bot_session', API_ID, API_HASH)
    await bot_client.start(bot_token=BOT_TOKEN)

    bot_client.add_event_handler(cmd_start)
    bot_client.add_event_handler(cmd_help)
    bot_client.add_event_handler(cmd_add_source)
    bot_client.add_event_handler(cmd_set_target)
    bot_client.add_event_handler(cmd_set_max)
    bot_client.add_event_handler(cmd_stats)
    bot_client.add_event_handler(cmd_start_bot)
    bot_client.add_event_handler(cmd_stop_bot)
    bot_client.add_event_handler(handle_button)

    bot_me = await bot_client.get_me()
    logger.info(f"🤖 البوت: @{bot_me.username}")
    logger.info("✅ البوت يعمل! أرسل /start لنفسك")

    await bot_client.run_until_disconnected()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⛔ تم الإيقاف")
        save_stats()
