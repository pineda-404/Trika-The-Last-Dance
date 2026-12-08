from dataclasses import dataclass
from enum import Enum, auto
from random import Random

from pygame import Rect, Vector2

from game import config as cfg
from game.entities import Boss, Player, Projectile, RGBChannel


class FinalPattern(Enum):
    NETWORK = "Red neuronal"
    RGB = "Tormenta RGB"
    GRID = "Umbralización"


class AttackPhase(Enum):
    REST = auto()
    WARNING = auto()
    ACTIVE = auto()


class NetworkVariant(Enum):
    MEDIUM = "Mediana"
    DOUBLE = "Doble"
    LARGE = "Grande"


ATTACKS = tuple(FinalPattern)
CHANNELS = tuple(RGBChannel)
NETWORK_VARIANTS = tuple(NetworkVariant)
NetworkSegment = tuple[Vector2, Vector2]
NetworkColumns = tuple[tuple[Vector2, ...], ...]


@dataclass(frozen=True)
class NetworkBatch:
    region: int
    layer: int
    segments: tuple[NetworkSegment, ...]


@dataclass
class FinalAttack:
    pattern: FinalPattern = FinalPattern.NETWORK
    phase: AttackPhase = AttackPhase.REST
    remaining: float = cfg.FINAL_OPENING_REST
    safe_cells: frozenset[tuple[int, int]] = frozenset()
    angle: float = 0.0
    volley: int = 0
    shot_timer: float = 0.0
    network_variant: NetworkVariant = NetworkVariant.MEDIUM
    networks: tuple[NetworkColumns, ...] = ()
    network_segments: tuple[NetworkSegment, ...] = ()
    network_schedule: tuple[NetworkBatch, ...] = ()
    network_stage: int = 0
    network_batch: NetworkBatch | None = None
    network_fade: float = 0.0
    enraged: bool = False

    @property
    def nodes(self) -> tuple[Vector2, ...]:
        return tuple(node for network in self.networks for column in network for node in column)

    @property
    def warning_network_segments(self) -> tuple[NetworkSegment, ...]:
        if self.pattern == FinalPattern.NETWORK and self.phase == AttackPhase.WARNING and self.network_batch:
            return self.network_batch.segments
        return ()

    @property
    def dangerous_network_segments(self) -> tuple[NetworkSegment, ...]:
        if self.pattern == FinalPattern.NETWORK and self.phase == AttackPhase.ACTIVE and self.network_batch:
            return self.network_batch.segments
        return ()

    @property
    def network_stage_progress(self) -> float:
        if self.pattern != FinalPattern.NETWORK or self.phase == AttackPhase.REST:
            return 0.0
        duration = (cfg.FINAL_NETWORK_DURATION if self.phase == AttackPhase.ACTIVE
                    else network_warning_duration(self.network_stage))
        return max(0.0, min(1.0, 1 - self.remaining / duration))


def step_final_attack(
    attack: FinalAttack, boss: Boss, player: Player, projectiles: list[Projectile], dt: float, rng: Random,
) -> bool:
    """Avanza el patrón y devuelve si el jugador toca un peligro persistente."""
    if not attack.enraged and boss.hp <= boss.max_hp * cfg.FINAL_ENRAGE_HP_FRACTION:
        attack.enraged = True
        if attack.phase == AttackPhase.REST:
            attack.remaining = min(attack.remaining, cfg.FINAL_ENRAGED_REST)
        elif attack.phase == AttackPhase.ACTIVE and attack.pattern == FinalPattern.RGB:
            interval_reduction = cfg.FINAL_RGB_VOLLEY_INTERVAL - cfg.FINAL_ENRAGED_RGB_VOLLEY_INTERVAL
            attack.shot_timer = max(0.0, attack.shot_timer - interval_reduction)

    attack.remaining -= dt
    attack.network_fade = max(0.0, attack.network_fade - dt)
    if attack.phase == AttackPhase.REST:
        if attack.remaining <= 1e-9:
            begin_warning(attack, player, rng)
        return False
    if attack.phase == AttackPhase.WARNING:
        if attack.remaining <= 1e-9:
            attack.phase = AttackPhase.ACTIVE
            attack.remaining = {
                FinalPattern.NETWORK: cfg.FINAL_NETWORK_DURATION,
                FinalPattern.RGB: cfg.FINAL_RGB_DURATION,
                FinalPattern.GRID: cfg.FINAL_GRID_DURATION,
            }[attack.pattern]
        return False

    if attack.remaining <= 1e-9:
        if attack.pattern == FinalPattern.RGB:
            clear_rgb_projectiles(projectiles)
        elif attack.pattern == FinalPattern.NETWORK:
            if attack.network_stage + 1 < len(attack.network_schedule):
                attack.network_stage += 1
                warn_network_stage(attack, player)
                return False
            attack.network_fade = cfg.FINAL_NETWORK_FADE
        attack.pattern = ATTACKS[(ATTACKS.index(attack.pattern) + 1) % len(ATTACKS)]
        attack.phase = AttackPhase.REST
        attack.remaining = cfg.FINAL_ENRAGED_REST if attack.enraged else cfg.FINAL_REST
        return False

    if attack.pattern == FinalPattern.NETWORK:
        radius = player.radius + cfg.FINAL_NETWORK_BEAM_RADIUS
        return any(distance_to_segment_squared(player.position, start, end) <= radius**2
                   for start, end in attack.dangerous_network_segments)
    if attack.pattern == FinalPattern.GRID:
        return any(cell not in attack.safe_cells and touches_cell(player, grid_cell(cell)) for cell in grid_cells())

    attack.shot_timer -= dt
    if attack.shot_timer <= 1e-9:
        fire_rgb_volley(attack, boss, projectiles)
        interval = cfg.FINAL_ENRAGED_RGB_VOLLEY_INTERVAL if attack.enraged else cfg.FINAL_RGB_VOLLEY_INTERVAL
        attack.shot_timer = max(0.0, attack.shot_timer + interval)
    return False


def begin_warning(attack: FinalAttack, player: Player, rng: Random) -> None:
    attack.phase = AttackPhase.WARNING
    if attack.pattern == FinalPattern.NETWORK:
        # El diseño del diagrama no altera las tiradas posteriores de combate.
        layout_rng = Random(rng.random())
        attack.network_variant, attack.networks = build_network(player, layout_rng)
        attack.network_segments = tuple(segment for network in attack.networks for layer in range(2)
                                        for segment in layer_connections(network, layer))
        attack.network_schedule = tuple(
            NetworkBatch(region, layer, tuple(layout_rng.sample(layer_connections(network, layer),
                                                               4 if attack.network_variant == NetworkVariant.LARGE else 3)))
            for layer in range(2) for region, network in enumerate(attack.networks)
        )
        attack.network_stage = 0
        attack.network_fade = 0.0
        warn_network_stage(attack, player)
    elif attack.pattern == FinalPattern.RGB:
        attack.remaining = cfg.FINAL_RGB_WARNING
        attack.angle = rng.uniform(0, 360)
        attack.volley = 0
        attack.shot_timer = 0.0
    else:
        attack.remaining = cfg.FINAL_GRID_WARNING
        attack.safe_cells = choose_safe_cells(player, rng)


def network_columns(center: Vector2, size: tuple[int, int], large: bool = False) -> NetworkColumns:
    width, height = size
    counts = (3, 4, 3) if large else (2, 3, 2)
    return tuple(tuple(Vector2(center.x + (column - 1) * width / 2,
                                center.y + height * (1 if column == 1 else 0.70) * (index / (count - 1) - 0.5))
                       for index in range(count)) for column, count in enumerate(counts))


def layer_connections(network: NetworkColumns, layer: int) -> tuple[NetworkSegment, ...]:
    return tuple((start, end) for start in network[layer] for end in network[layer + 1])


def network_warning_duration(stage: int) -> float:
    return cfg.FINAL_NETWORK_WARNING if stage == 0 else cfg.FINAL_NETWORK_STAGE_WARNING


def warn_network_stage(attack: FinalAttack, player: Player) -> None:
    planned = attack.network_schedule[attack.network_stage]
    warning = network_warning_duration(attack.network_stage)
    segments = ()
    for segment in planned.segments:
        candidate = (*segments, segment)
        if reachable_network_clearance(player, candidate, warning):
            segments = candidate
    attack.network_batch = NetworkBatch(planned.region, planned.layer, segments)
    attack.phase = AttackPhase.WARNING
    attack.remaining = warning


def reachable_network_clearance(player: Player, segments: tuple[NetworkSegment, ...], warning: float) -> bool:
    clearance = player.radius + cfg.FINAL_NETWORK_BEAM_RADIUS + 10
    travel = player.speed * warning * 0.70
    margin = player.radius
    arena = Rect(margin, margin, cfg.ARENA_WIDTH - 2 * margin, cfg.ARENA_HEIGHT - 2 * margin)
    options = [player.position]
    options.extend(nearest_point(player.position + Vector2(travel, 0).rotate(index * 22.5), arena)
                   for index in range(16))
    # Los segmentos se pueden atravesar durante el aviso. Reservar tiempo para reaccionar y espacio al llegar.
    return any(all(distance_to_segment_squared(point, start, end) > clearance**2 for start, end in segments)
               for point in options)


def build_network(player: Player, rng: Random) -> tuple[NetworkVariant, tuple[NetworkColumns, ...]]:
    variant = rng.choice(NETWORK_VARIANTS)
    if variant == NetworkVariant.DOUBLE:
        upper, lower = cfg.ARENA_HEIGHT * 0.38, cfg.ARENA_HEIGHT * 0.72
        left_y, right_y = (upper, lower) if player.position.y < cfg.ARENA_HEIGHT / 2 else (lower, upper)
        size = cfg.FINAL_NETWORK_SMALL_SIZE
        networks = (network_columns(Vector2(cfg.ARENA_WIDTH * 0.25, left_y), size),
                    network_columns(Vector2(cfg.ARENA_WIDTH * 0.75, right_y), size))
        return variant, networks
    large = variant == NetworkVariant.LARGE
    size = cfg.FINAL_NETWORK_LARGE_SIZE if large else cfg.FINAL_NETWORK_MEDIUM_SIZE
    width, height = size
    # La franja superior aloja el HUD y no oculta el primer tramo del aviso.
    playfield = Rect(45, 155, cfg.ARENA_WIDTH - 90, cfg.ARENA_HEIGHT - 197)
    center_bounds = playfield.inflate(-width, -height)
    point = player.position + Vector2(rng.uniform(-70, 70), rng.uniform(-40, 40))
    return variant, (network_columns(nearest_point(point, center_bounds), size, large),)


def distance_to_segment_squared(point: Vector2, start: Vector2, end: Vector2) -> float:
    line = end - start
    length_squared = line.length_squared()
    if length_squared == 0:
        return point.distance_squared_to(start)
    t = max(0.0, min(1.0, (point - start).dot(line) / length_squared))
    return point.distance_squared_to(start + t * line)


def fire_rgb_volley(attack: FinalAttack, boss: Boss, projectiles: list[Projectile]) -> None:
    radial = attack.volley % 3 == 0
    count = cfg.FINAL_RGB_RAYS if radial else cfg.FINAL_RGB_SPIRAL_ARMS
    rotation = attack.angle + attack.volley * cfg.FINAL_RGB_SPIRAL_STEP
    for index in range(count):
        direction = Vector2(1, 0).rotate(rotation + index * 360 / count)
        projectiles.append(Projectile(
            boss.position.copy(), direction * cfg.FINAL_RGB_SHOT_SPEED, boss.stats.damage,
            cfg.FINAL_RGB_SHOT_RADIUS, cfg.BOSS_SHOT_RANGE, hostile=True,
            rgb=CHANNELS[(index + attack.volley) % len(CHANNELS)],
        ))
    attack.volley += 1


def clear_rgb_projectiles(projectiles: list[Projectile]) -> None:
    projectiles[:] = [shot for shot in projectiles if shot.rgb is None]


def grid_cells() -> list[tuple[int, int]]:
    return [(column, row) for column in range(cfg.FINAL_GRID_COLUMNS) for row in range(cfg.FINAL_GRID_ROWS)]


def grid_cell(cell: tuple[int, int]) -> Rect:
    col, row = cell
    x1 = col * cfg.ARENA_WIDTH // cfg.FINAL_GRID_COLUMNS
    x2 = (col + 1) * cfg.ARENA_WIDTH // cfg.FINAL_GRID_COLUMNS
    y1 = row * cfg.ARENA_HEIGHT // cfg.FINAL_GRID_ROWS
    y2 = (row + 1) * cfg.ARENA_HEIGHT // cfg.FINAL_GRID_ROWS
    return Rect(x1, y1, x2 - x1, y2 - y1)


def nearest_point(position: Vector2, rect: Rect) -> Vector2:
    return Vector2(max(rect.left, min(rect.right, position.x)), max(rect.top, min(rect.bottom, position.y)))


def touches_cell(player: Player, rect: Rect) -> bool:
    return player.position.distance_squared_to(nearest_point(player.position, rect)) < player.radius**2


def choose_safe_cells(player: Player, rng: Random) -> frozenset[tuple[int, int]]:
    cells = grid_cells()
    parity = rng.randrange(2)
    safe = {cell for cell in cells if (cell[0] + cell[1]) % 2 == parity}
    # Reserva margen para que quepa el cuerpo entero y quede tiempo para reaccionar.
    margin = player.radius + 1
    travel = player.speed * cfg.FINAL_GRID_WARNING * 0.7
    for cell in safe:
        rect = grid_cell(cell)
        if min(rect.size) <= 2 * margin:
            continue
        interior = rect.inflate(-2 * margin, -2 * margin)
        if player.position.distance_squared_to(nearest_point(player.position, interior)) <= travel**2:
            return frozenset(safe)
    safe.update(cell for cell in cells if touches_cell(player, grid_cell(cell)))
    return frozenset(safe)
