from dataclasses import dataclass, field
from enum import Enum, auto

from pygame import Vector2

from game import config as cfg
from game.config import (
    ARENA_HEIGHT,
    ARENA_WIDTH,
    BOSS_STATS,
    BOSS_WARMUP,
    ENEMY_STATS,
    GOD_SPEED_MULTIPLIER,
    BossKind,
    EnemyKind,
    EnemyStats,
    PLAYER_MAX_HP,
    PLAYER_PICKUP_RADIUS,
    PLAYER_RADIUS,
    PLAYER_SPEED,
    PLAYFIELD_BOTTOM,
    PLAYFIELD_LEFT,
    PLAYFIELD_RIGHT,
    PLAYFIELD_TOP,
    Upgrade,
    WeaponKind,
)


class ArmorPiece(Enum):
    HELMET = auto()
    CHEST = auto()
    BOOTS = auto()


@dataclass
class Player:
    position: Vector2 = field(
        default_factory=lambda: Vector2((PLAYFIELD_LEFT + PLAYFIELD_RIGHT) / 2, (PLAYFIELD_TOP + PLAYFIELD_BOTTOM) / 2)
    )
    speed: float = PLAYER_SPEED
    radius: int = PLAYER_RADIUS
    hp: float = PLAYER_MAX_HP
    max_hp: float = PLAYER_MAX_HP
    damage_multiplier: float = 1.0
    fire_rate_multiplier: float = 1.0
    extra_projectiles: int = 0
    range_multiplier: float = 1.0
    pickup_radius: float = PLAYER_PICKUP_RADIUS
    pieces: set[ArmorPiece] = field(default_factory=set)
    upgrade_counts: dict[Upgrade, int] = field(default_factory=dict)
    god_remaining: float = 0.0
    god_origin: Vector2 | None = None
    god_travel: Vector2 = field(default_factory=Vector2)
    weapon_level: int = 1
    facing: Vector2 = field(default_factory=lambda: Vector2(1, 0))

    @property
    def primary_damage_multiplier(self) -> float:
        practice = min(cfg.WEAPON_LEVEL_DAMAGE_CAP, max(0, self.weapon_level - 1) * cfg.WEAPON_LEVEL_DAMAGE_STEP)
        return self.damage_multiplier * (1 + practice)

    @property
    def weapon_fire_rate_multiplier(self) -> float:
        practice = min(cfg.WEAPON_LEVEL_FIRE_RATE_CAP, max(0, self.weapon_level - 1) * cfg.WEAPON_LEVEL_FIRE_RATE_STEP)
        return self.fire_rate_multiplier * (1 + practice)

    @property
    def movement_speed(self) -> float:
        return self.speed * GOD_SPEED_MULTIPLIER if self.god_remaining > 0 else self.speed

    @property
    def tiger_form(self) -> bool:
        return len(self.pieces) == len(ArmorPiece)


@dataclass(frozen=True)
class EnemyDefeat:
    """Datos que combate entrega a progresión al retirar un enemigo."""

    position: Vector2
    xp: int
    credited_to_player: bool


class EnemyPhase(Enum):
    IDLE = auto()
    WARNING = auto()
    DASHING = auto()
    RECOVERING = auto()


@dataclass
class Enemy:
    kind: EnemyKind | BossKind
    position: Vector2
    hp: float = field(init=False)
    max_hp: float = field(init=False)
    health_visible_until: float = field(init=False, default=0.0)
    damage_scale: float = field(init=False, default=1.0)
    attack_interval_scale: float = field(init=False, default=1.0)
    supported_until: float = field(init=False, default=float("-inf"))
    mouse_hit_until: float = field(init=False, default=0.0)
    god_hit_until: float = field(init=False, default=0.0)
    phase: EnemyPhase = EnemyPhase.IDLE
    timer: float = 0.0
    dash_direction: Vector2 = field(default_factory=Vector2)

    def __post_init__(self) -> None:
        self.max_hp = self.stats.hp
        self.hp = self.max_hp

    @property
    def stats(self) -> EnemyStats:
        if isinstance(self.kind, BossKind):
            return BOSS_STATS[self.kind]
        return ENEMY_STATS[self.kind]

    @property
    def damage(self) -> float:
        return self.stats.damage * self.damage_scale


@dataclass
class Boss(Enemy):
    kind: BossKind
    shot_timer: float = BOSS_WARMUP
    next_attack_is_zone: bool = False
    dash_leg: int = 1
    spawned_at: float = 0.0


class RGBChannel(Enum):
    RED = auto()
    GREEN = auto()
    BLUE = auto()


@dataclass
class Projectile:
    position: Vector2
    velocity: Vector2
    damage: float
    radius: int
    remaining_range: float
    hostile: bool = False
    weapon: WeaponKind = WeaponKind.PENCIL
    rgb: RGBChannel | None = None
    source: EnemyKind | BossKind | None = None
    can_pierce_basic: bool = False
    pierced_enemy: Enemy | None = None


@dataclass
class MineGroup:
    labels: tuple[str, ...]
    positions: list[Vector2]
    planted_at: float
    damage: float
    triggered_at: float | None = None
    exploded: int = 0


@dataclass
class DamageZone:
    position: Vector2
    radius: int
    damage: float
    warning_remaining: float
    active_remaining: float


@dataclass
class SpawnWarning:
    kind: EnemyKind
    position: Vector2
    remaining: float


@dataclass
class Explosion:
    position: Vector2
    remaining: float


class FeedbackKind(Enum):
    HEAL = auto()


@dataclass
class FloatingNumber:
    position: Vector2
    amount: float
    kind: FeedbackKind
    remaining: float
