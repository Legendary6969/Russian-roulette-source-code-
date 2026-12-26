import random

import asyncio

from datetime import datetime

from discord.ui import View, Button

import discord

class CompetitiveGame:

    def __init__(self, match_id, player1_id, player2_id, is_bot=False):

        self.match_id = match_id

        self.player1_id = player1_id

        self.player2_id = player2_id

        self.is_bot = is_bot

        self.bot_id = player2_id if is_bot else None

        self.state = "waiting"

        self.channel = None

        self.current_player = player1_id

        self.player1_hearts = 3

        self.player2_hearts = 3

        self.cylinder = [0, 0, 0, 0, 0, 0]  # 0 = blank, 1 = live

        self.chamber_position = 0

        self.game_log = []

        # Track self-shots per player for wintrade detection / heuristics

        self.self_shots_count = {player1_id: 0, player2_id: 0}

        self.last_action_time = datetime.now()

        self.match_start_time = datetime.now()

        # Initialize cylinder with 2 live rounds (as in original behavior)

        live_positions = random.sample(range(6), 2)

        for pos in live_positions:

            self.cylinder[pos] = 1

    def spin_cylinder(self):

        self.chamber_position = random.randint(0, 5)

    def shoot(self, shooter_id, target_id):

        """Shoot at target, return True if hit"""

        self.last_action_time = datetime.now()

        # Record action in game log

        target_str = "themself" if shooter_id == target_id else "opponent"

        self.game_log.append(f"<@{shooter_id}> shoots at {target_str}")

        # Update self-shot counters

        if shooter_id == target_id:

            self.self_shots_count[shooter_id] += 1

        else:

            # Reset consecutive self-shot counter when shooting opponent

            self.self_shots_count[shooter_id] = 0

        # Check bullet at current chamber position

        bullet = self.cylinder[self.chamber_position]

        if bullet == 1:  # Live round -> hit

            if target_id == self.player1_id:

                self.player1_hearts -= 1

            else:

                self.player2_hearts -= 1

            # Advance chamber

            self.chamber_position = (self.chamber_position + 1) % 6

            return True

        else:  # Blank -> miss

            self.chamber_position = (self.chamber_position + 1) % 6

            return False

    def switch_turn(self):

        if self.current_player == self.player1_id:

            self.current_player = self.player2_id

        else:

            self.current_player = self.player1_id

    def check_winner(self):

        if self.player1_hearts <= 0:

            return self.player2_id

        elif self.player2_hearts <= 0:

            return self.player1_id

        return None

class CompetitiveMatchmaking:

    def __init__(self):

        self.waiting_players = []

        self.active_matches = {}

        self.match_counter = 0

    def add_player(self, player_id, rank_points):

        """Add player to matchmaking queue"""

        self.waiting_players.append({

            "player_id": player_id,

            "rank_points": rank_points,

            "join_time": datetime.now()

        })

    def remove_player(self, player_id):

        """Remove player from matchmaking queue"""

        self.waiting_players = [p for p in self.waiting_players if p["player_id"] != player_id]

    def find_match(self, player_id):

        """Find match for player (simple FIFO with rank-diff tolerance)"""

        if len(self.waiting_players) < 2:

            return None

        # FIFO by join time

        self.waiting_players.sort(key=lambda x: x["join_time"])

        player_data = next((p for p in self.waiting_players if p["player_id"] == player_id), None)

        if not player_data:

            return None

        for opponent in self.waiting_players:

            if opponent["player_id"] == player_id:

                continue

            rank_diff = abs(player_data["rank_points"] - opponent["rank_points"])

            # Quick acceptance for low-ranked players or within reasonable difference

            if player_data["rank_points"] < 60 or rank_diff < 200:

                self.match_counter += 1

                match = CompetitiveGame(

                    match_id=self.match_counter,

                    player1_id=player_id,

                    player2_id=opponent["player_id"]

                )

                # Remove both players from queue

                self.remove_player(player_id)

                self.remove_player(opponent["player_id"])

                # Register match in active_matches

                self.active_matches[self.match_counter] = match

                self.active_matches[f"{player_id}_{opponent['player_id']}"] = match

                return match

        return None

    def create_bot_match(self, player_id, bot_difficulty="bronze"):

        """Create match against bot (used as fallback when no opponent found)"""

        self.match_counter += 1

        bot_id = f"BOT_{bot_difficulty}_{self.match_counter}"

        match = CompetitiveGame(

            match_id=self.match_counter,

            player1_id=player_id,

            player2_id=bot_id,

            is_bot=True

        )

        self.active_matches[self.match_counter] = match

        return match

    def get_match(self, match_id):

        """Get match by ID"""

        return self.active_matches.get(match_id)

    def get_player_match(self, player_id):

        """Get match containing a given player"""

        for match in self.active_matches.values():

            if match.player1_id == player_id or match.player2_id == player_id:

                return match

        return None

    def end_match(self, match_id):

        """End and remove a match (cleanup)"""

        match = self.active_matches.pop(match_id, None)

        if match:

            key = f"{match.player1_id}_{match.player2_id}"

            self.active_matches.pop(key, None)

class CompetitiveView(View):

    def __init__(self, match_id, current_player_id):

        super().__init__(timeout=120)  # 2 minute AFK window

        self.match_id = match_id

        self.current_player_id = current_player_id

    @discord.ui.button(label="🔫 Shoot Opponent", style=discord.ButtonStyle.danger, custom_id="shoot_opponent")

    async def shoot_opponent(self, interaction: discord.Interaction, button: Button):

        await interaction.response.defer()

        # this is pain

    @discord.ui.button(label="💔 Shoot Yourself", style=discord.ButtonStyle.primary, custom_id="shoot_self")

    async def shoot_self(self, interaction: discord.Interaction, button: Button):

        await interaction.response.defer()

        # handling in bot.py

    @discord.ui.button(label="⚠️ Report AFK", style=discord.ButtonStyle.secondary, custom_id="report_afk")

    async def report_afk(self, interaction: discord.Interaction, button: Button):

        await interaction.response.defer()

        # handl. in bot.py

class GameManager:

    """

    Primary game manager used by the bot.

    This class maintains:

    - active_games: canonical mapping channel_id -> game_object (used when GameManager actually creates games)

    - _local_games: optional fallback storage for games created by bot when a full-featured GameManager is not provided

    - competitive_matchmaking: matchmaking & competitive matches

    """

    def __init__(self, database):

        self.db = database

        self.active_games = {}  # {channel_id: game_object}

        self.competitive_matchmaking = CompetitiveMatchmaking()

        self.competitive_matches = {}  
    



        if not hasattr(self, "_local_games"):

            self._local_games = {}

    def create_roulette_game(self, channel_id, guild_id, creator_id, mode, max_players):

        """Create a new Russian Roulette game and register it in active_games."""

        from roulette_game import RouletteGame

        game = RouletteGame(

            channel_id=channel_id,

            guild_id=guild_id,

            creator_id=creator_id,

            mode=mode,

            max_players=max_players

        )

        # Canonical store

        self.active_games[channel_id] = game

        return game

    def create_rps_roulette_game(self, channel_id, guild_id, creator_id, mode):

        """Create a new RPS Roulette game and register it in active_games."""

        from rps_roulette import RPSRouletteGame

        game = RPSRouletteGame(

            channel_id=channel_id,

            guild_id=guild_id,

            creator_id=creator_id,

            mode=mode

        )

        self.active_games[channel_id] = game

        return game

    def get_game(self, channel_id):

        """

        Get a game by channel id.

        Search order:

        1) active_games (primary canonical store)

        2) _local_games (fallback store used by some fallback implementations)

        """

        # Check canonical active_games first

        if channel_id in self.active_games:

            return self.active_games.get(channel_id)

        # Then fallback to _local_games if present

        if hasattr(self, "_local_games") and channel_id in self._local_games:

            return self._local_games.get(channel_id)

        return None

    def end_game(self, channel_id):

        """End a game and clean up from both active_games and _local_games (if present)."""

        if channel_id in self.active_games:

            del self.active_games[channel_id]

        if hasattr(self, "_local_games") and channel_id in self._local_games:

            del self._local_games[channel_id]

    def pull_trigger(self, channel_id):

        """Pull trigger in a Russian Roulette game (if available)."""

        game = self.get_game(channel_id)

        if game and getattr(game, "game_type", None) == "roulette":

            # Prefer game.pull_trigger if implemented

            if hasattr(game, "pull_trigger"):

                return game.pull_trigger()

            # Some implementations use shoot/pull style naming

            if hasattr(game, "shoot"):

                return game.shoot(game.get_current_player() if hasattr(game, "get_current_player") else None, None)

        return None

    def resolve_rps_round(self, channel_id):

        """Resolve RPS round for an RPS Roulette game."""

        game = self.get_game(channel_id)

        if game and getattr(game, "game_type", None) == "rps_roulette":

            if hasattr(game, "resolve_rps_round"):

                return game.resolve_rps_round()

        return None

    def rps_roulette_shoot(self, channel_id):

        """Trigger the roulette (shoot) in an RPS Roulette game."""

        game = self.get_game(channel_id)

        if game and getattr(game, "game_type", None) == "rps_roulette":

            if hasattr(game, "shoot_roulette"):

                return game.shoot_roulette()

        return None

    # Competitive-related helpers (wrappers over CompetitiveMatchmaking)

    def join_competitive_queue(self, player_id, rank_points):

        """Join competitive matchmaking queue"""

        self.competitive_matchmaking.add_player(player_id, rank_points)

    def leave_competitive_queue(self, player_id):

        """Leave competitive matchmaking queue"""

        self.competitive_matchmaking.remove_player(player_id)

    def find_competitive_match(self, player_id):

        """Find competitive match for player"""

        return self.competitive_matchmaking.find_match(player_id)

    def create_bot_match(self, player_id, rank_points):

        """Create a bot competitive match (difficulty based on rank points)"""

        bot_difficulty = "bronze" if rank_points < 60 else "normal"

        return self.competitive_matchmaking.create_bot_match(player_id, bot_difficulty)

    def get_competitive_match(self, match_id):

        """Get competitive match by ID"""

        return self.competitive_matchmaking.get_match(match_id)

    def get_player_competitive_match(self, player_id):

        """Get competitive match by player ID"""

        return self.competitive_matchmaking.get_player_match(player_id)

    def end_competitive_match(self, match_id):

        """End competitive match"""

        self.competitive_matchmaking.end_match(match_id)

    def check_afk_timeout(self, match):

        """Check if player is AFK based on last_action_time"""

        time_diff = (datetime.now() - match.last_action_time).total_seconds()

        return time_diff > 60  # 1 minute AFK timeout

    def check_wintrading(self, match):

        """Simple heuristic to detect wintrading via repeated self-shots"""

        for player_id, count in match.self_shots_count.items():

            if count >= 3:

                return player_id, count

        return None, 0