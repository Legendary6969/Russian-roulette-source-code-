import random

import time

class RouletteGame:

    def __init__(self, channel_id, guild_id, creator_id, mode, max_players):

        self.channel_id = channel_id

        self.guild_id = guild_id

        self.creator_id = creator_id

        self.mode = mode  # normal, hard, hardcore

        self.max_players = max_players

        self.game_type = "roulette"

        

        # Game state

        self.state = "lobby"  # lobby, playing, ended

        self.players = [creator_id]

        self.current_player_index = 0

        self.eliminated_players = []

        self.end_votes = set()

        

        # Roulette mechanics

        self.chamber_position = 0

        self.bullets = []

        self.rounds_played = 0

        self.safe_shots = 0

        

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

    

    def pull_trigger(self):

        """Pull the trigger and determine result"""

        if self.state != "playing":

            raise Exception("Game is not in playing state")

        

        # Check current chamber

        is_bullet = self.bullets[self.chamber_position]

        self.chamber_position = (self.chamber_position + 1) % 6

        

        result = {

            "eliminated": False,

            "player_id": self.players[self.current_player_index],

            "chamber_was_loaded": is_bullet,

            "safe_shots": self.safe_shots + 1 if not is_bullet else 0,

            "respinned": False

        }

        

        if is_bullet:

            # Player is eliminated

            eliminated_player = self.players[self.current_player_index]

            self.eliminated_players.append(eliminated_player)

            self.players.remove(eliminated_player)

            result["eliminated"] = True

            

            # Game ends

            self.state = "ended"

        else:

            # Player survives

            self.safe_shots += 1

            

            # Check if we need to respin or change mechanics

            if self.mode == "normal":

                # Check if 3 rounds completed and still multiple players

                if self.safe_shots >= 3 and len(self.players) > 1:

                    # Change spinning mechanics after 3 safe rounds

                    self.mode = "hardcore"  # No more respinning

                    self.safe_shots = 0

                else:

                    # Respin the chamber

                    self.setup_chamber()

                    result["respinned"] = True

            elif self.mode == "hard":

                # Always respin in hard mode

                self.setup_chamber()

                result["respinned"] = True

            # Hardcore mode: no respinning

            

        return result

    

    def get_current_player(self):

        """Get the current player ID"""

        if self.state == "playing" and self.players:

            return self.players[self.current_player_index]

        return None

    

    def get_alive_players(self):

        """Get list of players still alive"""

        return self.players.copy()

    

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

            "current_player": self.get_current_player(),

            "safe_shots": self.safe_shots,

            "rounds_played": self.rounds_played,

            "max_players": self.max_players

        }