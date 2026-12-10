from dataclasses import dataclass, field
from math import sqrt
from random import Random

from pygame import Rect, Vector2

from game import config as cfg
from game.config import BossKind, EnemyKind, Upgrade, WeaponKind
from game.entities import ArmorPiece, Boss, DamageZone, Enemy, EnemyDefeat, EnemyPhase, Explosion
from game.entities import FeedbackKind, FloatingNumber, MineGroup, Player, Projectile, SpawnWarning
from game.final_boss import AttackPhase, FinalAttack, FinalPattern, clear_rgb_projectiles, distance_to_segment_squared
from game.course_attacks import MINI_COURSE, CourseAttack, CoursePattern, begin_course, course_damage, swept_fourier_damage
from game.final_boss import begin_warning, NetworkVariant, step_final_attack, touches_cell


@dataclass
class DirectionalBeam:
    start: Vector2
    end: Vector2
    warning_remaining: float
    active_remaining: float
    damage: float


@dataclass
class PixelScan:
    rows: tuple[tuple[Rect, ...], ...]
    damage: float
    warning_remaining: float
    active_remaining: float
    row: int = 0

    @property
    def cells(self) -> tuple[Rect, ...]:
        return self.rows[self.row]


@dataclass
class PixelFlash:
    end: Vector2
    expires: float
    start: Vector2 | None = None


@dataclass
class PixelChain:
    position: Vector2
    victims: list[Enemy]
    damage: float
    next_jump: float


@dataclass
class CombatState:
    course_attack: CourseAttack | None = None
    enemies: list[Enemy] = field(default_factory=list)
    projectiles: list[Projectile] = field(default_factory=list)
    spawn_warnings: list[SpawnWarning] = field(default_factory=list)
    explosions: list[Explosion] = field(default_factory=list)
    elapsed: float = 0.0
    spawn_cooldown: float = cfg.SPAWN_OPENING_DELAY
    pencil_count: int = 0
    chains: list[PixelChain] = field(default_factory=list)
    flashes: list[PixelFlash] = field(default_factory=list)
    pencil_cooldown: float = 0.0
    hurt_cooldown: float = 0.0
    pencil_direction: Vector2 = field(default_factory=lambda: Vector2(1, 0))
    next_mine_at: float = 0.0
    mines: list[MineGroup] = field(default_factory=list)
    mine_flashes: list[Explosion] = field(default_factory=list)
    tiger_cooldown: float = 0.0
    boss_defeats: list[BossKind] = field(default_factory=list)
    tu2_defeat_position: Vector2 | None = None
    final_defeat_position: Vector2 | None = None
    damage_zones: list[DamageZone] = field(default_factory=list)
    spawn_relief: float = 0.0
    final_attack: FinalAttack | None = None
    tu1_beam: DirectionalBeam | None = None
    pixel_scan: PixelScan | None = None
    feedback: list[FloatingNumber] = field(default_factory=list)
    cancelled_warnings: list[SpawnWarning] = field(default_factory=list)
    spawn_wave: int = 0
    spawns_activated: int = 0
    spawns_cancelled: int = 0


def step_combat(state: CombatState, player: Player, dt: float, rng: Random) -> list[EnemyDefeat]:
    state.elapsed += dt
    state.hurt_cooldown = max(0.0, state.hurt_cooldown - dt)
    state.boss_defeats.clear()
    state.tu2_defeat_position = None
    state.final_defeat_position = None
    for number in state.feedback:
        number.remaining -= dt
    state.feedback = [number for number in state.feedback if number.remaining > 0]
    for explosion in state.explosions:
        explosion.remaining -= dt
    state.explosions = [explosion for explosion in state.explosions if explosion.remaining > 0]

    # Un proyectil que alcanza al Examen armado aún puede interrumpir la explosión.
    step_mouse(state, player)
    step_mines(state, player, dt)
    advance_projectiles(state, player, dt)
    advance_damage_zones(state, player, dt)
    step_pencil(state, player, dt)
    defeats = []
    survivors = []
    for enemy in state.enemies:
        if isinstance(enemy, Boss):
            if enemy.hp <= 0:
                state.course_attack = None
                state.boss_defeats.append(enemy.kind)
                if enemy.kind == BossKind.FINAL:
                    state.final_defeat_position = enemy.position.copy()
                    state.final_attack = None
                    clear_rgb_projectiles(state.projectiles)
                else:
                    state.spawn_relief = cfg.SPAWN_RELIEF_TIME
                    if enemy.kind == BossKind.TU1:
                        state.tu1_beam = None
                    elif enemy.kind == BossKind.TU2:
                        state.tu2_defeat_position = enemy.position.copy()
                    elif enemy.kind == BossKind.TU3:
                        state.pixel_scan = None
            else:
                step_boss(state, enemy, player, dt, rng)
                survivors.append(enemy)
            continue
        credited = enemy.hp <= 0
        if credited or step_enemy(state, enemy, player, dt):
            defeats.append(EnemyDefeat(enemy.position.copy(), enemy.stats.xp, credited))
        else:
            survivors.append(enemy)
    state.enemies = survivors
    separate_basics(state.enemies, dt)

    advance_spawns(state, player, dt, rng)
    step_weapons(state, player, dt)
    return defeats


def mouse_positions(player: Player, elapsed: float) -> tuple[Vector2, ...]:
    if ArmorPiece.HELMET not in player.pieces:
        return ()
    count = 3 if player.tiger_form else 1
    offset = Vector2(cfg.MOUSE_ORBIT_RADIUS, 0)
    angle = elapsed * 360 / cfg.MOUSE_ORBIT_PERIOD
    return tuple(player.position + offset.rotate(angle + index * 360 / count) for index in range(count))


def step_mouse(state: CombatState, player: Player) -> None:
    heads = mouse_positions(player, state.elapsed)
    if not heads:
        return
    for enemy in state.enemies:
        if enemy.hp <= 0 or state.elapsed < enemy.mouse_hit_until:
            continue
        reach = enemy.stats.radius + cfg.MOUSE_HEAD_RADIUS
        if any(head.distance_squared_to(enemy.position) <= reach**2 for head in heads):
            damage = cfg.MOUSE_DAMAGE * player.damage_multiplier
            hit_enemy(state.elapsed, enemy, damage)
            enemy.mouse_hit_until = state.elapsed + cfg.MOUSE_HIT_INTERVAL


def step_pencil(state: CombatState, player: Player, dt: float) -> None:
    state.flashes = [flash for flash in state.flashes if flash.expires > state.elapsed]
    advance_pixel_chains(state)
    state.pencil_cooldown = max(0, state.pencil_cooldown - dt)
    if state.pencil_cooldown:
        return
    origin = player.position
    target = min((enemy for enemy in state.enemies if enemy.hp > 0),
                 key=lambda enemy: origin.distance_squared_to(enemy.position), default=None)
    charged = state.pencil_count == 2
    reach = cfg.PENCIL_RANGE * player.range_multiplier
    if charged:
        reach *= cfg.CHARGED_PIXEL_REACH
    if target is None or origin.distance_squared_to(target.position) > reach**2:
        return
    offset = target.position - origin
    aim = offset.normalize() if offset else state.pencil_direction
    state.pencil_direction = aim
    state.pencil_cooldown = cfg.PENCIL_INTERVAL / player.fire_rate_multiplier
    state.pencil_count = (state.pencil_count + 1) % 3
    damage = cfg.PENCIL_DAMAGE * player.damage_multiplier
    angles = (0, -cfg.PENCIL_SPREAD_DEGREES, cfg.PENCIL_SPREAD_DEGREES)
    for index, angle in enumerate(angles[:1 + player.extra_projectiles]):
        direction = aim.rotate(angle)
        powered = charged and index == 0
        chains = powered and ArmorPiece.HELMET in player.pieces
        tip_distance = min(37, offset.length())
        state.projectiles.append(Projectile(
            position=origin + direction * tip_distance,
            velocity=direction * cfg.PENCIL_PROJECTILE_SPEED,
            radius=cfg.PENCIL_PROJECTILE_RADIUS,
            remaining_range=(reach if powered else cfg.PENCIL_RANGE * player.range_multiplier) - tip_distance,
            damage=damage if index == 0 else damage * cfg.EXTRA_PROJECTILE_DAMAGE,
            forming=cfg.PIXEL_FORM_TIME, tip_distance=tip_distance,
            charged=powered, chains=chains, can_pierce_basic=powered and not chains,
        ))


def jump_target(state, position, victims):
    nearby = (enemy for enemy in state.enemies if enemy.hp > 0
              and all(enemy is not victim for victim in victims)
              and position.distance_squared_to(enemy.position) <= cfg.PIXEL_JUMP_RANGE**2)
    return min(nearby, key=lambda enemy: position.distance_squared_to(enemy.position), default=None)


def advance_pixel_chains(state):
    active = []
    for chain in state.chains:
        if state.elapsed >= chain.next_jump:
            enemy = jump_target(state, chain.position, chain.victims)
            if enemy is None:
                continue
            hit_enemy(state.elapsed, enemy, chain.damage)
            end = enemy.position.copy()
            state.flashes.append(PixelFlash(end, state.elapsed + cfg.PIXEL_FLASH_TIME, chain.position))
            chain.position = end
            chain.victims.append(enemy)
            chain.next_jump = state.elapsed + cfg.PIXEL_JUMP_DELAY
        if len(chain.victims) < 3:
            active.append(chain)
    state.chains = active


def step_weapons(state: CombatState, player: Player, dt: float) -> None:
    targets = [(player.position.distance_squared_to(enemy.position), enemy) for enemy in state.enemies]
    targets.sort(key=lambda target: target[0])
    if player.tiger_form:
        state.tiger_cooldown, _ = step_weapon(
            state, player, targets, dt, WeaponKind.TIGER, state.tiger_cooldown, state.pencil_direction
        )


def step_mines(state: CombatState, player: Player, dt: float) -> None:
    if ArmorPiece.CHEST not in player.pieces:
        return
    for flash in state.mine_flashes:
        flash.remaining -= dt
    state.mine_flashes = [flash for flash in state.mine_flashes if flash.remaining > 0]

    now = state.elapsed
    if now >= state.next_mine_at:
        if len(state.mines) == cfg.MINE_LIMIT:
            oldest = next((i for i, mine in enumerate(state.mines) if mine.triggered_at is None), None)
            if oldest is not None:
                state.mines.pop(oldest)
        if len(state.mines) < cfg.MINE_LIMIT:
            labels = ("Ctrl", "Alt", "Supr") if player.tiger_form else ("Supr",)
            damage = cfg.MINE_DAMAGE * player.damage_multiplier
            state.mines.append(MineGroup(labels, [player.position.copy()], now, damage))
            state.next_mine_at = now + cfg.MINE_INTERVAL / player.fire_rate_multiplier

    for mine in state.mines:
        while len(mine.positions) < len(mine.labels) and now >= mine.planted_at + len(mine.positions) * cfg.MINE_DROP_STEP:
            mine.positions.append(player.position.copy())
        if mine.triggered_at is None:
            if not any(enemy.hp > 0 and pos.distance_squared_to(enemy.position) <=
                       (cfg.MINE_TRIGGER_RADIUS + enemy.stats.radius)**2
                       for pos in mine.positions for enemy in state.enemies):
                continue
            mine.triggered_at = now
        while mine.exploded < len(mine.positions):
            index = mine.exploded
            blast_at = mine.triggered_at + cfg.MINE_FUSE + index * cfg.MINE_CHAIN_STEP
            if now < blast_at:
                break
            center = mine.positions[index]
            for enemy in state.enemies:
                if enemy.hp > 0 and center.distance_squared_to(enemy.position) <= (cfg.MINE_BLAST_RADIUS + enemy.stats.radius)**2:
                    hit_enemy(state.elapsed, enemy, mine.damage)
            state.mine_flashes.append(Explosion(center.copy(), cfg.MINE_FLASH_TIME))
            mine.exploded += 1
    state.mines = [mine for mine in state.mines if mine.exploded < len(mine.labels)]


def step_weapon(
    state: CombatState, player: Player, targets: list[tuple[float, Enemy]], dt: float,
    weapon: WeaponKind, cooldown: float, aim: Vector2,
) -> tuple[float, Vector2]:
    stats = cfg.WEAPON_STATS[weapon]
    reach = stats.reach * player.range_multiplier
    cooldown = max(0.0, cooldown - dt)
    if not targets or targets[0][0] > reach**2:
        return cooldown, aim

    final_target = None
    if weapon == WeaponKind.TIGER:
        final_target = next((enemy for distance, enemy in targets
                             if enemy.kind == BossKind.FINAL and distance <= reach**2), None)
    target = final_target if final_target is not None else targets[0][1]
    offset = target.position - player.position
    if offset:
        aim = offset.normalize()
    if cooldown > 0:
        return cooldown, aim

    state.projectiles.append(Projectile(
        position=player.position.copy(), velocity=aim * stats.speed,
        damage=stats.damage * player.damage_multiplier, radius=stats.radius,
        remaining_range=reach, weapon=weapon, can_pierce_basic=final_target is not None,
    ))
    return stats.interval / player.fire_rate_multiplier, aim


def hurt_player(state: CombatState, player: Player, damage: float) -> None:
    if state.hurt_cooldown == 0 and player.hp > 0 and player.god_remaining <= 0:
        if ArmorPiece.CHEST in player.pieces:
            damage *= cfg.CHEST_DAMAGE_MULTIPLIER
        damage = min(player.hp, damage)
        player.hp -= damage
        state.hurt_cooldown = cfg.PLAYER_HURT_COOLDOWN


def add_feedback(
    state: CombatState, position: Vector2, amount: float, kind: FeedbackKind,
) -> None:
    if amount <= 0:
        return
    state.feedback.append(FloatingNumber(position.copy(), amount, kind, cfg.FEEDBACK_TIME))
    if len(state.feedback) > cfg.FEEDBACK_LIMIT:
        state.feedback.pop(0)


def impact_time(start: Vector2, offset: Vector2, center: Vector2, radius: float) -> float | None:
    # Primer contacto del segmento con el círculo, incluida una salida desde dentro.
    relative = start - center
    gap = relative.length_squared() - radius**2
    if gap <= 0:
        return 0.0
    approach = relative.dot(offset)
    if approach >= 0:
        return None
    segment_squared = offset.length_squared()
    discriminant = approach**2 - segment_squared * gap
    if discriminant < 0:
        return None
    time = (-approach - sqrt(discriminant)) / segment_squared
    return time if time <= 1 else None


def apply_god_contact(state: CombatState, player: Player, start: Vector2, end: Vector2, end_offset: float) -> None:
    offset = end - start
    contact_at = state.elapsed + end_offset
    for enemy in state.enemies:
        if enemy.hp <= 0 or enemy.god_hit_until > contact_at + 1e-9:
            continue
        radius = player.radius + enemy.stats.radius
        if impact_time(start, offset, enemy.position, radius) is None:
            continue
        limit = cfg.GOD_CONTACT_BOSS_DAMAGE if isinstance(enemy, Boss) else cfg.GOD_CONTACT_BASIC_DAMAGE
        hit_enemy(contact_at, enemy, limit)
        enemy.god_hit_until = contact_at + cfg.GOD_CONTACT_INTERVAL


def advance_projectiles(state: CombatState, player: Player, dt: float) -> None:
    active = []
    for shot in state.projectiles:
        travel_time = dt
        if shot.forming > 0:
            shot.position = player.position + shot.velocity.normalize() * shot.tip_distance
            held = min(dt, shot.forming)
            shot.forming -= held
            travel_time -= held
            if travel_time <= 0:
                active.append(shot)
                continue
        offset = shot.velocity * travel_time
        distance = offset.length()
        if distance > shot.remaining_range:
            offset *= shot.remaining_range / distance
            distance = shot.remaining_range

        if shot.hostile:
            if impact_time(shot.position, offset, player.position, player.radius + shot.radius) is not None:
                hurt_player(state, player, shot.damage)
                continue
        else:
            target = None
            first_impact = float("inf")
            following = None
            second_impact = float("inf")
            x1, x2 = sorted((shot.position.x, shot.position.x + offset.x))
            y1, y2 = sorted((shot.position.y, shot.position.y + offset.y))
            for enemy in state.enemies:
                if enemy.hp <= 0 or enemy is shot.pierced_enemy:
                    continue
                radius = enemy.stats.radius + shot.radius
                if not (x1 - radius <= enemy.position.x <= x2 + radius and y1 - radius <= enemy.position.y <= y2 + radius):
                    continue
                hit = impact_time(shot.position, offset, enemy.position, radius)
                if hit is None:
                    continue
                if hit < first_impact:
                    if shot.can_pierce_basic:
                        following, second_impact = target, first_impact
                    target = enemy
                    first_impact = hit
                elif shot.can_pierce_basic and hit < second_impact:
                    following, second_impact = enemy, hit
            if target is not None:
                damage = shot.damage
                if shot.weapon == WeaponKind.PENCIL:
                    state.flashes.append(PixelFlash(shot.position + offset * first_impact,
                                                    state.elapsed + cfg.PIXEL_FLASH_TIME))
                    if shot.chains:
                        if jump_target(state, target.position, [target]) is None:
                            damage *= cfg.LONE_PIXEL_DAMAGE_MULTIPLIER
                        else:
                            state.chains.append(PixelChain(target.position.copy(), [target], damage,
                                                           state.elapsed + cfg.PIXEL_JUMP_DELAY))
                hit_enemy(state.elapsed, target, damage)
                if not shot.can_pierce_basic or (isinstance(target, Boss) and not shot.charged):
                    continue
                shot.can_pierce_basic = False
                shot.pierced_enemy = target
                if following is not None:
                    hit_enemy(state.elapsed, following, shot.damage)
                    if shot.charged:
                        state.flashes.append(PixelFlash(shot.position + offset * second_impact,
                                                        state.elapsed + cfg.PIXEL_FLASH_TIME))
                    continue

        shot.position += offset
        shot.remaining_range -= distance
        if (shot.remaining_range > 0 and cfg.PLAYFIELD_LEFT <= shot.position.x <= cfg.PLAYFIELD_RIGHT
                and cfg.PLAYFIELD_TOP <= shot.position.y <= cfg.PLAYFIELD_BOTTOM):
            active.append(shot)
    state.projectiles = active


def hit_enemy(elapsed: float, target: Enemy, damage: float) -> None:
    if elapsed < target.supported_until:
        damage *= cfg.SUPPORT_DAMAGE_TAKEN
    target.hp = max(0, target.hp - damage)
    target.health_visible_until = elapsed + cfg.ENEMY_HEALTH_TIME


def movement_multiplier(state: CombatState, enemy: Enemy) -> float:
    return cfg.SUPPORT_SPEED_MULTIPLIER if state.elapsed < enemy.supported_until else 1.0


def move_enemy(enemy: Enemy, offset: Vector2) -> None:
    enemy.position += offset
    radius = enemy.stats.radius
    enemy.position.x = max(cfg.PLAYFIELD_LEFT + radius, min(enemy.position.x, cfg.PLAYFIELD_RIGHT - radius))
    enemy.position.y = max(cfg.PLAYFIELD_TOP + radius, min(enemy.position.y, cfg.PLAYFIELD_BOTTOM - radius))


def separate_basics(enemies: list[Enemy], dt: float) -> None:
    basics = sorted((enemy for enemy in enemies if not isinstance(enemy, Boss)), key=lambda enemy: enemy.position.x)
    max_distance = 2 * max((enemy.stats.radius for enemy in basics), default=0)
    for index, enemy in enumerate(basics):
        for other_index in range(index + 1, len(basics)):
            other = basics[other_index]
            if other.position.x - enemy.position.x > max_distance:
                break
            if abs(other.position.y - enemy.position.y) > max_distance:
                continue
            offset = other.position - enemy.position
            spacing = (enemy.stats.radius + other.stats.radius) * cfg.ENEMY_SEPARATION_DISTANCE
            distance_squared = offset.length_squared()
            if distance_squared < spacing**2:
                distance = sqrt(distance_squared)
                direction = offset / distance if distance else Vector2(1, 0)
                push = direction * min((spacing - distance) / 2, cfg.ENEMY_SEPARATION_SPEED * dt)
                move_enemy(enemy, -push)
                move_enemy(other, push)


def professor_casting(state: CombatState, professor: Enemy, dt: float) -> bool:
    professor.timer = max(0.0, professor.timer - dt)
    warning = professor.phase == EnemyPhase.WARNING
    if professor.timer > 0:
        return warning
    targets = [enemy for enemy in state.enemies
               if enemy.kind in (EnemyKind.EXAM, EnemyKind.COMPUTER, EnemyKind.DEADLINE)
               and enemy.hp > 0 and state.elapsed >= enemy.supported_until + cfg.SUPPORT_IMMUNITY
               and professor.position.distance_squared_to(enemy.position) <= cfg.PROFESSOR_PULSE_RADIUS**2]
    if warning:
        for enemy in targets:
            enemy.supported_until = state.elapsed + cfg.SUPPORT_DURATION
        professor.phase = EnemyPhase.IDLE
        professor.timer = cfg.PROFESSOR_PULSE_INTERVAL - cfg.PROFESSOR_PULSE_WARNING
        return False
    if targets:
        professor.phase = EnemyPhase.WARNING
        professor.timer = cfg.PROFESSOR_PULSE_WARNING
        return True
    return False


def step_enemy(state: CombatState, enemy: Enemy, player: Player, dt: float) -> bool:
    offset = player.position - enemy.position
    distance = offset.length()
    direction = offset / distance if distance else Vector2(1, 0)
    if enemy.kind == EnemyKind.PROFESSOR:
        if not professor_casting(state, enemy, dt):
            move_enemy(enemy, direction * min(enemy.stats.speed * dt, distance))
        contact = player.radius + enemy.stats.radius
        if player.position.distance_squared_to(enemy.position) <= contact**2:
            hurt_player(state, player, enemy.damage)
    elif enemy.kind == EnemyKind.DEADLINE:
        return step_deadline(state, enemy, player, direction, distance, dt)
    elif enemy.kind == EnemyKind.COMPUTER:
        step_computer(state, enemy, player, direction, distance, dt)
    elif enemy.kind == EnemyKind.EXAM:
        step_exam(state, enemy, player, direction, distance, dt)
    return False


def step_deadline(
    state: CombatState, enemy: Enemy, player: Player, direction: Vector2, distance: float, dt: float
) -> bool:
    multiplier = movement_multiplier(state, enemy)
    if enemy.phase == EnemyPhase.WARNING:
        speed = cfg.DEADLINE_FUSE_SPEEDS[len(player.pieces)]
        travel = speed * multiplier * min(dt, max(0.0, enemy.timer))
        move_enemy(enemy, direction * min(travel, distance))
        enemy.timer -= dt
        if enemy.timer > 0:
            return False
        hit_radius = cfg.DEADLINE_BLAST_RADIUS + player.radius
        if player.position.distance_squared_to(enemy.position) <= hit_radius**2:
            hurt_player(state, player, enemy.damage)
        state.explosions.append(Explosion(enemy.position.copy(), cfg.DEADLINE_BLAST_FLASH))
        return True

    approach = max(0.0, distance - cfg.DEADLINE_TRIGGER_DISTANCE)
    travel = enemy.stats.speed * multiplier * dt
    move_enemy(enemy, direction * min(travel, approach))
    if travel >= approach:
        enemy.phase = EnemyPhase.WARNING
        enemy.timer = cfg.DEADLINE_FUSE
    return False


def step_computer(
    state: CombatState, enemy: Enemy, player: Player, direction: Vector2, distance: float, dt: float
) -> None:
    travel = enemy.stats.speed * movement_multiplier(state, enemy) * dt
    if distance < cfg.COMPUTER_RETREAT_DISTANCE:
        move_enemy(enemy, -direction * min(travel, cfg.COMPUTER_RETREAT_DISTANCE - distance))
    elif distance > cfg.COMPUTER_FIRE_DISTANCE:
        move_enemy(enemy, direction * min(travel, distance - cfg.COMPUTER_FIRE_DISTANCE))

    enemy.timer = max(0.0, enemy.timer - dt)
    target_offset = player.position - enemy.position
    if enemy.timer == 0 and 0 < target_offset.length_squared() <= cfg.COMPUTER_FIRE_DISTANCE**2:
        boss_present = any(isinstance(candidate, Boss) and candidate.hp > 0 for candidate in state.enemies)
        shot_limit = cfg.BOSS_COMPUTER_PROJECTILE_LIMIT if boss_present else cfg.COMPUTER_PROJECTILE_LIMIT
        if sum(shot.source == EnemyKind.COMPUTER for shot in state.projectiles) >= shot_limit:
            return
        state.projectiles.append(Projectile(
            position=enemy.position.copy(),
            velocity=target_offset.normalize() * cfg.COMPUTER_PROJECTILE_SPEED,
            damage=enemy.damage,
            radius=cfg.COMPUTER_PROJECTILE_RADIUS,
            remaining_range=cfg.COMPUTER_PROJECTILE_RANGE,
            hostile=True,
            source=EnemyKind.COMPUTER,
        ))
        enemy.timer = cfg.COMPUTER_FIRE_INTERVAL * enemy.attack_interval_scale


def step_exam(
    state: CombatState, enemy: Enemy, player: Player, direction: Vector2, distance: float, dt: float
) -> None:
    if enemy.phase == EnemyPhase.IDLE:
        if distance <= cfg.EXAM_TRIGGER_DISTANCE:
            enemy.phase = EnemyPhase.WARNING
            enemy.timer = cfg.EXAM_WARNING_TIME
            enemy.dash_direction = direction
        else:
            travel = min(cfg.EXAM_APPROACH_SPEED * movement_multiplier(state, enemy) * dt, distance - cfg.EXAM_TRIGGER_DISTANCE)
            move_enemy(enemy, direction * travel)
        return

    if enemy.phase == EnemyPhase.DASHING:
        speed = cfg.EXAM_DASH_SPEEDS[len(player.pieces)]
        dash_enemy(state, enemy, player, speed * movement_multiplier(state, enemy), min(dt, enemy.timer))

    enemy.timer -= dt
    if enemy.timer <= 0:
        if enemy.phase == EnemyPhase.WARNING:
            enemy.phase = EnemyPhase.DASHING
            enemy.timer = cfg.EXAM_DASH_TIMES[len(player.pieces)]
        elif enemy.phase == EnemyPhase.DASHING:
            enemy.phase = EnemyPhase.RECOVERING
            enemy.timer = cfg.EXAM_RECOVERY_TIME * enemy.attack_interval_scale
        else:
            enemy.phase = EnemyPhase.IDLE


def dash_enemy(state: CombatState, enemy: Enemy, player: Player, speed: float, dt: float) -> None:
    start = enemy.position.copy()
    move_enemy(enemy, enemy.dash_direction * (speed * dt))
    contact = player.radius + enemy.stats.radius
    if impact_time(start, enemy.position - start, player.position, contact) is not None:
        hurt_player(state, player, enemy.damage)


def fire_boss_shot(state: CombatState, boss: Boss, direction: Vector2, speed: float,
                  origin: Vector2 | None = None) -> None:
    state.projectiles.append(Projectile(
        boss.position.copy() if origin is None else origin, direction * speed, boss.stats.damage, cfg.BOSS_SHOT_RADIUS,
        cfg.BOSS_SHOT_RANGE, hostile=True, source=boss.kind,
    ))


def move_course_boss(boss: Boss, player: Player, attack: CourseAttack, dt: float) -> None:
    # Las zonas ya anunciadas permanecen fijas en el mundo.
    if attack.pattern == CoursePattern.RASTER and attack.age < attack.warning:
        return
    offset=player.position-boss.position
    distance=offset.length()
    if distance<1e-6: return
    direction=offset/distance
    speed=boss.stats.speed*(.55 if boss.kind==BossKind.TU1 else .40)
    keep=cfg.FINAL_KEEP_DISTANCE if boss.kind==BossKind.FINAL else 135
    if attack.pattern==CoursePattern.LATENT:
        radial=max(-.6,min(.6,(distance-keep)/100))
        velocity=(direction*radial+direction.rotate(90*attack.direction)*.8)*speed
        move_enemy(boss,velocity*dt)
    else:
        # Si ya está a distancia de combate, se desplaza lateralmente en vez de congelarse.
        radial=max(0,min(1,(distance-keep)/55))
        tangent=direction.rotate(90*attack.direction)
        move_enemy(boss,(direction*radial+tangent*(1-radial)*.65)*speed*dt)


def tick_course_attack(state, attack, player, dt):
    previous=attack.age
    attack.age += dt
    if attack.remaining <= 1e-9: return True
    # Durante la primera mitad del aviso el eje sigue al jugador; luego queda fijo.
    if attack.pattern==CoursePattern.FOURIER and 0 <= attack.age < .55*attack.warning:
        attack.aim=player.position.copy()
    final = attack.owner==BossKind.FINAL
    persistent = attack.pattern in (CoursePattern.RASTER,CoursePattern.METEORS,CoursePattern.MASK)
    limit = 3 if final and persistent else 2
    if attack.hit_count < limit and attack.age >= attack.next_hit_age and state.hurt_cooldown == 0 and player.god_remaining <= 0 and player.hp > 0:
        damage = (swept_fourier_damage(attack,player.position,player.radius,previous)
                  if attack.pattern==CoursePattern.FOURIER else course_damage(attack, player.position, player.radius))
        if damage > 0:
            hp_before = player.hp
            phase2 = final and state.final_attack is not None and state.final_attack.enraged
            hurt_player(state, player, damage * (cfg.FINAL_PHASE2_DAMAGE_MULTIPLIER if phase2 else 1) * (cfg.COURSE_REHIT_FACTOR if attack.hit_count else 1))
            if player.hp < hp_before:
                attack.hit = True
                attack.hit_count += 1
                attack.next_hit_age = attack.age + (cfg.FINAL_COURSE_REHIT_INTERVAL if final and persistent else cfg.COURSE_REHIT_INTERVAL)
    return False


def step_boss(state: CombatState, boss: Boss, player: Player, dt: float, rng: Random) -> None:
    if boss.kind == BossKind.FINAL:
        step_professor(state, boss, player, dt, rng)
        return
    if state.course_attack is not None:
        advance_course(state, boss, player, dt)
        return
    sequence = MINI_COURSE[boss.kind]
    if boss.legacy_until:
        if (state.elapsed < boss.legacy_until or state.tu1_beam or state.pixel_scan
                or boss.phase in (EnemyPhase.WARNING, EnemyPhase.DASHING)):
            step_original_miniboss(state, boss, player, dt)
            return
        boss.legacy_until = 0
    boss.shot_timer -= dt
    if boss.shot_timer <= 0:
        pattern = sequence[boss.course_index % len(sequence)]
        boss.course_index += 1
        state.course_attack = begin_course(pattern, player.position, rng, boss.position, boss.kind)


def advance_course(state, boss, player, dt):
    attack = state.course_attack
    move_course_boss(boss, player, attack, dt)
    if tick_course_attack(state, attack, player, dt):
        state.course_attack = None
        boss.shot_timer = 0.65
        if boss.kind in MINI_COURSE and boss.course_index % len(MINI_COURSE[boss.kind]) == 0:
            boss.legacy_until = state.elapsed + 6


PHASE_ONE = (FinalPattern.RGB, CoursePattern.FOURIER, FinalPattern.NETWORK, CoursePattern.CLONES,
             FinalPattern.GRID, CoursePattern.MASK, FinalPattern.DIFFUSION)
PHASE_TWO = (CoursePattern.METEORS, CoursePattern.METEORS, CoursePattern.RASTER, CoursePattern.METEORS)


def step_professor(state, boss, player, dt, rng):
    if state.final_attack is None:
        state.final_attack = FinalAttack()
    attack = state.final_attack
    if not boss.giant_started and boss.hp <= boss.max_hp * cfg.GIANT_NETWORK_HP_FRACTION:
        boss.giant_started = True
        state.course_attack = None
        clear_rgb_projectiles(state.projectiles)
        attack.pattern = FinalPattern.NETWORK
        begin_warning(attack, player, rng, giant=True)
        return
    giant_running = (attack.pattern == FinalPattern.NETWORK and attack.network_variant == NetworkVariant.GIANT
                     and attack.phase != AttackPhase.REST)
    if not attack.enraged and not giant_running and boss.hp <= boss.max_hp * cfg.FINAL_ENRAGE_HP_FRACTION:
        attack.enraged = True
        state.course_attack = None
        attack.phase = AttackPhase.REST
        attack.remaining = 0.8
        clear_rgb_projectiles(state.projectiles)
        boss.course_index = 0
    if state.course_attack is not None:
        advance_course(state, boss, player, dt)
        attack.remaining = 0.65
        return
    if attack.phase == AttackPhase.REST:
        attack.remaining -= dt
        attack.network_fade = max(0, attack.network_fade - dt)
        if attack.remaining > 0:
            return
        sequence = PHASE_TWO if attack.enraged else PHASE_ONE
        pattern = sequence[boss.course_index % len(sequence)]
        boss.course_index += 1
        if isinstance(pattern, CoursePattern):
            state.course_attack = begin_course(pattern, player.position, rng, boss.position, boss.kind)
            return
        attack.pattern = pattern
        begin_warning(attack, player, rng)
        if pattern == FinalPattern.RGB:
            attack.angle = (player.position - boss.position).as_polar()[1]
        return
    if attack.pattern != FinalPattern.RGB:
        offset = player.position - boss.position
        if offset.length() > cfg.FINAL_KEEP_DISTANCE:
            move_enemy(boss, offset.normalize() * min(boss.stats.speed * dt, offset.length() - cfg.FINAL_KEEP_DISTANCE))
    if step_final_attack(attack, boss, player, state.projectiles, dt, rng):
        hurt_player(state, player, boss.stats.damage)


def step_original_miniboss(state, boss, player, dt):
    offset = player.position - boss.position
    distance = offset.length()
    direction = offset / distance if distance else Vector2(1, 0)
    if boss.kind == BossKind.TU2:
        step_tu2(state, boss, player, direction, distance, dt)
        return
    if boss.kind == BossKind.TU1:
        step_tu1(state, boss, player, direction, distance, dt)
        return

    step_tu3(state, boss, player, direction, distance, dt)


def step_tu3(state: CombatState, boss: Boss, player: Player, direction: Vector2, distance: float, dt: float) -> None:
    boss.shot_timer = max(0.0, boss.shot_timer - dt)
    if state.pixel_scan is not None:
        advance_pixel_scan(state, player, dt)
        return

    travel = min(boss.stats.speed * dt, max(0.0, distance - cfg.TU3_KEEP_DISTANCE))
    move_enemy(boss, direction * travel)

    if boss.shot_timer > 1e-9:
        return
    if boss.next_attack_is_zone:
        state.pixel_scan = begin_pixel_scan(player, boss.damage)
        boss.shot_timer = cfg.TU3_ZONE_INTERVAL
    else:
        for index in range(cfg.TU3_RING_COUNT):
            angle = (index + 0.5) * 360 / cfg.TU3_RING_COUNT
            # Los huecos quedan a lados opuestos, a 45° del eje que apunta al jugador.
            distance_to_gap = abs((angle + 90) % 180 - 90)
            if distance_to_gap >= cfg.TU3_RING_GAP_DEGREES / 2:
                fire_boss_shot(state, boss, direction.rotate(angle + 45), cfg.TU3_SHOT_SPEED)
        boss.shot_timer = cfg.TU3_RING_INTERVAL
    boss.next_attack_is_zone = not boss.next_attack_is_zone


def begin_pixel_scan(player: Player, damage: float) -> PixelScan:
    size = cfg.TU3_PIXEL_SIZE
    left = max(cfg.PLAYFIELD_LEFT, min(cfg.PLAYFIELD_RIGHT - 3 * size, round(player.position.x - 1.5 * size)))
    top = round(player.position.y - size / 2)
    center_y = (cfg.PLAYFIELD_TOP + cfg.PLAYFIELD_BOTTOM) / 2
    if player.position.y < center_y:
        first = max(cfg.PLAYFIELD_TOP, top)
        second = first + size
    else:
        first = min(cfg.PLAYFIELD_BOTTOM - size, top)
        second = first - size
    # Se barre una fila a la vez. Incluso junto a un borde queda libre el lado hacia el centro.
    rows = tuple(tuple(Rect(left + index * size, row, size, size) for index in range(3))
                 for row in (first, second))
    return PixelScan(rows, damage, cfg.TU3_PIXEL_WARNING, cfg.TU3_PIXEL_ACTIVE)


def advance_pixel_scan(state: CombatState, player: Player, dt: float) -> None:
    scan = state.pixel_scan
    if scan is None:
        return
    if scan.warning_remaining > 0:
        scan.warning_remaining = max(0.0, scan.warning_remaining - dt)
        if scan.warning_remaining <= 1e-9:
            scan.warning_remaining = 0.0
        return

    if any(touches_cell(player, cell) for cell in scan.cells):
        hurt_player(state, player, scan.damage)
    scan.active_remaining -= dt
    if scan.active_remaining > 1e-9:
        return
    if scan.row + 1 == len(scan.rows):
        state.pixel_scan = None
    else:
        scan.row += 1
        scan.warning_remaining = cfg.TU3_PIXEL_STEP_WARNING
        scan.active_remaining = cfg.TU3_PIXEL_ACTIVE


def step_tu1(
    state: CombatState, boss: Boss, player: Player, direction: Vector2, distance: float, dt: float,
) -> None:
    if (beam := state.tu1_beam) is not None:
        if beam.warning_remaining > 0:
            beam.warning_remaining = max(0.0, beam.warning_remaining - dt)
            if beam.warning_remaining < 1e-9:
                beam.warning_remaining = 0.0
            return
        radius = player.radius + cfg.TU1_BEAM_RADIUS
        if distance_to_segment_squared(player.position, beam.start, beam.end) <= radius**2:
            hurt_player(state, player, beam.damage)
        beam.active_remaining -= dt
        if beam.active_remaining <= 1e-9:
            state.tu1_beam = None
        return

    travel = min(boss.stats.speed * dt, max(0.0, distance - cfg.TU1_KEEP_DISTANCE))
    move_enemy(boss, direction * travel)
    boss.timer -= dt
    if boss.timer <= 1e-9:
        state.tu1_beam = DirectionalBeam(
            boss.position.copy(), boss.position + direction * cfg.TU1_BEAM_LENGTH,
            cfg.TU1_BEAM_WARNING, cfg.TU1_BEAM_ACTIVE, boss.damage,
        )
        boss.timer = cfg.TU1_BEAM_INTERVAL
        return
    boss.shot_timer -= dt
    if boss.shot_timer <= 1e-9:
        across = Vector2(-direction.y, direction.x)
        for lane in (-1, 0, 1):
            head = boss.position + across * (lane * cfg.TU1_BUS_LANE_SPACING)
            train = (head, head - direction * cfg.TU1_BUS_BIT_SPACING) if lane != 0 else (head,)
            for bit in train:
                if (cfg.PLAYFIELD_LEFT <= bit.x <= cfg.PLAYFIELD_RIGHT
                        and cfg.PLAYFIELD_TOP <= bit.y <= cfg.PLAYFIELD_BOTTOM):
                    fire_boss_shot(state, boss, direction, cfg.TU1_SHOT_SPEED, origin=bit)
        boss.shot_timer = cfg.TU1_FIRE_INTERVAL


def step_tu2(
    state: CombatState, boss: Boss, player: Player, direction: Vector2, distance: float, dt: float
) -> None:
    if boss.phase == EnemyPhase.WARNING:
        boss.timer -= dt
        if boss.timer <= 1e-9:
            boss.phase = EnemyPhase.DASHING
            boss.timer = cfg.TU2_DASH_TIME if boss.dash_leg == 1 else cfg.TU2_BRANCH_TIME
        return
    if boss.phase == EnemyPhase.DASHING:
        dash_enemy(state, boss, player, cfg.TU2_DASH_SPEED, min(dt, boss.timer))
        boss.timer -= dt
        if boss.timer <= 1e-9:
            if boss.dash_leg == 1:
                boss.dash_leg = 2
                boss.phase = EnemyPhase.WARNING
                boss.timer = cfg.TU2_BRANCH_WARNING
                offset = player.position - boss.position
                boss.dash_direction = offset.normalize() if offset else -boss.dash_direction
            else:
                boss.phase = EnemyPhase.RECOVERING
                boss.timer = cfg.TU2_DASH_RECOVERY
        return

    travel = min(boss.stats.speed * dt, max(0.0, distance - cfg.TU2_KEEP_DISTANCE))
    move_enemy(boss, direction * travel)
    boss.shot_timer -= dt
    boss.timer = max(0.0, boss.timer - dt)
    if boss.timer == 0 and distance <= cfg.TU2_DASH_TRIGGER:
        boss.dash_leg = 1
        boss.phase = EnemyPhase.WARNING
        boss.timer = cfg.TU2_DASH_WARNING
        boss.dash_direction = direction
    elif boss.shot_timer <= 1e-9:
        for angle in (-cfg.TU2_FORK_ANGLE, cfg.TU2_FORK_ANGLE):
            fire_boss_shot(state, boss, direction.rotate(angle), cfg.TU2_SHOT_SPEED)
        boss.shot_timer = cfg.TU2_BURST_INTERVAL


def advance_damage_zones(state: CombatState, player: Player, dt: float) -> None:
    active = []
    for zone in state.damage_zones:
        active_time = max(0.0, dt - zone.warning_remaining)
        zone.warning_remaining = max(0.0, zone.warning_remaining - dt)
        if zone.warning_remaining == 0:
            if player.position.distance_squared_to(zone.position) <= (zone.radius + player.radius)**2:
                hurt_player(state, player, zone.damage)
            zone.active_remaining -= active_time
        if zone.active_remaining > 0:
            active.append(zone)
    state.damage_zones = active


def advance_spawns(state: CombatState, player: Player, dt: float, rng: Random) -> None:
    wave = next(wave for wave in reversed(cfg.SPAWN_WAVES) if state.elapsed >= wave.since)
    for warning in state.cancelled_warnings:
        warning.remaining -= dt
    state.cancelled_warnings = [warning for warning in state.cancelled_warnings if warning.remaining > 0]
    pending = []
    for warning in state.spawn_warnings:
        warning.remaining -= dt
        if warning.remaining > 0:
            pending.append(warning)
            continue
        clearance = player.radius + cfg.ENEMY_STATS[warning.kind].radius + cfg.SPAWN_ACTIVATION_MARGIN
        if player.position.distance_squared_to(warning.position) >= clearance**2:
            enemy = Enemy(warning.kind, warning.position.copy())
            enemy.max_hp *= wave.health * cfg.BASIC_HP_MULTIPLIER
            enemy.hp = enemy.max_hp
            enemy.damage_scale = wave.damage
            enemy.attack_interval_scale = wave.attack_interval
            if enemy.kind == EnemyKind.COMPUTER:
                enemy.timer = rng.uniform(*cfg.COMPUTER_FIRST_SHOT_DELAY)
            state.enemies.append(enemy)
            state.spawns_activated += 1
        else:
            warning.remaining = cfg.SPAWN_CANCEL_TIME
            state.cancelled_warnings.append(warning)
            state.spawns_cancelled += 1
    state.spawn_warnings = pending

    relief_time = min(dt, state.spawn_relief)
    state.spawn_relief = max(0.0, state.spawn_relief - dt)
    spawn_elapsed = dt - relief_time * (1 - cfg.SPAWN_RELIEF_RATE)
    bosses = [enemy for enemy in state.enemies if isinstance(enemy, Boss)]
    miniboss_present = any(boss.kind != BossKind.FINAL for boss in bosses)
    if state.final_attack is not None:
        spawn_elapsed *= cfg.FINAL_BASIC_SPAWN_RATE
    elif miniboss_present:
        spawn_elapsed *= cfg.MINIBOSS_BASIC_SPAWN_RATE
    state.spawn_cooldown = max(0.0, state.spawn_cooldown - spawn_elapsed)
    if state.spawn_cooldown > 0:
        return
    basic_count = sum(not isinstance(enemy, Boss) for enemy in state.enemies)
    warmup = min(1.0, state.elapsed / cfg.SPAWN_WARMUP_TIME)
    phase_limit = min(wave.limit, cfg.SPAWN_PHASE_LIMITS[len(player.pieces)])
    limit = round(cfg.SPAWN_WARMUP_LIMIT + warmup * (phase_limit - cfg.SPAWN_WARMUP_LIMIT))
    slots = limit - basic_count - len(pending)
    if slots <= 0:
        return

    crowded = basic_count + len(pending) >= limit * cfg.SPAWN_FILL_THRESHOLD
    faster = wave.since >= cfg.SPAWN_FILL_START and not crowded
    state.spawn_cooldown = wave.interval * cfg.SPAWN_FILL_INTERVAL if faster else wave.interval
    count = 1 if state.spawn_wave % cfg.SPAWN_SOLO_EVERY == 0 else wave.group
    state.spawn_wave += 1
    if state.spawn_wave % cfg.SPAWN_REST_EVERY == 0:
        state.spawn_cooldown += cfg.SPAWN_REST_TIME
    weights = list(cfg.SPAWN_OPENING_WEIGHTS) if wave.since == 0 else [stats.spawn_weight for stats in cfg.ENEMY_STATS.values()]
    kinds = tuple(cfg.ENEMY_STATS)
    professor_index = kinds.index(EnemyKind.PROFESSOR)
    if any(enemy.kind == EnemyKind.PROFESSOR for enemy in state.enemies) or any(
            warning.kind == EnemyKind.PROFESSOR for warning in pending):
        weights[professor_index] = 0
    computer_index = kinds.index(EnemyKind.COMPUTER)
    computer_limit = cfg.COMPUTER_LIMITS[len(player.pieces)]
    if state.final_attack is not None:
        computer_limit = min(computer_limit, cfg.FINAL_COMPUTER_LIMIT)
        weights[computer_index] *= cfg.FINAL_COMPUTER_WEIGHT
    if miniboss_present:
        computer_limit = min(computer_limit, cfg.MINIBOSS_COMPUTER_LIMIT)
        weights[computer_index] *= cfg.MINIBOSS_COMPUTER_WEIGHT
    computers = sum(enemy.kind == EnemyKind.COMPUTER for enemy in state.enemies)
    computers += sum(warning.kind == EnemyKind.COMPUTER for warning in pending)
    anchor = None
    boss_positions = [boss.position for boss in bosses]
    for _ in range(min(slots, count)):
        if computers >= computer_limit:
            weights[computer_index] = 0
        kind = rng.choices(kinds, weights=weights)[0]
        position = spawn_position(player, pending, boss_positions, cfg.ENEMY_STATS[kind].radius, anchor, rng)
        if position is not None:
            pending.append(SpawnWarning(kind, position, cfg.SPAWN_WARNING_TIME))
            if kind == EnemyKind.PROFESSOR:
                weights[professor_index] = 0
            computers += kind == EnemyKind.COMPUTER
            if anchor is None:
                anchor = position


def spawn_position(player: Player, pending: list[SpawnWarning], bosses: list[Vector2], radius: int,
                   anchor: Vector2 | None, rng: Random) -> Vector2 | None:
    for _ in range(cfg.SPAWN_POSITION_ATTEMPTS):
        if anchor is None:
            position = Vector2(rng.uniform(cfg.PLAYFIELD_LEFT + radius, cfg.PLAYFIELD_RIGHT - radius),
                               rng.uniform(cfg.PLAYFIELD_TOP + radius, cfg.PLAYFIELD_BOTTOM - radius))
        else:
            position = anchor + Vector2(rng.uniform(0, cfg.SPAWN_GROUP_RADIUS), 0).rotate(rng.uniform(0, 360))
            if not (cfg.PLAYFIELD_LEFT + radius <= position.x <= cfg.PLAYFIELD_RIGHT - radius and
                    cfg.PLAYFIELD_TOP + radius <= position.y <= cfg.PLAYFIELD_BOTTOM - radius):
                continue
        if (player.position.distance_squared_to(position) >= cfg.SPAWN_MIN_DISTANCE**2 and
                all(boss.distance_squared_to(position) >= cfg.SPAWN_BOSS_CLEARANCE**2 for boss in bosses) and
                all(warning.position.distance_squared_to(position) >= cfg.SPAWN_WARNING_SPACING**2 for warning in pending)):
            return position
    return None
