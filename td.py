import pygame, math, random, sys, wave, struct, os, tempfile
from functools import lru_cache

pygame.mixer.pre_init(22050, -16, 1, 512)
pygame.init()
pygame.key.stop_text_input()
try:
    AUDIO = pygame.mixer.get_init() is not None
    if AUDIO: pygame.mixer.set_num_channels(24)
except Exception:
    AUDIO = False

VW, VH = 1280, 720
window_size = (VW, VH)
fullscreen = False
window = pygame.display.set_mode(window_size, pygame.RESIZABLE)
screen = pygame.Surface((VW, VH))
pygame.mouse.set_visible(True)
pygame.display.set_caption("塔防 Tower Defense")
clock = pygame.time.Clock()

def toggle_fullscreen():
    global fullscreen, window, window_size
    if fullscreen:
        window = pygame.display.set_mode(window_size, pygame.RESIZABLE)
        fullscreen = False
    else:
        window_size = window.get_size()
        window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        fullscreen = True

def window_to_game(pos):
    width, height = window.get_size()
    scale = min(width / VW, height / VH)
    render_width, render_height = int(VW * scale), int(VH * scale)
    offset_x, offset_y = (width - render_width) // 2, (height - render_height) // 2
    return math.floor((pos[0] - offset_x) / scale), math.floor((pos[1] - offset_y) / scale)

VERSION = "v1.6.2"
ANNOUNCEMENT = "按血量决定派怪冷却；互殴优先高血量；炮塔按距离索敌。"

def F(s):
    for n in ["microsoftyahei","simhei","pingfangsc","pingfang","heiti","stheitimedium","arialunicode"]:
        p = pygame.font.match_font(n)
        if p: return pygame.font.Font(p, s)
    return pygame.font.Font(None, s)
f, sf, pvp_sf, bf = F(20), F(14), F(12), F(52)

@lru_cache(maxsize=1024)
def render_text(font, text, color):
    """静态文本渲染，带缓存"""
    return font.render(text, True, color)

def tdyn(font, text, color):
    """动态文本渲染，不走缓存"""
    return font.render(text, True, color)

@lru_cache(maxsize=64)
def range_surf(radius, color):
    """射程预览圈，按 (半径, 颜色) 缓存"""
    s = pygame.Surface((radius * 2 + 2, radius * 2 + 2), pygame.SRCALPHA)
    pygame.draw.circle(s, color, (radius + 1, radius + 1), radius, 1)
    return s

def make_circle(radius, color, border=None, bw=2):
    """预渲染圆形（塔、敌人、子弹）"""
    size = radius * 2 + 4
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    pygame.draw.circle(s, color, (c, c), radius)
    if border:
        pygame.draw.circle(s, border, (c, c), radius, bw)
    return s

# ---------- 音效 ----------
def make_sound(freq, dur, vol=0.05, sq=False, sweep=0):
    p = os.path.join(tempfile.gettempdir(), f'td_{freq}_{dur}_{vol}_{sq}_{sweep}.wav')
    if os.path.exists(p):
        return pygame.mixer.Sound(p)
    sr = 22050
    n = int(sr * dur)
    frames = bytearray()
    for i in range(n):
        t = i / sr
        env = max(0., 1 - t / dur)
        fr = freq + sweep * t / dur
        s = math.sin(2 * math.pi * fr * t)
        if sq: s = 1 if s >= 0 else -1
        v = int(s * env * vol * 32767)
        frames += struct.pack('<h', max(-32768, min(32767, v)))
    with wave.open(p, 'w') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(bytes(frames))
    return pygame.mixer.Sound(p)

S_SHOOT = S_HIT = S_COIN = S_LEAK = S_BUILD = S_UP = S_OVER = S_WIN = None
if AUDIO:
    try:
        S_SHOOT = make_sound(900, 0.04, 0.05)
        S_HIT   = make_sound(400, 0.06, 0.05)
        S_COIN  = make_sound(1300, 0.07, 0.05)
        S_LEAK  = make_sound(200, 0.18, 0.05, sq=True)
        S_BUILD = make_sound(500, 0.08, 0.05)
        S_UP    = make_sound(600, 0.15, 0.05, sweep=400)
        S_OVER  = make_sound(180, 0.5, 0.05, sq=True)
        S_WIN   = make_sound(700, 0.35, 0.05, sweep=300)
    except Exception:
        AUDIO = False

def play(s):
    if s: s.play()

_last_hit = -1000

def play_hit():
    global _last_hit
    now = pygame.time.get_ticks()
    if now - _last_hit > 60:
        play(S_HIT)
        _last_hit = now

# ---------- 地图 ----------
HUD, CELL = 140, 64
COLS, ROWS = VW // CELL, (VH - HUD) // CELL
FALLBACK_PATH = [[-1, 2], [3, 2], [3, 7], [8, 7], [8, 2], [13, 2], [13, 7], [17, 7], [17, 4], [20, 4]]

def generate_path():
    """随机生成折线路径：2~3 个转折列，相邻行间距 >=2 避免重叠"""
    turns_n = random.randint(2, 3)
    turns = []
    for i in range(turns_n):
        lo = (turns[-1] + 2) if turns else 2
        hi = COLS - 2 - (turns_n - 1 - i) * 2
        if lo > hi: break
        turns.append(random.randint(lo, hi))
    if len(turns) < 2:
        return [p[:] for p in FALLBACK_PATH]
    rows = [random.randint(1, ROWS - 2)]
    for _ in range(len(turns)):
        prev = rows[-1]
        cands = [r for r in range(1, ROWS - 1) if abs(r - prev) >= 2]
        if not cands: cands = [r for r in range(1, ROWS - 1) if r != prev] or [1]
        rows.append(random.choice(cands))
    path = [(-1, rows[0])]
    for i, c in enumerate(turns):
        path.append((c, rows[i]))
        path.append((c, rows[i + 1]))
    path.append((COLS, rows[-1]))
    return path

def build_road(path):
    """把路径折线转为道路格子集合"""
    r = set()
    for (x1, y1), (x2, y2) in zip(path, path[1:]):
        if x1 == x2:
            for y in range(min(y1, y2), max(y1, y2) + 1): r.add((x1, y))
        else:
            for x in range(min(x1, x2), max(x1, x2) + 1): r.add((x, y1))
    return r

PATH_CELLS = [p[:] for p in FALLBACK_PATH]
pts = [((x + .5) * CELL, (y + .5) * CELL) for x, y in PATH_CELLS]
road = build_road(PATH_CELLS)

# ---------- 配置 ----------
ENEMY_TYPES = {
    "normal": (30, 55, 12, 14, (220, 60, 60)),
    "fast":   (20, 110, 14, 11, (255, 180, 60)),
    "tank":   (120, 35, 28, 18, (100, 100, 220)),
    "boss":   (600, 25, 150, 26, (200, 40, 200)),
    "swarm":  (12, 145, 8, 9, (235, 230, 100)),
    "armor":  (100, 30, 36, 17, (130, 150, 170)),
    "healer": (85, 32, 32, 16, (80, 220, 130)),
}
TOWER_TYPES = {
    "base":   {"cost": 50,  "rg": 140, "dm": 22, "fi": 0.62, "color": (70, 130, 220),  "special": None, "bonus": {}},
    "sniper": {"cost": 100, "rg": 310, "dm": 50, "fi": 1.30, "color": (100, 220, 100), "special": None,
               "bonus": {"healer": 1.8, "armor": 1.45}, "targetPriority": "healer"},
    "splash": {"cost": 90,  "rg": 135, "dm": 16, "fi": 0.85, "color": (255, 140, 40),  "special": "splash",
               "splash_radius": 75, "bonus": {"swarm": 1.15}},
    "slow":   {"cost": 70,  "rg": 160, "dm": 8,  "fi": 0.65, "color": (120, 200, 255), "special": "slow",
               "slowFactor": 0.45, "slowDuration": 1.6, "bonus": {}},
    "rapid":  {"cost": 90,  "rg": 135, "dm": 8,  "fi": 0.18, "color": (240, 100, 170), "special": None,
               "bonus": {"swarm": 1.8, "fast": 1.25, "armor": 0.65}},
    "cannon": {"cost": 130, "rg": 180, "dm": 45, "fi": 1.45, "color": (190, 110, 65),  "special": "splash",
               "splash_radius": 90, "bonus": {"armor": 1.4, "boss": 1.2}},
    "gold":   {"cost": 100, "rg": 0,   "dm": 0,  "fi": 3.5,  "color": (245, 200, 25),  "special": "gold",
               "income": 12, "bonus": {}},
}
TOWER_ORDER = ["base", "sniper", "splash", "slow", "rapid", "cannon", "gold"]
NAME_MAP = {"base": "基础", "sniper": "狙击", "splash": "溅射", "slow": "减速",
            "rapid": "速射", "cannon": "重炮", "gold": "金币"}
MAXW = 12
WAVE_BONUS = 30
COMPETITIVE_MODES = {"versus", "pvp"}
FIGHT_RANGE = 48
FIGHT_DAMAGE = 10
FIGHT_INTERVAL = 1.0
COMPETITIVE_HP_MULTIPLIER = 2.0
COMPETITIVE_TOWER_DAMAGE_MULTIPLIER = 0.45
MAX_COMPETITIVE_ATTACK_TOWERS = 4
MAX_COMPETITIVE_GOLD_TOWERS = 1
MAX_COMPETITIVE_TOWER_LEVEL = 3
DEMOLISH_REFUND_RATIO = 0.5

SPAWN_ORDER = ["normal", "fast", "tank", "swarm"]
SPAWN_COST = {"normal": 30, "fast": 50, "tank": 100, "swarm": 40}
SPAWN_NAME = {"normal": "普通", "fast": "快速", "tank": "重型", "swarm": "蜂群"}
NUMBER_KEYS = {
    **{pygame.K_1 + i: i for i in range(7)},
    **{pygame.K_KP1 + i: i for i in range(7)},
}
P2_TOWER_KEYS = {
    pygame.K_z: 0, pygame.K_x: 1, pygame.K_c: 2, pygame.K_v: 3,
    pygame.K_b: 4, pygame.K_n: 5, pygame.K_m: 6,
}
SPAWN_NUMBER_KEYS = {
    **{pygame.K_1 + i: i for i in range(len(SPAWN_ORDER))},
    **{pygame.K_KP1 + i: i for i in range(len(SPAWN_ORDER))},
}

DIFFICULTIES = [
    {"name": "简单", "hp": 0.8, "speed": 0.9, "reward": 1.2, "lives": 25, "gold": 360, "spawn": 0.85, "ai": 2.5},
    {"name": "普通", "hp": 1.0, "speed": 1.0, "reward": 1.0, "lives": 20, "gold": 320, "spawn": 1.0,  "ai": 1.8},
    {"name": "困难", "hp": 1.5, "speed": 1.15, "reward": 0.85, "lives": 15, "gold": 300, "spawn": 1.15, "ai": 1.2},
]

# AI 行为配置
AI_CONFIG = {
    0: {"interval": 2.2, "allow_gold": False, "max_gold": 0,
        "upgrade_chance": 0.10, "save_chance": 0.0, "batch_max": 1},
    1: {"interval": 1.5, "allow_gold": True,  "max_gold": 1,
        "upgrade_chance": 0.35, "save_chance": 0.3, "batch_max": 2},
    2: {"interval": 1.0, "allow_gold": True,  "max_gold": 2,
        "upgrade_chance": 0.50, "save_chance": 0.5, "batch_max": 3},
}

def spawn_cooldown_for(hp):
    """按血量决定派怪冷却：血量越高冷却越长，至少 0.4s"""
    return max(0.4, 0.5 + hp / 200.0)

difficulty_index = 1
game_mode = "normal"
game_started = False

# ---------- 预渲染 ----------
TOWER_SURFS = {typ: make_circle(22, cfg["color"], (35, 60, 120), 3) for typ, cfg in TOWER_TYPES.items()}
AI_TOWER_SURFS = {typ: make_circle(22, cfg["color"], (255, 80, 80), 3) for typ, cfg in TOWER_TYPES.items()}
ENEMY_SURFS = {typ: make_circle(data[3], data[4], (0, 0, 0), 2) for typ, data in ENEMY_TYPES.items()}
BULLET_SURFS = {"splash": make_circle(5, (255, 140, 40)), "slow": make_circle(5, (120, 200, 255)), None: make_circle(5, (255, 255, 120))}
BUILD_TXT = {typ: render_text(sf, f"{NAME_MAP[typ]} {TOWER_TYPES[typ]['cost']}", (255, 255, 255)) for typ in TOWER_ORDER}
PVP_BUILD_TXT = {typ: render_text(pvp_sf, f"{NAME_MAP[typ]} {TOWER_TYPES[typ]['cost']}", (255, 255, 255)) for typ in TOWER_ORDER}
SPAWN_TXT = {typ: render_text(sf, f"{SPAWN_NAME[typ]} {SPAWN_COST[typ]}", (255, 255, 255)) for typ in SPAWN_ORDER}

HUD_LABEL = {}
for di, d in enumerate(DIFFICULTIES):
    for mode, mode_text in [("normal", "标准"), ("endless", "无尽"),
                            ("versus", "对抗 AI"), ("pvp", "双人对抗")]:
        HUD_LABEL[(di, mode)] = render_text(sf, f"{d['name']} · {mode_text}", (200, 200, 200))

# 按钮
UP_BTN = pygame.Rect(1050, VH - HUD + 50, 94, 32)
DEMOLISH_BTN = pygame.Rect(1150, VH - HUD + 50, 100, 32)
BUILD_BTNS = [pygame.Rect(12 + i * 148, VH - HUD + 50, 140, 40) for i in range(len(TOWER_ORDER))]
SPAWN_BTNS = [pygame.Rect(16 + i * 180, VH - HUD + 96, 172, 36) for i in range(len(SPAWN_ORDER))]
COMPACT_BUILD_BTNS = [pygame.Rect(12 + i * 112, VH - HUD + 50, 106, 32) for i in range(len(TOWER_ORDER))]
PVP_BUILD_BTNS_P1 = [pygame.Rect(32 + i * 67, VH - HUD + 50, 64, 32) for i in range(len(TOWER_ORDER))]
PVP_BUILD_BTNS_P2 = [pygame.Rect(672 + i * 67, VH - HUD + 50, 64, 32) for i in range(len(TOWER_ORDER))]
PVP_UP_BTN_P1 = pygame.Rect(500, VH - HUD + 50, 64, 32)
PVP_DEMOLISH_BTN_P1 = pygame.Rect(568, VH - HUD + 50, 64, 32)
PVP_UP_BTN_P2 = pygame.Rect(1140, VH - HUD + 50, 64, 32)
PVP_DEMOLISH_BTN_P2 = pygame.Rect(1208, VH - HUD + 50, 64, 32)
COMPACT_SPAWN_BTNS_P1 = [pygame.Rect(12 + i * 150, VH - 40, 138, 30) for i in range(len(SPAWN_ORDER))]
COMPACT_SPAWN_BTNS_P2 = [pygame.Rect(652 + i * 150, VH - 40, 138, 30) for i in range(len(SPAWN_ORDER))]
UP_BTN_P1 = pygame.Rect(800, VH - HUD + 50, 108, 32)
DEMOLISH_BTN_VS = pygame.Rect(916, VH - HUD + 50, 108, 32)
DIFF_BTNS = [pygame.Rect(VW // 2 - 285 + i * 190, 310, 170, 52) for i in range(len(DIFFICULTIES))]
MODE_BTNS = {mode: pygame.Rect(VW // 2 - 295 + i * 150, 400, 140, 52)
             for i, mode in enumerate(("normal", "endless", "versus", "pvp"))}
START_BTN = pygame.Rect(VW // 2 - 140, 500, 280, 64)
RESTART_BTN = pygame.Rect(VW // 2 - 220, VH // 2 + 75, 200, 48)
MENU_BTN = pygame.Rect(VW // 2 + 20, VH // 2 + 75, 200, 48)
PAUSE_MENU_BTN = pygame.Rect(VW // 2 - 100, VH // 2 + 72, 200, 48)

# ---------- 类 ----------
class Enemy:
    def __init__(s, typ, faction="enemy", direction=1):
        s.typ = typ
        s.faction = faction
        s.direction = direction
        hp, sp, rw, r, col = ENEMY_TYPES[typ]
        if direction == 1:
            s.x, s.y = pts[0]; s.i = 1
        else:
            s.x, s.y = pts[-1]; s.i = len(pts) - 2
        s.hp = s.mhp = hp
        s.base_sp = sp * DIFFICULTIES[difficulty_index]["speed"]
        s.rw = rw; s.r = r; s.col = col
        s.armor = 0.35 if typ == "armor" else 0.
        s.heal_cd = random.uniform(0.2, 0.8)
        s.heal_flash = 0.
        s.ok = True; s.done = False; s.pg = 0.
        s.slow_t = 0.; s.slow_factor = 0.5
        s.killed_by = None
        s.combat_cd = 0.; s.in_combat = False
    def up(s, dt):
        if s.heal_flash > 0: s.heal_flash -= dt
        if s.direction == 1:
            if s.i >= len(pts): s.done = True; return
        else:
            if s.i < 0: s.done = True; return
        if s.in_combat: return
        sp = s.base_sp
        if s.slow_t > 0: s.slow_t -= dt; sp *= s.slow_factor
        tx, ty = pts[s.i]
        dx, dy = tx - s.x, ty - s.y
        d = math.sqrt(dx * dx + dy * dy)
        if d < 1e-6: s.i += s.direction; return
        st = sp * dt
        if st >= d:
            s.x, s.y, s.pg = tx, ty, s.pg + d
            s.i += s.direction
        else:
            s.x += dx / d * st; s.y += dy / d * st; s.pg += st

class Tower:
    def __init__(s, c, r, typ, faction="player"):
        s.c, s.r, s.typ = c, r, typ
        s.faction = faction
        cfg = TOWER_TYPES[typ]
        s.invested = cfg["cost"]
        s.x = (c + .5) * CELL; s.y = (r + .5) * CELL
        s.rg = cfg["rg"]; s.dm = cfg["dm"]; s.fi = cfg["fi"]
        s.cd = 0.; s.lv = 1; s.ang = 0.
        s.special = cfg["special"]
        s.splash_radius = cfg.get("splash_radius", 60)
        s.bonus = cfg.get("bonus", {})
        s.targetPriority = cfg.get("targetPriority", None)
        s.slowFactor = cfg.get("slowFactor", 0.5)
        s.slowDuration = cfg.get("slowDuration", 1.5)
        s.is_gold = (typ == "gold")
        s.income = cfg.get("income", 0)
        s.gold_timer = s.fi if s.is_gold else 0.

def can_tower_attack(tower_faction, enemy_faction):
    if game_mode == "pvp":
        return tower_faction != enemy_faction
    if game_mode == "versus":
        return ((tower_faction == "player" and enemy_faction == "enemy")
                or (tower_faction == "ai" and enemy_faction == "player"))
    return True

class Bullet:
    def __init__(s, x, y, t, dm, special=None, splash_radius=60,
                 tower_type=None, slow_factor=0.5, slow_duration=1.5, faction="player"):
        s.x, s.y, s.t, s.dm, s.ok = x, y, t, dm, True
        s.special, s.splash_radius = special, splash_radius
        s.tower_type = tower_type
        s.slow_factor = slow_factor
        s.slow_duration = slow_duration
        s.faction = faction
    def up(s, dt):
        if not s.t.ok: s.ok = False; return
        dx, dy = s.t.x - s.x, s.t.y - s.y
        d = math.sqrt(dx * dx + dy * dy)
        if d < 1e-6 or 520 * dt >= d: s.hit(); s.ok = False; return
        s.x += dx / d * 520 * dt; s.y += dy / d * 520 * dt
    def hit(s):
        if s.special == "splash":
            r2 = s.splash_radius * s.splash_radius
            for e in E:
                dx, dy = e.x - s.t.x, e.y - s.t.y
                if (e.ok and can_tower_attack(s.faction, e.faction)
                        and dx * dx + dy * dy <= r2):
                    damage(e, s.dm, s.tower_type, s.faction)
        elif s.special == "slow":
            damage(s.t, s.dm, s.tower_type, s.faction)
            s.t.slow_t = s.slow_duration
            s.t.slow_factor = s.slow_factor
        else:
            damage(s.t, s.dm, s.tower_type, s.faction)
        play_hit()

def damage(enemy, amount, source_type, source_faction):
    bonus = TOWER_TYPES[source_type].get("bonus", {}) if source_type else {}
    mult = bonus.get(enemy.typ, 1)
    if source_type and game_mode in COMPETITIVE_MODES:
        amount *= COMPETITIVE_TOWER_DAMAGE_MULTIPLIER
    enemy.hp -= amount * mult * (1 - enemy.armor)
    if enemy.hp <= 0:
        enemy.ok = False
        enemy.killed_by = source_faction

def fight_enemies(dt):
    """竞争模式近战互殴：优先打血量比自己高的，没有再打比自己低的"""
    for enemy in E:
        enemy.in_combat = False
        enemy.combat_cd = max(0., enemy.combat_cd - dt)
    if game_mode not in COMPETITIVE_MODES:
        return
    r2 = FIGHT_RANGE * FIGHT_RANGE
    for enemy in E:
        if not enemy.ok:
            continue
        target_enemy = None
        target_distance = r2 + 1
        # 第一轮：血量比自己高的
        for other in E:
            if not other.ok or other.faction == enemy.faction or other.hp <= enemy.hp:
                continue
            dx, dy = other.x - enemy.x, other.y - enemy.y
            distance = dx * dx + dy * dy
            if distance <= r2 and distance < target_distance:
                target_enemy = other
                target_distance = distance
        # 第二轮：没有更高的，再找血量比自己低的（含相同）
        if target_enemy is None:
            for other in E:
                if not other.ok or other.faction == enemy.faction or other.hp > enemy.hp:
                    continue
                dx, dy = other.x - enemy.x, other.y - enemy.y
                distance = dx * dx + dy * dy
                if distance <= r2 and distance < target_distance:
                    target_enemy = other
                    target_distance = distance
        if target_enemy:
            enemy.in_combat = True
            target_enemy.in_combat = True
            if enemy.combat_cd <= 0:
                damage(target_enemy, FIGHT_DAMAGE, None, enemy.faction)
                enemy.combat_cd = FIGHT_INTERVAL

# ---------- 状态 ----------
E, T, B = [], [], []
tower_map = {}
gold, lives, wave = 320, 20, 0
ai_gold, ai_lives, ai_timer = 0, 0, 0.
ai_spawn_cd = 0.0
player_spawn_cd = 0.0
ai_recent_spawns = []
wa, sq, st, wd, over, win, sel, sel2 = False, [], 0., 3., False, False, None, None
build_type = "base"
build_type_p1 = "base"
build_type_p2 = "base"
paused = False
cursor_c, cursor_r = 2, 1
cursor2_c, cursor2_r = COLS - 3, 1

PRIO_HEALER = 1000000

def start_wave():
    global wave, wa, sq, st
    wave += 1; wa = True; sq = []
    for _ in range(min(4 + wave * 2, 40)):
        r = random.random()
        if wave >= 5 and r < 0.08: t = "boss"
        elif wave >= 7 and r < 0.16: t = "healer"
        elif wave >= 5 and r < 0.28: t = "armor"
        elif wave >= 4 and r < 0.42: t = "swarm"
        elif wave >= 3 and r < 0.58: t = "tank"
        elif wave >= 2 and r < 0.72: t = "fast"
        else: t = "normal"
        sq.append(t)
    random.shuffle(sq)
    st = .5 / DIFFICULTIES[difficulty_index]["spawn"]

def make_enemy(typ, faction="enemy", direction=1):
    e = Enemy(typ, faction, direction)
    if game_mode in COMPETITIVE_MODES:
        e.mhp = int(e.mhp * DIFFICULTIES[difficulty_index]["hp"] * COMPETITIVE_HP_MULTIPLIER)
        e.hp = e.mhp
        e.rw = int(e.rw * DIFFICULTIES[difficulty_index]["reward"])
    else:
        k = min(1 + (wave - 1) * 0.15, 4.0)
        e.mhp = int(e.mhp * k * DIFFICULTIES[difficulty_index]["hp"])
        e.hp = e.mhp
        e.rw = max(1, int(e.rw * (1 + (wave - 1) * 0.1) * DIFFICULTIES[difficulty_index]["reward"]))
    return e

def target(t):
    """炮塔索敌：距离最近的优先；狙击塔的 healer 优先级最高"""
    if t.is_gold: return None
    best, bp = None, float("inf")
    r2 = t.rg * t.rg
    prio_healer = t.targetPriority == "healer"
    for e in E:
        if not e.ok: continue
        if game_mode in COMPETITIVE_MODES and not can_tower_attack(t.faction, e.faction):
            continue
        dx, dy = e.x - t.x, e.y - t.y
        d2 = dx * dx + dy * dy
        if d2 > r2: continue
        # healer 优先级最高，其他按距离平方最小
        if prio_healer and e.typ == "healer":
            score = -1
        else:
            score = d2
        if score < bp:
            bp, best = score, e
    return best

def reset():
    global E, T, B, gold, lives, wave, wa, sq, st, wd, over, win, sel, sel2
    global build_type, build_type_p1, build_type_p2, paused, cursor_c, cursor_r, cursor2_c, cursor2_r
    global pts, road, PATH_CELLS
    global ai_gold, ai_lives, ai_timer, ai_spawn_cd, player_spawn_cd

    PATH_CELLS = generate_path()
    pts = [((x + .5) * CELL, (y + .5) * CELL) for x, y in PATH_CELLS]
    road = build_road(PATH_CELLS)
    rebuild_map_background()

    d = DIFFICULTIES[difficulty_index]
    E, T, B = [], [], []
    tower_map.clear()
    gold, lives, wave = d["gold"], d["lives"], 0
    wa, sq, st, wd, over, win, sel, sel2 = False, [], 0., 3., False, False, None, None
    build_type = build_type_p1 = build_type_p2 = "base"; paused = False
    cursor_c, cursor_r = 2, 1
    cursor2_c, cursor2_r = COLS - 3, 1

    ai_gold = d["gold"]
    ai_lives = d["lives"]
    ai_timer = 1.5
    ai_spawn_cd = 0.0
    player_spawn_cd = 0.0
    ai_recent_spawns.clear()

def start_game():
    global game_started
    reset()
    game_started = True

def sync_mouse_capture():
    active = game_started and game_mode == "pvp" and not paused and not over and not win
    if pygame.event.get_grab() != active:
        pygame.event.set_grab(active)
    if pygame.mouse.get_visible() == active:
        pygame.mouse.set_visible(not active)

def heal_enemies(dt):
    for healer in E:
        if not healer.ok or healer.typ != "healer": continue
        healer.heal_cd -= dt
        if healer.heal_cd <= 0:
            for other in E:
                if other is healer or not other.ok: continue
                if game_mode in COMPETITIVE_MODES and other.faction != healer.faction: continue
                dx, dy = other.x - healer.x, other.y - healer.y
                if dx * dx + dy * dy <= 10000:
                    heal = max(4, int(other.mhp * 0.06))
                    nh = min(other.mhp, other.hp + heal)
                    if nh > other.hp:
                        other.hp = nh
                        healer.heal_flash = 0.3
            healer.heal_cd = 1.2

def apply_tower_upgrade(t):
    """通用升级效果（玩家和 AI 共用）"""
    if t.typ == "gold":
        t.income += 10
        t.fi = max(2.5, t.fi - 0.3)
    elif t.typ == "rapid":
        t.dm += 2; t.fi = max(.1, t.fi - .01)
    elif t.typ == "cannon":
        t.dm += 12; t.rg += 10; t.fi = max(1.0, t.fi - .05); t.splash_radius += 8
    elif t.typ == "sniper":
        t.dm += 18; t.rg += 25
    elif t.typ == "splash":
        t.dm += 5; t.rg += 10; t.fi = max(.55, t.fi - .03); t.splash_radius += 8
    elif t.typ == "slow":
        t.dm += 3; t.rg += 10; t.slowFactor = max(.3, t.slowFactor - .03)
    else:
        t.dm += 8; t.rg += 12; t.fi = max(.3, t.fi - .05)

def try_upgrade(t):
    global gold, ai_gold
    if game_mode in COMPETITIVE_MODES and t.lv >= MAX_COMPETITIVE_TOWER_LEVEL:
        return False
    cst = tower_upgrade_cost(t)
    if game_mode == "pvp" and t.faction == "ai":
        if ai_gold < cst: return False
        ai_gold -= cst
    else:
        if game_mode == "versus" and t.faction == "ai": return False
        if gold < cst: return False
        gold -= cst
    t.invested += cst
    t.lv += 1
    apply_tower_upgrade(t)
    play(S_UP)
    return True

def tower_upgrade_cost(t):
    return (100 if game_mode in COMPETITIVE_MODES else 50) * t.lv

def try_demolish(t):
    global gold, ai_gold, sel, sel2
    if t not in T:
        return False
    if t.faction == "ai" and game_mode != "pvp":
        return False
    refund = int(t.invested * DEMOLISH_REFUND_RATIO)
    if t.faction == "ai":
        ai_gold += refund
    else:
        gold += refund
    T.remove(t)
    tower_map.pop((t.c, t.r), None)
    if sel is t: sel = None
    if sel2 is t: sel2 = None
    play(S_BUILD)
    return True

def competitive_tower_limit_reached(typ, faction):
    if game_mode not in COMPETITIVE_MODES:
        return False
    owned = [tower for tower in T if tower.faction == faction]
    if typ == "gold":
        return sum(tower.is_gold for tower in owned) >= MAX_COMPETITIVE_GOLD_TOWERS
    return sum(not tower.is_gold for tower in owned) >= MAX_COMPETITIVE_ATTACK_TOWERS

# ---------- 智能 AI ----------
def road_coverage(c, r, rg):
    """格子 (c,r) 在射程 rg 内覆盖的道路格子数"""
    if rg <= 0: return 0
    cx, cy = (c + 0.5) * CELL, (r + 0.5) * CELL
    r2 = rg * rg
    cnt = 0
    for rc, rr in road:
        rx, ry = (rc + 0.5) * CELL, (rr + 0.5) * CELL
        if (rx - cx) ** 2 + (ry - cy) ** 2 <= r2:
            cnt += 1
    return cnt

def ai_choose_position(typ):
    """按覆盖率选塔位置：攻击塔选覆盖最高的前 30%，金币塔选覆盖最低的"""
    rg = TOWER_TYPES[typ]["rg"]
    cands = []
    for c in range(COLS // 2, COLS):
        for r in range(ROWS):
            if (c, r) in road or (c, r) in tower_map: continue
            cov = road_coverage(c, r, rg if rg > 0 else 140)
            if rg == 0:
                cands.append((cov, c, r))
            elif cov > 0:
                cands.append((cov, c, r))
    if not cands: return None
    if rg == 0:
        cands.sort()
        k = max(1, len(cands) // 3)
        _, c, r = random.choice(cands[:k])
    else:
        cands.sort(reverse=True)
        k = max(1, int(len(cands) * 0.3))
        _, c, r = random.choice(cands[:k])
    return c, r

def ai_choose_tower_type():
    """根据场上玩家怪构成选塔（克制 + 性价比）"""
    player_enemies = [e for e in E if e.ok and e.faction == "player"]
    if not player_enemies:
        return "base"
    counts = {}
    for e in player_enemies:
        counts[e.typ] = counts.get(e.typ, 0) + 1
    total = len(player_enemies)
    scores = {}
    for typ in TOWER_ORDER:
        cfg = TOWER_TYPES[typ]
        if cfg.get("income"): continue
        cost = cfg["cost"]
        if ai_gold < cost: continue
        gain = 0.0
        for etyp, cnt in counts.items():
            gain += cfg.get("bonus", {}).get(etyp, 1) * cnt
        gain /= total
        scores[typ] = gain * max(cfg["dm"], 1) / cost
    if not scores:
        return "base"
    return max(scores, key=scores.get)

def ai_choose_spawn_type():
    """根据玩家塔构成选克制怪（有效血量 × 速度 / 成本）"""
    player_towers = [t for t in T if t.faction == "player" and not t.is_gold]
    best = None
    best_score = -1.0
    for typ, cost in SPAWN_COST.items():
        if ai_gold < cost: continue
        hp = ENEMY_TYPES[typ][0]
        sp = ENEMY_TYPES[typ][1]
        if player_towers:
            mult_sum = 0.0
            for t in player_towers:
                mult_sum += TOWER_TYPES[t.typ].get("bonus", {}).get(typ, 1)
            avg_mult = mult_sum / len(player_towers)
        else:
            avg_mult = 1.0
        threat = (hp / max(avg_mult, 0.1)) * (sp / 55.0) / cost
        if typ in ai_recent_spawns:
            threat *= 0.7
        if threat > best_score:
            best_score = threat
            best = typ
    return best

def ai_place_tower(typ=None):
    global ai_gold
    if typ is None:
        typ = ai_choose_tower_type()
    if competitive_tower_limit_reached(typ, "ai"): return False
    cost = TOWER_TYPES[typ]["cost"]
    if ai_gold < cost: return False
    pos = ai_choose_position(typ)
    if not pos: return False
    c, r = pos
    t = Tower(c, r, typ, faction="ai")
    T.append(t)
    tower_map[(c, r)] = t
    ai_gold -= cost
    return True

def ai_spawn_enemy(typ=None):
    """AI 派怪，冷却按怪血量决定"""
    global ai_gold, ai_spawn_cd
    if typ is None:
        typ = ai_choose_spawn_type()
    if not typ: return False
    cost = SPAWN_COST[typ]
    if ai_gold < cost: return False
    ai_gold -= cost
    E.append(make_enemy(typ, faction="enemy", direction=-1))
    hp = ENEMY_TYPES[typ][0]
    ai_spawn_cd = spawn_cooldown_for(hp)
    ai_recent_spawns.append(typ)
    if len(ai_recent_spawns) > 3:
        ai_recent_spawns.pop(0)
    return True

def ai_try_upgrade():
    global ai_gold
    best = None
    best_score = -1.0
    for t in T:
        if t.faction != "ai": continue
        if game_mode in COMPETITIVE_MODES and t.lv >= MAX_COMPETITIVE_TOWER_LEVEL: continue
        cst = tower_upgrade_cost(t)
        if ai_gold < cst: continue
        cov = road_coverage(t.c, t.r, t.rg) if t.rg > 0 else 100
        score = cov / (t.lv + 0.5)
        if score > best_score:
            best_score = score
            best = t
    if best is None: return False
    cst = tower_upgrade_cost(best)
    ai_gold -= cst
    best.invested += cst
    best.lv += 1
    apply_tower_upgrade(best)
    return True

def ai_update(dt):
    global ai_timer
    if over or win or game_mode != "versus": return
    ai_timer -= dt
    if ai_timer > 0: return
    cfg = AI_CONFIG[difficulty_index]
    ai_timer = cfg["interval"] * random.uniform(0.85, 1.15)

    ai_towers = [t for t in T if t.faction == "ai"]
    n_gold = sum(1 for t in ai_towers if t.is_gold)
    n_attack = len(ai_towers) - n_gold
    player_enemies = [e for e in E if e.ok and e.faction == "player"]

    # 1. 紧急防守
    if len(player_enemies) >= 2 and n_attack < MAX_COMPETITIVE_ATTACK_TOWERS:
        typ = ai_choose_tower_type()
        if ai_gold >= TOWER_TYPES[typ]["cost"]:
            if ai_place_tower(typ): return

    # 2. 金币塔
    if (cfg["allow_gold"] and n_gold < min(cfg["max_gold"], MAX_COMPETITIVE_GOLD_TOWERS)
            and n_attack >= 2 and ai_gold >= 150):
        if ai_place_tower("gold"): return

    # 3. 升级
    if ai_towers and random.random() < cfg["upgrade_chance"]:
        if ai_try_upgrade(): return

    # 4. 常规放塔
    if n_attack < MAX_COMPETITIVE_ATTACK_TOWERS and ai_gold >= 50:
        typ = ai_choose_tower_type()
        cost = TOWER_TYPES[typ]["cost"]
        if ai_gold >= cost:
            expensive = [t for t in TOWER_ORDER
                         if not TOWER_TYPES[t].get("income") and TOWER_TYPES[t]["cost"] > ai_gold]
            if expensive and random.random() < cfg["save_chance"] and n_attack >= 3:
                pass
            else:
                if ai_place_tower(typ): return

    # 5. 派怪
    if ai_spawn_cd <= 0 and ai_gold >= 30:
        n_batch = 1
        if ai_lives < lives and ai_gold > 150:
            n_batch = min(cfg["batch_max"], 2)
        elif ai_gold > 300:
            n_batch = cfg["batch_max"]
        for _ in range(n_batch):
            typ = ai_choose_spawn_type()
            if not typ: break
            if not ai_spawn_enemy(typ): break

def player_spawn_enemy(typ, faction="player"):
    """派怪；按怪血量决定冷却。faction="ai" 用于 pvp 模式下 P2 派怪"""
    global gold, ai_gold, player_spawn_cd, ai_spawn_cd
    cost = SPAWN_COST[typ]
    if faction == "ai":
        if ai_spawn_cd > 0: return
        if ai_gold < cost: return
        ai_gold -= cost
        direction = -1
    else:
        if player_spawn_cd > 0: return
        if gold < cost: return
        gold -= cost
        direction = 1
    E.append(make_enemy(typ, faction=faction, direction=direction))
    hp = ENEMY_TYPES[typ][0]
    cd = spawn_cooldown_for(hp)
    if faction == "ai":
        ai_spawn_cd = cd
    else:
        player_spawn_cd = cd
    play(S_BUILD)

def update(dt):
    global gold, lives, ai_gold, ai_lives, wa, wd, st, over, win
    global ai_spawn_cd, player_spawn_cd
    if over or win: return
    # 统一递减派怪冷却（versus 和 pvp 都要）
    ai_spawn_cd = max(0.0, ai_spawn_cd - dt)
    player_spawn_cd = max(0.0, player_spawn_cd - dt)

    if game_mode not in COMPETITIVE_MODES:
        if not wa:
            if game_mode == "endless" or wave < MAXW:
                wd -= dt
                if wd <= 0: start_wave()
        if wa and sq:
            st -= dt
            if st <= 0:
                E.append(make_enemy(sq.pop(0)))
                st = .55 / DIFFICULTIES[difficulty_index]["spawn"]
    elif game_mode == "versus":
        ai_update(dt)

    fight_enemies(dt)

    # 敌人推进 + 到达终点
    for e in E:
        if e.ok:
            e.up(dt)
            if e.done:
                e.ok = False
                if game_mode in COMPETITIVE_MODES:
                    if e.faction == "enemy": lives -= 1
                    else: ai_lives -= 1
                else:
                    lives -= 1
                play(S_LEAK)
                if lives <= 0: over = True; play(S_OVER)
                elif game_mode in COMPETITIVE_MODES and ai_lives <= 0: win = True; play(S_WIN)

    heal_enemies(dt)

    # 处理死亡
    dead = [e for e in E if not e.ok]
    if dead:
        for e in dead:
            if e.done: continue
            if game_mode in COMPETITIVE_MODES:
                if e.killed_by == "player": gold += e.rw
                elif e.killed_by == "ai": ai_gold += e.rw
            else:
                gold += e.rw
        if any(not e.done for e in dead): play(S_COIN)
        E[:] = [e for e in E if e.ok]

    # 塔更新
    for t in T:
        if t.is_gold:
            t.gold_timer -= dt
            if t.gold_timer <= 0:
                gain = t.income * t.lv
                if t.faction == "ai": ai_gold += gain
                else: gold += gain
                t.gold_timer = t.fi
                if t.faction == "player": play(S_COIN)
            continue
        t.cd -= dt
        tg = target(t)
        if tg:
            t.ang = math.atan2(tg.y - t.y, tg.x - t.x)
            if t.cd <= 0:
                B.append(Bullet(t.x, t.y, tg, t.dm, t.special, t.splash_radius,
                                t.typ, t.slowFactor, t.slowDuration, t.faction))
                t.cd = t.fi
                play(S_SHOOT)
    for b in B: b.up(dt)
    B[:] = [b for b in B if b.ok]

    # 波次结束（仅非对抗模式）
    if game_mode not in COMPETITIVE_MODES and wa and not sq and not E:
        wa = False
        gold += WAVE_BONUS
        play(S_COIN)
        if game_mode != "endless" and wave >= MAXW:
            win = True; play(S_WIN)
        else:
            wd = 4.

def try_place(c, r, faction="player"):
    global gold, ai_gold, sel, sel2

    def set_selected(tower):
        global sel, sel2
        if faction == "player":
            sel = tower
        else:
            sel2 = tower

    if (c, r) in road:
        set_selected(None); return
    ex = tower_map.get((c, r))
    if ex:
        if ex.faction != faction:
            set_selected(None); return
        set_selected(ex); return
    if game_mode in COMPETITIVE_MODES:
        if (faction == "player" and c >= COLS // 2) or (faction == "ai" and c < COLS // 2):
            set_selected(None); return
    tower_type = build_type_p2 if game_mode == "pvp" and faction == "ai" else (
        build_type_p1 if game_mode == "pvp" else build_type
    )
    cost = TOWER_TYPES[tower_type]["cost"]
    wallet = ai_gold if faction == "ai" else gold
    if competitive_tower_limit_reached(tower_type, faction):
        set_selected(None); return
    if wallet >= cost:
        t = Tower(c, r, tower_type, faction=faction)
        T.append(t)
        tower_map[(c, r)] = t
        if faction == "ai":
            ai_gold -= cost
        else:
            gold -= cost
        set_selected(None)
        play(S_BUILD)
    else:
        set_selected(None)

# ---------- 绘制 ----------
def draw_menu():
    screen.fill((22, 30, 45))
    pygame.draw.circle(screen, (33, 55, 75), (VW // 2, 140), 190)
    title = render_text(bf, "塔防守卫", (245, 220, 130))
    screen.blit(title, (VW // 2 - title.get_width() // 2, 110))
    version_rect = pygame.Rect(VW - 194, 22, 160, 36)
    pygame.draw.rect(screen, (38, 54, 47), version_rect, border_radius=8)
    pygame.draw.rect(screen, (100, 120, 110), version_rect, 1, border_radius=8)
    version = render_text(sf, VERSION, (212, 223, 214))
    screen.blit(version, version.get_rect(center=version_rect.center))
    sub = render_text(f, "选择难度与模式，准备迎接敌人", (205, 215, 230))
    screen.blit(sub, (VW // 2 - sub.get_width() // 2, 205))
    for i, d in enumerate(DIFFICULTIES):
        btn = DIFF_BTNS[i]
        pygame.draw.rect(screen, (65, 110, 145) if i == difficulty_index else (48, 57, 73), btn, border_radius=8)
        if i == difficulty_index: pygame.draw.rect(screen, (245, 220, 130), btn, 3, border_radius=8)
        label = render_text(f, d["name"], (255, 255, 255))
        screen.blit(label, (btn.centerx - label.get_width() // 2, btn.centery - label.get_height() // 2))
    for mode, text in (("normal", "标准 12 波"), ("endless", "无尽"),
                       ("versus", "对抗 AI"), ("pvp", "双人对抗")):
        btn = MODE_BTNS[mode]
        pygame.draw.rect(screen, (65, 110, 145) if mode == game_mode else (48, 57, 73), btn, border_radius=8)
        label = render_text(f, text, (255, 255, 255))
        screen.blit(label, (btn.centerx - label.get_width() // 2, btn.centery - label.get_height() // 2))

    tip = render_text(sf, "狙击克治疗/装甲 · 速射克蜂群 · 溅射/重炮打密集 · 减速克快怪 · 金币塔自动产金", (180, 190, 170))
    screen.blit(tip, (VW // 2 - tip.get_width() // 2, 475))

    pygame.draw.rect(screen, (68, 155, 95), START_BTN, border_radius=10)
    label = render_text(f, "开始游戏", (255, 255, 255))
    screen.blit(label, (START_BTN.centerx - label.get_width() // 2, START_BTN.centery - label.get_height() // 2))

    for i, text in enumerate([
        "游戏中: 方向键/WASD 移动光标  Enter/空格 建造或选中 · F11 全屏",
        "Command+1-7 选炮塔 · Option+1-4 派怪 · U 升级 · Backspace 拆除所选塔(返还一半)",
        "双人: P1 WASD+Enter/1-7选塔；P2 IJKL+U/Z/X/C/V/B/N/M选塔；底部各自选塔/派怪",
    ]):
        t = render_text(sf, text, (170, 180, 195))
        screen.blit(t, (VW // 2 - t.get_width() // 2, 590 + i * 26))
    announcement_rect = pygame.Rect(170, 656, 940, 44)
    pygame.draw.rect(screen, (26, 40, 34), announcement_rect, border_radius=8)
    pygame.draw.rect(screen, (58, 76, 65), announcement_rect, 1, border_radius=8)
    announcement = render_text(sf, f"公告  {ANNOUNCEMENT}", (215, 226, 217))
    screen.blit(announcement, announcement.get_rect(center=announcement_rect.center))

def draw_game():
    screen.blit(map_background, (0, 0))
    if game_mode in COMPETITIVE_MODES:
        screen.blit(versus_overlay, (0, 0))
        mid_x = (COLS // 2) * CELL
        for y in range(0, VH - HUD, 24):
            pygame.draw.line(screen, (255, 224, 102), (mid_x, y),
                             (mid_x, min(y + 14, VH - HUD)), 3)
        player_label = render_text(sf, "P1 领地" if game_mode == "pvp" else "你的领地", (150, 220, 255))
        ai_label = render_text(sf, "P2 领地" if game_mode == "pvp" else "AI 领地", (255, 160, 160))
        screen.blit(player_label, player_label.get_rect(center=(mid_x // 2, 20)))
        screen.blit(ai_label, ai_label.get_rect(center=((mid_x + VW) // 2, 20)))

    for selected, color in ((sel, (255, 255, 120)), (sel2, (255, 170, 100))):
        if selected and selected.rg > 0:
            screen.blit(range_surf(int(selected.rg), color),
                        (int(selected.x) - int(selected.rg) - 1,
                         int(selected.y) - int(selected.rg) - 1))

    for t in T:
        px, py = int(t.x), int(t.y)
        surf = AI_TOWER_SURFS[t.typ] if t.faction == "ai" else TOWER_SURFS[t.typ]
        screen.blit(surf, surf.get_rect(center=(px, py)))
        if t.is_gold:
            sym = render_text(bf, "$", (92, 66, 0))
            screen.blit(sym, (px - sym.get_width() // 2, py - sym.get_height() // 2 - 3))
            lv = render_text(sf, f"Lv{t.lv}", (92, 66, 0))
            screen.blit(lv, (px - lv.get_width() // 2, py + 12))
        else:
            ex = px + math.cos(t.ang) * 26
            ey = py + math.sin(t.ang) * 26
            pygame.draw.line(screen, (200, 230, 255), (px, py), (ex, ey), 6)
            lv = render_text(sf, str(t.lv), (255, 255, 255))
            screen.blit(lv, (px - lv.get_width() // 2, py - lv.get_height() // 2))
        if t is sel or t is sel2:
            selected_color = (255, 170, 100) if t is sel2 else (255, 255, 120)
            pygame.draw.circle(screen, selected_color, (px, py), 24, 2)

    for e in E:
        ex, ey = int(e.x), int(e.y)
        surf = ENEMY_SURFS[e.typ]
        screen.blit(surf, surf.get_rect(center=(ex, ey)))
        rt = max(0., e.hp / e.mhp)
        bw = e.r * 2
        hp_col = (80, 160, 240) if (game_mode in COMPETITIVE_MODES and e.faction == "player") else (80, 240, 80)
        pygame.draw.rect(screen, (60, 0, 0), (ex - e.r, ey - e.r - 8, bw, 5))
        pygame.draw.rect(screen, hp_col, (ex - e.r, ey - e.r - 8, int(bw * rt), 5))
        if e.in_combat:
            pygame.draw.circle(screen, (255, 210, 74), (ex, ey), e.r + 3, 2)
        if e.slow_t > 0: pygame.draw.circle(screen, (120, 200, 255), (ex, ey), e.r + 4, 2)
        if e.heal_flash > 0: pygame.draw.circle(screen, (80, 220, 130), (ex, ey), 100, 2)

    for b in B:
        surf = BULLET_SURFS[b.special]
        screen.blit(surf, surf.get_rect(center=(int(b.x), int(b.y))))

    def draw_build_cursor(cc, cr, faction, selected):
        tower_type = build_type_p2 if game_mode == "pvp" and faction == "ai" else (
            build_type_p1 if game_mode == "pvp" else build_type
        )
        rc = pygame.Rect(cc * CELL, cr * CELL, CELL, CELL)
        existing = tower_map.get((cc, cr))
        if existing:
            if game_mode in COMPETITIVE_MODES and existing.faction != faction:
                pygame.draw.rect(screen, (255, 80, 80), rc, 4)
            else:
                color = (255, 170, 100) if selected is sel2 else (255, 255, 100)
                pygame.draw.rect(screen, color if existing is selected else (255, 255, 255), rc, 4)
        elif (cc, cr) in road:
            pygame.draw.rect(screen, (255, 80, 80), rc, 4)
        elif game_mode in COMPETITIVE_MODES and (
                (faction == "player" and cc >= COLS // 2)
                or (faction == "ai" and cc < COLS // 2)):
            pygame.draw.rect(screen, (255, 80, 80), rc, 4)
        elif competitive_tower_limit_reached(tower_type, faction):
            pygame.draw.rect(screen, (255, 80, 80), rc, 4)
        else:
            cfg = TOWER_TYPES[tower_type]
            wallet = ai_gold if faction == "ai" else gold
            cl = (0, 255, 120) if wallet >= cfg["cost"] else (255, 80, 80)
            pygame.draw.rect(screen, cl, rc, 4)
            if cfg["rg"] > 0:
                screen.blit(range_surf(cfg["rg"], cl),
                            (cc * CELL + CELL // 2 - cfg["rg"] - 1,
                             cr * CELL + CELL // 2 - cfg["rg"] - 1))

    if not over and not win and not paused:
        draw_build_cursor(cursor_c, cursor_r, "player", sel)
        if game_mode == "pvp":
            draw_build_cursor(cursor2_c, cursor2_r, "ai", sel2)
    pygame.draw.rect(screen, (30, 30, 42), (0, VH - HUD, VW, HUD))
    pygame.draw.line(screen, (80, 80, 100), (0, VH - HUD), (VW, VH - HUD), 2)
    if game_mode == "pvp":
        pygame.draw.line(screen, (80, 80, 100), (VW // 2, VH - HUD + 50), (VW // 2, VH), 2)
    y_info = VH - HUD + 18
    if game_mode in COMPETITIVE_MODES:
        screen.blit(tdyn(f, f"P1 金币: {gold}", (255, 220, 80)), (16, y_info))
        screen.blit(tdyn(f, f"P1 生命: {lives}", (255, 120, 120)), (180, y_info))
        screen.blit(tdyn(f, f"{'P2' if game_mode == 'pvp' else 'AI'} 金币: {ai_gold}", (255, 180, 80)), (360, y_info))
        screen.blit(tdyn(f, f"{'P2' if game_mode == 'pvp' else 'AI'} 生命: {ai_lives}", (255, 100, 100)), (560, y_info))
        screen.blit(HUD_LABEL[(difficulty_index, game_mode)], (780, y_info + 4))
        p1_count = sum(t.faction == "player" and not t.is_gold for t in T)
        screen.blit(tdyn(sf, f"炮塔 {p1_count}/{MAX_COMPETITIVE_ATTACK_TOWERS}", (200, 200, 200)), (930, y_info + 4))
        # 派怪冷却指示
        cd_left = player_spawn_cd if game_mode == "pvp" else player_spawn_cd
        cd_text = f"冷却 {cd_left:.1f}s" if cd_left > 0.05 else "可派怪"
        cd_color = (255, 140, 140) if cd_left > 0.05 else (140, 255, 160)
        screen.blit(tdyn(sf, cd_text, cd_color), (1050, y_info + 4))
        # 剩余敌人位置挪到下方，避免和冷却重叠
        screen.blit(tdyn(sf, f"剩余敌人: {len(E) + len(sq)}", (200, 200, 200)), (1160, y_info + 4))

        spawn_groups = [
            (COMPACT_SPAWN_BTNS_P1, "player", "P1"),
            (COMPACT_SPAWN_BTNS_P2, "ai", "P2"),
        ] if game_mode == "pvp" else [(COMPACT_SPAWN_BTNS_P1, "player", "派怪")]
        for buttons_group, faction, label in spawn_groups:
            if game_mode == "pvp":
                header = render_text(sf, label, (180, 195, 210))
                screen.blit(header, (buttons_group[0].x, VH - 55))
            for i, typ in enumerate(SPAWN_ORDER):
                btn = buttons_group[i]
                wallet = ai_gold if faction == "ai" else gold
                cd = ai_spawn_cd if faction == "ai" else player_spawn_cd
                on_cd = cd > 0.05
                color = (80, 80, 140) if (wallet >= SPAWN_COST[typ] and not on_cd) else (50, 50, 60)
                pygame.draw.rect(screen, color, btn, border_radius=5)
                name = f"{label} {SPAWN_NAME[typ]} {SPAWN_COST[typ]}" if game_mode == "pvp" else f"{SPAWN_NAME[typ]} {SPAWN_COST[typ]}"
                if on_cd:
                    name = f"{label} {SPAWN_NAME[typ]} CD{cd:.1f}" if game_mode == "pvp" else f"{SPAWN_NAME[typ]} CD{cd:.1f}"
                txt = render_text(sf, name, (255, 255, 255) if not on_cd else (170, 170, 170))
                screen.blit(txt, txt.get_rect(center=btn.center))
    else:
        wave_label = f"{wave}/∞" if game_mode == "endless" else f"{wave}/{MAXW}"
        screen.blit(tdyn(f, f"波次: {wave_label}", (180, 200, 255)), (320, y_info))
        screen.blit(HUD_LABEL[(difficulty_index, game_mode)], (540, y_info + 4))
        if not wa and not over and not win and (game_mode == "endless" or wave < MAXW):
            screen.blit(tdyn(sf, f"下一波 {max(0, wd):.1f}s (N)", (200, 200, 200)), (540, y_info + 25))
        screen.blit(tdyn(sf, f"剩余敌人: {len(E) + len(sq)}", (200, 200, 200)), (1080, y_info))

    if game_mode != "pvp":
        for i, typ in enumerate(TOWER_ORDER):
            btn = COMPACT_BUILD_BTNS[i] if game_mode in COMPETITIVE_MODES else BUILD_BTNS[i]
            selected = typ == build_type
            cl = TOWER_TYPES[typ]["color"] if selected else (60, 60, 80)
            pygame.draw.rect(screen, cl, btn, border_radius=6)
            if selected: pygame.draw.rect(screen, (255, 255, 255), btn, 2, border_radius=6)
            txt = BUILD_TXT[typ]
            screen.blit(txt, (btn.centerx - txt.get_width() // 2, btn.centery - txt.get_height() // 2))

    if game_mode == "pvp":
        for label, buttons, selected_type, accent, idle in (
            ("P1", PVP_BUILD_BTNS_P1, build_type_p1, (100, 190, 255), (42, 55, 75)),
            ("P2", PVP_BUILD_BTNS_P2, build_type_p2, (255, 170, 100), (75, 48, 48)),
        ):
            header = render_text(pvp_sf, label, accent)
            screen.blit(header, header.get_rect(midleft=(8 if label == "P1" else 648,
                                                         buttons[0].centery)))
            for typ, btn in zip(TOWER_ORDER, buttons):
                selected = typ == selected_type
                color = TOWER_TYPES[typ]["color"] if selected else idle
                pygame.draw.rect(screen, color, btn, border_radius=5)
                pygame.draw.rect(screen, accent, btn, 2 if selected else 1, border_radius=5)
                txt = PVP_BUILD_TXT[typ]
                screen.blit(txt, txt.get_rect(center=btn.center))

    def draw_upgrade(t, button, demolish_button, wallet, info_x):
        if t.is_gold:
            info = f"Lv{t.lv} 产能:{t.income * t.lv}/{t.fi:.2f}s"
            color = (255, 230, 130)
        else:
            info = f"Lv{t.lv} 射程:{int(t.rg)} 伤害:{t.dm} 间隔:{t.fi:.2f}s"
            color = (200, 255, 200)
        screen.blit(tdyn(sf, info, color), (info_x, y_info + 15))
        cst = tower_upgrade_cost(t)
        maxed = game_mode in COMPETITIVE_MODES and t.lv >= MAX_COMPETITIVE_TOWER_LEVEL
        cl = (80, 200, 100) if wallet >= cst and not maxed else (120, 120, 120)
        pygame.draw.rect(screen, cl, button, border_radius=6)
        font = pvp_sf if game_mode == "pvp" else sf
        txt = tdyn(font, "满级" if maxed else f"升级 {cst}", (255, 255, 255))
        screen.blit(txt, txt.get_rect(center=button.center))
        refund = int(t.invested * DEMOLISH_REFUND_RATIO)
        pygame.draw.rect(screen, (150, 75, 55), demolish_button, border_radius=6)
        demolish_text = tdyn(font, f"拆除 +{refund}", (255, 255, 255))
        screen.blit(demolish_text, demolish_text.get_rect(center=demolish_button.center))

    if game_mode == "pvp":
        if sel: draw_upgrade(sel, PVP_UP_BTN_P1, PVP_DEMOLISH_BTN_P1, gold, 12)
        if sel2: draw_upgrade(sel2, PVP_UP_BTN_P2, PVP_DEMOLISH_BTN_P2, ai_gold, 660)
    elif sel:
        button = UP_BTN_P1 if game_mode == "versus" else UP_BTN
        demolish_button = DEMOLISH_BTN_VS if game_mode == "versus" else DEMOLISH_BTN
        info_x = 800 if game_mode == "versus" else 660
        draw_upgrade(sel, button, demolish_button, gold, info_x)

    if over or win:
        screen.blit(overlay, (0, 0))
        txt = render_text(bf, "游戏结束" if over else "胜利！", (255, 80, 80) if over else (100, 255, 120))
        screen.blit(txt, (VW // 2 - txt.get_width() // 2, VH // 2 - 90))
        tip = render_text(f, "按 R 重新开始，按 M 返回菜单", (255, 255, 255))
        screen.blit(tip, (VW // 2 - tip.get_width() // 2, VH // 2 - 20))
        pygame.draw.rect(screen, (68, 155, 95), RESTART_BTN, border_radius=8)
        label = render_text(f, "再来一局", (255, 255, 255))
        screen.blit(label, (RESTART_BTN.centerx - label.get_width() // 2, RESTART_BTN.centery - label.get_height() // 2))
        pygame.draw.rect(screen, (65, 110, 145), MENU_BTN, border_radius=8)
        label = render_text(f, "返回开始菜单", (255, 255, 255))
        screen.blit(label, (MENU_BTN.centerx - label.get_width() // 2, MENU_BTN.centery - label.get_height() // 2))

    if paused and not over and not win:
        screen.blit(overlay, (0, 0))
        txt = render_text(bf, "已暂停", (255, 255, 180))
        screen.blit(txt, (VW // 2 - txt.get_width() // 2, VH // 2 - 90))
        tip = render_text(f, "按 P 继续", (220, 220, 220))
        screen.blit(tip, (VW // 2 - tip.get_width() // 2, VH // 2 - 20))
        pygame.draw.rect(screen, (65, 110, 145), PAUSE_MENU_BTN, border_radius=8)
        label = render_text(f, "返回开始菜单", (255, 255, 255))
        screen.blit(label, (PAUSE_MENU_BTN.centerx - label.get_width() // 2, PAUSE_MENU_BTN.centery - label.get_height() // 2))

def draw():
    if not game_started: draw_menu()
    else: draw_game()

# ---------- 地图背景 ----------
def rebuild_map_background():
    """重新生成地图背景（reset 时调用）"""
    global map_background
    map_background = pygame.Surface((VW, VH - HUD))
    map_background.fill((36, 72, 36))
    for cx, cy in road:
        if 0 <= cx < COLS and 0 <= cy < ROWS:
            r = pygame.Rect(cx * CELL, cy * CELL, CELL, CELL)
            pygame.draw.rect(map_background, (110, 110, 120), r)
            pygame.draw.rect(map_background, (88, 88, 98), r, 1)
    for c in range(0, VW + 1, CELL):
        pygame.draw.line(map_background, (48, 88, 48), (c, 0), (c, VH - HUD))
    for r in range(0, VH - HUD + 1, CELL):
        pygame.draw.line(map_background, (48, 88, 48), (0, r), (VW, r))

map_background = pygame.Surface((VW, VH - HUD))
map_background.fill((36, 72, 36))
rebuild_map_background()
versus_overlay = pygame.Surface((VW, VH - HUD), pygame.SRCALPHA)
pygame.draw.rect(versus_overlay, (80, 200, 255, 20), (0, 0, COLS // 2 * CELL, VH - HUD))
pygame.draw.rect(versus_overlay, (255, 80, 80, 20),
                 (COLS // 2 * CELL, 0, VW - COLS // 2 * CELL, VH - HUD))
overlay = pygame.Surface((VW, VH), pygame.SRCALPHA)
overlay.fill((0, 0, 0, 160))

# ---------- 主循环 ----------
run = True
while run:
    dt = min(clock.tick(60) / 1000., .05)
    for ev in pygame.event.get():
        if ev.type == pygame.QUIT: run = False
        elif ev.type == pygame.VIDEORESIZE and not fullscreen:
            window_size = (max(640, ev.w), max(360, ev.h))
            window = pygame.display.set_mode(window_size, pygame.RESIZABLE)
        elif ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_F11: toggle_fullscreen()
            elif ev.key == pygame.K_ESCAPE: run = False
            elif not game_started:
                if ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    difficulty_index = (difficulty_index + (1 if ev.key == pygame.K_RIGHT else -1)) % len(DIFFICULTIES)
                elif ev.key == pygame.K_e:
                    modes = ("normal", "endless", "versus", "pvp")
                    game_mode = modes[(modes.index(game_mode) + 1) % len(modes)]
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    start_game()
            elif ev.key == pygame.K_r: start_game()
            elif ev.key == pygame.K_m and (game_mode != "pvp" or ev.mod & pygame.KMOD_SHIFT):
                game_started = False
                pygame.mouse.set_visible(True)
                reset()
            elif ev.key == pygame.K_p and not over and not win:
                paused = not paused
            elif paused or over or win:
                pass
            elif ev.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
                try_demolish(sel or sel2)
            elif ev.key in NUMBER_KEYS and ev.mod & pygame.KMOD_META and game_mode != "pvp":
                build_type = TOWER_ORDER[NUMBER_KEYS[ev.key]]
                sel = None; sel2 = None
            elif (ev.key in SPAWN_NUMBER_KEYS and ev.mod & pygame.KMOD_ALT
                  and game_mode in COMPETITIVE_MODES):
                player_spawn_enemy(SPAWN_ORDER[SPAWN_NUMBER_KEYS[ev.key]])
            elif game_mode == "pvp":
                if ev.key in NUMBER_KEYS:
                    build_type_p1 = TOWER_ORDER[NUMBER_KEYS[ev.key]]
                    sel = None
                elif ev.key in P2_TOWER_KEYS:
                    build_type_p2 = TOWER_ORDER[P2_TOWER_KEYS[ev.key]]
                    sel2 = None
                elif ev.key == pygame.K_w: cursor_r = max(0, cursor_r - 1)
                elif ev.key == pygame.K_s: cursor_r = min(ROWS - 1, cursor_r + 1)
                elif ev.key == pygame.K_a: cursor_c = max(0, cursor_c - 1)
                elif ev.key == pygame.K_d: cursor_c = min(COLS // 2 - 1, cursor_c + 1)
                elif ev.key == pygame.K_i: cursor2_r = max(0, cursor2_r - 1)
                elif ev.key == pygame.K_k: cursor2_r = min(ROWS - 1, cursor2_r + 1)
                elif ev.key == pygame.K_j: cursor2_c = max(COLS // 2, cursor2_c - 1)
                elif ev.key == pygame.K_l: cursor2_c = min(COLS - 1, cursor2_c + 1)
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    try_place(cursor_c, cursor_r, "player")
                elif ev.key == pygame.K_u:
                    try_place(cursor2_c, cursor2_r, "ai")
                elif ev.key == pygame.K_g:
                    build_type_p1 = "gold"
                    sel = None
            else:
                if ev.key in (pygame.K_UP, pygame.K_w): cursor_r = max(0, cursor_r - 1)
                elif ev.key in (pygame.K_DOWN, pygame.K_s): cursor_r = min(ROWS - 1, cursor_r + 1)
                elif ev.key in (pygame.K_LEFT, pygame.K_a): cursor_c = max(0, cursor_c - 1)
                elif ev.key in (pygame.K_RIGHT, pygame.K_d): cursor_c = min(COLS - 1, cursor_c + 1)
                elif ev.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
                    try_place(cursor_c, cursor_r)
                elif ev.key == pygame.K_u and sel:
                    try_upgrade(sel)
                elif ev.key == pygame.K_x:
                    sel = None
                elif ev.key == pygame.K_g:
                    build_type = "gold"; sel = None
                elif ev.key == pygame.K_n and not wa and (game_mode == "endless" or wave < MAXW):
                    wd = 0.
        elif ev.type == pygame.MOUSEMOTION:
            if game_started and game_mode != "pvp" and not paused and not over and not win:
                mx, my = window_to_game(ev.pos)
                if 0 <= mx < VW and 0 <= my < VH - HUD:
                    cursor_c, cursor_r = mx // CELL, my // CELL
        elif ev.type == pygame.MOUSEBUTTONDOWN:
            mx, my = window_to_game(ev.pos)
            if not game_started:
                if ev.button == 1:
                    for i in range(len(DIFFICULTIES)):
                        if DIFF_BTNS[i].collidepoint(mx, my): difficulty_index = i
                    for m, btn in MODE_BTNS.items():
                        if btn.collidepoint(mx, my): game_mode = m
                    if START_BTN.collidepoint(mx, my): start_game()
                continue
            if paused:
                if ev.button == 1 and PAUSE_MENU_BTN.collidepoint(mx, my):
                    game_started = False
                    pygame.mouse.set_visible(True)
                    reset()
                continue
            if (over or win) and ev.button == 1:
                if RESTART_BTN.collidepoint(mx, my): start_game(); continue
                if MENU_BTN.collidepoint(mx, my):
                    game_started = False
                    pygame.mouse.set_visible(True)
                    reset(); continue
            if ev.button == 1:
                if my >= VH - HUD:
                    if game_mode in COMPETITIVE_MODES and my >= VH - 40:
                        if game_mode == "pvp":
                            for faction, spawn_buttons in (("player", COMPACT_SPAWN_BTNS_P1),
                                                           ("ai", COMPACT_SPAWN_BTNS_P2)):
                                for i, typ in enumerate(SPAWN_ORDER):
                                    if spawn_buttons[i].collidepoint(mx, my):
                                        player_spawn_enemy(typ, faction); break
                        else:
                            for i, typ in enumerate(SPAWN_ORDER):
                                if COMPACT_SPAWN_BTNS_P1[i].collidepoint(mx, my):
                                    player_spawn_enemy(typ); break
                    elif game_mode == "pvp":
                        for faction, button_group in (
                            ("player", PVP_BUILD_BTNS_P1),
                            ("ai", PVP_BUILD_BTNS_P2),
                        ):
                            for typ, btn in zip(TOWER_ORDER, button_group):
                                if btn.collidepoint(mx, my):
                                    if faction == "player":
                                        build_type_p1 = typ
                                        sel = None
                                    else:
                                        build_type_p2 = typ
                                        sel2 = None
                                    break
                            else:
                                continue
                            break
                    else:
                        hit = False
                        for i, typ in enumerate(TOWER_ORDER):
                            build_buttons = COMPACT_BUILD_BTNS if game_mode in COMPETITIVE_MODES else BUILD_BTNS
                            if build_buttons[i].collidepoint(mx, my):
                                build_type = typ
                                sel = None; hit = True; break
                        if game_mode == "pvp" and sel and PVP_UP_BTN_P1.collidepoint(mx, my):
                            try_upgrade(sel); hit = True
                        if game_mode == "pvp" and sel2 and PVP_UP_BTN_P2.collidepoint(mx, my):
                            try_upgrade(sel2); hit = True
                        if game_mode == "pvp" and sel and PVP_DEMOLISH_BTN_P1.collidepoint(mx, my):
                            try_demolish(sel); hit = True
                        if game_mode == "pvp" and sel2 and PVP_DEMOLISH_BTN_P2.collidepoint(mx, my):
                            try_demolish(sel2); hit = True
                        if game_mode != "pvp" and sel:
                            upgrade_button = UP_BTN_P1 if game_mode == "versus" else UP_BTN
                            demolish_button = DEMOLISH_BTN_VS if game_mode == "versus" else DEMOLISH_BTN
                            if not hit and upgrade_button.collidepoint(mx, my):
                                try_upgrade(sel); hit = True
                            if not hit and demolish_button.collidepoint(mx, my):
                                try_demolish(sel); hit = True
                elif 0 <= mx < VW and 0 <= my < VH - HUD:
                    c, r = mx // CELL, my // CELL
                    if 0 <= c < COLS and 0 <= r < ROWS:
                        if game_mode == "pvp" and c >= COLS // 2:
                            cursor2_c, cursor2_r = c, r
                            try_place(c, r, "ai")
                        else:
                            cursor_c, cursor_r = c, r
                            try_place(c, r)
            elif ev.button == 3: sel = None
    sync_mouse_capture()
    if game_started and not over and not win and not paused: update(dt)
    draw()
    width, height = window.get_size()
    scale = min(width / VW, height / VH)
    render_size = (int(VW * scale), int(VH * scale))
    render_pos = ((width - render_size[0]) // 2, (height - render_size[1]) // 2)
    window.fill((0, 0, 0))
    window.blit(pygame.transform.scale(screen, render_size), render_pos)
    pygame.display.flip()
pygame.event.set_grab(False)
pygame.mouse.set_visible(True)
pygame.quit(); sys.exit()