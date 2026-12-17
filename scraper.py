"""
🚀 سكرابر تيليجرام - نسخة سريعة لا تتوقف أبداً
"""
import asyncio
import json
import os
import sys
import random
import signal
import logging
from pathlib import Path
from typing import Any, Optional
from telethon import TelegramClient, events, Button, errors
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.types import ChannelParticipantsSearch

# ══════════════════════════════════════════════════════════════
# ⚙️ الإعدادات
# ══════════════════════════════════════════════════════════════
def get_env(key: str, cast=str, default=None, required: bool = False) -> Optional[Any]:
    val = os.environ.get(key, default)
    if val is None and (required or cast is not str):
        raise EnvironmentError(f"❌ Missing env: {key}")
    try:
        return cast(val) if val is not None else None
    except (ValueError, TypeError):
        raise EnvironmentError(f"❌ Invalid value for {key}: {val}")

API_ID = get_env('API_ID', int)
API_HASH = get_env('API_HASH', required=True)
PHONE = get_env('PHONE')
BOT_TOKEN = get_env('BOT_TOKEN', required=True)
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
shutdown_event: asyncio.Event = None
current_stop: Optional[asyncio.Event] = None
engine_task: Optional[asyncio.Task] = None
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
    cfg['processed_ids'] = list(processed_ids)
    tmp = CONFIG_FILE.with_suffix('.tmp')
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False)
        tmp.replace(CONFIG_FILE)
    except Exception as e:
        log.error(f"Save error: {e}")

def load():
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
                processed_ids.update(data['processed_ids'])
            log.info(f"📂 Loaded | added={stats['added']} processed={len(processed_ids)}")
        except Exception as e:
            log.warning(f"Config corrupt: {e}")
            try:
                CONFIG_FILE.replace(CONFIG_FILE.with_suffix('.corrupt'))
                log.warning("Corrupt config backed up to bot_config.corrupt")
            except Exception as e2:
                log.error(f"Backup failed: {e2}")

def reset_stats():
    stats.clear()
    stats.update({'added': 0, 'skipped': 0, 'failed': 0, 'banned': 0, 'flood_waits': 0})
    processed_ids.clear()
    save()

def to_peer(s):
    s = str(s).strip()
    if s.lstrip('-').isdigit():
        return int(s)
    return s

# ══════════════════════════════════════════════════════════════
# 📊 واجهة الأزرار
# ══════════════════════════════════════════════════════════════
def kb_main():
    return [
        [Button.inline("▶️ تشغيل ", b"go"), Button.inline("⏸ إيقاف ", b"stop")],
        [Button.inline("📊 إحصائيات ", b"st"), Button.inline("⚙️ إعدادات ", b"cfg")],
        [Button.inline("📋 المصادر ", b"src"), Button.inline("🔄 سرعة ", b"spd")],
        [Button.inline("🗑 تصفير ", b"rst"), Button.inline("❓ مساعدة ", b"hlp")],
    ]

def kb_settings():
    return [
        [Button.inline("🎯 الهدف ", b"tgt"), Button.inline("➕ مصدر ", b"addsrc")],
        [Button.inline("🔢 حد أقصى ", b"mx"), Button.inline("⚡ سرعة ", b"spd")],
        [Button.inline("🔙 رجوع ", b"bk")],
    ]

def kb_speed():
    opts = [
        ("🚀 فائق (0.5-1.5s) ", 0.5, 1.5, b"s1"),
        ("🚀 سريع (1.5-4s) ", 1.5, 4.0, b"s2"),
        ("⚡ متوسط (3-7s) ", 3.0, 7.0, b"s3"),
        ("🐢 آمن (8-15s) ", 8.0, 15.0, b"s4"),
    ]
    btns = []
    for label, mn, mx, cb in opts:
        mark = " ✅ " if cfg['delay_min'] == mn else " "
        btns.append([Button.inline(label + mark, cb)])
    btns.append([Button.inline("🔙 رجوع ", b"bk")])
    return btns

def kb_sources():
    btns = []
    for i, src in enumerate(cfg['sources']):
        btns.append([Button.inline(f"❌ {src[:30]}", f"d{i}".encode())])
    btns.append([Button.inline("➕ إضافة", b"addsrc")])
    btns.append([Button.inline("🔙 رجوع", b"bk")])
    return btns

def stats_text():
    pct = min(100, stats['added'] / cfg['max_members'] * 100) if cfg['max_members'] else 0
    src_list = "\n".join(f"  • {s}" for s in cfg['sources']) or "  • لا شيء"
    return (
        f"📊 الإحصائيات\n\n"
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

HELP = """❓ الدليل السريع
الأوامر:
• `/start` — لوحة التحكم
• `/go` — تشغيل
• `/stop` — إيقاف
• `/addsrc اسم` — إضافة مصدر
• `/target اسم` — تحديد الهدف
• `/max رقم` — حد أقصى
• `/stats` — إحصائيات
• `/reset` — تصفير
نصائح للسرعة:
🚀 فائق: أسرع بس خطر حظر أعلى
🚀 سريع: متوازن - ممتاز
⚡ متوسط: آمن مع سرعة جيدة
🐢 آمن: للحسابات الجديدة
"""

# ══════════════════════════════════════════════════════════════
# 🚀 المحرك الرئيسي
# ══════════════════════════════════════════════════════════════
def halted(stop: asyncio.Event) -> bool:
    return stop.is_set() or (shutdown_event is not None and shutdown_event.is_set())


async def sleep_or_stop(stop: asyncio.Event, secs: float):
    try:
        await asyncio.wait_for(stop.wait(), timeout=secs)
    except asyncio.TimeoutError:
        pass


def request_stop():
    global running
    running = False
    if current_stop is not None:
        current_stop.set()


def _engine_done(t: asyncio.Task):
    global running
    running = False
    if not t.cancelled() and t.exception() is not None:
        log.error(f"❌ Engine crashed: {type(t.exception()).__name__}: {t.exception()}")


def start_engine() -> bool:
    global engine_task, current_stop, running
    if engine_task is not None and not engine_task.done():
        return False
    current_stop = asyncio.Event()
    running = True
    engine_task = asyncio.create_task(scraper_engine(current_stop))
    engine_task.add_done_callback(_engine_done)
    return True


async def flush_batch(target, batch, stop, state, max_mem):
    """'ok' | 'fatal' | 'stopped'. لا تُسجَّل الدفعة كمعالجة إلا بعد نجاح الدعوة."""
    remaining = max_mem - stats['added']
    if remaining <= 0:
        return 'ok'
    sub = batch[:remaining]
    while not halted(stop):
        res = await do_invite(target, sub)
        if res == 'fatal':
            return 'fatal'
        if res == 'flood':
            state['floods'] += 1
            stats['flood_waits'] += 1
            wait = 30 + state['floods'] * 15
            log.warning(f"⏳ Flood! waiting {wait}s")
            await sleep_or_stop(stop, wait)
            if state['floods'] >= 5:
                log.warning("🔄 Cooldown 5 floods - resting 120s")
                await sleep_or_stop(stop, 120)
                state['floods'] = 0
            continue
        state['floods'] = 0
        for m in sub:
            processed_ids.add(m.id)
        return 'ok'
    return 'stopped'


async def scraper_engine(stop: asyncio.Event):
    global running
    fatal = False
    try:
        save()
        await notify("🚀 بدأ السحب")
        target_str = cfg['target']
        sources = cfg['sources'][:]
        max_mem = cfg['max_members']
        batch_sz = max(1, int(cfg['batch_size']))

        if not target_str or not sources:
            await notify("❌ حدد الهدف والمصادر أولاً")
            return

        try:
            target = await user_client.get_entity(to_peer(target_str))
        except Exception as e:
            await notify(f"❌ هدف غير صالح: {e}")
            return

        state = {'floods': 0, 'last_save': stats['added']}

        for src_idx, src_str in enumerate(sources):
            if halted(stop) or fatal or stats['added'] >= max_mem:
                break

            try:
                source = await user_client.get_entity(to_peer(src_str))
            except Exception as e:
                log.warning(f"⚠️ Source '{src_str}' failed: {e}")
                continue

            log.info(f"📥 [{src_idx+1}/{len(sources)}] {getattr(source, 'title', src_str)}")

            for attempt in range(3):
                batch = []
                try:
                    async for member in user_client.iter_participants(
                        source, aggressive=True, limit=None
                    ):
                        if halted(stop) or stats['added'] >= max_mem:
                            break
                        if member.id in processed_ids:
                            continue
                        if cfg['skip_bots'] and member.bot:
                            processed_ids.add(member.id)
                            stats['skipped'] += 1
                            continue
                        if member.deleted or member.contact:
                            processed_ids.add(member.id)
                            stats['skipped'] += 1
                            continue

                        batch.append(member)

                        if len(batch) >= batch_sz:
                            res = await flush_batch(target, batch, stop, state, max_mem)
                            if res == 'fatal':
                                fatal = True
                                break
                            if res == 'stopped':
                                break
                            batch = []

                            if stats['added'] - state['last_save'] >= 100:
                                state['last_save'] = stats['added']
                                save()
                                await notify_progress()

                            await sleep_or_stop(
                                stop, random.uniform(cfg['delay_min'], cfg['delay_max'])
                            )

                    if batch and not fatal and not halted(stop) and stats['added'] < max_mem:
                        res = await flush_batch(target, batch, stop, state, max_mem)
                        if res == 'fatal':
                            fatal = True
                    break

                except errors.FloodWaitError as e:
                    log.warning(f"⏳ iter FloodWait: {e.seconds}s (attempt {attempt+1}/3)")
                    await sleep_or_stop(stop, e.seconds + 5)
                    if halted(stop):
                        break
                except Exception as e:
                    log.error(f"❌ Source error: {type(e).__name__}: {e}")
                    break

            save()
    finally:
        running = False
        save()

    if fatal:
        await notify("❌ توقف: الهدف غير متاح أو لا تملك صلاحية الدعوة")
    await notify(
        f"🏁 انتهى!\n"
        f"✅ {stats['added']:,} | ⏭ {stats['skipped']:,} | ❌ {stats['failed']:,}"
    )


_SKIP_ERRORS = (
    errors.UserAlreadyParticipantError,
    errors.UserPrivacyRestrictionError,
    errors.UserNotMutualContactError,
    errors.UserChannelsTooMuchError,
)
_BAN_ERRORS = (errors.UserBannedInChannelError, errors.UserKickedError)
_FATAL_ERRORS = (errors.ChannelPrivateError, errors.ChatAdminRequiredError)


async def _invite_individually(target, members):
    """يدعو فرداً فرداً. يُزيل المعالَجين من القائمة حتى لا يُعاد عدّهم عند إعادة المحاولة."""
    for m in list(members):
        for attempt in range(2):
            try:
                res = await user_client(InviteToChannelRequest(channel=target, users=[m]))
                if getattr(res, 'missing_invitees', None):
                    stats['skipped'] += 1
                else:
                    stats['added'] += 1
                break
            except _SKIP_ERRORS:
                stats['skipped'] += 1
                break
            except _BAN_ERRORS:
                stats['banned'] += 1
                break
            except errors.FloodWaitError as e:
                await asyncio.sleep(e.seconds + 2)
                continue
            except errors.PeerFloodError:
                await asyncio.sleep(60)
                return 'flood'
            except _FATAL_ERRORS as e:
                log.error(f"❌ Fatal target error: {type(e).__name__}")
                return 'fatal'
            except Exception as e:
                log.warning(f"Invite err (single): {type(e).__name__}: {e}")
                stats['failed'] += 1
                break
        else:
            return 'flood'
        processed_ids.add(m.id)
        members.remove(m)
        await asyncio.sleep(0.3)
    return 'ok'


async def do_invite(target, members):
    """إرجاع 'ok' أو 'flood' أو 'fatal'"""
    flooded = False
    for attempt in range(3):
        try:
            res = await user_client(InviteToChannelRequest(channel=target, users=members))
            missing = len(getattr(res, 'missing_invitees', None) or [])
            stats['added'] += max(0, len(members) - missing)
            stats['skipped'] += missing
            return 'ok'
        except errors.FloodWaitError as e:
            flooded = True
            await asyncio.sleep(e.seconds + 2)
            continue
        except errors.PeerFloodError:
            await asyncio.sleep(60)
            return 'flood'
        except _FATAL_ERRORS as e:
            log.error(f"❌ Fatal target error: {type(e).__name__}")
            return 'fatal'
        except _SKIP_ERRORS + _BAN_ERRORS:
            return await _invite_individually(target, members)
        except Exception as e:
            flooded = False
            log.warning(f"Invite err: {type(e).__name__}: {e}")
            await asyncio.sleep(2)

    if flooded:
        return 'flood'
    stats['failed'] += len(members)
    return 'ok'


async def notify(msg):
    try:
        if bot:
            await bot.send_message(ADMIN_ID, msg)
    except Exception as e:
        log.warning(f"Notify err: {type(e).__name__}: {e}")


async def notify_progress():
    await notify(
        f"📊 {stats['added']:,}/{cfg['max_members']:,} "
        f"| ⏭{stats['skipped']:,} | ❌{stats['failed']:,}"
    )

# ══════════════════════════════════════════════════════════════
# 🤖 أوامر البوت
# ══════════════════════════════════════════════════════════════
@events.register(events.NewMessage(pattern=r'/start\b'))
async def h_start(e):
    if e.sender_id != ADMIN_ID:
        return
    await e.reply("🎛️ لوحة التحكم", buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/help\b'))
async def h_help(e):
    if e.sender_id != ADMIN_ID:
        return
    await e.reply(HELP, buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/stats\b'))
async def h_stats(e):
    if e.sender_id != ADMIN_ID:
        return
    await e.reply(stats_text(), buttons=[
        [Button.inline("🔄", b"st")],
        [Button.inline("🔙", b"bk")],
    ])

@events.register(events.NewMessage(pattern=r'/go\b'))
async def h_go(e):
    if e.sender_id != ADMIN_ID:
        return
    if running:
        await e.reply("⚠️ يعمل بالفعل", buttons=kb_main())
        return
    if not cfg['target'] or not cfg['sources']:
        await e.reply("❌ حدد الهدف والمصادر", buttons=kb_main())
        return
    if start_engine():
        await e.reply("🚀 انطلق!", buttons=kb_main())
    else:
        await e.reply("⏳ الإيقاف السابق لم يكتمل، حاول بعد لحظات", buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/stop\b'))
async def h_stop(e):
    if e.sender_id != ADMIN_ID:
        return
    request_stop()
    save()
    await e.reply("⏸ توقف", buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/addsrc\s+(.+)'))
async def h_addsrc(e):
    if e.sender_id != ADMIN_ID:
        return
    name = e.pattern_match.group(1).strip().lstrip('@')
    if name in cfg['sources']:
        await e.reply(f"⚠️ موجود: {name}", buttons=kb_main())
    else:
        cfg['sources'].append(name)
        save()
        await e.reply(f"✅ أُضيف: {name}", buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/target\s+(.+)'))
async def h_target(e):
    if e.sender_id != ADMIN_ID:
        return
    name = e.pattern_match.group(1).strip().lstrip('@')
    cfg['target'] = name
    save()
    await e.reply(f"🎯 الهدف: {name}", buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/max\s+(\d+)'))
async def h_max(e):
    if e.sender_id != ADMIN_ID:
        return
    val = int(e.pattern_match.group(1))
    cfg['max_members'] = max(1, min(val, 500000))
    save()
    await e.reply(f"🔢 الحد: {cfg['max_members']:,}", buttons=kb_main())

@events.register(events.NewMessage(pattern=r'/reset\b'))
async def h_reset(e):
    if e.sender_id != ADMIN_ID:
        return
    request_stop()
    reset_stats()
    await e.reply("🗑 تم التصفير", buttons=kb_main())

# ══════════════════════════════════════════════════════════════
# 🔘 معالج الأزرار
# ══════════════════════════════════════════════════════════════
@events.register(events.CallbackQuery)
async def h_btn(e):
    if e.sender_id != ADMIN_ID:
        await e.answer("⛔", alert=True)
        return
    d = e.data.decode()
    try:
        if d == 'bk':
            await e.edit("🎛️ **لوحة التحكم**", buttons=kb_main())
        elif d == 'st':
            await e.edit(stats_text(), buttons=[
                [Button.inline("🔄 تحديث", b"st")],
                [Button.inline("🔙 رجوع", b"bk")],
            ])
        elif d == 'cfg':
            await e.edit("⚙️ **الإعدادات**", buttons=kb_settings())
        elif d == 'go':
            if running:
                await e.answer("يعمل", alert=True)
            elif not cfg['target'] or not cfg['sources']:
                await e.answer("❌ ناقص إعدادات", alert=True)
            elif start_engine():
                await e.answer("🚀", alert=True)
            else:
                await e.answer("⏳ الإيقاف جارٍ", alert=True)
        elif d == 'stop':
            request_stop()
            save()
            await e.answer("⏸", alert=True)
        elif d == 'spd':
            await e.edit("⚡ **السرعة**", buttons=kb_speed())
        elif d == 's1':
            cfg['delay_min'] = 0.5; cfg['delay_max'] = 1.5; save()
            await e.answer("🚀 فائق (0.5-1.5s)", alert=True)
        elif d == 's2':
            cfg['delay_min'] = 1.5; cfg['delay_max'] = 4.0; save()
            await e.answer("🚀 سريع (1.5-4s)", alert=True)
        elif d == 's3':
            cfg['delay_min'] = 3.0; cfg['delay_max'] = 7.0; save()
            await e.answer("⚡ متوسط (3-7s)", alert=True)
        elif d == 's4':
            cfg['delay_min'] = 8.0; cfg['delay_max'] = 15.0; save()
            await e.answer("🐢 آمن (8-15s)", alert=True)
        elif d == 'src':
            await e.edit("📋 **المصادر**", buttons=kb_sources())
        elif d.startswith('d') and d[1:].isdigit():
            idx = int(d[1:])
            if 0 <= idx < len(cfg['sources']):
                rm = cfg['sources'].pop(idx)
                save()
                await e.answer(f"حذف: {rm}", alert=True)
            await e.edit("📋 **المصادر**", buttons=kb_sources())
        elif d == 'addsrc':
            await e.answer("📝 أرسل: /addsrc اسم", alert=True)
        elif d == 'tgt':
            await e.answer(f"🎯 الحالي: {cfg['target'] or '—'}\nأرسل: /target اسم", alert=True)
        elif d == 'mx':
            await e.answer("📝 أرسل: /max رقم", alert=True)
        elif d == 'rst':
            request_stop()
            reset_stats()
            await e.answer("🗑 تصفير", alert=True)
        elif d == 'hlp':
            await e.edit(HELP, buttons=kb_main())
    except errors.MessageNotModifiedError:
        await e.answer("ℹ️", alert=True)
    except errors.MessageIdInvalidError:
        await e.answer("⚠️ رسالة قديمة", alert=True)
    except Exception as ex:
        log.error(f"Btn: {type(ex).__name__}: {ex}")

# ══════════════════════════════════════════════════════════════
# 🛡️ إعادة الاتصال التلقائي
# ══════════════════════════════════════════════════════════════
async def keep_alive(client: TelegramClient, name: str):
    """إعادة اتصال تلقائية إذا انقطع"""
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
    global user_client, bot, shutdown_event
    shutdown_event = asyncio.Event()

    load()

    user_client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
    await user_client.connect()
    if not await user_client.is_user_authorized():
        log.error("❌ Session invalid! Make sure session file exists")
        await user_client.disconnect()
        return

    me = await user_client.get_me()
    log.info(f"👤 User: {me.first_name} (@{me.username})")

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

    keep_tasks = [
        asyncio.create_task(keep_alive(user_client, "user")),
        asyncio.create_task(keep_alive(bot, "bot")),
    ]

    loop = asyncio.get_event_loop()

    def _signal():
        log.info("⛔ Shutting down...")
        shutdown_event.set()
        request_stop()
        save()
        asyncio.ensure_future(bot.disconnect())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal)
        except NotImplementedError:
            pass

    try:
        await bot.run_until_disconnected()
    finally:
        request_stop()
        if engine_task is not None and not engine_task.done():
            try:
                await asyncio.wait_for(engine_task, timeout=10)
            except Exception as e:
                log.warning(f"Engine shutdown: {type(e).__name__}: {e}")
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
