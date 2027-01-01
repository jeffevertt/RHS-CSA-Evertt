import math
import numpy as np
import pygame

# Interactive 2D wave equation: a stretched square sheet (like a drum) fixed along all four edges.
#   LEFT mouse   - grab the sheet near the cursor and drag up / down; release to let it snap back
#   RIGHT click  - "strike" the sheet (one downward velocity kick per click, like a drumstick)
#   UP / DOWN    - hold to raise / lower tension (wave speed)
#   LEFT / RIGHT - hold to rotate the view
#   D            - toggle damping on / off
#   SPACE        - pause,  R - reset,  ESC - quit
#
# Discretized wave equation (same idea as the 1D string, but with four neighbors instead of two):
#   z_next[i,j] = z[i,j] + (z[i,j] - z_prev[i,j]) * damping
#                 + c2 * (z[i-1,j] + z[i+1,j] + z[i,j-1] + z[i,j+1] - 4*z[i,j])
# c2 = (c*dt/dx)^2 must stay below 1/2 in 2D (it was 1 in 1D) or the simulation blows up (CFL condition).
# With damping, the limit is a bit lower: c2 < (1 + damping) / 4.

# configuration
SIZE = 121                       # sim resolution (SIZE x SIZE points)
DRAW_EVERY = 2                   # draw every 2nd point (SIZE - 1 must be a multiple of this)
WIDTH_WINDOW, HEIGHT_WINDOW = 1000, 700
SUBSTEPS = 4                     # sim steps per rendered frame
TENSION_TO_C2 = 0.125            # c2 used in each sim step = tension * this
TENSION_DEFAULT = 0.9
TENSION_MIN, TENSION_MAX = 0.05, 3.8   # max gives c2 = 0.475, safely below the limit
TENSION_RATE = 0.005             # tension change per frame while UP / DOWN is held
DAMPING_ON = 0.997               # fraction of velocity kept each step (lower = more damping)
GRAB_RADIUS_PX = 40              # how close the cursor must be to grab
GRAB_RADIUS = 4                  # size of the "fingertip" holding the sheet, in sim points
GRAB_SPEED = 0.1                 # how quickly the held spot catches up to the cursor (0 to 1)
STRIKE_STRENGTH = 0.06           # peak velocity added per click
STRIKE_RADIUS = 8                # in sim points

# view
SHEET_PX = 330                   # half the width of the sheet on screen
HEIGHT_PX = 220                  # height of 1.0 in pixels (before tilting)
TILT = math.radians(35)          # camera angle above the horizon
ROTATE_RATE = 0.02               # radians per frame while LEFT / RIGHT is held
CENTER_X, CENTER_Y = WIDTH_WINDOW / 2, HEIGHT_WINDOW / 2 + 20
LIGHT_DIR = np.array([-0.4, -0.4, 0.82])
LIGHT_DIR /= np.linalg.norm(LIGHT_DIR)

# sheet state (height in [-1, 1], flat = 0)
zPrev = np.zeros((SIZE, SIZE))
zCur = np.zeros((SIZE, SIZE))
zNext = np.zeros((SIZE, SIZE))

# grid index of every sim point, used to find the points near the mouse
gridI, gridJ = np.meshgrid(np.arange(SIZE), np.arange(SIZE), indexing='ij')

# flat position of every drawn point, in [-1, 1]
drawCoords = np.linspace(-1.0, 1.0, (SIZE - 1) // DRAW_EVERY + 1)
drawX, drawY = np.meshgrid(drawCoords, drawCoords, indexing='ij')

def distanceFrom(i, j):
    return np.hypot(gridI - i, gridJ - j)

def step(zPrev, zCur, zNext, c2, damping, grabMask=None, grabHeight=0.0):
    mid = zCur[1:-1, 1:-1]
    lap = zCur[:-2, 1:-1] + zCur[2:, 1:-1] + zCur[1:-1, :-2] + zCur[1:-1, 2:] - 4.0 * mid
    zNext[1:-1, 1:-1] = mid + (mid - zPrev[1:-1, 1:-1]) * damping + c2 * lap
    # the held spot stays where the hand is (a moving boundary condition)
    if grabMask is not None:
        zNext[grabMask] = grabHeight
    # fixed edges
    zNext[0, :] = 0.0
    zNext[-1, :] = 0.0
    zNext[:, 0] = 0.0
    zNext[:, -1] = 0.0
    return zCur, zNext, zPrev  # swap buffers

def project(x, y, z, angle):
    # spin around the vertical axis, then tilt toward the camera
    # returns screen x, screen y, and depth (larger = closer to the camera)
    rx = x * math.cos(angle) - y * math.sin(angle)
    depth = x * math.sin(angle) + y * math.cos(angle)
    sx = CENTER_X + rx * SHEET_PX
    sy = CENTER_Y + depth * SHEET_PX * math.sin(TILT) - z * HEIGHT_PX * math.cos(TILT)
    return sx, sy, depth

def nearestPoint(sx, sy, mx, my):
    # sim indices of the drawn point closest to the cursor, or None if there isn't one nearby
    dist = np.hypot(sx - mx, sy - my)
    a, b = np.unravel_index(np.argmin(dist), dist.shape)
    if dist[a, b] > GRAB_RADIUS_PX or a in (0, dist.shape[0] - 1) or b in (0, dist.shape[1] - 1):
        return None
    return int(a) * DRAW_EVERY, int(b) * DRAW_EVERY

def tileColors(z, vel):
    # calm = pale blue, fast = hot orange (one color per tile)
    v = (vel[:-1, :-1] + vel[1:, :-1] + vel[:-1, 1:] + vel[1:, 1:]) / 4.0
    t = np.minimum(np.abs(v) * 40.0, 1.0)
    color = np.stack((120 + 135 * t, 200 - 60 * t, 255 - 200 * t), axis=-1)

    # shade each tile by how directly it faces the light
    spacing = drawCoords[1] - drawCoords[0]
    heightScale = HEIGHT_PX / SHEET_PX
    dzdx = (z[1:, :-1] + z[1:, 1:] - z[:-1, :-1] - z[:-1, 1:]) / (2 * spacing) * heightScale
    dzdy = (z[:-1, 1:] + z[1:, 1:] - z[:-1, :-1] - z[1:, :-1]) / (2 * spacing) * heightScale
    facing = (-dzdx * LIGHT_DIR[0] - dzdy * LIGHT_DIR[1] + LIGHT_DIR[2]) / np.sqrt(dzdx**2 + dzdy**2 + 1.0)
    shade = 0.25 + 0.75 * np.clip(facing, 0.0, 1.0)
    return (color * shade[..., np.newaxis]).astype(int)

def drawSheet(screen, sx, sy, depth, colors):
    points = np.stack((sx, sy), axis=-1)
    tiles = np.stack((points[:-1, :-1], points[1:, :-1], points[1:, 1:], points[:-1, 1:]), axis=2)
    tiles = tiles.reshape(-1, 4, 2)
    # draw the farthest tiles first so closer ones cover them
    order = np.argsort((depth[:-1, :-1] + depth[1:, 1:]).ravel())
    for color, tile in zip(colors.reshape(-1, 3)[order].tolist(), tiles[order].tolist()):
        pygame.draw.polygon(screen, color, tile)
    # outline the fixed frame
    frame = [points[0, 0], points[-1, 0], points[-1, -1], points[0, -1]]
    pygame.draw.lines(screen, (200, 200, 210), True, frame, 2)

def main():
    global zPrev, zCur, zNext
    pygame.init()
    pygame.display.set_caption("Interactive Wave on a Sheet")
    screen = pygame.display.set_mode((WIDTH_WINDOW, HEIGHT_WINDOW))
    clock = pygame.time.Clock()
    font = pygame.font.SysFont(None, 22)

    tension = TENSION_DEFAULT
    angle = math.radians(35)
    dampingOn = True
    paused = False
    grabPoint = None             # (i, j) of the held spot
    grabMask = None              # which sim points are under the fingertip
    grabHeight = 0.0
    grabOffset = 0.0             # keeps the sheet from jumping when first grabbed

    running = True
    while running:
        # where the drawn points are on screen (used to find what the mouse is pointing at)
        zDraw = zCur[::DRAW_EVERY, ::DRAW_EVERY]
        sx, sy, depth = project(drawX, drawY, zDraw, angle)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    zPrev[:] = 0; zCur[:] = 0; zNext[:] = 0
                    grabPoint = grabMask = None
                elif event.key == pygame.K_d:
                    dampingOn = not dampingOn
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                grabPoint = nearestPoint(sx, sy, *event.pos)
                if grabPoint is not None:
                    grabMask = distanceFrom(*grabPoint) <= GRAB_RADIUS
                    grabHeight = float(zCur[grabPoint])
                    grabOffset = grabHeight + event.pos[1] / (HEIGHT_PX * math.cos(TILT))
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                grabPoint = grabMask = None  # let go -> snap back!
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3 and not paused:
                # strike = add downward velocity in a smooth bump under the cursor
                hit = nearestPoint(sx, sy, *event.pos)
                if hit is not None:
                    dist = np.minimum(distanceFrom(*hit) / STRIKE_RADIUS, 1.0)
                    bump = 0.5 * (1 + np.cos(np.pi * dist))
                    zPrev += STRIKE_STRENGTH * bump  # velocity = zCur - zPrev

        # tension and view angle change smoothly while the arrow keys are held
        keys = pygame.key.get_pressed()
        if keys[pygame.K_UP]:
            tension = min(tension + TENSION_RATE, TENSION_MAX)
        if keys[pygame.K_DOWN]:
            tension = max(tension - TENSION_RATE, TENSION_MIN)
        if keys[pygame.K_LEFT]:
            angle += ROTATE_RATE
        if keys[pygame.K_RIGHT]:
            angle -= ROTATE_RATE
        c2 = tension * TENSION_TO_C2

        mx, my = pygame.mouse.get_pos()

        if not paused:
            damping = DAMPING_ON if dampingOn else 1.0
            grabTarget = float(np.clip(grabOffset - my / (HEIGHT_PX * math.cos(TILT)), -1.0, 1.0))
            for _ in range(SUBSTEPS):
                grabHeight += (grabTarget - grabHeight) * GRAB_SPEED
                zPrev, zCur, zNext = step(zPrev, zCur, zNext, c2, damping, grabMask, grabHeight)

        # draw
        screen.fill((18, 22, 34))
        zDraw = zCur[::DRAW_EVERY, ::DRAW_EVERY]
        velDraw = zDraw - zPrev[::DRAW_EVERY, ::DRAW_EVERY]
        sx, sy, depth = project(drawX, drawY, zDraw, angle)
        drawSheet(screen, sx, sy, depth, tileColors(zDraw, velDraw))

        # mark the held spot, or show where a grab would land
        spot = grabPoint if grabPoint is not None else nearestPoint(sx, sy, mx, my)
        if spot is not None:
            a, b = spot[0] // DRAW_EVERY, spot[1] // DRAW_EVERY
            color = (255, 230, 120) if grabPoint is not None else (40, 46, 64)
            pygame.draw.circle(screen, color, (int(sx[a, b]), int(sy[a, b])), 9, 2)

        info1 = (f"tension: {tension:.2f}   damping: {'on' if dampingOn else 'off'}"
                 f"{'   PAUSED' if paused else ''}")
        info2 = ("L-drag: pull   R-click: strike   UP/DOWN: tension   LEFT/RIGHT: rotate   "
                 "D: damping   SPACE: pause   R key: reset")
        screen.blit(font.render(info1, True, (170, 175, 195)), (12, 10))
        screen.blit(font.render(info2, True, (170, 175, 195)), (12, 32))

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


if __name__ == "__main__":
    main()
