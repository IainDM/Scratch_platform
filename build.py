#!/usr/bin/env python3
"""
Build script for a Scratch platform game.
Generates a valid .sb3 file (Scratch 3.0 project) with:
- Player character with gravity, jumping, and movement
- Platforms to stand on
- Collectible coins with scoring
- Patrolling enemies
"""

import json
import hashlib
import zipfile
import uuid
import io
import os


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def uid():
    """Generate a unique block ID (20-char alphanumeric)."""
    return uuid.uuid4().hex[:20]


def md5_of(data):
    """Return md5 hex digest of bytes data."""
    return hashlib.md5(data).hexdigest()


# ---------------------------------------------------------------------------
# SVG costume generators
# ---------------------------------------------------------------------------

def make_player_svg():
    """Blue rectangle with eyes – simple character (30x40)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="30" height="40" viewBox="0 0 30 40">
  <rect x="0" y="0" width="30" height="40" rx="4" fill="#4A90D9"/>
  <circle cx="10" cy="12" r="3" fill="white"/>
  <circle cx="20" cy="12" r="3" fill="white"/>
  <circle cx="10" cy="13" r="1.5" fill="#333"/>
  <circle cx="20" cy="13" r="1.5" fill="#333"/>
  <rect x="8" y="28" width="5" height="12" rx="2" fill="#3A70B0"/>
  <rect x="17" y="28" width="5" height="12" rx="2" fill="#3A70B0"/>
</svg>'''


def make_platform_svg():
    """Green rectangle platform (64x16)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="64" height="16" viewBox="0 0 64 16">
  <rect x="0" y="0" width="64" height="16" rx="3" fill="#4CAF50"/>
  <rect x="0" y="0" width="64" height="4" rx="3" fill="#66BB6A"/>
</svg>'''


def make_coin_svg():
    """Yellow circle coin (20x20)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">
  <circle cx="10" cy="10" r="9" fill="#FFD700" stroke="#DAA520" stroke-width="1.5"/>
  <text x="10" y="14" text-anchor="middle" font-size="11" font-weight="bold" fill="#B8860B">$</text>
</svg>'''


def make_enemy_svg():
    """Red rectangle enemy with eyes (25x25)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="25" height="25" viewBox="0 0 25 25">
  <rect x="0" y="0" width="25" height="25" rx="3" fill="#E53935"/>
  <polygon points="3,8 8,2 13,8" fill="#C62828"/>
  <polygon points="12,8 17,2 22,8" fill="#C62828"/>
  <circle cx="8" cy="13" r="2.5" fill="white"/>
  <circle cx="17" cy="13" r="2.5" fill="white"/>
  <circle cx="8.5" cy="13.5" r="1.2" fill="#333"/>
  <circle cx="17.5" cy="13.5" r="1.2" fill="#333"/>
  <rect x="6" y="19" width="13" height="2" rx="1" fill="#C62828"/>
</svg>'''


def make_backdrop_svg():
    """Light blue sky backdrop (480x360)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="480" height="360" viewBox="0 0 480 360">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#87CEEB"/>
      <stop offset="100%" stop-color="#E0F7FA"/>
    </linearGradient>
  </defs>
  <rect width="480" height="360" fill="url(#sky)"/>
  <circle cx="400" cy="60" r="30" fill="#FFF9C4" opacity="0.9"/>
  <ellipse cx="100" cy="50" rx="50" ry="15" fill="white" opacity="0.7"/>
  <ellipse cx="120" cy="42" rx="40" ry="12" fill="white" opacity="0.7"/>
  <ellipse cx="300" cy="80" rx="45" ry="13" fill="white" opacity="0.6"/>
  <ellipse cx="315" cy="73" rx="35" ry="10" fill="white" opacity="0.6"/>
</svg>'''


# ---------------------------------------------------------------------------
# Block building helpers
# ---------------------------------------------------------------------------

class BlockBuilder:
    """Accumulates blocks for a sprite and provides helper methods."""

    def __init__(self):
        self.blocks = {}

    def add(self, block_id, opcode, *, parent=None, next_block=None,
            inputs=None, fields=None, top_level=False, shadow=False,
            mutation=None):
        b = {
            "opcode": opcode,
            "next": next_block,
            "parent": parent,
            "inputs": inputs or {},
            "fields": fields or {},
            "shadow": shadow,
            "topLevel": top_level,
        }
        if top_level:
            b["x"] = 0
            b["y"] = 0
        if mutation:
            b["mutation"] = mutation
        self.blocks[block_id] = b
        return block_id

    def chain(self, block_ids):
        """Link a list of block IDs in sequence (next/parent)."""
        for i in range(len(block_ids) - 1):
            self.blocks[block_ids[i]]["next"] = block_ids[i + 1]
            self.blocks[block_ids[i + 1]]["parent"] = block_ids[i]

    def num_literal(self, value):
        """Return a number literal input array: [1, [4, value]]."""
        return [1, [4, str(value)]]

    def str_literal(self, value):
        """Return a string literal input array: [1, [10, value]]."""
        return [1, [10, str(value)]]

    def block_input(self, block_id):
        """Return a block reference input array: [2, block_id]."""
        return [2, block_id]

    def block_and_shadow(self, block_id, literal_value):
        """Return [3, block_id, [4, value]] for inputs that override shadows."""
        return [3, block_id, [4, str(literal_value)]]


# ---------------------------------------------------------------------------
# Variable & list definitions
# ---------------------------------------------------------------------------

# Global variable IDs (shared across sprites via stage)
VAR_VELOCITY_Y = uid()
VAR_SPEED = uid()
VAR_SCORE = uid()
VAR_ON_GROUND = uid()
VAR_GAME_OVER = uid()
VAR_LIVES = uid()

# Lists for platform/coin/enemy positions
LIST_PLAT_X = uid()
LIST_PLAT_Y = uid()
LIST_COIN_X = uid()
LIST_COIN_Y = uid()
LIST_ENEMY_X = uid()
LIST_ENEMY_Y = uid()
LIST_ENEMY_RANGE = uid()

# Clone-local variables (sprite-level)
VAR_MY_INDEX = uid()

VARIABLES = {
    VAR_VELOCITY_Y: ["velocity_y", 0],
    VAR_SPEED: ["speed", 5],
    VAR_SCORE: ["score", 0],
    VAR_ON_GROUND: ["on_ground", 0],
    VAR_GAME_OVER: ["game_over", 0],
    VAR_LIVES: ["lives", 3],
}

LISTS = {
    LIST_PLAT_X: ["plat_x", ["-150", "-40", "80", "-100", "50", "150", "0"]],
    LIST_PLAT_Y: ["plat_y", ["-120", "-50", "-50", "20", "30", "90", "100"]],
    LIST_COIN_X: ["coin_x", ["-40", "80", "-100", "50", "0"]],
    LIST_COIN_Y: ["coin_y", ["-30", "-30", "40", "50", "120"]],
    LIST_ENEMY_X: ["enemy_x", ["-150", "80", "0"]],
    LIST_ENEMY_Y: ["enemy_y", ["-100", "-30", "120"]],
    LIST_ENEMY_RANGE: ["enemy_range", ["60", "50", "70"]],
}

BROADCAST_COLLECT = uid()
BROADCAST_HIT = uid()
BROADCAST_RESET = uid()

BROADCASTS = {
    BROADCAST_COLLECT: "collect",
    BROADCAST_HIT: "hit",
    BROADCAST_RESET: "reset",
}


# ---------------------------------------------------------------------------
# Player sprite blocks
# ---------------------------------------------------------------------------

def build_player_blocks():
    bb = BlockBuilder()

    # === Script 1: Green flag -> init + main loop ===
    flag = uid()
    bb.add(flag, "event_whenflagclicked", top_level=True)

    # -- Init sequence --
    goto_start = uid()
    bb.add(goto_start, "motion_gotoxy",
           inputs={"X": bb.num_literal(-150), "Y": bb.num_literal(-120)})

    set_vy = uid()
    bb.add(set_vy, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})

    set_score = uid()
    bb.add(set_score, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_SCORE][0], VAR_SCORE]})

    set_speed = uid()
    bb.add(set_speed, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("5")},
           fields={"VARIABLE": [VARIABLES[VAR_SPEED][0], VAR_SPEED]})

    set_go = uid()
    bb.add(set_go, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_GAME_OVER][0], VAR_GAME_OVER]})

    set_lives = uid()
    bb.add(set_lives, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("3")},
           fields={"VARIABLE": [VARIABLES[VAR_LIVES][0], VAR_LIVES]})

    # -- Forever loop --
    forever = uid()
    bb.add(forever, "control_forever")

    # Inside forever: build the body as a chain
    # 1) Gravity: change velocity_y by -1
    gravity = uid()
    bb.add(gravity, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("-1")},
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})

    # 2) Change y by velocity_y (need variable reporter block)
    vy_reporter1 = uid()
    bb.add(vy_reporter1, "data_variable",
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})
    change_y = uid()
    bb.add(change_y, "motion_changeyby",
           inputs={"DY": bb.block_input(vy_reporter1)})

    # 3) Platform collision: if touching Platforms AND velocity_y < 0
    touching_plat = uid()
    touch_menu_plat = uid()
    bb.add(touch_menu_plat, "sensing_touchingobjectmenu",
           fields={"TOUCHINGOBJECTMENU": ["Platforms", None]}, shadow=True)
    bb.add(touching_plat, "sensing_touchingobject",
           inputs={"TOUCHINGOBJECTMENU": [1, touch_menu_plat]})

    vy_reporter2 = uid()
    bb.add(vy_reporter2, "data_variable",
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})
    vy_lt_0 = uid()
    bb.add(vy_lt_0, "operator_lt",
           inputs={"OPERAND1": bb.block_input(vy_reporter2),
                    "OPERAND2": bb.str_literal("0")})

    and_block = uid()
    bb.add(and_block, "operator_and",
           inputs={"OPERAND1": bb.block_input(touching_plat),
                    "OPERAND2": bb.block_input(vy_lt_0)})

    # If touching platform and falling: set vy=0, set on_ground=1, nudge up
    set_vy_0 = uid()
    bb.add(set_vy_0, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})

    set_on_ground_1 = uid()
    bb.add(set_on_ground_1, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": [VARIABLES[VAR_ON_GROUND][0], VAR_ON_GROUND]})

    # Nudge up: repeat until not touching platform (change y by 1)
    touching_plat2 = uid()
    touch_menu_plat2 = uid()
    bb.add(touch_menu_plat2, "sensing_touchingobjectmenu",
           fields={"TOUCHINGOBJECTMENU": ["Platforms", None]}, shadow=True)
    bb.add(touching_plat2, "sensing_touchingobject",
           inputs={"TOUCHINGOBJECTMENU": [1, touch_menu_plat2]})

    nudge_up = uid()
    bb.add(nudge_up, "motion_changeyby",
           inputs={"DY": bb.num_literal(1)})

    repeat_until_not_touching = uid()
    # We use "repeat until NOT touching" → use operator_not
    not_touching = uid()
    touching_plat3 = uid()
    touch_menu_plat3 = uid()
    bb.add(touch_menu_plat3, "sensing_touchingobjectmenu",
           fields={"TOUCHINGOBJECTMENU": ["Platforms", None]}, shadow=True)
    bb.add(touching_plat3, "sensing_touchingobject",
           inputs={"TOUCHINGOBJECTMENU": [1, touch_menu_plat3]})
    bb.add(not_touching, "operator_not",
           inputs={"OPERAND": bb.block_input(touching_plat3)})
    bb.add(repeat_until_not_touching, "control_repeat_until",
           inputs={"CONDITION": bb.block_input(not_touching),
                    "SUBSTACK": bb.block_input(nudge_up)})
    nudge_up_parent = repeat_until_not_touching
    bb.blocks[nudge_up]["parent"] = nudge_up_parent

    # Chain inside if-body
    bb.chain([set_vy_0, set_on_ground_1, repeat_until_not_touching])

    # Else: set on_ground = 0
    set_on_ground_0 = uid()
    bb.add(set_on_ground_0, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_ON_GROUND][0], VAR_ON_GROUND]})

    if_plat = uid()
    bb.add(if_plat, "control_if_else",
           inputs={
               "CONDITION": bb.block_input(and_block),
               "SUBSTACK": bb.block_input(set_vy_0),
               "SUBSTACK2": bb.block_input(set_on_ground_0),
           })
    bb.blocks[set_vy_0]["parent"] = if_plat
    bb.blocks[set_on_ground_0]["parent"] = if_plat

    # 4) Left arrow movement
    key_left = uid()
    bb.add(key_left, "sensing_keypressed",
           inputs={"KEY_OPTION": [1, [None, "left arrow"]]})
    # Actually key_option needs a menu block
    # Fix: use proper key menu
    bb.blocks.pop(key_left)
    key_left_menu = uid()
    bb.add(key_left_menu, "sensing_keyoptions",
           fields={"KEY_OPTION": ["left arrow", None]}, shadow=True)
    key_left = uid()
    bb.add(key_left, "sensing_keypressed",
           inputs={"KEY_OPTION": [1, key_left_menu]})

    speed_reporter1 = uid()
    bb.add(speed_reporter1, "data_variable",
           fields={"VARIABLE": [VARIABLES[VAR_SPEED][0], VAR_SPEED]})
    neg_speed = uid()
    bb.add(neg_speed, "operator_subtract",
           inputs={"NUM1": bb.str_literal("0"),
                    "NUM2": bb.block_input(speed_reporter1)})
    move_left = uid()
    bb.add(move_left, "motion_changexby",
           inputs={"DX": bb.block_input(neg_speed)})

    if_left = uid()
    bb.add(if_left, "control_if",
           inputs={"CONDITION": bb.block_input(key_left),
                    "SUBSTACK": bb.block_input(move_left)})
    bb.blocks[move_left]["parent"] = if_left

    # 5) Right arrow movement
    key_right_menu = uid()
    bb.add(key_right_menu, "sensing_keyoptions",
           fields={"KEY_OPTION": ["right arrow", None]}, shadow=True)
    key_right = uid()
    bb.add(key_right, "sensing_keypressed",
           inputs={"KEY_OPTION": [1, key_right_menu]})

    speed_reporter2 = uid()
    bb.add(speed_reporter2, "data_variable",
           fields={"VARIABLE": [VARIABLES[VAR_SPEED][0], VAR_SPEED]})
    move_right = uid()
    bb.add(move_right, "motion_changexby",
           inputs={"DX": bb.block_input(speed_reporter2)})

    if_right = uid()
    bb.add(if_right, "control_if",
           inputs={"CONDITION": bb.block_input(key_right),
                    "SUBSTACK": bb.block_input(move_right)})
    bb.blocks[move_right]["parent"] = if_right

    # 6) Jump: if up arrow pressed AND on_ground = 1
    key_up_menu = uid()
    bb.add(key_up_menu, "sensing_keyoptions",
           fields={"KEY_OPTION": ["up arrow", None]}, shadow=True)
    key_up = uid()
    bb.add(key_up, "sensing_keypressed",
           inputs={"KEY_OPTION": [1, key_up_menu]})

    on_ground_reporter = uid()
    bb.add(on_ground_reporter, "data_variable",
           fields={"VARIABLE": [VARIABLES[VAR_ON_GROUND][0], VAR_ON_GROUND]})
    on_ground_eq_1 = uid()
    bb.add(on_ground_eq_1, "operator_equals",
           inputs={"OPERAND1": bb.block_input(on_ground_reporter),
                    "OPERAND2": bb.str_literal("1")})

    jump_and = uid()
    bb.add(jump_and, "operator_and",
           inputs={"OPERAND1": bb.block_input(key_up),
                    "OPERAND2": bb.block_input(on_ground_eq_1)})

    set_vy_jump = uid()
    bb.add(set_vy_jump, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("13")},
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})

    set_og_0_jump = uid()
    bb.add(set_og_0_jump, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_ON_GROUND][0], VAR_ON_GROUND]})

    bb.chain([set_vy_jump, set_og_0_jump])

    if_jump = uid()
    bb.add(if_jump, "control_if",
           inputs={"CONDITION": bb.block_input(jump_and),
                    "SUBSTACK": bb.block_input(set_vy_jump)})
    bb.blocks[set_vy_jump]["parent"] = if_jump

    # 7) Coin collision: if touching Coin -> broadcast collect
    touching_coin = uid()
    touch_menu_coin = uid()
    bb.add(touch_menu_coin, "sensing_touchingobjectmenu",
           fields={"TOUCHINGOBJECTMENU": ["Coin", None]}, shadow=True)
    bb.add(touching_coin, "sensing_touchingobject",
           inputs={"TOUCHINGOBJECTMENU": [1, touch_menu_coin]})

    bc_collect = uid()
    bb.add(bc_collect, "event_broadcast",
           inputs={"BROADCAST_INPUT": [1, [11, BROADCASTS[BROADCAST_COLLECT], BROADCAST_COLLECT]]})

    add_score = uid()
    bb.add(add_score, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": [VARIABLES[VAR_SCORE][0], VAR_SCORE]})

    bb.chain([add_score, bc_collect])

    if_coin = uid()
    bb.add(if_coin, "control_if",
           inputs={"CONDITION": bb.block_input(touching_coin),
                    "SUBSTACK": bb.block_input(add_score)})
    bb.blocks[add_score]["parent"] = if_coin

    # 8) Enemy collision: if touching Enemy -> lose life, reset
    touching_enemy = uid()
    touch_menu_enemy = uid()
    bb.add(touch_menu_enemy, "sensing_touchingobjectmenu",
           fields={"TOUCHINGOBJECTMENU": ["Enemy", None]}, shadow=True)
    bb.add(touching_enemy, "sensing_touchingobject",
           inputs={"TOUCHINGOBJECTMENU": [1, touch_menu_enemy]})

    lose_life = uid()
    bb.add(lose_life, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("-1")},
           fields={"VARIABLE": [VARIABLES[VAR_LIVES][0], VAR_LIVES]})

    reset_pos = uid()
    bb.add(reset_pos, "motion_gotoxy",
           inputs={"X": bb.num_literal(-150), "Y": bb.num_literal(-120)})

    reset_vy = uid()
    bb.add(reset_vy, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})

    wait_half = uid()
    bb.add(wait_half, "control_wait",
           inputs={"DURATION": bb.num_literal(0.5)})

    bb.chain([lose_life, wait_half, reset_pos, reset_vy])

    if_enemy = uid()
    bb.add(if_enemy, "control_if",
           inputs={"CONDITION": bb.block_input(touching_enemy),
                    "SUBSTACK": bb.block_input(lose_life)})
    bb.blocks[lose_life]["parent"] = if_enemy

    # 9) Fell off screen: if y < -170 -> reset
    y_pos = uid()
    bb.add(y_pos, "motion_yposition")
    y_lt = uid()
    bb.add(y_lt, "operator_lt",
           inputs={"OPERAND1": bb.block_input(y_pos),
                    "OPERAND2": bb.str_literal("-170")})

    reset_pos2 = uid()
    bb.add(reset_pos2, "motion_gotoxy",
           inputs={"X": bb.num_literal(-150), "Y": bb.num_literal(-120)})
    reset_vy2 = uid()
    bb.add(reset_vy2, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("0")},
           fields={"VARIABLE": [VARIABLES[VAR_VELOCITY_Y][0], VAR_VELOCITY_Y]})
    lose_life2 = uid()
    bb.add(lose_life2, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("-1")},
           fields={"VARIABLE": [VARIABLES[VAR_LIVES][0], VAR_LIVES]})

    bb.chain([lose_life2, reset_pos2, reset_vy2])

    if_fell = uid()
    bb.add(if_fell, "control_if",
           inputs={"CONDITION": bb.block_input(y_lt),
                    "SUBSTACK": bb.block_input(lose_life2)})
    bb.blocks[lose_life2]["parent"] = if_fell

    # 10) Edge bounce / clamp x
    if_edge = uid()
    bb.add(if_edge, "motion_ifonedgebounce")

    # Chain the forever body
    body_blocks = [gravity, change_y, if_plat, if_left, if_right,
                   if_jump, if_coin, if_enemy, if_fell, if_edge]
    bb.chain(body_blocks)

    # Set forever's substack
    bb.blocks[forever]["inputs"]["SUBSTACK"] = bb.block_input(gravity)
    bb.blocks[gravity]["parent"] = forever

    # Chain the init -> forever
    init_blocks = [flag, goto_start, set_vy, set_score, set_speed,
                   set_go, set_lives, forever]
    bb.chain(init_blocks)

    return bb.blocks


# ---------------------------------------------------------------------------
# Platform sprite blocks (clone-based)
# ---------------------------------------------------------------------------

def build_platform_blocks():
    bb = BlockBuilder()

    # Green flag -> hide, set my_index=0, repeat (length of plat_x) create clone
    flag = uid()
    bb.add(flag, "event_whenflagclicked", top_level=True)

    hide = uid()
    bb.add(hide, "looks_hide")

    set_idx = uid()
    bb.add(set_idx, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})

    # Repeat (length of plat_x) times
    list_len = uid()
    bb.add(list_len, "data_lengthoflist",
           fields={"LIST": [LISTS[LIST_PLAT_X][0], LIST_PLAT_X]})

    create_clone = uid()
    bb.add(create_clone, "control_create_clone_of",
           inputs={"CLONE_OPTION": [1, None]})
    # Need clone menu
    clone_menu = uid()
    bb.add(clone_menu, "control_create_clone_of_menu",
           fields={"CLONE_OPTION": ["_myself_", None]}, shadow=True)
    bb.blocks[create_clone]["inputs"]["CLONE_OPTION"] = [1, clone_menu]

    inc_idx = uid()
    bb.add(inc_idx, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})

    bb.chain([create_clone, inc_idx])

    repeat_block = uid()
    bb.add(repeat_block, "control_repeat",
           inputs={
               "TIMES": bb.block_input(list_len),
               "SUBSTACK": bb.block_input(create_clone),
           })
    bb.blocks[create_clone]["parent"] = repeat_block

    bb.chain([flag, hide, set_idx, repeat_block])

    # When I start as a clone -> show, go to (item my_index of plat_x, item my_index of plat_y)
    clone_start = uid()
    bb.add(clone_start, "control_start_as_clone", top_level=True)

    show = uid()
    bb.add(show, "looks_show")

    # Item at index for x
    idx_reporter1 = uid()
    bb.add(idx_reporter1, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_x = uid()
    bb.add(item_x, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_reporter1)},
           fields={"LIST": [LISTS[LIST_PLAT_X][0], LIST_PLAT_X]})

    idx_reporter2 = uid()
    bb.add(idx_reporter2, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_y = uid()
    bb.add(item_y, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_reporter2)},
           fields={"LIST": [LISTS[LIST_PLAT_Y][0], LIST_PLAT_Y]})

    goto = uid()
    bb.add(goto, "motion_gotoxy",
           inputs={"X": bb.block_input(item_x), "Y": bb.block_input(item_y)})

    # Set size to make platforms wider (200%)
    set_size = uid()
    bb.add(set_size, "looks_setsizeto",
           inputs={"SIZE": bb.num_literal(200)})

    bb.chain([clone_start, show, set_size, goto])

    return bb.blocks


# ---------------------------------------------------------------------------
# Coin sprite blocks
# ---------------------------------------------------------------------------

def build_coin_blocks():
    bb = BlockBuilder()

    flag = uid()
    bb.add(flag, "event_whenflagclicked", top_level=True)

    hide = uid()
    bb.add(hide, "looks_hide")

    set_idx = uid()
    bb.add(set_idx, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})

    list_len = uid()
    bb.add(list_len, "data_lengthoflist",
           fields={"LIST": [LISTS[LIST_COIN_X][0], LIST_COIN_X]})

    clone_menu = uid()
    bb.add(clone_menu, "control_create_clone_of_menu",
           fields={"CLONE_OPTION": ["_myself_", None]}, shadow=True)
    create_clone = uid()
    bb.add(create_clone, "control_create_clone_of",
           inputs={"CLONE_OPTION": [1, clone_menu]})

    inc_idx = uid()
    bb.add(inc_idx, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})

    bb.chain([create_clone, inc_idx])

    repeat_block = uid()
    bb.add(repeat_block, "control_repeat",
           inputs={
               "TIMES": bb.block_input(list_len),
               "SUBSTACK": bb.block_input(create_clone),
           })
    bb.blocks[create_clone]["parent"] = repeat_block

    bb.chain([flag, hide, set_idx, repeat_block])

    # Clone start
    clone_start = uid()
    bb.add(clone_start, "control_start_as_clone", top_level=True)

    show = uid()
    bb.add(show, "looks_show")

    idx_reporter1 = uid()
    bb.add(idx_reporter1, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_x = uid()
    bb.add(item_x, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_reporter1)},
           fields={"LIST": [LISTS[LIST_COIN_X][0], LIST_COIN_X]})

    idx_reporter2 = uid()
    bb.add(idx_reporter2, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_y = uid()
    bb.add(item_y, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_reporter2)},
           fields={"LIST": [LISTS[LIST_COIN_Y][0], LIST_COIN_Y]})

    goto = uid()
    bb.add(goto, "motion_gotoxy",
           inputs={"X": bb.block_input(item_x), "Y": bb.block_input(item_y)})

    bb.chain([clone_start, show, goto])

    # When receiving "collect" -> if touching Player -> delete clone
    recv_collect = uid()
    bb.add(recv_collect, "event_whenbroadcastreceived",
           fields={"BROADCAST_OPTION": [BROADCASTS[BROADCAST_COLLECT], BROADCAST_COLLECT]},
           top_level=True)

    touching_player = uid()
    touch_menu = uid()
    bb.add(touch_menu, "sensing_touchingobjectmenu",
           fields={"TOUCHINGOBJECTMENU": ["Player", None]}, shadow=True)
    bb.add(touching_player, "sensing_touchingobject",
           inputs={"TOUCHINGOBJECTMENU": [1, touch_menu]})

    delete_clone = uid()
    bb.add(delete_clone, "control_delete_this_clone")

    if_touching = uid()
    bb.add(if_touching, "control_if",
           inputs={
               "CONDITION": bb.block_input(touching_player),
               "SUBSTACK": bb.block_input(delete_clone),
           })
    bb.blocks[delete_clone]["parent"] = if_touching

    bb.chain([recv_collect, if_touching])

    return bb.blocks


# ---------------------------------------------------------------------------
# Enemy sprite blocks
# ---------------------------------------------------------------------------

def build_enemy_blocks():
    bb = BlockBuilder()

    flag = uid()
    bb.add(flag, "event_whenflagclicked", top_level=True)

    hide = uid()
    bb.add(hide, "looks_hide")

    set_idx = uid()
    bb.add(set_idx, "data_setvariableto",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})

    list_len = uid()
    bb.add(list_len, "data_lengthoflist",
           fields={"LIST": [LISTS[LIST_ENEMY_X][0], LIST_ENEMY_X]})

    clone_menu = uid()
    bb.add(clone_menu, "control_create_clone_of_menu",
           fields={"CLONE_OPTION": ["_myself_", None]}, shadow=True)
    create_clone = uid()
    bb.add(create_clone, "control_create_clone_of",
           inputs={"CLONE_OPTION": [1, clone_menu]})

    inc_idx = uid()
    bb.add(inc_idx, "data_changevariableby",
           inputs={"VALUE": bb.str_literal("1")},
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})

    bb.chain([create_clone, inc_idx])

    repeat_block = uid()
    bb.add(repeat_block, "control_repeat",
           inputs={
               "TIMES": bb.block_input(list_len),
               "SUBSTACK": bb.block_input(create_clone),
           })
    bb.blocks[create_clone]["parent"] = repeat_block

    bb.chain([flag, hide, set_idx, repeat_block])

    # Clone start -> show, go to position, forever glide back and forth
    clone_start = uid()
    bb.add(clone_start, "control_start_as_clone", top_level=True)

    show = uid()
    bb.add(show, "looks_show")

    idx_reporter1 = uid()
    bb.add(idx_reporter1, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_x = uid()
    bb.add(item_x, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_reporter1)},
           fields={"LIST": [LISTS[LIST_ENEMY_X][0], LIST_ENEMY_X]})

    idx_reporter2 = uid()
    bb.add(idx_reporter2, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_y = uid()
    bb.add(item_y, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_reporter2)},
           fields={"LIST": [LISTS[LIST_ENEMY_Y][0], LIST_ENEMY_Y]})

    goto = uid()
    bb.add(goto, "motion_gotoxy",
           inputs={"X": bb.block_input(item_x), "Y": bb.block_input(item_y)})

    # Forever: glide to x+range, glide to x-range
    forever = uid()
    bb.add(forever, "control_forever")

    # Glide right: glide 1 sec to (x + range, y)
    idx_r3 = uid()
    bb.add(idx_r3, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_x2 = uid()
    bb.add(item_x2, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_r3)},
           fields={"LIST": [LISTS[LIST_ENEMY_X][0], LIST_ENEMY_X]})
    idx_r4 = uid()
    bb.add(idx_r4, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_range = uid()
    bb.add(item_range, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_r4)},
           fields={"LIST": [LISTS[LIST_ENEMY_RANGE][0], LIST_ENEMY_RANGE]})
    add_x_range = uid()
    bb.add(add_x_range, "operator_add",
           inputs={"NUM1": bb.block_input(item_x2),
                    "NUM2": bb.block_input(item_range)})

    idx_r5 = uid()
    bb.add(idx_r5, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_y2 = uid()
    bb.add(item_y2, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_r5)},
           fields={"LIST": [LISTS[LIST_ENEMY_Y][0], LIST_ENEMY_Y]})

    glide_right = uid()
    bb.add(glide_right, "motion_glidesecstoxy",
           inputs={
               "SECS": bb.num_literal(1.5),
               "X": bb.block_input(add_x_range),
               "Y": bb.block_input(item_y2),
           })

    # Glide left: glide 1 sec to (x - range, y)
    idx_r6 = uid()
    bb.add(idx_r6, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_x3 = uid()
    bb.add(item_x3, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_r6)},
           fields={"LIST": [LISTS[LIST_ENEMY_X][0], LIST_ENEMY_X]})
    idx_r7 = uid()
    bb.add(idx_r7, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_range2 = uid()
    bb.add(item_range2, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_r7)},
           fields={"LIST": [LISTS[LIST_ENEMY_RANGE][0], LIST_ENEMY_RANGE]})
    sub_x_range = uid()
    bb.add(sub_x_range, "operator_subtract",
           inputs={"NUM1": bb.block_input(item_x3),
                    "NUM2": bb.block_input(item_range2)})

    idx_r8 = uid()
    bb.add(idx_r8, "data_variable",
           fields={"VARIABLE": ["my_index", VAR_MY_INDEX]})
    item_y3 = uid()
    bb.add(item_y3, "data_itemoflist",
           inputs={"INDEX": bb.block_input(idx_r8)},
           fields={"LIST": [LISTS[LIST_ENEMY_Y][0], LIST_ENEMY_Y]})

    glide_left = uid()
    bb.add(glide_left, "motion_glidesecstoxy",
           inputs={
               "SECS": bb.num_literal(1.5),
               "X": bb.block_input(sub_x_range),
               "Y": bb.block_input(item_y3),
           })

    bb.chain([glide_right, glide_left])
    bb.blocks[forever]["inputs"]["SUBSTACK"] = bb.block_input(glide_right)
    bb.blocks[glide_right]["parent"] = forever

    bb.chain([clone_start, show, goto, forever])

    return bb.blocks


# ---------------------------------------------------------------------------
# Assemble project.json
# ---------------------------------------------------------------------------

def build_project():
    assets = {}  # filename -> bytes

    def add_svg_asset(svg_str, name):
        data = svg_str.encode("utf-8")
        md5 = md5_of(data)
        filename = f"{md5}.svg"
        assets[filename] = data
        return {
            "assetId": md5,
            "name": name,
            "md5ext": filename,
            "dataFormat": "svg",
            "rotationCenterX": 0,
            "rotationCenterY": 0,
        }

    # Generate costumes
    backdrop_costume = add_svg_asset(make_backdrop_svg(), "backdrop1")
    backdrop_costume["rotationCenterX"] = 240
    backdrop_costume["rotationCenterY"] = 180

    player_costume = add_svg_asset(make_player_svg(), "player")
    player_costume["rotationCenterX"] = 15
    player_costume["rotationCenterY"] = 20

    platform_costume = add_svg_asset(make_platform_svg(), "platform")
    platform_costume["rotationCenterX"] = 32
    platform_costume["rotationCenterY"] = 8

    coin_costume = add_svg_asset(make_coin_svg(), "coin")
    coin_costume["rotationCenterX"] = 10
    coin_costume["rotationCenterY"] = 10

    enemy_costume = add_svg_asset(make_enemy_svg(), "enemy")
    enemy_costume["rotationCenterX"] = 12
    enemy_costume["rotationCenterY"] = 12

    # Stage target
    stage = {
        "isStage": True,
        "name": "Stage",
        "variables": {k: v for k, v in VARIABLES.items()},
        "lists": {k: v for k, v in LISTS.items()},
        "broadcasts": BROADCASTS,
        "blocks": {},
        "comments": {},
        "currentCostume": 0,
        "costumes": [backdrop_costume],
        "sounds": [],
        "volume": 100,
        "layerOrder": 0,
        "tempo": 60,
        "videoTransparency": 50,
        "videoState": "off",
        "textToSpeechLanguage": None,
    }

    # Player sprite
    player = {
        "isStage": False,
        "name": "Player",
        "variables": {},
        "lists": {},
        "broadcasts": {},
        "blocks": build_player_blocks(),
        "comments": {},
        "currentCostume": 0,
        "costumes": [player_costume],
        "sounds": [],
        "volume": 100,
        "layerOrder": 4,
        "visible": True,
        "x": -150,
        "y": -120,
        "size": 100,
        "direction": 90,
        "draggable": False,
        "rotationStyle": "don't rotate",
    }

    # Platforms sprite
    platforms = {
        "isStage": False,
        "name": "Platforms",
        "variables": {VAR_MY_INDEX: ["my_index", 1]},
        "lists": {},
        "broadcasts": {},
        "blocks": build_platform_blocks(),
        "comments": {},
        "currentCostume": 0,
        "costumes": [platform_costume],
        "sounds": [],
        "volume": 100,
        "layerOrder": 1,
        "visible": True,
        "x": 0,
        "y": 0,
        "size": 100,
        "direction": 90,
        "draggable": False,
        "rotationStyle": "don't rotate",
    }

    # Coin sprite
    coin = {
        "isStage": False,
        "name": "Coin",
        "variables": {VAR_MY_INDEX: ["my_index", 1]},
        "lists": {},
        "broadcasts": {},
        "blocks": build_coin_blocks(),
        "comments": {},
        "currentCostume": 0,
        "costumes": [coin_costume],
        "sounds": [],
        "volume": 100,
        "layerOrder": 3,
        "visible": True,
        "x": 0,
        "y": 0,
        "size": 100,
        "direction": 90,
        "draggable": False,
        "rotationStyle": "don't rotate",
    }

    # Enemy sprite
    enemy = {
        "isStage": False,
        "name": "Enemy",
        "variables": {VAR_MY_INDEX: ["my_index", 1]},
        "lists": {},
        "broadcasts": {},
        "blocks": build_enemy_blocks(),
        "comments": {},
        "currentCostume": 0,
        "costumes": [enemy_costume],
        "sounds": [],
        "volume": 100,
        "layerOrder": 2,
        "visible": True,
        "x": 0,
        "y": 0,
        "size": 100,
        "direction": 90,
        "draggable": False,
        "rotationStyle": "don't rotate",
    }

    project = {
        "targets": [stage, player, platforms, coin, enemy],
        "monitors": [
            {
                "id": VAR_SCORE,
                "mode": "default",
                "opcode": "data_variable",
                "params": {"VARIABLE": "score"},
                "spriteName": None,
                "value": "0",
                "width": 0,
                "height": 0,
                "x": 5,
                "y": 5,
                "visible": True,
                "sliderMin": 0,
                "sliderMax": 100,
                "isDiscrete": True,
            },
            {
                "id": VAR_LIVES,
                "mode": "default",
                "opcode": "data_variable",
                "params": {"VARIABLE": "lives"},
                "spriteName": None,
                "value": "3",
                "width": 0,
                "height": 0,
                "x": 5,
                "y": 30,
                "visible": True,
                "sliderMin": 0,
                "sliderMax": 100,
                "isDiscrete": True,
            },
        ],
        "extensions": [],
        "meta": {
            "semver": "3.0.0",
            "vm": "0.2.0",
            "agent": "",
        },
    }

    return project, assets


# ---------------------------------------------------------------------------
# Build .sb3 file
# ---------------------------------------------------------------------------

def build_sb3(output_path="platform_game.sb3"):
    project, assets = build_project()
    project_json = json.dumps(project, indent=None).encode("utf-8")

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", project_json)
        for filename, data in assets.items():
            zf.writestr(filename, data)

    print(f"Built {output_path} successfully!")
    print(f"  - project.json: {len(project_json)} bytes")
    print(f"  - Assets: {len(assets)} files")
    print(f"  - Sprites: Player, Platforms, Coin, Enemy")
    print(f"  - Total .sb3 size: {os.path.getsize(output_path)} bytes")


if __name__ == "__main__":
    build_sb3()
