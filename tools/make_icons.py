"""Draws the home-screen icons (no image libraries needed).

    .venv/bin/python tools/make_icons.py

Pearl background with a soft dawn glow and a sage recovery ring, like the app.
"""
import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "site"
BG = (246, 242, 236)
PEACH = (255, 208, 186)
LAV = (208, 194, 255)
RING_A = (79, 168, 132)   # sage
RING_B = (185, 232, 211)  # light sage
TRACK = (226, 224, 222)


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def png(path, w, h, rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def draw(size):
    ss = 3
    cx = cy = size / 2
    r_mid, half = size * 0.30, size * 0.045
    sweep = 0.78 * 2 * math.pi
    start = -math.pi / 2
    ends = [(cx + r_mid * math.cos(a), cy + r_mid * math.sin(a)) for a in (start, start + sweep)]
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            acc = [0.0, 0.0, 0.0]
            for sy in range(ss):
                for sx in range(ss):
                    px, py = x + (sx + 0.5) / ss, y + (sy + 0.5) / ss
                    # background: pearl with peach (top-right) and lavender (bottom-left) glows
                    c = BG
                    dp = math.hypot(px - size * 0.85, py - size * 0.1) / (size * 0.75)
                    c = mix(c, PEACH, max(0, 1 - dp) ** 1.6 * 0.9)
                    dl = math.hypot(px - size * 0.1, py - size * 0.95) / (size * 0.8)
                    c = mix(c, LAV, max(0, 1 - dl) ** 1.6 * 0.7)
                    d = math.hypot(px - cx, py - cy)
                    if abs(d - r_mid) <= half:
                        c = mix(c, TRACK, 0.55)
                    ang = (math.atan2(py - cy, px - cx) - start) % (2 * math.pi)
                    on_arc = ang <= sweep and abs(d - r_mid) <= half
                    on_cap = any(math.hypot(px - ex, py - ey) <= half for ex, ey in ends)
                    if on_arc or on_cap:
                        t = min(1.0, ang / sweep) if on_arc else (0.0 if math.hypot(px - ends[0][0], py - ends[0][1]) <= half else 1.0)
                        c = mix(RING_B, RING_A, t)
                    for i in range(3):
                        acc[i] += c[i]
            row.extend(int(round(v / (ss * ss))) for v in acc)
        rows.append(row)
    return rows


for s in (180, 512):
    png(OUT / f"icon-{s}.png", s, s, draw(s))
    print("icon", s)
