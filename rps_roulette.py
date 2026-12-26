import random

class RPSRouletteGame:
    def __init__(self, channel_id, guild_id, creator_id, mode):
        self.channel_id = channel_id
        self.guild_id = guild_id
        self.creator_id = creator_id
        self.mode = mode  # normal, hard, hardcore
        self.game_type = "rps_roulette"
        self.max_players = 2  # RPS is always 2 players
        
        # Game state
        self.state = "lobby"  # lobby, rps_phase, roulette_phase, ended
        self.players = [creator_id]
        self.eliminated_players = []
        self.end_votes = set()
        
        # RPS specific
        self.rps_choices = {}
        self.rps_winner = None
        self.rps_loser = None
        
        # Roulette mechanics
        self.chamber_position = 0
        self.bullets = []
        
        self.setup_chamber()
    
    def setup_chamber(self):
        """Setup the roulette chamber based on game mode"""
        self.chamber_position = 0
        
        if self.mode == "normal":
            # 1 bullet, 6 chambers
            self.bullets = [False] * 6
            bullet_pos = random.randint(0, 5)
            self.bullets[bullet_pos] = True
        elif self.mode == "hard":
            # 2 bullets, 6 chambers
            self.bullets = [False] * 6
            bullet_positions = random.sample(range(6), 2)
            for pos in bullet_positions:
                self.bullets[pos] = True
        elif self.mode == "hardcore":
            # 1 bullet, 6 chambers, no respinning
            self.bullets = [False] * 6
            bullet_pos = random.randint(0, 5)
            self.bullets[bullet_pos] = True
    
    def resolve_rps_round(self):
        """Resolve the Rock Paper Scissors round"""
        if len(self.rps_choices) != 2:
            raise Exception("Not all players have made their choices")
        
        players = list(self.rps_choices.keys())
        choices = list(self.rps_choices.values())
        
        player1_id, player2_id = players[0], players[1]
        choice1, choice2 = choices[0], choices[1]
        
        # Determine winner
        if choice1 == choice2:
            # Tie
            return {
                "tie": True,
                "player1_id": player1_id,
                "player2_id": player2_id,
                "choice1": choice1,
                "choice2": choice2
            }
        
        # Determine winner based on RPS rules
        winner_id = None
        loser_id = None
        
        if (choice1 == "rock" and choice2 == "scissors") or \
           (choice1 == "paper" and choice2 == "rock") or \
           (choice1 == "scissors" and choice2 == "paper"):
            winner_id = player1_id
            loser_id = player2_id
        else:
            winner_id = player2_id
            loser_id = player1_id
        
        self.rps_winner = winner_id
        self.rps_loser = loser_id
        self.state = "roulette_phase"
        
        return {
            "tie": False,
            "winner_id": winner_id,
            "loser_id": loser_id,
            "player1_id": player1_id,
            "player2_id": player2_id,
            "choice1": choice1,
            "choice2": choice2
        }
    
    def shoot_roulette(self):
        """Shoot the roulette at the loser"""
        if self.state != "roulette_phase":
            raise Exception("Not in roulette phase")
        
        if not self.rps_loser:
            raise Exception("No loser determined")
        
        # Check current chamber
        is_bullet = self.bullets[self.chamber_position]
        self.chamber_position = (self.chamber_position + 1) % 6
        
        result = {
            "eliminated": is_bullet,
            "loser_id": self.rps_loser,
            "winner_id": self.rps_winner,
            "chamber_was_loaded": is_bullet
        }
        
        if is_bullet:
            # Loser is eliminated, winner survives
            self.eliminated_players.append(self.rps_loser)
            self.state = "ended"
        else:
            # Both survive, reset for another round
            self.rps_choices = {}
            self.rps_winner = None
            self.rps_loser = None
            self.state = "rps_phase"
            
            # Respin chamber if not hardcore mode
            if self.mode != "hardcore":
                self.setup_chamber()
        
        return result
    
    def get_game_info(self):
        """Get comprehensive game information"""
        return {
            "channel_id": self.channel_id,
            "guild_id": self.guild_id,
            "creator_id": self.creator_id,
            "mode": self.mode,
            "state": self.state,
            "players": self.players,
            "eliminated_players": self.eliminated_players,
            "rps_choices": self.rps_choices,
            "rps_winner": self.rps_winner,
            "rps_loser": self.rps_loser,
            "max_players": self.max_players
        }
