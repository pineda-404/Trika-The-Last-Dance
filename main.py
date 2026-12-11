import argparse
from array import array
from collections import defaultdict
from collections.abc import Mapping, Sequence
from math import isclose, sin, tau
import os
from random import Random

import pygame

from game.config import (
    ARENA_SIZE,
    BossKind,
    PLAYFIELD_BOTTOM,
    PLAYFIELD_LEFT,
    PLAYFIELD_RIGHT,
    PLAYFIELD_TOP,
    TARGET_FPS,
    WINDOW_TITLE,
)
from game.final_boss import AttackPhase, FinalPattern
from game.render import MENU_BUTTONS, draw_menu, draw_pause_stats, draw_world, make_background
from game.world import World


UPGRADE_KEYS = {
    pygame.K_1: 1, pygame.K_2: 2, pygame.K_3: 3,
    pygame.K_KP1: 1, pygame.K_KP2: 2, pygame.K_KP3: 3,
}


def movement_from_keys(keys: Sequence[bool] | Mapping[int, bool]) -> pygame.Vector2:
    left = keys[pygame.K_a] or keys[pygame.K_LEFT]
    right = keys[pygame.K_d] or keys[pygame.K_RIGHT]
    up = keys[pygame.K_w] or keys[pygame.K_UP]
    down = keys[pygame.K_s] or keys[pygame.K_DOWN]
    return pygame.Vector2(int(right) - int(left), int(down) - int(up))


def make_god_sound() -> pygame.mixer.Sound | None:
    try:
        if pygame.mixer.get_init() is None:
            pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
        rate, sample_format, channels = pygame.mixer.get_init()
        if sample_format != -16:
            return None
        duration = 0.36
        samples = array("h")
        for index in range(round(rate * duration)):
            age = index / rate
            envelope = min(1.0, age / 0.012) * (1 - age / duration) ** 1.5
            chime = sin(tau * (430 * age + 510 * age**2)) + 0.44 * sin(tau * (660 * age + 615 * age**2))
            sweep = 0.25 * sin(tau * (110 * age + 80 * age**2))
            samples.extend([round(7200 * envelope * (chime + sweep))] * channels)
        return pygame.mixer.Sound(buffer=samples)
    except pygame.error:
        return None


def run_game(screen: pygame.Surface, background: pygame.Surface, boss: BossKind | None = None) -> None:
    world = World.for_encounter(boss) if boss else None
    paused = False
    clock = pygame.time.Clock()
    god_sound = make_god_sound()

    while True:
        dt = clock.tick(TARGET_FPS) / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if world is None and MENU_BUTTONS["Jugar"].collidepoint(event.pos):
                    world = World.for_encounter(boss) if boss else World()
                    dt = 0
                elif paused and MENU_BUTTONS["Volver al inicio"].collidepoint(event.pos):
                    world = None
                    paused = False
                elif paused and MENU_BUTTONS["Reanudar"].collidepoint(event.pos):
                    paused = False
                    dt = 0
            elif event.type == pygame.KEYDOWN and world is not None:
                if event.key == pygame.K_ESCAPE:
                    if world.outcome is not None:
                        world = None
                    else:
                        paused = not paused
                        dt = 0
                elif not paused and world.upgrade_choice is None:
                    world.upgrade_choice = UPGRADE_KEYS.get(event.key)

        if world is None:
            screen.blit(background, (0, 0))
            draw_menu(screen, WINDOW_TITLE, ("Jugar",))
        else:
            if not paused:
                god_activations = world.progression.god_activations
                world.step(movement_from_keys(pygame.key.get_pressed()), dt)
                if god_sound is not None and world.progression.god_activations > god_activations:
                    god_sound.play()
            draw_world(screen, background, world)
            if paused:
                draw_menu(screen, "Pausa", ("Reanudar", "Volver al inicio"))
                draw_pause_stats(screen, world.player, world.progression)
        pygame.display.flip()


def smoke_movement(*pressed: int) -> pygame.Vector2:
    keys = defaultdict(bool, dict.fromkeys(pressed, True))
    return movement_from_keys(keys)


def run_headless_smoke(screen: pygame.Surface, background: pygame.Surface) -> None:
    seed = 42
    dt = 1.0 / TARGET_FPS
    cases = [
        ((), (0, 0)),
        ((pygame.K_w,), (0, -1)),
        ((pygame.K_a,), (-1, 0)),
        ((pygame.K_s,), (0, 1)),
        ((pygame.K_d,), (1, 0)),
        ((pygame.K_UP,), (0, -1)),
        ((pygame.K_LEFT,), (-1, 0)),
        ((pygame.K_DOWN,), (0, 1)),
        ((pygame.K_RIGHT,), (1, 0)),
        ((pygame.K_w, pygame.K_d), (1, -1)),
        ((pygame.K_DOWN, pygame.K_LEFT), (-1, 1)),
        ((pygame.K_d, pygame.K_RIGHT), (1, 0)),
        ((pygame.K_a, pygame.K_RIGHT), (0, 0)),
    ]
    Random(seed).shuffle(cases)
    for pressed, direction in cases:
        world = World(rng=Random(seed))
        world.combat.spawn_cooldown = float("inf")
        start = world.player.position.copy()
        movement = smoke_movement(*pressed)
        expected = pygame.Vector2(direction)
        if expected.length_squared() > 1:
            expected = expected.normalize()
        for _ in range(TARGET_FPS):
            world.step(movement, dt)
        displacement = world.player.position - start
        expected *= world.player.speed
        if not isclose(displacement.distance_to(expected), 0, abs_tol=1e-6):
            names = "+".join(pygame.key.name(key) for key in pressed) or "sin teclas"
            raise AssertionError(f"{names}: desplazamiento {displacement}, esperado {expected}")

    world = World(rng=Random(seed))
    world.combat.spawn_cooldown = float("inf")
    radius = world.player.radius
    corners = [
        ((pygame.K_w, pygame.K_a), (PLAYFIELD_LEFT + radius, PLAYFIELD_TOP + radius)),
        ((pygame.K_DOWN, pygame.K_RIGHT), (PLAYFIELD_RIGHT - radius, PLAYFIELD_BOTTOM - radius)),
    ]
    for pressed, corner in corners:
        movement = smoke_movement(*pressed)
        for _ in range(9 * TARGET_FPS):
            world.step(movement, dt)
        if world.player.position != pygame.Vector2(corner):
            raise AssertionError(f"Límites: posición {world.player.position}, esperada {corner}")
        draw_world(screen, background, world)
        pygame.display.flip()

    print(
        f"T01 OK: {len(cases)} casos de movimiento, 4 límites y render SDL dummy "
        f"(seed={seed}, dt=1/{TARGET_FPS} s)."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=WINDOW_TITLE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless-smoke", action="store_true", help="prueba T01 sin ventana")
    mode.add_argument("--simulate", nargs="?", const=42, type=int, metavar="SEMILLA",
                      help="simula una partida reproducible hasta su desenlace (semilla por defecto: 42)")
    mode.add_argument("--jefe", type=BossKind, choices=list(BossKind),
                      help="entra directamente al combate elegido con un equipo predefinido")
    args = parser.parse_args()
    if args.simulate is not None:
        simulate_match(args.simulate)
        return
    if args.headless_smoke:
        os.environ["SDL_VIDEODRIVER"] = "dummy"

    pygame.display.init()
    try:
        pygame.font.init()
        screen = pygame.display.set_mode(ARENA_SIZE)
        pygame.display.set_caption(WINDOW_TITLE)
        background = make_background()
        if args.headless_smoke:
            run_headless_smoke(screen, background)
        else:
            try:
                run_game(screen, background, args.jefe)
            except KeyboardInterrupt:
                print("Partida interrumpida desde la consola.")
                raise SystemExit(130) from None
    finally:
        pygame.quit()


def simulate_match(seed: int = 42) -> None:
    dt = 1.0 / TARGET_FPS
    world = World(rng=Random(seed))
    route = [pygame.Vector2(point) for point in ((350, 195), (930, 195), (930, 525), (350, 525))]
    next_point = 0
    seen_patterns = set()
    while world.outcome is None and world.elapsed_time < 600:
        if world.player.position.distance_squared_to(route[next_point]) <= 32**2:
            next_point = (next_point + 1) % len(route)
        world.upgrade_choice = 1 if world.progression.upgrade_pending else None
        world.step(route[next_point] - world.player.position, dt)
        attack = world.combat.final_attack
        if attack is not None and attack.phase == AttackPhase.ACTIVE:
            seen_patterns.add(attack.pattern)
    bosses = ", ".join(sorted(world.spawned_bosses)) or "ninguno"
    patterns = ", ".join(pattern.value for pattern in FinalPattern if pattern in seen_patterns) or "ninguno"
    elapsed = world.elapsed_time
    label = world.outcome.value if world.outcome is not None else "EN_CURSO"
    print(f"{label}: {elapsed:.2f} s, {world.player.hp:.1f} HP, nivel {world.progression.level}, "
          f"{world.phase}/3 piezas, jefes: {bosses} (semilla {seed}, dt=1/{TARGET_FPS} s).")
    print(f"Patrones activados: {patterns}.")


if __name__ == "__main__":
    main()
