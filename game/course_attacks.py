from dataclasses import dataclass
from enum import StrEnum
from math import ceil, exp, sin, cos, tau
from random import Random
from collections import deque
from heapq import heappush, heappop

from pygame import Rect, Vector2

from game import config as cfg
from game.final_boss import distance_to_segment_squared


class CoursePattern(StrEnum):
    FOURIER = "Ondas de Fourier"
    KERNEL = "Convolución 3 × 3"
    GAUSSIAN = "Campos gaussianos"
    CAM = "Mapa de activación · CAM"
    JPEG = "Compresión JPEG"
    RASTER = "Rasterización triangular"
    REGIONS = "Segmentación por regiones"
    METEORS = "Materialización de mallas OBJ"
    MASK = "Segmentación por clases"
    CLONES = "GAN · Impostores"
    TEMPLATE = "Template matching"
    GABOR = "Filtro de Gabor"
    MORPH = "Pulso morfológico"
    WATERSHED = "Watershed · Cuencas"
    KMEANS = "K-means · Centroides"
    LATENT = "Espacio latente · z"


# Aviso, ventana activa y HP antes de la protección de la pechera.
TIMING = {
    CoursePattern.TEMPLATE: (3.8, 1.1, 18),
    CoursePattern.GABOR: (1.2, 3.0, 18),
    CoursePattern.MORPH: (0.9, 3.0, 17),
    CoursePattern.WATERSHED: (1.7, 3.0, 14),
    CoursePattern.KMEANS: (1.5, 2.8, 10),
    CoursePattern.FOURIER: (1.05, 2.55, 19),
    CoursePattern.KERNEL: (1.0, 4.8, 15),
    CoursePattern.GAUSSIAN: (1.0, 2.0, 20),
    CoursePattern.CAM: (3.0, 1.2, 20),
    CoursePattern.JPEG: (1.65, 2.6, 12),
    CoursePattern.RASTER: (1.65, 2.0, 20),
    CoursePattern.REGIONS: (1.15, 2.3, 17),
    CoursePattern.METEORS: (1.15, 5.10, 22),
    CoursePattern.MASK: (1.4, 3.6, 16),
    CoursePattern.CLONES: (1.15, 1.8, 19),
    CoursePattern.LATENT: (0.95, 2.4, 17),
}
PARTIAL_COURSE = (CoursePattern.MASK,)
MINI_COURSE = {cfg.BossKind.TU1: (CoursePattern.KERNEL, CoursePattern.GABOR, CoursePattern.FOURIER, CoursePattern.MORPH),
               cfg.BossKind.TU2: (CoursePattern.JPEG, CoursePattern.REGIONS, CoursePattern.TEMPLATE, CoursePattern.WATERSHED),
               cfg.BossKind.TU3: (CoursePattern.KMEANS, CoursePattern.LATENT, CoursePattern.CLONES, CoursePattern.CAM)}
FINAL_COURSE = (CoursePattern.METEORS, CoursePattern.RASTER)
FINAL_DAMAGE_BY_PATTERN = {CoursePattern.FOURIER:30, CoursePattern.CLONES:28, CoursePattern.MASK:25,
                           CoursePattern.RASTER:32, CoursePattern.METEORS:38}
FIELD = Rect(cfg.PLAYFIELD_LEFT, cfg.PLAYFIELD_TOP, cfg.PLAYFIELD_WIDTH, cfg.PLAYFIELD_HEIGHT)
KERNEL_CELL = 36
KERNEL_GRID = 5
KERNEL_STEP = .30
KERNEL_WEIGHTS = (1,2,1,2,4,2,1,2,1)
KERNEL_TRAVEL = 420
JPEG_COLUMNS, JPEG_ROWS = 8, 5
JPEG_HOLD = 0.60
PIXEL_SIZE = 6
MESH_TRIANGLES = ((0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 5))
VERTEX_COLORS = ((255, 245, 120), (255, 66, 110), (70, 225, 255), (95, 255, 137), (175, 100, 255), (255, 145, 72))
METEOR_HOLD = 0.42
METEOR_FLIGHT = 0.66
# T07.0: tiempos absolutos desde la invocación, compartidos por dibujo y colisión.
SPHERE_START, SPHERE_END = 1.15, 3.80
CUBE_START, CUBE_END = 2.15, 4.45
PYRAMID_RISE, PYRAMID_DROP, PYRAMID_HIT, PYRAMID_END = 3.45, 4.05, 4.65, 5.45
OBJ_BUILD_START = .18
OBJ_BUILD_END = 1.08
OBJ_BEAM_RADIUS = 7.0



@dataclass(frozen=True)
class FloorTile:
    rect: Rect
    activation: float
    group: int


@dataclass(frozen=True)
class Fragment:
    rect: Rect
    color: tuple[int, int, int]
    order: float = 0.0


@dataclass(frozen=True)
class Impact:
    center: Vector2
    radius: int
    delay: float
    model: str = "sphere"
    angle: float = 0.0
    scale: float = 1.0


@dataclass
class CourseAttack:
    pattern: CoursePattern
    center: Vector2
    direction: int = 1
    age: float = 0.0
    hit: bool = False
    hit_count: int = 0
    next_hit_age: float = 0.0
    tiles: tuple[FloorTile, ...] = ()
    vertices: tuple[Vector2, ...] = ()
    fragments: tuple[Fragment, ...] = ()
    seeds: tuple[Vector2, ...] = ()
    impacts: tuple[Impact, ...] = ()
    origin: Vector2 | None = None
    meshes: tuple[tuple[Vector2, ...], ...] = ()
    kernel_areas: tuple[Rect, ...] = ()
    kernel_values: tuple[tuple[int, ...], ...] = ()
    z: float = 0.0
    angle: float = 0.0
    refuge: Rect | None = None
    heat_scales: tuple[float, ...] = ()
    owner: cfg.BossKind = cfg.BossKind.FINAL
    aim: Vector2 | None = None
    wave_variant: int = 0
    template_target: int = 0
    morph_shapes: tuple[int, ...] = ()
    cluster_points: tuple = ()
    cluster_frames: tuple = ()
    basins: tuple = ()

    @property
    def warning(self) -> float:
        return TIMING[self.pattern][0]

    @property
    def duration(self) -> float:
        return TIMING[self.pattern][1]

    @property
    def active(self) -> bool:
        return self.warning <= self.age < self.warning + self.duration

    @property
    def remaining(self) -> float:
        return max(0.0, self.warning + self.duration + (.3 if self.pattern == CoursePattern.CAM else 0) - self.age)

    @property
    def progress(self) -> float:
        return min(1.0, max(0.0, (self.age - self.warning) / self.duration))


def bounded_point(point, margin_x=90, margin_y=None):
    margin_y = margin_x if margin_y is None else margin_y
    return Vector2(max(FIELD.left+margin_x,min(point.x,FIELD.right-margin_x)),
                   max(FIELD.top+margin_y,min(point.y,FIELD.bottom-margin_y)))


def varied_points(rng, center, count, margin, separation, reach=330, exclude=()):
    # La primera región amenaza cerca del jugador; las otras varían independientemente.
    points=[]
    for i in range(count):
        best=None; best_gap=-1
        for _ in range(96):
            distance=rng.uniform(55,130) if i==0 else rng.uniform(100,reach)
            q=bounded_point(center+Vector2(distance,0).rotate(rng.uniform(0,360)),margin)
            gap=min((q.distance_to(p) for p in (*points,*exclude)),default=9999)
            if gap>best_gap: best,best_gap=q,gap
            if gap>=separation: break
        points.append(best)
    return tuple(points)


def begin_course(pattern: CoursePattern, position: Vector2, rng=None, origin=None, owner=cfg.BossKind.FINAL) -> CourseAttack:
    rng = rng or Random(42)
    center = Vector2(position)
    center.x = max(FIELD.left + 175, min(center.x, FIELD.right - 175))
    center.y = max(FIELD.top + 125, min(center.y, FIELD.bottom - 125))
    attack = CourseAttack(pattern, center, rng.choice((-1, 1)), origin=Vector2(origin) if origin is not None else center + (-235,0), owner=owner)
    if pattern == CoursePattern.FOURIER:
        attack.aim = Vector2(position)
        attack.wave_variant = rng.randrange(3)
        attack.angle = rng.uniform(-8,8)
    elif pattern == CoursePattern.KERNEL:
        size=KERNEL_GRID*KERNEL_CELL
        # Una matriz por franja, con un pasillo libre entre ellas.
        areas = []
        for column in range(3):
            left = FIELD.left + column * FIELD.width // 3 + 8
            right = FIELD.left + (column + 1) * FIELD.width // 3 - size - 8
            x = rng.randint(left, right)
            y = rng.randint(FIELD.top + 8, FIELD.bottom - size - 8)
            if left - 8 <= center.x < right + size + 8:
                x = max(left, min(right, round(center.x) - size // 2))
                y = max(FIELD.top + 8, min(FIELD.bottom - size - 8, round(center.y) - size // 2))
            areas.append(Rect(x, y, size, size))
        attack.kernel_areas=tuple(areas)
        attack.kernel_values=tuple(tuple(rng.randrange(1,10) for _ in range(KERNEL_GRID**2)) for _ in areas)
    elif pattern == CoursePattern.CAM:
        # Una fuente por sector con posición aleatoria y margen para el radio del mapa.
        radius = gaussian_radius(attack)
        attack.seeds = tuple(
            Vector2(rng.uniform(FIELD.left + col * FIELD.width / 3 + radius,
                                FIELD.left + (col + 1) * FIELD.width / 3 - radius),
                    rng.uniform(FIELD.top + row * FIELD.height / 2 + radius,
                                FIELD.top + (row + 1) * FIELD.height / 2 - radius))
            for row in range(2) for col in range(3)
        )
        attack.heat_scales = tuple(rng.uniform(.82, 1.12) for _ in attack.seeds)
    elif pattern == CoursePattern.GAUSSIAN:
        # Solapamiento suave con centros y amplitudes variables.
        attack.seeds = varied_points(rng, center, 3, 115, 235, 440)
        if any(a.distance_to(b)<220 for i,a in enumerate(attack.seeds) for b in attack.seeds[i+1:]):
            candidates=[Vector2(x,y) for x in (FIELD.left+115,FIELD.centerx,FIELD.right-115)
                        for y in (FIELD.top+115,FIELD.bottom-115)]
            first=min(candidates,key=lambda q:q.distance_squared_to(center))
            choices=[q for q in candidates if q.distance_to(first)>=235]
            second=rng.choice(choices)
            third=rng.choice([q for q in choices if q.distance_to(second)>=235])
            attack.seeds=(first,second,third)
        attack.heat_scales = tuple(rng.uniform(.82,1.12) for _ in attack.seeds)
    elif pattern == CoursePattern.JPEG:
        attack.refuge = make_refuge(position, rng)
        attack.tiles = jpeg_targets(attack.refuge)
    elif pattern == CoursePattern.RASTER:
        # Cuatro cuadrantes disjuntos. Ajustar uniformemente la malla rotada
        # al espacio disponible, incluyendo margen para fragmentos y aristas.
        meshes=[]
        offsets=((0,0),(-108,-55),(-65,-112),(27,-123),(115,-63),(126,32))
        for row in range(2):
            for col in range(2):
                left=FIELD.left+col*FIELD.width//2+16
                right=FIELD.left+(col+1)*FIELD.width//2-16
                top=FIELD.top+row*FIELD.height//2+16
                bottom=FIELD.top+(row+1)*FIELD.height//2-16
                angle=rng.uniform(0,360)
                rotated=tuple(Vector2(o).rotate(angle) for o in offsets)
                x0=min(v.x for v in rotated); x1=max(v.x for v in rotated)
                y0=min(v.y for v in rotated); y1=max(v.y for v in rotated)
                scale=min(rng.uniform(1.28,1.55),(right-left)/(x1-x0),(bottom-top)/(y1-y0))
                w=(x1-x0)*scale; h=(y1-y0)*scale
                x=rng.uniform(left,max(left,right-w))
                y=rng.uniform(top,max(top,bottom-h))
                mesh=tuple(Vector2(x+(v.x-x0)*scale,y+(v.y-y0)*scale) for v in rotated)
                meshes.append(mesh)
        attack.meshes=tuple(meshes); attack.vertices=tuple(v for m in meshes for v in m)
        attack.fragments=tuple(f for mesh in meshes for f in rasterize(mesh))
    elif pattern == CoursePattern.TEMPLATE:
        attack.template_target = rng.randrange(5)
        cells=[]
        for y in range(5):
            for x in range(8):
                a=FIELD.left+x*FIELD.width//8; b=FIELD.left+(x+1)*FIELD.width//8
                c=FIELD.top+y*FIELD.height//5; d=FIELD.top+(y+1)*FIELD.height//5
                cells.append(FloorTile(Rect(a,c,b-a,d-c),0,rng.randrange(5)))
        attack.tiles=tuple(cells)
    elif pattern == CoursePattern.GABOR:
        attack.seeds=(Vector2(FIELD.left+FIELD.width*.30,FIELD.centery),Vector2(FIELD.left+FIELD.width*.70,FIELD.centery))
        attack.angle=rng.uniform(-35,35)
    elif pattern == CoursePattern.MORPH:
        attack.seeds=varied_points(rng,center,3,100,205,440)
        attack.morph_shapes=tuple(rng.sample(range(3),3))
    elif pattern == CoursePattern.KMEANS:
        attack.cluster_points, attack.cluster_frames = build_clusters(rng, position)
    elif pattern == CoursePattern.WATERSHED:
        attack.basins = tuple(build_watershed(rng) for _ in range(2))
    elif pattern == CoursePattern.REGIONS:
        attack.seeds = varied_points(rng, center, 3, 100, 225, 440)
        attack.tiles = region_tiles(attack.seeds, center, rng)
    elif pattern == CoursePattern.METEORS:
        # Cinco anclajes dispersos, con las tres geometrías garantizadas.
        models=['sphere','cube','pyramid']+[rng.choice(('sphere','cube','pyramid')) for _ in range(2)]
        rng.shuffle(models)
        # Estratos 3x2 con jitter acotado: separación sin reintentos ni solapamiento de huellas.
        anchors=[Vector2(FIELD.left+FIELD.width*(c+.5)/3+rng.uniform(-38,38),
                         FIELD.top+FIELD.height*(r+.5)/2+rng.uniform(-26,26))
                 for r in range(2) for c in range(3)]
        rng.shuffle(anchors); points=anchors[:5]
        radii={'sphere':(41,47),'cube':(82,94),'pyramid':(66,76)}
        delays={'sphere':0.0,'cube':CUBE_START-SPHERE_START,'pyramid':PYRAMID_HIT-SPHERE_START}
        attack.aim=Vector2(position)
        attack.impacts=tuple(Impact(p,rng.randint(*radii[name]),delays[name],name,
                                    rng.uniform(0,360),rng.uniform(.92,1.08)) for p,name in zip(points,models))
    elif pattern == CoursePattern.MASK:
        # Geometría fija: ejes horizontal, vertical y diagonales.
        attack.angle = 0
        attack.wave_variant = rng.randrange(4)
    elif pattern == CoursePattern.CLONES:
        attack.seeds=varied_points(rng,center,3,55,115,320,exclude=(attack.origin,))
    elif pattern == CoursePattern.LATENT:
        attack.z=max(-1.8,min(1.8,rng.gauss(0,1)))
        attack.angle=rng.uniform(0,360)
    return attack


def wave_axis(attack):
    delta=(attack.aim if attack.aim is not None else attack.center)-attack.origin
    return delta.normalize() if delta.length_squared() else Vector2(1,0)


def wave_bands(attack: CourseAttack):
    """Ráfagas finitas; cada una converge en suma real. Mismas curvas para dibujo y colisión."""
    axis=wave_axis(attack)
    # Dos ráfagas: la segunda cubre una ruta de evasión, sin formar un muro.
    # El eje del abanico/cruce cambia entre lanzamientos reproducibles.
    spread=(0, 19, -19)[attack.wave_variant]
    volleys=((0.0,0),(.48,spread if spread else 13))
    bands=[]
    for delay,angle in volleys:
        seconds=max(0,attack.age-attack.warning)-delay
        if seconds<0 or seconds>2.05: continue
        direction=axis.rotate(angle); perp=direction.rotate(90)
        head=38+560*seconds; tail=max(8,head-245)
        xs=[tail+(head-tail)*i/48 for i in range(49)]
        blend=max(0,min(1,(seconds-.35)/.48)); blend=blend*blend*(3-2*blend)
        def low(x): return 27*sin(tau*x/205-seconds*4)
        def high(x): return 13*sin(tau*x/85-seconds*6+1.4)
        if blend<.999:
            for sign in (-1,1):
                pts=tuple(attack.origin+direction*x+perp*((low(x)+blend*high(x)) if sign==-1 else (high(x)+blend*low(x)))+perp*sign*(1-blend)*min(x*.16,38) for x in xs)
                bands.append((15 if sign==-1 else 11,pts))
        else:
            bands.append((17,tuple(attack.origin+direction*x+perp*(low(x)+high(x)) for x in xs)))
    return tuple(bands)


def kernel_window(attack: CourseAttack, progress: float, patch: int = 0) -> Rect:
    area=attack.kernel_areas[patch]
    # Nueve posiciones válidas. Al acabar, vuelve en sentido inverso sin saltar.
    steps=KERNEL_GRID-2; count=steps**2
    index=int(max(0,min(1,progress))*attack.duration/KERNEL_STEP + 1e-8)
    index%=2*(count-1)
    index=min(index,2*(count-1)-index)
    if patch%2: index=count-1-index
    row,col=divmod(index,steps)
    if row%2: col=steps-1-col
    if attack.direction<0: col=steps-1-col
    return Rect(area.x+col*KERNEL_CELL,area.y+row*KERNEL_CELL,3*KERNEL_CELL,3*KERNEL_CELL)


def kernel_response(attack: CourseAttack, progress: float, patch: int = 0) -> float:
    window=kernel_window(attack,progress,patch); area=attack.kernel_areas[patch]
    row=(window.y-area.y)//KERNEL_CELL; col=(window.x-area.x)//KERNEL_CELL
    return sum(attack.kernel_values[patch][(row+i//3)*KERNEL_GRID+col+i%3]*weight
               for i,weight in enumerate(KERNEL_WEIGHTS))/16


def kernel_trail(attack: CourseAttack) -> Rect:
    return Rect(0,0,0,0)


def gaussian_radius(attack: CourseAttack) -> int:
    return 108 if attack.pattern == CoursePattern.CAM else 110


def gaussian_intensity(attack, point):
    radius=gaussian_radius(attack); sigma=radius/2.5
    return max((weight*exp(-point.distance_squared_to(seed)/(2*sigma*sigma)) for seed,weight in zip(attack.seeds,attack.heat_scales or (1.,)*len(attack.seeds)) if point.distance_to(seed)<=radius),default=0.0)


def clone_beams(attack):
    return tuple((seed,seed+(attack.center-seed).normalize()*260) for seed in attack.seeds[:2] if (attack.center-seed).length_squared()>1e-6)


def clone_projectiles(attack):
    t=attack.progress
    shots=[]
    for a,b in clone_beams(attack):
        for i in range(4):
            p=t*1.55-i*.18
            if 0<=p<=1:
                shots.append(a.lerp(b,p))
    return tuple(shots)


def latent_points(attack, progress=None):
    t=attack.progress if progress is None else progress; z=attack.z+sin(t*tau)*.75
    return tuple(attack.origin+Vector2(1,0).rotate(attack.angle+i*22.5+j*20+t*110*z)*(35+t*(200+j*90))*(1+.19*sin(i*1.2+z)) for j in range(2) for i in range(16) if i%8 not in (0,1))


def jpeg_cell(col: int, row: int) -> Rect:
    left = FIELD.left + col * FIELD.width // JPEG_COLUMNS
    top = FIELD.top + row * FIELD.height // JPEG_ROWS
    right = FIELD.left + (col + 1) * FIELD.width // JPEG_COLUMNS
    bottom = FIELD.top + (row + 1) * FIELD.height // JPEG_ROWS
    return Rect(left, top, right - left, bottom - top)


def make_refuge(point, rng):
    # Refugio final rectangular, alcanzable desde la posición al anunciarse.
    safe=Rect(0,0,round(FIELD.width*.55),round(FIELD.height*.55))
    safe.center=bounded_point(Vector2(point)+Vector2(rng.uniform(-115,115),rng.uniform(-65,65)),safe.width/2+24,safe.height/2+20)
    return safe


JPEG_STAGES = (0.0, .75, 1.50)


def jpeg_refuge(attack, seconds=None):
    seconds=attack.age-attack.warning if seconds is None else seconds
    if seconds<0: return FIELD.copy()
    index=sum(seconds>=t for t in JPEG_STAGES)
    target=attack.refuge
    if index==3: return target.copy()
    fraction=index/3
    left=round(FIELD.left+(target.left-FIELD.left)*fraction)
    top=round(FIELD.top+(target.top-FIELD.top)*fraction)
    right=round(FIELD.right+(target.right-FIELD.right)*fraction)
    bottom=round(FIELD.bottom+(target.bottom-FIELD.bottom)*fraction)
    return Rect(left,top,right-left,bottom-top)


def border_strips(outer, inner):
    return tuple(r for r in (Rect(outer.left,outer.top,outer.width,inner.top-outer.top),
        Rect(outer.left,inner.bottom,outer.width,outer.bottom-inner.bottom),
        Rect(outer.left,inner.top,inner.left-outer.left,inner.height),
        Rect(inner.right,inner.top,outer.right-inner.right,inner.height)) if r.width>0 and r.height>0)


def jpeg_targets(refuge):
    # Los anillos no se solapan; cada etapa reduce el mismo rectángulo, sin reescalar el mundo.
    holder=CourseAttack(CoursePattern.JPEG,Vector2(refuge.center),refuge=refuge)
    tiles=[]; previous=FIELD.copy()
    for at in JPEG_STAGES:
        inner=jpeg_refuge(holder,at)
        tiles.extend(FloorTile(r,at,0) for r in border_strips(previous,inner)); previous=inner
    return tuple(tiles)


def rasterize(vertices: tuple[Vector2, ...]) -> tuple[Fragment, ...]:
    left = int(min(point.x for point in vertices)) // PIXEL_SIZE * PIXEL_SIZE
    top = int(min(point.y for point in vertices)) // PIXEL_SIZE * PIXEL_SIZE
    right = ceil(max(point.x for point in vertices))
    bottom = ceil(max(point.y for point in vertices))
    triangles = [(i, j, k, vertices[i], vertices[j] - vertices[i], vertices[k] - vertices[i])
                 for i, j, k in MESH_TRIANGLES]
    fragments = []
    for y in range(top, bottom, PIXEL_SIZE):
        for x in range(left, right, PIXEL_SIZE):
            pixel = Rect(x, y, PIXEL_SIZE, PIXEL_SIZE)
            sample = Vector2(pixel.center)
            for index,(i, j, k, origin, edge_u, edge_v) in enumerate(triangles):
                delta = sample - origin
                area = edge_u.cross(edge_v)
                u, v = delta.cross(edge_v) / area, edge_u.cross(delta) / area
                w = 1 - u - v
                if min(u, v, w) >= -1e-9:
                    a, b, c = VERTEX_COLORS[i], VERTEX_COLORS[j], VERTEX_COLORS[k]
                    color = tuple(round(w * low + u * mid + v * high) for low, mid, high in zip(a, b, c))
                    fragments.append(Fragment(pixel, color, (index + (y-top)/max(1,bottom-top))/len(triangles)))
                    break
    return tuple(fragments)


def raster_front(attack: CourseAttack) -> float:
    top = min(point.y for point in attack.vertices)
    bottom = max(point.y for point in attack.vertices)
    return top + (bottom - top) * min(1.0, attack.progress / 0.70)


def region_tiles(seeds, center, rng=None):
    rng=rng or Random(42); size=26; tiles=[]; claimed=set()
    def neighbors(q):
        x,y=q; return ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
    def valid(q): return FIELD.contains(Rect(q[0]*size,q[1]*size,size,size))
    def holes(cells):
        xs=[q[0] for q in cells]; ys=[q[1] for q in cells]
        x0,x1=min(xs)-1,max(xs)+1; y0,y1=min(ys)-1,max(ys)+1
        outside={(x0,y0)}; queue=deque(outside)
        while queue:
            for q in neighbors(queue.popleft()):
                if x0<=q[0]<=x1 and y0<=q[1]<=y1 and q not in cells and q not in outside:
                    outside.add(q); queue.append(q)
        return {(x,y) for x in range(x0,x1+1) for y in range(y0,y1+1)}-outside-cells
    starts=[(round(p.x/size),round(p.y/size)) for p in seeds]
    for group,start in enumerate(starts):
        if not valid(start) or start in claimed: continue
        reserved=set(starts)-{start}; cells={start}; order={start:0}
        target=rng.randrange(29,40)
        # Frontera irregular: sesgo de intensidad y distancia, sin rectángulos.
        while len(cells)<target:
            candidates={q for p in cells for q in neighbors(p) if valid(q) and q not in cells and q not in claimed and q not in reserved and abs(q[0]-start[0])+abs(q[1]-start[1])<=6}
            if not candidates: break
            ranked=sorted(candidates,key=lambda q: abs(q[0]-start[0])+abs(q[1]-start[1])+rng.random()*4)
            accepted=False
            for q in ranked:
                fill=holes(cells|{q}); additions={q}|fill
                if additions & (claimed|reserved) or any(not valid(v) for v in additions) or len(cells|additions)>target: continue
                depth=min(order[v] for v in neighbors(q) if v in cells)+1
                for v in additions: order[v]=depth
                cells.update(additions); accepted=True; break
            if not accepted: break
        # Orden temporal BFS: cada etapa permanece conectada. Rellenar cualquier
        # cavidad transitoria al mismo tiempo que se cierra su contorno.
        grown={start}; activation={start:0}; frontier=deque([start]); depth=0
        while frontier:
            depth+=1; layer=set()
            for _ in range(len(frontier)):
                for q in neighbors(frontier.popleft()):
                    if q in cells and q not in grown: layer.add(q)
            layer |= holes(grown|layer) & cells
            for q in sorted(layer): activation[q]=depth; frontier.append(q)
            grown.update(layer)
        maxdepth=max(activation.values(),default=1)
        for q in sorted(cells,key=lambda q:(activation[q],q)):
            claimed.add(q); tiles.append(FloorTile(Rect(q[0]*size,q[1]*size,size,size),activation[q]*min(.24,1.65/max(1,maxdepth)),group))
    return tuple(tiles)


def morph_tiles(attack):
    size=16; result=[]
    step=int(max(0,attack.age-attack.warning)/.15)%10
    r=step if step<=5 else 10-step
    if not attack.active: r=0
    for seed,shape in zip(attack.seeds,attack.morph_shapes):
        for x in range(-r,r+1):
            for y in range(-r,r+1):
                # Cruz iterada (rombo), cuadrado, disco digital.
                distance=(abs(x)+abs(y) if shape==0 else max(abs(x),abs(y)) if shape==1 else ceil((x*x+y*y)**.5))
                if distance==r:
                    rect=Rect(round(seed.x/size)*size+x*size,round(seed.y/size)*size+y*size,size,size)
                    if FIELD.contains(rect): result.append(rect)
    return result


def gabor_danger(attack,point):
    for i,seed in enumerate(attack.seeds):
        q=(point-seed).rotate(-(attack.angle+45*i+attack.progress*35*attack.direction))
        env=exp(-.5*((q.x/190)**2+(q.y/235)**2))
        if env>=.32 and cos(q.x*tau/120)>=.42: return True
    return False


def active_tile(attack: CourseAttack, tile: FloorTile) -> bool:
    seconds = attack.age - attack.warning
    if not attack.active or seconds < tile.activation:
        return False
    return True


def impact_age(attack: CourseAttack, impact: Impact) -> float:
    return attack.age - attack.warning - impact.delay


def impact_footprint(impact: Impact) -> tuple[Vector2, ...]:
    sides={'cube':4,'pyramid':3}.get(impact.model,0)
    # Huella estilizada de la proyección en el suelo, inscrita en el radio.
    angle=45 if sides==4 else -90
    return tuple(impact.center+Vector2(impact.radius,0).rotate(angle+i*360/sides) for i in range(sides))


def sphere_route(attack: CourseAttack, impact: Impact) -> tuple[Vector2, Vector2, Vector2]:
    """Trayectoria anunciada con una reflexión especular contra el borde interior."""
    target=attack.aim if attack.aim is not None else attack.center
    delta=target-impact.center
    direction=delta.normalize() if delta.length_squared()>1e-8 else Vector2(1,0).rotate(impact.angle)
    r=impact.radius+4
    lo=Vector2(FIELD.left+r,FIELD.top+r); hi=Vector2(FIELD.right-r,FIELD.bottom-r)
    start=impact.center
    def distances(pos,dir):
        return [(max(0,(hi[i]-pos[i])/dir[i]) if dir[i]>0 else max(0,(lo[i]-pos[i])/dir[i]))
                if abs(dir[i])>1e-8 else float('inf') for i in range(2)]
    limits=distances(start,direction); length=min(limits)
    bounce=start+direction*length
    reflected=Vector2(direction)
    for i in range(2):
        if abs(limits[i]-length)<1e-5: reflected[i]*=-1
    travel=min(160.0,min(distances(bounce,reflected)))
    return start,bounce,bounce+reflected*travel


def sphere_path(attack: CourseAttack, impact: Impact) -> tuple[Vector2, Vector2]:
    start,bounce,_=sphere_route(attack,impact)
    return start,bounce


def sphere_motion(attack: CourseAttack, impact: Impact):
    """Posición, eje de rodadura y ángulos antes/después del rebote."""
    a,b,c=sphere_route(attack,impact)
    l1=a.distance_to(b); l2=b.distance_to(c)
    t=max(0,min(1,(attack.age-SPHERE_START)/(SPHERE_END-SPHERE_START)))
    distance=t*(l1+l2)
    first=(b-a).normalize() if l1>1e-8 else Vector2(1,0)
    second=(c-b).normalize() if l2>1e-8 else first
    return (a+first*distance if distance<=l1 else b+second*(distance-l1),
            first,second,min(distance,l1),max(0,distance-l1))


def sphere_position(attack: CourseAttack, impact: Impact) -> Vector2:
    return sphere_motion(attack,impact)[0]


def cube_beams(impact: Impact) -> tuple[tuple[Vector2,Vector2], ...]:
    a,b,c,d=impact_footprint(impact)
    return ((a,c),(b,d),(a.lerp(b,.5),c.lerp(d,.5)))


def cube_beam_state(attack: CourseAttack, impact: Impact):
    """Tres pulsos: cada uno tiene aviso y ventana activa; colisión en la huella del volumen."""
    t=attack.age-CUBE_START
    if not 0<=t<CUBE_END-CUBE_START: return None,False
    period=(CUBE_END-CUBE_START)/3
    idx=min(2,int(t/period))
    return cube_beams(impact)[idx], t-idx*period>=.24


def pyramid_height(age: float) -> float:
    if age<PYRAMID_RISE: return 0.0
    if age<PYRAMID_DROP: return 115*(age-PYRAMID_RISE)/(PYRAMID_DROP-PYRAMID_RISE)
    if age<PYRAMID_HIT: return 115*(1-((age-PYRAMID_DROP)/(PYRAMID_HIT-PYRAMID_DROP))**2)
    return 0.0


def obj_hit(attack: CourseAttack, impact: Impact, point: Vector2, radius: float) -> bool:
    age=attack.age
    if impact.model=='sphere':
        return SPHERE_START<=age<SPHERE_END and sphere_position(attack,impact).distance_squared_to(point)<=(impact.radius+radius)**2
    if impact.model=='cube':
        beam,active=cube_beam_state(attack,impact)
        return bool(active and beam and distance_to_segment_squared(point,*beam)<=(OBJ_BEAM_RADIUS+radius)**2)
    return PYRAMID_HIT<=age<PYRAMID_END and touches_impact(impact,point,radius)


def touches_impact(impact: Impact, point: Vector2, radius: float) -> bool:
    vertices=impact_footprint(impact)
    if not vertices:
        return impact.center.distance_squared_to(point)<=(impact.radius+radius)**2
    edges=tuple(zip(vertices,vertices[1:]+vertices[:1]))
    crosses=[(b-a).cross(point-a) for a,b in edges]
    inside=min(crosses)>=-1e-8 or max(crosses)<=1e-8
    return inside or any(distance_to_segment_squared(point,a,b)<=radius**2 for a,b in edges)


def mask_sectors(attack: CourseAttack):
    """Ocho sectores fijos (X + cruz); solo avanza el color de peligro."""
    center=Vector2(FIELD.center)
    outer=(FIELD.width**2+FIELD.height**2)**.5*2
    elapsed=max(0,attack.age-attack.warning)
    step=min(3,int(elapsed/.9))
    index=(attack.wave_variant+attack.direction*step)%4
    next_index=(index+attack.direction)%4
    sectors=[]
    for i in range(8):
        a=Vector2(1,0).rotate(i*45-22.5); b=Vector2(1,0).rotate(i*45+22.5)
        state='red' if attack.active and i%4==index else 'warn' if i%4==(next_index if attack.active else index) else 'safe'
        sectors.append(((center,center+a*outer,center+b*outer),state))
    return tuple(sectors)


def touches_mask_polygon(point: Vector2, radius: float, vertices: tuple[Vector2, ...]) -> bool:
    edges=tuple(zip(vertices,vertices[1:]+vertices[:1]))
    crosses=[(b-a).cross(point-a) for a,b in edges]
    return (min(crosses)>=-1e-8 or max(crosses)<=1e-8
            or any(distance_to_segment_squared(point,a,b)<=radius**2 for a,b in edges))


def touches_rect(point: Vector2, radius: float, rect: Rect) -> bool:
    if not rect.width or not rect.height:
        return False
    distance_x = max(rect.left - point.x, point.x - rect.right, 0)
    distance_y = max(rect.top - point.y, point.y - rect.bottom, 0)
    return distance_x**2 + distance_y**2 <= radius**2


def swept_fourier_damage(attack,point,radius,previous_age):
    """Muestreo temporal sub-frame para reducir tunneling en fotogramas largos."""
    current=attack.age
    start=max(previous_age,attack.warning)
    if current<start: return 0.0
    count=max(1,ceil((current-start)*120))
    try:
        for i in range(count+1):
            attack.age=start+(current-start)*i/count
            damage=course_damage(attack,point,radius)
            if damage: return damage
        return 0.0
    finally:
        attack.age=current


def course_damage(attack: CourseAttack, point: Vector2, radius: float) -> float:
    if not attack.active:
        return 0.0
    damage = (FINAL_DAMAGE_BY_PATTERN.get(attack.pattern,TIMING[attack.pattern][2])
              if attack.owner == cfg.BossKind.FINAL else TIMING[attack.pattern][2])
    if attack.pattern == CoursePattern.FOURIER:
        for width,points in wave_bands(attack):
            if any(distance_to_segment_squared(point,a,b)<=(width+radius)**2 for a,b in zip(points,points[1:])): return damage
    elif attack.pattern == CoursePattern.KERNEL:
        windows=[kernel_window(attack,attack.progress,i) for i in range(len(attack.kernel_areas))]
        hits=[weight for window in windows for i,weight in enumerate(KERNEL_WEIGHTS) if touches_rect(point,radius,Rect(window.x+(i%3)*KERNEL_CELL,window.y+(i//3)*KERNEL_CELL,KERNEL_CELL,KERNEL_CELL))]
        if hits: return damage*(.5+.5*max(hits)/4)
    elif attack.pattern in (CoursePattern.GAUSSIAN,CoursePattern.CAM):
        intensity=gaussian_intensity(attack,point)
        if intensity >= (.45 if attack.pattern==CoursePattern.CAM else .22): return damage*intensity
    elif attack.pattern == CoursePattern.KMEANS:
        if any(point.distance_squared_to(p) <= (CLUSTER_POINT_RADIUS+radius)**2 for p,_ in cluster_projectiles(attack)): return damage
    elif attack.pattern == CoursePattern.WATERSHED:
        basin, live, _ = watershed_state(attack)
        if live and any(distance_to_segment_squared(point,a,b) <= (WATERSHED_WIDTH+radius)**2 for a,b in basin[2]): return damage
    elif attack.pattern == CoursePattern.TEMPLATE:
        if any(t.group==attack.template_target and touches_rect(point,radius,t.rect) for t in attack.tiles): return damage
    elif attack.pattern == CoursePattern.MORPH:
        if any(touches_rect(point,radius,r) for r in morph_tiles(attack)): return damage
    elif attack.pattern == CoursePattern.GABOR:
        if any(gabor_danger(attack,point+Vector2(x,y)) for x,y in ((0,0),(radius,0),(-radius,0),(0,radius),(0,-radius))): return damage
    elif attack.pattern == CoursePattern.RASTER:
        if any(f.order<=attack.progress/.72 and touches_rect(point,radius,f.rect) for f in attack.fragments): return damage
    elif attack.pattern == CoursePattern.METEORS:
        if any(obj_hit(attack,i,point,radius) for i in attack.impacts): return damage
    elif attack.pattern == CoursePattern.CLONES:
        if any(point.distance_squared_to(p)<=(radius+9)**2 for p in clone_projectiles(attack)): return damage
    elif attack.pattern == CoursePattern.LATENT:
        if any(point.distance_squared_to(p)<=(radius+7)**2 for p in latent_points(attack)): return damage
    elif attack.pattern == CoursePattern.MASK:
        if any(status=='red' and touches_mask_polygon(point,radius,poly) for poly,status in mask_sectors(attack)): return damage
    elif any(active_tile(attack,t) and touches_rect(point,radius,t.rect) for t in attack.tiles): return damage
    return 0.0


# K-means de coordenadas (x,y). Los datos originales no se desplazan durante el ajuste.
CLUSTER_POINT_RADIUS = 8
CLUSTER_RADIUS = 66  # Conservado para compatibilidad; ya no hay explosión.

def build_clusters(rng, player_position=None):
    # Muestreo estratificado de toda la arena: no aparecen encima del jugador.
    points=[]
    for row in range(4):
        for col in range(8):
            x=FIELD.left+FIELD.width*(col+.5)/8
            y=FIELD.top+FIELD.height*(row+.5)/4
            p=Vector2(x+rng.uniform(-38,38),y+rng.uniform(-36,36))
            if player_position is None or p.distance_to(player_position)>85: points.append(p)
    centers=tuple(points[i].copy() for i in rng.sample(range(len(points)),3))
    frames=[]
    for _ in range(3):
        labels=tuple(min(range(3),key=lambda j:p.distance_squared_to(centers[j])) for p in points)
        frames.append((centers,labels))
        centers=tuple(sum((p for p,l in zip(points,labels) if l==j),Vector2())/labels.count(j) if j in labels else centers[j].copy() for j in range(3))
    labels=tuple(min(range(3),key=lambda j:p.distance_squared_to(centers[j])) for p in points)
    frames.append((centers,labels))
    return tuple(points),tuple(frames)

def cluster_projectiles(attack, age=None):
    age=attack.age if age is None else age
    t=max(0,min(1,(age-attack.warning)/attack.duration))
    centers,labels=attack.cluster_frames[-1]
    # Los datos permanecen fijos durante K-means; esta atracción es la animación.
    return tuple((p.lerp(centers[j],t*t*(3-2*t)),j) for p,j in zip(attack.cluster_points,labels))

def swept_cluster_damage(attack,point,radius,previous_age):
    if not attack.active: return 0.0
    before=cluster_projectiles(attack,max(previous_age,attack.warning))
    now=cluster_projectiles(attack)
    if any(distance_to_segment_squared(point,a,b)<=(radius+CLUSTER_POINT_RADIUS)**2 for (a,_),(b,_) in zip(before,now)):
        return TIMING[CoursePattern.KMEANS][2]
    return 0.0

# Watershed por marcadores sobre un relieve digital: inundación prioritaria por
# altura máxima del camino, con distancia geodésica para desempatar mesetas.
WATERSHED_WIDTH=6
WS_COLS,WS_ROWS=36,19

def build_watershed(rng):
    w,h=WS_COLS,WS_ROWS
    relief=[]
    phase=rng.uniform(0,tau)
    for y in range(h):
        for x in range(w):
            relief.append(round(35+12*sin(x*.26+y*.21+phase)+10*cos(y*.42-x*.19+phase)+rng.randrange(7)))
    markers=[]
    for row in range(2):
        for col in range(3):
            x=rng.randrange(col*12+2,col*12+10)
            y=rng.randrange(row*9+1,row*9+8)
            markers.append(y*w+x)
    labels=[-1]*(w*h); levels=[None]*(w*h); heap=[]
    for i,k in enumerate(markers):
        labels[k]=i; levels[k]=(-1,0)
        heappush(heap,(-1,0,i,k))
    marker_set=set(markers)
    while heap:
        height,dist,label,k=heappop(heap)
        if levels[k]!=(height,dist) or labels[k]!=label: continue
        x,y=k%w,k//w
        for nx,ny in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            if not (0<=nx<w and 0<=ny<h): continue
            n=ny*w+nx
            if n in marker_set: continue
            key=(max(height,relief[n]),dist+1)
            if levels[n] is None or key<levels[n]:
                levels[n]=key; labels[n]=label; heappush(heap,(*key,label,n))
    def corner(x,y): return Vector2(FIELD.left+FIELD.width*x/w,FIELD.top+FIELD.height*y/h)
    edges=[]
    for y in range(h):
        for x in range(w):
            k=y*w+x
            if x+1<w and labels[k]!=labels[k+1]: edges.append((corner(x+1,y),corner(x+1,y+1)))
            if y+1<h and labels[k]!=labels[k+w]: edges.append((corner(x,y+1),corner(x+1,y+1)))
    # Rangos de inundación para mostrar la aparición progresiva de cuencas.
    order=sorted(range(w*h),key=lambda k:levels[k]); ranks=[0]*(w*h)
    for i,k in enumerate(order): ranks[k]=i/(w*h-1)
    return tuple(labels),tuple(ranks),tuple(edges),tuple(corner(k%w+.5,k//w+.5) for k in markers)

def watershed_state(attack):
    # Dos inundaciones de 1.2 s, con aviso de frontera antes del daño.
    if attack.age < 2.35:
        return attack.basins[0], 1.7 <= attack.age < 2.35, min(1, attack.age / 1.2)
    local = attack.age - 2.35
    return attack.basins[1], 1.45 <= local < 2.35, min(1, local / 1.2)
