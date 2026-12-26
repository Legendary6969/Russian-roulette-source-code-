

# scroll down to setup Russian roulette bot 

import os
import json
import random
import asyncio
import logging
import re
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Tuple, List, Dict, Union

import discord
from discord.ext import commands, tasks
from discord.ui import View, Button, Modal, TextInput
from discord import HTTPException

# External modules expected to exist in your environment
from database import ShardedDatabase as Database
from game_manager import GameManager
from stats_manager import StatsManager
from ui_components import UIComponents
from utils import Utils

# Optional fallbacks
try:
    from rps_roulette import RPSRouletteGame
except Exception:
    RPSRouletteGame = None

try:
    from roulette_game import RouletteGame
except Exception:
    RouletteGame = None

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("roulette-bot")

# configuration - setup your info here
TOKEN = os.environ.get("BOT_TOKEN", "SET_BOT_TOKEN_HERE")
OWNER_ID = int(os.environ.get("BOT_OWNER_ID", "SET_OWNER_ID"))
ADMIN_IDS = [int(x) for x in os.environ.get("BOT_ADMIN_IDS", "SET_ADMIN_ID").split(",") if x]
REPORT_CHANNEL_ID = int(os.environ.get("REPORT_CHANNEL_ID", "SET_REPORT_CHANNEL_ID"))

LOG_CHANNEL_ID = int(os.environ.get("LOG_CHANNEL_ID", "SET_LOG_ID"))

# Helpers 
def is_bot_id(pid):
    return isinstance(pid, str) and pid.startswith("BOT_")

def to_int_if_possible(val):
    try:
        return int(val)
    except Exception:
        return None

def id_equals(a, b):
    try:
        return int(a) == int(b)
    except Exception:
        return str(a) == str(b)

def is_admin_user(user_id: int) -> bool:
    if OWNER_ID and user_id == OWNER_ID:
        return True
    if user_id in ADMIN_IDS:
        return True
    return False

async def safe_defer(interaction: discord.Interaction, ephemeral: bool = False):
    try:
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=ephemeral)
    except Exception:
        return

async def jitter_sleep(base=0.8, jitter=0.5):
    await asyncio.sleep(base + random.random() * jitter)

def format_username(user: Optional[discord.abc.User]) -> str:
    if not user:
        return "Unknown"
    try:
        return f"{user.name}#{user.discriminator}"
    except Exception:
        try:
            return user.name
        except Exception:
            return str(user)

# under rework 
async def log_error_to_channel(error_msg: str, user_id: Optional[int] = None, guild_id: Optional[int] = None, command: str = "unknown"):
    """Log errors to the error channel with details (does NOT DM users)."""
    try:
        ch = bot.get_channel(ERROR_LOG_CHANNEL_ID)
        if not ch:
            logger.error(f"Error channel {ERROR_LOG_CHANNEL_ID} not found. Error:\n{error_msg}")
            return
        embed = discord.Embed(
            title="⚠️ Bot Error Detected",
            description=(error_msg[:2000] if error_msg else "No message"),
            color=discord.Color.red(),
            timestamp=datetime.utcnow()
        )
        if user_id:
            embed.add_field(name="User ID", value=str(user_id), inline=True)
        if guild_id:
            embed.add_field(name="Server ID", value=str(guild_id), inline=True)
        embed.add_field(name="Command/Handler", value=command, inline=True)
        try:
            await ch.send(embed=embed)
        except discord.Forbidden:
            logger.error(f"Missing permissions to send error log to channel {ERROR_LOG_CHANNEL_ID}")
        except Exception as e:
            logger.error(f"Failed to send error log: {e}")
    except Exception as e:
        logger.error(f"Error in log_error_to_channel: {e}")

# interactions
async def safe_interaction_reply(interaction: discord.Interaction, content: Optional[str] = None, *, embed: Optional[discord.Embed] = None, ephemeral: bool = True, view: Optional[View] = None):
    """
    Try to reply to an interaction safely. If missing permissions in the channel, send an ephemeral response
    if possible; otherwise log the error to the error channel. This function WILL NOT DM users.
    """
    try:
        # If response not done, try to send a response
        if not interaction.response.is_done():
            try:
                await interaction.response.send_message(content=content, embed=embed, ephemeral=ephemeral, view=view)
                return
            except discord.Forbidden:
                # Can't send message in channel — try ephemeral response (may also be forbidden)
                try:
                    await interaction.response.send_message(content="❌ Bot lacks permission to send messages in this channel.", ephemeral=True)
                    return
                except Exception:
                    # Fallthrough to followup/log
                    pass
            except Exception:
                # Fallthrough to followup
                pass

        # If response already done, try followup
        try:
            await interaction.followup.send(content=content, embed=embed, ephemeral=ephemeral, view=view)
            return
        except discord.Forbidden:
            # Can't send followup
            pass
        except Exception:
            pass

        # If nothing works, log to error channel
        await log_error_to_channel("Bot lacks permissions to notify user in channel and cannot send an ephemeral/followup.", user_id=getattr(interaction.user, "id", None), guild_id=getattr(interaction.guild, "id", None), command="safe_interaction_reply")
    except Exception as e:
        logger.exception("safe_interaction_reply failure")
        try:
            await log_error_to_channel(str(e), user_id=getattr(interaction.user, "id", None), guild_id=getattr(interaction.guild, "id", None), command="safe_interaction_reply")
        except Exception:
            pass

#  Health check system
class HealthCheckView(View):
    def __init__(self):
        super().__init__(timeout=None)
        check_btn = Button(label="✅ Check Bot Health", style=discord.ButtonStyle.success, custom_id="health_check_btn")
        check_btn.callback = self.check_health
        self.add_item(check_btn)
    
    async def check_health(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            embed = discord.Embed(
                title="🏥 Bot Health Check",
                color=discord.Color.green(),
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Bot Status", value="✅ Online & Responsive", inline=False)
            try:
                bot.db.get_user_stats(1)
                embed.add_field(name="Database", value="✅ Connected", inline=True)
            except Exception:
                embed.add_field(name="Database", value="❌ Connection Failed", inline=True)
            try:
                if hasattr(bot.game_manager, "_local_games"):
                    active_games = len(bot.game_manager._local_games)
                    embed.add_field(name="Active Games", value=f"{active_games} game(s)", inline=True)
            except Exception:
                embed.add_field(name="Active Games", value="⚠️ Unable to check", inline=True)
            embed.add_field(name="Shards", value=f"{bot.shard_count or 1} shard(s)", inline=True)
            try:
                uptime = datetime.utcnow() - bot.startup_time
                hours, remainder = divmod(int(uptime.total_seconds()), 3600)
                minutes, seconds = divmod(remainder, 60)
                embed.add_field(name="Uptime", value=f"{hours}h {minutes}m {seconds}s", inline=True)
            except Exception:
                embed.add_field(name="Uptime", value="⚠️ Unable to calculate", inline=True)
            embed.set_footer(text="All systems operational")
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            logger.exception("health_check error")
            await log_error_to_channel(str(e), user_id=interaction.user.id if interaction.user else None, guild_id=interaction.guild.id if interaction.guild else None, command="health_check")
            try:
                await interaction.followup.send("❌ Error performing health check.", ephemeral=True)
            except Exception:
                pass

#  Match & broadcast helpers
def get_match_channel(match, guild_id: Optional[int] = None) -> Optional[discord.TextChannel]:
    try:
        match_id = getattr(match, "match_id", None)
        if match_id is None:
            ch_id = getattr(match, "_initial_channel_id", None)
            if ch_id:
                return bot.get_channel(ch_id)
            return None
        entries = bot.match_status_messages.get(match_id, {}) or {}
        if guild_id is not None:
            entry = entries.get(guild_id)
            if not entry:
                return None
            channel_id, _ = entry
            return bot.get_channel(channel_id)
        ch_id = getattr(match, "_initial_channel_id", None)
        if ch_id:
            return bot.get_channel(ch_id)
        for (_gid, (channel_id, _msg_id)) in entries.items():
            ch = bot.get_channel(channel_id)
            if ch:
                return ch
    except Exception:
        logger.exception("get_match_channel failed")
    return None

async def broadcast_match_text(match, text: str):
    try:
        match_id = getattr(match, "match_id", None)
        if match_id is None:
            return
        entries = bot.match_status_messages.get(match_id, {}) or {}
        for gid, (channel_id, _message_id) in list(entries.items()):
            ch = bot.get_channel(channel_id)
            if not ch:
                bot.match_status_messages.get(match_id, {}).pop(gid, None)
                continue
            if not getattr(ch, "guild", None) or ch.guild.id != gid:
                continue
            try:
                await post_to_channel(ch, content=text)
            except Exception:
                logger.exception("broadcast_match_text failed for guild %s", gid)
    except Exception:
        logger.exception("broadcast_match_text general failure")

# uh idk what to call this 
async def post_to_channel(
    channel: Optional[discord.abc.Messageable],
    content: Optional[str] = None,
    *,
    embed: Optional[discord.Embed] = None,
    view: Optional[View] = None,
    allowed_mentions: Optional[discord.AllowedMentions] = None,
    retries: int = 3,
):
    if channel is None:
        return None
    attempt = 0
    while attempt < retries:
        try:
            return await channel.send(content=content, embed=embed, view=view, allowed_mentions=allowed_mentions)
        except discord.Forbidden:
            # Missing permissions log and return None
            logger.warning(f"Missing permissions to send message in channel {getattr(channel, 'id', 'unknown')}")
            await log_error_to_channel(f"Missing permissions to send message in channel {getattr(channel, 'id', 'unknown')}", guild_id=getattr(channel, "guild", None).id if getattr(channel, "guild", None) else None, command="post_to_channel")
            return None
        except HTTPException as e:
            attempt += 1
            backoff = 1 + attempt * 1.5
            logger.warning(f"post_to_channel HTTPException (attempt {attempt}/{retries}): {e}. Backing off {backoff}s")
            await asyncio.sleep(backoff)
        except Exception as e:
            logger.exception(f"post_to_channel unexpected error: {e}")
            await log_error_to_channel(traceback.format_exc(), command="post_to_channel")
            return None
    logger.error("post_to_channel failed after retries")
    return None

async def post_to_multiple_channels(channels: List[discord.abc.Messageable], content: Optional[str] = None, *, embed: Optional[discord.Embed] = None, view: Optional[View] = None):
    sent = []
    seen = set()
    for ch in channels:
        if not ch:
            continue
        cid = getattr(ch, "id", None)
        if cid in seen:
            continue
        seen.add(cid)
        try:
            msg = await post_to_channel(ch, content=content, embed=embed, view=view)
        except Exception:
            msg = None
        if msg:
            sent.append((ch, msg))
    return sent

# Rank / points helpers 
def calculate_rank(points: int) -> str:
    ranks = [
        (4000, "The Last Man Standing"),
        (3000, "Legendary Rank"),
        (2600, "Global Elite"),
        (2250, "Elite 3"),
        (2000, "Elite 2"),
        (1750, "Elite 1"),
        (1500, "Diamond 3"),
        (1300, "Diamond 2"),
        (1000, "Diamond 1"),
        (800, "Gold 3"),
        (600, "Gold 2"),
        (500, "Gold 1"),
        (300, "Silver 3"),
        (200, "Silver 2"),
        (100, "Silver 1"),
        (60, "Bronze 3"),
        (30, "Bronze 2"),
        (10, "Bronze 1"),
        (0, "Unranked"),
    ]
    for min_p, name in ranks:
        if points >= min_p:
            return name
    return "Unranked"

def calculate_points_gained(win_streak: int) -> int:
    base = random.randint(10, 20)
    bonus = min(win_streak, 15)
    return base + bonus

def calculate_points_lost(loser_points: int, winner_points: int) -> int:
    base = 5
    if loser_points > winner_points:
        diff = (loser_points - winner_points) // 100
        return base + min(diff, 10)
    return base

#  Wintrade detection 
MENTION_RE = re.compile(r"<@!?(\d+)>")
SELF_SHOT_KEYWORDS = [
    "you shot yourself",
    "shot yourself",
    "self hit",
    "self-hit",
    "shot themself",
    "shoot themself",
    "decides to shoot themself",
    "shoots themself",
    "shot itself",
]

def _normalize_user_key(k):
    if isinstance(k, int):
        return k
    if isinstance(k, str) and k.isdigit():
        return int(k)
    return k

def parse_self_shots_from_log(game_log) -> dict:
    counts = {}
    if not game_log:
        return counts
    for entry in game_log:
        try:
            if not isinstance(entry, str):
                entry = str(entry)
            low = entry.lower()
            if any(kw in low for kw in SELF_SHOT_KEYWORDS):
                m = MENTION_RE.search(entry)
                if m:
                    uid = int(m.group(1))
                    counts[uid] = counts.get(uid, 0) + 1
                else:
                    counts["unknown_self"] = counts.get("unknown_self", 0) + 1
        except Exception:
            continue
    normalized = {}
    for k, v in counts.items():
        nk = _normalize_user_key(k)
        normalized[nk] = normalized.get(nk, 0) + v
    return normalized

async def detect_wintrading(match) -> Tuple[Optional[int], int]:
    try:
        gm = getattr(bot, "game_manager", None)
        if gm and hasattr(gm, "check_wintrading"):
            try:
                res = gm.check_wintrading(match)
                if res:
                    if isinstance(res, tuple) and len(res) >= 2:
                        user, cnt = res[0], res[1]
                        user_int = to_int_if_possible(user) or (user if isinstance(user, str) else None)
                        if isinstance(user_int, int) and int(cnt) >= 3:
                            return int(user_int), int(cnt)
            except Exception:
                logger.exception("game_manager.check_wintrading failed")
    except Exception:
        pass
    try:
        if hasattr(match, "self_shot_counts") and isinstance(match.self_shot_counts, dict) and match.self_shot_counts:
            normalized = {}
            for k, v in match.self_shot_counts.items():
                nk = _normalize_user_key(k)
                normalized[nk] = normalized.get(nk, 0) + int(v)
            for k, v in normalized.items():
                if isinstance(k, int) and v >= 3:
                    return k, v
            int_items = [(k, v) for k, v in normalized.items() if isinstance(k, int)]
            if int_items:
                user, cnt = max(int_items, key=lambda kv: kv[1])
                if cnt >= 3:
                    return user, cnt
    except Exception:
        logger.exception("match.self_shot_counts parse failed")
    try:
        parsed = parse_self_shots_from_log(getattr(match, "game_log", []) or [])
        if parsed:
            int_items = [(k, v) for k, v in parsed.items() if isinstance(k, int) and v >= 3]
            if int_items:
                user, cnt = max(int_items, key=lambda kv: kv[1])
                return user, cnt
    except Exception:
        logger.exception("parse_self_shots_from_log failed")
    return None, 0

#  Helper: robust cleanup
async def _cleanup_competitive_match_resources(match):
    try:
        gm = getattr(bot, "game_manager", None)
        if gm:
            try:
                if hasattr(gm, "end_competitive_match"):
                    try:
                        gm.end_competitive_match(getattr(match, "match_id", match))
                    except Exception:
                        try:
                            gm.end_competitive_match(match)
                        except Exception:
                            pass
            except Exception:
                pass
            remove_names = ("remove_from_queue", "leave_competitive_queue", "remove_player_from_queue", "remove_competitive_player", "cancel_competitive_match", "remove_competitive_queue")
            for name in remove_names:
                fn = getattr(gm, name, None)
                if callable(fn):
                    try:
                        p1 = to_int_if_possible(getattr(match, "player1_id", None)) or getattr(match, "player1_id", None)
                        p2 = to_int_if_possible(getattr(match, "player2_id", None)) or getattr(match, "player2_id", None)
                        try:
                            if p1 is not None:
                                fn(p1)
                        except Exception:
                            pass
                        try:
                            if p2 is not None:
                                fn(p2)
                        except Exception:
                            pass
                    except Exception:
                        pass
    except Exception:
        logger.exception("cleanup_competitive_match_resources")
    try:
        for pid in (getattr(match, "player1_id", None), getattr(match, "player2_id", None)):
            if pid is None:
                continue
            intpid = to_int_if_possible(pid)
            if intpid is not None:
                bot.competitive_active_users.discard(intpid)
            bot.competitive_active_users.discard(pid)
    except Exception:
        logger.exception("discard active users")

#  Bot Class
class ShardedBot(commands.AutoShardedBot):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.db = Database()
        self.game_manager = GameManager(self.db)
        try:
            if not hasattr(self.game_manager, "_local_games"):
                self.game_manager._local_games = {}
        except Exception:
            self.game_manager._local_games = {}
        self.stats_manager = StatsManager(self.db)
        self.ui = UIComponents()
        self.utils = Utils()
        self._ensure_game_manager_fallbacks()
        self.last_command_channels: Dict[int, int] = {}
        self.last_command_channels_user: Dict[tuple[int, int], int] = {}
        self.user_channel_file = Path("user_channels.json")
        self._load_user_channels()
        self.banned_users = self._load_bans()
        self.competitive_active_users = set()
        self.matchmaking_lock = asyncio.Lock()
        self.afk_report_messages = {}
        self.wintrade_report_messages = {}
        self.match_status_messages: Dict[int, Dict[int, Tuple[int, int]]] = {}
        self.startup_time = datetime.utcnow()

    async def handle_join_game(self, interaction: discord.Interaction):
        return await handle_join_game(interaction)

    async def handle_start_game(self, interaction: discord.Interaction):
        return await handle_start_game(interaction)

    async def handle_pull_trigger(self, interaction: discord.Interaction):
        return await handle_pull_trigger(interaction)

    async def handle_quit_game(self, interaction: discord.Interaction):
        return await handle_quit_game(interaction)

    async def handle_rps_choice(self, interaction: discord.Interaction, choice: Optional[str] = None):
        return await handle_rps_choice(interaction, choice)

    async def handle_shoot_roulette(self, interaction: discord.Interaction):
        return await handle_shoot_roulette(interaction)

    def _ensure_game_manager_fallbacks(self):
        gm = getattr(self, "game_manager", None)
        if gm is None:
            return
        if not hasattr(gm, "_local_games"):
            gm._local_games = {}
        if not hasattr(gm, "get_game"):
            def _get_game(channel_id):
                return gm._local_games.get(channel_id)
            gm.get_game = _get_game
        if not hasattr(gm, "create_roulette_game") and RouletteGame is not None:
            def _create_roulette_game(channel_id, guild_id, creator_id, mode="normal", max_players=6):
                game = RouletteGame(channel_id, guild_id, creator_id, mode, max_players)
                gm._local_games[channel_id] = game
                return game
            gm.create_roulette_game = _create_roulette_game
        if not hasattr(gm, "create_rps_roulette_game") and RPSRouletteGame is not None:
            def _create_rps_roulette_game(channel_id, guild_id, creator_id, mode="normal"):
                game = RPSRouletteGame(channel_id, guild_id, creator_id, mode)
                gm._local_games[channel_id] = game
                return game
            gm.create_rps_roulette_game = _create_rps_roulette_game
        if not hasattr(gm, "resolve_rps_round"):
            def _resolve_rps_round(channel_id):
                game = gm._local_games.get(channel_id)
                if game and hasattr(game, "resolve_rps_round"):
                    return game.resolve_rps_round()
                return None
            gm.resolve_rps_round = _resolve_rps_round
        if not hasattr(gm, "pull_trigger"):
            def _pull_trigger(channel_id, user_id=None):
                game = gm._local_games.get(channel_id)
                if game and hasattr(game, "pull_trigger"):
                    try:
                        return game.pull_trigger(user_id) if user_id is not None else game.pull_trigger()
                    except TypeError:
                        try:
                            return game.pull_trigger()
                        except Exception:
                            return None
                return None
            gm.pull_trigger = _pull_trigger
        if not hasattr(gm, "end_game"):
            def _end_game(channel_id):
                game = gm._local_games.pop(channel_id, None)
                if game:
                    try:
                        game.state = "ended"
                    except Exception:
                        pass
                return True
            gm.end_game = _end_game
        if not hasattr(gm, "mark_player_eliminated"):
            def _mark_player_eliminated(channel_id, user_id):
                game = gm._local_games.get(channel_id)
                if not game:
                    return False
                try:
                    if hasattr(game, "eliminated_players"):
                        game.eliminated_players.append(user_id)
                    if hasattr(game, "players") and user_id in game.players:
                        try:
                            game.players.remove(user_id)
                        except Exception:
                            pass
                    if hasattr(game, "state"):
                        game.state = "ended"
                    return True
                except Exception:
                    return False
            gm.mark_player_eliminated = _mark_player_eliminated
        if not hasattr(gm, "shoot_roulette"):
            def _shoot_roulette(channel_id):
                game = gm._local_games.get(channel_id)
                if game and hasattr(game, "shoot_roulette"):
                    return game.shoot_roulette()
                if game and hasattr(game, "shoot"):
                    return game.shoot()
                return None
            gm.shoot_roulette = _shoot_roulette

    def _load_user_channels(self):
        if not self.user_channel_file.exists():
            self.last_command_channels_user = {}
            return
        try:
            with self.user_channel_file.open("r") as fh:
                data = json.load(fh)
                parsed = {}
                for k, v in data.items():
                    try:
                        parts = k.split(":")
                        if len(parts) != 2:
                            continue
                        ui = int(parts[0]); gi = int(parts[1])
                        parsed[(ui, gi)] = int(v)
                    except Exception:
                        continue
                self.last_command_channels_user = parsed
        except Exception:
            logger.exception("load user channels")
            self.last_command_channels_user = {}

    def _save_user_channels(self):
        try:
            serial = {f"{k[0]}:{k[1]}": v for k, v in self.last_command_channels_user.items()}
            with self.user_channel_file.open("w") as fh:
                json.dump(serial, fh)
        except Exception:
            logger.exception("save user channels")

    def _load_bans(self):
        f = Path("banned_users.json")
        if not f.exists():
            return {}
        try:
            with f.open() as fh:
                return json.load(fh)
        except Exception:
            logger.exception("load bans")
            return {}

    def save_bans(self):
        try:
            with open("banned_users.json", "w") as fh:
                json.dump(self.banned_users, fh, indent=2, default=str)
        except Exception:
            logger.exception("save bans")

    def is_user_banned(self, user_id):
        s = str(user_id)
        if s not in self.banned_users:
            return False
        info = self.banned_users[s]
        bu = info.get("banned_until")
        if bu:
            try:
                if isinstance(bu, str) and 'T' in bu:
                    bu_dt = datetime.fromisoformat(bu.replace("Z", "+00:00"))
                else:
                    bu_dt = datetime.fromtimestamp(float(bu))
                if datetime.utcnow() > bu_dt:
                    del self.banned_users[s]
                    self.save_bans()
                    return False
            except Exception:
                return True
        return True

    def ban_user(self, user_id, reason, duration_days, banned_by, points_deduction=0):
        s = str(user_id)
        now = datetime.utcnow()
        until = (now + timedelta(days=duration_days)).isoformat() if duration_days and duration_days > 0 else None
        self.banned_users[s] = {
            "reason": reason,
            "banned_at": now.isoformat(),
            "banned_until": until,
            "banned_by": banned_by,
            "points_deduction": points_deduction
        }
        self.save_bans()
        try:
            intuid = to_int_if_possible(user_id)
            if intuid is not None and points_deduction > 0:
                self.db.deduct_points_percentage(intuid, points_deduction)
        except Exception:
            logger.exception("deduct points on ban")
        try:
            asyncio.create_task(self._async_log_ban(user_id, reason, duration_days, banned_by, points_deduction))
        except Exception:
            logger.exception("schedule ban log task failed")

    def unban_user(self, user_id):
        s = str(user_id)
        if s in self.banned_users:
            del self.banned_users[s]
            self.save_bans()
            return True
        return False

    async def _async_log_ban(self, user_id, reason, duration_days, banned_by, points_deduction):
        try:
            ch = self.get_channel(BAN_LOG_CHANNEL_ID)
            if not ch:
                ch = bot.get_channel(BAN_LOG_CHANNEL_ID)
            user_obj = await self.get_user_safely(user_id)
            banned_by_user = await self.get_user_safely(banned_by)
            title = "🔨 User Banned"
            embed = discord.Embed(title=title, color=discord.Color.red(), timestamp=datetime.utcnow())
            embed.add_field(name="User", value=f"{format_username(user_obj)} ({user_id})", inline=False)
            embed.add_field(name="Banned by", value=f"{format_username(banned_by_user)} ({banned_by})", inline=True)
            embed.add_field(name="Duration (days)", value=str(duration_days), inline=True)
            embed.add_field(name="Reason", value=reason or "No reason provided", inline=False)
            embed.add_field(name="Points Deduction", value=f"{points_deduction}%", inline=True)
            try:
                if ch:
                    await post_to_channel(ch, embed=embed)
            except Exception:
                logger.exception("posting ban log failed")
        except Exception:
            logger.exception("_async_log_ban failed")

    async def get_user_safely(self, user_id: int, guild: Optional[discord.Guild] = None):
        try:
            user = self.get_user(user_id)
            if user:
                return user
            return await self.fetch_user(user_id)
        except Exception:
            return None

    async def setup_hook(self):
        await self.tree.sync()
        self.add_view(AFKReportAdminView())
        self.add_view(WinTradeAdminView())
        self.add_view(HealthCheckView())

# ======= Instantiate bot =======
intents = discord.Intents.default()
# If you need member-related features, enable members intent here and in the dev portal:
# intents.members = True
bot = ShardedBot(command_prefix=commands.when_mentioned_or("-"), intents=intents, shard_count=1)

# competitive 
class CompetitiveGameView(View):
    def __init__(self, match_id, current_player_id, viewer_user_id: Optional[int] = None):
        super().__init__(timeout=None)
        self.match_id = match_id
        self.current_player_id = current_player_id
        self.viewer_user_id = viewer_user_id
        # Allow shooting only if viewer equals current player
        can_shoot = id_equals(current_player_id, viewer_user_id) if viewer_user_id is not None else False
        shoot_opponent = Button(label="🔫 Shoot Opponent", style=discord.ButtonStyle.danger, custom_id=f"shoot_opponent_{match_id}")
        shoot_self = Button(label="💔 Shoot Yourself", style=discord.ButtonStyle.primary, custom_id=f"shoot_self_{match_id}")
        report_afk = Button(label="⚠️ Report AFK", style=discord.ButtonStyle.secondary, custom_id=f"report_afk_{match_id}")
        shoot_opponent.disabled = not can_shoot
        shoot_self.disabled = not can_shoot
        shoot_opponent.callback = self.shoot_opponent_callback
        shoot_self.callback = self.shoot_self_callback
        report_afk.callback = self.report_afk_callback
        self.add_item(shoot_opponent)
        self.add_item(shoot_self)
        self.add_item(report_afk)

    async def shoot_opponent_callback(self, interaction: discord.Interaction):
        await handle_competitive_action(interaction, f"shoot_opponent_{self.match_id}")

    async def shoot_self_callback(self, interaction: discord.Interaction):
        await handle_competitive_action(interaction, f"shoot_self_{self.match_id}")

    async def report_afk_callback(self, interaction: discord.Interaction):
        await handle_competitive_action(interaction, f"report_afk_{self.match_id}")

class AFKReportAdminView(View):
    def __init__(self):
        super().__init__(timeout=None)
        act = Button(label="✅ Action", style=discord.ButtonStyle.success, custom_id="afk_admin_action")
        noact = Button(label="❌ No Action", style=discord.ButtonStyle.danger, custom_id="afk_admin_noaction")
        act.callback = self.action_cb
        noact.callback = self.no_action_cb
        self.add_item(act)
        self.add_item(noact)

    async def action_cb(self, interaction: discord.Interaction):
        try:
            if not is_admin_user(interaction.user.id):
                await interaction.response.send_message("You are not authorized.", ephemeral=True)
                return
            await interaction.response.send_message("Choose action:", view=AFKActionChoiceView(interaction.message.id), ephemeral=True)
        except Exception as e:
            logger.exception("AFKReportAdminView action_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="afk_admin_action")
            try:
                await interaction.response.send_message("❌ Error processing action.", ephemeral=True)
            except Exception:
                pass

    async def no_action_cb(self, interaction: discord.Interaction):
        try:
            if not is_admin_user(interaction.user.id):
                await interaction.response.send_message("You are not authorized.", ephemeral=True)
                return
            msg_id = interaction.message.id
            meta = bot.afk_report_messages.get(msg_id)
            reporter_id = meta.get("reporter_id") if meta else None
            try:
                ch = bot.get_channel(REPORT_CHANNEL_ID)
                orig = await ch.fetch_message(msg_id)
                embed = orig.embeds[0] if orig.embeds else None
                if embed:
                    new = embed.copy()
                    new.color = discord.Color.red()
                    new.set_footer(text="Report: No action taken")
                    await orig.edit(embed=new, view=None)
            except Exception:
                logger.exception("afk no action embed edit")
            try:
                if reporter_id:
                    r = await bot.get_user_safely(reporter_id)
                    if r:
                        await r.send("After a careful review we have decided to not action your AFK report.")
            except Exception:
                pass
            await interaction.response.send_message("Marked as no action and reporter notified.", ephemeral=True)
        except Exception as e:
            logger.exception("AFKReportAdminView no_action_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="afk_admin_noaction")
            try:
                await interaction.response.send_message("❌ Error processing action.", ephemeral=True)
            except Exception:
                pass

class AFKActionChoiceView(View):
    def __init__(self, report_msg_id):
        super().__init__(timeout=30)
        self.report_msg_id = report_msg_id
        warn = Button(label="⚠️ Warn", style=discord.ButtonStyle.primary, custom_id=f"afk_warn_{report_msg_id}")
        ban = Button(label="🔨 Ban", style=discord.ButtonStyle.danger, custom_id=f"afk_ban_{report_msg_id}")
        warn.callback = self.warn_cb
        ban.callback = self.ban_cb
        self.add_item(warn)
        self.add_item(ban)

    async def warn_cb(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(AFKWarnModal(self.report_msg_id))
        except Exception as e:
            logger.exception("warn_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="afk_warn")

    async def ban_cb(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(AFKBanModal(self.report_msg_id))
        except Exception as e:
            logger.exception("ban_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="afk_ban")

class AFKWarnModal(Modal, title="Warn User"):
    def __init__(self, report_msg_id):
        super().__init__()
        self.report_msg_id = report_msg_id
        self.reason = TextInput(label="Warning Reason", placeholder="Enter warning reason...", required=True, max_length=200)
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            meta = bot.afk_report_messages.get(self.report_msg_id)
            if not meta:
                await interaction.followup.send("Report metadata missing.", ephemeral=True)
                return
            reporter_id = meta.get("reporter_id")
            reported_id = meta.get("reported_id")
            try:
                int_rep = to_int_if_possible(reported_id)
                if int_rep is not None:
                    u = await bot.get_user_safely(int_rep)
                    if u:
                        emb = discord.Embed(title="⚠️ You received a warning", color=discord.Color.orange())
                        emb.add_field(name="Reason", value=self.reason.value, inline=False)
                        emb.add_field(name="Banned by", value=interaction.user.mention, inline=False)
                        await u.send(embed=emb)
            except Exception:
                logger.exception("dm reported warn")
            try:
                ch = bot.get_channel(REPORT_CHANNEL_ID)
                orig = await ch.fetch_message(self.report_msg_id)
                embed = orig.embeds[0] if orig.embeds else None
                if embed:
                    new = embed.copy()
                    new.color = discord.Color.green()
                    new.set_footer(text=f"Report actioned: Warn - {self.reason.value}")
                    await orig.edit(embed=new, view=None)
            except Exception:
                logger.exception("afk warn embed edit")
            try:
                r = await bot.get_user_safely(reporter_id)
                if r:
                    await r.send("Your AFK report has been actioned.")
            except Exception:
                pass
            await interaction.followup.send("✅ Warning applied and reporter notified.", ephemeral=True)
        except Exception as e:
            logger.exception("AFKWarnModal on_submit error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="afk_warn_submit")
            try:
                await interaction.followup.send("❌ Error applying warning.", ephemeral=True)
            except Exception:
                pass

class AFKBanModal(Modal, title="Ban User"):
    def __init__(self, report_msg_id):
        super().__init__()
        self.report_msg_id = report_msg_id
        self.reason = TextInput(label="Ban Reason", placeholder="Enter ban reason...", required=True, max_length=200)
        self.duration = TextInput(label="Duration (days)", placeholder="0 for permanent", required=True, default="0")
        self.points = TextInput(label="Points Deduction (%)", placeholder="0-100", required=False, default="0")
        self.add_item(self.reason)
        self.add_item(self.duration)
        self.add_item(self.points)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            meta = bot.afk_report_messages.get(self.report_msg_id)
            if not meta:
                await interaction.followup.send("Report metadata missing.", ephemeral=True)
                return
            reporter_id = meta.get("reporter_id")
            reported_id = meta.get("reported_id")
            try:
                days = int(self.duration.value)
            except Exception:
                days = 0
            try:
                pd = int(self.points.value) if self.points.value else 0
            except Exception:
                pd = 0
            try:
                int_rep = to_int_if_possible(reported_id)
                if int_rep is not None:
                    bot.ban_user(int_rep, self.reason.value, days, interaction.user.id, points_deduction=pd)
                    try:
                        u = await bot.get_user_safely(int_rep)
                        if u:
                            emb = discord.Embed(title="🔨 You were banned", color=discord.Color.red())
                            emb.add_field(name="Reason", value=self.reason.value, inline=False)
                            emb.add_field(name="Duration", value=(f"{days} day(s)" if days > 0 else "Permanent"), inline=False)
                            emb.add_field(name="Banned by", value=interaction.user.mention, inline=False)
                            await u.send(embed=emb)
                    except Exception:
                        pass
            except Exception:
                logger.exception("afk ban apply")
            try:
                ch = bot.get_channel(REPORT_CHANNEL_ID)
                orig = await ch.fetch_message(self.report_msg_id)
                embed = orig.embeds[0] if orig.embeds else None
                if embed:
                    new = embed.copy()
                    new.color = discord.Color.green()
                    new.set_footer(text=f"Report actioned: Ban - {self.reason.value}")
                    await orig.edit(embed=new, view=None)
            except Exception:
                logger.exception("afk ban embed edit")
            try:
                if reporter_id:
                    r = await bot.get_user_safely(reporter_id)
                    if r:
                        await r.send("Your AFK report has been actioned.")
            except Exception:
                pass
            await interaction.followup.send("✅ Ban applied and reporter notified.", ephemeral=True)
        except Exception as e:
            logger.exception("AFKBanModal on_submit error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="afk_ban_submit")
            try:
                await interaction.followup.send("❌ Error applying ban.", ephemeral=True)
            except Exception:
                pass

class WinTradeAdminView(View):
    def __init__(self):
        super().__init__(timeout=None)
        act = Button(label="✅ Action", style=discord.ButtonStyle.success, custom_id="wt_admin_action")
        noact = Button(label="❌ No Action", style=discord.ButtonStyle.danger, custom_id="wt_admin_noaction")
        act.callback = self.action_cb
        noact.callback = self.no_action_cb
        self.add_item(act)
        self.add_item(noact)

    async def action_cb(self, interaction: discord.Interaction):
        try:
            if not is_admin_user(interaction.user.id):
                await interaction.response.send_message("You are not authorized.", ephemeral=True)
                return
            await interaction.response.send_message("Choose action:", view=WinTradeChoiceView(interaction.message.id), ephemeral=True)
        except Exception as e:
            logger.exception("WinTradeAdminView action_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="wt_admin_action")

    async def no_action_cb(self, interaction: discord.Interaction):
        try:
            if not is_admin_user(interaction.user.id):
                await interaction.response.send_message("You are not authorized.", ephemeral=True)
                return
            msg_id = interaction.message.id
            try:
                ch = bot.get_channel(REPORT_CHANNEL_ID)
                orig = await ch.fetch_message(msg_id)
                embed = orig.embeds[0] if orig.embeds else None
                if embed:
                    new = embed.copy()
                    new.color = discord.Color.red()
                    new.set_footer(text="Wintrade report: No action taken")
                    await orig.edit(embed=new, view=None)
            except Exception:
                logger.exception("wt no action edit")
            await interaction.response.send_message("Marked no action.", ephemeral=True)
        except Exception as e:
            logger.exception("WinTradeAdminView no_action_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="wt_admin_noaction")

class WinTradeChoiceView(View):
    def __init__(self, report_msg_id):
        super().__init__(timeout=30)
        self.report_msg_id = report_msg_id
        warn = Button(label="⚠️ Warn", style=discord.ButtonStyle.primary, custom_id=f"wt_warn_{report_msg_id}")
        ban = Button(label="🔨 Ban", style=discord.ButtonStyle.danger, custom_id=f"wt_ban_{report_msg_id}")
        warn.callback = self.warn_cb
        ban.callback = self.ban_cb
        self.add_item(warn)
        self.add_item(ban)

    async def warn_cb(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(WinTradeWarnModal(self.report_msg_id))
        except Exception as e:
            logger.exception("wt warn_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="wt_warn")

    async def ban_cb(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(WinTradeBanModal(self.report_msg_id))
        except Exception as e:
            logger.exception("wt ban_cb error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="wt_ban")

class WinTradeWarnModal(Modal, title="Warn User"):
    def __init__(self, report_msg_id):
        super().__init__()
        self.report_msg_id = report_msg_id
        self.reason = TextInput(label="Warning Reason", required=True, max_length=200)
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            meta = bot.wintrade_report_messages.get(self.report_msg_id)
            uid = meta.get("user_id") if meta else None
            intuid = to_int_if_possible(uid)
            try:
                if intuid is not None:
                    u = await bot.get_user_safely(intuid)
                    if u:
                        emb = discord.Embed(title="⚠️ You received a warning", color=discord.Color.orange())
                        emb.add_field(name="Reason", value=self.reason.value, inline=False)
                        emb.add_field(name="Banned by", value=interaction.user.mention, inline=False)
                        await u.send(embed=emb)
            except Exception:
                logger.exception("wt warn dm")
            try:
                ch = bot.get_channel(REPORT_CHANNEL_ID)
                orig = await ch.fetch_message(self.report_msg_id)
                embed = orig.embeds[0] if orig.embeds else None
                if embed:
                    new = embed.copy()
                    new.color = discord.Color.green()
                    new.set_footer(text=f"Wintrade report actioned: Warn - {self.reason.value}")
                    await orig.edit(embed=new, view=None)
            except Exception:
                logger.exception("wt warn edit")
            await interaction.followup.send("✅ Warn applied.", ephemeral=True)
        except Exception as e:
            logger.exception("WinTradeWarnModal on_submit error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="wt_warn_submit")
            try:
                await interaction.followup.send("❌ Error applying warning.", ephemeral=True)
            except Exception:
                pass

class WinTradeBanModal(Modal, title="Ban User"):
    def __init__(self, report_msg_id):
        super().__init__()
        self.report_msg_id = report_msg_id
        self.reason = TextInput(label="Ban Reason", required=True, max_length=200)
        self.duration = TextInput(label="Duration (days)", required=True, default="0")
        self.points = TextInput(label="Points Deduction (%)", required=False, default="0")
        self.add_item(self.reason)
        self.add_item(self.duration)
        self.add_item(self.points)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            meta = bot.wintrade_report_messages.get(self.report_msg_id)
            uid = meta.get("user_id") if meta else None
            intuid = to_int_if_possible(uid)
            try:
                days = int(self.duration.value)
            except Exception:
                days = 0
            try:
                pd = int(self.points.value) if self.points.value else 0
            except Exception:
                pd = 0
            try:
                if intuid is not None:
                    bot.ban_user(intuid, self.reason.value, days, interaction.user.id, points_deduction=pd)
                    try:
                        u = await bot.get_user_safely(intuid)
                        if u:
                            emb = discord.Embed(title="🔨 You were banned", color=discord.Color.red())
                            emb.add_field(name="Reason", value=self.reason.value, inline=False)
                            emb.add_field(name="Duration", value=(f"{days} day(s)" if days > 0 else "Permanent"), inline=False)
                            emb.add_field(name="Banned by", value=interaction.user.mention, inline=False)
                            await u.send(embed=emb)
                    except Exception:
                        pass
            except Exception:
                logger.exception("wt ban apply")
            try:
                ch = bot.get_channel(REPORT_CHANNEL_ID)
                orig = await ch.fetch_message(self.report_msg_id)
                embed = orig.embeds[0] if orig.embeds else None
                if embed:
                    new = embed.copy()
                    new.color = discord.Color.green()
                    new.set_footer(text=f"Wintrade report actioned: Ban - {self.reason.value}")
                    await orig.edit(embed=new, view=None)
            except Exception:
                logger.exception("wt ban edit")
            await interaction.followup.send("✅ Ban applied.", ephemeral=True)
        except Exception as e:
            logger.exception("WinTradeBanModal on_submit error")
            await log_error_to_channel(str(e), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="wt_ban_submit")
            try:
                await interaction.followup.send("❌ Error applying ban.", ephemeral=True)
            except Exception:
                pass

# ======= Logging & report helpers ========
async def log_game_start(game, guild):
    try:
        lm = getattr(bot, "log_manager", None)
        log_channel = None
        if lm and hasattr(lm, "get_game_log_channel"):
            log_channel = await lm.get_game_log_channel(guild.id)
        if not log_channel and bot.last_command_channels:
            for gid, ch_id in bot.last_command_channels.items():
                ch = bot.get_channel(ch_id)
                if ch:
                    log_channel = ch
                    break
        if not log_channel:
            return
        creator = await bot.get_user_safely(getattr(game, "creator_id", None), guild)
        embed = discord.Embed(title="🎮 Game Started", description=f"**Game Type:** {getattr(game,'game_type','roulette').replace('_',' ').title()}\n**Mode:** {getattr(game,'mode','normal')}\n**Creator:** {format_username(creator) if creator else 'Unknown'}", color=discord.Color.green())
        players = [f"<@{p}>" for p in getattr(game, "players", [])]
        embed.add_field(name="Players", value="\n".join(players) if players else "None")
        await post_to_channel(log_channel, embed=embed)
    except Exception as e:
        logger.exception("log_game_start")
        await log_error_to_channel(str(e), guild_id=guild.id if guild else None, command="log_game_start")

async def log_game_end(game, guild, winner_id=None, loser_id=None, reason="Game ended"):
    try:
        lm = getattr(bot, "log_manager", None)
        log_channel = None
        if lm and hasattr(lm, "get_game_log_channel"):
            log_channel = await lm.get_game_log_channel(guild.id)
        if not log_channel and bot.last_command_channels:
            for gid, ch_id in bot.last_command_channels.items():
                ch = bot.get_channel(ch_id)
                if ch:
                    log_channel = ch
                    break
        if not log_channel:
            return
        winner = await bot.get_user_safely(winner_id, guild) if winner_id else None
        loser = await bot.get_user_safely(loser_id, guild) if loser_id else None
        embed = discord.Embed(title="🏁 Game Ended", description=f"**Reason:** {reason}\n**Game Type:** {getattr(game,'game_type','roulette')}\n**Mode:** {getattr(game,'mode','normal')}", color=discord.Color.blue())
        if winner:
            embed.add_field(name="Winner", value=format_username(winner))
        if loser:
            embed.add_field(name="Loser", value=format_username(loser))
        await post_to_channel(log_channel, embed=embed)
    except Exception as e:
        logger.exception("log_game_end")
        await log_error_to_channel(str(e), guild_id=guild.id if guild else None, command="log_game_end")

async def send_afk_report(match, reporter_id, reporter_action, reported_action, reported_response_time_text):
    try:
        ch = bot.get_channel(REPORT_CHANNEL_ID)
        if not ch:
            logger.warning("REPORT_CHANNEL_ID not found")
            return
        p1 = await bot.get_user_safely(match.player1_id)
        p2 = await bot.get_user_safely(match.player2_id)
        embed = discord.Embed(title="⚠️ AFK Report", color=discord.Color.orange(), timestamp=datetime.utcnow())
        embed.add_field(name="Players", value=f"Player 1: {format_username(p1) if p1 else match.player1_id}\nPlayer 2: {format_username(p2) if p2 else match.player2_id}", inline=False)
        embed.add_field(name="Match Duration", value=f"{(datetime.utcnow() - getattr(match, 'match_start_time', datetime.utcnow())).seconds} seconds", inline=False)
        embed.add_field(name="Reporter Action", value=reporter_action, inline=False)
        embed.add_field(name="Reported Action", value=reported_action, inline=False)
        embed.add_field(name="Reported Response Time", value=reported_response_time_text, inline=False)
        raw_log = getattr(match, "game_log", []) or []
        formatted = [str(line) for line in raw_log[-20:]]
        embed.add_field(name="Game Log (recent)", value="\n".join(formatted) if formatted else "No actions", inline=False)
        try:
            bot.db.add_afk_report(reporter_id=reporter_id, reported_id=(match.player2_id if reporter_id == match.player1_id else match.player1_id), match_id=getattr(match, 'match_id', None), game_log="\n".join(formatted), reporter_action=reporter_action, reported_action=reported_action)
        except Exception:
            logger.exception("db.add_afk_report failed")
        view = AFKReportAdminView()
        msg = await post_to_channel(ch, embed=embed, view=view)
        if msg:
            bot.afk_report_messages[msg.id] = {"reporter_id": reporter_id, "reported_id": (match.player2_id if reporter_id == match.player1_id else match.player1_id), "match_id": getattr(match, 'match_id', None)}
    except Exception as e:
        logger.exception("send_afk_report")
        await log_error_to_channel(str(e), user_id=reporter_id, command="send_afk_report")

async def send_wintrade_report(match, user_id, self_shots_count):
    try:
        int_user = to_int_if_possible(user_id)
        ch = bot.get_channel(REPORT_CHANNEL_ID)
        if not ch:
            return
        u = await bot.get_user_safely(int_user) if int_user else None
        embed = discord.Embed(title="🚫 Win-Trading Detection", color=discord.Color.red(), timestamp=datetime.utcnow())
        embed.add_field(name="User", value=format_username(u) if u else str(user_id), inline=False)
        embed.add_field(name="Self Shots Count", value=str(self_shots_count), inline=False)
        embed.add_field(name="Game Log (recent)", value="\n".join(getattr(match, 'game_log', [])[-20:]) if getattr(match, 'game_log', None) else "No actions", inline=False)
        try:
            if int_user:
                bot.db.add_wintrade_report(user_id=str(int_user), match_id=getattr(match, 'match_id', None), self_shots_count=self_shots_count, game_log="\n".join(getattr(match, 'game_log', [])))
        except Exception:
            logger.exception("db.add_wintrade_report failed")
        view = WinTradeAdminView()
        msg = await post_to_channel(ch, embed=embed, view=view)
        if msg:
            bot.wintrade_report_messages[msg.id] = {"user_id": int_user or user_id, "match_id": getattr(match, 'match_id', None), "count": self_shots_count}
    except Exception as e:
        logger.exception("send_wintrade_report")
        await log_error_to_channel(str(e), user_id=user_id, command="send_wintrade_report")

# ======= New helper: update all stored embeds for a match =======
async def update_all_match_embeds(match):
    try:
        match_id = getattr(match, "match_id", None)
        if match_id is None:
            return
        entries = bot.match_status_messages.get(match_id, {}) or {}
        if not entries:
            return
        player1_hearts = "❤️" * getattr(match, "player1_hearts", 0)
        player2_hearts = "❤️" * getattr(match, "player2_hearts", 0)
        p1_name = "<@" + str(match.player1_id) + ">"
        p2_name = "🤖 Bot" if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) else "<@" + str(match.player2_id) + ">"
        description = (
            f"**Match ID:** {match_id}\n\n"
            f"{p1_name}: {player1_hearts}\n"
            f"{p2_name}: {player2_hearts}\n\n"
            f"**Current Turn:** <@{match.current_player}>"
        )
        embed = discord.Embed(title="🎯 Competitive Roulette", description=description, color=discord.Color.purple())
        for gid, (channel_id, message_id) in list(entries.items()):
            try:
                ch = bot.get_channel(channel_id)
                if not ch:
                    bot.match_status_messages.get(match_id, {}).pop(gid, None)
                    continue
                try:
                    msg = await ch.fetch_message(message_id)
                except discord.NotFound:
                    bot.match_status_messages.get(match_id, {}).pop(gid, None)
                    continue
                view = CompetitiveGameView(match_id, match.current_player, viewer_user_id=match.current_player)
                await msg.edit(embed=embed, view=view)
            except Exception:
                logger.exception("update_all_match_embeds failed for guild %s", gid)
    except Exception:
        logger.exception("update_all_match_embeds general failure")

# ======= send_match_status: send/edit embed for a specific guild channel and store mapping =======
async def send_match_status(match, interaction: Optional[discord.Interaction] = None, channel: Optional[discord.abc.Messageable] = None, ephemeral: bool = False):
    try:
        if not channel:
            if interaction and interaction.channel:
                channel = interaction.channel
            else:
                return None
        if not getattr(channel, "guild", None):
            return None
        guild_id = channel.guild.id
        match_id = getattr(match, "match_id", None)
        if match_id is None:
            return None
        player1_hearts = "❤️" * getattr(match, "player1_hearts", 0)
        player2_hearts = "❤️" * getattr(match, "player2_hearts", 0)
        p1_name = "<@" + str(match.player1_id) + ">"
        p2_name = "🤖 Bot" if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) else "<@" + str(match.player2_id) + ">"
        description = (
            f"**Match ID:** {match_id}\n\n"
            f"{p1_name}: {player1_hearts}\n"
            f"{p2_name}: {player2_hearts}\n\n"
            f"**Current Turn:** <@{match.current_player}>"
        )
        embed = discord.Embed(title="🎯 Competitive Roulette", description=description, color=discord.Color.purple())
        view = CompetitiveGameView(match_id, match.current_player, viewer_user_id=match.current_player)
        entries = bot.match_status_messages.setdefault(match_id, {})
        existing = entries.get(guild_id)
        if existing:
            channel_id, message_id = existing
            ch_obj = bot.get_channel(channel_id)
            if ch_obj and ch_obj.id == channel.id:
                try:
                    msg = await ch_obj.fetch_message(message_id)
                    await msg.edit(embed=embed, view=view)
                    bot.match_status_messages[match_id][guild_id] = (channel.id, msg.id)
                    return {guild_id: (channel.id, msg.id)}
                except discord.NotFound:
                    bot.match_status_messages[match_id].pop(guild_id, None)
                except discord.Forbidden:
                    await log_error_to_channel("Missing permissions to edit match status message.", guild_id=guild_id, command="send_match_status")
                except Exception:
                    logger.exception("send_match_status edit failed; will try sending fresh")
        sent_msg = await post_to_channel(channel, embed=embed, view=view)
        if sent_msg:
            bot.match_status_messages[match_id][guild_id] = (channel.id, sent_msg.id)
            return {guild_id: (channel.id, sent_msg.id)}
        return None
    except Exception as e:
        logger.exception("send_match_status failed")
        await log_error_to_channel(str(e), command="send_match_status")
        return None

# ======= Competitive matchmaking & action handler =======
async def start_competitive_flow(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if interaction.guild and interaction.channel:
            bot.last_command_channels[interaction.guild.id] = interaction.channel.id
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned from using this bot.", ephemeral=True)
        if interaction.user.id in bot.competitive_active_users:
            try:
                gm = getattr(bot, "game_manager", None)
                has_active = False
                if gm:
                    if hasattr(gm, "get_player_competitive_match"):
                        try:
                            res = gm.get_player_competitive_match(interaction.user.id)
                            if res:
                                has_active = True
                        except Exception:
                            has_active = True
                    if not has_active and hasattr(gm, "is_in_competitive_queue"):
                        try:
                            if gm.is_in_competitive_queue(interaction.user.id):
                                has_active = True
                        except Exception:
                            pass
                if not has_active:
                    bot.competitive_active_users.discard(interaction.user.id)
                else:
                    return await safe_interaction_reply(interaction, "❌ You already have an active competitive match or queue.", ephemeral=True)
            except Exception:
                bot.competitive_active_users.discard(interaction.user.id)
        bot.competitive_active_users.add(interaction.user.id)
        stats = bot.db.get_competitive_stats(interaction.user.id)
        rank_points = stats.get("points", 0)
        rank_name = calculate_rank(rank_points)
        async with bot.matchmaking_lock:
            try:
                bot.game_manager.join_competitive_queue(interaction.user.id, rank_points)
            except Exception:
                for mname in ("join_queue", "join_competitive_queue"):
                    fn = getattr(bot.game_manager, mname, None)
                    if callable(fn):
                        try:
                            fn(interaction.user.id, rank_points)
                            break
                        except Exception:
                            continue
        embed_wait = discord.Embed(title="🎯 Competitive Matchmaking", description=(f"Waiting for opponent...\n\nYour Rank: {rank_name}\nPoints: {rank_points}\nWin Streak: {stats.get('win_streak',0)}\n\nWaiting..."), color=discord.Color.purple())
        try:
            await interaction.response.send_message(embed=embed_wait)
            original = await interaction.original_response()
        except Exception:
            original = await post_to_channel(interaction.channel, embed=embed_wait)
        async with bot.matchmaking_lock:
            match = None
            try:
                if hasattr(bot.game_manager, "find_competitive_match"):
                    match = bot.game_manager.find_competitive_match(interaction.user.id)
            except Exception:
                logger.exception("find_competitive_match failed")
        if match:
            try:
                match._initial_guild_id = interaction.guild.id if interaction.guild else None
                match._initial_channel_id = interaction.channel.id if interaction.channel else None
            except Exception:
                pass
            opponent_id = match.player2_id if match.player1_id == interaction.user.id else match.player1_id
            bot.competitive_active_users.add(opponent_id)
            bot.match_status_messages.setdefault(match.match_id, {})
            await send_match_status(match, interaction=interaction, channel=interaction.channel)
            if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) and id_equals(match.current_player, match.player2_id):
                asyncio.create_task(_bot_play_turn(match, interaction, channel=interaction.channel))
            return
        await jitter_sleep(1.2, 1.0)
        if rank_points < 60:
            match = bot.game_manager.create_bot_match(interaction.user.id, rank_points)
            try:
                match._initial_guild_id = interaction.guild.id if interaction.guild else None
                match._initial_channel_id = interaction.channel.id if interaction.channel else None
            except Exception:
                pass
            bot.match_status_messages.setdefault(match.match_id, {})
            await send_match_status(match, interaction=interaction, channel=interaction.channel)
            if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) and id_equals(match.current_player, match.player2_id):
                asyncio.create_task(_bot_play_turn(match, interaction, channel=interaction.channel))
            return
        found = None
        for i in range(30):
            await asyncio.sleep(1)
            try:
                found = bot.game_manager.get_player_competitive_match(interaction.user.id)
            except Exception:
                try:
                    found = bot.game_manager.get_player_competitive_match(interaction.user.id)
                except Exception:
                    found = None
            if found:
                match = found
                try:
                    match._initial_guild_id = interaction.guild.id if interaction.guild else None
                    match._initial_channel_id = interaction.channel.id if interaction.channel else None
                except Exception:
                    pass
                opponent_id = match.player2_id if match.player1_id == interaction.user.id else match.player1_id
                bot.competitive_active_users.add(opponent_id)
                break
        if not found:
            match = bot.game_manager.create_bot_match(interaction.user.id, rank_points)
            try:
                match._initial_guild_id = interaction.guild.id if interaction.guild else None
                match._initial_channel_id = interaction.channel.id if interaction.channel else None
            except Exception:
                pass
        bot.match_status_messages.setdefault(match.match_id, {})
        await send_match_status(match, interaction=interaction, channel=interaction.channel)
        if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) and id_equals(match.current_player, match.player2_id):
            asyncio.create_task(_bot_play_turn(match, interaction, channel=interaction.channel))
    except Exception as e:
        logger.exception("start_competitive_flow failed")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id, guild_id=interaction.guild.id if interaction.guild else None, command="start_competitive_flow")
        try:
            await safe_interaction_reply(interaction, "❌ Error starting competitive flow.", ephemeral=True)
        except Exception:
            pass
        bot.competitive_active_users.discard(interaction.user.id)

# ======= Helper: broadcast_to_match (updates all guilds' embeds or posts an embed/message to every stored channel) ========
async def broadcast_to_match(match, content: Optional[str] = None, *, embed: Optional[discord.Embed] = None, view: Optional[View] = None):
    try:
        match_id = getattr(match, "match_id", None)
        if match_id is None:
            return
        entries = bot.match_status_messages.get(match_id, {}) or {}
        channels = []
        for gid, (channel_id, _message_id) in entries.items():
            ch = bot.get_channel(channel_id)
            if ch:
                channels.append(ch)
        if not channels:
            return
        await post_to_multiple_channels(channels, content=content, embed=embed, view=view)
    except Exception:
        logger.exception("broadcast_to_match failed")

# ======= Handle competitive actions (buttons) =======
async def handle_competitive_action(interaction: discord.Interaction, custom_id: str):
    """
    Handles competitive actions. Fix: AFK report allowed by any player (removed 'not your turn' block for report_afk).
    Shoot actions still require it to be the player's turn.
    """
    match = None
    try:
        if not interaction.response.is_done():
            await interaction.response.defer()
    except Exception:
        pass
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if interaction.guild and interaction.channel:
            bot.last_command_channels[interaction.guild.id] = interaction.channel.id
        await jitter_sleep(0.06, 0.25)
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned from using this bot.", ephemeral=True)
        try:
            match_id = int(custom_id.split("_")[-1])
        except Exception:
            return await safe_interaction_reply(interaction, "❌ Invalid match id.", ephemeral=True)
        try:
            match = bot.game_manager.get_competitive_match(match_id)
        except Exception:
            try:
                match = bot.game_manager.get_match(match_id)
            except Exception:
                match = None
        if not match:
            return await safe_interaction_reply(interaction, "❌ Match not found or has ended.", ephemeral=True)
        current_player_id = getattr(match, "current_player", None)
        is_report = custom_id.startswith("report_afk")
        if not is_report:
            if not id_equals(interaction.user.id, current_player_id):
                return await safe_interaction_reply(interaction, "❌ It's not your turn!", ephemeral=True)
        if getattr(match, "is_processing", False):
            return await safe_interaction_reply(interaction, "⚠️ Please wait for the previous action to finish.", ephemeral=True)
        match.is_processing = True
        if not hasattr(match, "_action_lock"):
            match._action_lock = asyncio.Lock()
        async with match._action_lock:
            if custom_id.startswith("report_afk_"):
                reporter_id = interaction.user.id
                reported_id = match.player2_id if reporter_id == match.player1_id else match.player1_id
                now = datetime.utcnow()
                reported_response_time_text = "No response recorded"
                try:
                    reported_time_seconds = None
                    if hasattr(match, "player_last_action") and isinstance(match.player_last_action, dict):
                        val = match.player_last_action.get(str(reported_id)) or match.player_last_action.get(reported_id)
                        if isinstance(val, datetime):
                            reported_time_seconds = int((now - val).total_seconds())
                    if reported_time_seconds is None and hasattr(match, "last_action_time"):
                        last = match.last_action_time
                        if isinstance(last, datetime):
                            reported_time_seconds = int((now - last).total_seconds())
                    if reported_time_seconds is not None:
                        reported_response_time_text = f"{reported_time_seconds}s ago"
                except Exception:
                    reported_response_time_text = "No response recorded"
                time_diff = None
                try:
                    if hasattr(match, "player_last_action") and isinstance(match.player_last_action, dict):
                        val = match.player_last_action.get(str(reporter_id)) or match.player_last_action.get(reporter_id)
                        if isinstance(val, datetime):
                            time_diff = int((now - val).total_seconds())
                    if time_diff is None and hasattr(match, "last_action_time"):
                        last = match.last_action_time
                        if isinstance(last, datetime):
                            time_diff = int((now - last).total_seconds())
                except Exception:
                    time_diff = None
                reporter_action = "Current player" if id_equals(reporter_id, match.current_player) else (f"Active ({time_diff}s ago)" if time_diff is not None and time_diff < 30 else (f"AFK ({time_diff}s)" if time_diff is not None else "Unknown"))
                reported_action = "Active" if (reported_response_time_text != "No response recorded" and not reported_response_time_text.startswith("No")) else (f"AFK ({reported_response_time_text})" if reported_response_time_text != "No response recorded" else "No response recorded")
                try:
                    try:
                        bot.game_manager.end_competitive_match(match.match_id)
                    except Exception:
                        try:
                            bot.game_manager.end_competitive_match(match)
                        except Exception:
                            pass
                except Exception:
                    logger.exception("error calling end_competitive_match")
                try:
                    await _cleanup_competitive_match_resources(match)
                except Exception:
                    logger.exception("cleanup after AFK report failed")
                await send_afk_report(match, reporter_id, reporter_action, reported_action, reported_response_time_text)
                try:
                    bot.match_status_messages.pop(getattr(match, "match_id", None), None)
                except Exception:
                    pass
                return await safe_interaction_reply(interaction, "✅ AFK report submitted. Staff will review it. Match ended.", ephemeral=True)
            # Shooting actions (require it to be your turn)
            username_str = format_username(interaction.user)
            if custom_id.startswith("shoot_opponent"):
                target_id = match.player2_id if id_equals(interaction.user.id, match.player1_id) else match.player1_id
                await broadcast_match_text(match, f"🔫 {username_str} decides to shoot <@{target_id}>...")
                await jitter_sleep(1.8, 1.2)
                hit = False
                try:
                    if hasattr(match, "shoot"):
                        try:
                            hit = match.shoot(interaction.user.id, target_id)
                        except TypeError:
                            try:
                                hit = match.shoot()
                            except Exception:
                                hit = False
                    else:
                        gm = getattr(bot, "game_manager", None)
                        if gm and hasattr(gm, "pull_trigger"):
                            try:
                                res = gm.pull_trigger(getattr(match, "_initial_channel_id", None), interaction.user.id)
                                std = _standardize_pull_result(res) if res is not None else None
                                hit = bool(std.get("eliminated")) if std else False
                            except Exception:
                                hit = False
                except Exception:
                    logger.exception("shoot_opponent action failed")
                    hit = False
                if hit:
                    hearts_left = match.player1_hearts if id_equals(target_id, match.player1_id) else match.player2_hearts
                    await broadcast_match_text(match, f"💥 HIT! <@{target_id}> was shot! They have {hearts_left} ❤️ left.")
                else:
                    await broadcast_match_text(match, f"💨 MISS! The shot was a blank.")
                try:
                    if hasattr(match, "switch_turn"):
                        match.switch_turn()
                    else:
                        match.current_player = target_id
                except Exception:
                    try:
                        match.current_player = target_id
                    except Exception:
                        pass
            elif custom_id.startswith("shoot_self"):
                await broadcast_match_text(match, f"🔫 {username_str} decides to shoot themself...")
                await jitter_sleep(1.8, 1.2)
                hit = False
                try:
                    if hasattr(match, "shoot"):
                        try:
                            hit = match.shoot(interaction.user.id, interaction.user.id)
                        except TypeError:
                            try:
                                hit = match.shoot(interaction.user.id)
                            except Exception:
                                hit = False
                    else:
                        gm = getattr(bot, "game_manager", None)
                        if gm and hasattr(gm, "pull_trigger"):
                            try:
                                res = gm.pull_trigger(getattr(match, "_initial_channel_id", None), interaction.user.id)
                                std = _standardize_pull_result(res) if res is not None else None
                                hit = bool(std.get("eliminated")) if std else False
                            except Exception:
                                hit = False
                except Exception:
                    logger.exception("shoot_self action failed")
                    hit = False
                if hit:
                    hearts_left = match.player1_hearts if id_equals(interaction.user.id, match.player1_id) else match.player2_hearts
                    await broadcast_match_text(match, f"💔 SELF HIT! <@{interaction.user.id}> shot themself! They have {hearts_left} ❤️ left.")
                    try:
                        if hasattr(match, "switch_turn"):
                            match.switch_turn()
                        else:
                            match.current_player = match.player2_id if id_equals(interaction.user.id, match.player1_id) else match.player1_id
                    except Exception:
                        try:
                            match.current_player = match.player2_id if id_equals(interaction.user.id, match.player1_id) else match.player1_id
                        except Exception:
                            pass
                else:
                    await broadcast_match_text(match, f"💨 MISS! The shot was a blank.")
                    try:
                        match.current_player = interaction.user.id
                    except Exception:
                        pass
            await jitter_sleep(0.2, 0.25)
            try:
                await update_all_match_embeds(match)
            except Exception:
                logger.exception("failed to update match status globally")
            # Check winner
            winner = None
            try:
                winner = match.check_winner()
            except Exception:
                try:
                    if hasattr(match, "winner"):
                        winner = getattr(match, "winner")
                except Exception:
                    winner = None
            if winner:
                try:
                    loser = match.player1_id if id_equals(winner, match.player2_id) else match.player2_id
                    int_winner = to_int_if_possible(winner)
                    int_loser = to_int_if_possible(loser)
                    try:
                        winner_before = bot.db.get_competitive_stats(int_winner) if int_winner is not None else {'win_streak': 0, 'points': 0}
                    except Exception:
                        winner_before = {'win_streak': 0, 'points': 0}
                    try:
                        loser_before = bot.db.get_competitive_stats(int_loser) if int_loser is not None else {'points': 0}
                    except Exception:
                        loser_before = {'points': 0}
                    points_gained = calculate_points_gained(winner_before.get('win_streak', 0))
                    points_lost = calculate_points_lost(loser_before.get('points', 0), winner_before.get('points', 0))
                    try:
                        if int_winner is not None:
                            bot.db.update_competitive_stats(int_winner, points_gained, True)
                            bot.db.update_competitive_rank(int_winner)
                        if int_loser is not None:
                            bot.db.update_competitive_stats(int_loser, -points_lost, False)
                            bot.db.update_competitive_rank(int_loser)
                    except Exception:
                        logger.exception("update competitive stats on match end")
                    try:
                        p1 = to_int_if_possible(match.player1_id) or str(match.player1_id)
                        p2 = to_int_if_possible(match.player2_id) or str(match.player2_id)
                        winid = to_int_if_possible(winner) or str(winner)
                        bot.db.record_competitive_match(player1_id=p1, player2_id=p2, winner_id=winid, points_gained=points_gained, points_lost=points_lost, match_data=json.dumps({'game_log': getattr(match, 'game_log', []), 'player1_hearts': getattr(match, 'player1_hearts', 0), 'player2_hearts': getattr(match, 'player2_hearts', 0)}))
                    except Exception:
                        logger.exception("record_competitive_match failed")
                    try:
                        wt_user, wt_count = await detect_wintrading(match)
                        if wt_user and wt_count >= 3:
                            await send_wintrade_report(match, wt_user, wt_count)
                    except Exception:
                        logger.exception("wintrade detection failed")
                    try:
                        winner_user = await bot.get_user_safely(to_int_if_possible(winner)) if to_int_if_possible(winner) else None
                    except Exception:
                        winner_user = None
                    try:
                        loser_user = await bot.get_user_safely(to_int_if_possible(loser)) if to_int_if_possible(loser) else None
                    except Exception:
                        loser_user = None
                    display_winner_pts = bot.db.get_competitive_stats(int_winner)['points'] if int_winner is not None else None
                    display_loser_pts = bot.db.get_competitive_stats(int_loser)['points'] if int_loser is not None else None
                    winner_rank = calculate_rank(display_winner_pts) if display_winner_pts is not None else "Unranked"
                    loser_rank = calculate_rank(display_loser_pts) if display_loser_pts is not None else "Unranked"
                    new_winstreak = bot.db.get_competitive_stats(int_winner)['win_streak'] if int_winner is not None else None
                    embed = discord.Embed(title="🏆 Match Results", color=discord.Color.gold())
                    embed.add_field(name="Winner:", value=format_username(winner_user) if winner_user else (f"<@{winner}>" if not is_bot_id(winner) else "Bot"), inline=False)
                    embed.add_field(name="Rank:", value=winner_rank, inline=True)
                    embed.add_field(name="Points:", value=(f"{display_winner_pts} (+{points_gained})" if display_winner_pts is not None else f"(+{points_gained})"), inline=True)
                    if new_winstreak is not None:
                        embed.add_field(name="Win Streak (consecutive wins)", value=str(new_winstreak), inline=False)
                    embed.add_field(name="Loser:", value=format_username(loser_user) if loser_user else (f"<@{loser}>" if not is_bot_id(loser) else "Bot"), inline=False)
                    embed.add_field(name="Rank:", value=loser_rank, inline=True)
                    embed.add_field(name="Points:", value=(f"{display_loser_pts} (-{points_lost})" if display_loser_pts is not None else f"(-{points_lost})"), inline=True)
                    await broadcast_to_match(match, embed=embed)
                    try:
                        await _cleanup_competitive_match_resources(match)
                    except Exception:
                        logger.exception("cleanup after match end failed")
                    try:
                        bot.game_manager.end_competitive_match(match.match_id)
                    except Exception:
                        try:
                            bot.game_manager.end_competitive_match(match)
                        except Exception:
                            logger.exception("end_competitive_match failed")
                    try:
                        bot.match_status_messages.pop(getattr(match, "match_id", None), None)
                    except Exception:
                        pass
                    return
                except Exception:
                    logger.exception("error handling match end")
            # If bot turn, schedule bot play
            if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) and id_equals(match.current_player, match.player2_id):
                asyncio.create_task(_bot_play_turn(match, interaction, channel=interaction.channel))
    except Exception as e:
        logger.exception("handle_competitive_action failed")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_competitive_action")
        try:
            await safe_interaction_reply(interaction, "❌ Error handling action.", ephemeral=True)
        except Exception:
            pass
    finally:
        try:
            if match is not None:
                match.is_processing = False
        except Exception:
            pass

# ======= Bot AI & bot-turn function =======
class BotAI:
    @staticmethod
    def make_decision(match, bot_id):
        bot_hearts = match.player1_hearts if id_equals(bot_id, match.player1_id) else match.player2_hearts
        opp_hearts = match.player2_hearts if id_equals(bot_id, match.player1_id) else match.player1_hearts
        if opp_hearts > bot_hearts:
            return "shoot_opponent"
        elif bot_hearts > opp_hearts:
            return "shoot_self" if random.random() < 0.3 else "shoot_opponent"
        else:
            return random.choice(["shoot_opponent", "shoot_self"])

async def _bot_play_turn(match, interaction_ref: Optional[discord.Interaction], channel: Optional[discord.abc.Messageable] = None):
    try:
        if not hasattr(match, "_action_lock"):
            match._action_lock = asyncio.Lock()
        async with match._action_lock():
            pass
    except Exception:
        pass
    try:
        if not hasattr(match, "_action_lock"):
            match._action_lock = asyncio.Lock()
        async with match._action_lock:
            if not id_equals(match.current_player, match.player2_id):
                return
            match_id = getattr(match, "match_id", None)
            entries = bot.match_status_messages.get(match_id, {}) or {}
            channels = []
            for gid, (channel_id, message_id) in entries.items():
                ch = bot.get_channel(channel_id)
                if ch:
                    channels.append(ch)
            if not channels and channel:
                channels = [channel]
            await jitter_sleep(0.9, 0.7)
            decision = BotAI.make_decision(match, match.player2_id)
            async def broadcast_text_to_all(text: str):
                if channels:
                    await post_to_multiple_channels(channels, content=text)
            if decision == "shoot_opponent":
                target_id = match.player1_id
                if channels:
                    await broadcast_text_to_all(f"🤖 Bot decides to shoot <@{target_id}>...")
                await jitter_sleep(2.2, 1.2)
                hit = False
                try:
                    hit = match.shoot(match.player2_id, target_id)
                except Exception:
                    try:
                        hit = match.shoot()
                    except Exception:
                        hit = False
                if hit:
                    hearts_left = match.player1_hearts
                    if channels:
                        await broadcast_text_to_all(f"🤖 💥 HIT! <@{target_id}> was shot! They have {hearts_left} ❤️ left.")
                    try:
                        if hasattr(match, "switch_turn"):
                            match.switch_turn()
                        else:
                            match.current_player = target_id
                    except Exception:
                        try:
                            match.current_player = target_id
                        except Exception:
                            pass
                else:
                    if channels:
                        await broadcast_text_to_all(f"🤖 💨 MISS! The shot was a blank.")
                    try:
                        if hasattr(match, "switch_turn"):
                            match.switch_turn()
                        else:
                            match.current_player = target_id
                    except Exception:
                        try:
                            match.current_player = target_id
                        except Exception:
                            pass
            else:
                if channels:
                    await broadcast_text_to_all("🤖 Bot decides to shoot itself...")
                await jitter_sleep(2.2, 1.2)
                hit = False
                try:
                    hit = match.shoot(match.player2_id, match.player2_id)
                except Exception:
                    try:
                        hit = match.shoot()
                    except Exception:
                        hit = False
                if hit:
                    hearts_left = match.player2_hearts
                    if channels:
                        await broadcast_text_to_all(f"🤖 💔 SELF HIT! Bot shot itself! It has {hearts_left} ❤️ left.")
                    try:
                        if hasattr(match, "switch_turn"):
                            match.switch_turn()
                        else:
                            match.current_player = match.player1_id
                    except Exception:
                        try:
                            match.current_player = match.player1_id
                        except Exception:
                            pass
                else:
                    if channels:
                        await broadcast_text_to_all(f"🤖 💨 MISS! Bot shot itself but it was a blank.")
                    try:
                        match.current_player = match.player2_id
                    except Exception:
                        pass
            await jitter_sleep(0.25, 0.3)
            try:
                await update_all_match_embeds(match)
            except Exception:
                logger.exception("_bot_play_turn send_match_status failed")
            winner = None
            try:
                winner = match.check_winner()
            except Exception:
                winner = None
            if winner:
                try:
                    loser = match.player1_id if id_equals(winner, match.player2_id) else match.player2_id
                    int_winner = to_int_if_possible(winner)
                    int_loser = to_int_if_possible(loser)
                    try:
                        winner_before = bot.db.get_competitive_stats(int_winner) if int_winner is not None else {'win_streak': 0, 'points': 0}
                    except Exception:
                        winner_before = {'win_streak': 0, 'points': 0}
                    try:
                        loser_before = bot.db.get_competitive_stats(int_loser) if int_loser is not None else {'points': 0}
                    except Exception:
                        loser_before = {'points': 0}
                    points_gained = calculate_points_gained(winner_before.get('win_streak', 0))
                    points_lost = calculate_points_lost(loser_before.get('points', 0), winner_before.get('points', 0))
                    try:
                        if int_winner is not None:
                            bot.db.update_competitive_stats(int_winner, points_gained, True)
                            bot.db.update_competitive_rank(int_winner)
                        if int_loser is not None:
                            bot.db.update_competitive_stats(int_loser, -points_lost, False)
                            bot.db.update_competitive_rank(int_loser)
                    except Exception:
                        logger.exception("bot end update stats")
                    try:
                        p1 = to_int_if_possible(match.player1_id) or str(match.player1_id)
                        p2 = to_int_if_possible(match.player2_id) or str(match.player2_id)
                        winid = to_int_if_possible(winner) or str(winner)
                        bot.db.record_competitive_match(player1_id=p1, player2_id=p2, winner_id=winid, points_gained=points_gained, points_lost=points_lost, match_data=json.dumps({'game_log': getattr(match, 'game_log', []), 'player1_hearts': getattr(match, 'player1_hearts', 0), 'player2_hearts': getattr(match, 'player2_hearts', 0)}))
                    except Exception:
                        logger.exception("bot record match")
                    try:
                        wt_user, wt_count = await detect_wintrading(match)
                        if wt_user and wt_count >= 3:
                            await send_wintrade_report(match, wt_user, wt_count)
                    except Exception:
                        logger.exception("bot wintrade detect")
                    try:
                        winner_user = await bot.get_user_safely(to_int_if_possible(winner)) if to_int_if_possible(winner) else None
                        loser_user = await bot.get_user_safely(to_int_if_possible(loser)) if to_int_if_possible(loser) else None
                    except Exception:
                        winner_user = None
                        loser_user = None
                    display_winner_pts = bot.db.get_competitive_stats(int_winner)['points'] if int_winner is not None else None
                    display_loser_pts = bot.db.get_competitive_stats(int_loser)['points'] if int_loser is not None else None
                    winner_rank = calculate_rank(display_winner_pts) if display_winner_pts is not None else "Unranked"
                    loser_rank = calculate_rank(display_loser_pts) if display_loser_pts is not None else "Unranked"
                    embed = discord.Embed(title="🏆 Match Results", color=discord.Color.gold())
                    embed.add_field(name="Winner", value=format_username(winner_user) if winner_user else (f"<@{winner}>" if not is_bot_id(winner) else "Bot"), inline=False)
                    embed.add_field(name="Rank", value=winner_rank, inline=True)
                    embed.add_field(name="Points", value=(f"{display_winner_pts} (+{points_gained})" if display_winner_pts is not None else f"(+{points_gained})"), inline=True)
                    embed.add_field(name="Loser", value=format_username(loser_user) if loser_user else (f"<@{loser}>" if not is_bot_id(loser) else "Bot"), inline=False)
                    embed.add_field(name="Rank", value=loser_rank, inline=True)
                    embed.add_field(name="Points", value=(f"{display_loser_pts} (-{points_lost})" if display_loser_pts is not None else f"(-{points_lost})"), inline=True)
                    if channels:
                        await post_to_multiple_channels(channels, embed=embed)
                    else:
                        try:
                            if interaction_ref:
                                await interaction_ref.followup.send(embed=embed)
                        except Exception:
                            pass
                    try:
                        await _cleanup_competitive_match_resources(match)
                    except Exception:
                        logger.exception("cleanup after bot match failed")
                    try:
                        bot.game_manager.end_competitive_match(match.match_id)
                    except Exception:
                        try:
                            bot.game_manager.end_competitive_match(match)
                        except Exception:
                            logger.exception("end match after bot play failed")
                    try:
                        bot.match_status_messages.pop(getattr(match, "match_id", None), None)
                    except Exception:
                        pass
                    return
                except Exception:
                    logger.exception("error handling bot match end")
            try:
                await update_all_match_embeds(match)
            except Exception:
                logger.exception("_bot_play_turn final update failed")
            if getattr(match, "is_bot", False) and is_bot_id(match.player2_id) and id_equals(match.current_player, match.player2_id):
                await asyncio.sleep(1.0)
                asyncio.create_task(_bot_play_turn(match, interaction_ref, channel=(channel if channel else None)))
    except Exception:
        logger.exception("_bot_play_turn error")

# ======= Other game handlers: join/start/pull/quit/rps/shoot =======
def _standardize_pull_result(raw) -> dict:
    """
    Given various possible return shapes from gm.pull_trigger or game.pull_trigger,
    return a standardized dict:
    {'eliminated': bool, 'is_blank': bool, 'chamber_position': int (optional), 'loser_id': id (optional)}
    """
    try:
        if raw is None:
            return None
        if isinstance(raw, dict):
            # normalize
            res = {
                'eliminated': bool(raw.get('eliminated') or raw.get('is_dead') or raw.get('died') or raw.get('dead', False)),
                'is_blank': bool(raw.get('is_blank') if 'is_blank' in raw else (not bool(raw.get('eliminated')))),
                'chamber_position': raw.get('chamber_position') or raw.get('position') or raw.get('pos'),
                'loser_id': raw.get('loser_id') or raw.get('user_id') or raw.get('target_id')
            }
            return res
        # if boolean: True => eliminated
        if isinstance(raw, bool):
            return {'eliminated': raw, 'is_blank': not raw, 'chamber_position': None}
        # if numeric probability or tuple: try to interpret
        return None
    except Exception:
        return None

async def handle_join_game(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()

        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)

        game = bot.game_manager.get_game(interaction.channel.id)
        if not game and hasattr(bot.game_manager, "_local_games"):
            try:
                game = bot.game_manager._local_games.get(interaction.channel.id)
            except Exception:
                game = None

        if not game:
            return await safe_interaction_reply(interaction, "❌ No active game!", ephemeral=True)
        if getattr(game, "state", None) != "lobby":
            return await safe_interaction_reply(interaction, "❌ Game has already started!", ephemeral=True)
        if interaction.user.id in getattr(game, "players", []):
            return await safe_interaction_reply(interaction, "❌ You're already in the game!", ephemeral=True)
        if len(getattr(game, "players", [])) >= getattr(game, "max_players", 6):
            return await safe_interaction_reply(interaction, "❌ Game is full!", ephemeral=True)

        # add player
        try:
            game.players.append(interaction.user.id)
        except Exception:
            # some game implementations use different attribute names
            if hasattr(game, "add_player"):
                try:
                    game.add_player(interaction.user.id)
                except Exception:
                    pass

        creator = await bot.get_user_safely(getattr(game, "creator_id", None), interaction.guild)

        if getattr(game, "game_type", None) == "rps_roulette" or getattr(game, "game_type", None) == "rps":
            embed = bot.ui.create_rps_lobby_embed(game, creator)
        else:
            embed = bot.ui.create_game_lobby_embed(game, creator)

        # attach persistent lobby view (class in ui_components calls bot methods directly)
        try:
            from ui_components import GameLobbyView
            view = GameLobbyView(game)
        except Exception:
            view = None

        try:
            await interaction.response.edit_message(embed=embed, view=view)
        except discord.Forbidden:
            await safe_interaction_reply(interaction, "❌ Bot missing permissions to edit lobby message.", ephemeral=True)
        except Exception:
            logger.exception("handle_join_game send failed")
            try:
                await safe_interaction_reply(interaction, "❌ Error joining game.", ephemeral=True)
            except Exception:
                pass
    except Exception:
        logger.exception("handle_join_game")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_join_game")
        try:
            await safe_interaction_reply(interaction, "❌ Error joining game.", ephemeral=True)
        except Exception:
            pass

async def handle_start_game(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        game = bot.game_manager.get_game(interaction.channel.id)
        if not game:
            return await safe_interaction_reply(interaction, "❌ No active game!", ephemeral=True)
        if interaction.user.id != getattr(game, "creator_id", None):
            return await safe_interaction_reply(interaction, "❌ Only the game creator can start the game!", ephemeral=True)
        if getattr(game, "game_type", None) in ("rps_roulette", "rps") and len(getattr(game, "players", [])) != 2:
            return await safe_interaction_reply(interaction, "❌ RPS Roulette needs exactly 2 players!", ephemeral=True)
        if getattr(game, "game_type", None) == "roulette" and len(getattr(game, "players", [])) < 2:
            return await safe_interaction_reply(interaction, "❌ Need at least 2 players to start!", ephemeral=True)

        game.state = "playing"
        await log_game_start(game, interaction.guild)

        if getattr(game, "game_type", None) in ("rps_roulette", "rps"):
            res = bot.ui.create_rps_game_embed(game)
            if isinstance(res, tuple):
                embed, view = res
            else:
                embed = res
                view = None
            try:
                await interaction.response.edit_message(embed=embed, view=view)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to edit game message.", ephemeral=True)
        else:
            # set up current player index if not present
            game.current_player_index = getattr(game, "current_player_index", 0)
            current_player = await bot.get_user_safely(game.players[game.current_player_index], interaction.guild)
            res = bot.ui.create_game_turn_embed(game, current_player)
            if isinstance(res, tuple):
                embed, view = res
            else:
                embed = res
                view = None
            try:
                await interaction.response.edit_message(embed=embed, view=view)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to edit game message.", ephemeral=True)
            except Exception:
                await safe_interaction_reply(interaction, "❌ Error starting game.", ephemeral=True)
    except Exception:
        logger.exception("handle_start_game")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_start_game")
        try:
            await safe_interaction_reply(interaction, "❌ Error starting game.", ephemeral=True)
        except Exception:
            pass

async def handle_pull_trigger(interaction: discord.Interaction):
    """
    Robust pull trigger handler:

    1) Try game-manager level helper (bot.game_manager.pull_trigger) with different signatures.
    2) Try game instance method (game.pull_trigger or game.shoot).
    3) Fallback to local probabilistic simulation using game.mode / attributes.
    """
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()

        game = bot.game_manager.get_game(interaction.channel.id)
        if not game and hasattr(bot.game_manager, "_local_games"):
            try:
                game = bot.game_manager._local_games.get(interaction.channel.id)
            except Exception:
                game = None

        if not game or getattr(game, "state", None) != "playing":
            return await safe_interaction_reply(interaction, "❌ Game is not in progress!", ephemeral=True)

        # validate turn — allow for multiple ways game tracks current player
        current_index = getattr(game, "current_player_index", None)
        players = getattr(game, "players", [])
        # If game uses index-based turn tracking, enforce that
        if current_index is not None and players and interaction.user.id != players[current_index]:
            return await safe_interaction_reply(interaction, "❌ It's not your turn!", ephemeral=True)
        # Or game may use current_player attr (id)
        current_player_id = None
        try:
            if current_index is not None and players:
                current_player_id = players[current_index]
            elif hasattr(game, "current_player"):
                current_player_id = getattr(game, "current_player")
        except Exception:
            current_player_id = None
        if current_player_id is not None and not id_equals(interaction.user.id, current_player_id):
            return await safe_interaction_reply(interaction, "❌ It's not your turn!", ephemeral=True)

        # Notify user
        try:
            await interaction.response.send_message(f"{interaction.user.mention} pulls the trigger... 🔫")
        except Exception:
            # if response already used, attempt followup or safe reply
            try:
                await interaction.followup.send(f"{interaction.user.mention} pulls the trigger... 🔫")
            except Exception:
                pass

        await jitter_sleep(2.2, 1.2)

        # Try to call game-manager helper first (if provided)
        raw_result = None
        try:
            gm = getattr(bot, "game_manager", None)
            if gm and hasattr(gm, "pull_trigger"):
                # try multiple signatures
                try:
                    raw_result = gm.pull_trigger(interaction.channel.id, interaction.user.id)
                except TypeError:
                    try:
                        raw_result = gm.pull_trigger(interaction.channel.id)
                    except TypeError:
                        try:
                            raw_result = gm.pull_trigger()
                        except Exception:
                            raw_result = None
                except Exception:
                    raw_result = None
        except Exception:
            raw_result = None

        # If gm returned a coroutine, await it
        try:
            if asyncio.iscoroutine(raw_result):
                raw_result = await raw_result
        except Exception:
            pass

        # If no gm helper or returned nothing useful, try game instance method
        if raw_result is None:
            try:
                if hasattr(game, "pull_trigger"):
                    try:
                        raw_result = game.pull_trigger(interaction.user.id)
                    except TypeError:
                        try:
                            raw_result = game.pull_trigger()
                        except Exception:
                            raw_result = None
                elif hasattr(game, "shoot"):
                    try:
                        raw_result = game.shoot(interaction.user.id, interaction.user.id)
                    except TypeError:
                        try:
                            raw_result = game.shoot(interaction.user.id)
                        except Exception:
                            raw_result = None
            except Exception:
                raw_result = None

        # If the game method returned a coroutine, await it
        try:
            if asyncio.iscoroutine(raw_result):
                raw_result = await raw_result
        except Exception:
            pass

        # Standardize result if provided
        res = _standardize_pull_result(raw_result) if raw_result is not None else None

        # If nothing produced by game-level, do local simulation
        if res is None:
            # Local fallback simulation using game.mode or attributes
            mode = getattr(game, "mode", "normal")
            # Use sensible mapping:
            # normal -> 1/6, hard -> 2/6, hardcore -> 1/6 but no respin semantics ignored here
            prob_map = {"normal": 1/6.0, "hard": 2/6.0, "hardcore": 1/6.0}
            prob = prob_map.get(mode, 1/6.0)
            # If game provides bullets/chambers, use them
            try:
                chambers = int(getattr(game, "chambers", 6))
            except Exception:
                chambers = 6
            try:
                bullets = int(getattr(game, "bullets", None)) if getattr(game, "bullets", None) is not None else None
            except Exception:
                bullets = None
            if bullets is not None:
                # derive probability
                prob = min(max(float(bullets) / float(chambers), 0.0), 1.0)
            # perform random check
            eliminated = random.random() < prob
            res = {"eliminated": eliminated, "is_blank": not eliminated, "chamber_position": random.randint(1, chambers)}
            # If the game stores eliminated players, record locally
            if eliminated:
                res['loser_id'] = interaction.user.id

        # At this point res is standardized dict
        is_eliminated = bool(res.get("eliminated"))
        # If eliminated, ensure game manager is updated (prefer gm.mark_player_eliminated)
        if is_eliminated:
            try:
                if hasattr(bot.game_manager, "mark_player_eliminated"):
                    try:
                        bot.game_manager.mark_player_eliminated(interaction.channel.id, interaction.user.id)
                    except Exception:
                        # try calling with different signature
                        try:
                            bot.game_manager.mark_player_eliminated(interaction.channel.id, str(interaction.user.id))
                        except Exception:
                            pass
                else:
                    # fallback: modify stored local game object
                    if hasattr(game, "eliminated_players"):
                        try:
                            game.eliminated_players.append(interaction.user.id)
                        except Exception:
                            pass
                    if hasattr(game, "players") and interaction.user.id in game.players:
                        try:
                            game.players.remove(interaction.user.id)
                        except Exception:
                            pass
                    if hasattr(game, "state"):
                        try:
                            game.state = "ended"
                        except Exception:
                            pass
            except Exception:
                logger.exception("mark_player_eliminated call failed")
        # Handle recording stats and messages
        if is_eliminated:
            try:
                bot.stats_manager.record_game_result(interaction.user.id, interaction.guild.id if interaction.guild else None, False, "roulette", getattr(game, "mode", "normal"))
            except Exception:
                logger.exception("record stats loser")
            try:
                for pid in getattr(game, "players", []):
                    if pid != interaction.user.id:
                        try:
                            bot.stats_manager.record_game_result(pid, interaction.guild.id if interaction.guild else None, True, "roulette", getattr(game, "mode", "normal"))
                        except Exception:
                            pass
            except Exception:
                logger.exception("record stats winners")
            # Create elimination embed and announce
            embed = bot.ui.create_elimination_embed(interaction.user, game)
            try:
                await interaction.followup.send(embed=embed)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to post elimination message.", ephemeral=True)
            except Exception:
                try:
                    await safe_interaction_reply(interaction, embed=embed, ephemeral=True)
                except Exception:
                    pass
            # End game via gm.end_game if available, else fallback
            try:
                if hasattr(bot.game_manager, "end_game"):
                    try:
                        bot.game_manager.end_game(interaction.channel.id)
                    except Exception:
                        try:
                            bot.game_manager.end_game(interaction.channel.id)
                        except Exception:
                            pass
                else:
                    # fallback: set state
                    try:
                        game.state = "ended"
                    except Exception:
                        pass
            except Exception:
                logger.exception("end_game failed")
            # Detect and report wintrade if applicable
            try:
                wt_user, wt_count = await detect_wintrading(game)
                if wt_user and wt_count >= 3:
                    await send_wintrade_report(game, wt_user, wt_count)
            except Exception:
                logger.exception("wintrade detect roulette")
            # Log game end
            winner_id = None
            try:
                # pick first remaining player
                rem = [p for p in getattr(game, "players", []) if int(p) != int(interaction.user.id)]
                winner_id = rem[0] if rem else None
            except Exception:
                winner_id = None
            await log_game_end(game, interaction.guild, winner_id=winner_id, loser_id=interaction.user.id)
            return
        else:
            # survival
            try:
                await interaction.followup.send(embed=bot.ui.create_survival_embed(interaction.user, res))
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to post survival message.", ephemeral=True)
            except Exception:
                try:
                    await safe_interaction_reply(interaction, embed=bot.ui.create_survival_embed(interaction.user, res), ephemeral=True)
                except Exception:
                    pass
            # advance turn
            try:
                if hasattr(game, "advance_turn"):
                    try:
                        game.advance_turn()
                    except Exception:
                        # fallback to index
                        game.current_player_index = (getattr(game, "current_player_index", 0) + 1) % len(getattr(game, "players", []))
                else:
                    game.current_player_index = (getattr(game, "current_player_index", 0) + 1) % len(getattr(game, "players", []))
            except Exception:
                # best-effort: attempt to set using players list
                try:
                    idx = getattr(game, "current_player_index", 0)
                    game.current_player_index = (idx + 1) % max(len(getattr(game, "players", [])), 1)
                except Exception:
                    pass
            await jitter_sleep(1.6, 0.8)
            # prepare next turn embed + view
            try:
                next_player = await bot.get_user_safely(game.players[game.current_player_index], interaction.guild)
            except Exception:
                next_player = None
            res2 = bot.ui.create_game_turn_embed(game, next_player)
            if isinstance(res2, tuple):
                embed, view = res2
            else:
                embed = res2
                view = None
            try:
                await interaction.followup.send(embed=embed, view=view)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to post next turn message.", ephemeral=True)
            except Exception:
                try:
                    await safe_interaction_reply(interaction, embed=embed, view=view, ephemeral=True)
                except Exception:
                    pass
            return
    except Exception:
        logger.exception("handle_pull_trigger")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_pull_trigger")
        try:
            await safe_interaction_reply(interaction, "❌ Error pulling trigger.", ephemeral=True)
        except Exception:
            pass

async def handle_quit_game(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        game = bot.game_manager.get_game(interaction.channel.id)
        if not game:
            return await safe_interaction_reply(interaction, "❌ No active game!", ephemeral=True)
        if interaction.user.id not in getattr(game, "players", []):
            return await safe_interaction_reply(interaction, "❌ You're not in this game!", ephemeral=True)
        try:
            game.players.remove(interaction.user.id)
        except Exception:
            if hasattr(game, "remove_player"):
                try:
                    game.remove_player(interaction.user.id)
                except Exception:
                    pass
        if len(getattr(game, "players", [])) < 2 or (getattr(game, "game_type", None) in ("rps_roulette", "rps") and len(getattr(game, "players", [])) < 2):
            try:
                if hasattr(bot.game_manager, "end_game"):
                    bot.game_manager.end_game(interaction.channel.id)
                else:
                    game.state = "ended"
            except Exception:
                pass
            embed = bot.ui.create_game_ended_embed("Game ended - not enough players")
            try:
                await interaction.response.edit_message(embed=embed, view=None)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to edit message.", ephemeral=True)
            await log_game_end(game, interaction.guild, reason="Player quit - not enough players left")
        else:
            if getattr(game, "state", None) == "lobby":
                creator = await bot.get_user_safely(getattr(game, "creator_id", None), interaction.guild)
                if getattr(game, "game_type", None) in ("rps_roulette", "rps"):
                    embed = bot.ui.create_rps_lobby_embed(game, creator)
                else:
                    embed = bot.ui.create_game_lobby_embed(game, creator)
                try:
                    from ui_components import GameLobbyView
                    view = GameLobbyView(game)
                except Exception:
                    view = None
                try:
                    await interaction.response.edit_message(embed=embed, view=view)
                except discord.Forbidden:
                    await safe_interaction_reply(interaction, "❌ Bot missing permissions to edit lobby message.", ephemeral=True)
                except Exception:
                    await safe_interaction_reply(interaction, "❌ Error updating lobby.", ephemeral=True)
            else:
                try:
                    await interaction.response.send_message(f"{interaction.user.mention} has quit the game!")
                except Exception:
                    await safe_interaction_reply(interaction, f"{interaction.user.mention} has quit the game!", ephemeral=True)
    except Exception:
        logger.exception("handle_quit_game")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_quit_game")
        try:
            await safe_interaction_reply(interaction, "❌ Error quitting game.", ephemeral=True)
        except Exception:
            pass

async def handle_rps_choice(interaction: discord.Interaction, choice: Optional[str] = None):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        game = bot.game_manager.get_game(interaction.channel.id)
        if not game or getattr(game, "game_type", None) not in ("rps_roulette", "rps"):
            return await safe_interaction_reply(interaction, "❌ No active RPS roulette game!", ephemeral=True)
        if interaction.user.id not in getattr(game, "players", []):
            return await safe_interaction_reply(interaction, "❌ You're not in this game!", ephemeral=True)
        # Use choice provided by view callback if given
        if choice is None:
            choice = interaction.data.get('custom_id', '').split('_')[1] if interaction.data and 'custom_id' in interaction.data else None
        if not hasattr(game, 'rps_choices'):
            game.rps_choices = {}
        game.rps_choices[interaction.user.id] = choice
        # If both choices present, resolve using gm.resolve_rps_round if available
        if len(game.rps_choices) == 2:
            result = None
            try:
                if hasattr(bot.game_manager, "resolve_rps_round"):
                    result = bot.game_manager.resolve_rps_round(interaction.channel.id)
            except Exception:
                logger.exception("resolve_rps_round via game_manager failed")
            if not result:
                try:
                    if hasattr(game, "resolve_rps_round"):
                        result = game.resolve_rps_round()
                except Exception:
                    result = None
            if not result:
                await safe_interaction_reply(interaction, "❌ Could not resolve RPS round.", ephemeral=True)
                return
            if result.get("tie"):
                game.rps_choices = {}
                res = bot.ui.create_rps_tie_embed(game)
                if isinstance(res, tuple):
                    embed, view = res
                else:
                    embed = res
                    view = None
                try:
                    await interaction.response.edit_message(embed=embed, view=view)
                except discord.Forbidden:
                    await safe_interaction_reply(interaction, "❌ Bot missing permissions to update RPS message.", ephemeral=True)
            else:
                loser = await bot.get_user_safely(result["loser_id"], interaction.guild)
                winner = await bot.get_user_safely(result["winner_id"], interaction.guild)
                res = bot.ui.create_rps_result_embed(game, winner, loser, result)
                if isinstance(res, tuple):
                    embed, view = res
                else:
                    embed = res
                    view = None
                try:
                    await interaction.response.edit_message(embed=embed, view=view)
                except discord.Forbidden:
                    await safe_interaction_reply(interaction, "❌ Bot missing permissions to update RPS results.", ephemeral=True)
        else:
            res = bot.ui.create_rps_waiting_embed(game, interaction.user)
            if isinstance(res, tuple):
                embed, view = res
            else:
                embed = res
                view = None
            try:
                await interaction.response.edit_message(embed=embed, view=view)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to update RPS waiting message.", ephemeral=True)
    except Exception:
        logger.exception("handle_rps_choice")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_rps_choice")
        try:
            await safe_interaction_reply(interaction, "❌ Error processing RPS choice.", ephemeral=True)
        except Exception:
            pass

async def handle_shoot_roulette(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        game = bot.game_manager.get_game(interaction.channel.id)
        if not game or getattr(game, "game_type", None) not in ("rps_roulette", "rps"):
            return await safe_interaction_reply(interaction, "❌ No active RPS roulette game!", ephemeral=True)
        if getattr(game, "state", None) != "roulette_phase":
            return await safe_interaction_reply(interaction, "❌ Not in roulette phase!", ephemeral=True)
        try:
            await interaction.response.send_message("🔫 The loser picks up the gun and pulls the trigger...")
        except Exception:
            try:
                await interaction.followup.send("🔫 The loser picks up the gun and pulls the trigger...")
            except Exception:
                pass
        await jitter_sleep(2.2, 1.2)

        result = None
        # Prefer gm.shoot_roulette if available
        try:
            if hasattr(bot.game_manager, "shoot_roulette"):
                result = bot.game_manager.shoot_roulette(interaction.channel.id)
        except Exception:
            logger.exception("game_manager.shoot_roulette failed")

        if asyncio.iscoroutine(result):
            result = await result

        if result is None:
            try:
                if hasattr(game, "shoot_roulette"):
                    result = game.shoot_roulette()
                elif hasattr(game, "shoot"):
                    # try to call shoot with loser id if known
                    loser_id = getattr(game, "rps_loser", None)
                    if loser_id:
                        try:
                            result = game.shoot(loser_id)
                        except TypeError:
                            result = game.shoot()
                    else:
                        result = game.shoot()
            except Exception:
                result = None

        if not result:
            return await safe_interaction_reply(interaction, "❌ Unable to perform roulette shot.", ephemeral=True)

        std = _standardize_pull_result(result) or {}
        if std.get("eliminated"):
            loser_id = result.get("loser_id") or (game.rps_loser if hasattr(game, "rps_loser") else None)
            winner_id = result.get("winner_id") or (game.rps_winner if hasattr(game, "rps_winner") else None)
            try:
                bot.stats_manager.record_game_result(loser_id, interaction.guild.id if interaction.guild else None, False, "rps_roulette", game.mode)
                bot.stats_manager.record_game_result(winner_id, interaction.guild.id if interaction.guild else None, True, "rps_roulette", game.mode)
            except Exception:
                logger.exception("rps stats record")
            loser_user = await bot.get_user_safely(loser_id)
            winner_user = await bot.get_user_safely(winner_id)
            # Use the RPS-specific elimination embed
            embed = bot.ui.create_rps_elimination_embed(loser_user, winner_user, game)
            try:
                await interaction.followup.send(embed=embed)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to post rps elimination.", ephemeral=True)
            try:
                bot.game_manager.end_game(interaction.channel.id)
            except Exception:
                try:
                    game.state = "ended"
                except Exception:
                    pass
            try:
                wt_user, wt_count = await detect_wintrading(game)
                if wt_user and wt_count >= 3:
                    await send_wintrade_report(game, wt_user, wt_count)
            except Exception:
                logger.exception("rps wintrade")
            await log_game_end(game, interaction.guild, winner_id=winner_id, loser_id=loser_id)
        else:
            try:
                await interaction.followup.send(embed=bot.ui.create_rps_survival_embed(game))
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to post rps survival.", ephemeral=True)
            await jitter_sleep(1.6, 0.8)
            res = bot.ui.create_rps_game_embed(game)
            if isinstance(res, tuple):
                embed, view = res
            else:
                embed = res
                view = None
            try:
                await interaction.followup.send(embed=embed, view=view)
            except discord.Forbidden:
                await safe_interaction_reply(interaction, "❌ Bot missing permissions to update rps game.", ephemeral=True)
    except Exception:
        logger.exception("handle_shoot_roulette")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="handle_shoot_roulette")
        try:
            await safe_interaction_reply(interaction, "❌ Error shooting roulette.", ephemeral=True)
        except Exception:
            pass
# Announcement command â€” admin-only broadcast with anti-rate-limit jitter/backoff
@bot.tree.command(name="announce", description="Admin only â€” announce a message to all servers (embed)")
async def announce_cmd(interaction: discord.Interaction, message: str):
    try:
        # record last channel usage for admin
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()

        # admin only
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "âŒ You don't have permission to use this command.", ephemeral=True)

        # Basic validation
        if not message or not message.strip():
            return await safe_interaction_reply(interaction, "âŒ Please provide a non-empty message to announce.", ephemeral=True)

        # Defer response so the command doesn't time out while we iterate guilds
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            # fallback if response already done
            pass

        announce_embed = discord.Embed(
            title="ðŸ“£ Announcement",
            description=message,
            color=discord.Color.blurple(),
            timestamp=datetime.utcnow()
        )
        announce_embed.set_footer(text="Announcement from the bot admins")

        # Helper to pick a target channel for a guild
        def _get_target_channel_for_guild(guild: discord.Guild):
            # 1) log_manager preferred channel if present and resolvable
            try:
                lm = getattr(bot, "log_manager", None)
                if lm and hasattr(lm, "get_game_log_channel"):
                    # get_game_log_channel might be async â€” try to call synchronously if it's a simple dict
                    try:
                        # If it's coroutine-like, ignore here and fallback to other heuristics; we'll attempt to fetch via await below
                        ch_id = lm.game_log_channels.get(str(guild.id)) if getattr(lm, "game_log_channels", None) else None
                        if ch_id:
                            ch = bot.get_channel(int(ch_id))
                            if ch:
                                return ch
                    except Exception:
                        pass
            except Exception:
                pass

            # 2) last command channel tracked for guild
            try:
                ch_id = bot.last_command_channels.get(guild.id)
                if ch_id:
                    ch = bot.get_channel(ch_id)
                    if ch:
                        return ch
            except Exception:
                pass

            # 3) system channel
            try:
                if guild.system_channel and guild.system_channel.permissions_for(guild.me).send_messages:
                    return guild.system_channel
            except Exception:
                pass

            # 4) first text channel where bot can send messages
            try:
                for ch in guild.text_channels:
                    perms = ch.permissions_for(guild.me)
                    if perms.send_messages and perms.embed_links and perms.view_channel:
                        return ch
            except Exception:
                pass

            # 5) nothing found
            return None

        total = 0
        sent = 0
        perm_failures = 0
        other_failures = 0
        failed_guilds = []

        # iterate guilds sequentially with jitter to avoid simultaneous requests
        for g in list(bot.guilds):
            total += 1
            try:
                target = _get_target_channel_for_guild(g)

                # If a log_manager exposes an async getter, prefer calling it
                try:
                    lm = getattr(bot, "log_manager", None)
                    if lm and hasattr(lm, "get_game_log_channel"):
                        try:
                            maybe = lm.get_game_log_channel(g.id)
                            if asyncio.iscoroutine(maybe):
                                ch_id = await maybe
                            else:
                                ch_id = maybe
                            if ch_id:
                                ch_obj = bot.get_channel(int(ch_id)) if ch_id else None
                                if ch_obj:
                                    target = ch_obj
                        except Exception:
                            # ignore and use previous target
                            pass
                except Exception:
                    pass

                if not target:
                    perm_failures += 1
                    failed_guilds.append((g.id, "no suitable channel"))
                    # small sleep to space attempts
                    await jitter_sleep(0.25, 0.2)
                    continue

                # Use your post_to_channel helper that handles Forbidden and retries
                msg = await post_to_channel(target, embed=announce_embed)
                if msg:
                    sent += 1
                else:
                    # post_to_channel already logs permission errors; classify based on channel perms
                    perm = False
                    try:
                        perms = target.permissions_for(g.me)
                        if not perms.send_messages or not perms.view_channel:
                            perm = True
                    except Exception:
                        perm = False
                    if perm:
                        perm_failures += 1
                        failed_guilds.append((g.id, f"missing perms in {getattr(target,'id', None)}"))
                    else:
                        other_failures += 1
                        failed_guilds.append((g.id, f"unknown failure for channel {getattr(target,'id', None)}"))
                # Jitter between sends to avoid hitting per-route rate limits
                await jitter_sleep(1.2, 0.7)
            except Exception as e:
                other_failures += 1
                failed_guilds.append((g.id, f"exception: {str(e)[:200]}"))
                # small sleep to back off after a real exception
                await asyncio.sleep(1.5)

        # Compose a summary and send as followup (ephemeral)
        summary_lines = [
            f"Total guilds: {total}",
            f"Sent: {sent}",
            f"Permission issues / no channel: {perm_failures}",
            f"Other failures: {other_failures}"
        ]
        if failed_guilds and len(failed_guilds) <= 10:
            summary_lines.append("Failed guilds (sample):")
            for gid, reason in failed_guilds:
                summary_lines.append(f"- {gid}: {reason}")
        elif failed_guilds:
            summary_lines.append(f"Failed guilds (count): {len(failed_guilds)} â€” run the command again for details or check logs.")

        try:
            await interaction.followup.send("\n".join(summary_lines), ephemeral=True)
        except Exception:
            # Fallback: try safe reply
            await safe_interaction_reply(interaction, "\n".join(summary_lines), ephemeral=True)
    except Exception:
        logger.exception("announce_cmd failed")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, command="announce_cmd")
        try:
            await safe_interaction_reply(interaction, " Error running announcement.", ephemeral=True)
        except Exception:
            pass
# ======= Slash commands & admin commands =======
@bot.tree.command(name="roulette", description="Start a Russian Roulette game")
async def roulette_cmd(interaction: discord.Interaction, players: int = 6):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned from using this bot.", ephemeral=True)
        if not interaction.channel or not interaction.guild:
            return await safe_interaction_reply(interaction, "❌ Command only works in server channels!", ephemeral=True)
        if players < 2 or players > 6:
            return await safe_interaction_reply(interaction, "❌ Player count must be 2-6!", ephemeral=True)
        if bot.game_manager.get_game(interaction.channel.id):
            return await safe_interaction_reply(interaction, "❌ Game already running here!", ephemeral=True)
        view = discord.ui.View()
        select = discord.ui.Select(placeholder="Choose game mode...", options=[
            discord.SelectOption(label="Normal", value="normal", description="1/6 chance to get shot"),
            discord.SelectOption(label="Hard", value="hard", description="2/6 chance to get shot"),
            discord.SelectOption(label="Hardcore", value="hardcore", description="1/6 chance, no respin")
        ])

        async def mode_callback(inner: discord.Interaction):
            try:
                if hasattr(bot.game_manager, "create_roulette_game"):
                    game = bot.game_manager.create_roulette_game(channel_id=inner.channel.id, guild_id=inner.guild.id, creator_id=inner.user.id, mode=select.values[0].lower(), max_players=players)
                else:
                    game = bot.game_manager.create_roulette_game(inner.channel.id, inner.guild.id, inner.user.id, select.values[0].lower(), players)
            except Exception:
                logger.exception("create_roulette_game failed; attempting fallback instantiation")
                try:
                    if RouletteGame is not None:
                        game = RouletteGame(inner.channel.id, inner.guild.id, inner.user.id, select.values[0].lower(), players)
                        if not hasattr(bot.game_manager, "_local_games"):
                            bot.game_manager._local_games = {}
                        bot.game_manager._local_games[inner.channel.id] = game
                    else:
                        await safe_interaction_reply(inner, "❌ Cannot create game: roulette backend missing.", ephemeral=True)
                        return
                except Exception:
                    logger.exception("fallback instantiate roulette failed")
                    await safe_interaction_reply(inner, "❌ Error creating game.", ephemeral=True)
                    return

            if not hasattr(bot.game_manager, "_local_games"):
                bot.game_manager._local_games = {}
            bot.game_manager._local_games[inner.channel.id] = game

            if not hasattr(bot.game_manager, "active_games"):
                bot.game_manager.active_games = {}
            bot.game_manager.active_games[inner.channel.id] = game

            try:
                game.guild_id = inner.guild.id
                game.channel_id = inner.channel.id
            except Exception:
                pass

            try:
                from ui_components import GameLobbyView
                lobby_view = GameLobbyView(game)
            except Exception:
                lobby_view = None

            embed = discord.Embed(title="🎮 Russian Roulette Lobby", description=f"**Host:** {inner.user.mention}\n**Mode:** {select.values[0].title()}\n**Max Players:** {players}", color=discord.Color.red())
            embed.add_field(name=f"Players (1/{players})", value=f"1. {inner.user.mention}", inline=False)

            try:
                await inner.response.edit_message(embed=embed, view=lobby_view)
            except discord.Forbidden:
                await safe_interaction_reply(inner, "❌ Bot missing permissions to create lobby.", ephemeral=True)
            except Exception:
                await safe_interaction_reply(inner, "❌ Error creating lobby.", ephemeral=True)

        select.callback = mode_callback
        view.add_item(select)
        embed = discord.Embed(title="🎮 Russian Roulette", description=f"**{interaction.user.name}** wants to play with **{players} players**!", color=discord.Color.red())
        await safe_interaction_reply(interaction, embed=embed, view=view, ephemeral=False)
    except Exception:
        logger.exception("roulette_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="roulette_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error starting game.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="rps-roulette", description="Start Rock Paper Scissors Roulette")
async def rps_roulette_cmd(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        if not interaction.channel or not interaction.guild:
            return await safe_interaction_reply(interaction, "❌ Command only works in server channels!", ephemeral=True)
        if bot.game_manager.get_game(interaction.channel.id):
            return await safe_interaction_reply(interaction, "❌ Game already running here!", ephemeral=True)
        view = discord.ui.View()
        select = discord.ui.Select(placeholder="Choose game mode...", options=[
            discord.SelectOption(label="Normal", value="normal", description="1/6 chance for loser"),
            discord.SelectOption(label="Hard", value="hard", description="2/6 chance for loser"),
            discord.SelectOption(label="Hardcore", value="hardcore", description="1/6 chance, no respin")
        ])

        async def mode_callback(inner: discord.Interaction):
            try:
                if hasattr(bot.game_manager, "create_rps_roulette_game"):
                    game = bot.game_manager.create_rps_roulette_game(channel_id=inner.channel.id, guild_id=inner.guild.id, creator_id=inner.user.id, mode=select.values[0].lower())
                else:
                    game = bot.game_manager.create_rps_roulette_game(inner.channel.id, inner.guild.id, inner.user.id, select.values[0].lower())
            except Exception:
                logger.exception("create_rps_roulette_game failed; attempting fallback instantiation")
                try:
                    if RPSRouletteGame is not None:
                        game = RPSRouletteGame(inner.channel.id, inner.guild.id, inner.user.id, select.values[0].lower())
                        if not hasattr(bot.game_manager, "_local_games"):
                            bot.game_manager._local_games = {}
                        bot.game_manager._local_games[inner.channel.id] = game
                    else:
                        await safe_interaction_reply(inner, "❌ Cannot create game: rps_roulette backend missing.", ephemeral=True)
                        return
                except Exception:
                    logger.exception("fallback instantiate rps_roulette failed")
                    await safe_interaction_reply(inner, "❌ Error creating game.", ephemeral=True)
                    return

            if not hasattr(bot.game_manager, "_local_games"):
                bot.game_manager._local_games = {}
            bot.game_manager._local_games[inner.channel.id] = game

            if not hasattr(bot.game_manager, "active_games"):
                bot.game_manager.active_games = {}
            bot.game_manager.active_games[inner.channel.id] = game

            try:
                game.guild_id = inner.guild.id
                game.channel_id = inner.channel.id
            except Exception:
                pass

            try:
                from ui_components import GameLobbyView
                lobby_view = GameLobbyView(game)
            except Exception:
                lobby_view = None

            embed = discord.Embed(title="✂️ RPS Roulette Lobby", description=f"**Host:** {inner.user.mention}\n**Mode:** {select.values[0].title()}", color=discord.Color.blue())
            embed.add_field(name="Players (1/2)", value=f"1. {inner.user.mention}", inline=False)

            try:
                await inner.response.edit_message(embed=embed, view=lobby_view)
            except discord.Forbidden:
                await safe_interaction_reply(inner, "❌ Bot missing permissions to create rps lobby.", ephemeral=True)
            except Exception:
                await safe_interaction_reply(inner, "❌ Error creating rps lobby.", ephemeral=True)

        select.callback = mode_callback
        view.add_item(select)
        embed = discord.Embed(title="✂️ RPS Roulette", description=f"**{interaction.user.name}** wants to play!", color=discord.Color.blue())
        await safe_interaction_reply(interaction, embed=embed, view=view, ephemeral=False)
    except Exception:
        logger.exception("rps_roulette_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="rps_roulette_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error starting RPS roulette.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="competitive", description="Play competitive roulette")
async def competitive_cmd(interaction: discord.Interaction):
    try:
        await start_competitive_flow(interaction)
    except Exception:
        logger.exception("competitive_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="competitive_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error starting competitive flow.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="competitive_info", description="Competitive Mode Rules & Information")
async def competitive_info_cmd(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        title = "🎯 Competitive Mode Rules & Information"
        description = (
            "Before playing Competitive Mode for the first time, please read the rules and information below carefully.\n"
            "We reserve the right to ban any user who breaks these rules.\n\n"
            "Self-shoot Abuse / Wintrading\n"
            "Asking a friend to intentionally shoot themselves so you can win is not allowed.\n"
            "This behavior is considered wintrading and is a bannable offense.\n\n"
            "Using Alternate (ALT) Accounts\n"
            "Using ALT accounts for wintrading is not allowed and will result in bans.\n\n"
            "Bot Raiding\n"
            "Using self-bots or automated accounts to raid Competitive Mode is a bannable offense.\n\n"
            "AFK Behavior\n"
            "Unintentional AFK is not bannable if it does not happen repeatedly. Intentional AFK is not allowed.\n\n"
            "Competitive Mode Explained\n"
            "Competitive Mode is a ranked game mode where you compete against other players to earn a rank.\n"
            "You can view your statistics using the /stats command.\n"
            "Each player starts with 3 hearts.\n"
            "On each turn, you may choose to shoot yourself or your opponent.\n"
            "There is a 1/3 chance in Hard, 1/6 in Normal (typical mapping), see modes for details.\n\n"
            "AFK Reporting\n"
            "If your opponent is AFK, please use the AFK report button.\n\n"
            "Support server: https://discord.gg/4zpJBndY69\n"
        )
        embed = discord.Embed(title=title, description=description, color=discord.Color.purple())
        await safe_interaction_reply(interaction, embed=embed, ephemeral=False)
    except Exception:
        logger.exception("competitive_info_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="competitive_info_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error showing competitive info.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="leaderboard", description="View the leaderboard")
async def leaderboard_cmd(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        view = discord.ui.View()
        select = discord.ui.Select(placeholder="Choose leaderboard type...", options=[
            discord.SelectOption(label="Server Leaderboard", value="local", description="This server's leaderboard"),
            discord.SelectOption(label="Global Leaderboard", value="global", description="Global casual leaderboard"),
            discord.SelectOption(label="Competitive Global", value="comp_global", description="Global competitive leaderboard"),
            discord.SelectOption(label="Competitive Server", value="comp_local", description="Server competitive leaderboard")
        ])

        async def scope_callback(inner: discord.Interaction):
            scope = select.values[0]
            if scope in ["local", "comp_local"] and not inner.guild:
                await safe_interaction_reply(inner, "❌ Server leaderboard only works in servers!", ephemeral=True)
                return
            embed = discord.Embed(color=0xffd700)
            if scope == "local":
                data = bot.stats_manager.get_leaderboard(guild_id=inner.guild.id); title = "🏆 Server Leaderboard"
            elif scope == "global":
                data = bot.stats_manager.get_leaderboard(); title = "🏆 Global Leaderboard"
            elif scope == "comp_global":
                data = bot.db.get_competitive_leaderboard(); title = "🏆 Competitive Global Leaderboard"
            else:
                data = bot.db.get_competitive_leaderboard(); title = "🏆 Competitive Leaderboard"
            embed.title = title
            if not data:
                embed.description = "No data available yet. Play some games!"
            else:
                leaderboard_text = []
                for i, entry in enumerate(data[:10], 1):
                    medal = ["🥇", "🥈", "🥉"][i - 1] if i <= 3 else f"{i}."
                    if scope in ["comp_global", "comp_local"]:
                        user = await bot.get_user_safely(entry['user_id'], inner.guild)
                        username = format_username(user) if user else f"Unknown ({entry['user_id']})"
                        rank = calculate_rank(entry['points'])
                        leaderboard_text.append(f"{medal} **{username}**\n   Rank: {rank} | Points: {entry['points']} | W: {entry['wins']} L: {entry['losses']}")
                    else:
                        user = await bot.get_user_safely(entry['user_id'], inner.guild)
                        username = format_username(user) if user else f"Unknown ({entry['user_id']})"
                        win_rate = (entry['wins'] / entry['games_played'] * 100) if entry['games_played'] > 0 else 0
                        leaderboard_text.append(f"{medal} **{username}**\n   Score: {entry['total_score']} | W: {entry['wins']} L: {entry['losses']} | WR: {win_rate:.1f}%")
                embed.description = "\n".join(leaderboard_text)
            if scope in ["comp_global", "comp_local"]:
                embed.set_footer(text="Competitive Ranking System")
            else:
                embed.set_footer(text="Scoring: +2 for wins, -1 for losses")
            try:
                await inner.response.edit_message(embed=embed, view=None)
            except discord.Forbidden:
                await safe_interaction_reply(inner, "❌ Bot missing permissions to show leaderboard here.", ephemeral=True)
            except Exception:
                await safe_interaction_reply(inner, "❌ Error showing leaderboard.", ephemeral=True)

        select.callback = scope_callback
        view.add_item(select)
        embed = discord.Embed(title="🏆 Leaderboards", description="Select leaderboard type:", color=0xffd700)
        await safe_interaction_reply(interaction, embed=embed, view=view, ephemeral=False)
    except Exception:
        logger.exception("leaderboard_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="leaderboard_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error loading leaderboard.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="stats", description="View your statistics")
async def stats_cmd(interaction: discord.Interaction, user: discord.Member = None, competitive: bool = False):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        target = user or interaction.user
        if competitive:
            stats = bot.db.get_competitive_stats(target.id)
            rank = calculate_rank(stats['points'])
            embed = discord.Embed(title=f"📊 Competitive Stats - {format_username(target)}", color=discord.Color.purple())
            embed.add_field(name="🏆 Rank", value=rank, inline=True)
            embed.add_field(name="📈 Points", value=stats['points'], inline=True)
            embed.add_field(name="⚡ Current Win Streak", value=stats['win_streak'], inline=True)
            embed.add_field(name="🔥 Highest Win Streak", value=stats['highest_win_streak'], inline=True)
            embed.add_field(name="✅ Wins", value=stats['wins'], inline=True)
            embed.add_field(name="❌ Losses", value=stats['losses'], inline=True)
            embed.add_field(name="🎮 Games Played", value=stats['games_played'], inline=True)
            if stats['games_played'] > 0:
                win_rate = (stats['wins'] / stats['games_played']) * 100
                embed.add_field(name="📊 Win Rate", value=f"{win_rate:.1f}%", inline=True)
            embed.add_field(name="⭐ Highest Rank", value=stats['highest_rank'], inline=True)
        else:
            global_stats = bot.stats_manager.get_user_stats(target.id)
            local_stats = bot.stats_manager.get_user_stats(target.id, interaction.guild.id if interaction.guild else None)
            embed = discord.Embed(title=f"📊 Stats - {format_username(target)}", color=discord.Color.blue())
            embed.add_field(name="🌍 Global Stats", value=f"**Wins:** {global_stats['wins']}\n**Losses:** {global_stats['losses']}\n**Games:** {global_stats['games_played']}\n**Score:** {global_stats['total_score']}", inline=True)
            embed.add_field(name="🏠 Server Stats", value=f"**Wins:** {local_stats['wins']}\n**Losses:** {local_stats['losses']}\n**Games:** {local_stats['games_played']}\n**Score:** {local_stats['total_score']}", inline=True)
        await safe_interaction_reply(interaction, embed=embed, ephemeral=False)
    except Exception:
        logger.exception("stats_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="stats_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error fetching stats.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="end", description="Vote to end the current game")
async def end_cmd(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        game = bot.game_manager.get_game(interaction.channel.id)
        if not game:
            return await safe_interaction_reply(interaction, "❌ No active game here!", ephemeral=True)
        if interaction.user.id not in getattr(game, "players", []):
            return await safe_interaction_reply(interaction, "❌ You're not in this game!", ephemeral=True)
        votes_needed = len(game.players) // 2 + 1
        if not hasattr(game, "end_votes"):
            game.end_votes = set()
        game.end_votes.add(interaction.user.id)
        if len(game.end_votes) >= votes_needed:
            try:
                bot.game_manager.end_game(interaction.channel.id)
            except Exception:
                try:
                    game.state = "ended"
                except Exception:
                    pass
            embed = bot.ui.create_game_ended_embed("Game ended by vote")
            await safe_interaction_reply(interaction, embed=embed, ephemeral=False)
            await log_game_end(game, interaction.guild, reason="Player vote")
        else:
            votes_remaining = votes_needed - len(game.end_votes)
            await safe_interaction_reply(interaction, f"🗳️ Vote registered! Need {votes_remaining} more votes.", ephemeral=True)
    except Exception:
        logger.exception("end_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="end_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error processing vote.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="help", description="Get help information")
async def help_cmd(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        desc = (
            "• Russian Roulette: 2-6 players, take turns pulling the trigger\n"
            "• RPS Roulette: Exactly 2 players required\n"
            "• Use buttons to join, start, or interact with games\n"
            "• Vote to end games with `/end` command\n"
            "• Scoring: +2 points for wins, -1 for losses\n\n"
            "If you would like to know more about competitive use `/competitive_info` instead\n\n"
            "Support server: https://discord.gg/4zpJBndY69\n\n"
            "Use `/competitive_info` to display Competitive Mode Rules & Information."
        )
        embed = discord.Embed(title="🤖 Bot Help", description=desc, color=discord.Color.blue())
        await safe_interaction_reply(interaction, embed=embed, ephemeral=False)
    except Exception:
        logger.exception("help_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="help_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error displaying help.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="vote", description="Support the bot on Top.gg")
async def vote_cmd(interaction: discord.Interaction):
    try:
        if interaction.guild and interaction.channel:
            bot.last_command_channels_user[(interaction.user.id, interaction.guild.id)] = interaction.channel.id
            bot._save_user_channels()
        if bot.is_user_banned(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You are banned.", ephemeral=True)
        embed = discord.Embed(title="Enjoying the bot?", description="Please consider voting for us on [Top.gg](https://top.gg/bot/1398546392863211572)!", color=discord.Color.blurple())
        embed.set_thumbnail(url="https://top.gg/images/dblnew.png")
        await safe_interaction_reply(interaction, embed=embed, ephemeral=False)
    except Exception:
        logger.exception("vote_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="vote_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error sending vote message.", ephemeral=True)
        except Exception:
            pass

# ======= Admin commands (ban/unban/banlist/season_reset/data_reset) =======
@bot.tree.command(name="set-logs", description="Set the channel for game logs")
async def set_logs(interaction: discord.Interaction, channel: discord.TextChannel):
    try:
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You don't have permission.", ephemeral=True)
        if not hasattr(bot, "log_manager"):
            bot.log_manager = type("LM", (object,), {})()
            bot.log_manager.game_log_channels = {}
            async def _get(gid): return None
            bot.log_manager.get_game_log_channel = _get
            async def _set(gid, cid): bot.log_manager.game_log_channels[gid] = cid
            bot.log_manager.set_game_log_channel = _set
        await bot.log_manager.set_game_log_channel(interaction.guild.id, channel.id)
        try:
            with open("game_log_channels.json", "w") as fh:
                json.dump({str(k): v for k, v in bot.log_manager.game_log_channels.items()}, fh)
        except Exception:
            logger.exception("save game_log_channels")
        embed = discord.Embed(title="✅ Game Log Channel Set", description=f"Game logs will now be sent to {channel.mention}", color=discord.Color.green())
        await safe_interaction_reply(interaction, embed=embed, ephemeral=True)
    except Exception:
        logger.exception("set_logs")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="set_logs")
        try:
            await safe_interaction_reply(interaction, "❌ Error setting log channel.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="ban", description="Ban a user from using the bot (Admin only)")
async def ban_cmd(interaction: discord.Interaction, user_id: str, reason: str, days: int = 0, points_deduction: int = 0):
    try:
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You don't have permission to use this command.", ephemeral=True)
        try:
            uid = int(user_id)
        except Exception:
            return await safe_interaction_reply(interaction, "❌ Invalid user id.", ephemeral=True)
        if bot.is_user_banned(uid):
            return await safe_interaction_reply(interaction, f"❌ {uid} is already banned.", ephemeral=True)
        if points_deduction < 0 or points_deduction > 100:
            return await safe_interaction_reply(interaction, "❌ Points deduction must be between 0-100%.", ephemeral=True)
        bot.ban_user(uid, reason, days, interaction.user.id, points_deduction)
        dm_sent = False
        try:
            u = await bot.get_user_safely(uid)
            if u:
                emb = discord.Embed(title="🔨 You were banned", color=discord.Color.red())
                emb.add_field(name="Reason", value=reason, inline=False)
                emb.add_field(name="Duration", value=(f"{days} day(s)" if days > 0 else "Permanent"), inline=False)
                emb.add_field(name="Banned by", value=interaction.user.mention, inline=False)
                await u.send(embed=emb)
                dm_sent = True
        except Exception:
            dm_sent = False
        resp = discord.Embed(title="✅ User banned", color=discord.Color.green())
        resp.add_field(name="User ID", value=f"{uid}")
        resp.add_field(name="Reason", value=reason)
        resp.add_field(name="Duration", value=(f"{days} day(s)" if days > 0 else "Permanent"))
        resp.add_field(name="Points Deduction", value=f"{points_deduction}%")
        resp.add_field(name="DM Sent", value="✅" if dm_sent else "❌")
        await safe_interaction_reply(interaction, embed=resp, ephemeral=True)
    except Exception:
        logger.exception("ban_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="ban_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error banning user.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="unban", description="Unban a user from using the bot (Admin only)")
async def unban_cmd(interaction: discord.Interaction, user_id: str):
    try:
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You don't have permission.", ephemeral=True)
        try:
            uid = int(user_id)
        except ValueError:
            return await safe_interaction_reply(interaction, "❌ Invalid user id.", ephemeral=True)
        if not bot.is_user_banned(uid):
            return await safe_interaction_reply(interaction, "❌ User not banned.", ephemeral=True)
        success = bot.unban_user(uid)
        if success:
            try:
                u = await bot.fetch_user(uid)
                emb = discord.Embed(title="✅ You were unbanned", color=discord.Color.green())
                emb.add_field(name="Info", value="Your ban has been lifted. You can now use the bot again.")
                try:
                    await u.send(embed=emb)
                except Exception:
                    pass
            except Exception:
                pass
            await safe_interaction_reply(interaction, "✅ User unbanned.", ephemeral=True)
        else:
            await safe_interaction_reply(interaction, "❌ Failed to unban.", ephemeral=True)
    except Exception:
        logger.exception("unban_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="unban_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error unbanning user.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="banlist", description="Show banned users (Admin only)")
async def banlist_cmd(interaction: discord.Interaction):
    try:
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You don't have permission.", ephemeral=True)
        if not bot.banned_users:
            return await safe_interaction_reply(interaction, "📜 No banned users.", ephemeral=True)
        embed = discord.Embed(title="📜 Banned Users", color=discord.Color.orange())
        for uid, info in list(bot.banned_users.items()):
            dur = "Permanent"
            if info.get('banned_until'):
                dur = info.get('banned_until')
            embed.add_field(name=f"User ID: {uid}", value=f"Reason: {info.get('reason','')}\nDuration: {dur}\nBanned by: <@{info.get('banned_by',0)}>", inline=False)
        await safe_interaction_reply(interaction, embed=embed, ephemeral=True)
    except Exception:
        logger.exception("banlist_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="banlist_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error showing banlist.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="season_reset", description="Reset competitive season (Admin only)")
async def season_reset_cmd(interaction: discord.Interaction):
    try:
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You don't have permission.", ephemeral=True)
        bot.db.reset_competitive_season()
        await safe_interaction_reply(interaction, embed=discord.Embed(title="🔄 Season Reset", description="Competitive season reset (points halved)", color=discord.Color.green()), ephemeral=True)
    except Exception:
        logger.exception("season_reset_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="season_reset_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error resetting season.", ephemeral=True)
        except Exception:
            pass

@bot.tree.command(name="data_reset", description="Reset user data (Admin only)")
async def data_reset_cmd(interaction: discord.Interaction, user: discord.User):
    try:
        if not is_admin_user(interaction.user.id):
            return await safe_interaction_reply(interaction, "❌ You don't have permission.", ephemeral=True)
        bot.db.reset_user_data(user.id)
        await safe_interaction_reply(interaction, embed=discord.Embed(title="🔄 Data Reset", description=f"Data for {user.mention} reset.", color=discord.Color.green()), ephemeral=True)
    except Exception:
        logger.exception("data_reset_cmd")
        await log_error_to_channel(traceback.format_exc(), user_id=interaction.user.id if interaction else None, guild_id=interaction.guild.id if interaction and interaction.guild else None, command="data_reset_cmd")
        try:
            await safe_interaction_reply(interaction, "❌ Error resetting data.", ephemeral=True)
        except Exception:
            pass

# ======= on_guild_join / on_guild_remove events (with owner id, server count, shard info) =======
@bot.event
async def on_guild_join(guild: discord.Guild):
    try:
        channel = bot.get_channel(LOG_CHANNEL_ID)
        if not channel:
            logger.warning("Log channel not found for on_guild_join")
            return

        owner_id = None
        try:
            owner_id = getattr(guild, "owner_id", None)
            if owner_id is None and guild.owner:
                owner_id = guild.owner.id
        except Exception:
            owner_id = None

        shard_id = getattr(bot, "shard_id", None)
        shard_count = getattr(bot, "shard_count", None)
        server_count = len(bot.guilds) if hasattr(bot, "guilds") else None

        embed = discord.Embed(
            title="Bot Joined Server",
            color=discord.Color.green()
        )
        embed.add_field(name="Server Name", value=guild.name, inline=False)
        embed.add_field(name="Server ID", value=str(guild.id), inline=False)
        embed.add_field(name="Member Count", value=str(guild.member_count), inline=False)
        if owner_id:
            embed.add_field(name="Owner ID", value=str(owner_id), inline=True)
        if server_count is not None:
            embed.add_field(name="Bot Server Count", value=str(server_count), inline=True)
        if shard_id is not None or shard_count is not None:
            embed.add_field(name="Shard Info", value=f"Shard: {shard_id} / {shard_count}" if shard_id is not None and shard_count is not None else f"Shard Count: {shard_count}", inline=True)

        if guild.icon:
            try:
                embed.set_thumbnail(url=guild.icon.url)
            except Exception:
                try:
                    embed.set_thumbnail(url=str(guild.icon))
                except Exception:
                    pass

        await post_to_channel(channel, embed=embed)
    except Exception:
        logger.exception("on_guild_join: failed to send log")
        await log_error_to_channel(traceback.format_exc(), guild_id=guild.id if guild else None, command="on_guild_join")

@bot.event
async def on_guild_remove(guild: discord.Guild):
    try:
        channel = bot.get_channel(LOG_CHANNEL_ID)
        if not channel:
            logger.warning("Log channel not found for on_guild_remove")
            return

        owner_id = None
        try:
            owner_id = getattr(guild, "owner_id", None)
            if owner_id is None and guild.owner:
                owner_id = guild.owner.id
        except Exception:
            owner_id = None

        shard_id = getattr(bot, "shard_id", None)
        shard_count = getattr(bot, "shard_count", None)
        server_count = len(bot.guilds) if hasattr(bot, "guilds") else None

        embed = discord.Embed(
            title="Bot Removed From Server",
            color=discord.Color.red()
        )
        embed.add_field(name="Server Name", value=guild.name, inline=False)
        embed.add_field(name="Server ID", value=str(guild.id), inline=False)
        if owner_id:
            embed.add_field(name="Owner ID", value=str(owner_id), inline=True)
        if server_count is not None:
            embed.add_field(name="Bot Server Count", value=str(server_count), inline=True)
        if shard_id is not None or shard_count is not None:
            embed.add_field(name="Shard Info", value=f"Shard: {shard_id} / {shard_count}" if shard_id is not None and shard_count is not None else f"Shard Count: {shard_count}", inline=True)

        await post_to_channel(channel, embed=embed)
    except Exception:
        logger.exception("on_guild_remove: failed to send log")
        await log_error_to_channel(traceback.format_exc(), guild_id=guild.id if guild else None, command="on_guild_remove")

# ======= on_ready & global error handler =======
@bot.event
async def on_ready():
    try:
        bot.startup_time = datetime.utcnow()
    except Exception:
        pass
    logger.info(f"{bot.user} connected — shards: {bot.shard_count}")

@bot.event
async def on_error(event, *args, **kwargs):
    try:
        tb = traceback.format_exc()
        logger.exception(f"Global on_error: event={event}")
        await log_error_to_channel(tb, command=f"on_error_{event}")
    except Exception:
        logger.exception("on_error logging failed")

# ======= Run =======
if __name__ == "__main__":
    if not TOKEN or TOKEN.startswith("REPLACE"):
        logger.error("Please set your bot TOKEN in the BOT_TOKEN environment variable or in this file.")
    else:
        try:
            bot.run(TOKEN)
        except Exception:
            logger.exception("Bot failed to start")
            try:
                asyncio.run(log_error_to_channel(traceback.format_exc(), command="startup"))
            except Exception:
                pass