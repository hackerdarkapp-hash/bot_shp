"""
🚀 سكرابر تيليجرام - النسخة النهائية المكتملة
"""

import asyncio
import json
import os
import sys
import random
import signal
import logging
import time
from pathlib import Path
from typing import Optional

from telethon import TelegramClient, events, Button, errors
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.types import (User, InputPeerUser, ChannelParticipantsSearch,
                               ChannelParticipantsBots, ChannelParticipantsRecent,
                               ChannelParticipantsAdmins, ChannelParticipantsKicked)

# ══════════════════════════════════════════════════════════════
# ⚙️ الإعدادات
# ══════════════════════════════════════════════════════════════
def get_env(key: str, cast=str, default=None) -> Optional[any]:
    val = os.environ.get(key, default)
    if val is None and cast is not str:
        raise EnvironmentError(f"❌ Missing env: {key}")
    try:
        return cast(val) if val is not None else None
    except (ValueError, TypeError):
        raise EnvironmentError(f"❌ Invalid value for {key}: {val}")

API_ID = get_env('API_ID', int)
API_HASH = get_env('API_HASH')
PHONE = get_env('PHONE')
BOT_TOKEN = get_env('BOT_TOKEN')
ADMIN_ID = get_env('ADMIN_ID', int)

CONFIG_FILE = Path('bot_config.json')
SESSION_FILE = 'session_user'
BOT_SESSION = 'session_bot'

# ══════════════════════════════════════════════════════════════
# 📝 Logging
# ══════════════════════════════════════════════════════════════
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s │ %(message)s',
    datefmt='%H:%M:%S',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('scraper.log', encoding='utf-8'),
    ]
)
log = logging.getLogger('SCRAPER')

# ══════════════════════════════════════════════════════════════
# 🌐 الحالة العامة
# ══════════════════════════════════════════════════════════════
user_client: TelegramClient = None
bot: TelegramClient = None
running = False
shutdown_event: Optional[asyncio.Event] = None

stats = {
    'added': 0,
    'skipped': 0,
    'failed': 0,
    'banned': 0,
    'flood_waits': 0,
}

processed_ids: set = set()

DEFAULT_CFG = {
    'target': '',
    'sources': [],
    'max_members': 10000,
    'delay_min': 1.5,
    'delay_max': 4.0,
    'batch_size': 15,
    'skip_bots': True,
    'auto_retry': True,
}

cfg = dict(DEFAULT_CFG)


# ══════════════════════════════════════════════════════════════
# 💾 حفظ/تحميل
# ══════════════════════════════════════════════════════════════
def save():
    cfg['stats'] = dict(stats)
    cfg['processed_ids'] = list(processed_ids)[:50000]
    tmp = CONFIG_FILE.with_suffix('.tmp')
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False)
        tmp.replace(CONFIG_FILE)
    except Exception as e:
        log.error(f"Save error: {e}")


def load():
    global cfg, stats, processed_ids
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for k in DEFAULT_CFG:
                if k in data:
                    cfg[k] = data[k]
            if 'stats' in data:
                stats.update(data['stats'])
            if 'processed_ids' in data:
                processed_ids = set(data['processed_ids'])
            log.info(f"📂 Loaded | added={stats['added']} processed={len(processed_ids)}")
        except Exception as e:
            log.warning(f"Config corrupt: {e}")


def reset_stats():
    global stats, processed_ids
    stats = {'added': 0, 'skipped': 0, 'failed': 0, 'banned': 0, 'flood_waits': 0}
    processed_ids = set()
    save()


# ══════════════════════════════════════════════════════════════
# 📊 واجهة الأزرار
# ══════════════════════════════════════════════════════════════
def kb_main():
    return [
        [Button.inline("▶️ تشغيل", b"go"), Button.inline("⏸ إيقاف", b"stop")],
        [Button.inline("📊 إحصائيات", b"st"), Button.inline("⚙️ إعدادات", b"cfg")],
        [Button.inline("📋 المصادر", b"src"), Button.inline("🔄 سرعة", b"spd")],
        [Button.inline("🗑 تصفير", b"rst"), Button.inline("❓ مساعدة", b"hlp")],
    ]


def kb_settings():
    return [
        [Button.inline("🎯 الهدف", b"tgt"), Button.inline("➕ مصدر", b"addsrc")],
        [Button.inline("🔢 حد أقصى", b"mx"), Button.inline("⚡ سرعة", b"spd")],
        [Button.inline("🔙 رجوع، b"bk")],
    ]


def kb_speed():
    opts = [
        ("🚀 فائق (0.5-1.5s)", 0.5, 1.5, b"s1"),
        ("🚀 سريع (1.5-4s)", 1.5, 4.0, b"s2"),
        ("⚡ متوسط (3-7s)", 3.0, 7.0, b"s3"),
        ("🐢 آمن (8-15s)", 8.0, 15.0, b"s4"),
    ]
    btns = []
    for label, mn, mx, cb in opts:
        mark = " ✅" if cfg['delay_min'] == mn else ""
        btns.append([Button.inline(label + mark, cb)])
    btns.append([Button.inline("🔙 رجوع، b"bk")])
    return btns


def kb_sources():
    btns = []
    for i, src in enumerate(cfg['sources']):
        btns.append([Button.inline(f"❌ {src[:30]}", f"d{i}".encode())])
    btns.append([Button.inline("➕ إضافة، b"addsrc")])
    btns.append([Button.inline("🔙 رجوع، b"bk")])
    return btns


def stats_text():
    pct = min(100, stats['added'] / cfg['max_members'] * 100) if cfg['max_members'] else 0
    src_list = "\n".join(f"  • {s}" for s in cfg['sources']) or "  • لا شيء"
    return (
        f"📊 **الإحصائيات**\n\n"
        f"الحالة: {'🟢 يعمل' if running else '🔴 متوقف'}\n"
        f"✅ مضاف: {stats['added']:,}\n"
        f"⏭ تجاهل: {stats['skipped']:,}\n"
        f"❌ فشل: {stats['failed']:,}\n"
        f"🚫 محظور: {stats['banned']:,}\n"
        f"⏳ Flood: {stats['flood_waits']}\n"
        f"📈 {pct:.1f}% من {cfg['max_members']:,}\n"
        f"👥 مسجّل: {len(processed_ids):,}\n\n"
        f"🎯 الهدف: {cfg['target'] or '—'}\n"
        f"📥 المصادر:\n{src_list}\n"
        f"⏱ التأخير: {cfg['delay_min']}-{cfg['delay_max']}s\n"
        f"📦 الدفعة: {cfg['batch_size']}"
    )


HELP = """❓ **الدليل السريع**

**الأوامر:**
• `/start` — لوحة التحكم
• `/go` — تشغيل
• `/stop` — إيقاف
• `/addsrc اسم` — إضافة مصدر
• `/target اسم` — تحديد الهدف
• `/max رقم` — حد أقصى
• `/stats` — إحصائيات
• `/reset` — تصفير

**نصائح للسرعة:**
🚀 فائق: أسرع بس خطر حظر أعلى
🚀 سريع: متوازن - ممتاز
⚡ متوسط: آمن مع سرعة جيدة
🐢 آمن: للحسابات الجديدة
"""


# ══════════════════════════════════════════════════════════════
# 🔍 دوال التحقق والفحص
# ══════════════════════════════════════════════════════════════
async def count_real(target):
    """يجيب العدد الفعلي في الهدف"""
    try:
        full = await user_client.get_participants(target, limit=10000)
        return len(full)
    except Exception as e:
        log.warning(f"Count err: {e}")
        return -1


async def verify_progress():
    """يرسل تقرير التحقق"""
    try:
        target = await user_client.get_entity(cfg['target'])
        actual = await count_real(target)
        fake = stats['added']
        diff = fake - actual
        await notify(
            f"🔍 **تقرير التحقق:**\n\n"
            f"📊 السكربت قال: {fake}\n"
            f"👥 الفعلي في الهدف: {actual}\n"
            f"❌ الفرق: {diff} (مكررين أو فشلوا صامتاً)"
        )
    except Exception as e:
        log.warning(f"Verify err: {e}")


# ══════════════════════════════════════════════════════════════
# 🚀 المحرك الرئيسي
# ══════════════════════════════════════════════════════════════
async def scraper_engine():
    global running

    running = True
    save()
    await notify("🚀 بدأ السحب")

    target_str = cfg['target']
    sources = cfg['sources'][:]
    max_mem = cfg['max_members']
    batch_sz = cfg['batch_size']

    if not target_str or not sources:
        running = False
        await notify("❌ حدد الهدف والمصادر أولاً")
        return

    try:
        target = await user_client.get_entity(target_str)
        log.info(f"🎯 Target: {getattr(target, 'title', target_str)}")
    except Exception as e:
        running = False
        await notify(f"❌ هدف غير صالح: {e}")
        return

    consecutive_floods = 0
    last_save_time = time.time()
    last_verify = time.time()

    for src_idx, src_str in enumerate(sources):
        if not running:
            break
        if stats['added'] >= max_mem:
            break

        try:
            source = await user_client.get_entity(src_str)
            source_title = getattr(source, 'title', src_str)
            log.info(f"📥 [{src_idx+1}/{len(sources)}] {source_title}")
        except Exception as e:
            log.warning(f"⚠️ Source '{src_str}' failed: {e}")
            continue

        batch = []
        members_scanned = 0

        try:
            async for member in user_client.iter_participants(
                source,
                aggressive=False,
                limit=5000
            ):
                if not running:
                    break
                if stats['added'] >= max_mem:
                    break

                members_scanned += 1

                if member.id in processed_ids:
                    continue
                if cfg['skip_bots'] and member.bot:
                    processed_ids.add(member.id)
                    continue
                if getattr(member, 'deleted', False):
                    continue

                batch.append(member)

                if len(batch) >= batch_sz:
                    ok = await do_invite(target, batch)
                    if ok == 'flood':
                        consecutive_floods += 1
                        wait = 30 + (consecutive_floods * 15)
                        log.warning(f"⏳ Flood! waiting {wait}s")
                        stats['flood_waits'] += 1
                        await asyncio.sleep(wait)
                        if consecutive_floods >= 5:
                            log.warning("🔄 Cooldown - resting 120s")
                            await asyncio.sleep(120)
                            consecutive_floods = 0
                    else:
                        consecutive_floods = 0

                    for m in batch:
                        processed_ids.add(m.id)
                    batch = []

                    now = time.time()
                    if now - last_save_time >= 60:
                        last_save_time = now
                        save()
                        await notify_progress()

                    if now - last_verify >= 300:
                        last_verify = now
                        await verify_progress()

                    await asyncio.sleep(random.uniform(cfg['delay_min'], cfg['delay_max']))

            # آخر دفعة
            if batch and running:
                ok = await do_invite(target, batch)
                for m in batch:
                    processed_ids.add(m.id)

            log.info(f"✅ Finished source: scanned={members_scanned}")

        except errors.FloodWaitError as e:
            log.warning(f"⏳ FloodWait: {e.seconds}s")
            await asyncio.sleep(e.seconds + 5)
        except Exception as e:
            log.error(f"❌ Source error: {type(e).__name__}: {e}")

        save()

    running = False
    save()
    await notify(
        f"🏁 انتهى!\n"
        f"✅ {stats['added']:,} | ⏭ {stats['skipped']:,} | ❌ {stats['failed']:,}"
    )


async def do_invite(target, members):
    """إرجاع 'ok' أو 'flood'"""
    global stats

    for attempt in range(3):
        try:
            await user_client(InviteToChannelRequest(channel=target, users=members))
            stats['added'] += len(members)
            return 'ok'

        except errors.FloodWaitError as e:
            await asyncio.sleep(e.seconds + 2)
            continue

        except errors.UserAlreadyParticipantError:
            for m in members:
                try:
                    await user_client(InviteToChannelRequest(channel=target, users=[m]))
                    stats['added'] += 1
                except errors.UserAlreadyParticipantError:
                    stats['skipped'] += 1
                except errors.UserPrivacyRestrictionError:
                    stats['skipped'] += 1
                except errors.FloodWaitError as e:
                    await asyncio.sleep(e.seconds + 2)
                    stats['skipped'] += 1
                except Exception:
                    stats['failed'] += 1
                await asyncio.sleep(0.3)
            return 'ok'

        except errors.PeerFloodError:
            await asyncio.sleep(60)
            return 'flood'

        except errors.UserPrivacyRestrictionError:
            stats['skipped'] += len(members)
            return 'ok'

        except errors.UserBannedInChannelError:
            stats['banned'] += len(members)
            return 'ok'

        except errors.ChannelPrivateError:
            stats['failed'] += len(members)
            return 'ok'

        except Exception as e:
            log.debug(f"Invite err: {type(e).__name__}: {e}")
            await asyncio.sleep(2)

    stats['failed'] += len(members)
    return 'ok'


async def notify(msg):
    try:
        if bot:
            await bot.send_message(ADMIN_ID, msg)
    except Exception:
        pass


async def notify_progress():
    await notify(
        f"📊 {stats['added']:,}/{cfg['max_members']:,} "
        f"| ⏭{stats['skipped']:,} | ❌{stats['failed']:,}"
    )


# ══════════════════════════════════════════════════════════════
# 🤖 أوامر البوت
# ══════════════════════════════════════════════════════════════
@events.register(events.NewMessage(pattern='/start'))
async def h_start(e):
    if e.sender_id != ADMIN_ID:
        return
    await e.reply("🎛️ **لوحة التحكم**", buttons=kb_main())


@events.register(events.NewMessage(pattern='/help'))
async def h_help(e):
    if e.sender_id != ADMIN_ID:
        return
    await e.reply(HELP, buttons=kb_main())


@events.register(events.NewMessage(pattern='/stats'))
async def h_stats(e):
    if e.sender_id != ADMIN_ID:
        return
    await e.reply(stats_text(), buttons=[
        [Button.inline("🔄", b"st")],
        [Button.inline("🔙", b"bk")],
    ])


@events.register(events.NewMessage(pattern='/go'))
async def h_go(e):
    if e.sender_id != ADMIN_ID:
        return
    if running:
        await e.reply("⚠️ يعمل بالفعل", buttons=kb_main())
        return
    if not cfg['target'] or not cfg['sources']:
        await e.reply("❌ حدد الهدف والمصادر", buttons=kb_main())
        return
    if shutdown_event:
        shutdown_event.clear()
    asyncio.create_task(scraper_engine())
    await e.reply("🚀 انطلق!", buttons=kb_main())


@events.register(events.NewMessage(pattern='/stop'))
async def h_stop(e):
    global running
    if e.sender_id != ADMIN_ID:
        return
    running = False
    if shutdown_event:
        shutdown_event.set()
    save()
    await e.reply("⏸ توقف", buttons=kb_main())


@events.register(events.NewMessage(pattern=r'/addsrc\s+(.+)'))
async def h_addsrc(e):
    if e.sender_id != ADMIN_ID:
        return
    name = e.pattern_match.group(1).strip().lstrip('@')
    if name in cfg['sources']:
        await e.reply(f"⚠️ موجود: {name}, buttons=kb_main())
    else:
        cfg['sources'].append(name)
        save()
        await e.reply(f"✅ أُضيف: {name}, buttons=kb_main())


@events.register(events.NewMessage(pattern=r'/target\s+(.+)'))
async def h_target(e):
    if e.sender_id != ADMIN_ID:
        return
    name = e.pattern_match.group(1).strip().lstrip('@')
    cfg['target'] = name
    save()
    await e.reply(f"🎯 الهدف: {name}, buttons=kb_main())


@events.register(events.NewMessage(pattern=r'/max\s+(\d+)'))
async def h_max(e):
    if e.sender_id != ADMIN_ID:
        return
    val = int(e.pmatch.group(1))
    cfg['max_members'] = max(1, min(val, 500000))
    save()
    await e.reply(f"🔢 الحد: {cfg['max_members']:,}, buttons=kb_main())


@events.register(events.NewMessage(pattern='/reset'))
async def h_reset(e):
    global running
    if e.sender_id != ADMIN_ID:
        return
    running = False
    reset_stats()
    await e.reply("🗑 تم التصفير، buttons=kb_main())


# ══════════════════════════════════════════════════════════════
# 🔘 معالج الأزرار
# ══════════════════════════════════════════════════════════════
@events.register(events.CallbackQuery)
async def h_btn(e):
    global running
    if e.sender_id != ADMIN_ID:
        await e.answer("⛔", alert=True)
        return

    d = e.data.decode()

    try:
        if d == 'bk':
            await e.edit("🎛️ **لوحة التحكم**", buttons=kb_main())

        elif d == 'st':
            await e.edit(stats_text(), buttons=[
                [Button.inline("🔄 تحديث، b"st")],
                [Button.inline("🔙 رجوع، b"bk")],
            ])

        elif d == 'cfg':
            await e.edit("⚙️ **الإعدادات**، buttons=kb_settings())

        elif d == 'go':
            if running:
                await e.answer("يعمل، alert=True)
            elif not cfg['target'] or not cfg['sources']:
                await e.answer("❌ ناقص إعدادات، alert=True)
            else:
                if shutdown_event:
                    shutdown_event.clear()
                asyncio.create_task(scraper_engine())
                await e.answer("🚀, alert=True)

        elif d == 'stop':
            running = False
            if shutdown_event:
                shutdown_event.set()
            save()
            await e.answer("⏸, alert=True)

        elif d == 'spd':
            await e.edit("⚡ **السرعة**، buttons=kb_speed())

        elif d == 's1':
            cfg['delay_min'] = 0.5; cfg['delay_max'] = 1.5; save()
            await e.answer("🚀 فائق (0.5-1.5s), alert=True)
        elif d == 's2':
            cfg['delay_min'] = 1.5; cfg['delay_max'] = 4.0; save()
            await e.answer("🚀 سريع (1.5-4s), alert=True)
        elif d == 's3':
            cfg['delay_min'] = 3.0; cfg['delay_max'] = 7.0; save()
            await e.answer("⚡ متوسط (3-7s), alert=True)
        elif d == 's4':
            cfg['delay_min'] = 8.0; cfg['delay_max'] = 15.0; save()
            await e.answer("🐢 آمن (8-15s), alert=True)

        elif d == 'src':
            await e.edit("📋 **المصادر**، buttons=kb_sources())

        elif d.startswith('d') and d[1:].isdigit():
            try:
                idx = int(d[1:])
                if 0 <= idx < len(cfg['sources']):
                    rm = cfg['sources'].pop(idx)
                    save()
                    await e.answer(f"حذف: {rm}, alert=True)
            except (ValueError, IndexError):
                pass
            await e.edit("📋 **المصادر**، buttons=kb_sources())

        elif d == 'addsrc':
            await e.answer("📝 أرسل: /addsrc اسم، alert=True)

        elif d == 'tgt':
            await e.answer(f"🎯 الحالي: {cfg['target'] or '—'}\nأرسل: /target اسم، alert=True)

        elif d == 'mx':
            await e.answer("📝 أرسل: /max رقم، alert=True)

        elif d == 'rst':
            running = False
            reset_stats()
            await e.answer("🗑 تصفير، alert=True)

        elif d == 'hlp':
            await e.edit(HELP, buttons=kb_main())

    except errors.MessageNotModifiedError:
        await e.answer("ℹ️, alert=True)
    except errors.MessageIdInvalidError:
        await e.answer("⚠️ رسالة قديمة، alert=True)
    except Exception as ex:
        log.error(f"Btn: {type(ex).__name__}: {ex}")


# ══════════════════════════════════════════════════════════════
# 🛡️ إعادة الاتصال التلقائية
# ══════════════════════════════════════════════════════════════
async def keep_alive(client: TelegramClient, name: str):
    while True:
        try:
            if not client.is_connected():
                log.warning(f"🔄 Reconnecting {name}...")
                await client.connect()
                log.info(f"✅ {name} reconnected")
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            break
        except Exception as e:
            log.warning(f"🔄 {name} reconnect err: {e}")
            await asyncio.sleep(15)


# ══════════════════════════════════════════════════════════════
# 🚀 التشغيل الرئيسي
# ══════════════════════════════════════════════════════════════
async def main():
    global user_client, bot, shutdown_event, running

    shutdown_event = asyncio.Event()
    load()

    # ── عميل المستخدم ──
    user_client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
    await user_client.connect()

    if not await user_client.is_user_authorized():
        log.error("❌ Session invalid! Make sure session file exists")
        return

    me = await user_client.get_me()
    log.info(f"👤 User: {me.first_name} (@{me.username})")

    # ── عميل البوت ──
    bot = TelegramClient(BOT_SESSION, API_ID, API_HASH)
    await bot.start(bot_token=BOT_TOKEN)

    for handler in [
        h_start, h_help, h_stats, h_go, h_stop,
        h_addsrc, h_target, h_max, h_reset, h_btn,
    ]:
        bot.add_event_handler(handler)

    bot_me = await bot.get_me()
    log.info(f"🤖 Bot: @{bot_me.username}")
    log.info("✅ Ready! Send /start to your bot")

    # ── Keep alive tasks ──
    keep_tasks = [
        asyncio.create_task(keep_alive(user_client, "user")),
        asyncio.create_task(keep_alive(bot, "bot")),
    ]

    # ── Graceful shutdown ──
    loop = asyncio.get_event_loop()

    def _signal():
        global running
        log.info("⛔ Shutting down...")
        running = False
        if shutdown_event:
            shutdown_event.set()
        save()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal)
        except NotImplementedError:
            pass

    try:
        await bot.run_until_disconnected()
    finally:
        save()
        for t in keep_tasks:
            t.cancel()
        await user_client.disconnect()
        await bot.disconnect()
        log.info("👋 Done")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        save()
        print("\n⛔ Stopped")
