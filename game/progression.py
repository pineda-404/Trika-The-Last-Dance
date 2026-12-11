from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, auto
from random import Random
from math import pi, sin

from game.course_attacks import course_damage

from pygame import Vector2

from game import config as cfg
from game.config import BossKind, Upgrade
from game.entities import ArmorPiece, EnemyDefeat, Player


class TokenBrand(Enum):
    CHATGPT = auto()
    CLAUDE = auto()
    GEMINI = auto()


@dataclass
class ExperienceToken:
    position: Vector2
    xp: int
    brand: TokenBrand
    attracted: bool = False


@dataclass
class HealingCoffee:
    position: Vector2
    remaining: float = cfg.COFFEE_LIFETIME


@dataclass
class VaquitaPickup:
    position: Vector2
    start: Vector2
    end: Vector2
    bend: float
    remaining: float = cfg.VAQUITA_LIFETIME


@dataclass
class GodPickup:
    position: Vector2
    expires_at: float | None = None
    guaranteed: bool = False


@dataclass
class ProgressionState:
    level: int = 1
    xp: float = 0.0
    tokens: list[ExperienceToken] = field(default_factory=list)
    coffees: list[HealingCoffee] = field(default_factory=list)
    upgrades: tuple[Upgrade, ...] = ()
    choice_remaining: float = 0.0
    offer_cooldown: float = 0.0
    xp_collected: float = 0.0
    god_pickups: list[GodPickup] = field(default_factory=list)
    god_random_time: float | None = None
    god_random_spawned: bool = False
    god_reward_spawned: bool = False
    god_activations: int = 0
    vaquita: VaquitaPickup | None = None
    vaquita_stages: set[int] = field(default_factory=set)
    vaquita_last_at: float = float("-inf")
    vaquita_collected: int = 0

    @property
    def xp_needed(self) -> int:
        levels = self.level - 1
        return cfg.LEVEL_XP_BASE + cfg.LEVEL_XP_STEP * levels + cfg.LEVEL_XP_CURVATURE * levels * (levels - 1) // 2

    @property
    def upgrade_pending(self) -> bool:
        return bool(self.upgrades)


TOKEN_BRANDS = tuple(TokenBrand)
UPGRADES = tuple(Upgrade)

BOSS_PIECES = {BossKind.TU1: ArmorPiece.HELMET, BossKind.TU2: ArmorPiece.CHEST, BossKind.TU3: ArmorPiece.BOOTS}


def grant_boss_piece(player: Player, boss: BossKind) -> ArmorPiece | None:
    piece = BOSS_PIECES.get(boss)
    if piece is None or piece in player.pieces:
        return None
    player.pieces.add(piece)
    if piece == ArmorPiece.HELMET:
        player.damage_multiplier += cfg.HELMET_DAMAGE_MULTIPLIER - 1
    elif piece == ArmorPiece.BOOTS:
        player.speed += cfg.PLAYER_SPEED * (cfg.BOOTS_SPEED_MULTIPLIER - 1)
    return piece


def nearby_god_position(player: Player, distance: float) -> Vector2:
    center = Vector2((cfg.PLAYFIELD_LEFT + cfg.PLAYFIELD_RIGHT) / 2, (cfg.PLAYFIELD_TOP + cfg.PLAYFIELD_BOTTOM) / 2)
    direction = center - player.position or Vector2(1, 0)
    return player.position + direction.normalize() * distance


def drop_god_reward(state: ProgressionState, player: Player, position: Vector2) -> None:
    if state.god_reward_spawned:
        return
    clearance = cfg.GOD_PICKUP_RADIUS + player.radius
    if player.position.distance_squared_to(position) <= clearance**2:
        position = nearby_god_position(player, clearance)
    state.god_pickups.append(GodPickup(position.copy(), guaranteed=True))
    state.god_reward_spawned = True


def step_god_pickup(state: ProgressionState, player: Player, elapsed: float) -> bool:
    if state.god_pickups:
        state.god_pickups = [pickup for pickup in state.god_pickups
                             if pickup.expires_at is None or elapsed < pickup.expires_at]
    if (not state.god_random_spawned and state.god_random_time is not None
            and elapsed >= state.god_random_time - 1e-9):
        position = nearby_god_position(player, cfg.GOD_DROP_DISTANCE)
        state.god_pickups.append(GodPickup(position, elapsed + cfg.GOD_PICKUP_LIFETIME))
        state.god_random_spawned = True

    if player.god_remaining > 0 or state.god_activations >= 2:
        return False
    for index, pickup in enumerate(state.god_pickups):
        if player.position.distance_squared_to(pickup.position) <= cfg.GOD_PICKUP_RADIUS**2:
            del state.god_pickups[index]
            player.god_remaining = cfg.GOD_DURATION
            player.god_origin = player.position.copy()
            state.god_activations += 1
            return True
    return False


def step_progression(
    state: ProgressionState, player: Player, defeats: Sequence[EnemyDefeat], dt: float, rng: Random
) -> None:
    coffee_chance = cfg.COFFEE_DROP_CHANCE
    if player.hp <= player.max_hp * cfg.COFFEE_LOW_HP_FRACTION:
        coffee_chance = cfg.COFFEE_LOW_HP_DROP_CHANCE
    for defeat in defeats:
        if not defeat.credited_to_player:
            continue
        drop_token(state, defeat, rng.choice(TOKEN_BRANDS))
        if rng.random() < coffee_chance and len(state.coffees) < cfg.COFFEE_LIMIT:
            offset = 24 if defeat.position.x < cfg.ARENA_WIDTH / 2 else -24
            state.coffees.append(HealingCoffee(defeat.position + Vector2(offset, 0)))

    if state.upgrade_pending:
        return

    state.offer_cooldown = max(0.0, state.offer_cooldown - dt)
    pickup_range_squared = player.pickup_radius**2
    xp_multiplier = cfg.GOD_XP_MULTIPLIER if player.god_remaining > 0 else 1
    remaining_tokens = []
    for token in state.tokens:
        offset = player.position - token.position
        distance_squared = offset.length_squared()
        if token.attracted or distance_squared <= pickup_range_squared:
            token.attracted = True
            pull = cfg.TOKEN_PULL_SPEED * dt
            if distance_squared <= (cfg.TOKEN_COLLECT_DISTANCE + pull)**2:
                gain = token.xp * xp_multiplier
                state.xp += gain
                state.xp_collected += gain
                continue
            token.position += offset.normalize() * pull
        remaining_tokens.append(token)
    state.tokens = remaining_tokens

    remaining_coffees = []
    for coffee in state.coffees:
        coffee.remaining -= dt
        if coffee.remaining <= 0:
            continue
        if player.hp < player.max_hp and player.position.distance_squared_to(coffee.position) <= pickup_range_squared:
            player.hp = min(player.max_hp, player.hp + cfg.COFFEE_HEAL)
        else:
            remaining_coffees.append(coffee)
    state.coffees = remaining_coffees

    if state.xp >= state.xp_needed and state.offer_cooldown <= 1e-9:
        state.xp -= state.xp_needed
        state.level += 1
        available = [upgrade for upgrade in UPGRADES if player.upgrade_counts.get(upgrade, 0) < cfg.UPGRADE_LIMITS[upgrade]]
        if available:
            common = [upgrade for upgrade in available if upgrade != Upgrade.QUESTION_BANK]
            show_bank = Upgrade.QUESTION_BANK in available and (
                not common or rng.random() < cfg.QUESTION_BANK_OFFER_CHANCE
            )
            cards = rng.sample(common, min(2 if show_bank else 3, len(common)))
            if show_bank:
                cards.insert(rng.randrange(len(cards) + 1), Upgrade.QUESTION_BANK)
            state.upgrades = tuple(cards)
            state.choice_remaining = cfg.UPGRADE_CHOICE_TIME
            state.offer_cooldown = cfg.UPGRADE_MIN_INTERVAL


def drop_token(state: ProgressionState, defeat: EnemyDefeat, brand: TokenBrand) -> None:
    nearest = min(state.tokens, key=lambda token: token.position.distance_squared_to(defeat.position), default=None)
    if nearest is not None and (len(state.tokens) >= cfg.TOKEN_LIMIT or
                                nearest.position.distance_squared_to(defeat.position) <= cfg.TOKEN_STACK_DISTANCE**2):
        nearest.xp += defeat.xp
    else:
        state.tokens.append(ExperienceToken(defeat.position.copy(), defeat.xp, brand))


def step_upgrade_choice(
    state: ProgressionState, player: Player, elapsed: float, choice: int | None
) -> None:
    if not state.upgrade_pending:
        return

    state.choice_remaining = max(0.0, state.choice_remaining - elapsed)
    if state.choice_remaining <= 1e-9:
        choice = 1
    elif choice is None or not 1 <= choice <= len(state.upgrades):
        return

    apply_upgrade(player, state.upgrades[choice - 1])
    state.upgrades = ()
    state.choice_remaining = 0.0


def apply_upgrade(player: Player, upgrade: Upgrade) -> None:
    count = player.upgrade_counts.get(upgrade, 0)
    limit = cfg.UPGRADE_LIMITS[upgrade]
    if count >= limit:
        return
    player.upgrade_counts[upgrade] = count + 1
    match upgrade:
        case Upgrade.NOTES:
            player.damage_multiplier += cfg.UPGRADE_DAMAGE_INCREASE
        case Upgrade.ATTACK_SPEED:
            player.fire_rate_multiplier += cfg.UPGRADE_FIRE_RATE_INCREASE
        case Upgrade.QUESTION_BANK:
            player.extra_projectiles = min(player.extra_projectiles + cfg.UPGRADE_EXTRA_PROJECTILES, limit)
        case Upgrade.CALCULATOR:
            player.range_multiplier += cfg.UPGRADE_RANGE_INCREASE
        case Upgrade.BACKPACK:
            player.max_hp += cfg.UPGRADE_MAX_HP_INCREASE
            player.hp = min(player.max_hp, player.hp + cfg.UPGRADE_MAX_HP_INCREASE)
        case Upgrade.RUN_TO_EXAM:
            player.speed += cfg.PLAYER_SPEED * cfg.UPGRADE_SPEED_INCREASE

def step_vaquita(state: ProgressionState, player: Player, dt: float, rng: Random, stage: int, combat) -> None:
    dog = state.vaquita
    if dog is not None:
        if player.position.distance_to(dog.position) > cfg.VAQUITA_RADIUS:
            dog.remaining = max(0, dog.remaining - dt)
            progress = 1 - dog.remaining / cfg.VAQUITA_LIFETIME
            dog.position = dog.start.lerp(dog.end, progress)
            dog.position.y += dog.bend * sin(pi * progress)
        if player.position.distance_to(dog.position) <= cfg.VAQUITA_RADIUS:
            player.hp = min(player.max_hp, player.hp + cfg.VAQUITA_HP)
            state.vaquita_collected += 1
            state.vaquita = None
        elif dog.remaining == 0:
            state.vaquita = None
        return

    if (player.hp >= player.max_hp * cfg.VAQUITA_THRESHOLD or stage in state.vaquita_stages
            or len(state.vaquita_stages) >= cfg.VAQUITA_MAX_APPEARANCES
            or combat.elapsed - state.vaquita_last_at < cfg.VAQUITA_COOLDOWN):
        return
    left, right = cfg.PLAYFIELD_LEFT + 22, cfg.PLAYFIELD_RIGHT - 22
    top, bottom = cfg.PLAYFIELD_TOP + 60, cfg.PLAYFIELD_BOTTOM - 60
    for _ in range(48):
        x1, x2 = rng.choice(((left, right), (right, left)))
        y = max(top, min(bottom, player.position.y + rng.uniform(-115, 115)))
        start = Vector2(x1, y)
        if combat.course_attack and course_damage(combat.course_attack, start, 24) > 0:
            continue
        if any(start.distance_to(e.position) < e.stats.radius + 35 for e in combat.enemies):
            continue
        end = Vector2(x2, max(top, min(bottom, y + rng.uniform(-100, 100))))
        state.vaquita = VaquitaPickup(start.copy(), start, end, rng.uniform(-30, 30))
        state.vaquita_stages.add(stage)
        state.vaquita_last_at = combat.elapsed
        return
