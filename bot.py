"""
بوت ترحيب بالأعضاء الجدد - يدعم عدة سيرفرات
كل سيرفر له روم خاص للترحيب + أوامر للتحكم
يذكر من دعا العضو الجديد عن طريق تتبع الإنفايتات
"""

import discord
from discord.ext import commands
import json
import os
from dotenv import load_dotenv
load_dotenv()

# ============ الإعدادات ============
PREFIX = "!"          # بادئة الأوامر، غيّرها لو حبيت
TOKEN = os.getenv("DISCORD_TOKEN")
DATA_FILE = "guild_settings.json"

# ============ تجهيز البوت ============
intents = discord.Intents.all()

bot = commands.Bot(command_prefix=PREFIX, intents=intents)

# ============ تخزين الإنفايتات لكل سيرفر ============
# guild_id -> { invite_code -> uses_count }
invite_cache: dict[int, dict[str, int]] = {}

# guild_id -> { inviter_id -> [member_id, ...] }
# يتتبع من دعا من منذ تشغيل البوت
inviter_log: dict[int, dict[int, list[int]]] = {}

# ============ تخزين الإعدادات ============
def load_settings():
    """يقرأ إعدادات كل السيرفرات من الملف"""
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_settings(data):
    """يحفظ إعدادات كل السيرفرات بالملف"""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

settings = load_settings()

def get_guild_settings(guild_id):
    """يرجع إعدادات سيرفر معين، أو إعدادات افتراضية لو ما فيه"""
    gid = str(guild_id)
    if gid not in settings:
        settings[gid] = {"channel_id": None, "enabled": True}
        save_settings(settings)
    return settings[gid]


# ============ حدث: البوت جاهز ============
@bot.event
async def on_ready():
    print(f"✅ البوت شغال الآن باسم: {bot.user}")
    print(f"📡 متصل بـ {len(bot.guilds)} سيرفر")

    # نحفظ كاش الإنفايتات لكل السيرفرات عند البداية
    for guild in bot.guilds:
        try:
            invites = await guild.invites()
            invite_cache[guild.id] = {inv.code: inv.uses for inv in invites}
            print(f"  📋 حفظت {len(invites)} إنفايت للسيرفر: {guild.name}")
        except discord.Forbidden:
            print(f"  ⚠️ ما عندي صلاحية Manage Guild في سيرفر: {guild.name}")


# ============ حدث: البوت ينضم لسيرفر جديد ============
@bot.event
async def on_guild_join(guild):
    """نحفظ إنفايتات السيرفر الجديد فور انضمامنا له"""
    try:
        invites = await guild.invites()
        invite_cache[guild.id] = {inv.code: inv.uses for inv in invites}
    except discord.Forbidden:
        invite_cache[guild.id] = {}


# ============ حدث: إنشاء إنفايت جديد ============
@bot.event
async def on_invite_create(invite):
    """نضيف الإنفايت الجديد للكاش"""
    if invite.guild.id not in invite_cache:
        invite_cache[invite.guild.id] = {}
    invite_cache[invite.guild.id][invite.code] = invite.uses


# ============ حدث: حذف إنفايت ============
@bot.event
async def on_invite_delete(invite):
    """نحذف الإنفايت المحذوف من الكاش"""
    if invite.guild.id in invite_cache:
        invite_cache[invite.guild.id].pop(invite.code, None)


# ============ دالة: معرفة من دعا العضو ============
async def get_inviter(member: discord.Member) -> tuple[str, discord.Member | None]:
    """
    تقارن الإنفايتات الحالية مع الكاش المحفوظ
    وترجع (نص_المنشن, inviter_object) أو نص بديل مع None لو ما عُرف
    """
    guild = member.guild

    try:
        current_invites = await guild.invites()
    except discord.Forbidden:
        return "غير معروف *(البوت يحتاج صلاحية Manage Guild)*", None

    old_cache = invite_cache.get(guild.id, {})

    # نبحث عن الإنفايت الذي زاد عدد استخداماته
    for invite in current_invites:
        old_uses = old_cache.get(invite.code, 0)
        if invite.uses > old_uses:
            # نحدث الكاش
            invite_cache[guild.id] = {inv.code: inv.uses for inv in current_invites}
            if invite.inviter:
                return invite.inviter.mention, invite.inviter
            else:
                return "رابط إنفايت بدون مالك", None

    # نحدث الكاش في كل الأحوال
    invite_cache[guild.id] = {inv.code: inv.uses for inv in current_invites}

    return "غير معروف *(دخل عبر رابط خاص أو اكتشاف السيرفر)*", None


# ============ حدث: عضو جديد انضم ============
@bot.event
async def on_member_join(member):
    guild_settings = get_guild_settings(member.guild.id)

    # لو الترحيب مطفي بهذا السيرفر، ما نسوي شي
    if not guild_settings["enabled"]:
        return

    channel_id = guild_settings["channel_id"]
    if channel_id is None:
        return  # ما فيه روم محدد بعد لهذا السيرفر

    channel = member.guild.get_channel(channel_id)
    if channel is None:
        return  # الروم المحدد ما عاد موجود (تم حذفه مثلاً)

    inviter_text, inviter_obj = await get_inviter(member)

    # نحفظ العضو الجديد في سجل المدعوين لاستخدامه لاحقاً في !invites
    if inviter_obj is not None:
        gid = member.guild.id
        if gid not in inviter_log:
            inviter_log[gid] = {}
        if inviter_obj.id not in inviter_log[gid]:
            inviter_log[gid][inviter_obj.id] = []
        if member.id not in inviter_log[gid][inviter_obj.id]:
            inviter_log[gid][inviter_obj.id].append(member.id)

    await channel.send(
        f"هلا وغلا {member.mention}! 🎉 نورت سيرفر **{member.guild.name}**\n"
        f"📨 دعاك: {inviter_text}"
    )


# ============ أمر: تحديد روم الترحيب ============
@bot.command(name="setwelcome")
@commands.has_permissions(manage_guild=True)  # فقط الأدمن أو من له صلاحية إدارة السيرفر
async def set_welcome_channel(ctx, channel: discord.TextChannel):
    guild_settings = get_guild_settings(ctx.guild.id)
    guild_settings["channel_id"] = channel.id
    save_settings(settings)
    await ctx.send(f"✅ تم تحديد روم الترحيب: {channel.mention}")


# ============ أمر: تشغيل/تعطيل الترحيب ============
@bot.command(name="welcome")
@commands.has_permissions(manage_guild=True)
async def toggle_welcome(ctx, state: str):
    guild_settings = get_guild_settings(ctx.guild.id)

    if state.lower() in ["on", "تشغيل", "شغل"]:
        guild_settings["enabled"] = True
        save_settings(settings)
        await ctx.send("✅ تم تشغيل ميزة الترحيب")
    elif state.lower() in ["off", "ايقاف", "وقف", "اطفي"]:
        guild_settings["enabled"] = False
        save_settings(settings)
        await ctx.send("⛔ تم إيقاف ميزة الترحيب")
    else:
        await ctx.send(f"استخدم: `{PREFIX}welcome on` أو `{PREFIX}welcome off`")


# ============ أمر: عرض الإعدادات الحالية ============
@bot.command(name="welcomestatus")
@commands.has_permissions(manage_guild=True)
async def welcome_status(ctx):
    guild_settings = get_guild_settings(ctx.guild.id)
    channel_id = guild_settings["channel_id"]
    channel_text = f"<#{channel_id}>" if channel_id else "غير محدد بعد"
    status_text = "مفعّل ✅" if guild_settings["enabled"] else "متوقف ⛔"

    await ctx.send(
        f"**حالة الترحيب بهذا السيرفر:**\n"
        f"الروم: {channel_text}\n"
        f"الحالة: {status_text}\n"
        f"لتحديد الروم: `{PREFIX}setwelcome #اسم_الروم`\n"
        f"للتشغيل/الإيقاف: `{PREFIX}welcome on` أو `{PREFIX}welcome off`"
    )


# ============ أمر: كشف إنفايتات عضو معين ============
@bot.command(name="invites")
async def check_invites(ctx, member: discord.Member = None):
    """
    يعرض إجمالي مدعوي عضو معين مع منشن كل واحد مرتبين
    الاستخدام:
      !invites              ← يعرض إنفايتاتك أنت
      !invites @عضو        ← يعرض إنفايتات العضو المحدد
    """
    if member is None:
        member = ctx.author

    try:
        invites = await ctx.guild.invites()
    except discord.Forbidden:
        await ctx.send("❌ البوت يحتاج صلاحية **Manage Guild** عشان يشوف الإنفايتات")
        return

    # إنفايتات هذا العضو
    member_invites = [inv for inv in invites if inv.inviter and inv.inviter.id == member.id]
    total_uses  = sum(inv.uses for inv in member_invites)
    total_links = len(member_invites)

    # قائمة المدعوين من السجل الحي (منذ تشغيل البوت)
    gid = ctx.guild.id
    invited_ids = inviter_log.get(gid, {}).get(member.id, [])

    # نجيب أوبجكت العضو لكل id محفوظ (وننقي اللي غادروا)
    invited_members_mentions: list[tuple[str, discord.Member | None]] = []
    for uid in invited_ids:
        m = ctx.guild.get_member(uid)
        if m:
            invited_members_mentions.append((m.mention, m))
        else:
            invited_members_mentions.append((f"*(غادر — ID: {uid})*", None))

    # ===== بناء الرسالة =====
    header = (
        f"**📊 إنفايتات {member.mention} في هذا السيرفر:**\n"
        f"🔗 روابط نشطة: **{total_links}** | 👥 إجمالي مدعوين: **{total_uses}**\n"
    )

    if not invited_members_mentions:
        note = "\n> *(السجل فارغ — البوت يبدأ التتبع من لحظة تشغيله فقط)*"
        await ctx.send(header + note)
        return

    # نرقّم المدعوين مرتبين
    lines = [f"**{i}.** {mention}" for i, (mention, _) in enumerate(invited_members_mentions, 1)]
    body  = "\n".join(lines)

    full_msg = header + f"\n**👤 الأعضاء المدعوين:**\n{body}"

    # نقسم لو تجاوز 2000 حرف
    if len(full_msg) <= 1900:
        await ctx.send(full_msg)
    else:
        await ctx.send(header)
        chunk = ""
        for line in lines:
            if len(chunk) + len(line) + 1 > 1900:
                await ctx.send(chunk)
                chunk = line + "\n"
            else:
                chunk += line + "\n"
        if chunk:
            await ctx.send(chunk)


@check_invites.error
async def invites_error(ctx, error):
    if isinstance(error, commands.MemberNotFound):
        await ctx.send("❌ ما لقيت هذا العضو، جرب منشنه أو اكتب اسمه صح")
    else:
        await ctx.send(f"❌ صار خطأ: {error}")


# ============ أمر: مسح الرسائل ============
@bot.command(name="clear")
@commands.has_permissions(manage_messages=True)
async def clear_messages(ctx, amount: int):
    """
    يحذف عدد محدد من الرسائل في الروم الحالي
    الاستخدام: !clear 10
    """
    if amount < 1:
        await ctx.send("❌ اكتب رقم أكبر من صفر")
        return
    if amount > 100:
        await ctx.send("❌ الحد الأقصى 100 رسالة في المرة الواحدة")
        return

    # نحذف رسالة الأمر نفسها + الرسائل المطلوبة
    deleted = await ctx.channel.purge(limit=amount + 1)

    # نرسل رسالة تأكيد وتحذف تلقائياً بعد 5 ثواني
    confirm = await ctx.send(f"✅ تم مسح **{len(deleted) - 1}** رسالة بنجاح 🗑️")
    await confirm.delete(delay=5)


@clear_messages.error
async def clear_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ تحتاج صلاحية **Manage Messages** لاستخدام هذا الأمر")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ حدد عدد الرسائل. مثال: `{PREFIX}clear 10`")
    elif isinstance(error, commands.BadArgument):
        await ctx.send(f"❌ اكتب رقم صحيح. مثال: `{PREFIX}clear 10`")
    else:
        await ctx.send(f"❌ صار خطأ: {error}")


# ============ معالجة الأخطاء الشائعة ============
@set_welcome_channel.error
@toggle_welcome.error
@welcome_status.error
async def command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ هذا الأمر يحتاج صلاحية إدارة السيرفر (Manage Server)")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ ناقص معلومة بالأمر. مثال: `{PREFIX}setwelcome #ترحيب`")
    elif isinstance(error, commands.ChannelNotFound):
        await ctx.send("❌ ما لقيت هذا الروم، تأكد من الاسم أو استخدم منشن للروم")
    else:
        await ctx.send(f"❌ صار خطأ: {error}")


# ============ تشغيل البوت ============
if __name__ == "__main__":
    if TOKEN is None:
        print("❌ خطأ: لم يتم تعيين DISCORD_TOKEN. راجع ملف .env أو متغيرات البيئة")
    else:
        bot.run(TOKEN)