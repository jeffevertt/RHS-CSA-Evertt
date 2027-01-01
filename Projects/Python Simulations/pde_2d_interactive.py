import math
import numpy as np
import pygame

# Interactive 2D partial differential equations (PDEs) on a square sheet.
# Every equation here is built from the same ingredient, the Laplacian: how different each
# point is from the average of its four neighbors. What changes is how that value is used.
#
#   1 - Wave               the Laplacian changes the velocity  -> ripples and reflections
#   2 - Heat               the Laplacian changes the value     -> everything smooths out
#   3 - Reaction-diffusion two chemicals spread and react      -> spots and stripes
#   4 - Schrodinger        real and imaginary parts are linked -> quantum wave packets
#
#   LEFT mouse / RIGHT click - depends on the equation (shown on screen)
#   UP / DOWN                - hold to change the equation's main setting
#   LEFT / RIGHT             - hold to rotate the view
#   D                        - toggle damping on / off (wave only)
#   SPACE                    - pause,  R - reset,  ESC - quit
#
# To add an equation: write a class like the ones below and add it to the list in main().

# configuration
SIZE = 121                       # sim resolution (SIZE x SIZE points)
DRAW_EVERY = 2                   # draw every 2nd point (SIZE - 1 must be a multiple of this)
WIDTH_WINDOW, HEIGHT_WINDOW = 1000, 700
GRAB_RADIUS_PX = 40              # how close the cursor must be to grab
GRAB_RADIUS = 4                  # size of the "fingertip" holding the sheet, in sim points
GRAB_SPEED = 0.1                 # how quickly the held spot catches up to the cursor (0 to 1)
SETTING_SECONDS = 10             # time to sweep a setting from min to max with UP / DOWN held

# view
SHEET_PX = 330                   # half the width of the sheet on screen
HEIGHT_PX = 220                  # height of 1.0 in pixels (before tilting)
TILT = math.radians(35)          # camera angle above the horizon
ROTATE_RATE = 0.02               # radians per frame while LEFT / RIGHT is held
CENTER_X, CENTER_Y = WIDTH_WINDOW / 2, HEIGHT_WINDOW / 2 + 40
LIGHT_DIR = np.array([-0.4, -0.4, 0.82])
LIGHT_DIR /= np.linalg.norm(LIGHT_DIR)
TEXT_COLOR = (170, 175, 195)
EQUATION_FONTS = "cambria, cambriamath, segoeuisymbol, dejavusans, stixgeneral"  # need math symbols

# grid index of every sim point, used to find the points near the mouse
gridI, gridJ = np.meshgrid(np.arange(SIZE), np.arange(SIZE), indexing='ij')

# flat position of every drawn point, in [-1, 1]
drawCoords = np.linspace(-1.0, 1.0, (SIZE - 1) // DRAW_EVERY + 1)
drawX, drawY = np.meshgrid(drawCoords, drawCoords, indexing='ij')


# ---------------------------------------------------------------- math helpers

def laplacian(z):
    # sum of the four neighbors minus 4x the center (edges are left at 0)
    lap = np.zeros_like(z)
    lap[1:-1, 1:-1] = z[:-2, 1:-1] + z[2:, 1:-1] + z[1:-1, :-2] + z[1:-1, 2:] - 4.0 * z[1:-1, 1:-1]
    return lap

def setEdges(z, value):
    z[0, :] = z[-1, :] = value
    z[:, 0] = z[:, -1] = value

def sealEdges(z):
    # copy each edge from the point next to it, so nothing flows in or out
    z[0, :], z[-1, :] = z[1, :], z[-2, :]
    z[:, 0], z[:, -1] = z[:, 1], z[:, -2]

def distanceFrom(i, j):
    return np.hypot(gridI - i, gridJ - j)

def smoothBump(i, j, radius):
    # 1 at (i, j), falling smoothly to 0 at the given radius
    return 0.5 * (1 + np.cos(np.pi * np.minimum(distanceFrom(i, j) / radius, 1.0)))

def blend(colorA, colorB, t):
    # mix two colors; t is an array in [0, 1] with one value per point
    t = np.clip(t, 0.0, 1.0)[..., np.newaxis]
    return np.asarray(colorA) * (1 - t) + np.asarray(colorB) * t


# ---------------------------------------------------------------- equations

class Equation:
    # what every equation has in common; each one below fills in the details
    name = ""
    about = ""                   # one-line description
    leftHelp = "L-drag: pull"
    rightHelp = ""
    substeps = 4                 # sim steps per rendered frame
    settingName = ""             # the value controlled by UP / DOWN
    settingMin, settingMax, settingDefault = 0.0, 1.0, 0.5
    grabMin, grabMax = -1.0, 1.0 # how far the sheet can be pulled
    hasDamping = False

    def __init__(self):
        self.setting = self.settingDefault
        self.dampingOn = True
        self.reset()

    def formulas(self):          # list of equations to show on screen
        return []
    def reset(self):
        pass
    def step(self, grabMask, grabHeight):
        pass
    def strike(self, i, j):      # right click
        pass
    def height(self):            # what to draw as the height of the sheet
        pass
    def colors(self):            # color of every sim point, before lighting
        pass


class WaveEquation(Equation):
    name = "Wave equation"
    about = "Curvature changes the velocity, so the sheet overshoots and ripples."
    rightHelp = "R-click: strike"
    settingName = "tension (c²)"
    settingMin, settingMax, settingDefault = 0.05, 3.8, 0.9
    hasDamping = True

    # c2 used in each step = tension * this. It must stay below (1 + damping) / 4, about 1/2,
    # or the simulation blows up (CFL condition). Max tension gives 0.475.
    TENSION_TO_C2 = 0.125
    DAMPING_ON = 0.997           # fraction of velocity kept each step (lower = more damping)

    def formulas(self):
        return ["∂²z/∂t²  =  c² ∇²z" + ("  −  γ ∂z/∂t" if self.dampingOn else "")]

    def reset(self):
        self.z = np.zeros((SIZE, SIZE))
        self.zPrev = np.zeros((SIZE, SIZE))

    def step(self, grabMask, grabHeight):
        damping = self.DAMPING_ON if self.dampingOn else 1.0
        c2 = self.setting * self.TENSION_TO_C2
        zNext = self.z + (self.z - self.zPrev) * damping + c2 * laplacian(self.z)
        if grabMask is not None:
            zNext[grabMask] = grabHeight
        setEdges(zNext, 0.0)
        self.zPrev, self.z = self.z, zNext

    def strike(self, i, j):
        self.zPrev += 0.06 * smoothBump(i, j, 8)  # downward kick: velocity = z - zPrev

    def height(self):
        return self.z

    def colors(self):
        # calm = pale blue, fast = hot orange
        return blend((120, 200, 255), (255, 140, 55), np.abs(self.z - self.zPrev) * 40.0)


class HeatEquation(Equation):
    name = "Heat equation (diffusion)"
    about = "Curvature changes the value directly, so bumps melt away and never overshoot."
    leftHelp = "L-drag: hold hot (up) or cold (down)"
    rightHelp = "R-click: add heat"
    settingName = "diffusion rate (α)"
    settingMin, settingMax, settingDefault = 0.01, 0.24, 0.12   # blows up above 1/4

    def formulas(self):
        return ["∂u/∂t  =  α ∇²u"]

    def reset(self):
        self.u = np.zeros((SIZE, SIZE))

    def step(self, grabMask, grabHeight):
        self.u += self.setting * laplacian(self.u)
        if grabMask is not None:
            self.u[grabMask] = grabHeight
        setEdges(self.u, 0.0)    # the edges are kept at temperature 0

    def strike(self, i, j):
        self.u = np.minimum(self.u + 0.8 * smoothBump(i, j, 12), 1.0)

    def height(self):
        return self.u

    def colors(self):
        # cold = blue, zero = gray, hot = red then yellow
        color = blend((150, 155, 170), (235, 70, 45), self.u * 2.5)
        color = blend(color, (255, 225, 90), self.u * 1.6 - 0.6)
        return blend(color, (40, 90, 255), -self.u * 2.5)


class ReactionDiffusion(Equation):
    name = "Reaction-diffusion (Gray-Scott)"
    about = "V eats U to copy itself while both spread out. The height is V."
    leftHelp = "L-drag: add V (up) or erase (down)"
    rightHelp = "R-click: drop in V"
    substeps = 16
    settingName = "feed rate (F)"
    settingMin, settingMax, settingDefault = 0.025, 0.06, 0.037
    HEIGHT_SCALE = 0.35          # V stays small, so this sets how tall it looks
    grabMin, grabMax = 0.0, 0.175   # V up to 0.5

    DIFFUSE_U, DIFFUSE_V = 0.16, 0.08   # U must spread faster than V for patterns to form
    KILL = 0.062                        # how quickly V is removed

    def formulas(self):
        return ["∂U/∂t  =  Dᵤ ∇²U  −  UV²  +  F(1 − U)",
                "∂V/∂t  =  Dᵥ ∇²V  +  UV²  −  (F + k)V"]

    def reset(self):
        self.U = np.ones((SIZE, SIZE))
        self.V = np.zeros((SIZE, SIZE))
        for i, j in np.random.randint(20, SIZE - 20, size=(6, 2)):
            self.strike(i, j)

    def step(self, grabMask, grabHeight):
        reaction = self.U * self.V * self.V
        self.U += self.DIFFUSE_U * laplacian(self.U) - reaction + self.setting * (1 - self.U)
        self.V += self.DIFFUSE_V * laplacian(self.V) + reaction - (self.setting + self.KILL) * self.V
        if grabMask is not None:
            self.V[grabMask] = grabHeight / self.HEIGHT_SCALE
        sealEdges(self.U)
        sealEdges(self.V)

    def strike(self, i, j):
        drop = distanceFrom(i, j) <= 5
        self.U[drop] = 0.5
        self.V[drop] = 0.25

    def height(self):
        return self.V * self.HEIGHT_SCALE

    def colors(self):
        color = blend((35, 75, 110), (60, 200, 160), self.V * 5.0)
        return blend(color, (255, 235, 120), self.V * 5.0 - 1.0)


class SchrodingerEquation(Equation):
    name = "Schrödinger equation"
    about = "A quantum particle. The height is the size of ψ, and the color is its phase."
    leftHelp = "L-hold: block the wave"
    rightHelp = "R-click: launch a packet toward the center"
    settingName = "speed (ħ/2m)"
    settingMin, settingMax, settingDefault = 0.02, 0.24, 0.12   # blows up above 1/4
    grabMin, grabMax = 0.0, 0.0  # a held spot is a wall, where psi must be 0

    PACKET_RADIUS = 8.0
    PACKET_HEIGHT = 0.8
    MOMENTUM = 0.45              # phase change per sim point (higher = faster packet)

    def formulas(self):
        return ["i ∂ψ/∂t  =  −(ħ/2m) ∇²ψ"]

    def reset(self):
        # psi = real + i * imag
        self.real = np.zeros((SIZE, SIZE))
        self.imag = np.zeros((SIZE, SIZE))
        self.strike(SIZE // 4, SIZE // 3)

    def step(self, grabMask, grabHeight):
        # the real part drives the imaginary part and vice versa; updating them in turn
        # (instead of both at once) is what keeps this stable
        self.real -= self.setting * laplacian(self.imag)
        self.pin(self.real, grabMask)
        self.imag += self.setting * laplacian(self.real)
        self.pin(self.imag, grabMask)

    def pin(self, part, grabMask):
        if grabMask is not None:
            part[grabMask] = 0.0
        setEdges(part, 0.0)

    def strike(self, i, j):
        # aim at the center (or along +x if already there)
        di, dj = SIZE // 2 - i, SIZE // 2 - j
        length = math.hypot(di, dj)
        di, dj = (di / length, dj / length) if length > 5 else (1.0, 0.0)
        phase = self.MOMENTUM * ((gridI - i) * di + (gridJ - j) * dj)
        size = self.PACKET_HEIGHT * np.exp(-(distanceFrom(i, j) / (2 * self.PACKET_RADIUS))**2)
        self.real += size * np.cos(phase)
        self.imag += size * np.sin(phase)
        self.pin(self.real, None)
        self.pin(self.imag, None)
        # the total probability (sum of |psi|^2) must always be the same, so rescale
        scale = math.sqrt(np.sum(size**2) / np.sum(self.real**2 + self.imag**2))
        self.real *= scale
        self.imag *= scale

    def height(self):
        return np.hypot(self.real, self.imag)

    def colors(self):
        # phase picks the hue; nearly empty areas fade to dark blue
        phase = np.arctan2(self.imag, self.real)[..., np.newaxis]
        rainbow = 150 + 105 * np.cos(phase - np.array([0.0, 2.1, 4.2]))
        return blend((45, 55, 90), rainbow, self.height() * 6.0)


# ---------------------------------------------------------------- drawing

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

def tileColors(z, pointColors):
    # one color per tile: the average of its corners...
    color = (pointColors[:-1, :-1] + pointColors[1:, :-1] + pointColors[:-1, 1:] + pointColors[1:, 1:]) / 4.0

    # ...shaded by how directly the tile faces the light
    spacing = drawCoords[1] - drawCoords[0]
    heightScale = HEIGHT_PX / SHEET_PX
    dzdx = (z[1:, :-1] + z[1:, 1:] - z[:-1, :-1] - z[:-1, 1:]) / (2 * spacing) * heightScale
    dzdy = (z[:-1, 1:] + z[1:, 1:] - z[:-1, :-1] - z[1:, :-1]) / (2 * spacing) * heightScale
    facing = (-dzdx * LIGHT_DIR[0] - dzdy * LIGHT_DIR[1] + LIGHT_DIR[2]) / np.sqrt(dzdx**2 + dzdy**2 + 1.0)
    shade = 0.25 + 0.75 * np.clip(facing, 0.0, 1.0)
    return np.clip(color * shade[..., np.newaxis], 0, 255).astype(int)

def drawSheet(screen, sx, sy, depth, colors, angle):
    points = np.stack((sx, sy), axis=-1)
    tiles = np.stack((points[:-1, :-1], points[1:, :-1], points[1:, 1:], points[:-1, 1:]), axis=2)
    tiles = tiles.reshape(-1, 4, 2)
    # draw the farthest tiles first so closer ones cover them
    order = np.argsort((depth[:-1, :-1] + depth[1:, 1:]).ravel())
    for color, tile in zip(colors.reshape(-1, 3)[order].tolist(), tiles[order].tolist()):
        pygame.draw.polygon(screen, color, tile)
    # outline the fixed frame
    frame = [project(x, y, 0.0, angle)[:2] for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    pygame.draw.lines(screen, (200, 200, 210), True, frame, 2)

def drawText(screen, fonts, equations, eq, paused):
    small, medium, large = fonts
    # mode list (top right), with the current one highlighted
    for n, other in enumerate(equations):
        color = (255, 230, 120) if other is eq else (110, 115, 135)
        label = small.render(f"{n + 1}: {other.name}", True, color)
        screen.blit(label, (WIDTH_WINDOW - 12 - label.get_width(), 12 + 20 * n))

    # name, equation(s), and description (top left)
    y = 10
    screen.blit(medium.render(eq.name, True, (255, 230, 120)), (12, y))
    y += medium.get_linesize() + 4
    for formula in eq.formulas():
        screen.blit(large.render(formula, True, (235, 238, 250)), (12, y))
        y += large.get_linesize() + 2
    screen.blit(small.render(eq.about, True, TEXT_COLOR), (12, y + 4))

    # settings and controls (bottom)
    info = f"{eq.settingName}: {eq.setting:.3f}"
    if eq.hasDamping:
        info += f"   damping: {'on' if eq.dampingOn else 'off'}"
    if paused:
        info += "   PAUSED"
    controls = (f"{eq.leftHelp}   {eq.rightHelp}   UP/DOWN: setting   LEFT/RIGHT: rotate   "
                f"{'D: damping   ' if eq.hasDamping else ''}SPACE: pause   R key: reset")
    screen.blit(small.render(info, True, (235, 238, 250)), (12, HEIGHT_WINDOW - 48))
    screen.blit(small.render(controls, True, TEXT_COLOR), (12, HEIGHT_WINDOW - 25))


# ---------------------------------------------------------------- main loop

def main():
    pygame.init()
    pygame.display.set_caption("Interactive 2D PDEs")
    screen = pygame.display.set_mode((WIDTH_WINDOW, HEIGHT_WINDOW))
    clock = pygame.time.Clock()
    fonts = (pygame.font.SysFont("segoeui, dejavusans, arial", 15),
             pygame.font.SysFont("segoeui, dejavusans, arial", 20, bold=True),
             pygame.font.SysFont(EQUATION_FONTS, 30))

    equations = [WaveEquation(), HeatEquation(), ReactionDiffusion(), SchrodingerEquation()]
    eq = equations[0]
    angle = math.radians(35)
    paused = False
    grabPoint = None             # (i, j) of the held spot
    grabMask = None              # which sim points are under the fingertip
    grabHeight = 0.0
    grabOffset = 0.0             # keeps the sheet from jumping when first grabbed

    running = True
    while running:
        # where the drawn points are on screen (used to find what the mouse is pointing at)
        zDraw = eq.height()[::DRAW_EVERY, ::DRAW_EVERY]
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
                    eq.reset()
                    grabPoint = grabMask = None
                elif event.key == pygame.K_d and eq.hasDamping:
                    eq.dampingOn = not eq.dampingOn
                elif pygame.K_1 <= event.key < pygame.K_1 + len(equations):
                    eq = equations[event.key - pygame.K_1]
                    grabPoint = grabMask = None
                    zDraw = eq.height()[::DRAW_EVERY, ::DRAW_EVERY]
                    sx, sy, depth = project(drawX, drawY, zDraw, angle)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                grabPoint = nearestPoint(sx, sy, *event.pos)
                if grabPoint is not None:
                    grabMask = distanceFrom(*grabPoint) <= GRAB_RADIUS
                    grabHeight = float(np.clip(eq.height()[grabPoint], eq.grabMin, eq.grabMax))
                    grabOffset = grabHeight + event.pos[1] / (HEIGHT_PX * math.cos(TILT))
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                grabPoint = grabMask = None  # let go
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3 and not paused:
                hit = nearestPoint(sx, sy, *event.pos)
                if hit is not None:
                    eq.strike(*hit)

        # the setting and view angle change smoothly while the arrow keys are held
        keys = pygame.key.get_pressed()
        rate = (eq.settingMax - eq.settingMin) / (SETTING_SECONDS * 60)
        if keys[pygame.K_UP]:
            eq.setting = min(eq.setting + rate, eq.settingMax)
        if keys[pygame.K_DOWN]:
            eq.setting = max(eq.setting - rate, eq.settingMin)
        if keys[pygame.K_LEFT]:
            angle += ROTATE_RATE
        if keys[pygame.K_RIGHT]:
            angle -= ROTATE_RATE

        mx, my = pygame.mouse.get_pos()

        if not paused:
            grabTarget = grabOffset - my / (HEIGHT_PX * math.cos(TILT))
            grabTarget = float(np.clip(grabTarget, eq.grabMin, eq.grabMax))
            for _ in range(eq.substeps):
                grabHeight += (grabTarget - grabHeight) * GRAB_SPEED
                eq.step(grabMask, grabHeight)

        # draw
        screen.fill((18, 22, 34))
        zDraw = eq.height()[::DRAW_EVERY, ::DRAW_EVERY]
        sx, sy, depth = project(drawX, drawY, zDraw, angle)
        drawSheet(screen, sx, sy, depth, tileColors(zDraw, eq.colors()[::DRAW_EVERY, ::DRAW_EVERY]), angle)

        # mark the held spot, or show where a grab would land
        spot = grabPoint if grabPoint is not None else nearestPoint(sx, sy, mx, my)
        if spot is not None:
            a, b = spot[0] // DRAW_EVERY, spot[1] // DRAW_EVERY
            color = (255, 230, 120) if grabPoint is not None else (200, 205, 220)
            pygame.draw.circle(screen, color, (int(sx[a, b]), int(sy[a, b])), 9, 2)

        drawText(screen, fonts, equations, eq, paused)
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


if __name__ == "__main__":
    main()
