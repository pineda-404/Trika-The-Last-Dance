from dataclasses import dataclass, field
from math import sqrt
from random import Random

from pygame import Rect, Vector2

from game import config as cfg
from game.config import BossKind, EnemyKind, Upgrade, WeaponKind
from game.entities import ArmorPiece, Boss, DamageZone, Enemy, EnemyDefeat, EnemyPhase, Explosion
from game.entities import FeedbackKind, FloatingNumber, Player, Projectile, SpawnWarning
from game.final_boss import AttackPhase, FinalAttack, FinalPattern, clear_rgb_projectiles, distance_to_segment_squared
from game.final_boss import step_final_attack, touches_cell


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
class MouseSwing:
    position: Vector2
    tip: Vector2
    start: Vector2
    age: float = 0.0
    hit: set[int] = field(default_factory=set)


@dataclass
class CombatState:
    mouse: MouseSwing | None = None
    mouse_cooldown: float = 0.0
    enemies: list[Enemy] = field(default_factory=list)
    projectiles: list[Projectile] = field(default_factory=list)
    spawn_warnings: list[SpawnWarning] = field(default_factory=list)
    explosions: list[Explosion] = field(default_factory=list)
    elapsed: float = 0.0
    spawn_cooldown: float = cfg.SPAWN_OPENING_DELAY
    pencil_cooldown: float = 0.0
    hurt_cooldown: float = 0.0
    pencil_direction: Vector2 = field(default_factory=lambda: Vector2(1, 0))
    keyboard_cooldown: float = 0.0
    keyboard_direction: Vector2 = field(default_factory=lambda: Vector2(1, 0))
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
    step_mouse(state, player, dt)
    advance_projectiles(state, player, dt)
    advance_damage_zones(state, player, dt)
    defeats = []
    survivors = []
    for enemy in state.enemies:
        if isinstance(enemy, Boss):
            if enemy.hp <= 0:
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


def step_mouse(state: CombatState, player: Player, dt: float) -> None:
    rank = player.upgrade_counts.get(Upgrade.WIRED_MOUSE, 0)
    if not rank:
        return
    swing = state.mouse
    if swing is None:
        state.mouse_cooldown = max(0.0, state.mouse_cooldown - dt)
        if state.mouse_cooldown or not state.enemies:
            return
        start = player.position.copy()
        tip = start + player.facing * cfg.MOUSE_REACH[rank - 1] * player.range_multiplier
        tip.x = max(cfg.PLAYFIELD_LEFT + 8, min(cfg.PLAYFIELD_RIGHT - 8, tip.x))
        tip.y = max(cfg.PLAYFIELD_TOP + 8, min(cfg.PLAYFIELD_BOTTOM - 8, tip.y))
        swing = state.mouse = MouseSwing(start.copy(), tip, start)

    swing.age += dt
    return_at = cfg.MOUSE_OUT_TIME + (cfg.MOUSE_HOLD_TIME if rank == 3 else 0)
    previous = swing.position.copy()
    if swing.age <= return_at:
        swing.position = swing.start.lerp(swing.tip, min(1, swing.age / cfg.MOUSE_OUT_TIME))
    else:
        swing.position.move_towards_ip(player.position, cfg.MOUSE_RETURN_SPEED * dt)
    for enemy in state.enemies:
        if enemy.hp <= 0 or id(enemy) in swing.hit:
            continue
        cable = distance_to_segment_squared(enemy.position, player.position, swing.position)
        head = distance_to_segment_squared(enemy.position, previous, swing.position)
        if cable <= (enemy.stats.radius + 3)**2 or head <= (enemy.stats.radius + 8)**2:
            damage = cfg.MOUSE_DAMAGE * player.primary_damage_multiplier
            enemy.hp -= damage
            enemy.health_visible_until = state.elapsed + cfg.ENEMY_HEALTH_TIME
            add_feedback(state, enemy.position, damage, FeedbackKind.ENEMY_DAMAGE)
            swing.hit.add(id(enemy))
    if swing.age > return_at and swing.position == player.position:
        state.mouse = None
        state.mouse_cooldown = cfg.MOUSE_COOLDOWN / player.weapon_fire_rate_multiplier


def step_weapons(state: CombatState, player: Player, dt: float) -> None:
    targets = [(player.position.distance_squared_to(enemy.position), enemy) for enemy in state.enemies]
    targets.sort(key=lambda target: target[0])
    state.pencil_cooldown, state.pencil_direction = step_weapon(
        state, player, targets, dt, WeaponKind.PENCIL, state.pencil_cooldown, state.pencil_direction
    )
    if ArmorPiece.CHEST in player.pieces:
        state.keyboard_cooldown, state.keyboard_direction = step_weapon(
            state, player, targets, dt, WeaponKind.KEYBOARD, state.keyboard_cooldown, state.keyboard_direction
        )
    if player.tiger_form:
        state.tiger_cooldown, _ = step_weapon(
            state, player, targets, dt, WeaponKind.TIGER, state.tiger_cooldown, state.pencil_direction
        )


def step_weapon(
    state: CombatState, player: Player, targets: list[tuple[float, Enemy]], dt: float,
    weapon: WeaponKind, cooldown: float, aim: Vector2,
) -> tuple[float, Vector2]:
    stats = cfg.WEAPON_STATS[weapon]
    reach = stats.reach * player.range_multiplier
    cooldown = max(0.0, cooldown - dt)
    if not targets or targets[0][0] > reach**2:
        return cooldown, aim

    rank = int(weapon == WeaponKind.KEYBOARD and len(targets) > 1 and targets[1][0] <= reach**2)
    final_target = None
    if weapon == WeaponKind.TIGER:
        final_target = next((enemy for distance, enemy in targets
                             if enemy.kind == BossKind.FINAL and distance <= reach**2), None)
    target = final_target if final_target is not None else targets[rank][1]
    offset = target.position - player.position
    if offset:
        aim = offset.normalize()
    if cooldown > 0:
        return cooldown, aim

    bank = min(player.extra_projectiles, cfg.UPGRADE_LIMITS[Upgrade.QUESTION_BANK])
    extras = bank if weapon == WeaponKind.PENCIL else int(weapon == WeaponKind.KEYBOARD and bank == 2)
    extra_damage = cfg.KEYBOARD_EXTRA_PROJECTILE_DAMAGE if weapon == WeaponKind.KEYBOARD else cfg.EXTRA_PROJECTILE_DAMAGE
    for index in range(1 + extras):
        primary = index == extras // 2
        angle = 0 if primary else (index - extras / 2) * cfg.PENCIL_SPREAD_DEGREES
        direction = aim.rotate(angle)
        damage_multiplier = player.primary_damage_multiplier if primary else player.damage_multiplier * extra_damage
        state.projectiles.append(Projectile(
            position=player.position.copy(),
            velocity=direction * stats.speed,
            damage=stats.damage * damage_multiplier,
            radius=stats.radius,
            remaining_range=reach,
            weapon=weapon,
            can_pierce_basic=final_target is not None,
        ))
    return stats.interval / player.weapon_fire_rate_multiplier, aim


def hurt_player(state: CombatState, player: Player, damage: float) -> None:
    if state.hurt_cooldown == 0 and player.hp > 0 and player.god_remaining <= 0:
        if ArmorPiece.CHEST in player.pieces:
            damage *= cfg.CHEST_DAMAGE_MULTIPLIER
        damage = min(player.hp, damage)
        player.hp -= damage
        state.hurt_cooldown = cfg.PLAYER_HURT_COOLDOWN
        add_feedback(state, player.position, damage, FeedbackKind.PLAYER_DAMAGE)


def add_feedback(
    state: CombatState, position: Vector2, amount: float, kind: FeedbackKind, target: Enemy | None = None,
) -> None:
    if amount <= 0:
        return
    if target is not None:
        for number in reversed(state.feedback):
            if number.target is target and number.remaining >= cfg.FEEDBACK_TIME - cfg.FEEDBACK_GROUP_WINDOW:
                number.amount += amount
                return
    state.feedback.append(FloatingNumber(position.copy(), amount, kind, cfg.FEEDBACK_TIME, target))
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
        damage = min(enemy.hp, limit)
        enemy.hp -= damage
        enemy.health_visible_until = contact_at + cfg.ENEMY_HEALTH_TIME
        enemy.god_hit_until = contact_at + cfg.GOD_CONTACT_INTERVAL
        add_feedback(state, enemy.position, damage, FeedbackKind.ENEMY_DAMAGE, enemy)


def advance_projectiles(state: CombatState, player: Player, dt: float) -> None:
    active = []
    damage_numbers: dict[int, tuple[Enemy, float]] = {}
    for shot in state.projectiles:
        offset = shot.velocity * dt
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
                record_projectile_hit(state, target, shot.damage, damage_numbers)
                if not shot.can_pierce_basic or isinstance(target, Boss):
                    continue
                shot.can_pierce_basic = False
                shot.pierced_enemy = target
                if following is not None:
                    record_projectile_hit(state, following, shot.damage, damage_numbers)
                    continue

        shot.position += offset
        shot.remaining_range -= distance
        if (shot.remaining_range > 0 and cfg.PLAYFIELD_LEFT <= shot.position.x <= cfg.PLAYFIELD_RIGHT
                and cfg.PLAYFIELD_TOP <= shot.position.y <= cfg.PLAYFIELD_BOTTOM):
            active.append(shot)
    state.projectiles = active
    for target, damage in damage_numbers.values():
        add_feedback(state, target.position, damage, FeedbackKind.ENEMY_DAMAGE, target)


def record_projectile_hit(state: CombatState, target: Enemy, amount: float,
                          numbers: dict[int, tuple[Enemy, float]]) -> None:
    damage = min(target.hp, amount)
    target.hp -= damage
    target.health_visible_until = state.elapsed + cfg.ENEMY_HEALTH_TIME
    _, previous = numbers.get(id(target), (target, 0.0))
    numbers[id(target)] = (target, previous + damage)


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


def step_enemy(state: CombatState, enemy: Enemy, player: Player, dt: float) -> bool:
    offset = player.position - enemy.position
    distance = offset.length()
    direction = offset / distance if distance else Vector2(1, 0)
    if enemy.kind == EnemyKind.PROFESSOR:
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
    if enemy.phase == EnemyPhase.WARNING:
        enemy.timer -= dt
        if enemy.timer > 0:
            return False
        if distance <= cfg.DEADLINE_BLAST_RADIUS + player.radius:
            hurt_player(state, player, enemy.damage)
        state.explosions.append(Explosion(enemy.position.copy(), cfg.DEADLINE_BLAST_FLASH))
        return True

    approach = max(0.0, distance - cfg.DEADLINE_TRIGGER_DISTANCE)
    travel = enemy.stats.speed * dt
    move_enemy(enemy, direction * min(travel, approach))
    if travel >= approach:
        enemy.phase = EnemyPhase.WARNING
        enemy.timer = cfg.DEADLINE_FUSE
    return False


def step_computer(
    state: CombatState, enemy: Enemy, player: Player, direction: Vector2, distance: float, dt: float
) -> None:
    travel = enemy.stats.speed * dt
    if distance < cfg.COMPUTER_RETREAT_DISTANCE:
        move_enemy(enemy, -direction * min(travel, cfg.COMPUTER_RETREAT_DISTANCE - distance))
    elif distance > cfg.COMPUTER_APPROACH_DISTANCE:
        move_enemy(enemy, direction * min(travel, distance - cfg.COMPUTER_APPROACH_DISTANCE))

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
            travel = min(cfg.EXAM_APPROACH_SPEED * dt, distance - cfg.EXAM_TRIGGER_DISTANCE)
            move_enemy(enemy, direction * travel)
        return

    if enemy.phase == EnemyPhase.DASHING:
        dash_enemy(state, enemy, player, enemy.stats.speed, min(dt, enemy.timer))

    enemy.timer -= dt
    if enemy.timer <= 0:
        if enemy.phase == EnemyPhase.WARNING:
            enemy.phase = EnemyPhase.DASHING
            enemy.timer = cfg.EXAM_DASH_TIME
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


def step_boss(state: CombatState, boss: Boss, player: Player, dt: float, rng: Random) -> None:
    offset = player.position - boss.position
    distance = offset.length()
    direction = offset / distance if distance else Vector2(1, 0)
    if boss.kind == BossKind.TU2:
        step_tu2(state, boss, player, direction, distance, dt)
        return
    if boss.kind == BossKind.FINAL:
        if state.final_attack is None:
            state.final_attack = FinalAttack()
        if state.final_attack.phase == AttackPhase.REST or state.final_attack.pattern != FinalPattern.RGB:
            travel = min(boss.stats.speed * dt, max(0.0, distance - cfg.FINAL_KEEP_DISTANCE))
            move_enemy(boss, direction * travel)
        if step_final_attack(state.final_attack, boss, player, state.projectiles, dt, rng):
            hurt_player(state, player, boss.stats.damage)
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
