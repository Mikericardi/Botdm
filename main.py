import discord
from discord.ext import commands
from discord import app_commands
import json
import os
import logging
import asyncio
import shutil
from datetime import datetime, timedelta
import xlsxwriter
from dotenv import load_dotenv
import yt_dlp
from collections import deque
import re

from keep_alive import keep_alive

keep_alive()

load_dotenv()

TOKEN = os.getenv('DISCORD_BOT_TOKEN')

DUTY_CHANNELS = {
    "police": int(os.getenv('DUTY_CHANNEL_POLICE', 0)),
    "medic": int(os.getenv('DUTY_CHANNEL_MEDIC', 0)),
    "government": int(os.getenv('DUTY_CHANNEL_GOVERNMENT', 0)),
    "bengkel": int(os.getenv('DUTY_CHANNEL_BENGKEL', 0)),
    "resto": int(os.getenv('DUTY_CHANNEL_RESTO', 0)),
    "news": int(os.getenv('DUTY_CHANNEL_NEWS', 0)),
}

EXPORT_CHANNEL_ID = int(os.getenv('EXPORT_CHANNEL_ID', 0))

if not TOKEN:
    raise ValueError("❌ DISCORD_BOT_TOKEN tidak ditemukan di .env")
if EXPORT_CHANNEL_ID == 0:
    raise ValueError("❌ EXPORT_CHANNEL_ID tidak valid")
if any(v == 0 for v in DUTY_CHANNELS.values()):
    raise ValueError("❌ Salah satu DUTY_CHANNEL_... tidak valid")

FACTION_ROLES = {
    1383180888275419231: "police",
    1383180888275419230: "medic",
    1383180888275419232: "government",
    1383180888275419229: "news",
    1383180888262840504: "bengkel",
    1399371828572717178: "resto",
}

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[
                        logging.FileHandler('bot.log', encoding='utf-8'),
                        logging.StreamHandler()
                    ])
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
EXPORT_DIR = os.path.join(DATA_DIR, "exports")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)

DATA_FILE = os.path.join(DATA_DIR, "duty_data.json")
GAJI_FILE = os.path.join(DATA_DIR, "gaji_config.json")

intents = discord.Intents.default()
intents.messages = True
intents.guilds = True
intents.members = True
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


# ---------- JSON ----------
def load_data():
    if not os.path.exists(DATA_FILE):
        return {}
    try:
        with open(DATA_FILE, "r", encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error loading data: {e}")
        return {}


def save_data(data):
    try:
        with open(DATA_FILE, "w", encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error(f"Error saving data: {e}")
        return False


def load_gaji():
    if not os.path.exists(GAJI_FILE):
        return {}
    try:
        with open(GAJI_FILE, "r", encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error loading gaji: {e}")
        return {}


def save_gaji(data):
    try:
        with open(GAJI_FILE, "w", encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error(f"Error saving gaji: {e}")
        return False


def backup_data():
    try:
        if os.path.exists(DATA_FILE):
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            shutil.copy2(DATA_FILE,
                         os.path.join(BACKUP_DIR, f"backup_{timestamp}.json"))
            logger.info("Backup created")
            return True
    except Exception as e:
        logger.error(f"Backup failed: {e}")
    return False


# ---------- HELPER ----------
def detect_faction(author: discord.User | discord.Member):
    # Only Members (in guilds) have roles, Users (in DMs) don't
    if isinstance(author, discord.Member):
        for role in author.roles:
            if role.id in FACTION_ROLES:
                return FACTION_ROLES[role.id].lower()
    return None


def get_faction_channel(faction: str):
    return DUTY_CHANNELS.get(faction)


def sort_data_by_faction_and_duty(data, gaji_data):
    factions = ["police", "medic", "government", "bengkel", "resto", "news"]
    sorted_data = []
    for faction in factions:
        members = [(uid, info) for uid, info in data.items()
                   if info["faction"].lower() == faction]
        members.sort(key=lambda x: len(x[1].get("duties", [])), reverse=True)
        sorted_data.extend(members)
    return sorted_data


# ---------- EVENTS ----------
@bot.event
async def on_ready():
    logger.info(f"✅ Bot login sebagai {bot.user}")
    
    # Sync slash commands
    try:
        synced = await bot.tree.sync()
        logger.info(f"✅ Synced {len(synced)} slash command(s)")
    except Exception as e:
        logger.error(f"❌ Failed to sync commands: {e}")
    
    export_ch = bot.get_channel(EXPORT_CHANNEL_ID)
    if export_ch:
        if isinstance(export_ch,
                      (discord.TextChannel, discord.VoiceChannel,
                       discord.CategoryChannel, discord.ForumChannel)):
            logger.info(f"✅ Export channel: #{export_ch.name}")
        else:
            logger.info(f"✅ Export channel found (ID: {EXPORT_CHANNEL_ID})")
    bot.loop.create_task(auto_export_gaji())


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        await bot.process_commands(message)
        return

    faction = detect_faction(message.author)
    if not faction:
        await bot.process_commands(message)
        return

    channel_id = get_faction_channel(faction)
    if not channel_id or message.channel.id != channel_id:
        await bot.process_commands(message)
        return

    if message.attachments:
        data = load_data()
        user_id = str(message.author.id)
        today = datetime.now().strftime("%Y-%m-%d")

        if user_id not in data:
            data[user_id] = {
                "name": message.author.name,
                "ic_name": "-",
                "faction": faction,
                "rank": 1,
                "duties": []
            }

        if today not in data[user_id]["duties"]:
            data[user_id]["duties"].append(today)
            save_data(data)
            await message.reply(
                f"✅ Duty tercatat untuk **{message.author.name}** ({faction}) pada {today}"
            )
        else:
            await message.reply("⚠️ Kamu sudah input duty hari ini.")

    await bot.process_commands(message)


# ---------- MUSIC SYSTEM ----------
class YTDLSource(discord.PCMVolumeTransformer):
    YTDL_OPTIONS = {
        'format': 'bestaudio/best',
        'extractaudio': True,
        'audioformat': 'mp3',
        'outtmpl': '%(extractor)s-%(id)s-%(title)s.%(ext)s',
        'restrictfilenames': True,
        'noplaylist': True,
        'nocheckcertificate': True,
        'ignoreerrors': False,
        'logtostderr': False,
        'quiet': True,
        'no_warnings': True,
        'default_search': 'auto',
        'source_address': '0.0.0.0',
    }

    FFMPEG_OPTIONS = {
        'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
        'options': '-vn'
    }

    ytdl = yt_dlp.YoutubeDL(YTDL_OPTIONS)

    def __init__(self, source, *, data, volume=0.5):
        super().__init__(source, volume)
        self.data = data
        self.title = data.get('title')
        self.url = data.get('url')
        self.duration = data.get('duration')

    @classmethod
    async def from_url(cls, url, *, loop=None, stream=False):
        loop = loop or asyncio.get_event_loop()
        data = await loop.run_in_executor(None, lambda: cls.ytdl.extract_info(url, download=not stream))

        if 'entries' in data:
            data = data['entries'][0]

        filename = data['url'] if stream else cls.ytdl.prepare_filename(data)
        return cls(discord.FFmpegPCMAudio(filename, **cls.FFMPEG_OPTIONS), data=data)


class MusicPlayer:
    def __init__(self, interaction):
        self.bot = interaction.client
        self.guild = interaction.guild
        self.channel = interaction.channel

        self.queue = deque()
        self.next = asyncio.Event()
        self.current = None
        
        self.volume = 0.5
        self.voice_client = None
        
        self.bot.loop.create_task(self.player_loop())

    async def player_loop(self):
        await self.bot.wait_until_ready()

        while True:
            self.next.clear()

            if not self.queue:
                # Wait 3 minutes for new songs, then disconnect
                try:
                    await asyncio.wait_for(self.next.wait(), timeout=180.0)
                except asyncio.TimeoutError:
                    if self.voice_client:
                        await self.voice_client.disconnect()
                        await self.channel.send("⏰ Bot keluar karena tidak ada aktivitas selama 3 menit.")
                    return

            if not self.queue:
                continue

            source = self.queue.popleft()
            self.current = source

            if self.voice_client:
                self.voice_client.play(source, after=lambda _: self.bot.loop.call_soon_threadsafe(self.next.set))
                embed = discord.Embed(
                    title="🎵 Sekarang Memutar",
                    description=f"**{source.title}**",
                    color=0x00ff00
                )
                if source.duration:
                    duration = str(timedelta(seconds=source.duration))
                    embed.add_field(name="⏱️ Durasi", value=duration, inline=True)
                
                await self.channel.send(embed=embed)
                await self.next.wait()


# Global music players for each guild
music_players = {}


# ---------- SLASH COMMANDS ----------
@bot.tree.command(name='help', description='Menampilkan daftar semua perintah bot')
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(title="📘 Daftar Perintah Bot Gaji Faction",
                          description="Gunakan slash command berikut:",
                          color=0x00ffcc)
    embed.add_field(
        name="📋 Duty Report",
        value="Upload screenshot di channel duty faction untuk mencatat duty harian.",
        inline=False)
    embed.add_field(
        name="🔧 Admin Commands",
        value=(
        "`/setrank user rank` → Set rank anggota saja\n"
        "`/setic user nama_ic` → Set nama karakter IC\n"
        "`/setfaction user faction rank` → Set faction & rank sekaligus\n"
        "`/setgaji faction rank total` → Set gaji 7 hari\n"
        "`/lihatgaji` → Lihat daftar gaji\n"
        "`/exportgaji` → Export manual ke Excel"),
        inline=False)
    embed.add_field(
        name="🗑️ Management Commands", 
        value=(
        "`/deleteuser user` → Hapus data user\n"
        "`/resetduty` → Reset semua duty data"),
        inline=False)
    embed.add_field(
        name="🎵 Music Commands",
        value=(
        "`/play url` → Putar musik dari YouTube\n"
        "`/skip` → Skip lagu yang sedang diputar\n"
        "`/leave` → Bot keluar dari voice channel"),
        inline=False)
    embed.set_footer(text="Faction: police, medic, government, bengkel, resto, news")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name='setrank', description='Set rank anggota faction')
@app_commands.describe(user='User yang akan di-set rank', rank='Rank 1-16')
@app_commands.default_permissions(administrator=True)
async def setrank(interaction: discord.Interaction, user: discord.Member, rank: int):
    if rank < 1 or rank > 16:
        await interaction.response.send_message("❌ Rank harus antara 1-16", ephemeral=True)
        return
    data = load_data()
    uid = str(user.id)
    faction = detect_faction(user) or "unknown"
    if uid not in data:
        data[uid] = {
            "name": user.name,
            "ic_name": "-",
            "faction": faction,
            "rank": rank,
            "duties": []
        }
    else:
        data[uid]["rank"] = rank
    save_data(data)
    await interaction.response.send_message(f"✅ Rank **{user.display_name}** di-set ke **{rank}**", ephemeral=True)


@bot.tree.command(name='setic', description='Set nama karakter IC anggota')
@app_commands.describe(user='User yang akan di-set nama IC', nama_ic='Nama karakter In Character')
@app_commands.default_permissions(administrator=True)
async def setic(interaction: discord.Interaction, user: discord.Member, nama_ic: str):
    data = load_data()
    uid = str(user.id)
    if uid not in data:
        data[uid] = {
            "name": user.name,
            "ic_name": nama_ic,
            "faction": detect_faction(user) or "unknown",
            "rank": 1,
            "duties": []
        }
    else:
        data[uid]["ic_name"] = nama_ic
    save_data(data)
    await interaction.response.send_message(f"✅ Nama IC **{user.display_name}** di-set ke **{nama_ic}**", ephemeral=True)


@bot.tree.command(name='setfaction', description='Set faction dan rank anggota sekaligus')
@app_commands.describe(user='User yang akan di-set faction', faction='Pilih faction', rank='Rank 1-16')
@app_commands.choices(faction=[
    app_commands.Choice(name='Police', value='police'),
    app_commands.Choice(name='Medic', value='medic'),
    app_commands.Choice(name='Government', value='government'),
    app_commands.Choice(name='Bengkel', value='bengkel'),
    app_commands.Choice(name='Resto', value='resto'),
    app_commands.Choice(name='News', value='news')
])
@app_commands.default_permissions(administrator=True)
async def setfaction(interaction: discord.Interaction, user: discord.Member, faction: str, rank: int):
    if rank < 1 or rank > 16:
        await interaction.response.send_message("❌ Rank harus antara 1-16", ephemeral=True)
        return
        
    data = load_data()
    uid = str(user.id)
    
    if uid not in data:
        data[uid] = {
            "name": user.name,
            "ic_name": "-",
            "faction": faction,
            "rank": rank,
            "duties": []
        }
    else:
        data[uid]["faction"] = faction
        data[uid]["rank"] = rank
    
    save_data(data)
    await interaction.response.send_message(
        f"✅ **{user.display_name}** di-set ke **{faction.capitalize()}** rank **{rank}**", 
        ephemeral=True
    )


@bot.tree.command(name='setgaji', description='Set total gaji faction per rank untuk 7 hari')
@app_commands.describe(faction='Pilih faction', rank='Rank 1-16', total='Total gaji untuk 7 hari (Dollar)')
@app_commands.choices(faction=[
    app_commands.Choice(name='Police', value='police'),
    app_commands.Choice(name='Medic', value='medic'),
    app_commands.Choice(name='Government', value='government'),
    app_commands.Choice(name='Bengkel', value='bengkel'),
    app_commands.Choice(name='Resto', value='resto'),
    app_commands.Choice(name='News', value='news')
])
@app_commands.default_permissions(administrator=True)
async def setgaji(interaction: discord.Interaction, faction: str, rank: int, total: int):
    if rank < 1 or rank > 16:
        await interaction.response.send_message("❌ Rank harus antara 1-16", ephemeral=True)
        return
    if total < 0:
        await interaction.response.send_message("❌ Total gaji tidak bisa negatif", ephemeral=True)
        return

    gaji_data = load_gaji()
    if faction not in gaji_data:
        gaji_data[faction] = {}
    gaji_data[faction][str(rank)] = total
    save_gaji(gaji_data)
    await interaction.response.send_message(
        f"✅ Total gaji **{faction.capitalize()}** rank **{rank}** di-set **${total:,} untuk 7 hari**", ephemeral=True
    )


@bot.tree.command(name='lihatgaji', description='Lihat daftar gaji semua faction')
async def lihatgaji(interaction: discord.Interaction):
    gaji_data = load_gaji()
    if not gaji_data:
        await interaction.response.send_message("❌ Belum ada data gaji.", ephemeral=True)
        return
    
    embed = discord.Embed(title="📊 Daftar Gaji (7 hari)", color=0x00ff00)
    
    for f, ranks in gaji_data.items():
        rank_text = ""
        for r, g in sorted(ranks.items(), key=lambda x: int(x[0])):
            rank_text += f"Rank {r}: ${g:,}\n"
        if rank_text:
            embed.add_field(name=f"🔹 {f.capitalize()}", value=rank_text, inline=True)
    
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name='exportgaji', description='Export laporan gaji manual ke Excel')
@app_commands.default_permissions(administrator=True)
async def exportgaji(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    
    data = load_data()
    gaji_data = load_gaji()
    if not data:
        await interaction.followup.send("❌ Tidak ada data duty.")
        return

    backup_data()

    filename = f"laporan_gaji_manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    filepath = os.path.join(EXPORT_DIR, filename)

    workbook = xlsxwriter.Workbook(filepath)
    worksheet = workbook.add_worksheet('Laporan Gaji')

    header_format = workbook.add_format({
        'bold': True,
        'bg_color': '#D3D3D3',
        'border': 1
    })
    money_format = workbook.add_format({'num_format': '$#,##0.00'})

    headers = [
        "Nama Discord", "Nama IC", "Faction", "Rank", "Hari Duty",
        "Gaji Perhari", "Total Gaji"
    ]
    for col, header in enumerate(headers):
        worksheet.write(0, col, header, header_format)

    sorted_data = sort_data_by_faction_and_duty(data, gaji_data)

    current_faction = None
    row = 1
    total_semua = 0

    for uid, info in sorted_data:
        nama_discord = info["name"]
        nama_ic = info.get("ic_name", "-")
        faction = info["faction"].lower()
        rank = info.get("rank", 1)
        jumlah_hari = len(info.get("duties", []))
        total_7_hari = int(gaji_data.get(faction, {}).get(str(rank), 0))
        gaji_perhari = total_7_hari / 7
        total = gaji_perhari * jumlah_hari

        if faction != current_faction:
            worksheet.write(row, 0, faction.upper(), header_format)
            row += 1
            current_faction = faction

        worksheet.write(row, 0, nama_discord)
        worksheet.write(row, 1, nama_ic)
        worksheet.write(row, 2, faction.capitalize())
        worksheet.write(row, 3, rank)
        worksheet.write(row, 4, jumlah_hari)
        worksheet.write(row, 5, gaji_perhari, money_format)
        worksheet.write(row, 6, total, money_format)

        total_semua += total
        row += 1

    worksheet.write(row, 5, "TOTAL:", header_format)
    worksheet.write(row, 6, total_semua, money_format)

    for col in range(len(headers)):
        worksheet.set_column(col, col, 18)

    workbook.close()

    await interaction.followup.send(
        f"📊 **Laporan Gaji Manual**\n"
        f"📅 Tanggal: {datetime.now().strftime('%d-%m-%Y')}\n"
        f"💰 Total: ${total_semua:,}",
        file=discord.File(filepath))

    # ✅ Reset hanya duties, rank/ic_name/faction tetap aman
    for uid in data:
        data[uid]["duties"] = []
    save_data(data)
    await interaction.followup.send("✅ Data duty sudah direset setelah export.")


@bot.tree.command(name='deleteuser', description='Hapus data user yang keluar dari faction')
@app_commands.describe(user='User yang datanya akan dihapus')
@app_commands.default_permissions(administrator=True)
async def deleteuser(interaction: discord.Interaction, user: discord.Member):
    data = load_data()
    uid = str(user.id)
    
    if uid not in data:
        await interaction.response.send_message(f"❌ **{user.display_name}** tidak ditemukan dalam database.", ephemeral=True)
        return
    
    # Backup data sebelum hapus
    backup_data()
    
    # Simpan info user untuk konfirmasi
    user_info = data[uid]
    user_name = user_info.get("name", user.name)
    ic_name = user_info.get("ic_name", "-")
    faction = user_info.get("faction", "unknown")
    rank = user_info.get("rank", 1)
    duty_count = len(user_info.get("duties", []))
    
    # Hapus user dari database
    del data[uid]
    save_data(data)
    
    embed = discord.Embed(title="🗑️ User Data Dihapus", color=0xff4444)
    embed.add_field(name="👤 User", value=f"**{user.display_name}** ({user_name})", inline=False)
    embed.add_field(name="🎭 IC Name", value=ic_name, inline=True)
    embed.add_field(name="🏢 Faction", value=faction.capitalize(), inline=True)
    embed.add_field(name="⭐ Rank", value=str(rank), inline=True)
    embed.add_field(name="📅 Total Duty", value=f"{duty_count} hari", inline=True)
    embed.set_footer(text="💾 Data telah di-backup sebelum dihapus")
    
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name='resetduty', description='Reset semua data duty (dengan backup)')
@app_commands.default_permissions(administrator=True)
async def resetduty(interaction: discord.Interaction):
    backup_data()
    save_data({})
    await interaction.response.send_message("✅ Semua catatan duty direset (backup tersimpan).", ephemeral=True)


# ---------- MUSIC SLASH COMMANDS ----------
@bot.tree.command(name='play', description='Putar musik dari YouTube')
@app_commands.describe(url='URL YouTube atau kata kunci pencarian')
async def play(interaction: discord.Interaction, url: str):
    # Check if user is in voice channel  
    if not isinstance(interaction.user, discord.Member) or not interaction.user.voice or not interaction.user.voice.channel:
        await interaction.response.send_message("❌ Kamu harus masuk ke voice channel terlebih dahulu!", ephemeral=True)
        return

    await interaction.response.defer()

    guild_id = interaction.guild.id if interaction.guild else 0
    voice_channel = interaction.user.voice.channel

    try:
        # Connect to voice channel if not already connected
        voice_client = interaction.guild.voice_client if interaction.guild else None
        if voice_client is None:
            voice_client = await voice_channel.connect()
            # Make bot deafened
            if hasattr(voice_client, 'edit') and hasattr(voice_client, 'guild'):
                await voice_client.guild.change_voice_state(channel=voice_channel, self_deaf=True)
        elif hasattr(voice_client, 'channel') and voice_client.channel != voice_channel:
            await voice_client.move_to(voice_channel)

        # Create or get music player
        if guild_id not in music_players:
            music_players[guild_id] = MusicPlayer(interaction)
            music_players[guild_id].voice_client = voice_client
            music_players[guild_id].channel = interaction.channel

        player = music_players[guild_id]
        player.voice_client = voice_client

        # Extract audio from URL
        try:
            source = await YTDLSource.from_url(url, loop=bot.loop, stream=True)
            player.queue.append(source)

            embed = discord.Embed(
                title="✅ Lagu Ditambahkan ke Queue",
                description=f"**{source.title}**",
                color=0x00ff00
            )
            if source.duration:
                duration = str(timedelta(seconds=source.duration))
                embed.add_field(name="⏱️ Durasi", value=duration, inline=True)
            
            embed.add_field(name="📝 Queue Position", value=f"{len(player.queue)}", inline=True)

            await interaction.followup.send(embed=embed)

            # Start playing if not already playing
            if hasattr(voice_client, 'is_playing') and not voice_client.is_playing():
                player.next.set()

        except Exception as e:
            await interaction.followup.send(f"❌ Error saat memproses URL: {str(e)}", ephemeral=True)

    except Exception as e:
        await interaction.followup.send(f"❌ Error saat connect ke voice channel: {str(e)}", ephemeral=True)


@bot.tree.command(name='skip', description='Skip lagu yang sedang diputar')
async def skip(interaction: discord.Interaction):
    voice_client = interaction.guild.voice_client if interaction.guild else None
    guild_id = interaction.guild.id if interaction.guild else 0

    if not voice_client or not hasattr(voice_client, 'is_playing') or not voice_client.is_playing():
        await interaction.response.send_message("❌ Bot tidak sedang memutar musik.", ephemeral=True)
        return

    if guild_id in music_players:
        player = music_players[guild_id]
        current_song = player.current.title if player.current else "Unknown"
        if hasattr(voice_client, 'stop'):
            voice_client.stop()
        
        embed = discord.Embed(
            title="⏭️ Lagu Diskip",
            description=f"**{current_song}**",
            color=0xffaa00
        )
        await interaction.response.send_message(embed=embed)
    else:
        if hasattr(voice_client, 'stop'):
            voice_client.stop()
        await interaction.response.send_message("⏭️ Lagu berhasil diskip.")


@bot.tree.command(name='leave', description='Bot keluar dari voice channel')
async def leave(interaction: discord.Interaction):
    voice_client = interaction.guild.voice_client if interaction.guild else None
    guild_id = interaction.guild.id if interaction.guild else 0

    if not voice_client:
        await interaction.response.send_message("❌ Bot tidak sedang terhubung ke voice channel.", ephemeral=True)
        return

    # Stop music player if exists
    if guild_id in music_players:
        del music_players[guild_id]

    await voice_client.disconnect()  # type: ignore
    embed = discord.Embed(
        title="👋 Bot Keluar",
        description="Bot berhasil keluar dari voice channel.",
        color=0xff0000
    )
    await interaction.response.send_message(embed=embed)


# ---------- AUTO EXPORT ----------
async def auto_export_gaji():
    await bot.wait_until_ready()
    channel = bot.get_channel(EXPORT_CHANNEL_ID)
    while not bot.is_closed():
        now = datetime.now()
        # Export setiap Senin jam 00:00
        if now.weekday() == 0 and now.hour == 0 and now.minute == 0:
            data = load_data()
            gaji_data = load_gaji()
            if data:
                backup_data()

                filename = f"laporan_gaji_auto_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                filepath = os.path.join(EXPORT_DIR, filename)

                workbook = xlsxwriter.Workbook(filepath)
                worksheet = workbook.add_worksheet('Laporan Gaji')

                header_format = workbook.add_format({
                    'bold': True,
                    'bg_color': '#D3D3D3',
                    'border': 1
                })
                money_format = workbook.add_format({'num_format': '$#,##0.00'})

                headers = [
                    "Nama Discord", "Nama IC", "Faction", "Rank", "Hari Duty",
                    "Gaji Perhari", "Total Gaji"
                ]
                for col, header in enumerate(headers):
                    worksheet.write(0, col, header, header_format)

                sorted_data = sort_data_by_faction_and_duty(data, gaji_data)

                current_faction = None
                row = 1
                total_semua = 0

                for uid, info in sorted_data:
                    nama_discord = info["name"]
                    nama_ic = info.get("ic_name", "-")
                    faction = info["faction"].lower()
                    rank = info.get("rank", 1)
                    jumlah_hari = len(info.get("duties", []))
                    total_7_hari = int(
                        gaji_data.get(faction, {}).get(str(rank), 0))
                    gaji_perhari = total_7_hari / 7
                    total = gaji_perhari * jumlah_hari

                    if faction != current_faction:
                        worksheet.write(row, 0, faction.upper(), header_format)
                        row += 1
                        current_faction = faction

                    worksheet.write(row, 0, nama_discord)
                    worksheet.write(row, 1, nama_ic)
                    worksheet.write(row, 2, faction.capitalize())
                    worksheet.write(row, 3, rank)
                    worksheet.write(row, 4, jumlah_hari)
                    worksheet.write(row, 5, gaji_perhari, money_format)
                    worksheet.write(row, 6, total, money_format)

                    total_semua += total
                    row += 1

                worksheet.write(row, 5, "TOTAL:", header_format)
                worksheet.write(row, 6, total_semua, money_format)

                for col in range(len(headers)):
                    worksheet.set_column(col, col, 18)

                workbook.close()

                if channel and isinstance(
                        channel, (discord.TextChannel, discord.VoiceChannel,
                                  discord.DMChannel, discord.GroupChannel)):
                    await channel.send(
                        f"📊 **Laporan Gaji Otomatis**\n"
                        f"📅 Tanggal: {datetime.now().strftime('%d-%m-%Y')}\n"
                        f"💰 Total: ${total_semua:,}",
                        file=discord.File(filepath))

                    # ✅ Reset hanya duties, rank/ic_name/faction tetap aman
                    for uid in data:
                        data[uid]["duties"] = []
                    save_data(data)

                    await channel.send(
                        "✅ Data duty sudah direset setelah export otomatis.")
                else:
                    # ✅ Reset hanya duties, rank/ic_name/faction tetap aman (fallback)
                    for uid in data:
                        data[uid]["duties"] = []
                    save_data(data)
                    logger.warning(
                        "Cannot send to export channel - channel not found or not messageable"
                    )

        await discord.utils.sleep_until(
            datetime.now().replace(second=0, microsecond=0) +
            timedelta(minutes=1))

        await asyncio.sleep(7 * 24 * 60 * 60)


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("⚠️ Argumen kurang. Gunakan `!help` untuk bantuan.")
    elif isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ Kamu tidak memiliki izin untuk command ini.")
    elif isinstance(error, commands.CommandNotFound):
        return
    else:
        logger.error(f"Command error: {error}")
        await ctx.send("❌ Terjadi kesalahan pada command.")


if __name__ == "__main__":
    try:
        bot.run(TOKEN)
    except discord.LoginFailure:
        logger.error("❌ Token Discord tidak valid!")
    except Exception as e:
        logger.error(f"❌ Error saat menjalankan bot: {e}")
