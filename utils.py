import random
import asyncio
from typing import List, Dict, Any

class Utils:
    @staticmethod
    def generate_roulette_chamber(bullets: int = 1, chambers: int = 6) -> List[bool]:
        """Generate a randomized roulette chamber"""
        chamber = [False] * chambers
        bullet_positions = random.sample(range(chambers), bullets)
        for pos in bullet_positions:
            chamber[pos] = True
        return chamber
    
    @staticmethod
    def calculate_win_rate(wins: int, total_games: int) -> float:
        """Calculate win rate percentage"""
        if total_games == 0:
            return 0.0
        return (wins / total_games) * 100
    
    @staticmethod
    def format_user_mention(user_id: int) -> str:
        """Format user ID as Discord mention"""
        return f"<@{user_id}>"
    
    @staticmethod
    def get_rps_winner(choice1: str, choice2: str) -> int:
        """
        Determine RPS winner
        Returns: 0 for tie, 1 for player 1 wins, 2 for player 2 wins
        """
        if choice1 == choice2:
            return 0
        
        winning_combinations = {
            ("rock", "scissors"): 1,
            ("paper", "rock"): 1,
            ("scissors", "paper"): 1,
            ("scissors", "rock"): 2,
            ("rock", "paper"): 2,
            ("paper", "scissors"): 2
        }
        
        return winning_combinations.get((choice1, choice2), 0)
    
    @staticmethod
    def get_mode_description(mode: str) -> str:
        """Get description for game mode"""
        descriptions = {
            "normal": "1 bullet, cylinder respins after each safe turn (changes after 3 rounds)",
            "hard": "2 bullets, cylinder respins after each safe turn",
            "hardcore": "1 bullet, no respinning"
        }
        return descriptions.get(mode, "Unknown mode")
    
    @staticmethod
    def validate_player_count(count: int, min_players: int = 2, max_players: int = 6) -> bool:
        """Validate player count for games"""
        return min_players <= count <= max_players
    
    @staticmethod
    def format_leaderboard_entry(rank: int, user_id: int, stats: Dict[str, Any]) -> str:
        """Format a leaderboard entry"""
        medal = ["🥇", "🥈", "🥉"][rank-1] if rank <= 3 else f"{rank}."
        win_rate = Utils.calculate_win_rate(stats['wins'], stats['games_played'])
        
        return (f"{medal} <@{user_id}>\n"
                f"   Score: {stats['total_score']} | "
                f"W: {stats['wins']} L: {stats['losses']} | "
                f"WR: {win_rate:.1f}%")
    
    @staticmethod
    async def send_delayed_message(channel, message: str, delay: float = 1.0):
        """Send a message after a delay"""
        await asyncio.sleep(delay)
        await channel.send(message)
    
    @staticmethod
    def calculate_score_change(won: bool) -> int:
        """Calculate score change for game result"""
        return 2 if won else -1
    
    @staticmethod
    def get_chamber_visual(chamber: List[bool], current_position: int) -> str:
        """Create a visual representation of the chamber"""
        visual = []
        for i, has_bullet in enumerate(chamber):
            if i == current_position:
                visual.append("🔴" if has_bullet else "⚪")
            else:
                visual.append("⚫" if has_bullet else "⚪")
        return " ".join(visual)
    
    @staticmethod
    def get_game_type_emoji(game_type: str) -> str:
        """Get emoji for game type"""
        emojis = {
            "roulette": "🎯",
            "rps_roulette": "✂️"
        }
        return emojis.get(game_type, "🎮")
    
    @staticmethod
    def validate_game_mode(mode: str) -> bool:
        """Validate if game mode is valid"""
        valid_modes = ["normal", "hard", "hardcore"]
        return mode.lower() in valid_modes
    
    @staticmethod
    def format_game_duration(start_time: float, end_time: float) -> str:
        """Format game duration"""
        duration = end_time - start_time
        minutes = int(duration // 60)
        seconds = int(duration % 60)
        
        if minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"
