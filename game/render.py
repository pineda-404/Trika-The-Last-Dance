from functools import cache, lru_cache
from math import ceil, sin, tau
from pathlib import Path
from random import Random

import pygame
from pygame import Vector2

from game.course_render import draw_course
from game import config as cfg
from game.combat import mouse_positions, pixel_volley_origins
from game.config import ARENA_HEIGHT, ARENA_SIZE, ARENA_WIDTH, BossKind, EnemyKind, WeaponKind
from game.entities import ArmorPiece, Boss, Enemy, EnemyPhase, FeedbackKind, FloatingNumber, MineGroup, Player, Projectile
from game.entities import RGBChannel, SpawnWarning
from game.final_boss import CHANNELS, AttackPhase, FinalAttack, FinalPattern, NetworkVariant
from game.final_boss import LASER_WIDTH, grid_cell, grid_cells, laser_segments
from game.progression import ProgressionState, TokenBrand, Upgrade
from game.world import Outcome, World


BACKGROUNDS = (
    ("subconsciente", "Subconsciente", (26, 31, 48), (30, 36, 54)),
    ("subconsciente", "Subconsciente", (26, 31, 48), (30, 36, 54)),
    ("subconsciente", "Subconsciente", (26, 31, 48), (30, 36, 54)),
    ("sala5", "Sala 5", (59, 54, 47), (66, 60, 51)),
)
ASSET_ROOT = Path(__file__).resolve().parent.parent / "assets"
GOD_GOLD = (255, 212, 113)
GOD_COLORS = ((255, 194, 105), (250, 125, 173), (192, 150, 255), (126, 213, 255), (132, 245, 191))
BUS_CYAN = (125, 231, 246)
BRANCH_AMBER = (255, 192, 118)
BRANCH_MAGENTA = (245, 143, 204)


@cache
def attack_sprite(name: str, size: tuple[int, int]) -> pygame.Surface:
    image = pygame.image.load(ASSET_ROOT / "projectiles" / f"{name}.png").convert_alpha()
    return pygame.transform.scale(image, size)


@cache
def ui_icon(name: str, size: int) -> pygame.Surface | None:
    try:
        image = pygame.image.load(ASSET_ROOT / "ui" / f"{name}.png").convert_alpha()
    except (FileNotFoundError, pygame.error):
        return None
    return pygame.transform.scale(image, (size, size))


@cache
def make_background(phase: int = 0) -> pygame.Surface:
    key, _, tile_dark, tile_light = BACKGROUNDS[phase]
    for extension in ("png", "jpg"):
        try:
            asset = pygame.image.load(ASSET_ROOT / "backgrounds" / f"{key}.{extension}").convert()
            return asset if asset.get_size() == ARENA_SIZE else pygame.transform.smoothscale(asset, ARENA_SIZE)
        except (FileNotFoundError, pygame.error):
            pass
    background = pygame.Surface(ARENA_SIZE).convert()

    tile_size = 80
    for y in range(0, ARENA_HEIGHT, tile_size):
        for x in range(0, ARENA_WIDTH, tile_size):
            tile = pygame.Rect(x, y, tile_size, tile_size)
            color = tile_dark if (x // tile_size + y // tile_size) % 2 else tile_light
            pygame.draw.rect(background, color, tile)

    if phase == 0:
        draw_library(background)
    elif phase == 1:
        draw_lab(background)
    elif phase == 2:
        draw_hallway(background)
    else:
        draw_classroom(background)
    pygame.draw.rect(background, (123, 139, 153), background.get_rect(), width=2)
    return background


def draw_library(background: pygame.Surface) -> None:
    rug = pygame.Rect(142, 133, 996, 484)
    pygame.draw.rect(background, (50, 57, 69), rug, border_radius=28)
    pygame.draw.rect(background, (58, 67, 80), rug.inflate(-18, -18), 2, border_radius=21)

    for x in range(56, ARENA_WIDTH - 128, 176):
        shelf = pygame.Rect(x, 22, 112, 48)
        pygame.draw.rect(background, (33, 38, 46), shelf, border_radius=4)
        for index, color in enumerate(((103, 82, 74), (79, 104, 99), (131, 112, 78))):
            book = pygame.Rect(x + 12 + index * 28, 30, 20, 28)
            pygame.draw.rect(background, color, book, border_radius=2)


def draw_lab(background: pygame.Surface) -> None:
    border = (51, 93, 98)
    for y in (122, 594):
        for x in range(54, ARENA_WIDTH - 66, 111):
            pygame.draw.line(background, border, (x, y), (x + 48, y), 2)
    for x in (74, 341, 671, 938):
        pygame.draw.rect(background, (30, 43, 54), (x, 28, 244, 62), border_radius=8)
        pygame.draw.rect(background, (72, 108, 119), (x + 10, 36, 224, 35), border_radius=5)
        for index, color in enumerate(((93, 163, 153), (113, 136, 181), (169, 148, 107))):
            bottle = x + 32 + index * 76
            pygame.draw.rect(background, color, (bottle, 47, 18, 17), border_radius=3)
            pygame.draw.rect(background, color, (bottle + 5, 42, 8, 7), border_radius=2)
    for x in (94, 1066):
        pygame.draw.rect(background, (41, 78, 86), (x, 625, 120, 44), border_radius=6)
        pygame.draw.rect(background, border, (x + 12, 634, 96, 26), 2, border_radius=5)


def draw_hallway(background: pygame.Surface) -> None:
    for y in (141, 606):
        pygame.draw.rect(background, (75, 58, 65), (0, y, ARENA_WIDTH, 6))
        pygame.draw.line(background, (94, 74, 80), (0, y + 2), (ARENA_WIDTH, y + 2), 1)
    for x in range(80, ARENA_WIDTH - 80, 180):
        pygame.draw.rect(background, (52, 42, 52), (x, 24, 92, 106), border_radius=8)
        pygame.draw.rect(background, (109, 81, 94), (x + 8, 31, 76, 91), 2, border_radius=6)
        pygame.draw.rect(background, (132, 105, 107), (x + 61, 77, 14, 4), border_radius=2)
        pygame.draw.line(background, (99, 73, 85), (x, 640), (x + 95, 640), 3)


def draw_classroom(background: pygame.Surface) -> None:
    pygame.draw.rect(background, (108, 86, 63), (398, 62, 484, 64), border_radius=8)
    pygame.draw.rect(background, (49, 77, 65), (406, 69, 468, 48), border_radius=6)
    for x in range(445, 839, 58):
        pygame.draw.line(background, (99, 126, 99), (x, 91), (x + 31, 91), 2)
    for y in (169, 325, 481):
        for x in (36, 148, 1040, 1152):
            pygame.draw.rect(background, (71, 61, 51), (x, y, 92, 49), border_radius=6)
            pygame.draw.rect(background, (83, 70, 56), (x + 7, y + 7, 78, 28), border_radius=5)


def draw_world(screen: pygame.Surface, background: pygame.Surface, world: World) -> None:
    transforming = world.transformation_remaining > 0
    phase = world.phase - 1 if transforming else world.phase
    screen.blit(make_background(phase) if phase else background, (0, 0))
    combat = world.combat
    outcome = world.outcome
    final_boss = None
    if combat.final_attack is not None:
        final_boss = next((enemy for enemy in combat.enemies
                           if isinstance(enemy, Boss) and enemy.kind == BossKind.FINAL), None)
        if final_boss is not None:
            draw_final_pattern(screen, final_boss, combat.final_attack)
            if combat.final_attack.enraged:
                draw_final_rage(screen, final_boss, combat.elapsed)
    if combat.tu1_beam is not None:
        beam = combat.tu1_beam
        draw_tu1_beam(screen, beam.start, beam.end, beam.warning_remaining, beam.active_remaining)
    if combat.pixel_scan is not None:
        scan = combat.pixel_scan
        duration = cfg.TU3_PIXEL_WARNING if scan.row == 0 else cfg.TU3_PIXEL_STEP_WARNING
        draw_pixel_scan(screen, scan.rows, scan.row, scan.warning_remaining, duration)
    if combat.course_attack is not None:
        draw_course(screen, combat.course_attack)
    for mine in combat.mines:
        draw_mine(screen, mine)
    for flash in combat.mine_flashes:
        progress = 1 - flash.remaining / cfg.MINE_FLASH_TIME
        radius = round(9 + (cfg.MINE_BLAST_RADIUS - 9) * progress)
        pygame.draw.circle(screen, (130, 246, 190), flash.position, radius, max(1, round(5 * (1 - progress))))
    for zone in combat.damage_zones:
        draw_damage_zone(screen, zone.position, zone.radius, zone.warning_remaining, zone.active_remaining)
    for explosion in combat.explosions:
        draw_deadline_burst(screen, explosion.position, explosion.remaining)
    for enemy in combat.enemies:
        draw_enemy_warning(screen, enemy)
        if enemy.kind == BossKind.TU2 and enemy.phase == EnemyPhase.DASHING:
            draw_dash_trail(screen, enemy)
        elif enemy.kind == EnemyKind.EXAM and enemy.phase == EnemyPhase.DASHING:
            draw_exam_dash_trail(screen, enemy)
    for token in world.progression.tokens:
        if token.attracted:
            pygame.draw.circle(screen, (187, 250, 246), token.position, 15, 2)
        icon = token_sprite(token.brand)
        screen.blit(icon, icon.get_rect(center=token.position))
    if world.progression.vaquita is not None:
        vaquita = world.progression.vaquita
        draw_vaquita(screen, vaquita.position, combat.elapsed, vaquita.end.x > vaquita.start.x)
    for coffee in world.progression.coffees:
        icon = coffee_sprite()
        screen.blit(icon, icon.get_rect(center=coffee.position))
    if outcome is None:
        elapsed = world.elapsed_time
        for pickup in world.progression.god_pickups:
            if pickup.expires_at is None or elapsed < pickup.expires_at:
                draw_god_pickup(screen, pickup.position, combat.elapsed)
        for warning in combat.spawn_warnings:
            draw_spawn_warning(screen, warning)

    for event in combat.dissolves:
        progress = 1 - (event.expires - combat.elapsed) / cfg.DISSOLVE_TIME
        draw_dissolve(screen, event.kind, event.position, progress)

    actors = [world.player, *combat.enemies]
    for actor in sorted(actors, key=lambda actor: actor.position.y):
        if isinstance(actor, Player):
            if transforming:
                continue
            if actor.tiger_form:
                draw_tiger_aura(screen, actor.position, combat.elapsed)
            if actor.god_remaining > 0:
                draw_god_aura(screen, actor, cfg.GOD_DURATION - actor.god_remaining)
            heal = next((n for n in reversed(combat.feedback) if n.kind == FeedbackKind.HEAL), None)
            if heal is not None:
                draw_heal_flash(screen, actor, heal.remaining)
            draw_player(screen, actor, combat.pencil_direction, combat.hurt_cooldown,
                        mouse_positions(actor, combat.elapsed))
        else:
            if combat.elapsed < actor.supported_until:
                radius = actor.stats.radius + 7
                aura = ui_icon("enemigo_reforzado", radius * 2)
                if aura is None:
                    pygame.draw.circle(screen, CHALK, actor.position, radius, 2)
                else:
                    screen.blit(aura, aura.get_rect(center=actor.position))
            if (actor.kind == BossKind.TU1 and 0 < actor.shot_timer <= cfg.TU1_PIXEL_WARNING
                    and combat.elapsed + actor.shot_timer <= actor.legacy_until + 1e-9):
                for entry in pixel_volley_origins(actor.pixel_volley):
                    pygame.draw.rect(screen, BUS_CYAN, (entry.x - 3, entry.y - 5, 6, 10), 1)
            final_enraged = bool(combat.final_attack and combat.final_attack.enraged)
            draw_enemy(screen, actor, enraged=final_enraged)
            if actor.kind == EnemyKind.PROFESSOR and actor.phase == EnemyPhase.WARNING:
                center = actor.position - Vector2(0, actor.stats.radius + 12)
                icon = ui_icon("profesor_punto_extra", 27)
                if icon is None:
                    draw_centered_text(screen, "+1", 22, CHALK, (round(center.x), round(center.y)))
                else:
                    screen.blit(icon, icon.get_rect(center=center))
    if outcome is None:
        for warning in combat.cancelled_warnings:
            draw_cancelled_warning(screen, warning)
    for flash in combat.flashes:
        progress = 1 - (flash.expires - combat.elapsed) / cfg.PIXEL_FLASH_TIME
        if flash.start is not None:
            steps = max(1, round(flash.start.distance_to(flash.end) / 10))
            previous = flash.start
            for index in range(1, steps + 1):
                end = flash.start.lerp(flash.end, index / steps)
                pygame.draw.lines(screen, (116, 232, 239), False,
                                  (previous, (end.x, previous.y), end), 2)
                previous = end
        for angle in (20, 145, 265):
            center = flash.end + Vector2(3 + progress * 9, 0).rotate(angle)
            pygame.draw.rect(screen, (128, 236, 242), (center.x - 1, center.y - 1, 3, 3))
    for shot in combat.projectiles:
        draw_projectile(screen, shot)
    for enemy in combat.enemies:
        if isinstance(enemy, Boss):
            height = 2 * round(enemy.stats.radius * BOSS_VISUAL_SCALE.get(enemy.kind, 1.0)) - enemy.stats.radius
            draw_boss_health(screen, enemy, round(enemy.position.x), round(enemy.position.y) - height)
            if outcome is None and combat.elapsed - enemy.spawned_at < cfg.BOSS_INTRO_TIME:
                name = BOSS_LOOK[enemy.kind][0]
                size = 64 if enemy.kind == BossKind.FINAL else 54
                label = f"¡Apareció {name}!"
                title = text_sprite(label, size, (255, 52, 60))
                outline = text_sprite(label, size, (16, 10, 14))
                rect = title.get_rect(midtop=(screen.get_width() // 2, 58))
                for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (0, 3)):
                    screen.blit(outline, rect.move(dx, dy))
                screen.blit(title, rect)
    for number in combat.feedback:
        draw_number(screen, number)
    if world.final_burst_position is not None:
        draw_final_burst(screen, world.final_burst_position, world.final_burst_remaining)
    if transforming:
        draw_tiger_transformation(screen, world)
        draw_clock(screen, world.elapsed_time)
        return
    room_name = BACKGROUNDS[world.phase][1]
    room_text = text_sprite(room_name, 36, (255, 226, 72))
    room_outline = text_sprite(room_name, 36, (18, 16, 22))
    room_rect = room_text.get_rect(center=(640, 24))
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (0, 3)):
        screen.blit(room_outline, room_rect.move(dx, dy))
    screen.blit(room_text, room_rect)
    if world.reward_remaining > 0 and world.last_reward is not None:
        draw_reward(screen, world.last_reward, world.player.tiger_form)
    if outcome is None:
        draw_player_bars(screen, world.player, world.progression)
    if world.victory_banner_visible:
        screen.blit(modal_shade(), (0, 0))
        draw_centered_text(screen, "APROBADO", 62, (247, 226, 164), (640, 328))
        draw_centered_text(screen, "Derrotaste al Profesor Final", 28, (245, 232, 206), (640, 382))
    elif outcome == Outcome.EXPELLED:
        screen.blit(modal_shade(), (0, 0))
        draw_centered_text(screen, "EXPULSADO", 62, (245, 232, 228), (640, 328))
        draw_centered_text(screen, "Se agotó la vida", 28, (225, 209, 210), (640, 382))
    elif outcome is None and world.progression.upgrade_pending:
        draw_upgrade_menu(screen, world.progression, world.player)
    draw_clock(screen, world.elapsed_time)


@cache
def character_sprite(name: str, size: int) -> pygame.Surface:
    image = pygame.image.load(ASSET_ROOT / "characters" / f"{name}.png").convert_alpha()
    return pygame.transform.smoothscale(image, (size, size))


@cache
def player_sprite(tiger: bool, left: bool, flash: bool, opacity: int) -> pygame.Surface:
    sprite = character_sprite("diego_tigre_humanoide" if tiger else "diego", 72 if tiger else 54).copy()
    if left != tiger:  # El PNG humanoide mira a la izquierda en su orientación original.
        sprite = pygame.transform.flip(sprite, True, False)
    if flash:
        sprite.fill((255, 90, 90), special_flags=pygame.BLEND_RGB_MULT)
        sprite.fill((90, 0, 0), special_flags=pygame.BLEND_RGB_ADD)
    sprite.set_alpha(opacity)
    return sprite


def draw_orbital_mouse(screen: pygame.Surface, hand: Vector2, tip: Vector2) -> None:
    pygame.draw.line(screen, (94, 94, 91), hand, tip, 6)
    pygame.draw.line(screen, (232, 229, 217), hand, tip, 3)
    angle = (tip - hand).as_polar()[1]
    mouse = pygame.transform.rotate(attack_sprite("mouse_orbital", (24, 24)), 90 - angle)
    screen.blit(mouse, mouse.get_rect(center=tip))


def draw_player(screen: pygame.Surface, player: Player, aim: Vector2, hurt_remaining: float,
                mouse_tips: tuple[Vector2, ...] = ()) -> None:
    x, y = round(player.position.x), round(player.position.y)
    hurt_age = cfg.PLAYER_HURT_COOLDOWN - hurt_remaining
    flash = hurt_remaining > 0 and hurt_age < cfg.PLAYER_FLASH_TIME
    opacity = 255
    if hurt_remaining > 0 and not flash:
        opacity = 125 if int((hurt_age - cfg.PLAYER_FLASH_TIME) * 12) % 2 == 0 else 185
    sprite = player_sprite(player.tiger_form, player.pencil_left, flash, opacity)
    feet_y = y + player.radius
    pygame.draw.ellipse(screen, (26, 31, 39), (x - 16, feet_y - 7, 32, 8))
    body = sprite.get_rect(midbottom=(x, feet_y))
    hand = player.pencil_hand
    pencil = pygame.transform.rotate(attack_sprite("lapiz_grafito", (30, 10)), -aim.as_polar()[1])
    # La punta visible queda a 13 px del centro del PNG escalado.
    pencil_rect = pencil.get_rect(center=player.pencil_tip(aim) - aim * 13)
    free_hand = player.mouse_hand
    for tip in mouse_tips:
        if tip.y < free_hand.y:
            draw_orbital_mouse(screen, free_hand, tip)
    if aim.y < 0:
        screen.blit(pencil, pencil_rect)
    screen.blit(sprite, body)
    for tip in mouse_tips:
        if tip.y >= free_hand.y:
            draw_orbital_mouse(screen, free_hand, tip)
    grip = pygame.Rect(0, 0, 5, 5)
    if mouse_tips:
        grip.center = free_hand
        screen.blit(sprite, grip, grip.move(-body.x, -body.y))
    if aim.y >= 0:
        screen.blit(pencil, pencil_rect)
        grip.center = hand
        screen.blit(sprite, grip, grip.move(-body.x, -body.y))


def draw_mine(screen: pygame.Surface, mine: MineGroup) -> None:
    state = "presionada" if mine.triggered_at is not None else "lista"
    for index in range(mine.exploded, len(mine.positions)):
        key = mine.labels[index].lower()
        sprite = attack_sprite(f"tecla_{key}_{state}", (40, 26))
        screen.blit(sprite, sprite.get_rect(center=mine.positions[index]))


def draw_tiger_transformation(screen: pygame.Surface, world: World) -> None:
    progress = 1 - world.transformation_remaining / cfg.TIGER_TRANSFORMATION_TIME
    player = world.player
    center = player.position - Vector2(0, 8)
    reveal = max(0.0, min(1.0, (progress - .45) / .18))
    fade = min(1.0, progress / .14, (1 - progress) / .22)
    shade = modal_shade(100)
    shade.set_alpha(round(255 * fade))
    screen.blit(shade, (0, 0))
    glow = radial_glow(85, GOD_GOLD, round(160 * fade))
    screen.blit(glow, glow.get_rect(center=center))
    if progress < .63:
        feet = player.position + Vector2(0, player.radius)
        for tiger, opacity in ((False, 1 - reveal), (True, reveal)):
            sprite = player_sprite(tiger, player.pencil_left, False, round(255 * opacity))
            screen.blit(sprite, sprite.get_rect(midbottom=feet))
    else:
        draw_player(screen, player, world.combat.pencil_direction, 0,
                    mouse_positions(player, world.combat.elapsed))

    radius = round(72 - 48 * min(progress / .55, 1.0) + 128 * max(0.0, progress - .55))
    ring = pygame.Surface((2 * radius + 4, 2 * radius + 4), pygame.SRCALPHA)
    bounds = ring.get_rect().inflate(-4, -4)
    for i in range(3):
        angle = tau * i / 3 + progress * 7.2
        span = (1.1 + min(progress / .55, 1.0)) * min(1.0, progress / .22)
        pygame.draw.arc(ring, (*GOD_GOLD, round(245 * fade)), bounds, angle, angle + span, 3)
    screen.blit(ring, ring.get_rect(center=center))


def draw_tiger_aura(screen: pygame.Surface, position: Vector2, elapsed: float) -> None:
    pygame.draw.circle(screen, (248, 182, 72), position, round(37 + sin(elapsed * 5) * 3), 2)
    for index in range(11):
        progress = (elapsed * 1.2 + index / 11) % 1
        offset = Vector2(56 - progress * 36, 0).rotate(index * 137 + elapsed * 72)
        pygame.draw.circle(screen, (255, 224, 136), position + offset, 3 if progress < 0.6 else 2)


@lru_cache(maxsize=80)
def radial_glow(radius: int, color: tuple[int, int, int], strength: int) -> pygame.Surface:
    glow = pygame.Surface((2 * radius + 1, 2 * radius + 1), pygame.SRCALPHA)
    for step in range(5, 0, -1):
        opacity = strength * (6 - step) ** 2 // 25
        pygame.draw.circle(glow, (*color, opacity), (radius, radius), max(1, radius * step // 5))
    return glow


@cache
def item_sprite(name: str, size: int) -> pygame.Surface | None:
    try:
        image = pygame.image.load(ASSET_ROOT / "items" / f"{name}.png").convert_alpha()
    except (FileNotFoundError, pygame.error):
        return None
    return pygame.transform.smoothscale(image, (size, size))


def draw_vaquita(screen, position, elapsed, facing_right: bool = False):
    x, y = map(round, position)
    bob = round(sin(elapsed * 5.0) * 3)
    glow = radial_glow(40, (108, 244, 172), 100)
    screen.blit(glow, glow.get_rect(center=(x, y - 6 + bob)))
    pygame.draw.ellipse(screen, (35, 53, 47), (x - 22, y + 17, 44, 12))
    icon = item_sprite("vaquita", 68)
    if icon is not None:
        if facing_right:
            icon = pygame.transform.flip(icon, True, False)
        screen.blit(icon, icon.get_rect(center=(x, y - 8 + bob)))
        label_y = y - 44 + bob
    else:
        # Arte provisional, sustituible por PNG transparente del equipo.
        pygame.draw.ellipse(screen, (242, 234, 214), (x - 17, y - 8, 37, 25))
        pygame.draw.ellipse(screen, (52, 47, 49), (x + 2, y - 7, 14, 19))
        for i, dx in enumerate((-12, 11)):
            stride = round(4 * sin(elapsed * 17 + i * 3.14159))
            pygame.draw.ellipse(screen, (239, 226, 205), (x + dx + stride, y + 7, 7, 11))
        for dx in (-12, 8):
            pygame.draw.ellipse(screen, (50, 45, 47), (x + dx, y - 26, 11, 20))
        pygame.draw.circle(screen, (246, 239, 221), (x - 2, y - 13), 15)
        pygame.draw.circle(screen, (59, 48, 48), (x - 8, y - 15), 6)
        for dx in (-7, 6):
            pygame.draw.circle(screen, (23, 24, 29), (x + dx, y - 15), 2)
        pygame.draw.ellipse(screen, (40, 36, 38), (x - 5, y - 8, 8, 5))
        label_y = y - 32
    label = text_sprite("Vaquita +25 HP", 20, (173, 255, 200))
    screen.blit(label, label.get_rect(midbottom=(x, label_y)))


def draw_god_pickup(screen: pygame.Surface, position: Vector2, elapsed: float) -> None:
    x, y = position + Vector2(0, sin(elapsed * 5) * 3)
    glow = radial_glow(43, GOD_GOLD, 120)
    screen.blit(glow, glow.get_rect(center=(x, y)))
    sprite = item_sprite("modo_god", 42)
    if sprite is not None:
        screen.blit(sprite, sprite.get_rect(center=(round(x), round(y))))
    else:
        points = ((x, y - 17), (x + 18, y), (x, y + 17), (x - 18, y))
        pygame.draw.polygon(screen, (120, 70, 35), points)
        pygame.draw.polygon(screen, GOD_GOLD, points, 3)
        pygame.draw.circle(screen, (255, 232, 161), (x, y), 10)
        draw_centered_text(screen, "20", 17, (58, 42, 34), (round(x), round(y)))
    draw_centered_text(screen, "Modo God", 18, GOD_GOLD, (round(x), round(y + 27)))


def draw_god_aura(screen: pygame.Surface, player: Player, age: float) -> None:
    center = player.position
    palette_index = int(age * 10) % len(GOD_COLORS)
    color = GOD_COLORS[palette_index]
    if player.god_origin is not None and age < cfg.GOD_WAVE_TIME:
        progress = age / cfg.GOD_WAVE_TIME
        layer = attack_glow_layer()
        layer.fill((0, 0, 0, 0))
        for index, accent in enumerate(GOD_COLORS):
            radius = round(25 + progress * 156 - index * 4)
            pygame.draw.circle(layer, (*accent, round(235 * (1 - progress))), player.god_origin, radius, 3)
        screen.blit(layer, (0, 0))
    if player.god_travel:
        direction = player.god_travel.normalize()
        for index in range(4, 0, -1):
            flare = GOD_COLORS[(palette_index - index) % len(GOD_COLORS)]
            echo = radial_glow(26 - 3 * index, flare, 167 - 20 * index)
            screen.blit(echo, echo.get_rect(center=center - direction * (14 + index * 13)))
    glow = radial_glow(66, color, 135)
    screen.blit(glow, glow.get_rect(center=center))
    radius = round(player.radius + 12 + sin(age * 10) * 3)
    orbit = pygame.Rect(0, 0, 2 * radius, 2 * radius)
    orbit.center = center
    for index, accent in enumerate(GOD_COLORS):
        angle = age * 3.2 + index * tau / len(GOD_COLORS)
        pygame.draw.arc(screen, accent, orbit, angle, angle + 1.12, 4)
    pygame.draw.circle(screen, (255, 245, 225), center, radius - 5, 1)
    for index in range(15):
        life = (age * 1.7 + index / 15) % 1
        point = center + Vector2(radius + 24 * life, 0).rotate(index * 137.5 + age * 68)
        accent = GOD_COLORS[index % len(GOD_COLORS)]
        sparkle = radial_glow(4, accent, 85 if life > 0.65 else 205)
        screen.blit(sparkle, sparkle.get_rect(center=point))


@lru_cache(maxsize=80)
def transition_frame(kind: EnemyKind, level: int, appearing: bool) -> pygame.Surface:
    radius = cfg.ENEMY_STATS[kind].radius
    sprite = enemy_sprite(kind, radius)
    frame = sprite.copy()
    rng = Random(171 + level if appearing else 83 + radius)
    t = level / 9
    for y in range(frame.get_height()):
        for x in range(frame.get_width()):
            pixel = sprite.get_at((x, y))
            if appearing:
                gray = rng.randrange(256)
                inside = (x - radius)**2 + (y - radius)**2 < radius**2
                noise = pygame.Color(gray, gray, gray, 255 if inside else 0)
                frame.set_at((x, y), noise.lerp(pixel, t**1.25))
            elif pixel.a:
                threshold = rng.random()
                if threshold < t:
                    frame.set_at((x, y), (0, 0, 0, 0))
                elif threshold < t + .13:
                    frame.set_at((x, y), (255, 207, 126, pixel.a))
    return frame


def draw_dissolve(screen, kind, position, progress):
    radius = cfg.ENEMY_STATS[kind].radius
    frame = transition_frame(kind, min(9, int(progress * 10)), False)
    screen.blit(frame, frame.get_rect(midbottom=position + Vector2(0, radius)))
    for i in range(12):
        offset = Vector2(radius * (.25 + 1.45 * progress), 0).rotate(i * 137.5 + position.x)
        point = position + Vector2(offset.x, offset.y * .8)
        size = max(1, round(3 * (1 - progress)))
        pygame.draw.rect(screen, (240, 202, 116), (point.x, point.y, size, size))


def draw_spawn_warning(screen: pygame.Surface, warning: SpawnWarning) -> None:
    position = warning.position
    radius = cfg.ENEMY_STATS[warning.kind].radius
    progress = max(0, min(1, 1 - warning.remaining / cfg.SPAWN_WARNING_TIME))
    for j in range(3):
        ring = pygame.Rect(0, 0, 2 * (radius + 12) + j * 12, round((radius + 12) * .95) + j * 7)
        ring.center = position + Vector2(0, radius * .65)
        pygame.draw.ellipse(screen, (91 + j * 35, 100 + j * 36, 220 + j * 10), ring, 2)
    for j in range(13):
        offset = Vector2(radius + 19, 0).rotate(j * 360 / 13 + progress * 180)
        pygame.draw.circle(screen, (121, 225, 255), position + Vector2(offset.x, offset.y * .65), 2)
    reveal = max(0, (progress - .2) / .8)
    frame = transition_frame(warning.kind, min(9, int(reveal * 10)), True)
    size = round(radius * (2 + .35 * (1 - reveal)))
    frame = pygame.transform.scale(frame, (size, size))
    screen.blit(frame, frame.get_rect(center=position))


def draw_cancelled_warning(screen: pygame.Surface, warning: SpawnWarning) -> None:
    x, y = round(warning.position.x), round(warning.position.y)
    radius = 9 + round(10 * warning.remaining / cfg.SPAWN_CANCEL_TIME)
    pygame.draw.circle(screen, (32, 36, 48), (x, y), radius)
    pygame.draw.circle(screen, (177, 186, 203), (x, y), radius, 2)
    pygame.draw.line(screen, (208, 215, 227), (x - 6, y - 6), (x + 6, y + 6), 2)
    pygame.draw.line(screen, (208, 215, 227), (x + 6, y - 6), (x - 6, y + 6), 2)


def draw_heal_flash(screen: pygame.Surface, player: Player, remaining: float) -> None:
    progress = 1 - remaining / cfg.FEEDBACK_TIME
    if progress > 0.60:
        return
    radius = round(player.radius + 6 + progress * 28)
    pygame.draw.circle(screen, (158, 242, 176), player.position, radius, 2)
    for offset in (Vector2(-26, -22), Vector2(24, -15)):
        x, y = player.position + offset - Vector2(0, progress * 13)
        pygame.draw.line(screen, (192, 255, 204), (x - 4, y), (x + 4, y), 2)
        pygame.draw.line(screen, (192, 255, 204), (x, y - 4), (x, y + 4), 2)


NUMBER_LOOK = {
    FeedbackKind.HEAL: ("+", " HP", (166, 251, 185), 23, -42),
}


def draw_number(screen: pygame.Surface, number: FloatingNumber) -> None:
    prefix, suffix, color, size, offset = NUMBER_LOOK[number.kind]
    amount = f"{number.amount:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    label = f"{prefix}{amount}{suffix}"
    progress = 1 - number.remaining / cfg.FEEDBACK_TIME
    y_offset = -27 - progress * 33
    x, y = number.position + Vector2(offset, y_offset)
    front = text_sprite(label, size, color)
    center = (max(front.get_width() // 2 + 2, min(ARENA_WIDTH - front.get_width() // 2 - 2, round(x))), max(10, round(y)))
    shadow = text_sprite(label, size, (27, 30, 38))
    screen.blit(shadow, shadow.get_rect(center=(center[0] + 1, center[1] + 2)))
    screen.blit(front, front.get_rect(center=center))


def draw_damage_zone(screen: pygame.Surface, center: Vector2, radius: int, warning: float, active: float) -> None:
    color = (250, 179, 113) if warning > 0 else (255, 109, 107)
    progress = 1 - warning / cfg.TU3_ZONE_WARNING if warning > 0 else 1 - active / cfg.TU3_ZONE_ACTIVE
    glow = radial_glow(radius, color, 42 if warning > 0 else 112)
    screen.blit(glow, glow.get_rect(center=center))
    pygame.draw.circle(screen, color, center, radius, 3 if warning > 0 else 8)
    pulse = min(radius - 6, round(19 + (radius - 22) * progress))
    pygame.draw.circle(screen, color, center, max(1, pulse), 2)
    for angle in range(0, 360, 45):
        direction = Vector2(1, 0).rotate(angle)
        pygame.draw.line(screen, color, center + direction * (radius - 17), center + direction * radius, 3)
    draw_centered_text(screen, "!", 34, color, (round(center.x), round(center.y - radius + 31)))


RGB_COLORS = {
    RGBChannel.RED: (255, 104, 123),
    RGBChannel.GREEN: (108, 249, 156),
    RGBChannel.BLUE: (108, 189, 255),
}


def draw_dashed_line(
    screen: pygame.Surface, color: tuple[int, ...], start: Vector2, end: Vector2,
) -> None:
    offset = end - start
    distance = offset.length()
    if distance == 0:
        return
    direction = offset / distance
    for step in range(0, ceil(distance), 16):
        pygame.draw.line(screen, color, start + direction * step, start + direction * min(step + 9, distance), 2)


@cache
def attack_glow_layer() -> pygame.Surface:
    return pygame.Surface(ARENA_SIZE, pygame.SRCALPHA)


def draw_luminous_beam(layer: pygame.Surface, start: Vector2, end: Vector2, radius: int,
                      color: tuple[int, int, int]) -> None:
    for width, alpha in ((radius * 2 + 14, 35), (radius * 2, 145), (radius, 245)):
        pygame.draw.line(layer, (*color, alpha), start, end, width)
        for point in (start, end):
            pygame.draw.circle(layer, (*color, alpha), point, width // 2)
    pygame.draw.line(layer, (255, 247, 237, 255), start, end, 2)


def draw_tu1_beam(screen: pygame.Surface, start: Vector2, end: Vector2, warning: float, active: float) -> None:
    layer = attack_glow_layer()
    layer.fill((0, 0, 0, 0))
    if warning > 0:
        progress = 1 - warning / cfg.TU1_BEAM_WARNING
        pygame.draw.line(layer, (*BUS_CYAN, 50 + round(progress * 75)), start, end, 2 * cfg.TU1_BEAM_RADIUS)
        draw_dashed_line(layer, (*BUS_CYAN, 220), start, end)
        pygame.draw.rect(layer, (*BUS_CYAN, 150), pygame.Rect(start.x - 11, start.y - 11, 22, 22), 2)
        for index in range(3):
            pulse = start.lerp(end, (progress * 2 + index / 3) % 1)
            pygame.draw.rect(layer, (190, 251, 255, 247), pygame.Rect(pulse.x - 3, pulse.y - 3, 6, 6))
    elif active > 0:
        draw_luminous_beam(layer, start, end, cfg.TU1_BEAM_RADIUS, (105, 210, 247))
        progress = 1 - active / cfg.TU1_BEAM_ACTIVE
        across = (end - start).normalize().rotate(90)
        for index in range(9):
            side = -1 if index % 2 == 0 else 1
            point = start.lerp(end, (index / 9 + progress * 0.6) % 1) + across * side * (10 + progress * 16)
            pygame.draw.rect(layer, (172, 236, 250, round(230 * (1 - progress))),
                             pygame.Rect(point.x - 2, point.y - 2, 4, 4))
    screen.blit(layer, (0, 0))


def draw_pixel_scan(screen: pygame.Surface, rows: tuple[tuple[pygame.Rect, ...], ...], current: int,
                    warning: float, duration: float) -> None:
    layer = attack_glow_layer()
    layer.fill((0, 0, 0, 0))
    color = (248, 202, 116) if warning > 0 else (255, 124, 154)
    for index, row in enumerate(rows):
        for cell in row:
            if index != current:
                pygame.draw.rect(layer, (134, 190, 204, 70), cell, 1)
                continue
            pygame.draw.rect(layer, (*color, 55 if warning > 0 else 125), cell)
            pygame.draw.rect(layer, (*color, 240), cell, 2 if warning > 0 else 4)
            mid_x, mid_y = cell.center
            pygame.draw.line(layer, (*color, 140), (cell.left, mid_y), (cell.right, mid_y))
            pygame.draw.line(layer, (*color, 140), (mid_x, cell.top), (mid_x, cell.bottom))
            if warning > 0:
                sweep = min(cell.height - 4, round(cell.height * (1 - warning / duration)))
                y = cell.top + max(2, sweep)
                pygame.draw.line(layer, (*color, 255), (cell.left + 3, y), (cell.right - 3, y), 3)
    screen.blit(layer, (0, 0))


NETWORK_COLORS = ((122, 194, 255), (191, 149, 254), (255, 170, 117))
NETWORK_LABELS = ("ENTRADA", "OCULTA", "SALIDA")


def draw_neural_network(screen: pygame.Surface, attack: FinalAttack) -> None:
    layer = attack_glow_layer()
    layer.fill((0, 0, 0, 0))
    if attack.network_fade > 0:
        fade = attack.network_fade / cfg.FINAL_NETWORK_FADE
        for index, (start, end) in enumerate(attack.network_segments):
            offset = Vector2(19 * (1 - fade), 0).rotate(index * 137.5)
            color = NETWORK_COLORS[index % len(NETWORK_COLORS)]
            for part in (0.29, 0.62):
                pygame.draw.circle(layer, (*color, round(205 * fade)), start.lerp(end, part) + offset, 2)
        screen.blit(layer, (0, 0))
        return

    batch = attack.network_batch
    if batch is None:
        return
    progress = attack.network_stage_progress
    warning = attack.phase == AttackPhase.WARNING
    lit_column = batch.layer if warning else batch.layer + 1
    color = NETWORK_COLORS[batch.layer + 1]
    giant = attack.network_variant == NetworkVariant.GIANT
    background_alpha = 42 if giant else 95
    for start, end in attack.network_segments:
        pygame.draw.line(layer, (143, 162, 191, background_alpha), start, end, 2)
    for index, (start, end) in enumerate(batch.segments):
        if giant:
            color = NETWORK_COLORS[1 if start.x == cfg.PLAYFIELD_LEFT else 2]
        if warning:
            draw_dashed_line(layer, (*color, 215), start, end)
            pulse = start.lerp(end, min(1.0, max(0.0, (progress - index * 0.035) / 0.80)))
            pygame.draw.circle(layer, (*color, 115), pulse, 8)
        else:
            draw_luminous_beam(layer, start, end, cfg.FINAL_NETWORK_BEAM_RADIUS, color)
            pulse = start.lerp(end, (progress * 1.55 + index * 0.18) % 1)
        pygame.draw.circle(layer, (255, 244, 237, 250), pulse, 4)

    outputs = [end for _, end in batch.segments] if giant or batch.layer == 1 else []
    for region, columns in enumerate(attack.networks):
        for column_index, column in enumerate(columns):
            tint = NETWORK_COLORS[column_index]
            lit = region == batch.region and column_index == lit_column
            for node in column:
                if giant:
                    lit = any(node == pair[0 if warning else 1] for pair in batch.segments)
                pygame.draw.circle(layer, (*tint, 65 if lit else 33), node, 16)
                pygame.draw.circle(layer, (31, 40, 60, 230 if lit else 185), node, 11)
                pygame.draw.circle(layer, (*tint, 245 if lit else 169), node, 10, 0 if lit else 2)
                if not warning and region == batch.region and column_index == 2 and node in outputs:
                    pygame.draw.circle(layer, (*tint, round(170 * (1 - progress))), node,
                                       round(14 + 26 * progress), 2)
    screen.blit(layer, (0, 0))
    if warning:
        columns = attack.networks[batch.region]
        label_y = max(118, round(min(node.y for column in columns for node in column)) - 25)
        for column, title, tint in zip(columns, NETWORK_LABELS, NETWORK_COLORS, strict=True):
            draw_centered_text(screen, title, 15, tint, (round(column[0].x), label_y))


def draw_final_pattern(screen: pygame.Surface, boss: Boss, attack: FinalAttack) -> None:
    if attack.network_fade > 0:
        draw_neural_network(screen, attack)
    if attack.phase == AttackPhase.REST:
        return
    warning = attack.phase == AttackPhase.WARNING
    if attack.pattern == FinalPattern.NETWORK:
        draw_neural_network(screen, attack)
    elif attack.pattern == FinalPattern.RGB:
        for channel, (start, end) in zip(CHANNELS, laser_segments(attack, boss)):
            color = RGB_COLORS[channel]
            if warning:
                draw_dashed_line(screen, color, start, end)
            else:
                pygame.draw.line(screen, color, start, end, LASER_WIDTH)
                pygame.draw.line(screen, (255, 245, 224), start, end, 2)
    elif attack.pattern == FinalPattern.GRID:
        for cell in grid_cells():
            rect = grid_cell(cell)
            if warning and attack.grid_values is not None:
                value = attack.grid_values[cell]
                preview = pygame.Surface(rect.size, pygame.SRCALPHA)
                preview.fill((value, value, value, 120))
                screen.blit(preview, rect.topleft)
            tile = threshold_tile(rect.size, cell in attack.safe_cells, warning)
            screen.blit(tile, rect.topleft)
            if warning and attack.grid_values is not None:
                draw_centered_text(screen, str(attack.grid_values[cell]), 20, (225, 225, 225), (rect.centerx, rect.centery + 22))
        if warning:
            draw_centered_text(screen, "UMBRAL: 145", 24, (255, 220, 145), (cfg.PLAYFIELD_LEFT + 90, cfg.PLAYFIELD_TOP + 14))


def draw_final_rage(screen: pygame.Surface, boss: Boss, elapsed: float) -> None:
    pulse = (1 + sin(elapsed * 14)) / 2
    glow = radial_glow(67, (255, 93, 99), 140)
    screen.blit(glow, glow.get_rect(center=boss.position))
    pygame.draw.circle(screen, (250, 99, 100), boss.position, round(41 + 7 * pulse), 2)
    for index in range(6):
        offset = Vector2(47 + 6 * pulse, 0).rotate(elapsed * 135 + index * 60)
        pygame.draw.circle(screen, (255, 180, 122), boss.position + offset, 3)


def draw_final_burst(screen: pygame.Surface, center: Vector2, remaining: float) -> None:
    progress = 1 - remaining / cfg.FINAL_DEFEAT_ANIMATION_TIME
    layer = attack_glow_layer()
    layer.fill((0, 0, 0, 0))
    colors = ((255, 224, 137), (255, 157, 112), (247, 129, 185), (146, 224, 255))
    opacity = round(255 * (1 - progress))
    for index in range(3):
        radius = round(21 + 221 * progress / (1 + index * 0.58))
        pygame.draw.circle(layer, (*colors[index], opacity // (index + 1)), center, radius, 4 - index)
    for index in range(32):
        direction = Vector2(1, 0).rotate(index * 137.51)
        distance = (88 + (index * 31) % 150) * progress
        point = center + direction * distance
        size = round(4 + (index % 4) * (1 - progress) * 2)
        fragment = pygame.Rect(0, 0, size, size)
        fragment.center = point
        pygame.draw.line(layer, (*colors[index % len(colors)], opacity // 2),
                         point - direction * min(distance, 26), point, 2)
        pygame.draw.rect(layer, (*colors[index % len(colors)], opacity), fragment)
    screen.blit(layer, (0, 0))
    if progress < 0.4:
        flash = radial_glow(78, (255, 246, 209), round(225 * (1 - progress / 0.4) / 15) * 15)
        screen.blit(flash, flash.get_rect(center=center))


@cache
def threshold_tile(size: tuple[int, int], safe: bool, warning: bool) -> pygame.Surface:
    tile = pygame.Surface(size, pygame.SRCALPHA)
    width, height = size
    if safe:
        tile.fill((60, 185, 159, 31))
        pygame.draw.rect(tile, (123, 215, 185, 133), tile.get_rect(), 1)
        x, y = width // 2, height // 2
        pygame.draw.lines(tile, (156, 243, 204, 180), False, ((x - 7, y), (x - 2, y + 5), (x + 8, y - 6)), 2)
    else:
        color = (251, 186, 103) if warning else (255, 119, 139)
        tile.fill((*color, 30 if warning else 77))
        pygame.draw.rect(tile, (*color, 230), tile.get_rect(), 2)
        for x in range(-height, width, 22):
            pygame.draw.line(tile, (*color, 80 if warning else 155), (x, height), (x + height, 0), 2)
        draw_centered_text(tile, "!", 30, color, (width // 2, height // 2))
    return tile


CHALK = (191, 250, 208)


def draw_enemy_warning(screen: pygame.Surface, enemy: Enemy) -> None:
    if enemy.phase != EnemyPhase.WARNING:
        return
    if enemy.kind == EnemyKind.PROFESSOR:
        progress = 1 - enemy.timer / cfg.PROFESSOR_PULSE_WARNING
        radius = cfg.PROFESSOR_PULSE_RADIUS
        pygame.draw.circle(screen, (96, 151, 127), enemy.position, radius, 1)
        pygame.draw.circle(screen, CHALK, enemy.position, max(2, round(radius * progress)), 2)
    elif enemy.kind == EnemyKind.DEADLINE:
        center = enemy.position
        progress = 1 - max(0.0, enemy.timer) / cfg.DEADLINE_FUSE
        glow = radial_glow(52, (255, 136, 68), 125 if int(progress * 8) % 2 else 195)
        screen.blit(glow, glow.get_rect(center=center))
        pygame.draw.circle(screen, (255, 172, 101), center, cfg.DEADLINE_BLAST_RADIUS, 3)
        radius = round(21 + progress * (cfg.DEADLINE_BLAST_RADIUS - 21))
        pygame.draw.circle(screen, (255, 202, 133), center, radius, 2)
    elif enemy.kind == EnemyKind.EXAM:
        draw_exam_charge_cue(screen, enemy)
    elif enemy.kind == BossKind.TU2:
        duration = cfg.TU2_BRANCH_TIME if enemy.dash_leg == 2 else cfg.TU2_DASH_TIME
        distance = cfg.TU2_DASH_SPEED * duration
        draw_dash_warning(screen, enemy, distance)


def draw_deadline_burst(screen: pygame.Surface, center: Vector2, remaining: float) -> None:
    progress = 1 - remaining / cfg.DEADLINE_BLAST_FLASH
    radius = cfg.DEADLINE_BLAST_RADIUS
    pygame.draw.circle(screen, (255, 217, 152), center, radius, 5)
    pygame.draw.circle(screen, (255, 157, 83), center, round(radius * (0.35 + 0.65 * progress)), 3)
    for index in range(9):
        forward = Vector2(1, 0).rotate(index * 40)
        point = center + forward * radius * (0.42 + progress * 0.41)
        pygame.draw.line(screen, (255, 240, 197), point - forward * 10, point, 3)


def draw_dash_warning(screen: pygame.Surface, enemy: Enemy, distance: float) -> None:
    direction = enemy.dash_direction
    start = enemy.position + direction * enemy.stats.radius
    end = enemy.position + direction * distance
    side = Vector2(-direction.y, direction.x) * 12
    color = (255, 221, 145)
    if isinstance(enemy, Boss):
        color = BRANCH_MAGENTA if enemy.dash_leg == 2 else BRANCH_AMBER
        layer = attack_glow_layer()
        layer.fill((0, 0, 0, 0))
        width = 2 * enemy.stats.radius
        duration = cfg.TU2_BRANCH_WARNING if enemy.dash_leg == 2 else cfg.TU2_DASH_WARNING
        progress = 1 - enemy.timer / duration
        pygame.draw.line(layer, (*color, round(35 + 68 * progress)), enemy.position, end, width)
        screen.blit(layer, (0, 0))
        draw_dashed_line(screen, color, start, end)
        for part in (0.26, 0.52, 0.78):
            tip = start.lerp(end, part)
            pygame.draw.lines(screen, color, False, (tip - direction * 10 + side, tip, tip - direction * 10 - side), 2)
    else:
        pygame.draw.line(screen, color, start, end, 3)
    pygame.draw.lines(screen, color, False, (end - direction * 18 + side, end, end - direction * 18 - side), 3)


def draw_dash_trail(screen: pygame.Surface, boss: Boss) -> None:
    duration = cfg.TU2_BRANCH_TIME if boss.dash_leg == 2 else cfg.TU2_DASH_TIME
    reach = min(100.0, max(0.0, duration - boss.timer) * cfg.TU2_DASH_SPEED)
    color = BRANCH_MAGENTA if boss.dash_leg == 2 else BRANCH_AMBER
    for index in range(5, 0, -1):
        point = boss.position - boss.dash_direction * (reach * index / 5)
        glow = radial_glow(30 - 2 * index, color, 160 - 18 * index)
        screen.blit(glow, glow.get_rect(center=point))


def draw_exam_charge_cue(screen: pygame.Surface, enemy: Enemy) -> None:
    progress = max(0.0, min(1.0, 1.0 - enemy.timer / cfg.EXAM_WARNING_TIME))
    # Brillo rojo creciente bajo el Examen al cargar (puro estilo Brotato, sin línea direccional).
    glow = radial_glow(enemy.stats.radius + 14, (255, 68, 76), round(45 + 115 * progress) // 10 * 10)
    screen.blit(glow, glow.get_rect(center=enemy.position))


def draw_exam_dash_trail(screen: pygame.Surface, enemy: Enemy) -> None:
    direction = enemy.dash_direction
    if not direction.length_squared():
        return
    radius = enemy.stats.radius
    ghost_base = exam_charge_sprite(radius, 7)
    for index in (3, 2, 1):
        point = enemy.position - direction * (index * 13)
        ghost = ghost_base.copy()
        ghost.set_alpha(45 + (3 - index) * 35)
        screen.blit(ghost, ghost.get_rect(midbottom=(round(point.x), round(point.y + radius))))


@cache
def exam_charge_sprite(radius: int, level: int) -> pygame.Surface:
    base = enemy_sprite(EnemyKind.EXAM, radius).copy()
    if level <= 0:
        return base
    t = min(1.0, level / 8.0)
    green_blue = round(255 * (1.0 - 0.78 * t))
    base.fill((255, green_blue, green_blue, 255), special_flags=pygame.BLEND_RGBA_MULT)
    return base


def load_enemy_sprite(kind: EnemyKind | BossKind, radius: int) -> pygame.Surface | None:
    try:
        image = pygame.image.load(ASSET_ROOT / "enemies" / f"{kind.value}.png").convert_alpha()
    except (FileNotFoundError, pygame.error):
        return None
    return pygame.transform.smoothscale(image, (2 * radius, 2 * radius))


@cache
def enemy_sprite(kind: EnemyKind, radius: int) -> pygame.Surface:
    asset = load_enemy_sprite(kind, radius)
    if asset is not None:
        return asset
    size = {
        EnemyKind.PROFESSOR: 40, EnemyKind.EXAM: 36, EnemyKind.COMPUTER: 50, EnemyKind.DEADLINE: 42,
    }[kind]
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    ink = (31, 29, 42)
    if kind == EnemyKind.PROFESSOR:
        pygame.draw.ellipse(sprite, (124, 84, 160), (4, 17, 32, 22))
        pygame.draw.circle(sprite, (236, 172, 126), (20, 14), 11)
        pygame.draw.line(sprite, ink, (10, 13), (30, 13), 3)
        pygame.draw.circle(sprite, ink, (15, 15), 4, 2)
        pygame.draw.circle(sprite, ink, (25, 15), 4, 2)
        pygame.draw.polygon(sprite, (243, 222, 227), ((19, 24), (23, 24), (21, 34)))
    elif kind == EnemyKind.EXAM:
        paper = ((4, 1), (23, 1), (32, 10), (32, 34), (4, 34))
        pygame.draw.polygon(sprite, (255, 238, 198), paper)
        pygame.draw.polygon(sprite, (80, 42, 54), paper, 2)
        pygame.draw.polygon(sprite, (255, 163, 110), ((23, 2), (23, 10), (31, 10)))
        pygame.draw.line(sprite, (173, 45, 64), (17, 9), (17, 22), 4)
        pygame.draw.circle(sprite, (173, 45, 64), (17, 27), 3)
    elif kind == EnemyKind.COMPUTER:
        pygame.draw.rect(sprite, (121, 146, 175), (2, 2, 46, 38), border_radius=6)
        pygame.draw.rect(sprite, (25, 40, 53), (6, 6, 38, 29), border_radius=4)
        pygame.draw.rect(sprite, (121, 146, 175), (16, 38, 18, 8), border_radius=2)
        font = pygame.font.Font(None, 13)
        for label, y, color in (("SIN", 10, (171, 235, 197)), ("TOKENS", 20, (171, 235, 197)), ("429", 37, ink)):
            text = font.render(label, True, color)
            sprite.blit(text, text.get_rect(midtop=(25, y)))
    elif kind == EnemyKind.DEADLINE:
        pygame.draw.circle(sprite, (187, 70, 90), (21, 22), 18)
        pygame.draw.circle(sprite, (255, 229, 192), (21, 22), 13)
        pygame.draw.rect(sprite, (187, 70, 90), (17, 0, 8, 7), border_radius=2)
        pygame.draw.lines(sprite, ink, False, ((21, 13), (21, 22), (27, 26)), 2)
    if size != 2 * radius:
        return pygame.transform.smoothscale(sprite, (2 * radius, 2 * radius))
    return sprite


def draw_enemy(screen: pygame.Surface, enemy: Enemy, enraged: bool = False) -> None:
    radius = enemy.stats.radius
    x, y = round(enemy.position.x), round(enemy.position.y)
    pygame.draw.ellipse(screen, (26, 31, 39), (x - radius + 2, y + radius - 10, 2 * radius - 4, 10))
    if isinstance(enemy, Boss):
        display_radius = round(radius * BOSS_VISUAL_SCALE.get(enemy.kind, 1.0))
        sprite = boss_sprite(enemy.kind, display_radius, enraged=enraged if enemy.kind == BossKind.FINAL else False)
        screen.blit(sprite, sprite.get_rect(midbottom=(x, y + radius)))
        return
    if enemy.kind == EnemyKind.EXAM and enemy.phase == EnemyPhase.WARNING:
        progress = max(0.0, min(1.0, 1.0 - enemy.timer / cfg.EXAM_WARNING_TIME))
        level = max(1, min(8, round(progress * 8)))
        sprite = exam_charge_sprite(radius, level)
        # Encoge ligeramente y retrocede con temblor como un toro cargando el ataque.
        scale_x = 1.0 + 0.14 * progress
        scale_y = 1.0 - 0.12 * progress
        w, h = sprite.get_size()
        squashed = pygame.transform.smoothscale(sprite, (max(1, round(w * scale_x)), max(1, round(h * scale_y))))
        direction = enemy.dash_direction
        pullback = -direction * (5.5 * progress) if direction.length_squared() else Vector2()
        perp = Vector2(-direction.y, direction.x) if direction.length_squared() else Vector2(1, 0)
        shake = perp * (sin(progress * 44.0) * (1.2 + 2.4 * progress))
        draw_pos = enemy.position + pullback + shake
        screen.blit(squashed, squashed.get_rect(midbottom=(round(draw_pos.x), round(draw_pos.y + radius))))
        return
    if enemy.kind == EnemyKind.EXAM and enemy.phase == EnemyPhase.DASHING:
        sprite = exam_charge_sprite(radius, 8)
        screen.blit(sprite, sprite.get_rect(midbottom=(x, y + radius)))
        return
    sprite = enemy_sprite(enemy.kind, radius)
    screen.blit(sprite, sprite.get_rect(midbottom=(x, y + radius)))


BOSS_LOOK = {
    BossKind.TU1: ("Diego el vago", (155, 110, 198)),
    BossKind.TU2: ("Diego el faltón", (220, 127, 87)),
    BossKind.TU3: ("Diego el chambeador", (89, 179, 160)),
    BossKind.FINAL: ("el Profesor", (211, 183, 111)),
}
BOSS_VISUAL_SCALE = {BossKind.TU1: 1.15, BossKind.TU2: 1.19, BossKind.TU3: 1.23}


@cache
def load_enemy_asset(filename: str, radius: int) -> pygame.Surface | None:
    try:
        image = pygame.image.load(ASSET_ROOT / "enemies" / filename).convert_alpha()
    except (FileNotFoundError, pygame.error):
        return None
    size = 2 * radius
    return pygame.transform.smoothscale(image, (size, size))


@cache
def boss_sprite(kind: BossKind, radius: int, enraged: bool = False) -> pygame.Surface:
    if kind in (BossKind.TU1, BossKind.TU2, BossKind.TU3):
        return character_sprite(kind.value, 2 * radius)
    if kind == BossKind.FINAL:
        variant = "profesor_final_examen_v2.png" if enraged else "profesor_final_base_v2.png"
        asset = load_enemy_asset(variant, radius) or load_enemy_sprite(kind, radius)
        if asset is not None:
            return asset
    sprite = pygame.Surface((64, 64), pygame.SRCALPHA)
    color = BOSS_LOOK[kind][1]
    ink = (40, 31, 42)
    pygame.draw.ellipse(sprite, ink, (9, 30, 46, 31))
    pygame.draw.ellipse(sprite, color, (11, 31, 42, 25))
    pygame.draw.circle(sprite, (238, 188, 145), (32, 23), 15)
    pygame.draw.arc(sprite, ink, (17, 6, 30, 29), 0, 3.14, 6)
    for eye in (26, 38):
        pygame.draw.circle(sprite, ink, (eye, 23), 2)
    if kind == BossKind.TU1:
        pygame.draw.arc(sprite, color, (13, 4, 38, 37), 0, 3.14, 6)
        pygame.draw.lines(sprite, (224, 198, 239), False, ((23, 40), (26, 48), (37, 48), (40, 40)), 2)
    elif kind == BossKind.TU2:
        pygame.draw.line(sprite, (255, 206, 149), (18, 46), (46, 46), 4)
    elif kind == BossKind.TU3:
        pygame.draw.rect(sprite, (32, 93, 99), (11, 36, 11, 17), border_radius=4)
        pygame.draw.line(sprite, (204, 230, 214), (24, 36), (37, 54), 4)
    else:
        pygame.draw.line(sprite, ink, (18, 23), (46, 23), 4)
        pygame.draw.polygon(sprite, (94, 59, 72), ((29, 38), (35, 38), (34, 50), (32, 54), (30, 50)))
    return pygame.transform.smoothscale(sprite, (2 * radius, 2 * radius))


def draw_boss_health(screen: pygame.Surface, boss: Boss, x: int, y: int) -> None:
    color = BOSS_LOOK[boss.kind][1]
    bar = pygame.Rect(0, 0, 92, 6)
    bar.midbottom = (x, y - 5)
    bar.clamp_ip(screen.get_rect())
    draw_meter(screen, bar, boss.hp / boss.max_hp, color)


def draw_projectile(screen: pygame.Surface, shot: Projectile) -> None:
    if not shot.hostile and shot.weapon == WeaponKind.PENCIL:
        size = 9 - round(4 * shot.forming / cfg.PIXEL_FORM_TIME)
        box = pygame.Rect(0, 0, size, size)
        box.center = shot.position
        if shot.charged:
            direction = shot.velocity.normalize()
            for offset, color in ((16, (55, 115, 131)), (8, (73, 180, 193))):
                if shot.forming > 0:
                    break
                trail = box.inflate(-3, -3)
                trail.center = shot.position - direction * offset
                pygame.draw.rect(screen, color, trail)
            pygame.draw.rect(screen, (191, 255, 255), box.inflate(4, 4), 1)
        pygame.draw.rect(screen, (27, 62, 77), box)
        pygame.draw.rect(screen, (91, 231, 242), box.inflate(-4, -4))
        return
    x, y = shot.position
    radius = shot.radius
    if shot.rgb is not None:
        color = RGB_COLORS[shot.rgb]
        pygame.draw.circle(screen, (36, 31, 51), shot.position, radius + 2)
        if shot.rgb == RGBChannel.RED:
            pygame.draw.circle(screen, color, shot.position, radius)
        elif shot.rgb == RGBChannel.GREEN:
            pygame.draw.polygon(screen, color, ((x, y - radius), (x + radius, y), (x, y + radius), (x - radius, y)))
        else:
            pygame.draw.polygon(screen, color, ((x, y - radius), (x + radius, y + radius), (x - radius, y + radius)))
        pygame.draw.circle(screen, (246, 244, 247), shot.position, 2)
    elif shot.hostile:
        if shot.source == EnemyKind.COMPUTER:
            forward = shot.velocity.normalize()
            tail = shot.position - forward * 17
            glow = radial_glow(radius + 7, (255, 107, 181), 150)
            screen.blit(glow, glow.get_rect(center=shot.position))
            pygame.draw.line(screen, (246, 115, 179), tail, shot.position, 5)
            pygame.draw.circle(screen, (255, 160, 215), shot.position, radius - 1)
            pygame.draw.line(screen, (255, 238, 236), shot.position - forward * 9, shot.position, 2)
        elif shot.source == BossKind.TU1:
            rect = pygame.Rect(0, 0, radius * 2, radius * 2)
            rect.center = shot.position
            pygame.draw.rect(screen, (33, 61, 82), rect)
            pygame.draw.rect(screen, BUS_CYAN, rect.inflate(-4, -4))
            pygame.draw.rect(screen, (208, 252, 255), (rect.left + 3, rect.top + 3, 4, 4))
        elif shot.source == BossKind.TU3:
            glow = radial_glow(radius + 7, (255, 141, 126), 150)
            screen.blit(glow, glow.get_rect(center=shot.position))
            pygame.draw.circle(screen, (255, 145, 133), shot.position, radius, 3)
            pygame.draw.circle(screen, (255, 228, 182), shot.position, 2)
        else:
            if shot.source == BossKind.TU2:
                forward = shot.velocity.normalize()
                tail = shot.position - forward * 17
                side = forward.rotate(90) * radius
                flare = radial_glow(9, BRANCH_AMBER, 125)
                screen.blit(flare, flare.get_rect(center=tail))
                nose = shot.position + forward * radius
                pygame.draw.lines(screen, BRANCH_AMBER, False, (tail + side, nose, tail - side), 4)
            else:
                pygame.draw.polygon(screen, (255, 111, 130), ((x, y - radius), (x + radius, y),
                                                              (x, y + radius), (x - radius, y)))
                pygame.draw.circle(screen, (255, 225, 215), shot.position, 2)
    elif shot.weapon == WeaponKind.TIGER:
        forward = shot.velocity.normalize()
        side = Vector2(-forward.y, forward.x)
        focus = shot.can_pierce_basic or shot.pierced_enemy is not None
        color = (255, 242, 174) if focus else (255, 217, 106)
        if focus:
            glow = radial_glow(radius + 9, color, 140)
            screen.blit(glow, glow.get_rect(center=shot.position))
        for index in (-1, 0, 1):
            start = shot.position + side * (index * 5 - 3) - forward * radius
            end = shot.position + side * (index * 5 + 3) + forward * radius
            pygame.draw.line(screen, color, start, end, 3)
    else:
        pygame.draw.line(screen, (255, 231, 147), (x - radius, y), (x + radius, y), 2)
        pygame.draw.line(screen, (255, 231, 147), (x, y - radius), (x, y + radius), 2)


def draw_meter(screen: pygame.Surface, rect: pygame.Rect, ratio: float, color: tuple[int, int, int]) -> None:
    pygame.draw.rect(screen, (22, 29, 41), rect, border_radius=3)
    pygame.draw.rect(screen, (102, 120, 131), rect, width=1, border_radius=3)
    fill = rect.inflate(-2, -2)
    fill.width = round(fill.width * max(0., min(1., ratio)))
    pygame.draw.rect(screen, color, fill, border_radius=2)


def draw_player_bars(screen: pygame.Surface, player: Player, state: ProgressionState) -> None:
    panel = pygame.Rect(13, 13, 272, 54)
    center_x, timer_y = panel.centerx, panel.bottom + 15
    pygame.draw.rect(screen, (22, 28, 39), panel, border_radius=5)
    draw_centered_text(screen, "Vida", 19, (240, 247, 250), (42, panel.y + 13))
    ratio = player.hp / player.max_hp
    color = (112, 235, 169) if ratio > 0.35 else (255, 132, 127)
    draw_meter(screen, pygame.Rect(68, panel.y + 9, 132, 9), ratio, color)
    draw_centered_text(screen, f"{ceil(player.hp)}/{ceil(player.max_hp)}", 18, (240, 247, 250), (242, panel.y + 13))
    draw_centered_text(screen, "XP", 19, (240, 247, 250), (42, panel.y + 39))
    draw_meter(screen, pygame.Rect(68, panel.y + 35, 132, 9), state.xp / state.xp_needed, (123, 200, 255))
    xp = f"{state.xp:g}".replace(".", ",")
    draw_centered_text(screen, f"{xp}/{state.xp_needed}", 18, (240, 247, 250), (242, panel.y + 39))
    if player.god_remaining > 0:
        remaining = f"{ceil(player.god_remaining * 10) / 10:.1f}".replace(".", ",")
        text = text_sprite(f"MODO GOD · {remaining} s", 19, (255, 239, 193))
        label = text.get_rect(center=(center_x, timer_y))
        label.clamp_ip(pygame.Rect(6, 5, ARENA_WIDTH - 12, ARENA_HEIGHT - 18))
        frame = label.inflate(10, 11)
        pygame.draw.rect(screen, (37, 30, 51), frame, border_radius=5)
        screen.blit(text, label)
        meter = pygame.Rect(frame.x + 4, frame.bottom - 6, frame.width - 8, 5)
        color = GOD_COLORS[int((cfg.GOD_DURATION - player.god_remaining) * 10) % len(GOD_COLORS)]
        draw_meter(screen, meter, player.god_remaining / cfg.GOD_DURATION, color)


def draw_pause_stats(screen: pygame.Surface, player: Player, state: ProgressionState) -> None:
    panel = pygame.Rect(0, 0, 252, 218)
    layer = pygame.Surface(panel.size, pygame.SRCALPHA)
    pygame.draw.rect(layer, (27, 35, 48, 222), panel, border_radius=10)
    pygame.draw.rect(layer, (105, 126, 145), panel, 1, border_radius=10)
    draw_centered_text(layer, "Estadísticas", 26, (249, 227, 167), (panel.centerx, 18))
    resistance = 1 - cfg.CHEST_DAMAGE_MULTIPLIER if ArmorPiece.CHEST in player.pieces else 0
    rows = (
        ("Nivel", f"{state.level}  ·  {state.xp:g}/{state.xp_needed} XP"),
        ("Daño", f"+{player.damage_multiplier - 1:.0%}"),
        ("Cooldown entre ataques", f"{1 / player.fire_rate_multiplier - 1:.0%}"),
        ("Alcance", f"+{player.range_multiplier - 1:.0%}"),
        ("Velocidad", f"{player.movement_speed:.0f} px/s"),
        ("Resistencia", f"{resistance:.0%}"),
        ("Proyectiles extra", str(player.extra_projectiles)),
    )
    for index, (label, value) in enumerate(rows):
        y = 36 + index * 19
        layer.blit(text_sprite(label, 19, (176, 204, 222)), (panel.left + 12, y))
        number = text_sprite(value, 19, (240, 247, 250))
        layer.blit(number, number.get_rect(topright=(panel.right - 12, y)))
    draw_centered_text(layer, "Poderes", 20, (249, 227, 167), (panel.centerx, 178))
    draw_armor_status(layer, player)
    screen.blit(layer, layer.get_rect(bottomleft=(14, screen.get_height() - 14)))


REWARD_TEXT = {
    ArmorPiece.HELMET: ("Mouse orbital + Rebote", "+25 % daño · 1/3 Diegos"),
    ArmorPiece.CHEST: ("Minas Supr + Resistencia", "−20 % daño recibido · 2/3 Diegos"),
    ArmorPiece.BOOTS: ("Velocidad + Impulso", "+20 % velocidad · 3/3 Diegos"),
}


def draw_armor_status(screen: pygame.Surface, player: Player) -> None:
    marks = ("Mouse", "Mina Supr", "Forma Tigre")
    for index, piece in enumerate(ArmorPiece):
        slot = pygame.Rect(9 + index * 79, 191, 76, 20)
        owned = player.tiger_form if index == 2 else (piece in player.pieces)
        gold = (246, 184, 82) if owned else (122, 130, 139)
        pygame.draw.rect(screen, (30, 34, 43), slot, border_radius=6)
        pygame.draw.rect(screen, gold, slot, 1, border_radius=6)
        draw_centered_text(screen, marks[index], 16, gold, slot.center)


def draw_reward(screen: pygame.Surface, piece: ArmorPiece, tiger_form: bool) -> None:
    if tiger_form:
        title = "Forma Tigre"
        panel = pygame.Rect(0, 0, 280, 48)
        panel.midtop = (640, 628)
        pygame.draw.rect(screen, (34, 34, 44), panel, border_radius=11)
        pygame.draw.rect(screen, (231, 175, 83), panel, 2, border_radius=11)
        draw_centered_text(screen, title, 28, (255, 223, 146), panel.center)
        return
    title, subtitle = REWARD_TEXT[piece]
    title_w = text_sprite(title, 26, (255, 223, 146)).get_width()
    sub_w = text_sprite(subtitle, 19, (238, 230, 217)).get_width()
    width = max(360, title_w + 40, sub_w + 40)
    panel = pygame.Rect(0, 0, width, 54)
    panel.midtop = (640, 624)
    pygame.draw.rect(screen, (34, 34, 44), panel, border_radius=11)
    pygame.draw.rect(screen, (231, 175, 83), panel, 2, border_radius=11)
    draw_centered_text(screen, title, 26, (255, 223, 146), (640, panel.top + 18))
    draw_centered_text(screen, subtitle, 19, (238, 230, 217), (640, panel.top + 38))


@lru_cache(maxsize=256)
def text_sprite(text: str, size: int, color: tuple[int, int, int]) -> pygame.Surface:
    return pygame.font.Font(None, size).render(text, True, color)


def draw_centered_text(
    screen: pygame.Surface, text: str, size: int, color: tuple[int, int, int], center: tuple[int, int]
) -> None:
    label = text_sprite(text, size, color)
    screen.blit(label, label.get_rect(center=center))


@cache
def token_sprite(brand: TokenBrand) -> pygame.Surface:
    asset_name = {
        TokenBrand.CHATGPT: "chatgpt",
        TokenBrand.CLAUDE: "claude",
        TokenBrand.GEMINI: "gemini",
    }[brand]
    asset = item_sprite(asset_name, 26)
    if asset is not None:
        return asset
    text, color = {
        TokenBrand.CHATGPT: ("GPT", (150, 231, 201)),
        TokenBrand.CLAUDE: ("CL", (253, 193, 151)),
        TokenBrand.GEMINI: ("G", (182, 200, 255)),
    }[brand]
    icon = pygame.Surface((26, 26), pygame.SRCALPHA)
    pygame.draw.circle(icon, (26, 31, 39), (13, 13), 13)
    pygame.draw.circle(icon, color, (13, 13), 11)
    draw_centered_text(icon, text, 13, (27, 36, 52), (13, 13))
    return icon


@cache
def coffee_sprite() -> pygame.Surface:
    asset = item_sprite("cafe", 30)
    if asset is not None:
        return asset
    icon = pygame.Surface((26, 30), pygame.SRCALPHA)
    pygame.draw.ellipse(icon, (26, 31, 39), (1, 24, 24, 5))
    pygame.draw.rect(icon, (251, 204, 146), (16, 11, 9, 10), width=3, border_radius=3)
    pygame.draw.rect(icon, (251, 204, 146), (2, 9, 17, 16), border_radius=3)
    pygame.draw.ellipse(icon, (114, 63, 55), (2, 8, 17, 6))
    pygame.draw.lines(icon, (248, 231, 200), False, ((9, 6), (8, 4), (10, 1)), 2)
    return icon


def draw_clock(screen: pygame.Surface, elapsed_time: float) -> None:
    minutes, seconds = divmod(int(elapsed_time), 60)
    clock_label = text_sprite(f"{minutes}:{seconds:02}", 34, (239, 240, 238))
    clock_rect = clock_label.get_rect(topright=(ARENA_WIDTH - 22, 19))
    pygame.draw.rect(screen, (26, 31, 39), clock_rect.inflate(24, 12), border_radius=6)
    screen.blit(clock_label, clock_rect)


UPGRADE_TEXT = {
    Upgrade.NOTES: ("Daño", cfg.UPGRADE_DAMAGE_INCREASE, "de daño"),
    Upgrade.ATTACK_SPEED: ("Velocidad de ataque", cfg.UPGRADE_FIRE_RATE_INCREASE, "de velocidad de ataque"),
    Upgrade.QUESTION_BANK: ("Banco de exámenes", 0, ""),
    Upgrade.CALCULATOR: ("Alcance", cfg.UPGRADE_RANGE_INCREASE, "de alcance"),
    Upgrade.BACKPACK: ("Vida máxima", cfg.UPGRADE_MAX_HP_INCREASE, "de vida máxima y cura parcial"),
    Upgrade.RUN_TO_EXAM: ("Velocidad de movimiento", cfg.UPGRADE_SPEED_INCREASE, "de velocidad"),
}


UPGRADE_ICONS = {
    Upgrade.NOTES: "mejora_dano",
    Upgrade.ATTACK_SPEED: "mejora_velocidad_ataque",
    Upgrade.QUESTION_BANK: "mejora_banco_examenes",
    Upgrade.CALCULATOR: "mejora_alcance",
    Upgrade.BACKPACK: "mejora_vida_maxima",
    Upgrade.RUN_TO_EXAM: "mejora_velocidad_movimiento",
}

UPGRADE_ACCENTS = {
    Upgrade.NOTES: (247, 108, 102),
    Upgrade.ATTACK_SPEED: (92, 226, 244),
    Upgrade.QUESTION_BANK: (245, 198, 84),
    Upgrade.CALCULATOR: (118, 198, 252),
    Upgrade.BACKPACK: (84, 218, 132),
    Upgrade.RUN_TO_EXAM: (176, 128, 245),
}


@cache
def modal_shade(alpha: int = 205) -> pygame.Surface:
    shade = pygame.Surface(ARENA_SIZE, pygame.SRCALPHA)
    shade.fill((12, 18, 28, alpha))
    return shade


def draw_upgrade_menu(screen: pygame.Surface, state: ProgressionState, player: Player) -> None:
    screen.blit(modal_shade(), (0, 0))
    draw_centered_text(screen, f"Nivel {state.level} · Elige una mejora", 44, (243, 246, 249), (640, 182))
    card_w, card_h, gap = 296, 232, 22
    step = card_w + gap
    start_x = 640 - (len(state.upgrades) * card_w + (len(state.upgrades) - 1) * gap) // 2
    card_y = 224
    for index, upgrade in enumerate(state.upgrades, start=1):
        title, increase, trait = UPGRADE_TEXT[upgrade]
        accent = UPGRADE_ACCENTS[upgrade]
        count = player.upgrade_counts.get(upgrade, 0)
        description = f"{increase:+.0%} {trait}"
        if upgrade == Upgrade.BACKPACK:
            description = f"+{increase} HP máximos y cura {increase} HP"
        if upgrade == Upgrade.QUESTION_BANK:
            description = "Raro · Lápiz +1 proyectil ligero"
        card = pygame.Rect(start_x + step * (index - 1), card_y, card_w, card_h)
        # Sombra suave y cuerpo de tarjeta con borde del color de acento.
        pygame.draw.rect(screen, (11, 16, 24), card.move(0, 6), border_radius=14)
        pygame.draw.rect(screen, (34, 46, 62), card, border_radius=14)
        pygame.draw.rect(screen, accent, card, width=2, border_radius=14)

        # Recuadro oscuro destacado para el ícono (64x64 dentro de caja 84x84).
        badge = pygame.Rect(0, 0, 84, 84)
        badge.center = (card.centerx, card.top + 64)
        pygame.draw.rect(screen, (22, 31, 44), badge, border_radius=12)
        dim_accent = tuple(max(30, round(c * 0.58)) for c in accent)
        pygame.draw.rect(screen, dim_accent, badge, width=1, border_radius=12)
        icon = ui_icon(UPGRADE_ICONS[upgrade], 64)
        if icon is not None:
            screen.blit(icon, icon.get_rect(center=badge.center))

        # Tecla [1] / [2] / [3] en el color de acento.
        key = pygame.Rect(card.left + 14, card.top + 14, 30, 28)
        pygame.draw.rect(screen, accent, key, border_radius=6)
        draw_centered_text(screen, str(index), 23, (22, 31, 44), key.center)

        title_size = 27 if len(title) > 16 else 31
        draw_centered_text(screen, title, title_size, (244, 247, 250), (card.centerx, card.top + 132))
        draw_centered_text(screen, description, 20, (204, 224, 238), (card.centerx, card.top + 166))

        # Indicador visual de nivel (pips + texto discreto).
        limit = cfg.UPGRADE_LIMITS[upgrade]
        rank = count + 1
        pip_w, pip_gap = 22, 6
        pips_total = limit * pip_w + (limit - 1) * pip_gap
        pip_x = card.centerx - pips_total // 2
        pip_y = card.top + 194
        for pip in range(limit):
            pip_rect = pygame.Rect(pip_x + pip * (pip_w + pip_gap), pip_y, pip_w, 6)
            fill = accent if pip < count else ((dim_accent) if pip == count else (54, 68, 86))
            pygame.draw.rect(screen, fill, pip_rect, border_radius=3)
            if pip == count:
                pygame.draw.rect(screen, accent, pip_rect, width=1, border_radius=3)
        draw_centered_text(screen, f"Mejora {rank}/{limit}", 17, (162, 190, 210), (card.centerx, card.top + 214))

    countdown = ceil(state.choice_remaining)
    draw_centered_text(screen, f"Elección automática en {countdown} s", 24, (218, 237, 242), (640, 492))
    timer = pygame.Rect(525, 514, 230, 7)
    pygame.draw.rect(screen, (60, 78, 96), timer, border_radius=4)
    timer.width = round(timer.width * state.choice_remaining / cfg.UPGRADE_CHOICE_TIME)
    pygame.draw.rect(screen, (156, 218, 220), timer, border_radius=4)

MENU_BUTTONS = {
    "Jugar": pygame.Rect(500, 347, 280, 56),
    "Reanudar": pygame.Rect(500, 317, 280, 56),
    "Volver al inicio": pygame.Rect(500, 389, 280, 56),
}


def draw_menu(screen: pygame.Surface, title: str, buttons: tuple[str, ...]) -> None:
    screen.blit(modal_shade(174), (0, 0))
    draw_centered_text(screen, title, 58, (249, 227, 167), (640, 245))
    for label in buttons:
        rect = MENU_BUTTONS[label]
        hover = rect.collidepoint(pygame.mouse.get_pos())
        button = pygame.Surface(rect.size, pygame.SRCALPHA)
        color = (67, 106, 122, 232) if hover else (43, 68, 84, 221)
        pygame.draw.rect(button, color, button.get_rect(), border_radius=9)
        screen.blit(button, rect)
        pygame.draw.rect(screen, (156, 218, 220), rect, width=2, border_radius=9)
        draw_centered_text(screen, label, 32, (242, 245, 248), rect.center)
