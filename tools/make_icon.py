"""Draw assets/app.ico (a small star cluster). Needs Pillow, only for this script. py -3.15 tools/make_icon.py"""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico")
S = 1024
r = random.Random(6)
glow, dots = Image.new("RGB", (S, S)), Image.new("RGB", (S, S))
g, d = ImageDraw.Draw(glow), ImageDraw.Draw(dots)
for x, y, size, colour, n in ((430, 560, 270, (134, 173, 255), 1500), (765, 330, 120, (255, 171, 82), 420)):
    g.ellipse((x - size * .62, y - size * .62, x + size * .62, y + size * .62), fill=colour)
    for _ in range(n):
        a, q = r.random() * math.tau, r.random() ** .7 * size
        px, py, k = x + math.cos(a) * q, y + math.sin(a) * q, r.choice((5, 7, 10))
        d.ellipse((px - k, py - k, px + k, py + k), fill=tuple(int(c + (255 - c) * max(0, .8 - q / size)) for c in colour))
base = Image.new("RGB", (S, S), (8, 11, 32))
from PIL import ImageChops  # noqa: E402
art = ImageChops.add(ImageChops.add(base, glow.filter(ImageFilter.GaussianBlur(70))), dots)
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((20, 20, S - 20, S - 20), 220, fill=255)
art.putalpha(mask)
art.resize((256, 256), Image.LANCZOS).save(OUT, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
