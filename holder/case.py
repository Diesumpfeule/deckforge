#!/usr/bin/env python3
"""Screw-together cases with a desk stand for the deckforge screens (M2.5 screws and nuts).

    python3 case.py            # every device
    python3 case.py a51        # Galaxy A51 phone, USB-C on the right
    python3 case.py taba7      # Galaxy Tab A7 (SM-T500), USB-C on the right

The back shell has the stand built in and prints standing as it is used. The front frame prints
face down. Neither needs supports. A case wider than the print bed is cut into halves: the
seams of the front and the back sit at different places, so the screws hold both together.
Coordinates: looking at the display, x to the right, y up, z towards the viewer.
"""
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

BORDER = 8.0                         # room for screws around the device
PLAY = 0.3                           # per side
FRONT = 4.0                          # front plate
SCREW_LEN = 12.0                     # M2.5 socket head; nut pocket depth follows from it
HOLE_D, HEAD_D, HEAD_DEPTH = 2.9, 5.2, 2.6
NUT_AF, NUT_H = 5.2, 2.0
CHAMFER = 2.0
TILT = 70                            # display angle from the table, degrees
RIB_W = 8.0
BED = (250.0, 210.0)                 # Prusa MK3S


@dataclass
class Device:
    name: str
    w: float                          # body, landscape (USB-C on the right)
    h: float
    t: float
    back_floor: float                 # back plate under the device
    window: tuple                     # overlap of the front frame: left, bottom, right, top
    screw_x: list                     # fractions are resolved in setup(); here absolute offsets from the left
    ribs: tuple                       # x of the stand ribs, clear of every nut pocket
    foot: float                       # how far the feet reach behind the case
    rib_len: float
    vents: list
    camera: tuple | None              # relief for a camera bump (width, height) at the top left
    seams: tuple | None = None        # (back seam, front seam) as offsets from the middle; None = one piece
    # derived
    W: float = field(init=False)
    H: float = field(init=False)
    BT: float = field(init=False)

    def __post_init__(self):
        self.W = self.w + 2 * (PLAY + BORDER)
        self.H = self.h + 2 * (PLAY + BORDER)
        self.BT = self.back_floor + self.t + 0.2

    @property
    def nut_depth(self):
        # the screw ends 0.3 mm short of the back face, the nut sits against the pocket floor
        return max(NUT_H + 0.4, self.BT + (FRONT - HEAD_DEPTH) - SCREW_LEN + NUT_H + 0.7)

    @property
    def screws(self):
        return [(x, y) for x in self.screw_x for y in (4.0, self.H - 4.0)]

    @property
    def cavity(self):
        return BORDER, BORDER, self.W - BORDER, self.H - BORDER

    @property
    def win(self):
        cx0, cy0, cx1, cy1 = self.cavity
        left, bottom, right, top = self.window
        return (cx0 + PLAY + left, cy0 + PLAY + bottom, cx1 - PLAY - right, cy1 - PLAY - top)


A51 = Device("a51", 158.5, 73.6, 7.9, 2.8, window=(3.2, 2.4, 4.6, 2.4), screw_x=[4.0, 175.1 / 2, 175.1 - 4.0],
             ribs=(20.0, 175.1 - 28.0), foot=70.0, rib_len=60.0,
             vents=[(x, 56.0, x + 3.0, 76.0) for x in np.arange(62.0, 140.0, 10.0)], camera=(42.0, 34.0))
TAB_W = 247.6 + 2 * (PLAY + BORDER)
TABA7 = Device("taba7", 247.6, 157.4, 7.0, 3.6, window=(3.5, 3.5, 3.5, 3.5),
               screw_x=[4.0, 70.0, TAB_W / 2 - 24, TAB_W / 2, TAB_W / 2 + 24, TAB_W - 70.0, TAB_W - 4.0],
               ribs=(20.0, 86.2, TAB_W - 94.2, TAB_W - 28.0), foot=100.0, rib_len=100.0,
               vents=[(x, 100.0, x + 3.0, 140.0) for x in np.arange(86.0, 206.0, 12.0)], camera=None,
               seams=(12.0, -12.0))
DEVICES = {d.name: d for d in (A51, TABA7)}


def lines(limit, edges, fine=(), lo=0.0, hi=None):
    """Grid lines: every feature edge, extra 0.2 mm lines around round features."""
    hi = limit if hi is None else hi
    v = {lo, hi, *edges}
    for c in fine:
        v.update(np.arange(c - 3.2, c + 3.21, 0.2))
    return np.array(sorted({round(float(a), 3) for a in v if lo <= a <= hi}))


def box(X, Y, Z, x0, y0, z0, x1, y1, z1):
    return (X > x0) & (X < x1) & (Y > y0) & (Y < y1) & (Z > z0) & (Z < z1)


def at_screws(d, X, Y, inside):
    hit = np.zeros(X.shape, bool)
    for x, y in d.screws:
        hit |= inside(X - x, Y - y)
    return hit


def round_hole(dia):
    return lambda dx, dy: dx * dx + dy * dy < (dia / 2) ** 2


def hexagon(dx, dy):
    a = NUT_AF / 2
    return (np.abs(dx) < a) & (np.abs(dx) * 0.5 + np.abs(dy) * 0.866 < a)


def part(xs, ys, zs, solid, name):
    mid = [(a[1:] + a[:-1]) / 2 for a in (xs, ys, zs)]
    cells = solid(*np.meshgrid(*mid, indexing="ij"))
    pad = np.pad(cells, 1)
    axes, tris = (xs, ys, zs), []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for side in (0, 1):                      # 0: face looks towards -axis
            other = np.roll(pad, 1 if side == 0 else -1, axis=axis)
            for cell in np.argwhere((pad & ~other)[1:-1, 1:-1, 1:-1]):
                corner = []
                for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0.0, 0.0, 0.0]
                    p[axis] = axes[axis][cell[axis] + side]
                    p[u] = axes[u][cell[u] + du]
                    p[v] = axes[v][cell[v] + dv]
                    corner.append(tuple(map(float, p)))
                if side == 0:
                    corner.reverse()
                tris += [(corner[0], corner[1], corner[2]), (corner[0], corner[2], corner[3])]
    edges = {}
    for t in tris:
        for a, b in zip(t, t[1:] + t[:1]):
            edges[(a, b)] = edges.get((a, b), 0) + 1
    assert all(edges.get((b, a)) == c for (a, b), c in edges.items()), f"{name}: mesh not closed"
    pieces = count_pieces(cells)
    assert pieces == 1, f"{name}: {pieces} loose pieces"
    return tris


def count_pieces(cells):
    todo = cells.copy()
    n = 0
    while todo.any():
        n += 1
        stack = [tuple(np.argwhere(todo)[0])]
        todo[stack[0]] = False
        while stack:
            c = stack.pop()
            for axis in range(3):
                for step in (-1, 1):
                    d = list(c)
                    d[axis] += step
                    d = tuple(d)
                    if 0 <= d[axis] < todo.shape[axis] and todo[d]:
                        todo[d] = False
                        stack.append(d)
    return n


def write(name, tris, x0=0.0, x1=None):
    """Move the part to x = 0; a mirrored part (x1 given) is flipped so it prints face down."""
    out = []
    for t in tris:
        if x1 is None:
            out.append(tuple((x - x0, y, z) for x, y, z in t))
        else:
            out.append(tuple((x1 - x, y, z) for x, y, z in (t[0], t[2], t[1])))
    pts = np.array([p for t in out for p in t])
    size = pts.max(0) - pts.min(0)
    with open(Path(__file__).resolve().parent / name, "wb") as f:
        f.write(bytes(80) + struct.pack("<I", len(out)))
        for t in out:
            f.write(struct.pack("<12fH", 0, 0, 0, *(v for p in t for v in p), 0))
    print(f"{name}: {size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm")
    return size


def prism(profile, x0, x1):
    """A convex (depth, height) polygon, counter-clockwise, extruded along x."""
    n = len(profile)
    for i in range(n):
        (ax, ay), (bx, by), (cx, cy) = profile[i - 2], profile[i - 1], profile[i]
        assert (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0, "profile not convex"
    lo = [(x0, a, b) for a, b in profile]
    hi = [(x1, a, b) for a, b in profile]
    tris = []
    for i in range(1, n - 1):
        tris += [(hi[0], hi[i], hi[i + 1]), (lo[0], lo[i + 1], lo[i])]
    for i in range(n):
        j = (i + 1) % n
        tris += [(lo[i], lo[j], hi[j]), (lo[i], hi[j], hi[i])]
    return tris


def on_stand(d, shell, x0, x1):
    """Tilt the back shell and add the stand. The shells overlap; the slicer merges them."""
    c, s = np.cos(np.radians(TILT)), np.sin(np.radians(TILT))
    d0 = d.BT * s                                    # back bottom edge of the case

    def at(y, z):                                    # case (up, forward) -> (depth, height)
        return float(d0 + y * c - z * s), float(y * s + z * c)

    tris = [tuple((x, *at(y, z)) for x, y, z in t) for t in shell]
    # full-width wedge under the case, otherwise its bottom face would hang in the air
    tris += prism([(at(0.5, d.BT)[0], 0.0), (at(0.5, 0)[0], 0.0), at(0.5, 0), at(0.5, d.BT)], x0, x1)
    end = d0 + d.foot
    for x in d.ribs:
        if x0 <= x and x + RIB_W <= x1:
            tris += prism([(d0, 0.0), (end, 0.0), (end, 4.0), at(d.rib_len, 1.0), at(0.0, 1.0)], x, x + RIB_W)
    bar0, bar1 = max(x0, d.ribs[0]), min(x1, d.ribs[-1] + RIB_W)
    if bar1 > bar0:
        tris += prism([(end - 8.0, 0.0), (end, 0.0), (end, 4.0), (end - 8.0, 4.0)], bar0, bar1)
    return tris


def back(d, x0, x1, name):
    cx0, cy0, cx1, cy1 = d.cavity
    buttons = (cx0 + 10.0, cy1, cx1 - 10.0 if d.camera is None else cx0 + 120.0, cy1 + 1.2)   # nothing presses them
    usb = (cx1, d.H / 2 - 7.0, d.W, d.H / 2 + 7.0)
    boxes = [(cx0, cy0, cx1, cy1), buttons, usb, *d.vents]
    camera = None
    if d.camera:
        camera = (cx0, cy1 - d.camera[1], cx0 + d.camera[0], cy1)
        boxes.append(camera)
    xs = lines(d.W, [e for b in boxes for e in (b[0], b[2])], [x for x, _ in d.screws], x0, x1)
    ys = lines(d.H, [e for b in boxes for e in (b[1], b[3])], [y for _, y in d.screws])
    zs = lines(d.BT, [d.back_floor - 1.4, d.back_floor - 0.6, d.back_floor, d.nut_depth])
    bf = d.back_floor

    def solid(X, Y, Z):
        s = np.ones(X.shape, bool)
        s &= ~box(X, Y, Z, cx0, cy0, bf, cx1, cy1, d.BT + 1)
        if camera:
            s &= ~box(X, Y, Z, camera[0], camera[1], bf - 1.4, camera[2], camera[3], bf)
        s &= ~box(X, Y, Z, buttons[0], buttons[1], bf, buttons[2], buttons[3], d.BT + 1)
        s &= ~box(X, Y, Z, usb[0] - 0.1, usb[1], bf - 0.6, d.W + 1, usb[3], d.BT + 1)
        for v in d.vents:
            s &= ~box(X, Y, Z, v[0], v[1], -1, v[2], v[3], bf)
        s &= ~at_screws(d, X, Y, round_hole(HOLE_D))
        s &= ~(at_screws(d, X, Y, hexagon) & (Z < d.nut_depth))
        return s

    shell = part(xs, ys, zs, solid, name)
    return on_stand(d, shell, x0, x1)


def front(d, x0, x1, name):
    wx0, wy0, wx1, wy1 = d.win
    steps = np.arange(0.0, CHAMFER + 0.01, 0.25)
    xs = lines(d.W, [*(wx0 - steps), *(wx1 + steps)], [x for x, _ in d.screws], x0, x1)
    ys = lines(d.H, [*(wy0 - steps), *(wy1 + steps)], [y for _, y in d.screws])
    zs = lines(FRONT, [*steps, HEAD_DEPTH])

    def solid(X, Y, Z):
        grow = np.clip(CHAMFER - Z, 0, None)         # 45° edge so fingers reach the corners
        s = ~((X > wx0 - grow) & (X < wx1 + grow) & (Y > wy0 - grow) & (Y < wy1 + grow))
        s &= ~at_screws(d, X, Y, round_hole(HOLE_D))
        s &= ~(at_screws(d, X, Y, round_hole(HEAD_D)) & (Z < HEAD_DEPTH))
        return s

    return part(xs, ys, zs, solid, name)


def build(d):
    mid = d.W / 2
    if d.seams is None:
        cuts = {"back": [(0.0, d.W)], "front": [(0.0, d.W)]}
        names = {"back": [f"{d.name}-case-back.stl"], "front": [f"{d.name}-case-front.stl"]}
    else:
        sb, sf = mid + d.seams[0], mid + d.seams[1]
        cuts = {"back": [(0.0, sb), (sb, d.W)], "front": [(0.0, sf), (sf, d.W)]}
        names = {k: [f"{d.name}-case-{k}-{i}.stl" for i in (1, 2)] for k in cuts}
    for (x0, x1), name in zip(cuts["back"], names["back"]):
        size = write(name, back(d, x0, x1, name), x0)
        assert size[0] <= BED[0] and size[1] <= BED[1], f"{name} does not fit the bed"
    for (x0, x1), name in zip(cuts["front"], names["front"]):
        size = write(name, front(d, x0, x1, name), x0, x1)
        assert size[0] <= BED[0] and size[1] <= BED[1], f"{name} does not fit the bed"
    print(f"{d.name}: case {d.W:.1f} x {d.H:.1f} x {d.BT + FRONT:.1f} mm, {len(d.screws)} x M2.5 x {SCREW_LEN:.0f}, "
          f"nut pocket {d.nut_depth:.1f} mm deep")


if __name__ == "__main__":
    for key in sys.argv[1:] or DEVICES:
        build(DEVICES[key])
