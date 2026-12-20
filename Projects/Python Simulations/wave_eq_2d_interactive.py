import math
import numpy as np
import pygame

# Interactive 1D wave equation: a string fixed at both ends.
#   LEFT mouse  - grab the string near the cursor and pull it; release to pluck
#   RIGHT mouse - "strike" the string (adds a velocity kick under the cursor)
#   UP / DOWN   - raise / lower tension (wave speed)
#   D           - toggle damping on / off
#   SPACE       - pause,  R - reset,  ESC - quit
#
# Discretized wave equation (same idea as the 2D water sim, one dimension down):
#   y_next[i] = y[i] + (y[i] - y_prev[i]) * damping + c2 * (y[i-1] - 2*y[i] + y[i+1])
# c2 = (c*dt/dx)^2 must stay <= 1 or the simulation blows up (CFL condition).

# configuration
NUM_POINTS = 600                 # sim resolution along the string
WIDTH_WINDOW, HEIGHT_WINDOW = 1000, 500
MARGIN_X = 60                    # space for the end pegs
SUBSTEPS = 4                     # sim steps per rendered frame
C2_DEFAULT = 0.9                 # (wave speed)^2 in sim units, must be <= 1
DAMPING_ON = 0.9995              # fraction of velocity kept each step
GRAB_RADIUS_PX = 40              # how close the cursor must be to grab
STRIKE_STRENGTH = 0.02
STRIKE_RADIUS = 6                # in sim points

# string state (height in [-1, 1], screen center = 0)
yPrev = np.zeros(NUM_POINTS)
yCur = np.zeros(NUM_POINTS)
yNext = np.zeros(NUM_POINTS)

xs_screen = np.linspace(MARGIN_X, WIDTH_WINDOW - MARGIN_X, NUM_POINTS)
AMPLITUDE_PX = HEIGHT_WINDOW * 0.4

def toSimIndex(px):
    t = (px - MARGIN_X) / (WIDTH_WINDOW - 2 * MARGIN_X)
    return int(round(t * (NUM_POINTS - 1)))

def toSimHeight(py):
    return (HEIGHT_WINDOW / 2 - py) / AMPLITUDE_PX

def toScreenY(h):
    return HEIGHT_WINDOW / 2 - h * AMPLITUDE_PX

def step(yPrev, yCur, yNext, c2, damping, grabIdx=None, grabHeight=0.0):
    lap = yCur[:-2] - 2.0 * yCur[1:-1] + yCur[2:]
    yNext[1:-1] = yCur[1:-1] + (yCur[1:-1] - yPrev[1:-1]) * damping + c2 * lap
    # fixed ends
    yNext[0] = 0.0
    yNext[-1] = 0.0
    # the grabbed point is held where the hand is (a moving boundary condition);
    # the rest of the string responds to it through the wave equation
    if grabIdx is not None:
        yNext[grabIdx] = grabHeight
    return yCur, yNext, yPrev  # swap buffers

def velocityColor(v):
    # calm = pale blue, fast = hot orange
    t = min(abs(v) * 40.0, 1.0)
    return (int(120 + 135 * t), int(200 - 60 * t), int(255 - 200 * t))

def main():
    global yPrev, yCur, yNext
    pygame.init()
    pygame.display.set_caption("Interactive Wave on a String")
    screen = pygame.display.set_mode((WIDTH_WINDOW, HEIGHT_WINDOW))
    clock = pygame.time.Clock()
    font = pygame.font.SysFont(None, 22)

    c2 = C2_DEFAULT
    dampingOn = True
    paused = False
    grabIdx = None
    grabHeight = 0.0

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    yPrev[:] = 0; yCur[:] = 0; yNext[:] = 0
                elif event.key == pygame.K_d:
                    dampingOn = not dampingOn
                elif event.key == pygame.K_UP:
                    c2 = min(c2 + 0.05, 1.0)
                elif event.key == pygame.K_DOWN:
                    c2 = max(c2 - 0.05, 0.05)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = event.pos
                i = toSimIndex(mx)
                if 0 < i < NUM_POINTS - 1 and abs(toScreenY(yCur[i]) - my) < GRAB_RADIUS_PX:
                    grabIdx = i
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                grabIdx = None  # let go -> pluck!

        mx, my = pygame.mouse.get_pos()

        # while held, the grab point follows the cursor (you can slide along the string)
        if grabIdx is not None:
            grabIdx = int(np.clip(toSimIndex(mx), 1, NUM_POINTS - 2))
            grabHeight = float(np.clip(toSimHeight(my), -1.0, 1.0))

        # right mouse: strike = add velocity in a smooth bump under the cursor
        if pygame.mouse.get_pressed()[2]:
            i = toSimIndex(mx)
            lo, hi = max(i - STRIKE_RADIUS, 1), min(i + STRIKE_RADIUS + 1, NUM_POINTS - 1)
            if lo < hi:
                idx = np.arange(lo, hi)
                bump = 0.5 * (1 + np.cos(np.pi * (idx - i) / STRIKE_RADIUS))
                direction = 1.0 if my < toScreenY(yCur[i]) else -1.0
                yPrev[idx] -= direction * STRIKE_STRENGTH * bump  # velocity = yCur - yPrev

        if not paused:
            damping = DAMPING_ON if dampingOn else 1.0
            for _ in range(SUBSTEPS):
                yPrev, yCur, yNext = step(yPrev, yCur, yNext, c2, damping, grabIdx, grabHeight)

        # draw
        screen.fill((18, 22, 34))
        pygame.draw.line(screen, (40, 46, 64), (0, HEIGHT_WINDOW // 2), (WIDTH_WINDOW, HEIGHT_WINDOW // 2))

        ys = toScreenY(yCur)
        vel = yCur - yPrev
        for k in range(NUM_POINTS - 1):
            pygame.draw.line(screen, velocityColor(vel[k]),
                             (xs_screen[k], ys[k]), (xs_screen[k + 1], ys[k + 1]), 3)

        for px in (xs_screen[0], xs_screen[-1]):
            pygame.draw.circle(screen, (200, 200, 210), (int(px), HEIGHT_WINDOW // 2), 8)

        if grabIdx is not None:
            pygame.draw.circle(screen, (255, 230, 120), (int(xs_screen[grabIdx]), int(ys[grabIdx])), 9, 2)
        else:
            # hover hint: show where a grab would land
            i = toSimIndex(mx)
            if 0 < i < NUM_POINTS - 1 and abs(ys[i] - my) < GRAB_RADIUS_PX:
                pygame.draw.circle(screen, (120, 130, 160), (int(xs_screen[i]), int(ys[i])), 7, 1)

        info = (f"tension (c^2): {c2:.2f}   damping: {'on' if dampingOn else 'off'}"
                f"{'   PAUSED' if paused else ''}   |   L-drag: pull   R: strike   "
                f"UP/DOWN: tension   D: damping   SPACE: pause   R: reset")
        screen.blit(font.render(info, True, (170, 175, 195)), (12, 10))

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


if __name__ == "__main__":
    main()
