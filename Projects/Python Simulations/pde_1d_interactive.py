import math
import numpy as np
import pygame

# Interactive 1D partial differential equations (PDEs) along a line.
# Every equation here is built from the same ingredient, the Laplacian: how different each
# point is from the average of its two neighbors. What changes is how that value is used.
# (pde_2d_interactive.py has the same four equations in 2D, with four neighbors.)
#
#   1 - Wave               the Laplacian changes the velocity  -> ripples and reflections
#   2 - Heat               the Laplacian changes the value     -> everything smooths out
#   3 - Reaction-diffusion two chemicals spread and react      -> pulses that split in two
#   4 - Schrodinger        real and imaginary parts are linked -> quantum wave packets
#
#   LEFT mouse / RIGHT click - depends on the equation (shown on screen)
#   UP / DOWN                - hold to change the equation's main setting
#   D                        - toggle damping on / off (wave only)
#   SPACE                    - pause,  R - reset,  ESC - quit
#
# To add an equation: write a class like the ones below and add it to the list in main().

# configuration
WIDTH_WINDOW, HEIGHT_WINDOW = 1000, 640
MARGIN_X = 60                    # space at each end of the line
PLOT_TOP, PLOT_BOTTOM = 150, 565 # part of the window used for the curves
GRAB_RADIUS_PX = 40              # how close the cursor must be to grab
SETTING_SECONDS = 10             # time to sweep a setting from min to max with UP / DOWN held
TEXT_COLOR = (170, 175, 195)
EQUATION_FONTS = "cambria, cambriamath, segoeuisymbol, dejavusans, stixgeneral"  # need math symbols


# ---------------------------------------------------------------- math helpers

def laplacian(y):
    # left neighbor + right neighbor minus 2x the center (the ends are left at 0)
    lap = np.zeros_like(y)
    lap[1:-1] = y[:-2] - 2.0 * y[1:-1] + y[2:]
    return lap

def setEnds(y, value):
    y[0] = y[-1] = value

def sealEnds(y):
    # copy each end from the point next to it, so nothing flows in or out
    y[0], y[-1] = y[1], y[-2]

def smoothBump(numPoints, i, radius):
    # 1 at point i, falling smoothly to 0 at the given radius
    dist = np.abs(np.arange(numPoints) - i)
    return 0.5 * (1 + np.cos(np.pi * np.minimum(dist / radius, 1.0)))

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
    numPoints = 400              # sim resolution along the line
    substeps = 8                 # sim steps per rendered frame
    settingName = ""             # the value controlled by UP / DOWN
    settingMin, settingMax, settingDefault = 0.0, 1.0, 0.5
    viewMin, viewMax = -1.1, 1.1 # range of values shown on screen
    grabMin, grabMax = -1.0, 1.0 # how far the curve can be pulled
    grabAnywhere = False         # True = the cursor doesn't have to be near the curve
    hasDamping = False

    def __init__(self):
        self.setting = self.settingDefault
        self.dampingOn = True
        self.reset()

    def formulas(self):          # list of equations to show on screen
        return []
    def reset(self):
        pass
    def step(self, grabIdx, grabHeight):
        pass
    def strike(self, i, direction):  # right click; direction is +1 above the curve, -1 below
        pass
    def height(self):            # the main curve (the one the mouse grabs)
        pass
    def colors(self):            # color of every point on the main curve
        pass
    def extraCurves(self):       # other curves to draw: list of (values, color)
        return []
    def legend(self):            # list of (label, color), if there is more than one curve
        return []


class WaveEquation(Equation):
    name = "Wave equation"
    about = "Curvature changes the velocity, so the string overshoots and ripples."
    rightHelp = "R-click: strike"
    numPoints = 600
    settingName = "tension (c²)"
    settingMin, settingMax, settingDefault = 0.05, 3.8, 0.9
    hasDamping = True

    # c2 used in each step = tension * this. It must stay below (1 + damping) / 2, about 1,
    # or the simulation blows up (CFL condition). Max tension gives 0.95.
    TENSION_TO_C2 = 0.25
    DAMPING_ON = 0.9985          # fraction of velocity kept each step (lower = more damping)

    def formulas(self):
        return ["∂²y/∂t²  =  c² ∂²y/∂x²" + ("  −  γ ∂y/∂t" if self.dampingOn else "")]

    def reset(self):
        self.y = np.zeros(self.numPoints)
        self.yPrev = np.zeros(self.numPoints)

    def step(self, grabIdx, grabHeight):
        damping = self.DAMPING_ON if self.dampingOn else 1.0
        c2 = self.setting * self.TENSION_TO_C2
        yNext = self.y + (self.y - self.yPrev) * damping + c2 * laplacian(self.y)
        # the grabbed point is held where the hand is (a moving boundary condition)
        if grabIdx is not None:
            yNext[grabIdx] = grabHeight
        setEnds(yNext, 0.0)
        self.yPrev, self.y = self.y, yNext

    def strike(self, i, direction):
        # kick toward the cursor: velocity = y - yPrev
        self.yPrev -= direction * 0.05 * smoothBump(self.numPoints, i, 6)

    def height(self):
        return self.y

    def colors(self):
        # calm = pale blue, fast = hot orange
        return blend((120, 200, 255), (255, 140, 55), np.abs(self.y - self.yPrev) * 80.0)


class HeatEquation(Equation):
    name = "Heat equation (diffusion)"
    about = "Curvature changes the value directly, so peaks sink, dips fill in, and nothing overshoots."
    leftHelp = "L-drag: hold hot (up) or cold (down)"
    rightHelp = "R-click: add heat (above) or cold (below)"
    numPoints = 151
    substeps = 12
    settingName = "diffusion rate (α)"
    settingMin, settingMax, settingDefault = 0.02, 0.48, 0.2    # blows up above 1/2

    def formulas(self):
        return ["∂u/∂t  =  α ∂²u/∂x²"]

    def reset(self):
        self.u = np.zeros(self.numPoints)

    def step(self, grabIdx, grabHeight):
        self.u += self.setting * laplacian(self.u)
        if grabIdx is not None:
            self.u[grabIdx] = grabHeight
        setEnds(self.u, 0.0)     # the ends are kept at temperature 0

    def strike(self, i, direction):
        bump = direction * 0.8 * smoothBump(self.numPoints, i, 15)
        self.u = np.clip(self.u + bump, -1.0, 1.0)

    def height(self):
        return self.u

    def colors(self):
        # cold = blue, zero = gray, hot = red then yellow
        color = blend((150, 155, 170), (235, 70, 45), self.u * 2.5)
        color = blend(color, (255, 225, 90), self.u * 1.6 - 0.6)
        return blend(color, (60, 110, 255), -self.u * 2.5)


class ReactionDiffusion(Equation):
    name = "Reaction-diffusion (Gray-Scott)"
    about = "V eats U to copy itself while both spread out, so pulses of V travel and split."
    leftHelp = "L-drag: set V (at the bottom = erase)"
    rightHelp = "R-click: drop in V"
    numPoints = 300
    substeps = 12
    settingName = "feed rate (F)"
    settingMin, settingMax, settingDefault = 0.03, 0.06, 0.042
    viewMin, viewMax = -0.05, 1.05
    grabMin, grabMax = 0.0, 0.6
    grabAnywhere = True

    DIFFUSE_U, DIFFUSE_V = 0.16, 0.08   # U must spread faster than V for pulses to form
    KILL = 0.06                         # how quickly V is removed
    U_COLOR, V_COLOR = (80, 125, 200), (255, 215, 100)

    def formulas(self):
        return ["∂U/∂t  =  Dᵤ ∂²U/∂x²  −  UV²  +  F(1 − U)",
                "∂V/∂t  =  Dᵥ ∂²V/∂x²  +  UV²  −  (F + k)V"]

    def reset(self):
        self.U = np.ones(self.numPoints)
        self.V = np.zeros(self.numPoints)
        self.strike(self.numPoints // 2, 1)

    def step(self, grabIdx, grabHeight):
        reaction = self.U * self.V * self.V
        self.U += self.DIFFUSE_U * laplacian(self.U) - reaction + self.setting * (1 - self.U)
        self.V += self.DIFFUSE_V * laplacian(self.V) + reaction - (self.setting + self.KILL) * self.V
        if grabIdx is not None:
            self.V[grabIdx] = grabHeight
        sealEnds(self.U)
        sealEnds(self.V)

    def strike(self, i, direction):
        drop = slice(max(i - 5, 0), i + 6)
        self.U[drop] = 0.5
        self.V[drop] = 0.25

    def height(self):
        return self.V

    def colors(self):
        return np.tile(self.V_COLOR, (self.numPoints, 1))

    def extraCurves(self):
        return [(self.U, self.U_COLOR)]

    def legend(self):
        return [("U (food)", self.U_COLOR), ("V (eats U)", self.V_COLOR)]


class SchrodingerEquation(Equation):
    name = "Schrödinger equation"
    about = "A quantum particle. The thick curve is the size of ψ, and its color is the phase."
    leftHelp = "L-hold: put up a wall"
    rightHelp = "R-click: launch a packet toward the center"
    numPoints = 400
    substeps = 16
    settingName = "speed (ħ/2m)"
    settingMin, settingMax, settingDefault = 0.03, 0.45, 0.2    # blows up above 1/2
    grabMin, grabMax = 0.0, 0.0  # a held point is a wall, where psi must be 0
    grabAnywhere = True

    PACKET_RADIUS = 18.0
    PACKET_HEIGHT = 0.8
    MOMENTUM = 0.35              # phase change per sim point (higher = faster packet)
    REAL_COLOR, IMAG_COLOR = (90, 150, 215), (200, 105, 90)

    def formulas(self):
        return ["i ∂ψ/∂t  =  −(ħ/2m) ∂²ψ/∂x²"]

    def reset(self):
        # psi = real + i * imag
        self.real = np.zeros(self.numPoints)
        self.imag = np.zeros(self.numPoints)
        self.strike(self.numPoints // 4, 1)

    def step(self, grabIdx, grabHeight):
        # the real part drives the imaginary part and vice versa; updating them in turn
        # (instead of both at once) is what keeps this stable
        self.real -= self.setting * laplacian(self.imag)
        self.pin(self.real, grabIdx)
        self.imag += self.setting * laplacian(self.real)
        self.pin(self.imag, grabIdx)

    def pin(self, part, grabIdx):
        if grabIdx is not None:
            part[grabIdx] = 0.0
        setEnds(part, 0.0)

    def strike(self, i, direction):
        offset = np.arange(self.numPoints) - i
        toCenter = 1 if i <= self.numPoints // 2 else -1
        phase = self.MOMENTUM * toCenter * offset
        size = self.PACKET_HEIGHT * np.exp(-(offset / (2 * self.PACKET_RADIUS))**2)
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
        # phase picks the hue; nearly empty areas fade to gray
        phase = np.arctan2(self.imag, self.real)[..., np.newaxis]
        rainbow = 150 + 105 * np.cos(phase - np.array([0.0, 2.1, 4.2]))
        return blend((95, 100, 120), rainbow, self.height() * 10.0)

    def extraCurves(self):
        return [(self.real, self.REAL_COLOR), (self.imag, self.IMAG_COLOR)]

    def legend(self):
        return [("real part", self.REAL_COLOR), ("imaginary part", self.IMAG_COLOR),
                ("size |ψ|", (235, 238, 250))]


# ---------------------------------------------------------------- drawing

def toScreenX(eq):
    # screen x of every sim point
    return np.linspace(MARGIN_X, WIDTH_WINDOW - MARGIN_X, eq.numPoints)

def toScreenY(eq, h):
    return PLOT_BOTTOM - (h - eq.viewMin) / (eq.viewMax - eq.viewMin) * (PLOT_BOTTOM - PLOT_TOP)

def toSimIndex(eq, px):
    t = (px - MARGIN_X) / (WIDTH_WINDOW - 2 * MARGIN_X)
    return int(round(t * (eq.numPoints - 1)))

def toSimHeight(eq, py):
    return eq.viewMin + (PLOT_BOTTOM - py) / (PLOT_BOTTOM - PLOT_TOP) * (eq.viewMax - eq.viewMin)

def canGrab(eq, mx, my):
    # the point that a grab at the cursor would hold, or None
    i = toSimIndex(eq, mx)
    if not 0 < i < eq.numPoints - 1 or not PLOT_TOP - 10 <= my <= PLOT_BOTTOM + 10:
        return None
    if eq.grabAnywhere or abs(toScreenY(eq, eq.height()[i]) - my) < GRAB_RADIUS_PX:
        return i
    return None

def drawCurves(screen, eq):
    xs = toScreenX(eq)
    zeroY = int(toScreenY(eq, 0.0))
    pygame.draw.line(screen, (40, 46, 64), (0, zeroY), (WIDTH_WINDOW, zeroY))

    for values, color in eq.extraCurves():
        pygame.draw.aalines(screen, color, False, np.column_stack((xs, toScreenY(eq, values))).tolist())

    # the main curve is drawn one segment at a time so that its color can change along the way
    points = np.column_stack((xs, toScreenY(eq, eq.height()))).tolist()
    colors = np.clip(eq.colors(), 0, 255).astype(int).tolist()
    for k in range(eq.numPoints - 1):
        pygame.draw.line(screen, colors[k], points[k], points[k + 1], 3)

    for px in (MARGIN_X, WIDTH_WINDOW - MARGIN_X):
        pygame.draw.circle(screen, (200, 200, 210), (px, zeroY), 6)

def drawText(screen, fonts, equations, eq, paused):
    small, medium, large = fonts
    # mode list (top right), with the current one highlighted
    for n, other in enumerate(equations):
        color = (255, 230, 120) if other is eq else (110, 115, 135)
        label = small.render(f"{n + 1}: {other.name}", True, color)
        screen.blit(label, (WIDTH_WINDOW - 12 - label.get_width(), 12 + 20 * n))

    # which curve is which (under the mode list)
    x = WIDTH_WINDOW - 12
    for text, color in reversed(eq.legend()):
        label = small.render(text, True, color)
        x -= label.get_width()
        screen.blit(label, (x, 20 + 20 * len(equations)))
        x -= 18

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
    controls = (f"{eq.leftHelp}   {eq.rightHelp}   UP/DOWN: setting   "
                f"{'D: damping   ' if eq.hasDamping else ''}SPACE: pause   R key: reset")
    screen.blit(small.render(info, True, (235, 238, 250)), (12, HEIGHT_WINDOW - 48))
    screen.blit(small.render(controls, True, TEXT_COLOR), (12, HEIGHT_WINDOW - 25))


# ---------------------------------------------------------------- main loop

def main():
    pygame.init()
    pygame.display.set_caption("Interactive 1D PDEs")
    screen = pygame.display.set_mode((WIDTH_WINDOW, HEIGHT_WINDOW))
    clock = pygame.time.Clock()
    fonts = (pygame.font.SysFont("segoeui, dejavusans, arial", 15),
             pygame.font.SysFont("segoeui, dejavusans, arial", 20, bold=True),
             pygame.font.SysFont(EQUATION_FONTS, 30))

    equations = [WaveEquation(), HeatEquation(), ReactionDiffusion(), SchrodingerEquation()]
    eq = equations[0]
    paused = False
    grabIdx = None               # which point is being held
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
                    eq.reset()
                    grabIdx = None
                elif event.key == pygame.K_d and eq.hasDamping:
                    eq.dampingOn = not eq.dampingOn
                elif pygame.K_1 <= event.key < pygame.K_1 + len(equations):
                    eq = equations[event.key - pygame.K_1]
                    grabIdx = None
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                grabIdx = canGrab(eq, *event.pos)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                grabIdx = None   # let go
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3 and not paused:
                i = toSimIndex(eq, event.pos[0])
                if 0 < i < eq.numPoints - 1:  # ignore clicks on or beyond the ends
                    above = event.pos[1] < toScreenY(eq, eq.height()[i])
                    eq.strike(i, 1 if above else -1)

        # the setting changes smoothly while UP / DOWN is held
        keys = pygame.key.get_pressed()
        rate = (eq.settingMax - eq.settingMin) / (SETTING_SECONDS * 60)
        if keys[pygame.K_UP]:
            eq.setting = min(eq.setting + rate, eq.settingMax)
        if keys[pygame.K_DOWN]:
            eq.setting = max(eq.setting - rate, eq.settingMin)

        mx, my = pygame.mouse.get_pos()

        # while held, the grab point follows the cursor (you can slide along the line)
        if grabIdx is not None:
            grabIdx = int(np.clip(toSimIndex(eq, mx), 1, eq.numPoints - 2))
            grabHeight = float(np.clip(toSimHeight(eq, my), eq.grabMin, eq.grabMax))

        if not paused:
            for _ in range(eq.substeps):
                eq.step(grabIdx, grabHeight)

        # draw
        screen.fill((18, 22, 34))
        drawCurves(screen, eq)

        # mark the held point, or show where a grab would land
        spot = grabIdx if grabIdx is not None else canGrab(eq, mx, my)
        if spot is not None:
            center = (int(toScreenX(eq)[spot]), int(toScreenY(eq, eq.height()[spot])))
            if grabIdx is not None:
                pygame.draw.circle(screen, (255, 230, 120), center, 9, 2)
            else:
                pygame.draw.circle(screen, (120, 130, 160), center, 7, 1)

        drawText(screen, fonts, equations, eq, paused)
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


if __name__ == "__main__":
    main()
