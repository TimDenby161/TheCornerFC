"""Line charts for the owner's email, as PNG bytes, in plain Python (zlib and struct only).

Gmail shows no SVG and runs no script, so a chart in an email is an image; the email attaches each
one inline (cid:) and puts the words (axis ends, labels, figures) round it in HTML, so the image
needs no font. Drawn at 4x the display size and halved, so it is smooth and sharp on a phone.
"""
import struct
import zlib

WHITE = (255, 255, 255)
GRID = (230, 232, 236)
REF = (150, 155, 165)
LINE = (31, 95, 170)


def _rgb(colour):
    if isinstance(colour, tuple):
        return colour
    c = colour.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


class _Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(WHITE * (w * h))

    def dot(self, cx, cy, r, colour):
        x0, x1 = max(0, int(cx - r)), min(self.w - 1, int(cx + r) + 1)
        y0, y1 = max(0, int(cy - r)), min(self.h - 1, int(cy + r) + 1)
        r2 = r * r
        for y in range(y0, y1 + 1):
            dy2 = (y - cy) ** 2
            row = y * self.w
            for x in range(x0, x1 + 1):
                if (x - cx) ** 2 + dy2 <= r2:
                    i = (row + x) * 3
                    self.px[i:i + 3] = bytes(colour)

    def hline(self, y, colour, thick, dash=0):
        y0, y1 = max(0, int(y - thick / 2)), min(self.h - 1, int(y + thick / 2))
        for x in range(self.w):
            if dash and (x // dash) % 2:
                continue
            for yy in range(y0, y1 + 1):
                i = (yy * self.w + x) * 3
                self.px[i:i + 3] = bytes(colour)

    def segment(self, a, b, r, colour):
        (xa, ya), (xb, yb) = a, b
        steps = max(1, int(max(abs(xb - xa), abs(yb - ya)) / (r / 2)))
        for s in range(steps + 1):
            t = s / steps
            self.dot(xa + (xb - xa) * t, ya + (yb - ya) * t, r, colour)

    def halved(self):
        """Each 2x2 block averaged: the anti-aliasing."""
        w, h = self.w // 2, self.h // 2
        src, out = self.px, bytearray(w * h * 3)
        for y in range(h):
            r0, r1 = (2 * y) * self.w * 3, (2 * y + 1) * self.w * 3
            o = y * w * 3
            for x in range(w):
                a, b = r0 + 6 * x, r1 + 6 * x
                for c in range(3):
                    out[o + 3 * x + c] = (src[a + c] + src[a + 3 + c] + src[b + c] + src[b + 3 + c] + 2) >> 2
        return w, h, out


def _png(w, h, rgb):
    raw = b"".join(b"\x00" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def axis(values, ref=None):
    """(low, high) for the y axis: the values (and the dashed line) with a little room."""
    vs = list(values) + ([ref] if ref is not None else [])
    lo, hi = min(vs), max(vs)
    pad = (hi - lo) * 0.12 or abs(hi) * 0.1 or 1.0
    return lo - pad, hi + pad


def line_png(values, *, width=520, height=150, low, high, ref=None, colours=None):
    """A PNG (2x `width` by 2x `height`) of `values` joined left to right between `low` (bottom)
    and `high` (top), a dashed line at `ref`, faint lines at the top, middle and bottom, and a dot
    on each value in its colour from `colours` (else the line's)."""
    k = 4                                   # drawn at 4x, saved at 2x
    W, H, pad = width * k, height * k, 10 * k
    c = _Canvas(W, H)
    span = (high - low) or 1.0

    def y_of(v):
        return pad + (high - v) / span * (H - 2 * pad)
    for v in (low, (low + high) / 2, high):
        c.hline(y_of(v), GRID, k)
    if ref is not None:
        c.hline(y_of(ref), REF, k, dash=6 * k)
    n = len(values)
    xs = [W / 2] if n == 1 else [pad + i * (W - 2 * pad) / (n - 1) for i in range(n)]
    pts = list(zip(xs, (y_of(v) for v in values)))
    for a, b in zip(pts, pts[1:]):
        c.segment(a, b, 1.2 * k, LINE)
    for i, (x, y) in enumerate(pts):
        c.dot(x, y, 3.2 * k, LINE)
        c.dot(x, y, 2.2 * k, _rgb(colours[i]) if colours else LINE)
    return _png(*c.halved())
