from database import ShardedDatabase as Database 

from typing import Dict, List, Optional, Union

class StatsManager:

    def __init__(self, database: Database):

        self.db = database

    

    def record_game_result(self, user_id: int, guild_id: Optional[int], won: bool, 

                         game_type: str = "roulette", game_mode: str = "normal") -> None:

        """

        Record a game result with proper type hints and validation

        Args:

            user_id: Discord user ID

            guild_id: Discord guild ID (None for global stats)

            won: Whether the user won the game

            game_type: Type of game ('roulette' or 'rps_roulette')

            game_mode: Game mode ('normal', 'hard', 'hardcore')

        """

        if not isinstance(won, bool):

            raise ValueError("won must be a boolean value")

        

        self.db.record_game_result(

            user_id=user_id,

            guild_id=guild_id,

            won=won,

            game_type=game_type,

            game_mode=game_mode

        )

    

    def get_user_stats(self, user_id: int, guild_id: Optional[int] = None) -> Dict[str, int]:

        """

        Get user statistics with proper type hints

        Returns:

            Dictionary with keys: wins, losses, games_played, total_score

        """

        return self.db.get_user_stats(user_id, guild_id)

    

    def get_competitive_stats(self, user_id: int) -> Dict[str, Union[int, str]]:

        """

        Get competitive statistics for a user

        Returns:

            Dictionary with competitive stats

        """

        return self.db.get_competitive_stats(user_id)

    

    def get_leaderboard(self, guild_id: Optional[int] = None, limit: int = 10) -> List[Dict[str, Union[int, str]]]:

        """

        Get leaderboard with proper type hints

        Returns:

            List of dictionaries containing user stats

        """

        return self.db.get_leaderboard(guild_id, limit)

    

    def get_competitive_leaderboard(self, limit: int = 10) -> List[Dict[str, Union[int, str]]]:

        """

        Get competitive leaderboard

        Returns:

            List of dictionaries containing competitive stats

        """

        return self.db.get_competitive_leaderboard(limit)

    

    def calculate_win_rate(self, stats: Dict[str, int]) -> float:

        """

        Calculate win rate from stats

        Args:

            stats: Dictionary containing wins and games_played

        Returns:

            Win rate as a percentage (0-100)

        """

        if not stats or stats.get('games_played', 0) == 0:

            return 0.0

        return (stats['wins'] / stats['games_played']) * 100

    

    def get_user_summary(self, user_id: int, guild_id: Optional[int] = None) -> Dict[str, Union[int, float]]:

        """

        Get comprehensive user statistics summary

        Returns:

            Dictionary with all stats including win_rate

        """

        stats = self.get_user_stats(user_id, guild_id)

        return {

            **stats,

            'win_rate': self.calculate_win_rate(stats)

        }