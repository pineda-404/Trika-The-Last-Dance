from functools import lru_cache
from math import exp, sin, tau, cos, pi
from pathlib import Path
from io import BytesIO

import pygame
from pygame import Vector2, Vector3

from game import config as cfg
from game.course_attacks import FIELD, JPEG_COLUMNS, JPEG_HOLD, JPEG_ROWS, KERNEL_CELL, KERNEL_GRID, MESH_TRIANGLES
from game.course_attacks import METEOR_FLIGHT, METEOR_HOLD, VERTEX_COLORS
from game.course_attacks import (SPHERE_START, SPHERE_END, CUBE_START, CUBE_END, PYRAMID_RISE,
    PYRAMID_DROP, PYRAMID_HIT, PYRAMID_END, OBJ_BEAM_RADIUS, sphere_path, sphere_route, sphere_motion, sphere_position, OBJ_BUILD_START, OBJ_BUILD_END,
    cube_beams, cube_beam_state, pyramid_height)
from game.course_attacks import CourseAttack, CoursePattern, active_tile, gaussian_radius, impact_age, jpeg_cell
from game.course_attacks import kernel_trail, kernel_window, raster_front, wave_bands, wave_axis, clone_beams, clone_projectiles, latent_points, kernel_response, KERNEL_WEIGHTS, jpeg_refuge, JPEG_STAGES, border_strips, impact_footprint


ROCK_VERTICES = tuple(Vector3(vertex) for vertex in (
    (-1.1, 0, 0), (0.88, 0.06, 0.09), (-0.15, -1.1, 0),
    (0.1, 0.92, -0.12), (0.2, 0.14, 1.0), (-0.14, -0.16, -0.9),
))
ROCK_FACES = ((2, 1, 4), (1, 3, 4), (3, 0, 4), (0, 2, 4),
              (1, 2, 5), (3, 1, 5), (0, 3, 5), (2, 0, 5))
ROCK_LIGHT = Vector3(-0.48, -0.58, 0.65).normalize()


@lru_cache(maxsize=40)
def gaussian_glow(radius: int, active: bool) -> pygame.Surface:
    glow = pygame.Surface((2 * radius + 2, 2 * radius + 2), pygame.SRCALPHA)
    for ring in range(radius, 0, -1):
        alpha = round((195 if active else 73) * exp(-2 * (ring / radius)**2))
        pygame.draw.circle(glow, (238, 117, 205, alpha), (radius + 1, radius + 1), ring)
    return glow


def draw_course(screen: pygame.Surface, attack: CourseAttack, debug: bool = False) -> None:
    previous_clip = screen.get_clip()
    screen.set_clip(previous_clip.clip(FIELD))
    try:
        if attack.pattern == CoursePattern.FOURIER:
            draw_fourier(screen, attack, debug)
        elif attack.pattern == CoursePattern.KERNEL:
            draw_kernel(screen, attack, debug)
        elif attack.pattern in (CoursePattern.GAUSSIAN,CoursePattern.CAM):
            draw_gaussian(screen, attack, debug)
        elif attack.pattern == CoursePattern.JPEG:
            draw_jpeg(screen, attack, debug)
        elif attack.pattern == CoursePattern.RASTER:
            if not attack.active:
                r=round(40+8*sin(attack.age*8))
                pygame.draw.circle(screen,(78,48,108),attack.origin,r,4)
                pygame.draw.circle(screen,(204,168,255),attack.origin,r,2)
            draw_raster(screen, attack, debug)
        elif attack.pattern == CoursePattern.REGIONS:
            draw_regions(screen, attack, debug)
        elif attack.pattern == CoursePattern.METEORS:
            draw_meteors(screen, attack, debug)
        elif attack.pattern == CoursePattern.MASK:
            draw_mask(screen, attack, debug)
        elif attack.pattern == CoursePattern.CLONES:
            draw_clones(screen, attack, debug)
        elif attack.pattern == CoursePattern.LATENT:
            draw_latent(screen, attack, debug)
    finally:
        screen.set_clip(previous_clip)


def draw_fourier(screen, attack, debug):
    if attack.age<0: return
    bands=wave_bands(attack)
    if not attack.active:
        axis=wave_axis(attack)
        for angle in (0,(0,19,-19)[attack.wave_variant] or 13):
            direction=axis.rotate(angle)
            for x in range(28,850,32):
                a=attack.origin+direction*x; b=a+direction*15
                pygame.draw.line(screen,(110,146,170),a,b,2)
    layer=pygame.Surface(screen.get_size(),pygame.SRCALPHA)
    palette={15:(76,230,255),11:(212,92,255),17:(255,211,103)}
    for radius,points in bands:
        color=palette[radius]
        for width,alpha in ((radius*4,22),(radius*2,115)):
            pygame.draw.lines(layer,(*color,alpha if attack.active else alpha//3),False,points,width)
    screen.blit(layer,(0,0))
    for radius,points in bands:
        color=palette[radius]
        if attack.active:
            # El contorno separa la onda del fondo. La punta marca el frente que avanza.
            pygame.draw.lines(screen, (27, 31, 49), False, points, 12)
            pygame.draw.lines(screen, color, False, points, 8)
            pygame.draw.aalines(screen, (255, 248, 230), False, points)
            forward = (points[-1] - points[0]).normalize()
            side = forward.rotate(90)
            head = points[-1]
            marker = (head + forward * 7, head - forward * 7 + side * 7,
                      head - forward * 7 - side * 7)
            pygame.draw.polygon(screen, (255, 248, 230), marker)
            pygame.draw.polygon(screen, (27, 31, 49), marker, 2)
        else:
            pygame.draw.lines(screen, color, False, points, 2)
        if debug:
            for a,b in zip(points,points[1:]):
                if a==b: continue
                normal=(b-a).normalize().rotate(90)*radius
                pygame.draw.line(screen,(255,245,188),a+normal,b+normal)
                pygame.draw.line(screen,(255,245,188),a-normal,b-normal)


def draw_kernel(screen,attack,debug):
    font=pygame.font.Font(None,19); small=pygame.font.Font(None,17)
    for patch,area in enumerate(attack.kernel_areas):
        window=kernel_window(attack,attack.progress,patch)
        for r in range(KERNEL_GRID):
            for c in range(KERNEL_GRID):
                rect=pygame.Rect(area.x+c*KERNEL_CELL,area.y+r*KERNEL_CELL,KERNEL_CELL,KERNEL_CELL)
                value=attack.kernel_values[patch][r*KERNEL_GRID+c]
                if window.contains(rect):
                    k=((rect.y-window.y)//KERNEL_CELL)*3+(rect.x-window.x)//KERNEL_CELL
                    weight=KERNEL_WEIGHTS[k]
                    color=(112+weight*24,61+weight*24,65) if attack.active else (79,66,64)
                    pygame.draw.rect(screen,color,rect)
                    text=small.render(f'{value}×{weight}',True,(255,245,192))
                else:
                    pygame.draw.rect(screen,(33,47,60),rect)
                    text=font.render(str(value),True,(175,196,208))
                pygame.draw.rect(screen,(118,145,165),rect,1)
                screen.blit(text,text.get_rect(center=rect.center))
        pygame.draw.rect(screen,(43,29,38),area,4)
        pygame.draw.rect(screen,(255,226,158),area,1)
        pygame.draw.rect(screen,(255,211,112),window,3)


CAM_PALETTE = (
    (0.0, (18, 34, 132)), (.06, (31, 71, 225)), (.20, (23, 197, 245)),
    (.45, (52, 231, 135)), (.72, (255, 236, 65)), (1.0, (237, 57, 32)),
    (1.4, (202, 32, 39)),
)


def cam_color(strength):
    for (low, first), (high, second) in zip(CAM_PALETTE, CAM_PALETTE[1:]):
        if strength <= high:
            return pygame.Color(first).lerp(second, (strength - low) / (high - low))
    return pygame.Color(CAM_PALETTE[-1][1])


@lru_cache(maxsize=6)
def activation_surface(seeds, scales, radius, cam):
    base = pygame.Surface(FIELD.size, pygame.SRCALPHA)
    rings = []
    for (x, y), weight in zip(seeds, scales):
        center = (round(x - FIELD.left), round(y - FIELD.top))
        for r in range(round(radius), 0, -2):
            strength = weight * exp(-0.5 * (2.5 * r / radius)**2)
            if cam:
                rings.append((strength, center, r))
                continue
            else:
                strength = min(1, strength)
                color = pygame.Color(102, 74, 175).lerp((184, 119, 239), strength)
            color.a = round(215 * strength)
            pygame.draw.circle(base, color, center, r)
    for strength, center, r in sorted(rings):
        color = cam_color(strength)
        color.a = round(190 * min(1, strength / .24))
        pygame.draw.circle(base, color, center, r)
    outline=pygame.Surface(FIELD.size,pygame.SRCALPHA)
    from math import sqrt, log
    threshold=.45 if cam else .22
    for (x,y),weight in zip(seeds,scales):
        if weight<=threshold: continue
        r=min(radius,round(radius/2.5*sqrt(2*log(weight/threshold))))
        center=(round(x-FIELD.left),round(y-FIELD.top))
        pygame.draw.circle(outline,(38,27,57,220),center,r,5)
        pygame.draw.circle(outline,(247,182,111,235) if cam else (194,143,245,235),center,r,2)
    return base,outline


def draw_gaussian(screen,attack,debug):
    cam=attack.pattern==CoursePattern.CAM
    seeds=tuple((p.x,p.y) for p in attack.seeds)
    field,outline=activation_surface(seeds,attack.heat_scales or (1.,)*len(seeds),gaussian_radius(attack),cam)
    def show(surface,alpha,area=None):
        image=surface.copy(); image.set_alpha(max(0,min(255,round(alpha))))
        screen.blit(image,FIELD.topleft,area)
    if cam and not attack.active and attack.age<attack.warning:
        # Desde el primer fotograma el contorno completo anuncia TODAS las zonas.
        show(field,70); show(outline,130)
        fraction=max(0,min(1,(attack.age-.4)/2.2))
        height=round(FIELD.height*fraction)
        if height:
            region=pygame.Rect(0,0,FIELD.width,height)
            show(field,210,region); show(outline,210,region)
        if .4<=attack.age<2.6:
            y=FIELD.top+height
            pygame.draw.line(screen,(100,233,255),(FIELD.left,y),(FIELD.right,y),3)
    elif attack.active:
        show(field,235); show(outline,255)
    elif cam and attack.age>=attack.warning:
        fade=max(0,min(1,attack.remaining/.3)); show(field,235*fade); show(outline,255*fade)
    else:
        show(field,85+70*min(1,attack.age/attack.warning)); show(outline,160)
    if debug:
        for seed in attack.seeds: pygame.draw.circle(screen,(255,230,130),seed,4)


@lru_cache(maxsize=16)
def jpeg_background(path,quality,size):
    image = pygame.image.load(path)
    scale = max(2, 25 - quality)
    small = pygame.transform.smoothscale(image, (size[0] // scale, size[1] // scale))
    buffer = BytesIO()
    pygame.image.save(small, buffer, "stage.jpg")
    buffer.seek(0)
    return pygame.transform.scale(pygame.image.load(buffer, "stage.jpg"), size)


def draw_jpeg(screen,attack,debug):
    # El mapa permanece a escala original. El refugio se contrae por los cuatro lados.
    name={cfg.BossKind.TU1:'biblioteca',cfg.BossKind.TU2:'laboratorio',cfg.BossKind.TU3:'pasillo',cfg.BossKind.FINAL:'salon'}[attack.owner]
    path=Path(__file__).resolve().parent.parent/'assets'/'backgrounds'/f'{name}.png'
    sec=attack.age-attack.warning
    safe=jpeg_refuge(attack); stage=sum(sec>=t for t in JPEG_STAGES)
    strips=border_strips(FIELD,safe)
    if path.exists() and strips:
        degraded=jpeg_background(str(path),[18,12,5,2][stage],screen.get_size())
        for rect in strips: screen.blit(degraded,rect.topleft,rect)
    layer=pygame.Surface(screen.get_size(),pygame.SRCALPHA)
    for rect in strips:
        pygame.draw.rect(layer,(176,32,58,115),rect)
        # Bloques de artefactos en los bordes activos, sin ocultar el escenario.
        for y in range(rect.top,rect.bottom,32):
            for x in range(rect.left,rect.right,32):
                cell=pygame.Rect(x,y,min(32,rect.right-x),min(32,rect.bottom-y))
                if (x//32+2*y//32)%3==0: pygame.draw.rect(layer,(255,109,104,38),cell)
        pygame.draw.rect(layer,(249,88,113,180),rect,2)
    next_at=next((v for v in JPEG_STAGES if v>sec),None)
    if next_at is not None:
        upcoming=jpeg_refuge(attack,next_at)
        for rect in border_strips(safe,upcoming): pygame.draw.rect(layer,(241,181,85,46),rect)
        pygame.draw.rect(layer,(255,216,124,210),upcoming,3)
    screen.blit(layer,(0,0))
    pygame.draw.rect(screen,(95,249,181),safe,3)
    pygame.draw.rect(screen,(160,230,211),attack.refuge,1)
    label=pygame.font.Font(None,24).render('REFUGIO FINAL · COMPRESIÓN '+str(stage)+'/3',True,(170,255,213))
    screen.blit(label,label.get_rect(midtop=(attack.refuge.centerx,attack.refuge.top+6)))


def draw_raster(screen,attack,debug):
    progress=attack.age/attack.warning
    if attack.active:
        for f in attack.fragments:
            if f.order<=attack.progress/.72:
                pygame.draw.rect(screen,f.color,f.rect)
                if debug: pygame.draw.rect(screen,(255,245,188),f.rect,1)
    for vertices in attack.meshes:
        for i,j,k in MESH_TRIANGLES:
            stage=.28+.10*(j-1)
            if progress>=stage:
                amount=min(1,(progress-stage)/.15)
                for a,b in ((i,j),(j,k),(k,i)):
                    draw_mesh_edge(screen,vertices[a],vertices[a].lerp(vertices[b],amount),(240,220,255))
        for index,(point,color) in enumerate(zip(vertices,VERTEX_COLORS)):
            if progress>=index*.045:
                pygame.draw.circle(screen,(38,27,65),point,9); pygame.draw.circle(screen,color,point,6)
                pygame.draw.circle(screen,(255,255,255),point,2)


def draw_mesh_edge(screen: pygame.Surface, start: Vector2, end: Vector2, color: tuple[int, int, int]) -> None:
    pygame.draw.line(screen, (43, 33, 67), start, end, 4)
    pygame.draw.aaline(screen, color, start, end)


def draw_regions(screen: pygame.Surface, attack: CourseAttack, debug: bool) -> None:
    colors = ((193, 140, 244), (255, 133, 114), (113, 211, 235), (250, 195, 100))
    seconds=attack.age-attack.warning
    active = {tile.rect.topleft: tile.group for tile in attack.tiles if active_tile(attack, tile)}
    upcoming = {tile.rect.topleft: tile.group for tile in attack.tiles
                if tile.rect.topleft not in active and tile.activation <= max(0,seconds+.30)}
    def edges(rect):
        return ((-1,0,rect.topleft,rect.bottomleft),(1,0,rect.topright,rect.bottomright),
                (0,-1,rect.topleft,rect.topright),(0,1,rect.bottomleft,rect.bottomright))
    # Primero el relleno, luego las fronteras: ninguna celda vecina tapa el contorno.
    layer=pygame.Surface(screen.get_size(),pygame.SRCALPHA)
    for tile in attack.tiles:
        rect=tile.rect; color=colors[tile.group]
        if rect.topleft in active:
            pygame.draw.rect(layer,(*color,158),rect)
        elif rect.topleft in upcoming:
            pygame.draw.rect(layer,(255,222,130,58),rect)
        else:
            pygame.draw.rect(layer,(*color,65),rect,1)
    screen.blit(layer,(0,0))
    for tile in attack.tiles:
        rect=tile.rect; color=colors[tile.group]
        if rect.topleft in active:
            for dx,dy,start,end in edges(rect):
                if active.get((rect.x+dx*rect.width,rect.y+dy*rect.height))!=tile.group or debug:
                    pygame.draw.line(screen,(33,25,44),start,end,7)
                    pygame.draw.line(screen,color,start,end,3)
        elif rect.topleft in upcoming:
            # Contorno discontinuo de las celdas que realmente se activarán a continuación.
            for dx,dy,start,end in edges(rect):
                if (rect.x+dx*rect.width,rect.y+dy*rect.height) in upcoming: continue
                a,b=Vector2(start),Vector2(end); axis=b-a
                for k in (0,.50):
                    q=a+axis*k; r=a+axis*(k+.30)
                    pygame.draw.line(screen,(38,30,34),q,r,6)
                    pygame.draw.line(screen,(255,234,155),q,r,3)
    for seed,color in zip(attack.seeds,colors):
        pygame.draw.circle(screen,(41,30,52),seed,9)
        pygame.draw.circle(screen,color,seed,8,2)
        pygame.draw.circle(screen,(255,239,219),seed,3)


@lru_cache(maxsize=8)
def load_obj(name):
    path=Path(__file__).resolve().parent.parent/'assets'/'models'/f'{name}.obj'
    vertices=[]; faces=[]
    for line in path.read_text().splitlines():
        parts=line.split()
        if not parts: continue
        if parts[0]=='v': vertices.append(Vector3(*map(float,parts[1:4])))
        elif parts[0]=='f':
            ids=[int(v.split('/')[0])-1 for v in parts[1:]]
            faces.extend((ids[0],ids[i],ids[i+1]) for i in range(1,len(ids)-1))
    return tuple(vertices),tuple(faces)


def draw_rock(screen,center,scale,angle,name='sphere',solidity=1.0,build=1.0):
    source,faces=load_obj(name)
    vertices=tuple(v.rotate_x(angle*.71).rotate_y(angle).rotate_z(-18) for v in source)
    def project(v):
        return center+Vector2(v.x,v.y)*(scale/(1-v.z*.13))
    tint={'sphere':(170,226,240),'cube':(193,209,255),'pyramid':(255,217,151)}[name]
    mesh_center=sum(vertices,Vector3())/len(vertices)
    cutoff=max(v.y for v in vertices)-(max(v.y for v in vertices)-min(v.y for v in vertices))*max(0,min(1,build))
    # Cortar cada triángulo por el plano ascendente: no aparece una cara completa de golpe.
    for i,j,k in sorted(faces,key=lambda f:sum(vertices[n].z for n in f)):
        cross=(vertices[j]-vertices[i]).cross(vertices[k]-vertices[i])
        if cross.length_squared()<1e-10: continue
        normal=cross.normalize()
        if normal.dot((vertices[i]+vertices[j]+vertices[k])/3-mesh_center)<0: normal=-normal
        if normal.z<=0: continue
        light=max(0,normal.dot(ROCK_LIGHT))
        color=tuple(round(c*(.66+.34*light)) for c in tint)
        poly=[vertices[i],vertices[j],vertices[k]]; clipped=[]
        for a,b in zip(poly,poly[1:]+poly[:1]):
            if a.y>=cutoff: clipped.append(a)
            if (a.y>=cutoff)!=(b.y>=cutoff):
                clipped.append(a.lerp(b,(cutoff-a.y)/(b.y-a.y)))
        if len(clipped)<3: continue
        tri=[project(v) for v in clipped]
        pygame.draw.polygon(screen,(*color,round(55+200*solidity)),tri)
        pygame.draw.aalines(screen,(35,49,77,255),True,tri)


def draw_footprint(surface,impact,color,width=0):
    vertices=impact_footprint(impact)
    if vertices: pygame.draw.polygon(surface,color,vertices,width)
    else: pygame.draw.circle(surface,color,impact.center,impact.radius,width)


def draw_meteors(screen,attack,debug):
    age=attack.age
    if age<0: return
    layer=pygame.Surface(screen.get_size(),pygame.SRCALPHA)
    # Los marcadores y rutas se anuncian juntos, con geometría que coincide con el peligro.
    for impact in attack.impacts:
        name=impact.model
        end={'sphere':SPHERE_END,'cube':CUBE_END,'pyramid':PYRAMID_END}[name]
        if age>=end: continue
        tint={'sphere':(123,225,244),'cube':(170,180,255),'pyramid':(255,212,131)}[name]
        if name=='sphere':
            start,finish=sphere_path(attack,impact)
            if age<SPHERE_START:
                pygame.draw.line(layer,(*tint,36),start,finish,impact.radius*2)
                pygame.draw.line(layer,(*tint,190),start,finish,2)
                rebound=sphere_route(attack,impact)[2]
                pygame.draw.line(layer,(*tint,36),finish,rebound,impact.radius*2)
                pygame.draw.line(layer,(*tint,190),finish,rebound,2)
                delta=finish-start
                if delta.length_squared()>1:
                    unit=delta.normalize()
                    for j in range(1,int(delta.length()/38)+1):
                        q=start+unit*(j*38)
                        pygame.draw.lines(layer,(*tint,220),False,(q-unit*10+unit.rotate(90)*7,q,q-unit*10-unit.rotate(90)*7),2)
            pos=sphere_position(attack,impact)
            pygame.draw.circle(layer,(*tint,45),pos,impact.radius)
            pygame.draw.circle(layer,(*tint,220),pos,impact.radius,2)
        else:
            draw_footprint(layer,impact,(*tint,46 if name=='cube' or age<PYRAMID_HIT else 136))
            draw_footprint(layer,impact,(*tint,230),3)
    screen.blit(layer,(0,0))
    build=min(1,max(0,(age-OBJ_BUILD_START)/(OBJ_BUILD_END-OBJ_BUILD_START))); build=build*build*(3-2*build)
    for impact in attack.impacts:
        name=impact.model; center=impact.center
        end={'sphere':SPHERE_END,'cube':CUBE_END,'pyramid':PYRAMID_END}[name]
        if age>=end:
            # Desintegración corta al finalizar cada variante, sin daño.
            life=(age-end)/.5
            if life<1:
                for j in range(10):
                    q=(sphere_position(attack,impact) if name=='sphere' else center)+Vector2(impact.radius*(.3+.9*life),0).rotate(j*36)
                    pygame.draw.circle(screen,(143,165,185),q,max(1,round(3*(1-life))))
            continue
        tint={'sphere':(123,225,244),'cube':(170,180,255),'pyramid':(255,212,131)}[name]
        if name=='sphere':
            ground,_,_,length1,length2=sphere_motion(attack,impact); scale=impact.radius*.92
            angle=impact.angle+(length1-length2)/max(1,impact.radius)*180/pi
            pos=ground+Vector2(0,-scale*.55)
        elif name=='cube':
            scale=impact.radius*.64; angle=impact.angle+age*17; pos=center+Vector2(0,-scale*.65)
        else:
            scale=impact.radius*.72; angle=impact.angle+max(0,age-PYRAMID_RISE)*185
            pos=center+Vector2(0,-scale*.8-pyramid_height(age))
        # Tamaño fijo y recorte ascendente; la esfera rueda, la pirámide se eleva.
        if build>0 and not (name=='pyramid' and age>=PYRAMID_HIT):
            size=round(scale*4+20); tile=pygame.Surface((size,size),pygame.SRCALPHA)
            solidity=(.30 if name=='cube' else .65)*build
            draw_rock(tile,Vector2(size/2,size/2),scale,angle,name,solidity,build)
            tile.set_alpha(195 if name=='cube' else 245)
            screen.blit(tile,tile.get_rect(center=pos))
            if build<1:
                y=pos.y+scale-2*scale*build
                pygame.draw.line(screen,tint,(pos.x-scale*.75,y),(pos.x+scale*.75,y),2)
        if name=='cube':
            # Rayos en el plano del piso, visibles sobre las caras translúcidas.
            beam,active=cube_beam_state(attack,impact)
            for a,b in cube_beams(impact):
                delta=b-a
                for j in range(0,max(1,int(delta.length()/14))):
                    q=a+delta*j/max(1,int(delta.length()/14))
                    pygame.draw.line(screen,(127,118,185),q,q+delta*.035,1)
            if beam:
                a,b=beam
                pygame.draw.line(screen,(109,44,82),a,b,round(OBJ_BEAM_RADIUS*2) if active else 4)
                pygame.draw.line(screen,(255,131,189) if active else (250,207,142),a,b,4 if active else 2)
                if debug and active: pygame.draw.line(screen,(255,225,190),a,b,round(OBJ_BEAM_RADIUS*2))
        elif name=='pyramid' and age>=PYRAMID_HIT:
            life=(age-PYRAMID_HIT)/(PYRAMID_END-PYRAMID_HIT)
            pygame.draw.circle(screen,(255,205,125),center,max(4,round(impact.radius*life)),3)
            for j in range(16):
                q=center+Vector2(impact.radius*(.25+.9*life),0).rotate(j*22.5)
                pygame.draw.polygon(screen,tint,(q+(-3,3),q+(5,3),q+(1,-6)))
        if debug and name=='sphere' and SPHERE_START<=age<SPHERE_END:
            pygame.draw.circle(screen,(255,225,190),sphere_position(attack,impact),impact.radius,2)
        if debug and name=='pyramid' and PYRAMID_HIT<=age<PYRAMID_END:
            draw_footprint(screen,impact,(255,225,190),2)


def draw_mask(screen,attack,debug):
    colors=((69,200,146),(244,68,100),(242,194,67),(84,155,235)); names=('SEGURO','DAÑO','LENTO','NEUTRAL')
    layer=pygame.Surface(screen.get_size(),pygame.SRCALPHA); font=pygame.font.Font(None,19)
    reveal=min(1,attack.age/attack.warning)
    for t in attack.tiles:
        if t.rect.centerx>FIELD.left+FIELD.width*reveal: continue
        color=colors[t.group]; pygame.draw.rect(layer,(*color,64 if attack.active else 27),t.rect); pygame.draw.rect(layer,(*color,130),t.rect,1)
        label=font.render(names[t.group],True,color); layer.blit(label,label.get_rect(center=t.rect.center))
    screen.blit(layer,(0,0))
    if debug and attack.active:
        for t in attack.tiles:
            if t.group==1: pygame.draw.rect(screen,(255,230,180),t.rect,2)
    if not attack.active: pygame.draw.line(screen,(160,245,255),(FIELD.left+FIELD.width*reveal,FIELD.top),(FIELD.left+FIELD.width*reveal,FIELD.bottom),3)


def draw_clones(screen,attack,debug,draw_sprites=True):
    from game.render import boss_sprite
    sprite=boss_sprite(attack.owner,cfg.BOSS_STATS[attack.owner].radius).copy(); sprite.set_alpha(155)
    for i,seed in enumerate(attack.seeds):
        pygame.draw.circle(screen,(128,90,212),seed,38,2)
        if draw_sprites: screen.blit(sprite,sprite.get_rect(center=seed))
        for j in range(8):
            p=seed+Vector2(42,0).rotate(j*45+attack.age*90); pygame.draw.circle(screen,(187,147,255),p,2)
    for a,b in clone_beams(attack):
        if not attack.active:
            for i in range(10):
                start=a.lerp(b,i/10); end=a.lerp(b,(i+.55)/10)
                pygame.draw.line(screen,(155,90,245),start,end,2)
    if attack.active:
        for pos in clone_projectiles(attack):
            pygame.draw.circle(screen,(75,41,122),pos,15); pygame.draw.circle(screen,(202,125,255),pos,9)
            for j in range(5):
                q=pos+Vector2(5,0).rotate(j*72+attack.age*240)
                pygame.draw.rect(screen,(233,195,255),(round(q.x)-1,round(q.y)-1,3,3))


def draw_latent(screen,attack,debug):
    if not attack.active:
        for phase in (.25,.5,.75,1.0):
            for point in latent_points(attack,phase):
                pygame.draw.circle(screen,(98,115,155),point,2)
    for i,p in enumerate(latent_points(attack)):
        color=(90,218,255) if i<12 else (231,132,255)
        pygame.draw.circle(screen,tuple(v//3 for v in color),p,12); pygame.draw.circle(screen,color,p,7 if attack.active else 3); pygame.draw.circle(screen,(255,248,240),p,2)
    label=pygame.font.Font(None,23).render(f'z = {attack.z:+.2f}',True,(215,187,255)); screen.blit(label,attack.origin+(18,-45))
