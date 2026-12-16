"""
🤖 لوحة تحكم تيليجرام الشاملة
أزرار تفاعلية + شرح نصي + سحب أعضاء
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
    'added': 0,
    'skipped': 0,
    'failed': 0,
    'processed_users': [],
}

config = default_config.copy()

# ══════════════════════════════════════════════════════════════
# 💾 حفظ وتحميل الإعدادات
# ══════════════════════════════════════════════════════════════
def save_config():
    try:
        config['is_running'] = is_running
        config['added'] = added
        config['skipped'] = skipped
        config['failed'] = failed
        config['processed_users'] = list(processed_users)
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"❌ خطأ في الحفظ: {e}")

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
            logger.info(f"📂 تم تحميل الإعدادات")
        except Exception as e:
            logger.warning(f"⚠️ ملف الإعدادات تالف: {e}")
    else:
        logger.info("📂 لا يوجد إعدادات سابقة")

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
    status = "🟢 يعمل" if config.get('is_running') else "🔴 متوقف"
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
            Button.inline("🔄 السرعة", b"speed"),
            Button.inline("📋 المجموعات", b"groups"),
        ],
        [
            Button.inline("🔢 تغيير الحد", b"set_limit"),
            Button.inline("🗑️ إعادة تعيين", b"reset"),
        ],
        [
            Button.inline("❓ المساعدة", b"help_btn"),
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
        safe_name = g[:20]
        buttons.append([Button.inline(f"❌ حذف {safe_name}", f"del_source_{g}".encode())])
    buttons.append([Button.inline("➕ إضافة مصدر", b"add_source_btn")])
    buttons.append([Button.inline("📋 عرض المصادر", b"list_sources")])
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

def limit_menu():
    return [
        [
            Button.inline("500", b"limit_500"),
            Button.inline("1000", b"limit_1000"),
            Button.inline("5000", b"limit_5000"),
        ],
        [
            Button.inline("🔟 10000", b"limit_10000"),
        ],
        [
            Button.inline("🔙 رجوع", b"back"),
        ],
    ]

# ══════════════════════════════════════════════════════════════
# 📊 تقرير الإحصائيات
# ══════════════════════════════════════════════════════════════
def get_stats_text():
    status = "🟢 يعمل" if config.get('is_running') else "🔴 متوقف"
    sources = '\n'.join([f"  • {g}" for g in config.get('source_groups', [])]) or "  • غير محدد"
    target = config.get('target_group', 'غير محدد')
    max_m = config.get('max_members', 5000)
    return f"""
╔══════════════════════════════════════════╗
║        📊 إحصائيات السكربت              ║
╠══════════════════════════════════════════╣
║  الحالة: {status}
║  ✅ تمت الإضافة: {added}
║  ⏭️  تم تجاهل: {skipped}
║  ❌ فشل: {failed}
║  🎯 الهدف: {target}
║  📊 الحد الأقصى: {max_m}
║  📥 المصادر:
{sources}
╚══════════════════════════════════════════╝
"""

# ══════════════════════════════════════════════════════════════
# ❓ نص المساعدة
# ══════════════════════════════════════════════════════════════
HELP_TEXT = """
╔══════════════════════════════════════════╗
║          ❓ دليل الاستخدام               ║
╠══════════════════════════════════════════╣
║                                          ║
║  📊 الإحصائيات                          ║
║  → عرض عدد الأعضاء المضافين             ║
║  → حالة السكربت الحالية                 ║
║                                          ║
║  ⚙️ الإعدادات                           ║
║  → تحديد المجموعة الهدف                 ║
║  → إضافة مجموعات المصدر                 ║
║  → تغيير الحد الأقصى                    ║
║  → تغيير سرعة الإضافة                   ║
║                                          ║
║  ▶️ تشغيل                               ║
║  → بدء سحب الأعضاء                      ║
║                                          ║
║  ⏸️ إيقاف                               ║
║  → إيقاف السحب مؤقتاً                   ║
║                                          ║
║  🔄 السرعة                              ║
║  → 🐢 بطيء: آمن جداً                   ║
║  → ⚡ عادي: متوازن                      ║
║  → 🚀 سريع: أسرع لكن خطر               ║
║                                          ║
║  📋 المجموعات                            ║
║  → عرض وحذف المصادر                    ║
║  → إضافة مصادر جديدة                    ║
║                                          ║
║  🔢 تغيير الحد                          ║
║  → تحديد عدد الأعضاء                    ║
║                                          ║
║  🗑️ إعادة تعيين                         ║
║  → مسح كل التقدم                       ║
║                                          ║
╠══════════════════════════════════════════╣
║  📝 أوامر نصية:                        ║
║  /start - لوحة التحكم                  ║
║  /stats - الإحصائيات                   ║
║  /add_source اسم - إضافة مصدر          ║
║  /set_target اسم - المجموعة الهدف       ║
║  /set_max رقم - الحد الأقصى             ║
║  /start_bot - تشغيل                     ║
║  /stop_bot - إيقاف                      ║
║  /help - المساعدة                       ║
╚══════════════════════════════════════════╝
"""

# ══════════════════════════════════════════════════════════════
# 🚀 محرك السحب
# ══════════════════════════════════════════════════════════════
async def run_scraper(scraper_client):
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
        target = await scraper_client.get_entity(target_id)
        logger.info(f"🎯 الهدف: {target.title}")
    except Exception as e:
        logger.error(f"❌ خطأ في المجموعة الهدف: {e}")
        is_running = False
        return

    for source_id in source_groups:
        if added >= max_members:
            break

        try:
            source = await scraper_client.get_entity(source_id)
            logger.info(f"📥 السحب من: {source.title}")
        except Exception as e:
            logger.error(f"❌ خطأ في المصدر: {e}")
            continue

        try:
            async for member in scraper_client.iter_participants(source):
                if not is_running:
                    logger.info("⏸️ تم الإيقاف بواسطة المستخدم")
                    break

                if added >= max_members:
                    break

                if member.id in processed_users:
                    continue

                try:
                    await scraper_client(InviteToChannelRequest(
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
                except errors.InviteHashExpiredError:
                    failed += 1
                except Exception as e:
                    failed += 1
                    logger.debug(f"⚠️ خطأ: {type(e).__name__}: {e}")

                await asyncio.sleep(random.uniform(min_delay, max_delay))

        except Exception as e:
            logger.error(f"❌ خطأ في السحب: {e}")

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
        "🎛️ **لوحة التحكم الرئيسية**\n\nاختر من الأزرار أو أرسل /help للمساعدة:",
        buttons=main_menu()
    )

@events.register(events.NewMessage(pattern='/help'))
async def cmd_help(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply(HELP_TEXT, buttons=main_menu())

@events.register(events.NewMessage(pattern=r'/add_source\s+(.+)'))
async def cmd_add_source(event):
    if event.sender_id != ADMIN_ID:
        return
    source = event.pattern_match.group(1).strip()
    if source not in config['source_groups']:
        config['source_groups'].append(source)
        save_config()
        await event.reply(f"✅ تمت إضافة المصدر: {source}", buttons=main_menu())
    else:
        await event.reply(f"⚠️ المصدر موجود بالفعل: {source}", buttons=main_menu())

@events.register(events.NewMessage(pattern=r'/set_target\s+(.+)'))
async def cmd_set_target(event):
    if event.sender_id != ADMIN_ID:
        return
    config['target_group'] = event.pattern_match.group(1).strip()
    save_config()
    await event.reply(f"✅ تم تحديد الهدف: {config['target_group']}", buttons=main_menu())

@events.register(events.NewMessage(pattern=r'/set_max\s+(\d+)'))
async def cmd_set_max(event):
    if event.sender_id != ADMIN_ID:
        return
    config['max_members'] = int(event.pattern_match.group(1))
    save_config()
    await event.reply(f"✅ الحد الأقصى: {config['max_members']}", buttons=main_menu())

@events.register(events.NewMessage(pattern='/stats'))
async def cmd_stats(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply(get_stats_text(), buttons=main_menu())

@events.register(events.NewMessage(pattern='/start_bot'))
async def cmd_start_bot(event):
    if event.sender_id != ADMIN_ID:
        return
    if config.get('is_running'):
        await event.reply("⚠️ السكربت يعمل بالفعل!", buttons=main_menu())
        return
    if not config.get('target_group'):
        await event.reply("❌ لم تحدد المجموعة الهدف!\nأرسل: /set_target اسم_المجموعة", buttons=main_menu())
        return
    if not config.get('source_groups'):
        await event.reply("❌ لم تحدد مصادر السحب!\nأرسل: /add_source اسم_المجموعة", buttons=main_menu())
        return
    await event.reply("🚀 بدأ السحب...", buttons=main_menu())
    asyncio.create_task(run_scraper(client))

@events.register(events.NewMessage(pattern='/stop_bot'))
async def cmd_stop_bot(event):
    if event.sender_id != ADMIN_ID:
        return
    global is_running
    is_running = False
    config['is_running'] = False
    save_stats()
    await event.reply("⏸️ تم الإيقاف", buttons=main_menu())

# ══════════════════════════════════════════════════════════════
# 🔘 معالج الأزرار
# ══════════════════════════════════════════════════════════════
@events.register(events.CallbackQuery)
async def handle_button(event):
    if event.sender_id != ADMIN_ID:
        return

    data = event.data.decode('utf-8')

    try:
        if data == 'back':
            await event.edit(
                "🎛️ **لوحة التحكم الرئيسية**\n\nاختر من الأزرار:",
                buttons=main_menu()
            )

        elif data == 'stats':
            await event.edit(
                get_stats_text(),
                buttons=[
                    [Button.inline("🔄 تحديث", b"stats")],
                    [Button.inline("🔙 رجوع", b"back")],
                ]
            )

        elif data == 'settings':
            await event.edit(
                "⚙️ **الإعدادات**\n\nاختر ما تريد تعديله:",
                buttons=settings_menu()
            )

        elif data == 'start_bot':
            if config.get('is_running'):
                await event.answer("⚠️ يعمل بالفعل!", alert=True)
            elif not config.get('target_group'):
                await event.answer("❌ حدد المجموعة الهدف أولاً!", alert=True)
            elif not config.get('source_groups'):
                await event.answer("❌ أضف مصدر السحب أولاً!", alert=True)
            else:
                await event.answer("🚀 بدأ السحب!", alert=True)
                asyncio.create_task(run_scraper(client))

        elif data == 'stop_bot':
            global is_running
            is_running = False
            config['is_running'] = False
            save_stats()
            await event.answer("⏸️ تم الإيقاف", alert=True)

        elif data == 'speed':
            await event.edit(
                "🔄 **اختر سرعة الإضافة**\n\n"
                "🐢 بطيء: آمن جداً - لا حظر\n"
                "⚡ عادي: متوازن - أحياناً حظر\n"
                "🚀 سريع: أسرع - خطر الحظر",
                buttons=speed_menu()
            )

        elif data == 'speed_slow':
            config['min_delay'] = 15
            config['max_delay'] = 30
            save_config()
            await event.answer("🐢 تم تغيير السرعة إلى: بطيء (15-30 ثانية)", alert=True)

        elif data == 'speed_normal':
            config['min_delay'] = 5
            config['max_delay'] = 15
            save_config()
            await event.answer("⚡ تم تغيير السرعة إلى: عادي (5-15 ثانية)", alert=True)

        elif data == 'speed_fast':
            config['min_delay'] = 2
            config['max_delay'] = 5
            save_config()
            await event.answer("🚀 تم تغيير السرعة إلى: سريع (2-5 ثوانٍ)", alert=True)

        elif data == 'groups':
            sources = config.get('source_groups', [])
            sources_text = '\n'.join([f"  • {g}" for g in sources]) if sources else "  • لا توجد مصادر"
            await event.edit(
                f"📋 **مجموعات المصدر**\n\n{sources_text}\n\nلإضافة مصدر أرسل:\n/add_source اسم_المجموعة",
                buttons=groups_menu()
            )

        elif data == 'list_sources':
            sources = config.get('source_groups', [])
            sources_text = '\n'.join([f"  • {g}" for g in sources]) if sources else "  • لا توجد مصادر"
            await event.edit(
                f"📋 **قائمة المصادر**\n\n{sources_text}",
                buttons=groups_menu()
            )

        elif data == 'add_source_btn':
            await event.answer(
                "📝 أرسل: /add_source اسم_المجموعة\nمثال: /add_source Binance0970",
                alert=True
            )

        elif data == 'set_target':
            await event.answer(
                "📝 أرسل: /set_target اسم_المجموعة\nمثال: /set_target lli4lh",
                alert=True
            )

        elif data == 'set_max':
            await event.edit(
                "🔢 **اختر الحد الأقصى**\n\nكم عدد الأعضاء الذين تريد إضافتهم؟",
                buttons=limit_menu()
            )

        elif data == 'set_delay':
            await event.edit(
                "⏱️ **اختر سرعة الإضافة**\n\nالتأخير بين كل إضافة والأخرى:",
                buttons=speed_menu()
            )

        elif data == 'set_limit':
            await event.edit(
                "🔢 **اختر الحد الأقصى**\n\nكم عدد الأعضاء الذين تريد إضافتهم؟",
                buttons=limit_menu()
            )

        elif data == 'limit_500':
            config['max_members'] = 500
            save_config()
            await event.answer("✅ الحد الأقصى: 500 عضو", alert=True)

        elif data == 'limit_1000':
            config['max_members'] = 1000
            save_config()
            await event.answer("✅ الحد الأقصى: 1000 عضو", alert=True)

        elif data == 'limit_5000':
            config['max_members'] = 5000
            save_config()
            await event.answer("✅ الحد الأقصى: 5000 عضو", alert=True)

        elif data == 'limit_10000':
            config['max_members'] = 10000
            save_config()
            await event.answer("✅ الحد الأقصى: 10000 عضو", alert=True)

        elif data == 'reset':
            global added, skipped, failed
            added = 0
            skipped = 0
            failed = 0
            processed_users.clear()
            is_running = False
            config['is_running'] = False
            save_config()
            await event.answer("🗑️ تم إعادة تعيين كل التقدم", alert=True)

        elif data == 'help_btn':
            await event.edit(HELP_TEXT, buttons=main_menu())

        elif data.startswith('del_source_'):
            source = data.replace('del_source_', '')
            if source in config['source_groups']:
                config['source_groups'].remove(source)
                save_config()
                await event.answer(f"✅ تم حذف: {source}", alert=True)
            sources = config.get('source_groups', [])
            sources_text = '\n'.join([f"  • {g}" for g in sources]) if sources else "  • لا توجد مصادر"
            await event.edit(
                f"📋 **مجموعات المصدر**\n\n{sources_text}\n\nلإضافة مصدر أرسل:\n/add_source اسم_المجموعة",
                buttons=groups_menu()
            )

    except errors.MessageNotModifiedError:
        await event.answer("ℹ️ لا تغيير", alert=True)
    except errors.MessageIdInvalidError:
        await event.answer("⚠️ الرسالة قديمة", alert=True)
    except Exception as e:
        logger.error(f"❌ خطأ في الزر: {type(e).__name__}: {e}")

# ══════════════════════════════════════════════════════════════
# 🚀 التشغيل
# ══════════════════════════════════════════════════════════════
async def main():
    global client, bot_client

    load_config()

    client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
    await client.connect()

    if not await client.is_user_authorized():
        logger.error("❌ الجلسة غير صالحة!")
        logger.error("📁 تأكد من رفع ملف telegram_session.session")
        return

    me = await client.get_me()
    logger.info(f"👤 الحساب: {me.first_name}")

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
    logger.info("✅ بوت يعمل! أرسل /start لنفسك")

    await bot_client.run_until_disconnected()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⛔ تم الإيقاف")
        save_stats()
