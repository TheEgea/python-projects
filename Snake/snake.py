# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import random

import pygame

# Dimensiones de la ventana del juego
width = 800
height = 600

# Colores
BLACK = (0, 0, 0)
GREEN = (0, 255, 0)
RED = (255, 0, 0)

# Tamaño del bloque y velocidad de la serpiente (movimientos por segundo)
block_size = 20
snake_speed = 10

# Dirección asociada a cada flecha
DIRECTIONS = {
    pygame.K_LEFT: (-block_size, 0),
    pygame.K_RIGHT: (block_size, 0),
    pygame.K_UP: (0, -block_size),
    pygame.K_DOWN: (0, block_size),
}


def random_food(snake_body):
    """Casilla libre al azar (nunca encima de la serpiente)."""
    free = [[x, y]
            for x in range(0, width, block_size)
            for y in range(0, height, block_size)
            if [x, y] not in snake_body]
    return random.choice(free) if free else None


def new_game():
    head = [width // 2, height // 2]
    return {"body": [head], "direction": (0, 0), "food": random_food([head]), "over": False}


def step(game, direction):
    """Avanza un movimiento. `direction` es la última flecha pulsada."""
    body = game["body"]
    # Con cuerpo, no se puede dar media vuelta sobre uno mismo
    reverse = (-game["direction"][0], -game["direction"][1])
    if len(body) == 1 or direction != reverse:
        game["direction"] = direction
    dx, dy = game["direction"]
    if (dx, dy) == (0, 0):
        return
    head = [body[-1][0] + dx, body[-1][1] + dy]
    eats = head == game["food"]
    # La cola se mueve en este turno, así que su casilla queda libre (salvo si come)
    obstacles = body if eats else body[1:]
    if not (0 <= head[0] < width and 0 <= head[1] < height) or head in obstacles:
        game["over"] = True
        return
    body.append(head)
    if eats:
        game["food"] = random_food(body)
        if game["food"] is None:
            game["over"] = True
    else:
        del body[0]


def draw(window, font, game):
    window.fill(BLACK)
    if game["over"]:
        lines = [f"¡Has perdido! Puntos: {len(game['body']) - 1}",
                 "Pulsa Q para salir o C para jugar de nuevo"]
        for i, text in enumerate(lines):
            message = font.render(text, True, RED)
            window.blit(message, message.get_rect(center=(width // 2, height // 2 + i * 50)))
    else:
        if game["food"]:
            pygame.draw.rect(window, RED, [*game["food"], block_size, block_size])
        for block in game["body"]:
            pygame.draw.rect(window, GREEN, [*block, block_size, block_size])
    pygame.display.update()


def main():
    pygame.init()
    window = pygame.display.set_mode((width, height))
    pygame.display.set_caption("Snake Game")
    font = pygame.font.SysFont(None, 40)
    clock = pygame.time.Clock()

    game = new_game()
    direction = (0, 0)
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in DIRECTIONS:
                    direction = DIRECTIONS[event.key]
                elif game["over"] and event.key == pygame.K_q:
                    running = False
                elif game["over"] and event.key == pygame.K_c:
                    game, direction = new_game(), (0, 0)
        if not game["over"]:
            step(game, direction)
        draw(window, font, game)
        clock.tick(snake_speed)

    pygame.quit()


if __name__ == "__main__":
    main()
