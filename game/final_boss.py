from dataclasses import dataclass
from enum import Enum, auto
from random import Random

from pygame import Rect, Vector2

from game import config as cfg
from game.entities import Boss, Player, Projectile, RGBChannel


class FinalPattern(Enum):
    NETWORK = "Red neuronal"
    RGB = "Láser RGB"
    DIFFUSION = "Difusión"
    GRID = "Umbralización"


class AttackPhase(Enum):
    REST = auto()
    WARNING = auto()
    ACTIVE = auto()


class NetworkVariant(Enum):
    MEDIUM = "Mediana"
    DOUBLE = "Doble"
    LARGE = "Grande"
    GIANT = "Gigante"


PARTIAL = (FinalPattern.RGB, FinalPattern.GRID)
FINAL = (FinalPattern.NETWORK, FinalPattern.DIFFUSION)
CLAW_MARKS = ((-45, -25, 20), (-16, -51, 22), (18, -52, 21), (48, -29, 18), (0, 16, 41))
DIFFUSION_WARNING = 1.6
LASER_WIDTH = 10
CHANNELS = tuple(RGBChannel)
NETWORK_VARIANTS = (NetworkVariant.MEDIUM, NetworkVariant.DOUBLE, NetworkVariant.LARGE)
NetworkSegment = tuple[Vector2, Vector2]
NetworkColumns = tuple[tuple[Vector2, ...], ...]


@dataclass(frozen=True)
class NetworkBatch:
    region: int
    layer: int
    segments: tuple[NetworkSegment, ...]


@dataclass
class FinalAttack:
    pattern: FinalPattern = FinalPattern.RGB
    phase: AttackPhase = AttackPhase.REST
    remaining: float = cfg.FINAL_OPENING_REST
    safe_cells: frozenset[tuple[int, int]] = frozenset()
    angle: float = 0.0
    claw_center: tuple[float, float] = (0, 0)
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
        attack.pattern = FinalPattern.NETWORK
        clear_rgb_projectiles(projectiles)
        begin_warning(attack, player, rng, giant=True)
        return False

    attack.remaining -= dt
    attack.network_fade = max(0.0, attack.network_fade - dt)
    if attack.phase == AttackPhase.REST:
        if attack.remaining <= 1e-9:
            begin_warning(attack, player, rng)
            if attack.pattern == FinalPattern.RGB:
                attack.angle = (player.position - boss.position).as_polar()[1]
        return False
    if attack.phase == AttackPhase.WARNING:
        if attack.remaining <= 1e-9:
            attack.phase = AttackPhase.ACTIVE
            attack.remaining = {
                FinalPattern.NETWORK: cfg.FINAL_NETWORK_DURATION,
                FinalPattern.RGB: cfg.FINAL_RGB_DURATION,
                FinalPattern.GRID: cfg.FINAL_GRID_DURATION,
                FinalPattern.DIFFUSION: 0.55,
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
        cycle = FINAL if attack.pattern in FINAL else PARTIAL
        attack.pattern = cycle[1 - cycle.index(attack.pattern)]
        attack.phase = AttackPhase.REST
        attack.remaining = cfg.FINAL_ENRAGED_REST if attack.enraged else cfg.FINAL_REST
        return False

    if attack.pattern == FinalPattern.NETWORK:
        radius = player.radius + cfg.FINAL_NETWORK_BEAM_RADIUS
        return any(distance_to_segment_squared(player.position, start, end) <= radius**2
                   for start, end in attack.dangerous_network_segments)
    if attack.pattern == FinalPattern.GRID:
        return any(cell not in attack.safe_cells and touches_cell(player, grid_cell(cell)) for cell in grid_cells())

    if attack.pattern == FinalPattern.DIFFUSION:
        return any(player.position.distance_squared_to(center) <= (radius + player.radius)**2
                   for center, radius in claw_marks(attack))
    return any(distance_to_segment_squared(player.position, start, end) <= (player.radius + LASER_WIDTH / 2)**2
               for start, end in laser_segments(attack, boss))


def claw_marks(attack: FinalAttack):
    x, y = attack.claw_center
    return [((x + dx, y + dy), radius) for dx, dy, radius in CLAW_MARKS]


def laser_segments(attack: FinalAttack, boss: Boss):
    progress = 0 if attack.phase == AttackPhase.WARNING else 1 - attack.remaining / cfg.FINAL_RGB_DURATION
    segments = []
    for offset in (-32, 0, 32):
        direction = Vector2(1, 0).rotate(attack.angle + offset + 35 * progress)
        segments.append((boss.position + direction * 80, boss.position + direction * 580))
    return segments


def begin_warning(attack: FinalAttack, player: Player, rng: Random, *, giant: bool = False) -> None:
    attack.phase = AttackPhase.WARNING
    if attack.pattern == FinalPattern.NETWORK:
        # El diseño del diagrama no altera las tiradas posteriores de combate.
        layout_rng = Random(rng.random())
        if giant:
            attack.network_variant = NetworkVariant.GIANT
            attack.networks = (arena_network(player),)
        else:
            attack.network_variant, attack.networks = build_network(player, layout_rng)
        attack.network_segments = tuple(segment for network in attack.networks for layer in range(2)
                                        for segment in layer_connections(network, layer))
        if giant:
            # Cada pulso anuncia conexiones en ambas mitades del campo.
            attack.network_schedule = tuple(
                NetworkBatch(0, layer, tuple(segment for half in range(2)
                                             for segment in layout_rng.sample(layer_connections(attack.networks[0], half), 3)))
                for layer in (0, 1, 0)
            )
        else:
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
    elif attack.pattern == FinalPattern.DIFFUSION:
        attack.remaining = DIFFUSION_WARNING
        attack.claw_center = tuple(player.position)
    else:
        attack.remaining = cfg.FINAL_GRID_WARNING
        attack.safe_cells = choose_safe_cells(player, rng)


def network_columns(center: Vector2, size: tuple[int, int], large: bool = False) -> NetworkColumns:
    width, height = size
    counts = (3, 4, 3) if large else (2, 3, 2)
    return tuple(tuple(Vector2(center.x + (column - 1) * width / 2,
                                center.y + height * (1 if column == 1 else 0.70) * (index / (count - 1) - 0.5))
                       for index in range(count)) for column, count in enumerate(counts))


def arena_network(player: Player) -> NetworkColumns:
    top, bottom = cfg.PLAYFIELD_TOP, cfg.PLAYFIELD_BOTTOM
    rows = [top + i * (bottom - top) / 4 for i in range(5)]
    # Un recorrido horizontal cruza la posición inicial incluso junto a un borde.
    if all(abs(y - player.position.y) > player.radius for y in rows):
        rows.append(player.position.y)
        rows.sort()
    return tuple(tuple(Vector2(x, y) for y in rows) for x in
                 (cfg.PLAYFIELD_LEFT, (cfg.PLAYFIELD_LEFT + cfg.PLAYFIELD_RIGHT) / 2, cfg.PLAYFIELD_RIGHT))


def layer_connections(network: NetworkColumns, layer: int) -> tuple[NetworkSegment, ...]:
    return tuple((start, end) for start in network[layer] for end in network[layer + 1])


def network_warning_duration(stage: int) -> float:
    return cfg.FINAL_NETWORK_WARNING if stage == 0 else cfg.FINAL_NETWORK_STAGE_WARNING


def warn_network_stage(attack: FinalAttack, player: Player) -> None:
    planned = attack.network_schedule[attack.network_stage]
    warning = network_warning_duration(attack.network_stage)
    segments = ()
    candidates = planned.segments
    if attack.network_variant == NetworkVariant.GIANT:
        nearest = min(attack.network_segments,
                      key=lambda pair: distance_to_segment_squared(player.position, *pair))
        candidates = (nearest, *(segment for segment in candidates if segment != nearest))
    for segment in candidates:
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
    arena = Rect(
        cfg.PLAYFIELD_LEFT + margin,
        cfg.PLAYFIELD_TOP + margin,
        cfg.PLAYFIELD_WIDTH - 2 * margin,
        cfg.PLAYFIELD_HEIGHT - 2 * margin,
    )
    options = [player.position]
    options.extend(nearest_point(player.position + Vector2(travel, 0).rotate(index * 22.5), arena)
                   for index in range(16))
    # Los segmentos se pueden atravesar durante el aviso. Reservar tiempo para reaccionar y espacio al llegar.
    return any(all(distance_to_segment_squared(point, start, end) > clearance**2 for start, end in segments)
               for point in options)


def build_network(player: Player, rng: Random) -> tuple[NetworkVariant, tuple[NetworkColumns, ...]]:
    variant = rng.choice(NETWORK_VARIANTS)
    if variant == NetworkVariant.DOUBLE:
        upper = cfg.PLAYFIELD_TOP + cfg.PLAYFIELD_HEIGHT * 0.30
        lower = cfg.PLAYFIELD_TOP + cfg.PLAYFIELD_HEIGHT * 0.70
        center_y = (cfg.PLAYFIELD_TOP + cfg.PLAYFIELD_BOTTOM) / 2
        left_y, right_y = (upper, lower) if player.position.y < center_y else (lower, upper)
        size = cfg.FINAL_NETWORK_SMALL_SIZE
        networks = (network_columns(Vector2(cfg.PLAYFIELD_LEFT + cfg.PLAYFIELD_WIDTH * 0.25, left_y), size),
                    network_columns(Vector2(cfg.PLAYFIELD_LEFT + cfg.PLAYFIELD_WIDTH * 0.75, right_y), size))
        return variant, networks
    large = variant == NetworkVariant.LARGE
    size = cfg.FINAL_NETWORK_LARGE_SIZE if large else cfg.FINAL_NETWORK_MEDIUM_SIZE
    width, height = size
    # El diagrama vive dentro del área jugable interior sin superponerse al mobiliario ni al HUD.
    playfield = Rect(cfg.PLAYFIELD_LEFT, cfg.PLAYFIELD_TOP, cfg.PLAYFIELD_WIDTH, cfg.PLAYFIELD_HEIGHT)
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


def clear_rgb_projectiles(projectiles: list[Projectile]) -> None:
    projectiles[:] = [shot for shot in projectiles if shot.rgb is None]


def grid_cells() -> list[tuple[int, int]]:
    return [(column, row) for column in range(cfg.FINAL_GRID_COLUMNS) for row in range(cfg.FINAL_GRID_ROWS)]


def grid_cell(cell: tuple[int, int]) -> Rect:
    col, row = cell
    x1 = cfg.PLAYFIELD_LEFT + col * cfg.PLAYFIELD_WIDTH // cfg.FINAL_GRID_COLUMNS
    x2 = cfg.PLAYFIELD_LEFT + (col + 1) * cfg.PLAYFIELD_WIDTH // cfg.FINAL_GRID_COLUMNS
    y1 = cfg.PLAYFIELD_TOP + row * cfg.PLAYFIELD_HEIGHT // cfg.FINAL_GRID_ROWS
    y2 = cfg.PLAYFIELD_TOP + (row + 1) * cfg.PLAYFIELD_HEIGHT // cfg.FINAL_GRID_ROWS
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
