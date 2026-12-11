from dataclasses import dataclass
from enum import StrEnum
from math import ceil, exp, sin, cos, tau
from random import Random
from collections import deque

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
    LATENT = "Espacio latente · z"


# Aviso, ventana activa y HP antes de la protección de la pechera.
TIMING = {
    CoursePattern.FOURIER: (1.05, 2.55, 19),
    CoursePattern.KERNEL: (1.0, 4.8, 15),
    CoursePattern.GAUSSIAN: (1.0, 2.0, 20),
    CoursePattern.CAM: (3.0, 1.2, 20),
    CoursePattern.JPEG: (1.65, 2.6, 12),
    CoursePattern.RASTER: (1.65, 2.0, 20),
    CoursePattern.REGIONS: (1.15, 2.3, 17),
    CoursePattern.METEORS: (1.15, 5.10, 22),
    CoursePattern.MASK: (1.1, 1.65, 16),
    CoursePattern.CLONES: (1.15, 1.8, 19),
    CoursePattern.LATENT: (0.95, 2.4, 17),
}
PARTIAL_COURSE = (CoursePattern.FOURIER, CoursePattern.CLONES, CoursePattern.MASK)
MINI_COURSE = {cfg.BossKind.TU1: (CoursePattern.KERNEL, CoursePattern.GAUSSIAN),
               cfg.BossKind.TU2: (CoursePattern.FOURIER, CoursePattern.JPEG, CoursePattern.REGIONS),
               cfg.BossKind.TU3: (CoursePattern.LATENT, CoursePattern.CLONES, CoursePattern.MASK, CoursePattern.CAM)}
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
        for column in range(4):
            left = FIELD.left + column * FIELD.width // 4 + 8
            right = FIELD.left + (column + 1) * FIELD.width // 4 - size - 8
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
        # Una malla por cuadrante, con variación en posición, giro y tamaño.
        anchors = [Vector2(FIELD.left + (col + rng.uniform(.40, .60)) * FIELD.width / 2,
                           FIELD.top + (row + rng.uniform(.42, .58)) * FIELD.height / 2)
                   for row in range(2) for col in range(2)]
        meshes=[]
        for anchor in anchors:
            angle=rng.uniform(0,360)
            scale=rng.uniform(1.28,1.55)
            offsets=((0,0),(-108,-55),(-65,-112),(27,-123),(115,-63),(126,32))
            mesh=tuple(anchor+(Vector2(o)*scale).rotate(angle) for o in offsets)
            # Trasladar el abanico completo dentro del piso, sin deformar caras.
            dx=max(0,FIELD.left+8-min(v.x for v in mesh))-max(0,max(v.x for v in mesh)-FIELD.right+8)
            dy=max(0,FIELD.top+8-min(v.y for v in mesh))-max(0,max(v.y for v in mesh)-FIELD.bottom+8)
            meshes.append(tuple(v+(dx,dy) for v in mesh))
        attack.meshes=tuple(meshes); attack.vertices=tuple(v for m in meshes for v in m)
        attack.fragments=tuple(f for mesh in meshes for f in rasterize(mesh))
    elif pattern == CoursePattern.REGIONS:
        attack.seeds = varied_points(rng, center, rng.choice((3,4)), 85, 175, 350)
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
        attack.tiles=tuple(FloorTile(jpeg_cell(c,r), .0, (c+2*r+attack.direction)%4) for r in range(JPEG_ROWS) for c in range(JPEG_COLUMNS))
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
    # BFS de cuatro vecinos, campo de intensidad reproducible y límite global.
    for group,seed in enumerate(seeds):
        start=(round(seed.x/size),round(seed.y/size)); queue=deque([(start,0)]); visited={start}; count=0
        while queue and count<42 and len(tiles)<int(FIELD.width*FIELD.height*.22/(size*size)):
            (c,r),depth=queue.popleft(); rect=Rect(c*size,r*size,size,size)
            if (c,r) in claimed or not FIELD.contains(rect): continue
            if depth and (depth>5 or rng.random()<.18): continue
            claimed.add((c,r)); count+=1; tiles.append(FloorTile(rect,depth*.24,group))
            for n in ((c+1,r),(c-1,r),(c,r+1),(c,r-1)):
                if n not in visited: visited.add(n); queue.append((n,depth+1))
    return tuple(tiles)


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
    elif attack.pattern == CoursePattern.RASTER:
        if any(f.order<=attack.progress/.72 and touches_rect(point,radius,f.rect) for f in attack.fragments): return damage
    elif attack.pattern == CoursePattern.METEORS:
        if any(obj_hit(attack,i,point,radius) for i in attack.impacts): return damage
    elif attack.pattern == CoursePattern.CLONES:
        if any(point.distance_squared_to(p)<=(radius+9)**2 for p in clone_projectiles(attack)): return damage
    elif attack.pattern == CoursePattern.LATENT:
        if any(point.distance_squared_to(p)<=(radius+7)**2 for p in latent_points(attack)): return damage
    elif attack.pattern == CoursePattern.MASK:
        if any(t.group==1 and active_tile(attack,t) and touches_rect(point,radius,t.rect) for t in attack.tiles): return damage
    elif any(active_tile(attack,t) and touches_rect(point,radius,t.rect) for t in attack.tiles): return damage
    return 0.0
