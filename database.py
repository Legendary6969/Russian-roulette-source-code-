import sqlite3

import threading

import os

from contextlib import contextmanager

from datetime import datetime

from pathlib import Path

class ShardedDatabase:

    """

    SQLite wrapper designed for a single-process bot that may use multiple threads.

    Fixes:

    - Applies PRAGMA settings on the connection outside of any transaction to avoid:

      "Safety level may not be changed inside a transaction"

    - Serializes writes/DDL with a re-entrant lock to reduce SQLite concurrency issues.

    - Keeps an explicit BEGIN IMMEDIATE in get_cursor to obtain a RESERVED lock for writes.

    """

    def __init__(self, shard_id=None, base_path="shards/"):

        self.shard_id = shard_id

        self.base_path = base_path

        os.makedirs(self.base_path, exist_ok=True)

        self.db_path = f"{self.base_path}{'global' if shard_id is None else f'shard_{shard_id}'}.db"

        self.local = threading.local()

        # Lock to serialize DB access across threads/connections in this process

        self._lock = threading.RLock()

        # Ensure connection is created and PRAGMAs applied before running DDL

        conn = self.get_connection()

        self._apply_pragmas(conn)

        # Initialize schema (DDL) inside a controlled transaction

        self._init_db()

    def _apply_pragmas(self, conn):

        """

        Apply connection-level PRAGMA settings outside of any transaction.

        This prevents the OperationalError: Safety level may not be changed inside a transaction.

        """

        try:

            # These execute calls are run on the connection directly (not inside get_cursor's BEGIN)

            conn.execute("PRAGMA journal_mode=WAL")

            conn.execute("PRAGMA synchronous=NORMAL")

            conn.execute("PRAGMA cache_size=-20000")

            conn.execute("PRAGMA busy_timeout=10000")

        except Exception:

            # If pragmas fail for some reason, do not crash the whole init path.

            # They are performance/robustness tweaks, not critical.

            pass

    def _init_db(self):

        """Initialize database with all required tables (inside a transaction)."""

        with self.get_cursor() as cursor:

            # Server-specific stats

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS server_stats (

                    user_id INTEGER NOT NULL,

                    guild_id INTEGER NOT NULL,

                    wins INTEGER DEFAULT 0,

                    losses INTEGER DEFAULT 0,

                    games_played INTEGER DEFAULT 0,

                    total_score INTEGER DEFAULT 0,

                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                    PRIMARY KEY (user_id, guild_id)

                ) WITHOUT ROWID

            """)

            # Global player stats

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS global_stats (

                    user_id INTEGER PRIMARY KEY,

                    wins INTEGER DEFAULT 0,

                    losses INTEGER DEFAULT 0,

                    games_played INTEGER DEFAULT 0,

                    total_score INTEGER DEFAULT 0,

                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP

                )

            """)

            # Competitive stats

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS competitive_stats (

                    user_id INTEGER PRIMARY KEY,

                    points INTEGER DEFAULT 0,

                    wins INTEGER DEFAULT 0,

                    losses INTEGER DEFAULT 0,

                    games_played INTEGER DEFAULT 0,

                    highest_rank TEXT DEFAULT 'Unranked',

                    current_rank TEXT DEFAULT 'Unranked',

                    win_streak INTEGER DEFAULT 0,

                    highest_win_streak INTEGER DEFAULT 0,

                    last_season_points INTEGER DEFAULT 0,

                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP

                )

            """)

            # Competitive match history

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS competitive_matches (

                    match_id INTEGER PRIMARY KEY AUTOINCREMENT,

                    player1_id INTEGER NOT NULL,

                    player2_id INTEGER NOT NULL,

                    winner_id INTEGER NOT NULL,

                    points_gained INTEGER DEFAULT 0,

                    points_lost INTEGER DEFAULT 0,

                    match_data TEXT,

                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP

                )

            """)

            # Game history

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS game_history (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    user_id INTEGER NOT NULL,

                    guild_id INTEGER NOT NULL,

                    game_type TEXT NOT NULL DEFAULT 'roulette',

                    game_mode TEXT NOT NULL DEFAULT 'normal',

                    won INTEGER NOT NULL,

                    score_change INTEGER NOT NULL,

                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,

                    shard_id INTEGER

                )

            """)

            # AFK Reports

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS afk_reports (

                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,

                    reporter_id INTEGER NOT NULL,

                    reported_id INTEGER NOT NULL,

                    match_id INTEGER,

                    game_log TEXT,

                    reporter_action TEXT,

                    reported_action TEXT,

                    status TEXT DEFAULT 'pending',

                    action_taken TEXT,

                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP

                )

            """)

            # Win-trading reports

            cursor.execute("""

                CREATE TABLE IF NOT EXISTS wintrade_reports (

                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,

                    user_id INTEGER NOT NULL,

                    match_id INTEGER,

                    self_shots_count INTEGER NOT NULL,

                    game_log TEXT,

                    status TEXT DEFAULT 'pending',

                    action_taken TEXT,

                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP

                )

            """)

            # Indexes for performance

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_server_stats ON server_stats(user_id, guild_id)")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_global_stats ON global_stats(user_id)")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_competitive_stats ON competitive_stats(user_id)")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_competitive_matches ON competitive_matches(player1_id, player2_id)")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_game_history ON game_history(user_id, guild_id)")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_afk_reports ON afk_reports(reported_id, status)")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_wintrade_reports ON wintrade_reports(user_id, status)")

    def get_connection(self):

        """Thread-safe connection creation per-thread; PRAGMAs are applied once in __init__."""

        if not hasattr(self.local, 'connection'):

            # isolation_level=None -> autocommit mode; we will explicitly begin transactions in get_cursor

            self.local.connection = sqlite3.connect(

                self.db_path,

                timeout=30,

                check_same_thread=False,

                isolation_level=None

            )

            self.local.connection.row_factory = sqlite3.Row

        return self.local.connection

    @contextmanager

    def get_cursor(self):

        """

        Reliable cursor management with explicit locking and explicit BEGIN IMMEDIATE.

        BEGIN IMMEDIATE acquires a RESERVED lock allowing safe concurrent reads and serialized writes.

        """

        conn = self.get_connection()

        cursor = conn.cursor()

        # Acquire process-level lock to serialize access from multiple threads

        self._lock.acquire()

        try:

            # Begin explicit immediate transaction for writes/DDL

            cursor.execute("BEGIN IMMEDIATE")

            yield cursor

            conn.commit()

        except Exception as e:

            try:

                conn.rollback()

            except Exception:

                pass

            raise RuntimeError(f"Database error: {str(e)}")

        finally:

            try:

                cursor.close()

            except Exception:

                pass

            self._lock.release()

    def record_game_result(self, user_id, guild_id, won, game_type="roulette", game_mode="normal"):

        """

        Records a user's game result into server/global stats and game_history.

        'won' is treated as boolean-like (True/False or 1/0).

        """

        score_change = 2 if won else -1

        timestamp = datetime.utcnow().isoformat()

        with self.get_cursor() as cursor:

            # server stats (insert or update)

            cursor.execute("""

                INSERT INTO server_stats (user_id, guild_id, wins, losses, games_played, total_score, last_updated)

                VALUES (?, ?, ?, ?, ?, ?, ?)

                ON CONFLICT(user_id, guild_id) DO UPDATE SET

                    wins = wins + excluded.wins,

                    losses = losses + excluded.losses,

                    games_played = games_played + 1,

                    total_score = total_score + excluded.total_score,

                    last_updated = excluded.last_updated

            """, (

                user_id, guild_id,

                1 if won else 0, 0 if won else 1, 1, score_change, timestamp

            ))

            # global stats

            cursor.execute("""

                INSERT INTO global_stats (user_id, wins, losses, games_played, total_score, last_updated)

                VALUES (?, ?, ?, ?, ?, ?)

                ON CONFLICT(user_id) DO UPDATE SET

                    wins = wins + excluded.wins,

                    losses = losses + excluded.losses,

                    games_played = games_played + 1,

                    total_score = total_score + excluded.total_score,

                    last_updated = excluded.last_updated

            """, (

                user_id,

                1 if won else 0, 0 if won else 1, 1, score_change, timestamp

            ))

            # history

            cursor.execute("""

                INSERT INTO game_history (

                    user_id, guild_id, game_type, game_mode, won, score_change, timestamp, shard_id

                )

                VALUES (?, ?, ?, ?, ?, ?, ?, ?)

            """, (

                user_id, guild_id, game_type, game_mode,

                1 if won else 0, score_change, timestamp, self.shard_id

            ))

    # Competitive Methods

    def update_competitive_stats(self, user_id, points_change=0, won=False):

        """Update competitive stats for a user"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                SELECT points, wins, losses, games_played, win_streak, highest_win_streak

                FROM competitive_stats

                WHERE user_id = ?

            """, (user_id,))

            result = cursor.fetchone()

            if result:

                current_points = int(result['points']) + int(points_change)

                current_points = max(0, current_points)

                new_wins = result['wins'] + (1 if won else 0)

                new_losses = result['losses'] + (0 if won else 1)

                new_games = result['games_played'] + 1

                new_win_streak = result['win_streak'] + 1 if won else 0

                highest_win_streak = max(result['highest_win_streak'], new_win_streak)

                cursor.execute("""

                    UPDATE competitive_stats

                    SET points = ?, wins = ?, losses = ?, games_played = ?,

                        win_streak = ?, highest_win_streak = ?, last_updated = CURRENT_TIMESTAMP

                    WHERE user_id = ?

                """, (current_points, new_wins, new_losses, new_games, new_win_streak, highest_win_streak, user_id))

            else:

                current_points = max(0, int(points_change))

                cursor.execute("""

                    INSERT INTO competitive_stats 

                    (user_id, points, wins, losses, games_played, win_streak, highest_win_streak, last_updated)

                    VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

                """, (user_id, current_points, 1 if won else 0, 0 if won else 1, 1, 1 if won else 0, 1 if won else 0))

    def get_competitive_stats(self, user_id):

        """Get competitive stats for a user"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                SELECT points, wins, losses, games_played, highest_rank, current_rank,

                       win_streak, highest_win_streak, last_season_points

                FROM competitive_stats

                WHERE user_id = ?

            """, (user_id,))

            result = cursor.fetchone()

            if result:

                return dict(result)

            return {

                'points': 0,

                'wins': 0,

                'losses': 0,

                'games_played': 0,

                'highest_rank': 'Unranked',

                'current_rank': 'Unranked',

                'win_streak': 0,

                'highest_win_streak': 0,

                'last_season_points': 0

            }

    def update_competitive_rank(self, user_id):

        """Update user's rank based on points"""

        stats = self.get_competitive_stats(user_id)

        points = stats.get('points', 0)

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

            (0, "Unranked")

        ]

        new_rank = "Unranked"

        for min_points, rank_name in ranks:

            if points >= min_points:

                new_rank = rank_name

                break

        with self.get_cursor() as cursor:

            cursor.execute("""

                UPDATE competitive_stats

                SET current_rank = ?,

                    highest_rank = CASE 

                        WHEN ? = 'Unranked' THEN highest_rank

                        WHEN highest_rank = 'Unranked' THEN ?

                        WHEN points > (SELECT points FROM competitive_stats WHERE user_id = ?) THEN ?

                        ELSE highest_rank

                    END,

                    last_updated = CURRENT_TIMESTAMP

                WHERE user_id = ?

            """, (new_rank, new_rank, new_rank, user_id, new_rank, user_id))

    def get_competitive_leaderboard(self, limit=10):

        """Get competitive leaderboard"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                SELECT user_id, points, wins, losses, games_played, current_rank

                FROM competitive_stats

                WHERE points > 0

                ORDER BY points DESC

                LIMIT ?

            """, (limit,))

            return [dict(row) for row in cursor.fetchall()]

    def reset_competitive_season(self):

        """Reset competitive season - keep 50% of points"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                UPDATE competitive_stats

                SET last_season_points = points,

                    points = CAST(points * 0.5 AS INTEGER),

                    current_rank = 'Unranked',

                    last_updated = CURRENT_TIMESTAMP

                WHERE points > 0

            """)

    def reset_user_data(self, user_id):

        """Reset all user data"""

        with self.get_cursor() as cursor:

            cursor.execute("DELETE FROM competitive_stats WHERE user_id = ?", (user_id,))

            cursor.execute("DELETE FROM global_stats WHERE user_id = ?", (user_id,))

            cursor.execute("DELETE FROM server_stats WHERE user_id = ?", (user_id,))

            cursor.execute("DELETE FROM game_history WHERE user_id = ?", (user_id,))

            cursor.execute("DELETE FROM competitive_matches WHERE player1_id = ? OR player2_id = ?", (user_id, user_id))

    def deduct_points_percentage(self, user_id, percentage):

        """Deduct percentage of points from user (percentage is 0-100)"""

        with self.get_cursor() as cursor:

            factor = (100 - percentage) / 100.0

            cursor.execute("""

                UPDATE competitive_stats

                SET points = CAST(points * ? AS INTEGER)

                WHERE user_id = ?

            """, (factor, user_id))

    def record_competitive_match(self, player1_id, player2_id, winner_id, points_gained, points_lost, match_data):

        """Record competitive match result"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                INSERT INTO competitive_matches 

                (player1_id, player2_id, winner_id, points_gained, points_lost, match_data, timestamp)

                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

            """, (player1_id, player2_id, winner_id, points_gained, points_lost, match_data))

    def add_afk_report(self, reporter_id, reported_id, match_id, game_log, reporter_action, reported_action):

        """Add AFK report"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                INSERT INTO afk_reports 

                (reporter_id, reported_id, match_id, game_log, reporter_action, reported_action, timestamp)

                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

            """, (reporter_id, reported_id, match_id, game_log, reporter_action, reported_action))

    def add_wintrade_report(self, user_id, match_id, self_shots_count, game_log):

        """Add win-trading report"""

        with self.get_cursor() as cursor:

            cursor.execute("""

                INSERT INTO wintrade_reports 

                (user_id, match_id, self_shots_count, game_log, timestamp)

                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)

            """, (user_id, match_id, self_shots_count, game_log))

    def get_user_stats(self, user_id, guild_id=None):

        """Get stats with fallback defaults"""

        default_stats = {

            'wins': 0,

            'losses': 0,

            'games_played': 0,

            'total_score': 0,

            'last_updated': datetime.utcnow().isoformat()

        }

        try:

            with self.get_cursor() as cursor:

                if guild_id is not None:

                    cursor.execute("""

                        SELECT wins, losses, games_played, total_score, last_updated

                        FROM server_stats

                        WHERE user_id = ? AND guild_id = ?

                    """, (user_id, guild_id))

                else:

                    cursor.execute("""

                        SELECT wins, losses, games_played, total_score, last_updated

                        FROM global_stats

                        WHERE user_id = ?

                    """, (user_id,))

                result = cursor.fetchone()

                return dict(result) if result else default_stats

        except Exception:

            return default_stats

    def get_leaderboard(self, guild_id=None, limit=10):

        """Get leaderboard with fallback"""

        try:

            with self.get_cursor() as cursor:

                if guild_id is not None:

                    cursor.execute("""

                        SELECT user_id, wins, losses, games_played, total_score

                        FROM server_stats

                        WHERE guild_id = ?

                        ORDER BY total_score DESC

                        LIMIT ?

                    """, (guild_id, limit))

                else:

                    cursor.execute("""

                        SELECT user_id, wins, losses, games_played, total_score

                        FROM global_stats

                        ORDER BY total_score DESC

                        LIMIT ?

                    """, (limit,))

                return [dict(row) for row in cursor.fetchall()]

        except Exception:

            return []

    def close(self):

        """Clean up connections"""

        if hasattr(self.local, 'connection'):

            try:

                self.local.connection.close()

                del self.local.connection

            except Exception:

                pass

    def __enter__(self):

        return self

    def __exit__(self, exc_type, exc_val, exc_tb):

        self.close()

    @staticmethod

    def get_shard_for_guild(guild_id, total_shards):

        """Determine shard for a guild"""

        return (guild_id >> 22) % total_shard