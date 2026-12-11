from dataclasses import dataclass, field
from enum import StrEnum
from random import Random

from pygame import Vector2

from game.combat import CombatState, add_feedback, apply_god_contact, step_combat
from game.course_attacks import CoursePattern, active_tile
from game import config as cfg
from game.config import ARENA_HEIGHT, ARENA_WIDTH, BossKind
from game.entities import ArmorPiece, Boss, EnemyDefeat, FeedbackKind, Player
from game.progression import ProgressionState, apply_upgrade, drop_god_reward, grant_boss_piece
from game.progression import step_god_pickup, step_progression, step_upgrade_choice, step_vaquita


class Outcome(StrEnum):
    PASSED = "APROBADO"
    EXPELLED = "EXPULSADO"


BOSS_ENTRANCES = ((180, 155), (1100, 155), (185, 585), (1095, 585))


def clamp_player_position(position: Vector2, radius: int) -> None:
    position.x = max(cfg.PLAYFIELD_LEFT + radius, min(position.x, cfg.PLAYFIELD_RIGHT - radius))
    position.y = max(cfg.PLAYFIELD_TOP + radius, min(position.y, cfg.PLAYFIELD_BOTTOM - radius))


@dataclass
class World:
    player: Player = field(default_factory=Player)
    combat: CombatState = field(default_factory=CombatState)
    rng: Random = field(default_factory=Random)
    progression: ProgressionState = field(default_factory=ProgressionState)
    elapsed_time: float = 0.0
    upgrade_choice: int | None = field(default=None, init=False)
    progression_rng: Random = field(init=False, repr=False)
    spawned_bosses: set[BossKind] = field(default_factory=set)
    final_defeated: bool = False
    last_reward: ArmorPiece | None = None
    reward_remaining: float = 0.0
    final_burst_position: Vector2 | None = None
    final_burst_remaining: float = 0.0
    transformation_remaining: float = 0.0
    next_boss_earliest: float = 0.0

    def __post_init__(self) -> None:
        # La progresión es reproducible sin consumir números del RNG de combate.
        self.progression_rng = Random()
        self.progression_rng.setstate(self.rng.getstate())
        if self.progression.god_random_time is None:
            god_rng = Random()
            god_rng.setstate(self.rng.getstate())
            self.progression.god_random_time = god_rng.uniform(*cfg.GOD_RANDOM_DROP_WINDOW)

    @classmethod
    def for_encounter(cls, boss: BossKind) -> "World":
        elapsed = cfg.BOSS_SCHEDULE[boss]
        world = cls(elapsed_time=elapsed)
        world.combat.elapsed = elapsed
        world.combat.spawn_cooldown = 0
        upgrade = cfg.Upgrade
        loadout = {
            BossKind.TU1: (upgrade.RUN_TO_EXAM, upgrade.NOTES),
            BossKind.TU2: (upgrade.ATTACK_SPEED, upgrade.QUESTION_BANK, upgrade.BACKPACK),
            BossKind.TU3: (upgrade.RUN_TO_EXAM, upgrade.CALCULATOR, upgrade.NOTES),
            BossKind.FINAL: (upgrade.QUESTION_BANK, upgrade.ATTACK_SPEED, upgrade.RUN_TO_EXAM),
        }
        for stage, choices in loadout.items():
            for choice in choices:
                world.progression.xp_collected += world.progression.xp_needed
                apply_upgrade(world.player, choice)
                world.progression.level += 1
            if stage == boss:
                break
            grant_boss_piece(world.player, stage)
            world.spawned_bosses.add(stage)
        world.player.hp = world.player.max_hp
        world.progression.god_random_spawned = elapsed >= world.progression.god_random_time
        world.progression.god_reward_spawned = BossKind.TU2 in world.spawned_bosses
        world.spawn_due_bosses()
        return world

    @property
    def phase(self) -> int:
        return len(self.player.pieces)

    @property
    def outcome(self) -> Outcome | None:
        if self.player.hp <= 0:
            return Outcome.EXPELLED
        if self.final_defeated and self.player.tiger_form:
            return Outcome.PASSED
        return None

    @property
    def victory_banner_visible(self) -> bool:
        return self.outcome == Outcome.PASSED and self.final_burst_remaining == 0

    def step(self, movement: Vector2, dt: float) -> list[EnemyDefeat]:
        choice = self.upgrade_choice
        self.upgrade_choice = None
        # El estallido sigue avanzando aunque la victoria ya haya detenido el combate.
        if self.final_burst_remaining > 0:
            self.final_burst_remaining = max(0.0, self.final_burst_remaining - dt)
            if self.final_burst_remaining <= 1e-9:
                self.final_burst_remaining = 0.0
                self.final_burst_position = None
        if self.outcome is not None:
            return []
        if self.transformation_remaining > 0:
            self.transformation_remaining = max(0.0, self.transformation_remaining - dt)
            return []
        self.elapsed_time += dt
        player = self.player
        player.god_travel.update(0, 0)

        boosted_time = min(dt, player.god_remaining)
        boosted_distance = player.movement_speed * boosted_time
        displacement = boosted_distance + player.speed * (dt - boosted_time)
        player.god_remaining = max(0.0, player.god_remaining - dt)
        if player.god_remaining <= 1e-9:
            player.god_remaining = 0.0
            player.god_origin = None
        if self.progression.upgrade_pending:
            hp_before = player.hp
            step_upgrade_choice(self.progression, player, dt, choice)
            add_feedback(self.combat, player.position, player.hp - hp_before, FeedbackKind.HEAL)
            return []

        if movement.length_squared() > 1:
            movement = movement.normalize()

        start = player.position.copy() if boosted_time > 0 else None
        keep_facing = abs(movement.x) == abs(movement.y) and player.facing.dot(movement) > 0
        if movement and not keep_facing:
            if abs(movement.x) >= abs(movement.y):
                player.facing.update(1 if movement.x > 0 else -1, 0)
            else:
                player.facing.update(0, 1 if movement.y > 0 else -1)
        attack = self.combat.course_attack
        if (attack and attack.pattern == CoursePattern.MASK and boosted_time == 0
                and any(tile.group == 2 and active_tile(attack, tile) and tile.rect.collidepoint(player.position)
                        for tile in attack.tiles)):
            displacement *= 0.82
        player.position += movement * displacement
        clamp_player_position(player.position, player.radius)
        god_activated = step_god_pickup(self.progression, player, self.elapsed_time)
        self.reward_remaining = max(0.0, self.reward_remaining - dt)
        self.spawn_due_bosses()
        if start is not None:
            boosted_end = player.position if boosted_time == dt else start + movement * boosted_distance
            clamp_player_position(boosted_end, player.radius)
            player.god_travel.update(boosted_end - start)
            apply_god_contact(self.combat, player, start, boosted_end, boosted_time)
        if god_activated:
            apply_god_contact(self.combat, player, player.position, player.position, dt)
        defeats = step_combat(self.combat, player, dt, self.rng)
        if player.hp <= 0:
            return defeats

        hp_before = player.hp
        for boss in self.combat.boss_defeats:
            self.next_boss_earliest = max(self.next_boss_earliest, self.elapsed_time + cfg.BOSS_MIN_GAP)
            if boss == BossKind.FINAL:
                self.final_defeated = True
                if self.combat.final_defeat_position is not None:
                    self.final_burst_position = self.combat.final_defeat_position.copy()
                    self.final_burst_remaining = cfg.FINAL_DEFEAT_ANIMATION_TIME
            piece = grant_boss_piece(player, boss)
            if piece is not None:
                player.hp = min(player.max_hp, player.hp + cfg.MINIBOSS_HEAL)
                if boss == BossKind.TU3 and player.tiger_form:
                    self.transformation_remaining = cfg.TIGER_TRANSFORMATION_TIME
                self.last_reward = piece
                self.reward_remaining = cfg.REWARD_DISPLAY_TIME
                if boss == BossKind.TU2 and self.combat.tu2_defeat_position is not None:
                    drop_god_reward(self.progression, player, self.combat.tu2_defeat_position)

        if not self.final_defeated:
            step_vaquita(self.progression, player, dt, self.progression_rng, self.phase, self.combat)
        step_progression(self.progression, player, defeats, dt, self.progression_rng)
        add_feedback(self.combat, player.position, player.hp - hp_before, FeedbackKind.HEAL)
        return defeats

    def spawn_due_bosses(self) -> None:
        if any(isinstance(enemy, Boss) for enemy in self.combat.enemies):
            return
        elapsed = self.elapsed_time
        for phase, ((kind, spawn_time), entrance) in enumerate(zip(cfg.BOSS_SCHEDULE.items(), BOSS_ENTRANCES, strict=True)):
            due_time = max(spawn_time, self.next_boss_earliest)
            if phase != self.phase or elapsed + 1e-9 < due_time or kind in self.spawned_bosses:
                continue
            position = Vector2(entrance)
            if self.player.position.distance_squared_to(position) < cfg.SPAWN_MIN_DISTANCE**2:
                position = Vector2(max(BOSS_ENTRANCES, key=self.player.position.distance_squared_to))
            timer = cfg.TU1_BEAM_FIRST_DELAY if kind == BossKind.TU1 else cfg.BOSS_WARMUP + 0.6
            self.combat.enemies.append(Boss(kind, position, timer=timer, spawned_at=self.combat.elapsed))
            self.spawned_bosses.add(kind)
            return
