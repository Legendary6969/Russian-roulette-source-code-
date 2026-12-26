import discord
import logging
from discord.ext import commands

logger = logging.getLogger("ui_components")

class UIComponents:
    def __init__(self):
        pass

    def create_game_lobby_embed(self, game, creator):
        """Create embed for game lobby"""
        creator_mention = creator.mention if creator else "Unknown User"
        embed = discord.Embed(
            title=f"<:Guns:1409257440926765056> Russian Roulette Lobby - {game.mode.title()} Mode <a:Loading:1409252569045270628>",
            description=f"**Creator:** {creator_mention}\n\n{self.get_mode_description(game.mode)}",
            color=0xff0000
        )
        player_list = []
        for i, player_id in enumerate(game.players, 1):
            player_list.append(f"{i}. <@{player_id}>")
        embed.add_field(
            name=f"Players ({len(game.players)}/{game.max_players})",
            value="\n".join(player_list) if player_list else "No players",
            inline=False
        )
        embed.set_footer(text="Click 'Join Game' to participate or 'Start Game' to begin!")
        # return embed only — views are managed by bot/views
        return embed

    def create_rps_lobby_embed(self, game, creator):
        """Create embed for RPS roulette lobby"""
        creator_mention = creator.mention if creator else "Unknown User"
        embed = discord.Embed(
            title=f"<:Rps:1409264306263953589> Rock Paper Scissors Roulette - {game.mode.title()} Mode <a:Loading:1409252569045270628>",
            description=f"**Creator:** {creator_mention}\n\n{self.get_rps_mode_description(game.mode)}",
            color=0x00ff00
        )
        player_list = []
        for i, player_id in enumerate(game.players, 1):
            player_list.append(f"{i}. <@{player_id}>")
        embed.add_field(
            name=f"Players ({len(game.players)}/2)",
            value="\n".join(player_list) if player_list else "No players",
            inline=False
        )
        embed.set_footer(text="Need exactly 2 players for RPS Roulette!")
        return embed

    def get_mode_description(self, mode: str) -> str:
        descriptions = {
            "normal": "🔹 **Normal Mode**\n1 bullet, cylinder respins after each safe turn (changes after 3 rounds)",
            "hard": "🔴 **Hard Mode**\n2 bullets, cylinder respins after each safe turn",
            "hardcore": "💀 **Hardcore Mode**\n1 bullet, no respinning - maximum danger!"
        }
        return descriptions.get(mode, "Unknown mode")

    def get_rps_mode_description(self, mode: str) -> str:
        descriptions = {
            "normal": "🔹 **Normal Mode**\n1 in 6 chance for the loser",
            "hard": "🔴 **Hard Mode**\n2 in 6 chance for the loser",
            "hardcore": "💀 **Hardcore Mode**\n1 in 6 chance for the loser (no respinning)"
        }
        return descriptions.get(mode, "Unknown mode")

    def create_game_turn_embed(self, game, current_player):
        player_mention = current_player.mention if current_player else "Unknown Player"
        embed = discord.Embed(
            title=f"🎯 Russian Roulette - {game.mode.title()} Mode",
            description=f"It's {player_mention}'s turn to pull the trigger!",
            color=0xff0000
        )
        embed.add_field(
            name="Game Info",
            value=f"**Safe shots this round:** {game.safe_shots}",
            inline=False
        )
        alive_players = []
        for player_id in game.players:
            alive_players.append(f"<@{player_id}>")
        embed.add_field(
            name=f"Alive Players ({len(game.players)})",
            value=" • ".join(alive_players),
            inline=False
        )
        if getattr(game, "eliminated_players", None):
            eliminated_list = []
            for player_id in game.eliminated_players:
                eliminated_list.append(f"<@{player_id}>")
            embed.add_field(
                name="💀 Eliminated",
                value=" • ".join(eliminated_list),
                inline=False
            )
        # GamePlayView (buttons) will be attached by bot when sending messages; but we still return a view for convenience
        view = GamePlayView()
        return embed, view

    def create_rps_game_embed(self, game):
        embed = discord.Embed(
            title=f"✂️ Rock Paper Scissors - {game.mode.title()} Mode <a:Loading:1409252569045270628>",
            description="Choose your weapon! Both players must make their choice.",
            color=0x00ff00
        )
        player_list = []
        for player_id in game.players:
            status = "✅ Ready" if hasattr(game, 'rps_choices') and player_id in game.rps_choices else "⏳ Choosing..."
            player_list.append(f"<@{player_id}> - {status}")
        embed.add_field(
            name="Players",
            value="\n".join(player_list),
            inline=False
        )
        embed.set_footer(text="The loser will face the roulette!")
        view = RPSGameView()
        return embed, view

    def create_rps_tie_embed(self, game):
        embed = discord.Embed(
            title="✂️ It's a Tie!",
            description="Both players chose the same option. Choose again!",
            color=0xffff00
        )
        view = RPSGameView()
        return embed, view

    def create_rps_waiting_embed(self, game, player_who_chose):
        embed = discord.Embed(
            title=f"✂️ Rock Paper Scissors - {game.mode.title()} Mode",
            description="One player has made their choice. Waiting for the other player...",
            color=0x00ff00
        )
        player_list = []
        player_who_chose_id = player_who_chose.id if player_who_chose else None
        for player_id in game.players:
            if player_id == player_who_chose_id:
                status = "✅ Choice Made"
            elif hasattr(game, 'rps_choices') and player_id in game.rps_choices:
                status = "✅ Choice Made"
            else:
                status = "⏳ Choosing..."
            player_list.append(f"<@{player_id}> - {status}")
        embed.add_field(
            name="Players",
            value="\n".join(player_list),
            inline=False
        )
        embed.set_footer(text="The loser will face the roulette!")
        view = RPSGameView()
        return embed, view

    def create_rps_result_embed(self, game, winner, loser, result):
        embed = discord.Embed(
            title=f"✂️ Rock Paper Scissors Result - {game.mode.title()} Mode",
            color=0x00ff00
        )
        winner_mention = winner.mention if winner else "Unknown Player"
        loser_mention = loser.mention if loser else "Unknown Player"
        choice_emojis = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}
        embed.add_field(
            name="Results",
            value=f"{winner_mention} {choice_emojis.get(result['choice1'] if result['winner_id'] == result['player1_id'] else result['choice2'], '❓')} vs {choice_emojis.get(result['choice2'] if result['winner_id'] == result['player1_id'] else result['choice1'], '❓')} {loser_mention}",
            inline=False
        )
        embed.add_field(
            name="🎉 Winner",
            value=winner_mention,
            inline=True
        )
        embed.add_field(
            name="💀 Faces Roulette",
            value=loser_mention,
            inline=True
        )
        embed.set_footer(text="Click 'Shoot Roulette' to determine the fate!")
        view = RPSRouletteView()
        return embed, view

    def create_elimination_embed(self, eliminated_user, game):
        eliminated_mention = eliminated_user.mention if eliminated_user else "Unknown Player"
        embed = discord.Embed(
            title="💀 BANG!",
            description=f"{eliminated_mention} has been eliminated!",
            color=0x000000
        )
        if getattr(game, "game_type", None) == "roulette":
            survivors = []
            eliminated_id = eliminated_user.id if eliminated_user else None
            for player_id in game.players:
                if player_id != eliminated_id:
                    survivors.append(f"<@{player_id}>")
            if survivors:
                embed.add_field(
                    name="🎉 Survivors",
                    value=" • ".join(survivors),
                    inline=False
                )
        embed.add_field(
            name="Game Over",
            value="The game has ended!",
            inline=False
        )
        return embed

    # Added: create_rps_elimination_embed to match bot.py usage
    def create_rps_elimination_embed(self, loser, winner, game):
        """Create embed specifically for RPS roulette elimination (explicit winner/loser)"""
        loser_mention = loser.mention if loser else "Unknown Player"
        winner_mention = winner.mention if winner else "Unknown Player"

        embed = discord.Embed(
            title="💀 BANG! RPS Roulette Elimination",
            description=f"{loser_mention} has been eliminated in the roulette!",
            color=0x000000
        )

        embed.add_field(
            name="🎉 Winner",
            value=winner_mention,
            inline=True
        )

        embed.add_field(
            name="💀 Eliminated",
            value=loser_mention,
            inline=True
        )

        embed.add_field(
            name="Game Over",
            value="Rock Paper Scissors Roulette has ended!",
            inline=False
        )

        return embed

    def create_game_ended_embed(self, reason):
        embed = discord.Embed(
            title="🎮 Game Ended",
            description=reason,
            color=0x808080
        )
        return embed

    def create_survival_embed(self, player, result):
        player_mention = player.mention if player else "Unknown Player"
        embed = discord.Embed(
            title="🍀 Click!",
            description=f"{player_mention} survives another round!",
            color=0x00ff00
        )
        embed.add_field(
            name="Result",
            value="✅ The chamber was empty... this time.",
            inline=False
        )
        if result.get("respinned"):
            embed.add_field(
                name="Info",
                value="🔄 The chamber has been respun!",
                inline=False
            )
        embed.set_footer(text="Next player's turn!")
        return embed

    def create_rps_survival_embed(self, game):
        embed = discord.Embed(
            title="🍀 Click!",
            description="The chamber was empty! Both players survive this round.",
            color=0x00ff00
        )
        embed.add_field(
            name="Result",
            value="✅ Lucky escape! Time for another RPS round.",
            inline=False
        )
        embed.set_footer(text="Back to Rock Paper Scissors!")
        return embed

    def create_stats_embed(self, user, global_stats, local_stats):
        embed = discord.Embed(
            title=f"📊 Statistics for {user.display_name}",
            color=0x0099ff
        )
        global_wr = (global_stats['wins'] / global_stats['games_played'] * 100) if global_stats['games_played'] > 0 else 0
        embed.add_field(
            name="🌍 Global Stats",
            value=f"**Games:** {global_stats['games_played']}\n"
                  f"**Wins:** {global_stats['wins']}\n"
                  f"**Losses:** {global_stats['losses']}\n"
                  f"**Score:** {global_stats['total_score']}\n"
                  f"**Win Rate:** {global_wr:.1f}%",
            inline=True
        )
        local_wr = (local_stats['wins'] / local_stats['games_played'] * 100) if local_stats['games_played'] > 0 else 0
        embed.add_field(
            name="🏠 Server Stats",
            value=f"**Games:** {local_stats['games_played']}\n"
                  f"**Wins:** {local_stats['wins']}\n"
                  f"**Losses:** {local_stats['losses']}\n"
                  f"**Score:** {local_stats['total_score']}\n"
                  f"**Win Rate:** {local_wr:.1f}%",
            inline=True
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.set_footer(text="Scoring: +2 for wins, -1 for losses")
        return embed

    def create_leaderboard_embed(self, leaderboard_data, scope, guild):
        title = f"🏆 {scope.title()} Leaderboard"
        if scope == "local" and guild:
            title += f" - {guild.name}"
        embed = discord.Embed(title=title, color=0xffd700)
        if not leaderboard_data:
            embed.description = "No data available yet. Play some games!"
            return embed
        leaderboard_text = []
        for i, entry in enumerate(leaderboard_data[:10], 1):
            medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
            win_rate = (entry['wins'] / entry['games_played'] * 100) if entry['games_played'] > 0 else 0
            leaderboard_text.append(
                f"{medal} <@{entry['user_id']}>\n"
                f"   Score: {entry['total_score']} | W: {entry['wins']} L: {entry['losses']} | WR: {win_rate:.1f}%"
            )
        embed.description = "\n\n".join(leaderboard_text)
        embed.set_footer(text="Scoring: +2 for wins, -1 for losses")
        return embed

    def create_help_embed(self):
        embed = discord.Embed(
            title="🎮 Russian Roulette Bot Help",
            description="Welcome to the Russian Roulette Bot! Here are all available commands and game modes:",
            color=0x0099ff
        )
        embed.add_field(
            name="📋 Commands",
            value=(
                "`/roulette` - Start a Russian Roulette game\n"
                "`/rps-roulette` - Start Rock Paper Scissors Roulette\n"
                "`/stats [user]` - View statistics\n"
                "`/leaderboard [global/local]` - View leaderboards\n"
                "`/end` - Vote to end current game\n"
                "`/help` - Show this help message\n"
                "`/vote` - Support the bot on Top.gg\n"
                "`/set-logs`- set logs of the games and bot annoucements"
            ),
            inline=False
        )
        embed.add_field(
            name="🎯 Russian Roulette Modes",
            value=(
                "**Normal:** 1 bullet, 6 chambers, respins after each safe turn (changes after 3 rounds)\n"
                "**Hard:** 2 bullets, 6 chambers, respins after each safe turn\n"
                "**Hardcore:** 1 bullet, 6 chambers, no respinning"
            ),
            inline=False
        )
        embed.add_field(
            name="✂️ Rock Paper Scissors Roulette",
            value=(
                "Two players face off in Rock Paper Scissors, then the loser faces the roulette!\n"
                "**Normal:** 1 in 6 chance for the loser\n"
                "**Hard:** 2 in 6 chance for the loser\n"
                "**Hardcore:** 1 in 6 chance, no respinning"
            ),
            inline=False
        )
        embed.add_field(
            name="📜 Game Rules",
            value=(
                "• Russian Roulette: 2-6 players, take turns pulling the trigger\n"
                "• RPS Roulette: Exactly 2 players required\n"
                "• Use buttons to join, start, or interact with games\n"
                "• Vote to end games with `/end` command\n"
                "• Scoring: +2 points for wins, -1 for losses\n"
                "**Support server:** https://discord.gg/4zpJBndY69"
            ),
            inline=False
        )
        embed.set_footer(text="Good luck and may the odds be in your favor!")
        return embed

# Views: GameLobbyView persistent, and buttons call bot methods directly via interaction.client

class GameLobbyView(discord.ui.View):
    def __init__(self, game):
        super().__init__(timeout=None)  # persistent
        self.game = game

    @discord.ui.button(label="Join Game", emoji="🎮", style=discord.ButtonStyle.green, custom_id="roulette_join")
    async def join_game(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Call the bot instance handler directly
        try:
            await interaction.client.handle_join_game(interaction)
        except Exception:
            logger.exception("GameLobbyView.join_game callback failed")

    @discord.ui.button(label="Start Game", emoji="▶️", style=discord.ButtonStyle.primary, custom_id="roulette_start")
    async def start_game(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_start_game(interaction)
        except Exception:
            logger.exception("GameLobbyView.start_game callback failed")

    @discord.ui.button(label="Quit Game", emoji="🚪", style=discord.ButtonStyle.danger, custom_id="roulette_quit")
    async def quit_game(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_quit_game(interaction)
        except Exception:
            logger.exception("GameLobbyView.quit_game callback failed")


class GamePlayView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=600)  # 10 minutes
    @discord.ui.button(
        label="Pull Trigger",
        style=discord.ButtonStyle.danger,
        emoji="🔫",
        custom_id="roulette_pull"
    )
    async def pull_trigger(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_pull_trigger(interaction)
        except Exception:
            logger.exception("GamePlayView.pull_trigger callback failed")

    @discord.ui.button(
        label="Quit Game",
        style=discord.ButtonStyle.secondary,
        custom_id="roulette_quit"
    )
    async def quit_game(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_quit_game(interaction)
        except Exception:
            logger.exception("GamePlayView.quit_game callback failed")


class RPSGameView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(label="Rock", emoji="🪨", style=discord.ButtonStyle.secondary, custom_id="rps_rock")
    async def rock(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_rps_choice(interaction, "rock")
        except Exception:
            logger.exception("RPSGameView.rock callback failed")

    @discord.ui.button(label="Paper", emoji="📄", style=discord.ButtonStyle.secondary, custom_id="rps_paper")
    async def paper(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_rps_choice(interaction, "paper")
        except Exception:
            logger.exception("RPSGameView.paper callback failed")

    @discord.ui.button(label="Scissors", emoji="✂️", style=discord.ButtonStyle.secondary, custom_id="rps_scissors")
    async def scissors(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_rps_choice(interaction, "scissors")
        except Exception:
            logger.exception("RPSGameView.scissors callback failed")


class RPSRouletteView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(label="Shoot Roulette", style=discord.ButtonStyle.danger, custom_id="shoot_roulette", emoji="🔫")
    async def shoot_roulette(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.client.handle_shoot_roulette(interaction)
        except Exception:
            logger.exception("RPSRouletteView.shoot_roulette callback failed")